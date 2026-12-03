# SPDX-License-Identifier: EUPL-1.2
"""Eigenständiger Lebenszyklus und gespeichertes Gerät für FTMS-Rollen."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path

from ..ble.coordinator import get_coordinator
from ..config import Config


class TrainerStore:
    def __init__(self, data_dir):
        self.path = Path(data_dir) / "trainer.json"

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("format") != "myrun_training.trainer"
                    or data.get("version") != 1 or not isinstance(data.get("address"), str)
                    or not data["address"].strip() or not isinstance(data.get("name"), str)):
                return None
            return {"address": data["address"], "name": data["name"]}
        except (OSError, ValueError, TypeError):
            return None

    def save(self, address, name):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".trainer-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"format": "myrun_training.trainer", "version": 1,
                           "address": address, "name": name}, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def forget(self):
        self.path.unlink(missing_ok=True)



class TrainerService:
    def __init__(self, data_dir, *, sim=False, time_scale=1.0, prestart_s=300, idle_s=30, busy=lambda: False,
                 config=None):
        self.store = TrainerStore(data_dir)
        self.sim = sim
        self.time_scale = time_scale
        self.sim_device = None
        self.trainer = None
        self.prestart_s = prestart_s
        self.idle_s = idle_s
        self.busy = busy
        self.config = (config or Config()).trainer
        self._timer = None
        self._lock = asyncio.Lock()
        self.scanning = False
        self.coordinator = get_coordinator()

    def status(self):
        status = self.trainer.status() if self.trainer is not None else {"connected": False}
        return {**status, "known": self.store.load()}

    async def scan(self, timeout=10):
        if self.sim:
            from ..ble.sim_trainer import sim_scan_trainer_devices
            return await sim_scan_trainer_devices(self._sim_device(), timeout)
        from ..ble.trainer import scan_trainer_devices
        return await scan_trainer_devices(timeout, coordinator=self.coordinator)

    def _sim_device(self):
        if self.sim_device is None:
            from ..ble.sim_trainer import SimulatedTrainerDevice
            self.sim_device = SimulatedTrainerDevice(time_scale=self.time_scale)
        return self.sim_device

    async def connect(self):
        async with self._lock:
            if self.trainer is not None and self.trainer.connected:
                return
            known = self.store.load()
            if not known:
                raise ValueError("Keine Rolle gemerkt")
            from ..ble.trainer import Trainer
            factory = None
            if self.sim:
                from ..ble.sim_trainer import sim_trainer_client_factory
                factory = sim_trainer_client_factory(self._sim_device())
            trainer = Trainer(known["address"], known["name"], max_power_w=self.config.max_power_w,
                              min_grade_pct=self.config.min_grade_pct, max_grade_pct=self.config.max_grade_pct,
                              client_factory=factory, coordinator=self.coordinator)
            try:
                await trainer.connect()
            except BaseException:
                await trainer.disconnect()
                raise
            self.trainer = trainer

    async def disconnect(self):
        self.cancel_timer()
        async with self._lock:
            if self.trainer is not None:
                await self.trainer.disconnect()

    def cancel_timer(self):
        task, self._timer = self._timer, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def arm_prestart(self):
        self._arm(self.prestart_s)

    def arm_idle(self):
        self._arm(self.idle_s)

    def _arm(self, delay):
        self.cancel_timer()
        async def expire():
            await asyncio.sleep(delay)
            if not self.busy():
                await self.disconnect()
        self._timer = asyncio.create_task(expire())

    async def close(self):
        await self.disconnect()
        if self.sim_device is not None and hasattr(self.sim_device, "close"):
            await self.sim_device.close()
