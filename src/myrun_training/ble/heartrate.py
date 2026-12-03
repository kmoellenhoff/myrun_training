# SPDX-License-Identifier: EUPL-1.2
"""Herzfrequenz per BLE (Heart Rate Service 0x180D): Parser, Scan und HeartRateMonitor.

Die HF ist reine Anzeige/Aufzeichnung und steuert nichts am Laufband. Fehler des Gurts werden nur geloggt
und als Ereignis gemeldet; sie dürfen Engine und Laufband nie stören."""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from ..errors import NotConnected
from .coordinator import BleCoordinator, OperationPreempted, get_coordinator

log = logging.getLogger("myrun_training.hr")

HR_SERVICE = "0000180d-0000-1000-8000-00805f9b34fb"
HR_MEASUREMENT = "00002a37-0000-1000-8000-00805f9b34fb"

BPM_MIN, BPM_MAX = 1, 250
STALE_AFTER_S = 5.0         # älter als das: bpm ist None
RECONNECT_PAUSE_S = 5.0
RECONNECT_PAUSE_MAX_S = 30.0     # Backoff bei erfolglosen Versuchen: 5, 10, 20, 30 s
SCAN_TIMEOUT_S = 5.0            # kurze Suche nach dem gespeicherten Gurt
CONNECT_TIMEOUT_S = 10.0


# --------------------------------------------------------------------------- Parser
@dataclass
class HrSample:
    bpm: int | None                     # None: ungültig (0 oder > 250, oder Daten zu kurz)
    contact: bool | None = None         # None: Gurt meldet keinen Kontaktstatus
    energy_kj: int | None = None
    rr_ms: list[float] = field(default_factory=list)


def parse_hr_measurement(data) -> HrSample:
    """Heart Rate Measurement (0x2A37). Wirft nie eine Ausnahme: kaputte/zu kurze Daten ergeben bpm=None."""
    try:
        b = bytes(data)
    except (TypeError, ValueError):
        return HrSample(bpm=None)
    if len(b) < 2:
        return HrSample(bpm=None)
    flags = b[0]
    i = 1
    if flags & 0x01:                    # uint16
        if len(b) < 3:
            return HrSample(bpm=None)
        bpm: int | None = int.from_bytes(b[1:3], "little")
        i = 3
    else:
        bpm = b[1]
        i = 2
    contact = bool(flags & 0x02) if flags & 0x04 else None
    energy = None
    if flags & 0x08:
        if len(b) >= i + 2:
            energy = int.from_bytes(b[i:i + 2], "little")
        i += 2
    rr: list[float] = []
    if flags & 0x10:
        while len(b) >= i + 2:
            rr.append(round(int.from_bytes(b[i:i + 2], "little") * 1000.0 / 1024.0, 1))
            i += 2
    if bpm is not None and not BPM_MIN <= bpm <= BPM_MAX:
        bpm = None
    return HrSample(bpm=bpm, contact=contact, energy_kj=energy, rr_ms=rr)


# --------------------------------------------------------------------------- Scan und Clients (echtes BLE)
async def scan_hr_devices(timeout: float = 10.0, coordinator: BleCoordinator | None = None) -> list[dict]:
    """Geräte, die den Heart Rate Service (0x180D) anbieten: [{name, address, rssi}], stärkstes Signal zuerst."""
    from bleak import BleakScanner      # erst bei Bedarf

    coord = coordinator or get_coordinator()
    async with coord.operation("HF-Scan"):
        found = await BleakScanner.discover(timeout=float(timeout), return_adv=True)
    rows = []
    for dev, adv in found.values():
        uuids = [str(u).lower() for u in (adv.service_uuids or [])]
        if HR_SERVICE in uuids:
            rows.append({"name": dev.name or adv.local_name or "", "address": dev.address, "rssi": adv.rssi})
    rows.sort(key=lambda r: -(r["rssi"] if r["rssi"] is not None else -999))
    return rows


