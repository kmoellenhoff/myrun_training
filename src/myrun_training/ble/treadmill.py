# SPDX-License-Identifier: EUPL-1.2
"""MyRunTreadmill: die einzige Laufband-Implementierung (echtes Gerät und Simulator).

Zwei getrennte Kanäle:
  * Textkanal (@...#, Byte für Byte): eine Anfrage nach der anderen (_text_lock).
  * FTMS Control Point (START/Tempo/Steigung/STOP): eigene Sperre (_ftms_lock). STOP wartet nie
    hinter dem Textkanal.
Jeder Schreibweg läuft durch die Whitelist (protocol.check_*), jeder Tempo-/Steigungsbefehl durch
den SafetyGuard. Der Not-Stopp-Schlüssel bleibt die eigentliche Sicherung."""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime

from ..config import TreadmillConfig
from ..errors import (CommandNotAllowed, CommandRejected, CorruptReply, LimitViolation, NotConnected,
                      StartNotAllowed)
from ..safety import GuardResult, SafetyGuard
from . import protocol as P
from .coordinator import BleCoordinator, get_coordinator

log = logging.getLogger("myrun_training.ble")

TEXT_TIMEOUT_S = 4.0
FTMS_TIMEOUT_S = 4.0
STATUS_MAX_AGE_S = 3.0
CORRUPT_WARN_EVERY_S = 30.0    # Rate-Limit der WARN-Meldung bei verworfenen Antworten (Trainingszeit)
STOP_PRIORITY_WAIT_S = 1.0
RECONNECT_RETRY_LATE_S = 5.0     # Abstand der Versuche nach Ablauf von reconnect_timeout_s
CONSOLE_WINDOW_S = 1.5           # so lange nach einem eigenen Befehl gelten gemeldete Sollwerte als dessen Quittung
CONSOLE_WINDOW_MIN_S = 0.1       # Untergrenze der (mit time_scale verkürzten) Frist
CONSOLE_EPS = {"speed": 0.05, "incline": 0.1}       # Mindestabweichung zum eigenen Sollwert (km/h bzw. %)


# --------------------------------------------------------------------------- Datentypen
@dataclass
class Telemetry:
    t: float = 0.0                      # clock() (monotonic)
    wallclock: str = ""                 # ISO-Zeit
    connected: bool = False
    state: str | None = None
    speed_set_kmh: float | None = None  # SOLLWERT (FTMS 0x2ACD / SpeedSet)
    speed_meas_kmh: float | None = None  # Ist-Tempo nur aus MeasSpeed (@STATUS#)
    incline_set_pct: float | None = None
    incline_meas_pct: float | None = None
    distance_m: float | None = None
    device_seconds: int | None = None
    fault: bool = False
    last_message: str | None = None
    status_age_s: float | None = None   # Alter des letzten gültigen @STATUS# (None: noch nie)
    corrupt_replies: int = 0            # Textantworten mit falscher Prüfsumme (verworfen), seit Dienststart

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PrepareReport:
    firmware: str | None = None
    errorlog: list[tuple[str, str]] = field(default_factory=list)
    state: str | None = None
    ready: bool = False
    messages: list[str] = field(default_factory=list)


@dataclass
class TreadmillEvent:
    kind: str       # fault, connection_lost, reconnected, reconnect_failed, limited, auto_stop,
                    # stop_failed, safety_key, console_setpoint
    message: str
    t: float = 0.0
    # Zusatzdaten `reconnected`: disconnected_s, belt_running, state, fault, stop_pending_sent;
    # `console_setpoint`: what ("speed"|"incline"), value, source ("0x2ADA"|"0x2ACD"), own (letzter eigener Sollwert)
    data: dict = field(default_factory=dict)


ClientFactory = Callable[[TreadmillConfig, Callable], "Awaitable | object"]


KNOWN_ADDRESS_TIMEOUT_S = 8.0   # Suche nach der gemerkten Adresse: ein anwesendes Band wirbt in wenigen Sekunden


async def default_client_factory(config: TreadmillConfig, disconnected_callback, store=None):
    """Sucht das Laufband und liefert einen noch nicht verbundenen BleakClient.

    Reihenfolge: Adresse aus config.toml (hat immer Vorrang, es wird nichts gemerkt) -> gemerkte Adresse
    (`store`, kürzerer Timeout) -> Suche nach dem Namensteil. Wird per Namen gefunden und steht keine Adresse in
    config.toml, wird die Adresse gemerkt bzw. aktualisiert. Die Gesamtdauer bleibt bei etwa `connect_timeout_s`:
    die gemerkte Adresse bekommt höchstens die Hälfte davon (max. KNOWN_ADDRESS_TIMEOUT_S), die Namenssuche den Rest."""
    from bleak import BleakClient, BleakScanner      # erst bei Bedarf (Tests/Simulator ohne Adapter)

    timeout = float(config.connect_timeout_s)
    name_timeout = timeout
    dev = None
    if config.address:
        dev = await BleakScanner.find_device_by_address(config.address, timeout=timeout)
        remember = False
    else:
        remember = store is not None
        known = store.load() if store is not None else None
        if known is not None:
            t_known = min(KNOWN_ADDRESS_TIMEOUT_S, timeout / 2)
            dev = await BleakScanner.find_device_by_address(known.address, timeout=t_known)
            if dev is None:
                log.info("Gemerkte Adresse %s nicht gefunden - suche per Namen", known.address)
                name_timeout = max(timeout - t_known, 1.0)
    if dev is None:
        needle = config.name.lower()
        dev = await BleakScanner.find_device_by_filter(
            lambda d, ad: needle in (d.name or ad.local_name or "").lower(), timeout=name_timeout)
        if dev is not None and remember:
            known = store.load()
            if known is None or known.address != dev.address:
                store.save(dev.address, dev.name or config.name)
    if dev is None:
        raise NotConnected("MyRun nicht gefunden (eingeschaltet? andere BLE-Apps getrennt?)")
    return BleakClient(dev, disconnected_callback=disconnected_callback, timeout=timeout)


