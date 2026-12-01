# SPDX-License-Identifier: EUPL-1.2
"""Gemeinsamer Aufbau von Laufband (echt oder Simulator) für CLI und Web."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable

from ..config import Config
from ..safety import SafetyGuard
from .heartrate import HeartRateMonitor, scan_hr_devices
from .known_device import KnownTreadmillStore
from .sim_device import SimulatedMyRunDevice, sim_client_factory
from .sim_hr import SimulatedHrDevice, sim_hr_client_factory, sim_scan_hr_devices
from .treadmill import MyRunTreadmill, default_client_factory


def build_treadmill(cfg: Config, guard: SafetyGuard, *, sim: bool = False, time_scale: float | None = None,
                    byte_delay: float | None = None, address: str | None = None,
                    sim_running: bool = False
                    ) -> tuple[MyRunTreadmill, SimulatedMyRunDevice | None, float]:
    """Liefert (Laufband, Simulator oder None, wirksamer time_scale).

    Mit `sim` spricht das Laufband einen SimulatedMyRunDevice an (Standard-byte_delay 0, time_scale aus
    `time_scale` bzw. der Konfiguration; `sim_running`: Gerät startet im Zustand „läuft“); sonst die echte BLE-Verbindung (time_scale immer 1)."""
    tcfg = dataclasses.replace(cfg.treadmill)
    if address:
        tcfg.address = address
    device: SimulatedMyRunDevice | None = None
    factory = None
    scale = 1.0
    if sim:
        scale = time_scale if time_scale is not None else cfg.simulator.time_scale
        tcfg.byte_delay = byte_delay if byte_delay is not None else 0.0
        device = SimulatedMyRunDevice(time_scale=scale)
        if sim_running:
            device.start_running()
        factory = sim_client_factory(device)
    else:
        if byte_delay is not None:
            tcfg.byte_delay = byte_delay
        # Echtes Band: Adresse nach dem Fund per Namen merken (<data_dir>/treadmill.json); der Simulator merkt nichts
        factory = functools.partial(default_client_factory, store=KnownTreadmillStore(cfg.data_path))
    return MyRunTreadmill(tcfg, guard, client_factory=factory, time_scale=scale), device, scale


@dataclasses.dataclass
class HrBackend:
    """HF-Gurte: Scan und Monitor-Fabrik (echtes BLE oder Simulator)."""
    sim_device: SimulatedHrDevice | None
    time_scale: float

    async def scan(self, timeout: float = 10.0) -> list[dict]:
        if self.sim_device is not None:
            return await sim_scan_hr_devices(self.sim_device, timeout)
        return await scan_hr_devices(timeout)

    def make_monitor(self, address: str, name: str = "") -> HeartRateMonitor:
        if self.sim_device is not None:
            return HeartRateMonitor(address, name, client_factory=sim_hr_client_factory(self.sim_device),
                                    time_scale=self.time_scale, connect_timeout_s=5.0)
        return HeartRateMonitor(address, name)

    async def close(self) -> None:
        if self.sim_device is not None:
            await self.sim_device.close()


def build_hr_backend(*, sim: bool = False, time_scale: float = 1.0,
                     speed_source: Callable[[], float] | None = None) -> HrBackend:
    """Mit `sim` ein SimulatedHrDevice, dessen HF dem Tempo aus `speed_source` (km/h) folgt."""
    if not sim:
        return HrBackend(None, 1.0)
    return HrBackend(SimulatedHrDevice(speed_source=speed_source, time_scale=time_scale), time_scale)
