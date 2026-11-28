# SPDX-License-Identifier: EUPL-1.2
"""SimulatedHrDevice: Ersatz für den bleak-Client eines HF-Gurts (Heart Rate Service).

Die HF folgt einer Funktion des Tempos (70 + 9 x km/h) mit Trägheit. Fehlerinjektion:
inject_disconnect() (mit allow_reconnect), inject_contact_lost()."""

from __future__ import annotations

import asyncio
import logging
import math
import struct
from collections.abc import Callable

from bleak.exc import BleakError

from ..errors import NotConnected
from . import heartrate as H

log = logging.getLogger("myrun_training.sim")

SIM_HR_ADDRESS = "SIM-HR-00-01"
SIM_HR_NAME = "HF-Gurt SIM"
REST_BPM = 70.0
BPM_PER_KMH = 9.0
TAU_S = 20.0                # Trägheit (Simulationszeit)
TICK_S = 1.0                # eine Messung je Simulationssekunde


def target_bpm(speed_kmh: float) -> float:
    return REST_BPM + BPM_PER_KMH * max(0.0, speed_kmh)


def hr_payload(bpm: int, contact: bool | None = True, rr_ms: list[float] | None = None) -> bytes:
    """Heart Rate Measurement (uint8, Kontaktstatus unterstützt, optional RR)."""
    flags = 0x04 | (0x02 if contact else 0)
    rr = rr_ms or []
    if rr:
        flags |= 0x10
    out = bytes([flags, max(0, min(255, int(bpm)))])
    for r in rr:
        out += struct.pack("<H", int(round(r * 1024.0 / 1000.0)))
    return out


class SimulatedHrDevice:
    def __init__(self, speed_source: Callable[[], float] | None = None, time_scale: float = 1.0,
                 allow_reconnect: bool = True, address: str = SIM_HR_ADDRESS, name: str = SIM_HR_NAME):
        self.speed_source = speed_source or (lambda: 0.0)
        self.time_scale = float(time_scale)
        self.allow_reconnect = allow_reconnect
        self.address = address
        self.name = name
        self.bpm = REST_BPM
        self.contact = True
        self.connects = 0

        self.disconnected_callback: Callable | None = None
        self._connected = False
        self._unreachable = False
        self._subs: dict[str, Callable] = {}
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------ bleak-Client-Schnittstelle
    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self, **_kw) -> bool:
        if self._unreachable and not self.allow_reconnect:
            raise BleakError("Sim: Gurt nicht erreichbar")
        self._connected = True
        self.connects += 1
        self._subs.clear()
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._loop())
        return True

    async def disconnect(self) -> bool:
        was = self._connected
        self._connected = False
        self._subs.clear()
        if was and self.disconnected_callback:
            self.disconnected_callback(self)
        return True

    async def start_notify(self, uuid: str, callback) -> None:
        if not self._connected:
            raise BleakError("Sim: nicht verbunden")
        self._subs[uuid.lower()] = callback

    async def stop_notify(self, uuid: str) -> None:
        self._subs.pop(uuid.lower(), None)

    async def close(self) -> None:
        t, self._task = self._task, None
        if t is not None:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):     # noqa: BLE001
                pass

    # ------------------------------------------------------------------ Fehlerinjektion
    def inject_disconnect(self) -> None:
        """Verbindung bricht ab (Callback). Ohne allow_reconnect bleibt der Gurt weg."""
        if not self.allow_reconnect:
            self._unreachable = True
        was = self._connected
        self._connected = False
        self._subs.clear()
        if was and self.disconnected_callback:
            self.disconnected_callback(self)

    def inject_contact_lost(self, on: bool = True) -> None:
        """Kein Hautkontakt: Gurt meldet Kontakt 'nein' und bpm 0."""
        self.contact = not on

    # ------------------------------------------------------------------ Simulation
    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        real_tick = TICK_S / max(self.time_scale, 1e-6)
        last = loop.time()
        while True:
            await asyncio.sleep(real_tick)
            now = loop.time()
            dt = (now - last) * self.time_scale
            last = now
            try:
                tgt = target_bpm(float(self.speed_source() or 0.0))
            except Exception:       # noqa: BLE001
                tgt = REST_BPM
            self.bpm += (tgt - self.bpm) * (1.0 - math.exp(-dt / TAU_S))
            cb = self._subs.get(H.HR_MEASUREMENT)
            if self._connected and cb is not None:
                data = hr_payload(0 if not self.contact else round(self.bpm), self.contact)
                try:
                    cb(None, bytearray(data))
                except Exception:       # noqa: BLE001
                    log.exception("Sim-HF: Fehler im Notify-Callback")


def sim_hr_client_factory(device: SimulatedHrDevice):
    """client_factory für HeartRateMonitor: liefert das simulierte Gerät, wenn die Adresse passt."""
    async def factory(address: str, disconnected_callback):
        if address != device.address:
            raise NotConnected("HF-Gurt nicht gefunden")
        device.disconnected_callback = disconnected_callback
        return device
    return factory


async def sim_scan_hr_devices(device: SimulatedHrDevice, timeout: float = 10.0) -> list[dict]:
    await asyncio.sleep(min(float(timeout), 0.5) / max(device.time_scale, 1.0))
    return [{"name": device.name, "address": device.address, "rssi": -52}]
