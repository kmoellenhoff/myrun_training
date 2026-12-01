# SPDX-License-Identifier: EUPL-1.2
"""SimulatedMyRunDevice: Ersatz für den bleak-Client auf GATT-Ebene.

Das simulierte Gerät nimmt dieselben Schreibzugriffe an wie das echte MyRun (Textkanal Byte für Byte,
FTMS Control Point) und antwortet im echten Format (Formate aus myrun_diagnostics, Beispiel-Logs).
Damit läuft im Simulator derselbe Code (MyRunTreadmill) wie am Laufband.

Fehlerinjektion: inject_disconnect(), allow_reconnect, inject_hardware_fault(), reject_next_stop,
runner_detection. Konsole: console_set_speed() / console_set_incline() ändern den Sollwert wie ein Tastendruck am
Gerät und melden ihn über 0x2ADA und/oder 0x2ACD (`console_reports`)."""

from __future__ import annotations

import asyncio
import logging
import struct
from collections.abc import Callable

from bleak.exc import BleakError

from . import protocol as P

log = logging.getLogger("myrun_training.sim")

ACCEL_KMH_S = 1.0         # Beschleunigung des Bandes
DECEL_KMH_S = 1.5         # Verzögerung beim Stoppen
INCLINE_PCT_S = 0.5       # Steigungsmotor
START_SPEED_KMH = 1.2     # Anlauftempo der Firmware
TICK_S = 0.02             # Echtzeit-Takt der Physik
STOP_PAUSE_S = 1.0        # Simulationszeit zwischen QSStoppingRC und QSWaitForStartRC

SETUP_REPLIES = {
    "@DISABLE_PACE#": "!DISABLE_PACE:PACE OFF020\r\n#",
    "@SSIUNITS#": "!SSIUNITS:SI UNITS079\r\n#",
    "@RJSK_EN 1#": "!RJSK_EN:OK154\r\n#",
    "@LJSK_EN 1#": "!LJSK_EN:OK154\r\n#",
}


def _checksum(payload: str) -> str:
    """Dreistellige Prüfsumme: Summe der Bytes der Nutzdaten (nach `!CMD:`) modulo 256."""
    return f"{sum(payload.encode('latin-1')) % 256:03d}"


def _frame(cmd: str, payload: str) -> str:
    """`!CMD:<Nutzdaten><ddd>\\r\\n#` mit korrekter Prüfsumme."""
    return f"!{cmd}:{payload}{_checksum(payload)}\r\n#"


