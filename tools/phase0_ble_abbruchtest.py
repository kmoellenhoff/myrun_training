#!/usr/bin/env python3
# SPDX-License-Identifier: EUPL-1.2
"""
Phase-0-Test "BLE-Verbindungsabbruch" für ein Technogym MyRun.

Teile dieses Skripts (UUIDs, QZ_INIT, SETUP, Klasse Rx, tg_cmd, ftms_cmd, parse_status,
decode_treadmill_data, MACHINE_STATUS, SAFE_START_STATES) stammen aus
https://github.com/kmoellenhoff/myrun_diagnostics (myrun_fast_monitor.py, EUPL-1.2).

Zweck: herausfinden, was das Band tut, wenn die BLE-Verbindung bei laufendem Band abbricht
(weiterlaufen, stoppen, nach welcher Zeit), ob nach der Wiederverbindung die Steuerung wieder
möglich ist (mit/ohne erneutes FTMS-Init) und ob neue Fehlerspeicher-Einträge entstehen.

Der Test läuft OHNE Person auf dem Band. Es wird NIE ein Steigungsbefehl gesendet.
Erlaubte Befehle: FTMS 0x00 (QZ_INIT), 0x07 START, 0x02 Speed, 0x08 01 STOP sowie die
Textbefehle SETUP (@DISABLE_PACE#, @SSIUNITS#, @RJSK_EN 1#, @LJSK_EN 1#), @FWVER#,
@RERRORLOG#, @STATUS#, @RENC#, @DUMPIO#.

Abbruchmethoden (--method):
  client   sauberes Trennen vom Pi aus (client.disconnect())
  adapter  Bluetooth-Adapter abschalten (bluetoothctl/btmgmt power off). Der Kernel trennt dabei
           selbst sauber mit Grund "Remote Device Terminated due to Power Off" - vergleichbar mit
           client, KEIN Supervision-Timeout.
  rfkill   rfkill block bluetooth (braucht root). Der Kernel schließt den Controller ohne vorheriges
           Trennen; VERMUTLICH abrupter Abriss mit Supervision-Timeout beim Laufband (Simulation
           von Funkabriss/Absturz). Das ist eine Vermutung; die Reaktionszeit zeigt es.
  silent   Verbindung bleibt bestehen, der Pi sendet --observe Sekunden nichts (hängende Software)

Rückgabewerte:
  0 ok                       1 Start abgelehnt (EOF/Strg+C vor START)
  2 Argument/Gerät nicht gefunden
  3 interner Fehler oder Abbruchauslösung fehlgeschlagen (STOP wurde versucht)
  4 START unterdrückt (Gerät nicht in QSWaitForStart*)
  5 Band lief nicht an (oder Hardwarefehler)
  6 Wiederverbindung fehlgeschlagen (Notfall-STOP wurde versucht)
  130 Abbruch durch Strg+C nach START

Beispiel:
  python3 tools/phase0_ble_abbruchtest.py --method client --address AA:BB:CC:DD:EE:FF
"""

import argparse
import asyncio
import csv
import json
import re
import select
import struct
import subprocess
import sys
import threading
import time
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:  # bleak erst bei Bedarf nötig (Hilfsfunktionen/Tests laufen auch ohne)
    from bleak import BleakClient, BleakScanner
except ImportError:  # pragma: no cover
    BleakClient = BleakScanner = None

# --------------------------------------------------------------------------- Konstanten
FTMS_CP = "00002ad9-0000-1000-8000-00805f9b34fb"
TG_WRITE = "df1eb8e4-1753-4bb9-a6a6-e018040af0a3"
TG_NOTIFY = "6f26de4b-dcef-4459-9465-931f1b144c20"
QZ_INIT = bytes.fromhex("00 93 F0 51 E8 1B 42 92 8E")
SETUP = ("@DISABLE_PACE#", "@SSIUNITS#", "@RJSK_EN 1#", "@LJSK_EN 1#")
READ_CMDS = ("@FWVER#", "@RERRORLOG#", "@STATUS#", "@RENC#", "@DUMPIO#")
ALLOWED_TG = frozenset(SETUP) | frozenset(READ_CMDS)

UUID_TREADMILL_DATA = "00002acd-0000-1000-8000-00805f9b34fb"
UUID_MACHINE_STATUS = "00002ada-0000-1000-8000-00805f9b34fb"
SAFE_START_STATES = {"QSWaitForStartRC", "QSWaitForStart"}

MACHINE_STATUS = {
    0x01: "Reset", 0x02: "Stopped/paused by user", 0x03: "Stopped by safety key",
    0x04: "Started/resumed by user", 0x05: "Target speed changed",
    0x06: "Target incline changed", 0x07: "Target resistance changed",
    0x08: "Target power changed", 0x09: "Target heart rate changed",
    0xFF: "Control permission lost",
}
FTMS_RESULT = {1: "SUCCESS", 2: "NOT_SUPPORTED", 3: "INVALID_PARAMETER",
               4: "OPERATION_FAILED", 5: "CONTROL_NOT_PERMITTED"}

# Tempo-Grenzen: Läufererkennung des Geräts ab 3,0 km/h; Phase-0-Regel "nichts über 3 km/h".
SPEED_MIN, SPEED_MAX = 0.8, 2.9
STOP_PAYLOAD = bytes([0x08, 0x01])
START_PAYLOAD = bytes([0x07])
BELT_THRESHOLD = 0.2            # MeasSpeed (km/h), ab dem das Band als laufend gilt

RC_OK, RC_DECLINED, RC_ARGS, RC_INTERNAL, RC_START_SUPPRESSED = 0, 1, 2, 3, 4
RC_BELT_NOT_RUNNING, RC_RECONNECT_FAILED, RC_INTERRUPTED = 5, 6, 130


def stamp():
    return datetime.now().isoformat(timespec="milliseconds")


