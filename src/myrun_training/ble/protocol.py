# SPDX-License-Identifier: EUPL-1.2
"""MyRun-BLE-Protokoll: reine Funktionen und Konstanten (ohne bleak).

Grundlagen und Antwortformate stammen aus https://github.com/kmoellenhoff/myrun_diagnostics
(docs/BLE_PROTOKOLL.md, myrun_fast_monitor.py; EUPL-1.2) und aus dem Phase-0-Skript dieses Repos."""

from __future__ import annotations

import logging
import math
import re
import struct
from collections import Counter
from dataclasses import dataclass, field

from ..errors import CommandNotAllowed

# --------------------------------------------------------------------------- UUIDs
FTMS_CP = "00002ad9-0000-1000-8000-00805f9b34fb"
TG_WRITE = "df1eb8e4-1753-4bb9-a6a6-e018040af0a3"
TG_NOTIFY = "6f26de4b-dcef-4459-9465-931f1b144c20"
TREADMILL_DATA = "00002acd-0000-1000-8000-00805f9b34fb"
MACHINE_STATUS = "00002ada-0000-1000-8000-00805f9b34fb"
TRAINING_STATUS = "00002ad3-0000-1000-8000-00805f9b34fb"

# --------------------------------------------------------------------------- Textkanal
QZ_INIT = bytes.fromhex("00 93 F0 51 E8 1B 42 92 8E")
SETUP = ("@DISABLE_PACE#", "@SSIUNITS#", "@RJSK_EN 1#", "@LJSK_EN 1#")
READ_COMMANDS = ("@FWVER#", "@RERRORLOG#", "@STATUS#", "@RENC#", "@DUMPIO#")
ALLOWED_TEXT_COMMANDS = frozenset(SETUP) | frozenset(READ_COMMANDS)

# --------------------------------------------------------------------------- FTMS
OP_INIT = 0x00
OP_SET_SPEED = 0x02
OP_SET_INCLINE = 0x03
OP_START = 0x07
OP_STOP = 0x08
RESULT_SUCCESS = 1
RESULT_OPERATION_FAILED = 4
FTMS_RESULT = {1: "SUCCESS", 2: "NOT_SUPPORTED", 3: "INVALID_PARAMETER",
               4: "OPERATION_FAILED", 5: "CONTROL_NOT_PERMITTED"}

MACHINE_STATUS_NAMES = {
    0x01: "Reset", 0x02: "Stopped/paused by user", 0x03: "Stopped by safety key",
    0x04: "Started/resumed by user", 0x05: "Target speed changed",
    0x06: "Target incline changed", 0x07: "Target resistance changed",
    0x08: "Target power changed", 0x09: "Target heart rate changed",
    0xFF: "Control permission lost",
}

# --------------------------------------------------------------------------- Zustände
SAFE_START_STATES = frozenset({"QSWaitForStartRC", "QSWaitForStart"})
RUNNING_STATE_PREFIX = "QSRunning"
FAULT_STATES = frozenset({"QSHardwareFault"})
BELT_THRESHOLD_KMH = 0.2       # MeasSpeed, ab dem das Band als laufend gilt


def check_text_command(cmd: str) -> str:
    """Whitelist für den Textkanal (Setup und Lesebefehle). Sonst CommandNotAllowed."""
    if cmd not in ALLOWED_TEXT_COMMANDS:
        raise CommandNotAllowed(f"Textbefehl nicht erlaubt: {cmd!r}")
    return cmd


# --------------------------------------------------------------------------- Payload-Builder
def start_payload() -> bytes:
    return bytes([OP_START])


def stop_payload() -> bytes:
    return bytes([OP_STOP, 0x01])


def speed_payload(kmh: float) -> bytes:
    """FTMS Set Target Speed: uint16 in 0,01 km/h. 2,0 km/h -> 02 c8 00."""
    if not math.isfinite(kmh) or kmh < 0:
        raise ValueError(f"ungültiges Tempo {kmh!r}")
    raw = int(round(kmh * 100))
    if raw > 0xFFFF:
        raise ValueError(f"Tempo {kmh} km/h zu groß")
    return bytes([OP_SET_SPEED]) + struct.pack("<H", raw)


def incline_payload(pct: float) -> bytes:
    """FTMS Set Target Inclination: sint16 in 0,1 %. 2,0 % -> 03 14 00; -1 % -> 03 f6 ff."""
    if not math.isfinite(pct):
        raise ValueError(f"ungültige Steigung {pct!r}")
    raw = int(round(pct * 10))
    if not -32768 <= raw <= 32767:
        raise ValueError(f"Steigung {pct} % zu groß")
    return bytes([OP_SET_INCLINE]) + struct.pack("<h", raw)