async def default_hr_client_factory(address: str, disconnected_callback, timeout: float = SCAN_TIMEOUT_S):
    """Sucht den Gurt über die gespeicherte Adresse; liefert einen noch nicht verbundenen BleakClient."""
    from bleak import BleakClient, BleakScanner

    dev = await BleakScanner.find_device_by_address(address, timeout=float(timeout))
    if dev is None:
        raise NotConnected("HF-Gurt nicht gefunden (Gurt getragen/befeuchtet? von anderer App getrennt?)")
    return BleakClient(dev, disconnected_callback=disconnected_callback, timeout=float(timeout))


# --------------------------------------------------------------------------- Monitor
HrClientFactory = Callable[[str, Callable], "Awaitable | object"]


@dataclass
class HrEvent:
    kind: str           # hr_connected | hr_lost
    message: str


class HeartRateMonitor:
    """Verbindet im Hintergrund mit einem HF-Gurt und hält den letzten Wert. Gibt nie auf, solange gestartet."""

    def __init__(self, address: str, name: str = "", client_factory: HrClientFactory | None = None,
                 clock: Callable[[], float] = time.monotonic, time_scale: float = 1.0,
                 coordinator: BleCoordinator | None = None, connect_timeout_s: float = CONNECT_TIMEOUT_S,
                 reconnect_pause_s: float = RECONNECT_PAUSE_S, stale_after_s: float = STALE_AFTER_S,
                 max_pause_s: float = RECONNECT_PAUSE_MAX_S,
                 priority_offline: Callable[[], bool] | None = None):
        self.address = address
        self.name = name
        self._factory = client_factory or default_hr_client_factory
        self._clock = clock
        self.time_scale = float(time_scale)
        self._coordinator = coordinator or get_coordinator()
        self.priority_offline = priority_offline or (lambda: self._coordinator.priority_offline)
        self.connect_timeout_s = float(connect_timeout_s)
        self.reconnect_pause_s = float(reconnect_pause_s)
        self.stale_after_s = float(stale_after_s)
        self.max_pause_s = float(max_pause_s)
        self.attempts = 0                   # Verbindungsversuche (Diagnose/Tests)

        self._task: asyncio.Task | None = None
        self._client = None
        self._connected = False
        self._state = "stopped"             # stopped | connecting | connected | reconnecting
        self._lost = asyncio.Event()
        self.last_sample: HrSample | None = None
        self._valid_at: float | None = None     # Zeitpunkt des letzten gültigen Werts (clock)
        self._last_bpm: int | None = None
        self.last_error: str | None = None
        self._listeners: list[Callable[[HrEvent], None]] = []
        self._sample_listeners: list[Callable[[HrSample, float], None]] = []

    # ------------------------------------------------------------------ Zustand
    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def state(self) -> str:
        return self._state

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def age_s(self) -> float | None:
        """Alter des letzten gültigen Werts in (Simulations-)Sekunden."""
        if self._valid_at is None:
            return None
        return (self._clock() - self._valid_at) * self.time_scale

    @property
    def bpm(self) -> int | None:
        """Letzter gültiger Wert; None, wenn älter als `stale_after_s`, Kontakt verloren oder kein Wert."""
        age = self.age_s()
        if age is None or age > self.stale_after_s or not self._connected:
            return None
        s = self.last_sample
        if s is not None and s.contact is False:
            return None
        return self._last_bpm

    def status(self) -> dict:
        s = self.last_sample
        return {"address": self.address, "name": self.name, "state": self._state, "connected": self._connected,
                "bpm": self.bpm, "contact": s.contact if s else None, "age_s": None if self.age_s() is None
                else round(self.age_s(), 1), "error": self.last_error}

    # ------------------------------------------------------------------ Listener
    def add_listener(self, cb: Callable[[HrEvent], None]) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)

    def add_sample_listener(self, cb: Callable[[HrSample, float], None]) -> None:
        """cb(sample, clock-Zeit) bei jedem gültigen Wert."""
        self._sample_listeners.append(cb)

    def remove_sample_listener(self, cb) -> None:
        if cb in self._sample_listeners:
            self._sample_listeners.remove(cb)

    def _emit(self, kind: str, message: str) -> None:
        ev = HrEvent(kind, message)
        for cb in list(self._listeners):
            try:
                cb(ev)
            except Exception:       # noqa: BLE001 - Listener dürfen den Monitor nie stören
                log.exception("Fehler im HF-Listener")

    # ------------------------------------------------------------------ Start/Stop
    def start(self) -> None:
        if not self.address:
            raise ValueError("Keine Adresse für den HF-Gurt")
        if self.running:
            return
        self._state = "connecting"
        self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        t, self._task = self._task, None
        if t is not None:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):     # noqa: BLE001
                pass
        client, self._client = self._client, None
        self._connected = False
        self._state = "stopped"
        if client is not None:
            await self._safe_disconnect(client)

    @staticmethod
    async def _safe_disconnect(client) -> None:
        try:
            await asyncio.wait_for(client.disconnect(), 3.0)
        except Exception as e:      # noqa: BLE001
            log.debug("HF: Trennen fehlgeschlagen: %s", e)

    async def _sleep(self, seconds: float) -> None:
        await asyncio.sleep(max(0.0, seconds) / max(self.time_scale, 1e-6))

    # ------------------------------------------------------------------ Verbindungsschleife
    def _on_disconnected(self, _client=None) -> None:
        self._lost.set()

    def _on_notify(self, _sender, data) -> None:
        try:
            s = parse_hr_measurement(data)
            self.last_sample = s
            if s.bpm is not None:
                now = self._clock()
                self._last_bpm = s.bpm
                self._valid_at = now
                for cb in list(self._sample_listeners):
                    try:
                        cb(s, now)
                    except Exception:       # noqa: BLE001
                        log.exception("Fehler im HF-Sample-Listener")
        except Exception:       # noqa: BLE001
            log.exception("HF: Messwert nicht verarbeitbar")

    async def _connect_once(self):
        # Scan/Verbindungsaufbau nacheinander mit dem Laufband (gemeinsame Sperre)
        # Nicht-Vorrang: das Laufband verdrängt den Versuch (OperationPreempted); keine halbe Verbindung zurücklassen
        client = None
        try:
            async with self._coordinator.operation("HF-Gurt verbinden"):
                self.attempts += 1
                client = self._factory(self.address, self._on_disconnected)
                if inspect.isawaitable(client):
                    client = await client
                await asyncio.wait_for(client.connect(), self.connect_timeout_s)
        except BaseException:
            if client is not None:
                await self._safe_disconnect(client)
            raise
        try:
            await client.start_notify(HR_MEASUREMENT, self._on_notify)
        except BaseException:
            await self._safe_disconnect(client)
            raise
        return client

    async def _run(self) -> None:
        first = True
        fails = 0
        while True:
            while self.priority_offline():       # Laufband getrennt/verbindet sich neu: warten
                await self._sleep(1.0)
            self._lost = asyncio.Event()
            client = None
            preempted = False
            try:
                self._state = "connecting" if first else "reconnecting"
                client = await self._connect_once()
                self._client = client
                self._connected = True
                self._state = "connected"
                self.last_error = None
                first = False
                fails = 0
                log.info("HF-Gurt verbunden")
                self._emit("hr_connected", "HF-Gurt verbunden")
                while not self._lost.is_set() and getattr(client, "is_connected", True):
                    try:
                        await asyncio.wait_for(self._lost.wait(), 1.0 / max(self.time_scale, 1.0))
                    except asyncio.TimeoutError:
                        pass
            except asyncio.CancelledError:
                raise
            except Exception as e:      # noqa: BLE001 - HF-Fehler nur loggen
                preempted = isinstance(e, OperationPreempted)
                self.last_error = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
                log.info("HF-Verbindung fehlgeschlagen: %s", self.last_error)
            finally:
                was = self._connected
                self._connected = False
                if self._client is client:
                    self._client = None
                if client is not None:
                    await self._safe_disconnect(client)
            if was:
                self._state = "reconnecting"
                log.warning("HF-Gurt getrennt - Wiederverbindung in %.0f s", self.reconnect_pause_s)
                self._emit("hr_lost", "HF-Gurt getrennt")
            elif not preempted:
                fails += 1
            await self._sleep(min(self.max_pause_s, self.reconnect_pause_s * 2 ** max(0, fails - 1)))