# --------------------------------------------------------------------------- Hilfsfunktionen
class Rx:
    """Setzt Antwortstücke der Notify-Characteristic zu Frames zusammen (bis '#' oder ':ERROR')."""

    def __init__(self):
        self.buf = bytearray()
        self.frames = asyncio.Queue()
        self.ftms_q = asyncio.Queue()

    def tg(self, _s, data):
        chunk = bytes(data)
        if b"!" in chunk and not self.buf:
            chunk = chunk[chunk.index(b"!"):]
        self.buf.extend(chunk)
        while b"#" in self.buf:
            i = self.buf.index(ord("#"))
            self.frames.put_nowait(bytes(self.buf[: i + 1]))
            del self.buf[: i + 1]
        # unbekannte Befehle werden "!CMD:ERROR" ohne Terminator beantwortet
        if self.buf.startswith(b"!") and self.buf.endswith(b":ERROR"):
            self.frames.put_nowait(bytes(self.buf))
            self.buf.clear()

    def reset(self):
        self.buf.clear()
        while not self.frames.empty():
            self.frames.get_nowait()


def decode_treadmill_data(p: bytes):
    """FTMS 0x2ACD: liefert speed_kmh / incline_pct, soweit vorhanden.
    Hinweis: Das Geschwindigkeitsfeld ist auf dieser Firmware der SOLLWERT, keine Messung."""
    out = {}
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


def parse_status(text):
    """-> (Status 'QS...', MeasSpeed km/h) aus der @STATUS#-Antwort."""
    st = re.search(r"Status:\s*(QS\w+)", text)
    ms = re.search(r"MeasSpeed:\s*([\d.]+)", text)
    return (st.group(1) if st else None), (float(ms.group(1)) if ms else None)


def parse_status_full(text):
    """-> dict state, meas_speed, speed_set (None, wenn nicht vorhanden)."""
    state, meas = parse_status(text)
    ss = re.search(r"SpeedSet:\s*([\d.]+)", text)
    return {"state": state, "meas_speed": meas, "speed_set": float(ss.group(1)) if ss else None}


def parse_renc(text):
    """-> (Hz, km/h) aus '!RENC:300 Hz -> 1.178097 km/h078' oder (None, None)."""
    m = re.search(r"([\d.]+)\s*Hz\s*->\s*([\d.]+)\s*km/h", text)
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def parse_fw(text):
    m = re.search(r"!FWVER:\s*([^\r\n#]+)", text)
    return m.group(1).strip() if m else None


def parse_errorlog(text):
    """-> Liste (Code, 'JJJJ/MM/TT,hh:mm') je Eintrag; Position wird ignoriert (verschiebt sich)."""
    out = []
    for line in text.replace("\\r\\n", "\n").splitlines():
        m = re.match(r"\s*\d+\s+(\d+)\s+(\d{4}/\d{2}/\d{2},\d{2}:\d{2})", line)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def new_errorlog_entries(before, after):
    """Einträge, die in 'after' häufiger vorkommen als in 'before' (Reihenfolge von 'after')."""
    extra = Counter(after) - Counter(before)
    out = []
    for e in after:
        if extra[e] > 0:
            out.append(e)
            extra[e] -= 1
    return out


def check_speed(v):
    """Harte Grenze 0,8 ... 2,9 km/h; ValueError sonst (auch bei NaN)."""
    if not (SPEED_MIN <= v <= SPEED_MAX):
        raise ValueError(f"Tempo {v} km/h außerhalb der erlaubten Grenzen "
                         f"{SPEED_MIN}...{SPEED_MAX} km/h (Läufererkennung ab 3,0 km/h; "
                         "Phase-0-Regel: nichts über 3 km/h)")
    return float(v)


def speed_payload(v):
    """FTMS Set Target Speed (0x02): uint16, 0,01 km/h. 2,0 km/h -> 02 c8 00."""
    check_speed(v)
    return bytes([0x02]) + struct.pack("<H", int(round(v * 100)))


def check_ftms_payload(payload):
    """Nur belegte Befehle: Init, START, Speed (in den Grenzen), STOP. Nie Steigung."""
    if payload == QZ_INIT or payload == STOP_PAYLOAD or payload == START_PAYLOAD:
        return
    if len(payload) == 3 and payload[0] == 0x02:
        check_speed(struct.unpack_from("<H", payload, 1)[0] / 100.0)
        return
    raise ValueError(f"FTMS-Payload nicht erlaubt: {payload.hex(' ')}")


def check_tg_command(cmd):
    if cmd not in ALLOWED_TG:
        raise ValueError(f"Textbefehl nicht erlaubt: {cmd!r}")


def belt_running(state, meas, enc_hz, meas_thr=BELT_THRESHOLD):
    """True/False; None, wenn gar keine Messung vorliegt. state=None ignoriert den Status."""
    if state and state.startswith("QSRunning"):
        return True
    if meas is not None and meas > meas_thr:
        return True
    if enc_hz is not None and enc_hz > 0:
        return True
    if state is None and meas is None and enc_hz is None:
        return None
    return False


def belt_stopped(state, meas, enc_hz):
    """Band steht: QSWaitForStart* oder MeasSpeed 0 und Encoder 0."""
    if state and state.startswith("QSWaitForStart"):
        return True
    return meas == 0 and enc_hz == 0


def ftms_result_name(code):
    return "KEIN_ACK" if code is None else FTMS_RESULT.get(code, f"0x{code:02x}")


def power_commands(hci, on):
    """Kandidaten-Kommandozeilen zum Ein-/Ausschalten des Adapters (der Reihe nach probiert).
    hci0: bluetoothctl (wählt den Standardadapter); andere Adapter: btmgmt --index N."""
    m = re.fullmatch(r"hci(\d+)", hci)
    if not m:
        raise ValueError(f"--hci muss die Form hciN haben, nicht {hci!r}")
    idx, word = int(m.group(1)), ("on" if on else "off")
    cmds = []
    if idx == 0:
        cmds.append(["bluetoothctl", "power", word])
    cmds.append(["btmgmt", "--index", str(idx), "power", word])
    return cmds


def rfkill_commands(block, rfkill_id=None):
    """rfkill-Kommandozeile; ohne ID für den Typ bluetooth, sonst gezielt für die rfkill-ID des Adapters."""
    target = "bluetooth" if rfkill_id is None else str(int(rfkill_id))
    return ["rfkill", "block" if block else "unblock", target]


def rfkill_list_command(rfkill_id=None):
    return ["rfkill", "list", "bluetooth" if rfkill_id is None else str(int(rfkill_id))]


def rfkill_soft_blocked(text):
    """Auswertung von 'rfkill list': True/False, wenn ALLE Einträge übereinstimmen "Soft blocked: yes/no";
    None, wenn nichts zu finden oder gemischt."""
    vals = {m.group(1).lower() for m in re.finditer(r"Soft blocked:\s*(yes|no)", text, re.I)}
    if vals == {"yes"}:
        return True
    if vals == {"no"}:
        return False
    return None