def check_ftms_payload(payload: bytes) -> bytes:
    """Whitelist für den Control Point: Init, 07, 08 01, 02 xx xx, 03 xx xx. Sonst CommandNotAllowed."""
    p = bytes(payload)
    if p == QZ_INIT or p == start_payload() or p == stop_payload():
        return p
    if len(p) == 3 and p[0] in (OP_SET_SPEED, OP_SET_INCLINE):
        return p
    raise CommandNotAllowed(f"FTMS-Payload nicht erlaubt: {p.hex(' ')}")


def decode_speed_payload(payload: bytes) -> float:
    return struct.unpack_from("<H", payload, 1)[0] / 100.0


def decode_incline_payload(payload: bytes) -> float:
    return struct.unpack_from("<h", payload, 1)[0] / 10.0


def parse_ftms_response(data: bytes) -> tuple[int, int] | None:
    """Indication 80 <opcode> <ergebnis> -> (opcode, ergebnis) oder None."""
    if len(data) >= 3 and data[0] == 0x80:
        return data[1], data[2]
    return None


def ftms_result_name(code: int | None) -> str:
    return "KEIN_ACK" if code is None else FTMS_RESULT.get(code, f"0x{code:02x}")


# --------------------------------------------------------------------------- Textkanal-Empfang
class FrameAssembler:
    """Setzt Antwortstücke der Notify-Characteristic zu Frames zusammen.

    Ein Frame endet mit '#'; unbekannte Befehle werden mit '!BEFEHL:ERROR' ohne Terminator beantwortet."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        chunk = bytes(data)
        if b"!" in chunk and not self.buf:
            chunk = chunk[chunk.index(b"!"):]
        self.buf.extend(chunk)
        frames: list[bytes] = []
        while b"#" in self.buf:
            i = self.buf.index(ord("#"))
            frames.append(bytes(self.buf[: i + 1]))
            del self.buf[: i + 1]
        if self.buf.startswith(b"!") and self.buf.rstrip().endswith(b":ERROR"):
            frames.append(bytes(self.buf))
            self.buf.clear()
        return frames

    def reset(self) -> None:
        self.buf.clear()

    def partial(self) -> str:
        return bytes(self.buf).decode("latin-1", "replace")


# --------------------------------------------------------------------------- Prüfsumme
_FRAME_HEAD = re.compile(r"!\w+:")
_FRAME_TAIL = re.compile(r"(\d{3})(?:\r\n)?#\s*$")


def frame_checksum_ok(frame: str | bytes) -> bool | None:
    """Prüfsumme einer Textkanal-Antwort `!CMD:<Nutzdaten><ddd>[\\r\\n]#`.

    `<ddd>` ist die Summe der Bytes der Nutzdaten (alles zwischen `CMD:` und den drei Ziffern, einschließlich
    innerer \\r\\n) modulo 256, dreistellig. True/False: Prüfsumme stimmt/stimmt nicht. None: keine Prüfsumme
    vorhanden (`!CMD:ERROR` des Geräts für unbekannte Befehle, kein `!CMD:`-Kopf oder kein Abschluss `#`)."""
    text = bytes(frame).decode("latin-1") if isinstance(frame, (bytes, bytearray)) else frame
    text = text.strip()
    head = _FRAME_HEAD.match(text)
    if not head or not text.endswith("#"):
        return None
    body = text[head.end():]
    if body.rstrip("#").strip() == "ERROR":
        return None
    m = _FRAME_TAIL.search(body)
    if not m:
        return False                    # Kopf und Abschluss da, aber keine Prüfziffern: beschädigt
    payload = body[: m.start()]
    return sum(payload.encode("latin-1", "replace")) % 256 == int(m.group(1))


# --------------------------------------------------------------------------- Parser
# Plausibilitätsgrenzen (zweite Verteidigungslinie, falls ein Übertragungsfehler die Prüfsumme zufällig trifft)
PLAUSIBLE_SPEED_KMH = (0.0, 30.0)
PLAUSIBLE_GRADE_PCT = (-5.0, 20.0)
log = logging.getLogger("myrun_training.ble")


@dataclass
class StatusInfo:
    state: str | None = None
    speed_set: float | None = None
    gradient: float | None = None
    meas_speed: float | None = None
    last_adc_gradient: float | None = None
    elev_on: bool | None = None
    mot_on: bool | None = None
    active: bool | None = None
    distance_m: int | None = None
    seconds: int | None = None
    kcal: int | None = None
    raw: str = field(default="", repr=False)

    @property
    def running(self) -> bool:
        return bool(self.state and self.state.startswith(RUNNING_STATE_PREFIX))

    @property
    def fault(self) -> bool:
        return self.state in FAULT_STATES


def _num(pattern: str, text: str, cast=float):
    m = re.search(pattern, text)
    if not m:
        return None
    try:
        return cast(m.group(1))
    except ValueError:
        return None


def _plausible(name: str, value: float | None, limits: tuple[float, float]) -> float | None:
    if value is None or limits[0] <= value <= limits[1]:
        return value
    log.warning("@STATUS#: %s=%s außerhalb %s..%s - Wert wird nicht übernommen", name, value, *limits)
    return None


def parse_status(text: str) -> StatusInfo:
    """@STATUS#-Antwort auswerten (fehlende Felder bleiben None; unplausible Tempo-/Steigungswerte werden None)."""
    st = re.search(r"Status:\s*(QS\w+)", text)
    elev = _num(r"ElevON:\s*(\d+)", text, int)
    mot = _num(r"MotON:\s*(\d+)", text, int)
    act = _num(r"Active:\s*(\d+)", text, int)
    return StatusInfo(
        state=st.group(1) if st else None,
        speed_set=_plausible("SpeedSet", _num(r"SpeedSet:\s*(-?[\d.]+)", text), PLAUSIBLE_SPEED_KMH),
        gradient=_plausible("Gradient", _num(r"Gradient:\s*(-?[\d.]+)", text), PLAUSIBLE_GRADE_PCT),
        meas_speed=_plausible("MeasSpeed", _num(r"MeasSpeed:\s*(-?[\d.]+)", text), PLAUSIBLE_SPEED_KMH),
        last_adc_gradient=_plausible("LastADCMeasGradient", _num(r"LastADCMeasGradient:\s*(-?[\d.]+)", text), PLAUSIBLE_GRADE_PCT),
        elev_on=None if elev is None else bool(elev),
        mot_on=None if mot is None else bool(mot),
        active=None if act is None else bool(act),
        distance_m=_num(r"Distance:\s*(\d+)", text, int),
        seconds=_num(r"Seconds:\s*(\d+)", text, int),
        kcal=_num(r"Kcal:\s*(\d+)", text, int),
        raw=text,
    )