class SimulatedMyRunDevice:
    def __init__(self, time_scale: float = 1.0, errorlog: list[tuple[str, str]] | None = None,
                 allow_reconnect: bool = True, runner_detection: bool = True,
                 text_latency_s: float = 0.01, ftms_latency_s: float = 0.01,
                 stop_on_disconnect: bool = False, require_init: bool = True,
                 address: str = "SIM-00-00-01", name: str = "MyRun SIM",
                 console_start_after_init: bool = False):
        self.time_scale = float(time_scale)
        self.address = address
        self.name = name
        self.errorlog: list[tuple[str, str]] = list(
            errorlog if errorlog is not None else [("902", "2026/01/01,10:00"), ("904", "2026/01/01,09:44")])
        self.allow_reconnect = allow_reconnect
        self.runner_detection = runner_detection
        self.text_latency_s = text_latency_s
        self.ftms_latency_s = ftms_latency_s
        self.stop_on_disconnect = stop_on_disconnect
        self.require_init = require_init
        # Wie das echte Gerät (Gerätetest 01.12.2026): Nach dem FTMS-Init (App = Fernsteuerung, Zustand *RC) ignoriert die
        # Konsole die Starttaste. Mit True nimmt der Simulator den Konsolenstart trotzdem an (Tests des Fallbacks).
        self.console_start_after_init = console_start_after_init
        self.reject_next_stop = False
        self.text_silence = False
        self.corrupt_replies_left = 0       # beschädigt die nächsten n Textantworten (siehe inject_corrupt_replies)
        self.console_reports: tuple[str, ...] = ("status", "data")    # Meldewege einer Konsoleneingabe
        self.firmware = "SIM_FW"

        # Gerätezustand
        self.state = "QSWaitForStartRC"
        self.speed_set = 0.0
        self.incline_set = 0.0
        self.meas_speed = 0.0
        self.incline_meas = 0.0
        self.distance_m = 0.0
        self.seconds = 0.0
        self._stop_timer = 0.0
        self._tick_acc = 0.0

        # Verbindung
        self.disconnected_callback: Callable | None = None
        self._connected = False
        self._unreachable = False
        self._inited = False
        self._subs: dict[str, Callable] = {}
        self._tg_buf = bytearray()
        self._tg_lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._bg: set[asyncio.Task] = set()

        # Protokoll aller Schreibzugriffe (für Tests)
        self.writes: list[tuple[str, bytes]] = []
        self.ftms_writes: list[bytes] = []
        self.text_commands: list[str] = []

    # ------------------------------------------------------------------ bleak-Client-Schnittstelle
    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self, **_kw) -> bool:
        if self._unreachable and not self.allow_reconnect:
            raise BleakError("Sim: Gerät nicht erreichbar")
        self._connected = True
        self._inited = False
        self._subs.clear()
        self._tg_buf.clear()
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._physics_loop())
        return True

    async def disconnect(self) -> bool:
        was = self._connected
        self._connected = False
        self._subs.clear()
        if self.stop_on_disconnect and self.state.startswith("QSRunning"):
            self.state = "QSStoppingRC"
            self.speed_set = 0.0
        if was and self.disconnected_callback:
            self.disconnected_callback(self)
        return True

    async def close(self) -> None:
        """Beendet Physik-Task und Hintergrundaufgaben (am Ende von Tests/Simulation)."""
        tasks = [t for t in [self._task, *self._bg] if t is not None]
        for t in tasks:
            t.cancel()
        for t in tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):     # noqa: BLE001
                pass
        self._task = None
        self._bg.clear()

    async def start_notify(self, uuid: str, callback) -> None:
        self._require_connected()
        self._subs[uuid.lower()] = callback
        if uuid.lower() == P.MACHINE_STATUS:
            self._notify(P.MACHINE_STATUS, self._ms_speed())
            self._notify(P.MACHINE_STATUS, self._ms_incline())

    async def stop_notify(self, uuid: str) -> None:
        self._subs.pop(uuid.lower(), None)

    async def write_gatt_char(self, uuid: str, data, response: bool | None = None) -> None:
        self._require_connected()
        data = bytes(data)
        uuid = uuid.lower()
        self.writes.append((uuid, data))
        if uuid == P.FTMS_CP:
            if P.FTMS_CP not in self._subs:
                raise BleakError("Sim: CCCD_IMPROPERLY_CONFIGURED (Control Point nicht abonniert)")
            self.ftms_writes.append(data)
            self._handle_ftms(data)
        elif uuid == P.TG_WRITE:
            for b in data:
                self._tg_buf.append(b)
                if b == ord("#"):
                    cmd = bytes(self._tg_buf).decode("latin-1")
                    self._tg_buf.clear()
                    self.text_commands.append(cmd)
                    self._spawn(self._handle_text(cmd))
        else:
            raise BleakError(f"Sim: unbekannte Characteristic {uuid}")

    def _require_connected(self) -> None:
        if not self._connected:
            raise BleakError("Sim: nicht verbunden")

    # ------------------------------------------------------------------ Fehlerinjektion
    def inject_disconnect(self) -> None:
        """Verbindung bricht ab: Callback, Schreibversuche scheitern. allow_reconnect=False: bleibt weg."""
        if not self._unreachable and not self.allow_reconnect:
            self._unreachable = True
        was = self._connected
        self._connected = False
        self._subs.clear()
        self._tg_buf.clear()
        if self.stop_on_disconnect and self.state.startswith("QSRunning"):
            self.state = "QSStoppingRC"
            self.speed_set = 0.0
        if was and self.disconnected_callback:
            self.disconnected_callback(self)

    def inject_text_silence(self, on: bool = True) -> None:
        """Textbefehle werden nicht beantwortet (FTMS arbeitet normal weiter)."""
        self.text_silence = bool(on)

    def inject_corrupt_replies(self, n: int) -> None:
        """Entfernt in den nächsten n Textantworten ein Byte (den ersten Dezimalpunkt, sonst das erste
        Nutzdatenzeichen); die Prüfsumme bleibt die der unbeschädigten Antwort."""
        self.corrupt_replies_left = max(0, int(n))

    @staticmethod
    def _corrupt(reply: str) -> str:
        i = reply.find(".")
        if i < 0:
            i = reply.find(":") + 1
        return reply[:i] + reply[i + 1:]

    def inject_hardware_fault(self) -> None:
        """Zustand QSHardwareFault, Band läuft aus, neuer Fehlerspeichereintrag 904."""
        self.state = "QSHardwareFault"
        self.errorlog.insert(0, ("904", "2026/01/02,12:00"))

    def console_set_speed(self, kmh: float) -> bool:
        """Eingabe an der Konsole des Geräts: neuer Tempo-Sollwert (nur bei laufendem Band). Das Gerät meldet ihn wie
        bei eigenen Befehlen über Machine Status 0x2ADA (`05 LL HH`, 0,01 km/h) und/oder Treadmill Data 0x2ACD
        (siehe `console_reports`). Liefert False, wenn das Band nicht läuft."""
        if not self.running:
            return False
        self.speed_set = round(float(kmh), 2)
        self._report_console(self._ms_speed(self.speed_set))
        return True

    def console_set_incline(self, pct: float) -> bool:
        """Wie console_set_speed, für die Steigung (0x2ADA `06 LL HH`, 0,1 %)."""
        if not self.running:
            return False
        self.incline_set = round(float(pct), 1)
        self._report_console(self._ms_incline(self.incline_set))
        return True

    def _report_console(self, status: bytes) -> None:
        if "status" in self.console_reports:
            self._notify(P.MACHINE_STATUS, status)
        if "data" in self.console_reports:
            self._notify(P.TREADMILL_DATA, self._treadmill_data())

    def console_start(self, kmh: float | None = None) -> bool:
        """Start an der Konsole des Geräts (Taste START, kein FTMS-Befehl der App): das Band läuft an. Liefert False, wenn
        es nicht in QSWaitForStart* steht - oder, wie am echten Gerät, nach dem FTMS-Init der App (Fernsteuerung) ignoriert
        wird (Band bleibt stehen), außer `console_start_after_init` ist gesetzt. Nur für Simulator und Tests."""
        if self.state not in P.SAFE_START_STATES:
            return False
        if self._inited and not self.console_start_after_init:
            log.info("Simulator: Start an der Konsole ignoriert (Fernsteuerung durch die App aktiv)")
            return False
        self.state = "QSRunningRC"
        self.speed_set = START_SPEED_KMH if kmh is None else round(float(kmh), 2)
        self.seconds = 0.0
        self.distance_m = 0.0
        self._notify(P.MACHINE_STATUS, bytes([0x04, 0x00]))
        self._notify(P.MACHINE_STATUS, self._ms_speed(self.speed_set))
        self._notify(P.MACHINE_STATUS, self._ms_incline(self.incline_set))
        return True

    def console_stop(self) -> bool:
        """Stopp an der Konsole des Geräts (Taste STOP, kein FTMS-Befehl der App): das Band läuft aus. False, wenn es
        nicht läuft."""
        if not self.running:
            return False
        self.state = "QSStoppingRC"
        self._stop_timer = 0.0
        self.speed_set = 0.0
        self._notify(P.MACHINE_STATUS, bytes([0x02, 0x01]))
        self._notify(P.MACHINE_STATUS, self._ms_speed(0.0))
        return True

    def start_running(self, speed_kmh: float = 3.0) -> None:
        """Gerät läuft bereits (z. B. nach Dienstneustart während eines Laufs); nur für Tests/Simulation."""
        self.state = "QSRunningRC"
        self.speed_set = self.meas_speed = float(speed_kmh)

    # ------------------------------------------------------------------ Hilfen
    def _spawn(self, coro) -> None:
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    def _notify(self, uuid: str, data: bytes) -> None:
        cb = self._subs.get(uuid)
        if self._connected and cb is not None:
            try:
                cb(None, bytearray(data))
            except Exception:           # noqa: BLE001
                log.exception("Fehler im Notify-Callback")

    @staticmethod
    def _ms_speed(v: float | None = None) -> bytes:
        return bytes([0x05]) + struct.pack("<H", int(round((v or 0.0) * 100)))

    @staticmethod
    def _ms_incline(v: float | None = None) -> bytes:
        return bytes([0x06]) + struct.pack("<h", int(round((v or 0.0) * 10)))

    @property
    def running(self) -> bool:
        return self.state.startswith("QSRunning")

    # ------------------------------------------------------------------ FTMS Control Point
    def _handle_ftms(self, d: bytes) -> None:
        op = d[0] if d else 0xFF
        if d == P.QZ_INIT:
            # wie am echten MyRun beobachtet: zweites Init auf derselben Verbindung -> OPERATION_FAILED
            self._indicate(0x00, 4 if self._inited else 1)
            self._inited = True
            return
        if self.require_init and not self._inited:
            self._indicate(op, 5)           # CONTROL_NOT_PERMITTED
            return
        res = 4
        if d == P.start_payload():
            if self.state in P.SAFE_START_STATES:
                self.state = "QSRunningRC"
                self.speed_set = START_SPEED_KMH
                self.seconds = 0.0
                self.distance_m = 0.0
                res = 1
                self._notify(P.MACHINE_STATUS, bytes([0x04, 0x00]))
                self._notify(P.MACHINE_STATUS, self._ms_speed(self.speed_set))
                self._notify(P.MACHINE_STATUS, self._ms_incline(self.incline_set))
        elif len(d) == 3 and op == P.OP_SET_SPEED:
            if self.running:
                self.speed_set = P.decode_speed_payload(d)
                res = 1
                self._notify(P.MACHINE_STATUS, self._ms_speed(self.speed_set))
        elif len(d) == 3 and op == P.OP_SET_INCLINE:
            if self.running:
                self.incline_set = P.decode_incline_payload(d)
                res = 1
                self._notify(P.MACHINE_STATUS, self._ms_incline(self.incline_set))
        elif d == P.stop_payload():
            if self.reject_next_stop:
                self.reject_next_stop = False
                res = 4
            else:
                res = 1
                if self.running:
                    self.state = "QSStoppingRC"
                    self._stop_timer = 0.0
                self.speed_set = 0.0
                self._notify(P.MACHINE_STATUS, bytes([0x02, 0x01]))
                self._notify(P.MACHINE_STATUS, self._ms_speed(0.0))
        else:
            res = 2                          # NOT_SUPPORTED
        self._indicate(op, res)

    def _indicate(self, op: int, res: int) -> None:
        async def go():
            await asyncio.sleep(self.ftms_latency_s)
            self._notify(P.FTMS_CP, bytes([0x80, op, res]))
        self._spawn(go())

    # ------------------------------------------------------------------ Textkanal
    def status_text(self) -> str:
        body = (f"SpeedSet: {self.speed_set:04.1f}, Gradient: {self.incline_set:04.1f}\r\n"
                f"MeasSpeed: {self.meas_speed:04.1f}, LastADCMeasGradient: {self.incline_meas:.1f}\r\n"
                f"ElevON: {int(abs(self.incline_set - self.incline_meas) > 0.05)}, "
                f"MotON:{int(self.meas_speed > 0.05)}\r\n"
                f"Active: {int(self.running)}, Distance: {int(self.distance_m):05d}\r\n"
                f"Seconds: {int(self.seconds):03d}\r\n"
                f"Kcal: {int(self.seconds * 0.04)}\r\n"
                f"ElevGain: 0\r\n"
                f"Status: {self.state}\r\n"
                f"SensDOWN:0, SensUP:0\r\n"
                f"SPM:000, Info:000")      # die letzten drei Ziffern sind die Prüfsumme
        return _frame("STATUS", body)

    def _reply_for(self, cmd: str) -> str:
        if cmd in SETUP_REPLIES:
            return SETUP_REPLIES[cmd]
        if cmd == "@FWVER#":
            return _frame("FWVER", self.firmware)
        if cmd == "@RERRORLOG#":
            body = "\r\n" + "".join(
                f"{i} {code} {date}\r\n" for i, (code, date) in enumerate(self.errorlog[:5]))
            return _frame("RERRORLOG", body)
        if cmd == "@STATUS#":
            return self.status_text()
        if cmd == "@RENC#":
            hz = int(self.meas_speed * 254.6)
            return _frame("RENC", f"{hz} Hz -> {self.meas_speed:.6f} km/h")
        if cmd == "@DUMPIO#":
            pwm = int(self.meas_speed * 1500)
            body = ("OUT EM_ENGAGE = 0\r\nOUT EM_POWENA = 1\r\nOUT EM_WATCHD = 1\r\n"
                    "OUT LK_SL_WRK = 1\r\nOUT ELEVAT_UP = 0\r\nOUT ELEV_DOWN = 0\r\n"
                    "IN  EM_STATUS = 1\r\nIN  LK_PW_ENABLE = 1\r\n"
                    f"IN  ACC_WK_SENSOR = {int(self.runner_detection)}\r\n"
                    "IN  UNFOLD_NC = 1\r\nIN  LOWKITENA = 1\r\nIN  LOWKITENB = 1\r\nIN  DSENSOR_B = 1\r\n"
                    f"IN  LK_ENABLE = 1\r\nPWM PWM_MOTOR = {pwm}\r\n")
            return _frame("DUMPIO", body)
        name = cmd.strip("@#").split(" ")[0]
        return f"!{name}:ERROR"                 # unbekannt: ohne Terminator '#'

    async def _handle_text(self, cmd: str) -> None:
        async with self._tg_lock:
            await asyncio.sleep(self.text_latency_s)
            if self.text_silence:
                return
            reply = self._reply_for(cmd)        # Zustand zum Zeitpunkt der Antwort
            if self.corrupt_replies_left > 0 and not reply.endswith(":ERROR"):
                self.corrupt_replies_left -= 1
                reply = self._corrupt(reply)
            data = reply.encode("latin-1")
            for i in range(0, len(data), 20):
                self._notify(P.TG_NOTIFY, data[i:i + 20])
                await asyncio.sleep(0.001)

    # ------------------------------------------------------------------ Physik
    def _treadmill_data(self) -> bytes:
        flags = 0x000C                  # Tempo, Gesamtstrecke, Steigung
        return (struct.pack("<H", flags) + struct.pack("<H", int(round(self.speed_set * 100)))
                + int(self.distance_m).to_bytes(3, "little")
                + struct.pack("<h", int(round(self.incline_set * 10))) + struct.pack("<h", 0))

    def _step(self, dt: float) -> None:
        if self.state == "QSRunningRC":
            target = self.speed_set
            if self.meas_speed < target:
                self.meas_speed = min(target, self.meas_speed + ACCEL_KMH_S * dt)
            else:
                self.meas_speed = max(target, self.meas_speed - DECEL_KMH_S * dt)
            self.seconds += dt
        elif self.state == "QSStoppingRC":
            self.meas_speed = max(0.0, self.meas_speed - DECEL_KMH_S * dt)
            if self.meas_speed <= 0.0:
                self._stop_timer += dt
                if self._stop_timer >= STOP_PAUSE_S:
                    self.state = "QSWaitForStartRC"
        else:       # Wartezustand oder Fehler: Band läuft aus
            self.meas_speed = max(0.0, self.meas_speed - 3.0 * DECEL_KMH_S * dt)
        self.distance_m += self.meas_speed / 3.6 * dt
        if self.incline_meas < self.incline_set:
            self.incline_meas = min(self.incline_set, self.incline_meas + INCLINE_PCT_S * dt)
        elif self.incline_meas > self.incline_set:
            self.incline_meas = max(self.incline_set, self.incline_meas - INCLINE_PCT_S * dt)

    async def _physics_loop(self) -> None:
        loop = asyncio.get_running_loop()
        last = loop.time()
        while True:
            await asyncio.sleep(TICK_S)
            now = loop.time()
            dt = (now - last) * self.time_scale
            last = now
            self._step(dt)
            self._tick_acc += dt
            if self._tick_acc >= 1.0:           # ca. 1 Hz (Simulationszeit)
                self._tick_acc = 0.0
                self._notify(P.TREADMILL_DATA, self._treadmill_data())


def sim_client_factory(device: SimulatedMyRunDevice):
    """client_factory für MyRunTreadmill: liefert immer dasselbe simulierte Gerät (auch bei Wiederverbindung)."""
    async def factory(_config, disconnected_callback):
        device.disconnected_callback = disconnected_callback
        return device
    return factory