def speed_probe_allowed(state, meas):
    """Tempo-Probe nach der Wiederverbindung nur bei laufendem Gerät: Status beginnt mit QSRunning,
    oder Status unbekannt und MeasSpeed > 0,2. Bei QSStopping* stoppt das Gerät selbst - nicht übersteuern."""
    if state:
        return state.startswith("QSRunning")
    return meas is not None and meas > BELT_THRESHOLD


def power_result_ok(returncode, output):
    return returncode == 0 and "fail" not in output.lower()


def default_output_base(method, now=None):
    return f"phase0_{method}_{(now or datetime.now()):%Y%m%d_%H%M%S}"


# --------------------------------------------------------------------------- BLE-Grundfunktionen
async def tg_cmd(client, rx, cmd, byte_delay, write_resp, timeout=4.0):
    check_tg_command(cmd)
    rx.reset()
    for b in cmd.encode("ascii"):
        await client.write_gatt_char(TG_WRITE, bytes([b]), response=write_resp)
        if byte_delay:
            await asyncio.sleep(byte_delay)
    try:
        f = await asyncio.wait_for(rx.frames.get(), timeout)
        return f.decode("latin-1", "replace").strip(), "OK"
    except asyncio.TimeoutError:
        part = bytes(rx.buf).decode("latin-1", "replace")
        rx.buf.clear()
        return part, "TIMEOUT"


async def ftms_cmd(client, rx, payload, rec):
    """Schreibt auf den Control Point und wartet auf die Indication 80 <op> <res>.
    Liefert den Ergebniscode (1 = SUCCESS) oder None (kein ACK)."""
    check_ftms_payload(payload)
    while not rx.ftms_q.empty():
        rx.ftms_q.get_nowait()
    rec.log(f"FTMS TX {payload.hex(' ')}")
    await client.write_gatt_char(FTMS_CP, payload, response=True)
    try:
        while True:
            ans = await asyncio.wait_for(rx.ftms_q.get(), 4.0)
            rec.log(f"FTMS RX {ans.hex(' ')}")
            if len(ans) >= 3 and ans[0] == 0x80 and ans[1] == payload[0]:
                return ans[2]
    except asyncio.TimeoutError:
        rec.log("FTMS Antwort-Timeout")
        return None


class Recorder:
    def __init__(self, txt, csvfile):
        self.t0 = time.monotonic()
        self.txt = txt
        self.csv = csv.writer(csvfile)
        self.csv.writerow(["t_rel_s", "wallclock", "utc", "signal", "value"])
        self.csvfile = csvfile

    def rel(self):
        return time.monotonic() - self.t0

    def log(self, line):
        msg = f"[{stamp()} +{self.rel():8.3f}s] {line}"
        print(msg, flush=True)
        self.txt.write(msg + "\n")

    def sig(self, name, value):
        self.csv.writerow([f"{self.rel():.3f}", stamp(),
                           datetime.now(timezone.utc).isoformat(timespec="milliseconds"), name, value])
        self.csvfile.flush()


class StdinReader:
    """Liest Zeilen in einem Daemon-Thread (select-Polling, damit der Thread sauber endet)."""

    def __init__(self):
        self.q = None
        self._stop = False
        self._thread = None

    def start(self, loop):
        self.q = asyncio.Queue()
        self._thread = threading.Thread(target=self._run, args=(loop,), daemon=True)
        self._thread.start()

    def _run(self, loop):
        while not self._stop:
            try:
                ready, _, _ = select.select([sys.stdin], [], [], 0.2)
            except (OSError, ValueError):
                ready = [None]
            if self._stop:
                return
            if ready:
                try:
                    line = sys.stdin.readline()
                except (OSError, ValueError):
                    line = ""
                loop.call_soon_threadsafe(self.q.put_nowait, line if line else None)
                if not line:
                    return

    def drain(self):
        while not self.q.empty():
            self.q.get_nowait()

    def stop(self):
        self._stop = True