def parse_errorlog(text: str) -> list[tuple[str, str]]:
    """-> Liste (Code, 'JJJJ/MM/TT,hh:mm'); die Position wird ignoriert (verschiebt sich)."""
    out = []
    for line in text.replace("\\r\\n", "\n").splitlines():
        m = re.match(r"\s*\d+\s+(\d+)\s+(\d{4}/\d{2}/\d{2},\d{2}:\d{2})", line)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def new_errorlog_entries(before: list, after: list) -> list:
    """Einträge, die in 'after' häufiger vorkommen als in 'before'."""
    extra = Counter(after) - Counter(before)
    out = []
    for e in after:
        if extra[e] > 0:
            out.append(e)
            extra[e] -= 1
    return out


def parse_renc(text: str) -> tuple[float | None, float | None]:
    """'!RENC:300 Hz -> 1.178097 km/h078' -> (Hz, km/h)."""
    m = re.search(r"([\d.]+)\s*Hz\s*->\s*([\d.]+)\s*km/h", text)
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def parse_fwver(text: str) -> str | None:
    m = re.search(r"!FWVER:\s*([^\r\n#]+)", text)
    if not m:
        return None
    ver = m.group(1).strip()
    if frame_checksum_ok(text) is True:
        ver = ver[:-3]                  # die letzten drei Ziffern sind die Prüfsumme, nicht Teil der Version
    return ver


def parse_dumpio(text: str) -> dict[str, int]:
    """Zeilen 'OUT|IN|PWM NAME = Zahl' -> {NAME: Zahl}."""
    out = {}
    for m in re.finditer(r"(?:OUT|IN|PWM)\s+(\w+)\s*=\s*(-?\d+)", text):
        out[m.group(1)] = int(m.group(2))
    return out


def decode_treadmill_data(p: bytes) -> dict:
    """FTMS 0x2ACD. Das Geschwindigkeitsfeld ist auf dieser Firmware der SOLLWERT (keine Messung)."""
    out: dict = {}
    if len(p) < 2:
        return out
    flags = p[0] | (p[1] << 8)
    i = 2
    if not flags & 0x0001 and len(p) >= i + 2:          # instantaneous speed
        out["speed_kmh"] = struct.unpack_from("<H", p, i)[0] / 100.0
        i += 2
    if flags & 0x0002:                                    # average speed
        i += 2
    if flags & 0x0004:                                    # total distance (uint24)
        i += 3
    if flags & 0x0008 and len(p) >= i + 4:               # incline + ramp angle
        out["incline_pct"] = struct.unpack_from("<h", p, i)[0] / 10.0
        i += 4
    return out


def decode_machine_status(p: bytes) -> dict:
    """FTMS 0x2ADA -> {opcode, name, speed_kmh?, incline_pct?}."""
    if not p:
        return {}
    out: dict = {"opcode": p[0], "name": MACHINE_STATUS_NAMES.get(p[0], f"0x{p[0]:02x}")}
    if p[0] == 0x05 and len(p) >= 3:
        out["speed_kmh"] = struct.unpack_from("<H", p, 1)[0] / 100.0
    elif p[0] == 0x06 and len(p) >= 3:
        out["incline_pct"] = struct.unpack_from("<h", p, 1)[0] / 10.0
    return out