# --------------------------------------------------------------------------- Laufband
class MyRunTreadmill:
    def __init__(self, config: TreadmillConfig, guard: SafetyGuard,
                 client_factory: ClientFactory | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 time_scale: float = 1.0, coordinator: BleCoordinator | None = None):
        self.config = config
        self._coordinator = coordinator or get_coordinator()
        self.guard = guard
        self._factory = client_factory or default_client_factory
        self._clock = clock
        self.time_scale = float(time_scale)

        self._client = None
        self._connected = False
        self._closing = False
        self._reconnecting = False
        self._text_lock = asyncio.Lock()
        self._ftms_lock = asyncio.Lock()
        self._asm = P.FrameAssembler()
        self._corrupt_replies = 0
        self._corrupt_warned_at: float | None = None
        self._frames: asyncio.Queue = asyncio.Queue()
        self._pending: dict[int, deque] = {}
        self._poll_task: asyncio.Task | None = None
        self._reconnect_task: asyncio.Task | None = None

        self._status: P.StatusInfo | None = None
        self._status_at: float | None = None        # Cache-Zeitpunkt (wird nach START/STOP verworfen)
        self._valid_status_at: float | None = None  # letzter gültiger Status (nie verworfen)
        self._stale = False
        self._watch_task: asyncio.Task | None = None
        self._fault = False
        self._stop_seq = 0          # zählt STOP-Anforderungen (Schutz vor Wettlauf START/STOP)
        self._lost_at: float | None = None      # Zeitpunkt des Verbindungsverlusts (clock), None: keine Trennung
        self._stop_pending = False  # während der Trennung angeforderter, unbestätigter STOP (wird nachgeholt)
        self._initialized = False   # FTMS-Init + Setup auf DIESER Verbindung erledigt (neue Verbindung: False)
        self.errorlog_at_start: list[tuple[str, str]] | None = None
        # Erkennung von Sollwertänderungen an der Konsole (siehe _note_reported)
        self._own_inflight = 0                      # eigene Tempo-/Steigungs-/START-/STOP-Befehle unterwegs
        self._own_cmd_t: float | None = None        # Zeitpunkt des Endes des letzten eigenen Befehls
        self._own_set: dict[str, float | None] = {"speed": None, "incline": None}      # zuletzt bestätigter eigener Sollwert
        self._reported: dict[str, float | None] = {"speed": None, "incline": None}     # zuletzt gemeldeter Sollwert

        self.telemetry = Telemetry()
        self._subscribers: list[asyncio.Queue] = []
        self._listeners: list[Callable[[TreadmillEvent], None]] = []
        self._touch()

    # ------------------------------------------------------------------ Hilfen
    async def _sleep(self, seconds: float) -> None:
        """Eigene Wartezeiten (nicht BLE-Timeouts) werden mit time_scale verkürzt."""
        await asyncio.sleep(seconds / self.time_scale)

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def stop_seq(self) -> int:
        """Zähler der STOP-Anforderungen (zum Erkennen eines STOP während eines Verbindungsaufbaus)."""
        return self._stop_seq

    @property
    def link_recovering(self) -> bool:
        """Die Wiederverbindung nach einem Verbindungsverlust läuft (oder ist noch offen)."""
        return self._reconnecting or (self._lost_at is not None and not self._closing)

    @property
    def stop_pending(self) -> bool:
        """Ein während einer Trennung angeforderter STOP wartet auf die Wiederverbindung."""
        return self._stop_pending

    @property
    def fault(self) -> bool:
        return self._fault

    @property
    def status_age_s(self) -> float | None:
        """Alter des letzten gültigen @STATUS# in Sekunden (None, wenn noch nie einer vorlag)."""
        return None if self._valid_status_at is None else self._clock() - self._valid_status_at

    @property
    def status_stale_after_s(self) -> float:
        """Schwelle für `status_stale`: das Größere aus `status_stale_s` (Standard 15 s) und
        3 x status_interval_s, jeweils mit time_scale (Entscheidung des Nutzers 05.12.2026)."""
        return max(self.config.status_stale_s, 3.0 * self.config.status_interval_s) / self.time_scale

    @property
    def status_is_stale(self) -> bool:
        """True, solange `status_stale` gemeldet ist und noch kein gültiger Status folgte."""
        return self._stale

    @property
    def last_status(self) -> P.StatusInfo | None:
        return self._status

    # ------------------------------------------------------------------ Telemetrie und Ereignisse
    def _touch(self, **changes) -> None:
        self.telemetry = replace(
            self.telemetry, t=self._clock(), wallclock=datetime.now().isoformat(timespec="milliseconds"),
            connected=self._connected, fault=self._fault, status_age_s=self.status_age_s,
            corrupt_replies=self._corrupt_replies, **changes)
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(self.telemetry)

    def subscribe(self) -> asyncio.Queue:
        """Queue mit Telemetry-Schnappschüssen (bei jeder Änderung; ältere werden bei Überlauf verworfen)."""
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self._subscribers:
            self._subscribers.remove(q)

    def add_listener(self, cb: Callable[[TreadmillEvent], None]) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[TreadmillEvent], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _emit(self, kind: str, message: str, **data) -> None:
        log.info("Ereignis %s: %s", kind, message)
        ev = TreadmillEvent(kind, message, self._clock(), dict(data))
        for cb in list(self._listeners):
            try:
                cb(ev)
            except Exception:        # noqa: BLE001 - Listener dürfen das Laufband nie stören
                log.exception("Fehler im Ereignis-Listener")

    def _apply_status(self, info: P.StatusInfo) -> None:
        self._status = info
        self._status_at = self._valid_status_at = self._clock()
        if self._stale:
            self._stale = False
            self._emit("status_ok", "Status-Antworten kommen wieder")
        ch: dict = {"state": info.state}
        if info.speed_set is not None:
            ch["speed_set_kmh"] = info.speed_set
        if info.meas_speed is not None:
            ch["speed_meas_kmh"] = info.meas_speed
        if info.last_adc_gradient is not None:
            ch["incline_meas_pct"] = info.last_adc_gradient
        if info.distance_m is not None:
            ch["distance_m"] = float(info.distance_m)
        if info.seconds is not None:
            ch["device_seconds"] = info.seconds
        if info.fault and not self._fault:
            self._fault = True
            self._touch(**ch)
            self._emit("fault", f"Hardwarefehler gemeldet (Status {info.state}); Tempo-/Steigungsbefehle gesperrt")
            return
        self._touch(**ch)

    # ------------------------------------------------------------------ Notifications
    def _on_tg_notify(self, _sender, data) -> None:
        for frame in self._asm.feed(bytes(data)):
            self._frames.put_nowait(frame)

    def _on_ftms_cp(self, _sender, data) -> None:
        d = bytes(data)
        resp = P.parse_ftms_response(d)
        if resp is None:
            log.debug("FTMS CP unbekannt: %s", d.hex(" "))
            return
        op, res = resp
        q = self._pending.get(op)
        if q:
            fut = q.popleft()
            if not fut.done():
                fut.set_result(res)
        else:
            log.debug("FTMS CP ohne wartenden Befehl: %s", d.hex(" "))

    def _on_treadmill_data(self, _sender, data) -> None:
        dec = P.decode_treadmill_data(bytes(data))
        ch = {}
        if "speed_kmh" in dec:
            ch["speed_set_kmh"] = dec["speed_kmh"]       # Sollwert, keine Messung
        if "incline_pct" in dec:
            ch["incline_set_pct"] = dec["incline_pct"]
        if ch:
            self._touch(**ch)
            if "speed_kmh" in dec:
                self._note_reported("speed", dec["speed_kmh"], "0x2ACD")
            if "incline_pct" in dec:
                self._note_reported("incline", dec["incline_pct"], "0x2ACD")

    def _on_machine_status(self, _sender, data) -> None:
        dec = P.decode_machine_status(bytes(data))
        if not dec:
            return
        ch: dict = {"last_message": dec["name"]}
        if "speed_kmh" in dec:
            ch["speed_set_kmh"] = dec["speed_kmh"]
        if "incline_pct" in dec:
            ch["incline_set_pct"] = dec["incline_pct"]
        self._touch(**ch)
        if "speed_kmh" in dec:
            self._note_reported("speed", dec["speed_kmh"], "0x2ADA")
        if "incline_pct" in dec:
            self._note_reported("incline", dec["incline_pct"], "0x2ADA")
        if dec["opcode"] == 0x03:
            self._emit("safety_key", "Gerät meldet: gestoppt durch Sicherheitsschlüssel")

    # ------------------------------------------------------------------ Sollwerte, die nicht von uns stammen
    def _own_window_s(self) -> float:
        return max(CONSOLE_WINDOW_MIN_S, CONSOLE_WINDOW_S / self.time_scale)

    def _own_busy(self) -> bool:
        """Eigener Befehl unterwegs oder gerade erst beendet: gemeldete Sollwerte sind dessen Quittung."""
        if self._own_inflight > 0:
            return True
        return self._own_cmd_t is not None and self._clock() - self._own_cmd_t < self._own_window_s()

    def _own_begin(self) -> None:
        self._own_inflight += 1

    def _own_end(self) -> None:
        self._own_inflight = max(0, self._own_inflight - 1)
        self._own_cmd_t = self._clock()

    def _own_forget(self) -> None:
        """START/STOP/neue Verbindung: das Gerät setzt eigene Sollwerte; es gibt keinen eigenen Wert zum Vergleichen."""
        self._own_set = {"speed": None, "incline": None}

    def _note_reported(self, what: str, value: float, source: str) -> None:
        """Verarbeitet einen vom Gerät gemeldeten Sollwert (0x2ADA oder 0x2ACD). Meldet `console_setpoint` nur,
        wenn der Wert sich gegenüber der letzten Meldung geändert hat (Flanke), vom letzten eigenen Sollwert um
        mindestens CONSOLE_EPS abweicht und kein eigener Befehl unterwegs ist oder weniger als die Frist zurückliegt.
        Alles andere (Quittungen, die 1-Hz-Wiederholung in 0x2ACD, START/STOP-Meldungen) setzt nur die Basis."""
        prev = self._reported[what]
        self._reported[what] = value
        own = self._own_set[what]
        if own is None or self._own_busy() or prev is None or abs(value - prev) < 1e-6:
            return
        if abs(value - own) < CONSOLE_EPS[what] - 1e-9:
            return
        unit = "km/h" if what == "speed" else "%"
        self._emit("console_setpoint", f"Konsole: {'Tempo' if what == 'speed' else 'Steigung'} {value:g} {unit}",
                   what=what, value=value, source=source, own=own)

    # ------------------------------------------------------------------ Verbindung
    async def _open_client(self) -> None:
        # Scan und Verbindungsaufbau gehören zusammen und laufen nie parallel zu einem HF-Scan/-Verbindungsaufbau
        async with self._coordinator.operation("Laufband verbinden", priority=True):
            client = self._factory(self.config, self._on_disconnected)
            if inspect.isawaitable(client):
                client = await client
            await asyncio.wait_for(client.connect(), float(self.config.connect_timeout_s))
        self._client = client
        self._initialized = False
        self._asm.reset()
        while not self._frames.empty():
            self._frames.get_nowait()
        # Abos: Textkanal und FTMS CP sind Pflicht und stehen VOR dem ersten Schreiben.
        try:
            await client.start_notify(P.TG_NOTIFY, self._on_tg_notify)
            await client.start_notify(P.FTMS_CP, self._on_ftms_cp)
        except BaseException:
            await self._safe_disconnect(client)
            self._client = None
            raise
        for uuid, cb in ((P.TREADMILL_DATA, self._on_treadmill_data),
                         (P.MACHINE_STATUS, self._on_machine_status)):
            try:
                await client.start_notify(uuid, cb)
            except Exception as e:      # noqa: BLE001 - best effort
                log.warning("Abo %s fehlgeschlagen: %s", uuid, e)
        self._connected = True
        self._own_forget()
        self._reported = {"speed": None, "incline": None}
        self._touch()

    @staticmethod
    async def _safe_disconnect(client) -> None:
        try:
            await asyncio.wait_for(client.disconnect(), 3.0)
        except Exception as e:          # noqa: BLE001
            log.debug("Trennen fehlgeschlagen: %s", e)

    async def connect(self) -> None:
        self._closing = False
        self._lost_at = None
        self._stop_pending = False
        await self._open_client()
        log.info("Verbunden mit %s", getattr(self._client, "name", None) or "MyRun")

    async def disconnect(self) -> None:
        self._closing = True
        for t in (self._poll_task, self._reconnect_task, self._watch_task):
            if t is not None and t is not asyncio.current_task():
                t.cancel()
        for t in (self._poll_task, self._reconnect_task, self._watch_task):
            if t is not None and t is not asyncio.current_task():
                try:
                    await t
                except (asyncio.CancelledError, Exception):     # noqa: BLE001
                    pass
        self._poll_task = self._reconnect_task = self._watch_task = None
        self._fail_pending(NotConnected("getrennt"))
        client, self._client = self._client, None
        self._connected = False
        self._coordinator.set_priority_offline(False)
        if client is not None:
            await self._safe_disconnect(client)
        self._touch()

    def _on_disconnected(self, client=None) -> None:
        if self._closing or (client is not None and client is not self._client):
            return
        self._connection_lost("Verbindung getrennt (Callback)")

    def _fail_pending(self, exc: Exception) -> None:
        for q in self._pending.values():
            while q:
                fut = q.popleft()
                if not fut.done():
                    fut.set_exception(exc)
        self._frames.put_nowait(None)      # weckt einen wartenden Textbefehl

    def _connection_lost(self, reason: str) -> None:
        if self._closing or self._reconnecting:
            return
        if not self._connected:
            return
        self._connected = False
        self._lost_at = self._clock()
        self._coordinator.set_priority_offline(True)    # HF-Gurt macht keine Versuche, bis wieder verbunden
        self._touch()
        self._fail_pending(NotConnected(reason))
        self._emit("connection_lost", f"{reason}; Wiederverbindung wird versucht")
        self._reconnect_task = asyncio.get_running_loop().create_task(self._reconnect())

    def _link_error(self, exc: Exception) -> NotConnected:
        log.warning("Schreib-/Verbindungsfehler: %s: %s", type(exc).__name__, exc)
        self._connection_lost(f"Schreibfehler ({type(exc).__name__})")
        return NotConnected(f"Verbindung gestört: {exc}")

    def _require_client(self):
        if not self._connected or self._client is None:
            raise NotConnected("Keine Verbindung zum Laufband")
        return self._client

    async def _reconnect(self) -> None:
        self._reconnecting = True
        deadline = self._clock() + float(self.config.reconnect_timeout_s)
        old, self._client = self._client, None
        if old is not None:
            await self._safe_disconnect(old)
        try:
            attempt = 0
            alarmed = False
            while not self._closing:
                attempt += 1
                try:
                    await self._open_client()
                    await self._init_device()
                    info = await self._poll_status(retry=True)
                except asyncio.CancelledError:
                    raise
                except Exception as e:       # noqa: BLE001
                    log.info("Wiederverbindung Versuch %d fehlgeschlagen: %s: %s", attempt, type(e).__name__, e)
                    self._connected = False
                    client, self._client = self._client, None
                    if client is not None:
                        await self._safe_disconnect(client)
                    if not alarmed and self._clock() >= deadline:
                        alarmed = True
                        self._touch()
                        self._emit("reconnect_failed",
                                   f"Keine Wiederverbindung nach {self.config.reconnect_timeout_s:g} s - "
                                   "Band physisch prüfen (Not-Stopp-Schlüssel)! "
                                   "Versuche laufen im Hintergrund weiter.")
                    await self._sleep(RECONNECT_RETRY_LATE_S if alarmed else 1.0)
                    continue
                break
            else:
                return
            self._coordinator.set_priority_offline(False)
            running = info.running or (info.meas_speed or 0.0) > P.BELT_THRESHOLD_KMH
            lost_at, self._lost_at = self._lost_at, None
            disconnected_s = 0.0 if lost_at is None else max(0.0, (self._clock() - lost_at) * self.time_scale)
            pending = self._stop_pending
            policy_stop = self.config.on_reconnect == "stop" and running and not pending
            data = dict(disconnected_s=round(disconnected_s, 1), belt_running=bool(running), state=info.state,
                        fault=bool(info.fault), stop_pending_sent=pending)
            self._reconnecting = False
            msg = f"Verbindung nach {disconnected_s:.0f} s wiederhergestellt"
            if pending:
                # Ein während der Trennung angeforderter STOP wird immer gesendet (vor dem Ereignis), nie ein Befehl sonst.
                log.warning("STOP wurde während der Trennung angefordert: wird jetzt gesendet")
                ok = await self.stop()
                if ok:
                    self._stop_pending = False
                self._emit("reconnected", msg, **data)
                if not ok:
                    self._emit("stop_failed", "STOP nach Wiederverbindung nicht bestätigt - Band physisch prüfen")
                return
            self._emit("reconnected", msg, **data)
            if policy_stop:
                self._emit("auto_stop", "Band läuft nach Verbindungsverlust: STOP (on_reconnect = \"stop\")")
                ok = await self.stop()
                if not ok:
                    self._emit("stop_failed", "STOP nach Wiederverbindung nicht bestätigt - Band physisch prüfen")
        finally:
            self._reconnecting = False

    # ------------------------------------------------------------------ Textkanal
    async def _text_cmd(self, cmd: str, timeout: float | None = None) -> str:
        P.check_text_command(cmd)
        timeout = TEXT_TIMEOUT_S if timeout is None else timeout
        async with self._text_lock:
            client = self._require_client()
            self._asm.reset()
            while not self._frames.empty():
                self._frames.get_nowait()
            try:
                for b in cmd.encode("ascii"):
                    await client.write_gatt_char(P.TG_WRITE, bytes([b]), response=True)
                    if self.config.byte_delay:
                        await asyncio.sleep(self.config.byte_delay)
            except NotConnected:
                raise
            except Exception as e:      # noqa: BLE001
                raise self._link_error(e) from e
            try:
                frame = await asyncio.wait_for(self._frames.get(), timeout)
            except asyncio.TimeoutError:
                part = self._asm.partial()
                self._asm.reset()
                raise TimeoutError(f"Keine Antwort auf {cmd} (Teilantwort: {part!r})") from None
            if frame is None:
                raise NotConnected("Verbindung während {cmd} verloren".format(cmd=cmd))
            reply = frame.decode("latin-1", "replace").strip()
            if P.frame_checksum_ok(reply) is False:       # None (keine Prüfsumme, z. B. :ERROR) wird angenommen
                self._note_corrupt(cmd, reply)
                raise CorruptReply(f"Antwort auf {cmd} mit falscher Prüfsumme verworfen (Übertragungsfehler)")
            return reply

    def _note_corrupt(self, cmd: str, reply: str) -> None:
        self._corrupt_replies += 1
        log.debug("Verworfene Antwort auf %s (Prüfsumme falsch): %r", cmd, reply)
        now = self._clock()
        if self._corrupt_warned_at is None or (now - self._corrupt_warned_at) * self.time_scale >= CORRUPT_WARN_EVERY_S:
            self._corrupt_warned_at = now
            log.warning("Antwort auf %s mit falscher Prüfsumme verworfen (bisher %d)", cmd, self._corrupt_replies)
        self._touch()

    async def _text_cmd_retry(self, cmd: str) -> str:
        """Wie _text_cmd, liest nach einer beschädigten Antwort einmal sofort neu (dann Fehler)."""
        try:
            return await self._text_cmd(cmd)
        except CorruptReply:
            return await self._text_cmd(cmd)

    async def _poll_status(self, retry: bool = False) -> P.StatusInfo:
        reply = await (self._text_cmd_retry if retry else self._text_cmd)("@STATUS#")
        info = P.parse_status(reply)
        if info.state is None:
            raise TimeoutError("@STATUS# ohne auswertbaren Zustand")
        self._apply_status(info)
        return info

    async def _poll_loop(self) -> None:
        failures = 0
        while not self._closing:
            await self._sleep(self.config.status_interval_s)
            if not self._connected or self._reconnecting:
                continue
            try:
                await self._poll_status()
                failures = 0
            except asyncio.CancelledError:
                raise
            except NotConnected:
                pass
            except CorruptReply:
                failures += 1           # schon (rate-limitiert) in _note_corrupt gemeldet; nächster Zyklus liest neu
            except Exception as e:      # noqa: BLE001
                failures += 1
                log.warning("Status-Abfrage fehlgeschlagen (%d): %s", failures, e)

    async def _watch_loop(self) -> None:
        """Meldet `status_stale` (einmal je Episode), wenn der letzte gültige Status zu alt ist,
        obwohl die Verbindung besteht. Grundlage für den Watchdog der Engine."""
        while not self._closing:
            await self._sleep(1.0)
            age = self.status_age_s
            if not self._connected or self._reconnecting or age is None:
                continue
            if age > self.status_stale_after_s and not self._stale:
                self._stale = True
                self._touch()
                self._emit("status_stale",
                           f"Kein gültiger Status seit {age * self.time_scale:.0f} s trotz Verbindung "
                           "(Textkanal hängt?) - Band physisch prüfen")

    async def _init_device(self) -> None:
        res = await self._ftms(P.QZ_INIT)
        if res == P.RESULT_OPERATION_FAILED:
            # Am echten MyRun beobachtet (29.11.2026): Ein zweites Init auf derselben Verbindung wird mit 80 00 04
            # beantwortet. myrun_diagnostics und qdomyos-zwift werten die Antwort gar nicht aus. Weiter mit dem
            # Setup; ob die Steuerung wirklich geht, zeigen die Quittungen von START/Tempo/STOP.
            log.warning("FTMS-Init mit OPERATION_FAILED beantwortet (vermutlich schon initialisiert) - Setup wird fortgesetzt")
        elif res != P.RESULT_SUCCESS:
            raise CommandRejected(f"FTMS-Init nicht bestätigt ({P.ftms_result_name(res)})", 0, res)
        await self._sleep(0.8)
        for cmd in P.SETUP:
            try:
                reply = await self._text_cmd(cmd)
            except CorruptReply:
                continue            # Befehl kam an (Antwort da, nur beschädigt); Setup-Befehle sind wiederholbar, aber nicht nötig
            if ":ERROR" in reply:
                log.warning("Setup %s mit Fehler beantwortet: %r", cmd, reply)
        self._initialized = True

    async def prepare(self) -> PrepareReport:
        self._require_client()
        rep = PrepareReport()
        if not self._initialized:          # pro Verbindung nur einmal (zweites Init lehnt das MyRun ab)
            await self._init_device()
        rep.firmware = P.parse_fwver(await self._text_cmd_retry("@FWVER#"))
        rep.errorlog = P.parse_errorlog(await self._text_cmd_retry("@RERRORLOG#"))
        self.errorlog_at_start = list(rep.errorlog)
        info = await self._poll_status(retry=True)
        rep.state = info.state
        if not info.fault:
            self._fault = False
            self._touch()
        rep.ready = info.state in P.SAFE_START_STATES and not info.fault
        if info.fault:
            rep.messages.append("Gerät meldet Hardwarefehler (QSHardwareFault)")
        elif not rep.ready:
            rep.messages.append(f"Zustand {info.state}: START derzeit nicht möglich")
        if self._poll_task is None or self._poll_task.done():
            self._poll_task = asyncio.get_running_loop().create_task(self._poll_loop())
        if self._watch_task is None or self._watch_task.done():
            self._watch_task = asyncio.get_running_loop().create_task(self._watch_loop())
        return rep

    async def refresh_status(self) -> P.StatusInfo:
        """Liest `@STATUS#` frisch (reiner Lesebefehl)."""
        self._require_client()
        return await self._poll_status(retry=True)

    async def read_errorlog(self) -> list[tuple[str, str]]:
        return P.parse_errorlog(await self._text_cmd_retry("@RERRORLOG#"))

    def new_errorlog_entries(self, current: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """Einträge in `current`, die seit prepare() hinzugekommen sind."""
        return P.new_errorlog_entries(self.errorlog_at_start or [], current)

    # ------------------------------------------------------------------ FTMS Control Point
    def _check_ftms_policy(self, payload: bytes) -> None:
        """Letzte Sperre direkt vor dem Schreiben: Whitelist, Grenzen, Fehlerzustand."""
        P.check_ftms_payload(payload)
        op = payload[0]
        if self._fault and op in (P.OP_SET_SPEED, P.OP_SET_INCLINE, P.OP_START):
            raise CommandNotAllowed("Hardwarefehler: nur STOP ist erlaubt")
        if op == P.OP_SET_SPEED:
            v = P.decode_speed_payload(payload)
            try:
                g = self.guard.check_speed(v)
            except LimitViolation as e:
                raise CommandNotAllowed(str(e)) from e
            if g.clamped:
                raise CommandNotAllowed(f"Tempo {v:.2f} km/h über der Grenze")
        elif op == P.OP_SET_INCLINE:
            v = P.decode_incline_payload(payload)
            if self.guard.check_incline(v, True).clamped:
                raise CommandNotAllowed(f"Steigung {v:.1f} % außerhalb der Grenzen")

    async def _ftms(self, payload: bytes, *, priority: bool = False,
                    timeout: float = FTMS_TIMEOUT_S, stop_seq: int | None = None) -> int | None:
        """Schreibt auf den Control Point und wartet auf die Indication 80 <op> <res>.
        Liefert den Ergebniscode (1 = SUCCESS) oder None (kein ACK). priority=True (STOP) wartet
        höchstens kurz auf die FTMS-Sperre und nie auf den Textkanal.
        stop_seq: Wert von _stop_seq beim Beginn des Befehls; hat sich der Zähler bis unmittelbar vor dem
        Schreiben geändert (STOP angefordert), wird nichts gesendet."""
        self._check_ftms_policy(payload)
        got = False
        if priority:
            end = time.monotonic() + STOP_PRIORITY_WAIT_S
            while self._ftms_lock.locked() and time.monotonic() < end:
                await asyncio.sleep(0.02)
            if self._ftms_lock.locked():
                log.warning("FTMS-Sperre belegt; %s wird trotzdem gesendet", payload.hex(" "))
            else:
                await self._ftms_lock.acquire()
                got = True
        else:
            await self._ftms_lock.acquire()
            got = True
        try:
            client = self._require_client()
            if stop_seq is not None and stop_seq != self._stop_seq:
                if payload[0] == P.OP_START:
                    raise StartNotAllowed("STOP während des Starts angefordert – START nicht gesendet")
                raise CommandNotAllowed("STOP angefordert – Befehl nicht gesendet")
            fut = asyncio.get_running_loop().create_future()
            self._pending.setdefault(payload[0], deque()).append(fut)
            log.debug("FTMS TX %s", payload.hex(" "))
            try:
                await client.write_gatt_char(P.FTMS_CP, payload, response=True)
            except Exception as e:      # noqa: BLE001
                self._discard_pending(payload[0], fut)
                raise self._link_error(e) from e
            try:
                res = await asyncio.wait_for(fut, timeout)
            except asyncio.TimeoutError:
                self._discard_pending(payload[0], fut)
                log.warning("FTMS %s: keine Antwort", payload.hex(" "))
                return None
            log.debug("FTMS RX op=%02x %s", payload[0], P.ftms_result_name(res))
            return res
        finally:
            if got:
                self._ftms_lock.release()

    def _discard_pending(self, op: int, fut) -> None:
        q = self._pending.get(op)
        if q and fut in q:
            q.remove(fut)

    def _require_command_allowed(self) -> None:
        if self._fault:
            raise CommandNotAllowed("Hardwarefehler gemeldet: nur STOP ist erlaubt")
        self._require_client()

    async def _belt_running(self) -> bool:
        age = None if self._status_at is None else self._clock() - self._status_at
        if self._status is None or age is None or age > STATUS_MAX_AGE_S:
            await self._poll_status(retry=True)
        s = self._status
        return bool(s and s.running and (s.meas_speed or 0.0) > P.BELT_THRESHOLD_KMH)

    # ------------------------------------------------------------------ Befehle
    async def start(self) -> None:
        seq = self._stop_seq
        self._require_command_allowed()
        if self.guard.limits.max_speed_kmh < 1.2:
            raise StartNotAllowed("Anlauftempo des Geräts (ca. 1,2 km/h) liegt über der Tempo-Grenze")
        info = await self._poll_status(retry=True)
        if info.fault:
            raise CommandNotAllowed("Hardwarefehler gemeldet: START nicht möglich")
        if info.state not in P.SAFE_START_STATES:
            raise StartNotAllowed(f"START nur im Zustand QSWaitForStart* möglich (aktuell {info.state})")
        self._own_begin()
        self._own_forget()
        try:
            res = await self._ftms(P.start_payload(), stop_seq=seq)
        finally:
            self._own_end()
        if seq != self._stop_seq:
            # STOP kam, nachdem START geschrieben wurde: Band könnte anlaufen -> sofort noch einmal STOP
            log.warning("STOP während START angefordert: sende STOP erneut")
            await self.stop()
            raise StartNotAllowed("STOP während des Starts angefordert – Band erneut gestoppt")
        if res != P.RESULT_SUCCESS:
            raise CommandRejected(f"START abgelehnt ({P.ftms_result_name(res)})", P.OP_START, res)
        self._status_at = None      # Zustand hat sich geändert: nächster Status-Bedarf liest frisch

    async def set_speed(self, kmh: float) -> GuardResult:
        seq = self._stop_seq
        self._require_command_allowed()
        g = self.guard.check_speed(kmh)
        if g.clamped:
            self._emit("limited", g.reason or "Tempo begrenzt")
        self._own_begin()
        try:
            res = await self._ftms(P.speed_payload(g.value), stop_seq=seq)
        finally:
            self._own_end()
        if res != P.RESULT_SUCCESS:
            raise CommandRejected(f"Tempo {g.value:.2f} km/h abgelehnt ({P.ftms_result_name(res)})",
                                  P.OP_SET_SPEED, res)
        self._own_set["speed"] = round(g.value, 2)
        self._touch(speed_set_kmh=g.value)
        return g

    async def set_incline(self, pct: float) -> GuardResult:
        seq = self._stop_seq
        self._require_command_allowed()
        running = await self._belt_running()
        g = self.guard.check_incline(pct, running)
        if g.clamped:
            self._emit("limited", g.reason or "Steigung begrenzt")
        self._own_begin()
        try:
            res = await self._ftms(P.incline_payload(g.value), stop_seq=seq)
        finally:
            self._own_end()
        if res != P.RESULT_SUCCESS:
            raise CommandRejected(f"Steigung {g.value:.1f} % abgelehnt ({P.ftms_result_name(res)})",
                                  P.OP_SET_INCLINE, res)
        self._own_set["incline"] = round(g.value, 1)
        self._touch(incline_set_pct=g.value)
        return g

    def believed_running(self) -> bool:
        """Läuft das Band (nach letztem Status)? Unbekannt zählt vorsichtshalber als laufend."""
        s = self._status
        if s is None:
            return True         # unbekannt: vorsichtshalber wie laufend behandeln
        return s.running or (s.meas_speed or 0.0) > P.BELT_THRESHOLD_KMH

    async def stop(self) -> bool:
        """STOP. Zuerst Steigung 0 (wenn gesetzt und Band läuft; Fehler ignoriert), dann 08 01.
        Bei Nicht-SUCCESS einmal Init und STOP erneut. True nur bei SUCCESS.
        Wartet nie auf den Textkanal. Ein Software-STOP ersetzt nie den physischen Stopp."""
        self._stop_seq += 1         # als Erstes, vor jedem await
        self._own_forget()          # STOP-Meldungen (Tempo 0) sind keine Konsoleneingabe
        self._own_begin()
        try:
            return await self._stop_impl()
        finally:
            self._own_end()

    async def _stop_impl(self) -> bool:
        if not self._connected or self._client is None:
            if self._lost_at is not None:
                self._stop_pending = True       # wird nach der Wiederverbindung immer gesendet
            log.error("STOP nicht möglich: keine Verbindung - Band physisch prüfen")
            return False
        inc = self.telemetry.incline_set_pct
        if inc not in (None, 0.0) and self.believed_running():
            try:
                g = self.guard.check_incline(0.0, True)
                await self._ftms(P.incline_payload(g.value), priority=True, timeout=2.0)
            except Exception as e:      # noqa: BLE001 - Fehler ignorieren, STOP geht vor
                log.warning("Steigung 0 vor STOP fehlgeschlagen (ignoriert): %s", e)
        res = None
        try:
            res = await self._ftms(P.stop_payload(), priority=True)
            if res != P.RESULT_SUCCESS and self._connected:
                log.warning("STOP ohne SUCCESS (%s): Init und STOP erneut", P.ftms_result_name(res))
                await self._ftms(P.QZ_INIT, priority=True)
                await self._sleep(0.2)
                res = await self._ftms(P.stop_payload(), priority=True)
        except NotConnected:
            log.error("Verbindung beim STOP verloren")
        except Exception as e:          # noqa: BLE001
            log.error("STOP fehlgeschlagen: %s: %s", type(e).__name__, e)
        ok = res == P.RESULT_SUCCESS
        self._status_at = None
        if ok:
            self._stop_pending = False
        elif self._lost_at is not None and (not self._connected or self._reconnecting):
            self._stop_pending = True           # Verbindung brach beim STOP ab: nach Wiederverbindung nachholen
        if ok:
            log.info("STOP bestätigt - Band physisch prüfen")
        else:
            log.error("STOP NICHT bestätigt (%s) - Band physisch prüfen, Not-Stopp-Schlüssel ziehen!",
                      P.ftms_result_name(res))
        return ok