class AbortTest(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


# --------------------------------------------------------------------------- Testablauf
class Ctx:
    def __init__(self, a, rec):
        self.a, self.rec = a, rec
        self.rx = Rx()
        self.client = None
        self.connected = False
        self.addr = a.address
        self.start_sent = False
        self.stop_confirmed = False
        self.cut = None              # Methode ('adapter'/'rfkill'), solange der Adapter absichtlich gekappt ist
        self.phase = "start"
        self.t_break = None
        self.window_open = False
        self.stdin = StdinReader()
        self.notes = []
        self.scan_kw = {"adapter": a.hci} if a.hci != "hci0" else {}
        self.S = {
            "method": a.method, "speed": a.speed, "pre_seconds": a.pre_seconds, "observe_s": a.observe,
            "fw": None, "t_break": None, "user_observed_stop_s": None,
            "device_disconnect_callback_s": None, "device_reported_stop_s": None,
            "machine_status_events_after_break": [], "reconnect_s": None,
            "reconnect_since_break_s": None, "belt_running_after_window": None,
            "state_after_reconnect": None, "meas_speed_after_reconnect": None,
            "enc_after_reconnect": None, "ctrl_without_init": None, "ctrl_after_init": None,
            "stop_ack": None, "final_state": None, "errorlog_start": None, "errorlog_end": None,
            "new_errorlog_entries": None, "notes": self.notes, "return_code": None,
        }

    def note(self, text):
        self.notes.append(text)
        self.rec.log(f"NOTIZ {text}")

    # ---- Verbindung
    def on_disconnect(self, client):
        if client is not self.client:
            return
        self.connected = False
        self.rec.log("DISCONNECT-CALLBACK (Verbindung getrennt)")
        self.rec.sig("events", "disconnect_callback")
        if self.t_break is not None and self.S["device_disconnect_callback_s"] is None:
            self.S["device_disconnect_callback_s"] = round(time.monotonic() - self.t_break, 3)

    def on_machine_status(self, d):
        txt = MACHINE_STATUS.get(d[0], f"0x{d[0]:02x}") if d else "-"
        self.rec.sig("machine_status", f"{txt} [{d.hex(' ')}]")
        self.rec.log(f"MACHINE STATUS {txt} [{d.hex(' ')}]")
        if self.t_break is not None:
            rel = round(time.monotonic() - self.t_break, 3)
            self.S["machine_status_events_after_break"].append(
                {"t_s": rel, "text": txt, "hex": d.hex(" "), "in_window": self.window_open})
            if self.window_open and d and d[0] in (0x02, 0x03) and self.S["device_reported_stop_s"] is None:
                self.S["device_reported_stop_s"] = rel
                self.rec.log(f"GERÄT MELDET STOPP {rel:.1f} s nach Abbruch")

    def on_treadmill_data(self, d):
        dec = decode_treadmill_data(d)
        if "speed_kmh" in dec:
            self.rec.sig("ftms_speed_kmh", dec["speed_kmh"])   # Sollwert, keine Messung
        if "incline_pct" in dec:
            self.rec.sig("ftms_incline_pct", dec["incline_pct"])

    async def find_device(self, timeout):
        kw = self.scan_kw
        dev = None
        if self.addr:
            dev = await BleakScanner.find_device_by_address(self.addr, timeout=timeout, **kw)
        if dev is None:
            dev = await BleakScanner.find_device_by_filter(
                lambda d, ad: self.a.name.lower() in (d.name or ad.local_name or "").lower(),
                timeout=timeout, **kw)
        return dev

    async def open_client(self, dev):
        client = BleakClient(dev, disconnected_callback=self.on_disconnect, timeout=20)
        self.client = client
        try:
            await client.connect()
        except BaseException:
            self.client = None
            raise
        self.connected = True
        self.addr = dev.address
        self.rx = Rx()
        self.rec.log(f"VERBUNDEN {dev.name} {dev.address}")
        # Abos: TG_NOTIFY und FTMS_CP VOR dem ersten Schreiben; Rest best effort
        subs = [
            (TG_NOTIFY, lambda _s, d: self.rx.tg(_s, d), True),
            (FTMS_CP, lambda _s, d: self._ftms_cp(bytes(d)), True),
            (UUID_TREADMILL_DATA, lambda _s, d: self.on_treadmill_data(bytes(d)), False),
            (UUID_MACHINE_STATUS, lambda _s, d: self.on_machine_status(bytes(d)), False),
        ]
        for uuid, cb, essential in subs:
            try:
                await client.start_notify(uuid, cb)
                self.rec.log(f"ABO ok {uuid}")
            except Exception as e:
                self.rec.log(f"ABO FEHLGESCHLAGEN {uuid}: {e}")
                if essential:
                    raise

    def _ftms_cp(self, d):
        self.rec.sig("ftms_cp", d.hex(" "))
        self.rx.ftms_q.put_nowait(d)

    async def connect(self, timeout_s):
        deadline = time.monotonic() + timeout_s
        while True:
            remaining = deadline - time.monotonic()
            try:
                dev = await self.find_device(min(10.0, max(3.0, remaining)))
                if dev is not None:
                    await self.open_client(dev)
                    return True
                self.rec.log("Gerät noch nicht gefunden ...")
            except Exception as e:
                self.rec.log(f"Verbindungsversuch fehlgeschlagen: {type(e).__name__}: {e}")
                self.connected = False
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(1.0)

    def link_alive(self):
        return bool(self.connected and self.client is not None and self.client.is_connected)

    # ---- Adapter
    def adapter_power(self, on):
        """Synchron (im Executor aufrufen). Liefert (ok, Meldung)."""
        last = "kein Kommando probiert"
        for cmd in power_commands(self.a.hci, on):
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            except FileNotFoundError:
                last = f"{cmd[0]} nicht installiert"
                continue
            except subprocess.TimeoutExpired:
                last = f"{' '.join(cmd)}: Zeitüberschreitung"
                continue
            out = (p.stdout or "") + (p.stderr or "")
            if power_result_ok(p.returncode, out):
                if cmd[0] == "bluetoothctl":      # Gegenprobe
                    try:
                        sh = subprocess.run(["bluetoothctl", "show"], capture_output=True, text=True, timeout=10)
                        powered = re.search(r"Powered:\s*(\w+)", sh.stdout or "")
                        if powered and (powered.group(1) == "yes") != on:
                            last = f"{' '.join(cmd)}: Adapter hat Zustand nicht gewechselt"
                            continue
                    except Exception:
                        pass
                return True, f"{' '.join(cmd)} ok"
            last = f"{' '.join(cmd)} -> rc={p.returncode} {out.strip()[:200]}"
        return False, last

    def _run(self, cmd):
        """-> (ok, Ausgabe)"""
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except FileNotFoundError:
            return False, f"{cmd[0]} nicht installiert"
        except subprocess.TimeoutExpired:
            return False, f"{' '.join(cmd)}: Zeitüberschreitung"
        out = ((p.stdout or "") + (p.stderr or "")).strip()
        return p.returncode == 0, out

    def rfkill_id(self):
        """rfkill-ID des Adapters (nur nötig, wenn --hci != hci0), sonst None (Typ bluetooth)."""
        if self.a.hci == "hci0":
            return None
        for d in sorted(Path("/sys/class/bluetooth", self.a.hci).glob("rfkill*")):
            m = re.fullmatch(r"rfkill(\d+)", d.name)
            if m:
                return int(m.group(1))
        return None

    def _rfkill_set(self, block):
        rid = self.rfkill_id()
        ok, out = self._run(rfkill_commands(block, rid))
        if not ok:
            return False, f"{' '.join(rfkill_commands(block, rid))} -> {out[:200]}"
        ok, out = self._run(rfkill_list_command(rid))      # Gegenprobe
        if ok and rfkill_soft_blocked(out) is not block:
            return False, f"rfkill list: Soft blocked ist nicht {'yes' if block else 'no'}"
        return True, f"rfkill {'block' if block else 'unblock'} ok"

    def cut_link(self, method):
        """Kappt den Adapter absichtlich (adapter/rfkill). Synchron; -> (ok, Meldung)."""
        if method == "adapter":
            ok, msg = self.adapter_power(False)
        else:
            ok, msg = self._rfkill_set(True)
        if ok:
            self.cut = method
        return ok, msg

    def restore_link(self):
        """Stellt den Adapter wieder her (idempotent). Synchron; -> (ok, Meldung)."""
        if self.cut is None:
            return True, "nichts wiederherzustellen"
        if self.cut == "rfkill":
            ok, msg = self._rfkill_set(False)
            if not ok:
                return False, msg
            time.sleep(2.0)
            ok2, msg2 = self.adapter_power(True)       # Bookworm: AutoEnable meist an, trotzdem explizit
            self.cut = None if ok2 else self.cut
            return ok2, f"{msg}; {msg2}"
        ok, msg = self.adapter_power(True)
        if ok:
            self.cut = None
        return ok, msg

    async def restore_link_async(self):
        ok, msg = await asyncio.get_running_loop().run_in_executor(None, self.restore_link)
        await asyncio.sleep(2.0)
        return ok, msg

    # ---- Befehle
    async def tg(self, cmd, timeout=4.0):
        check_tg_command(cmd)
        if not self.link_alive():
            return "", "NOCONN"
        try:
            return await tg_cmd(self.client, self.rx, cmd, self.a.byte_delay, True, timeout)
        except Exception as e:
            self.rec.log(f"Textbefehl {cmd} Fehler: {type(e).__name__}: {e}")
            return f"{type(e).__name__}: {e}", "ERROR"

    async def ftms(self, payload):
        check_ftms_payload(payload)
        if not self.link_alive():
            self.rec.log(f"FTMS {payload.hex(' ')} nicht gesendet: keine Verbindung")
            return None
        try:
            return await ftms_cmd(self.client, self.rx, payload, self.rec)
        except Exception as e:
            self.rec.log(f"FTMS Fehler: {type(e).__name__}: {e}")
            return None

    async def init_device(self):
        if not self.link_alive():
            return
        self.rec.log("INIT (QZ_INIT + SETUP)")
        try:
            await self.client.write_gatt_char(FTMS_CP, QZ_INIT, response=True)
        except Exception as e:
            self.rec.log(f"QZ_INIT Fehler: {e}")
            return
        await asyncio.sleep(0.8)
        while not self.rx.ftms_q.empty():
            self.rec.log(f"FTMS RX {self.rx.ftms_q.get_nowait().hex(' ')}")
        for c in SETUP:
            r, s = await self.tg(c)
            self.rec.log(f"SETUP {c} {s} {r!r}")

    async def poll(self, label="POLL", status=True):
        res = {"state": None, "meas_speed": None, "speed_set": None, "enc_hz": None, "enc_kmh": None}
        if status:
            r, s = await self.tg("@STATUS#")
            res.update(parse_status_full(r))
            if res["state"]:
                self.rec.sig("state", res["state"])
            if res["meas_speed"] is not None:
                self.rec.sig("meas_speed", res["meas_speed"])
        r2, s2 = await self.tg("@RENC#", 3.0)
        res["enc_hz"], res["enc_kmh"] = parse_renc(r2)
        if res["enc_hz"] is not None:
            self.rec.sig("enc_hz", res["enc_hz"])
            self.rec.sig("enc_kmh", res["enc_kmh"])
        self.rec.log(f"{label} state={res['state']} meas={res['meas_speed']} set={res['speed_set']} "
                     f"enc={res['enc_hz']} Hz ({res['enc_kmh']} km/h)")
        return res

    async def stop_belt(self):
        """STOP; bei Ablehnung/ohne ACK einmal mit erneutem Init."""
        res = await self.ftms(STOP_PAYLOAD)
        if res != 1 and self.link_alive():
            self.rec.log(f"STOP ohne SUCCESS ({ftms_result_name(res)}) -> Init und STOP erneut")
            await self.init_device()
            res = await self.ftms(STOP_PAYLOAD)
        if res == 1:
            self.stop_confirmed = True
        self.rec.sig("events", f"stop_{ftms_result_name(res)}")
        return res

    async def wait_enter(self, prompt):
        """True bei Enter, False bei EOF."""
        print(prompt, end="", flush=True)
        line = await self.stdin.q.get()
        print()
        return line is not None


BANNER = """
==================== SICHERHEITSHINWEIS ====================
 * NIEMAND steht auf dem Band. Der Test läuft mit leerem Band.
 * Not-Stopp-Schlüssel in Reichweite (er ist die eigentliche Sicherung!).
 * Bereich um und hinter dem Band frei, Abdeckungen montiert.
 * Zweite Person oder Video empfohlen, Stoppuhr bereithalten.
 * Das Band läuft an und wird den Verbindungsabbruch überstehen oder nicht -
   bei Zweifel: Not-Stopp-Schlüssel ziehen.
=============================================================
"""


async def run_test(ctx):
    a, rec, S = ctx.a, ctx.rec, ctx.S
    loop = asyncio.get_running_loop()
    ctx.stdin.start(loop)
    print(BANNER)
    ctx.phase = "connect"
    rec.log(f"START TEST method={a.method} speed={a.speed} pre={a.pre_seconds} observe={a.observe}")
    if not await ctx.connect(45):
        print("MyRun nicht gefunden/verbunden (andere BLE-Apps trennen, Gerät einschalten).")
        return RC_ARGS

    # ---- b) Init, Baseline
    ctx.phase = "init"
    await ctx.init_device()
    r, s = await ctx.tg("@FWVER#")
    S["fw"] = parse_fw(r)
    rec.log(f"FWVER {s} {r!r}")
    r, s = await ctx.tg("@RERRORLOG#", 6.0)
    rec.log(f"ERRORLOG_START {s} {r!r}")
    errlog_start = parse_errorlog(r) if s == "OK" else None
    S["errorlog_start"] = [f"{c} {d}" for c, d in errlog_start] if errlog_start is not None else None
    if errlog_start is None:
        ctx.note("Fehlerspeicher am Start nicht lesbar")
    st = await ctx.poll("BASELINE")
    if st["state"] not in SAFE_START_STATES:
        rec.log(f"Baseline-Zustand {st['state']!r} nicht in {sorted(SAFE_START_STATES)} -> START unterdrückt. "
                "Gerät aus- und wieder einschalten.")
        print("START unterdrückt: Gerät nicht in QSWaitForStart*. Bitte aus- und wieder einschalten.")
        return RC_START_SUPPRESSED

    # ---- c) Freigabe, Countdown, START
    ctx.phase = "prompt"
    print(f"\nBereit: {st['state']}. Band leer, Not-Stopp-Schlüssel in Reichweite?")
    if not await ctx.wait_enter("Enter = START,  Strg+C = Abbruch ... "):
        rec.log("START abgelehnt (EOF)")
        return RC_DECLINED
    rec.log("START freigegeben (Enter)")
    ctx.phase = "countdown"
    t_go = time.monotonic() + a.start_delay
    last_shown = None
    while (left := t_go - time.monotonic()) > 0:
        sec = int(left + 0.999)
        if sec != last_shown:
            last_shown = sec
            print(f"\r  START in {sec:3d} s ... \a", end="", flush=True)
        await asyncio.sleep(min(0.2, left))
    print()
    st = await ctx.poll("RECHECK")
    if st["state"] not in SAFE_START_STATES:
        rec.log(f"Nach Countdown Zustand {st['state']!r} -> START unterdrückt")
        return RC_START_SUPPRESSED

    ctx.phase = "run"
    ctx.start_sent = True                 # ab hier wird im Fehlerfall STOP versucht
    rec.sig("events", "start")
    ack = await ctx.ftms(START_PAYLOAD)
    rec.log(f"START ACK = {ftms_result_name(ack)}")
    ack = await ctx.ftms(speed_payload(a.speed))
    rec.log(f"SPEED {a.speed} ACK = {ftms_result_name(ack)}")

    t_run0 = time.monotonic()
    recent = []
    while True:
        t_c = time.monotonic()
        p = await ctx.poll("VORLAUF")
        recent = (recent + [p])[-2:]
        if p["state"] == "QSHardwareFault":
            await ctx.stop_belt()
            print("QSHardwareFault - STOP gesendet, Test abgebrochen.")
            raise AbortTest(RC_BELT_NOT_RUNNING, "QSHardwareFault im Vorlauf")
        if time.monotonic() - t_run0 >= a.pre_seconds:
            break
        await asyncio.sleep(max(0.0, 2.0 - (time.monotonic() - t_c)))
    if not any(belt_running(None, q["meas_speed"], q["enc_hz"], meas_thr=0.0) for q in recent):
        await ctx.stop_belt()
        print("Band lief nicht an - STOP gesendet, kein Abbruchtest.")
        raise AbortTest(RC_BELT_NOT_RUNNING, "Band lief im Vorlauf nicht an")

    # ---- d) Abbruch
    ctx.phase = "break"
    print(f"\n>>> ABBRUCH wird ausgelöst (Methode {a.method}) <<<\a")
    ctx.t_break = time.monotonic()
    S["t_break"] = stamp()
    rec.sig("events", "break")
    rec.log(f"ABBRUCH Methode={a.method} t_break={S['t_break']}")
    ctx.window_open = True
    if a.method == "client":
        try:
            await asyncio.wait_for(ctx.client.disconnect(), 15)
        except Exception as e:
            rec.log(f"disconnect() Fehler: {type(e).__name__}: {e}")
        ctx.connected = False
    elif a.method in ("adapter", "rfkill"):
        ok, msg = await asyncio.get_running_loop().run_in_executor(None, ctx.cut_link, a.method)
        rec.log(f"ADAPTER GEKAPPT ({a.method}): {msg} (nach {time.monotonic() - ctx.t_break:.2f} s)")
        if not ok:
            ctx.window_open = False
            ctx.t_break = None
            S["t_break"] = None
            print("Adapter konnte nicht gekappt werden: " + msg)
            if a.method == "rfkill":
                print("Hinweis: rfkill braucht root. Aufruf mit sudo und dem Python der venv, z. B. "
                      "sudo ~/venv-phase0/bin/python tools/phase0_ble_abbruchtest.py ...")
            else:
                print("Hinweis: Nutzer muss Bluetooth schalten dürfen (Gruppe 'bluetooth' oder sudo/root).")
            print("Das Band wird jetzt gestoppt.")
            await ctx.stop_belt()
            raise AbortTest(RC_INTERNAL, "Adapter nicht kappbar: " + msg)
    else:
        rec.log("SILENT: ab jetzt wird nichts mehr gesendet (nur passives Mitschreiben)")

    # ---- e) Beobachtungsfenster
    ctx.phase = "observe"
    print(f"Beobachtungsfenster {a.observe} s. ENTER drücken, sobald das Band sichtbar steht.")
    print("Läuft das Band nach Fensterende noch und gelingt die Wiederverbindung nicht: "
          "NOT-STOPP-SCHLÜSSEL ZIEHEN!")
    ctx.stdin.drain()
    eof, last_n = False, -1
    t_end = ctx.t_break + a.observe
    while (el := time.monotonic() - ctx.t_break) < a.observe:
        n = int(el)
        if n != last_n:
            last_n = n
            print(f"seit Abbruch: {n} s{chr(7) if n and n % 10 == 0 else ''}", flush=True)
        timeout = max(0.01, min(ctx.t_break + n + 1, t_end) - time.monotonic())
        if eof:
            await asyncio.sleep(timeout)
            continue
        try:
            line = await asyncio.wait_for(ctx.stdin.q.get(), timeout)
        except asyncio.TimeoutError:
            continue
        if line is None:
            eof = True
            continue
        S["user_observed_stop_s"] = round(time.monotonic() - ctx.t_break, 2)
        rec.sig("events", "user_stop")
        rec.log(f"NUTZER: Band steht nach {S['user_observed_stop_s']} s (Enter)")
        break
    ctx.window_open = False
    rec.log(f"Beobachtungsfenster beendet nach {time.monotonic() - ctx.t_break:.1f} s")
    print("\nFenster beendet. Wiederverbindung ...")

    # ---- f) Wiederverbindung / Steuerungstest
    ctx.phase = "reconnect"
    t_rc = time.monotonic()
    if ctx.cut:
        ok, msg = await ctx.restore_link_async()
        rec.log(f"ADAPTER WIEDERHERGESTELLT: {msg}")
        if not ok:
            ctx.note("Adapter konnte nicht wiederhergestellt werden: " + msg)
            print("Adapter wiederherstellen fehlgeschlagen: " + msg + "\nNOT-STOPP-SCHLÜSSEL ZIEHEN, falls das Band läuft!")
            raise AbortTest(RC_RECONNECT_FAILED, "Adapter-Wiederherstellung fehlgeschlagen")
    if a.method != "silent" and ctx.link_alive():
        # Die Verbindung wurde absichtlich beendet; ein veralteter Zustand im Stack wird nicht geglaubt.
        rec.log("Verbindungszustand veraltet -> wird als getrennt behandelt")
        ctx.connected = False
    if not ctx.link_alive():
        if not await ctx.connect(a.reconnect_timeout):
            S["reconnect_s"] = None
            print(f"Wiederverbindung binnen {a.reconnect_timeout:g} s fehlgeschlagen.")
            raise AbortTest(RC_RECONNECT_FAILED, "Wiederverbindung fehlgeschlagen")
        S["reconnect_s"] = round(time.monotonic() - t_rc, 2)
        S["reconnect_since_break_s"] = round(time.monotonic() - ctx.t_break, 2)
        rec.sig("events", "reconnect")
        rec.log(f"WIEDERVERBUNDEN nach {S['reconnect_s']} s (seit Abbruch {S['reconnect_since_break_s']} s)")
    else:
        rec.log("Verbindung besteht noch (kein Wiederverbinden nötig)")
        ctx.note("Verbindung bestand nach dem Fenster noch")

    ctx.phase = "control"
    p = await ctx.poll("NACH_WIEDERVERBINDUNG")
    if p["state"] is None and p["enc_hz"] is None:
        ctx.note("Lesen ohne Init ohne Antwort; Init gesendet und erneut gelesen")
        await ctx.init_device()
        p = await ctx.poll("NACH_INIT_LESEN")
    S["state_after_reconnect"] = p["state"]
    S["meas_speed_after_reconnect"] = p["meas_speed"]
    S["enc_after_reconnect"] = p["enc_hz"]
    running = belt_running(p["state"], p["meas_speed"], p["enc_hz"])
    S["belt_running_after_window"] = running
    if running and not speed_probe_allowed(p["state"], p["meas_speed"]):
        ctx.note("Gerät stoppt selbst, keine Tempo-Probe")
        rec.log(f"Gerät stoppt selbst (Status {p['state']}), keine Tempo-Probe")
    elif running:
        res = await ctx.ftms(speed_payload(a.speed))
        S["ctrl_without_init"] = ftms_result_name(res)
        rec.log(f"STEUERUNG OHNE INIT: {S['ctrl_without_init']}")
        if res != 1:
            await ctx.init_device()
            res = await ctx.ftms(speed_payload(a.speed))
            S["ctrl_after_init"] = ftms_result_name(res)
            rec.log(f"STEUERUNG NACH INIT: {S['ctrl_after_init']}")
    elif running is None:
        ctx.note("Bandzustand nach Wiederverbindung unbekannt; nur STOP")
    else:
        rec.log("Band läuft nicht mehr: nur Zustand protokolliert, kein START")

    # ---- STOP, g) Nachlauf, Fehlerspeicher
    ctx.phase = "stop"
    res = await ctx.stop_belt()
    S["stop_ack"] = ftms_result_name(res)
    rec.log(f"STOP ACK = {S['stop_ack']}")
    ctx.phase = "post"
    t_post = time.monotonic()
    final = None
    while True:
        final = await ctx.poll("NACHLAUF")
        if belt_stopped(final["state"], final["meas_speed"], final["enc_hz"]) or \
                time.monotonic() - t_post >= 15 or not ctx.link_alive():
            break
        await asyncio.sleep(2.0)
    S["final_state"] = final["state"]
    r, s = await ctx.tg("@RERRORLOG#", 6.0)
    rec.log(f"ERRORLOG_END {s} {r!r}")
    if s == "OK" and errlog_start is not None:
        errlog_end = parse_errorlog(r)
        S["errorlog_end"] = [f"{c} {d}" for c, d in errlog_end]
        S["new_errorlog_entries"] = [f"{c} {d}" for c, d in new_errorlog_entries(errlog_start, errlog_end)]
        if S["new_errorlog_entries"]:
            print("NEUE FEHLERSPEICHER-EINTRÄGE: " + ", ".join(S["new_errorlog_entries"]))
    else:
        ctx.note("Fehlerspeicher am Ende nicht vergleichbar")
    return RC_OK


async def emergency_stop(ctx):
    rec = ctx.rec
    rec.log("NOTFALL-STOP: Versuch, das Band zu stoppen")
    print("\n!!! BAND PHYSISCH PRÜFEN - ggf. NOT-STOPP-SCHLÜSSEL ZIEHEN !!!")
    if ctx.cut:
        ok, msg = await ctx.restore_link_async()
        rec.log(f"ADAPTER WIEDERHERGESTELLT: {msg}")
    if not ctx.link_alive():
        await ctx.connect(30)
    if ctx.link_alive():
        res = await ctx.stop_belt()
        ctx.S["stop_ack"] = ctx.S["stop_ack"] or ftms_result_name(res)
        await ctx.poll("NOTFALL_NACHLAUF")
    else:
        print("STOP nicht möglich (keine Verbindung) - NOT-STOPP-SCHLÜSSEL ZIEHEN!")
        ctx.note("Notfall-STOP nicht möglich: keine Verbindung")


def write_summary(ctx, path):
    S = ctx.S
    path.write_text(json.dumps(S, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def print_summary(ctx):
    S = ctx.S
    print("\n==================== ZUSAMMENFASSUNG ====================")
    for k in ("method", "speed", "fw", "t_break", "user_observed_stop_s", "device_disconnect_callback_s",
              "device_reported_stop_s", "reconnect_s", "belt_running_after_window", "state_after_reconnect",
              "meas_speed_after_reconnect", "enc_after_reconnect", "ctrl_without_init", "ctrl_after_init",
              "stop_ack", "final_state", "new_errorlog_entries", "return_code"):
        print(f"  {k:32s} {S[k]}")
    print(f"  machine_status_events_after_break {S['machine_status_events_after_break']}")
    for n in S["notes"]:
        print(f"  Notiz: {n}")
    print("=========================================================")


async def guarded(ctx):
    rec = ctx.rec
    code = RC_OK
    try:
        code = await run_test(ctx)
    except (asyncio.CancelledError, KeyboardInterrupt):
        t = asyncio.current_task()
        while t is not None and t.cancelling():
            t.uncancel()
        code = RC_DECLINED if ctx.phase in ("start", "connect", "init", "prompt", "countdown") else RC_INTERRUPTED
        ctx.note(f"Abbruch durch Strg+C in Phase '{ctx.phase}'")
    except AbortTest as e:
        code = e.code
        rec.log(f"TEST ABGEBROCHEN ({e.code}): {e}")
    except Exception as e:
        code = RC_INTERNAL
        rec.log(f"UNERWARTETER FEHLER: {type(e).__name__}: {e}\n{traceback.format_exc()}")
        ctx.note(f"Unerwarteter Fehler in Phase '{ctx.phase}': {type(e).__name__}: {e}")
    try:
        if ctx.start_sent and not ctx.stop_confirmed:
            await emergency_stop(ctx)
    except BaseException as e:      # auch 2. Strg+C: weiter aufräumen
        rec.log(f"Notfall-STOP unterbrochen: {type(e).__name__}: {e}")
    try:
        if ctx.cut:
            ok, msg = await ctx.restore_link_async()
            rec.log(f"ADAPTER WIEDERHERGESTELLT (Aufräumen): {msg}")
        if ctx.client is not None and ctx.link_alive():
            await asyncio.wait_for(ctx.client.disconnect(), 10)
    except BaseException as e:
        rec.log(f"Aufräumen: {type(e).__name__}: {e}")
    ctx.stdin.stop()
    if ctx.start_sent:
        print("\n>>> Band physisch prüfen - ggf. Not-Stopp-Schlüssel ziehen! <<<")
    ctx.S["return_code"] = code
    return code


# --------------------------------------------------------------------------- CLI
def build_parser():
    ap = argparse.ArgumentParser(
        description="Phase-0-Test BLE-Verbindungsabbruch für das Technogym MyRun (Band OHNE Person!).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Rückgabewerte: 0 ok, 1 abgelehnt, 2 Argument/Gerät nicht gefunden, 3 interner Fehler, "
               "4 START unterdrückt, 5 Band lief nicht an, 6 Wiederverbindung fehlgeschlagen, 130 Abbruch.")
    ap.add_argument("--address", help="BLE-Adresse des MyRun (keine Standardadresse; sonst Suche per Name)")
    ap.add_argument("--name", default="MyRun", help="Gerätename bzw. Teilstring für die Suche (Standard: MyRun)")
    ap.add_argument("--method", required=True, choices=("client", "adapter", "rfkill", "silent"),
                    help="Abbruchmethode: client = sauber trennen; adapter = Bluetooth-Adapter abschalten "
                         "(Kernel trennt sauber, vergleichbar mit client); rfkill = rfkill block bluetooth, "
                         "braucht root (vermutlich abrupter Abriss mit Supervision-Timeout); "
                         "silent = Verbindung halten, aber nichts senden")
    ap.add_argument("--speed", type=float, default=2.0,
                    help=f"Testtempo in km/h (Standard 2.0; erlaubt {SPEED_MIN}-{SPEED_MAX}, harte Grenze: "
                         "Läufererkennung ab 3,0 km/h, Phase-0-Regel)")
    ap.add_argument("--pre-seconds", type=float, default=20.0,
                    help="Laufzeit vor dem Abbruch in Sekunden (Standard 20)")
    ap.add_argument("--observe", type=float, default=60.0,
                    help="Beobachtungsfenster nach dem Abbruch in Sekunden (Standard 60, max. 300)")
    ap.add_argument("--start-delay", type=float, default=10.0,
                    help="Countdown nach Enter bis START in Sekunden, mit Signalton (Standard 10)")
    ap.add_argument("--byte-delay", type=float, default=0.04, help="Pause zwischen Befehlsbytes (Standard 0.04 s)")
    ap.add_argument("--hci", default="hci0", help="Bluetooth-Adapter für Methode adapter (Standard hci0)")
    ap.add_argument("--output", help="Basisname der Ausgabedateien (Standard phase0_<methode>_JJJJMMTT_HHMMSS)")
    ap.add_argument("--reconnect-timeout", type=float, default=60.0,
                    help="max. Wartezeit für die Wiederverbindung in Sekunden (Standard 60)")
    return ap


def validate_args(a):
    """Liste von Fehlermeldungen (leer = ok). Wird VOR jeder Verbindung geprüft."""
    errs = []
    try:
        check_speed(a.speed)
    except ValueError as e:
        errs.append(f"--speed: {e}")
    if not 5 <= a.pre_seconds <= 120:
        errs.append("--pre-seconds muss zwischen 5 und 120 liegen")
    if not 5 <= a.observe <= 300:
        errs.append("--observe muss zwischen 5 und 300 liegen")
    if not 5 <= a.start_delay <= 120:
        errs.append("--start-delay muss zwischen 5 und 120 liegen")
    if not 0 <= a.byte_delay <= 1:
        errs.append("--byte-delay muss zwischen 0 und 1 liegen")
    if not 5 <= a.reconnect_timeout <= 300:
        errs.append("--reconnect-timeout muss zwischen 5 und 300 liegen")
    if not re.fullmatch(r"hci\d+", a.hci):
        errs.append("--hci muss die Form hciN haben (z. B. hci0)")
    return errs


def main(argv=None):
    a = build_parser().parse_args(argv)
    errs = validate_args(a)
    if errs:
        for e in errs:
            print("Fehler: " + e, file=sys.stderr)
        return RC_ARGS
    if BleakClient is None:
        print("Fehler: Paket 'bleak' fehlt (pip install -r requirements-phase0.txt).", file=sys.stderr)
        return RC_ARGS
    base = a.output or default_output_base(a.method)
    txt_path, csv_path, sum_path = Path(base + ".txt"), Path(base + ".csv"), Path(base + "_summary.json")
    for p in (txt_path, csv_path, sum_path):
        p.parent.mkdir(parents=True, exist_ok=True)
    ctx = None
    code = RC_INTERNAL
    try:
        with txt_path.open("w", encoding="utf-8", buffering=1) as txt, \
             csv_path.open("w", newline="", encoding="utf-8") as cf:
            rec = Recorder(txt, cf)
            ctx = Ctx(a, rec)
            try:
                code = asyncio.run(guarded(ctx))
            finally:
                write_summary(ctx, sum_path)
                print_summary(ctx)
    except KeyboardInterrupt:
        print("\nAbbruch. BAND PHYSISCH PRÜFEN - ggf. Not-Stopp-Schlüssel ziehen!")
        code = RC_INTERRUPTED
    finally:
        if ctx is not None and ctx.cut:     # Adapter in jedem Fall wiederherstellen
            ok, msg = ctx.restore_link()
            print(f"Adapter wiederherstellen: {msg}")
    print(f"Dateien: {txt_path} / {csv_path} / {sum_path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
