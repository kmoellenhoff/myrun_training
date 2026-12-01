# SPDX-License-Identifier: EUPL-1.2
"""Gemeinsame Hilfen: Laufband mit Simulator im Zeitraffer."""

import asyncio
import time

import pytest

from myrun_training.ble.sim_device import SimulatedMyRunDevice, sim_client_factory
from myrun_training.ble.treadmill import MyRunTreadmill
from myrun_training.config import LimitsConfig, TreadmillConfig
from myrun_training.safety import SafetyGuard

TIME_SCALE = 30.0


async def wait_until(cond, timeout: float = 5.0, what: str = "Bedingung"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"Zeitüberschreitung: {what}")


class Rig:
    """Laufband + Simulator + gesammelte Ereignisse."""

    def __init__(self, cap: bool = True, tm_cfg: dict | None = None, **sim_kw):
        self.sim = SimulatedMyRunDevice(time_scale=TIME_SCALE, **sim_kw)
        self.limits = LimitsConfig(max_speed_kmh=3.0 if cap else 20.0)   # cap: niedrige globale Grenze 3,0 km/h
        self.guard = SafetyGuard(self.limits)
        self.cfg = TreadmillConfig(byte_delay=0.0, status_interval_s=2.0, reconnect_timeout_s=2.0,
                                   connect_timeout_s=5, **(tm_cfg or {}))
        self.tm = MyRunTreadmill(self.cfg, self.guard, client_factory=sim_client_factory(self.sim),
                                 time_scale=TIME_SCALE)
        self.events = []
        self.tm.add_listener(self.events.append)

    def kinds(self):
        return [e.kind for e in self.events]

    async def ready(self):
        await self.tm.connect()
        return await self.tm.prepare()

    async def running(self):
        """verbinden, prepare, start, warten bis das Band läuft."""
        await self.ready()
        await self.tm.start()
        await wait_until(lambda: self.sim.meas_speed > 0.3, what="Band läuft an")
        await wait_until(lambda: (self.tm.telemetry.speed_meas_kmh or 0) > 0.3, what="Telemetrie Ist-Tempo")

    async def close(self):
        await self.tm.disconnect()
        await self.sim.close()


@pytest.fixture
async def rig():
    r = Rig()
    yield r
    await r.close()


@pytest.fixture
async def rig_free():
    """ohne niedrige Grenze (globale Grenzen 20 km/h / 12 %)."""
    r = Rig(cap=False)
    yield r
    await r.close()
