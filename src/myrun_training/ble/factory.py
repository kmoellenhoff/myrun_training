# SPDX-License-Identifier: EUPL-1.2
"""Gemeinsamer Aufbau von Laufband (echt oder Simulator) für CLI und Web."""

from __future__ import annotations

import dataclasses

from ..config import Config
from ..safety import SafetyGuard
from .sim_device import SimulatedMyRunDevice, sim_client_factory
from .treadmill import MyRunTreadmill


def build_treadmill(cfg: Config, guard: SafetyGuard, *, sim: bool = False, time_scale: float | None = None,
                    byte_delay: float | None = None, address: str | None = None
                    ) -> tuple[MyRunTreadmill, SimulatedMyRunDevice | None, float]:
    """Liefert (Laufband, Simulator oder None, wirksamer time_scale).

    Mit `sim` spricht das Laufband einen SimulatedMyRunDevice an (Standard-byte_delay 0, time_scale aus
    `time_scale` bzw. der Konfiguration); sonst die echte BLE-Verbindung (time_scale immer 1)."""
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
        factory = sim_client_factory(device)
    elif byte_delay is not None:
        tcfg.byte_delay = byte_delay
    return MyRunTreadmill(tcfg, guard, client_factory=factory, time_scale=scale), device, scale
