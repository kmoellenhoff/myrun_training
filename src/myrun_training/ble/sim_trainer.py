# SPDX-License-Identifier: EUPL-1.2
"""Synthetische FTMS-Rolle mit Bleak-Client-Schnittstelle für Tests und Simulation."""
from __future__ import annotations

import asyncio
import logging
import math
import struct
from collections.abc import Callable

from bleak.exc import BleakError

from ..errors import NotConnected
from . import trainer_protocol as F
from . import cycling_sensors as S

log = logging.getLogger("myrun_training.sim")
SIM_TRAINER_ADDRESS = "SIM-BIKE-00-01"
SIM_TRAINER_NAME = "Rolle SIM"
# Standard-Bluetooth-UUIDs der optionalen, ausschließlich lesbaren Sensoren.
CP_SERVICE = S.CYCLING_POWER_SERVICE
CP_MEASUREMENT = S.CYCLING_POWER_MEASUREMENT
CSC_SERVICE = S.CSC_SERVICE
CSC_MEASUREMENT = S.CSC_MEASUREMENT


class _Services:
    def __init__(self, uuids: set[str]):
        self._uuids = uuids

    def get_characteristic(self, uuid: str):
        return str(uuid).lower() if str(uuid).lower() in self._uuids else None


class SimulatedTrainerDevice:
    def __init__(self, time_scale: float = 1.0, allow_reconnect: bool = True,
                 power_w: float = 150, cadence_rpm: float = 90, speed_kmh: float = 25,
                 optional_sensors: bool = True, address: str = SIM_TRAINER_ADDRESS,
                 name: str = SIM_TRAINER_NAME):
        if time_scale <= 0:
            raise ValueError("time_scale muss positiv sein")
        self.time_scale = float(time_scale)
        self.allow_reconnect = allow_reconnect
        self.address, self.name = address, name
        self.optional_sensors = optional_sensors
        uuids = {F.INDOOR_BIKE_DATA, F.FTMS_CONTROL_POINT, F.FITNESS_MACHINE_STATUS,
                 F.FITNESS_MACHINE_FEATURE, F.SUPPORTED_POWER_RANGE, F.SUPPORTED_INCLINATION_RANGE}
        if optional_sensors:
            uuids.update((CP_MEASUREMENT, CSC_MEASUREMENT))
        self.services = _Services(uuids)
        self.power_w = self._bounded(power_w, 0, 32767)
        self.cadence_rpm = self._bounded(cadence_rpm, 0, 32767.5)
        self.speed_kmh = self._bounded(speed_kmh, 0, 655.35)
        self._desired_power = self._base_power = self.power_w
        self.target_power_w: int | None = None
        self.grade_pct = 0.0
        self.running = False
        self.control_granted = False
        self.connects = 0
        self.writes: list[tuple[str, bytes]] = []
        self.ftms_writes: list[bytes] = []
        self.disconnected_callback: Callable | None = None
        self._connected = False
        self._available = True
        self._subs: dict[str, Callable] = {}
        self._task: asyncio.Task | None = None
        self._crank_revs = 0
        self._crank_fraction = 0.0
        self._sim_seconds = 0.0
        self._crank_event_ticks = 0

    @staticmethod
    def _bounded(value: float, minimum: float, maximum: float) -> float:
        value = float(value)
        if not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError("Messwert außerhalb des darstellbaren Bereichs")
        return value

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self, **_kw) -> bool:
        if not self._available:
            raise BleakError("Sim: Rolle nicht erreichbar")
        self._connected = True
        self.control_granted = False
        self._subs.clear()
        self.connects += 1
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())
        return True

    async def disconnect(self) -> bool:
        self._drop_connection()
        return True

    def _drop_connection(self) -> None:
        was_connected = self._connected
        self._connected = False
        self.control_granted = False
        self._subs.clear()
        if was_connected and self.disconnected_callback:
            self.disconnected_callback(self)

    def inject_disconnect(self) -> None:
        if not self.allow_reconnect:
            self._available = False
        self._drop_connection()

    def set_available(self, available: bool) -> None:
        self._available = bool(available)
        if not self._available:
            self._drop_connection()

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def _require_connected(self) -> None:
        if not self._connected:
            raise BleakError("Sim: nicht verbunden")

    async def start_notify(self, uuid: str, callback) -> None:
        self._require_connected()
        uuid = str(uuid).lower()
        supported = {F.INDOOR_BIKE_DATA, F.FTMS_CONTROL_POINT, F.FITNESS_MACHINE_STATUS}
        if self.optional_sensors:
            supported.update((CP_MEASUREMENT, CSC_MEASUREMENT))
        if uuid not in supported:
            raise BleakError("Sim: Characteristic nicht vorhanden")
        self._subs[uuid] = callback

    async def stop_notify(self, uuid: str) -> None:
        self._subs.pop(str(uuid).lower(), None)

    async def read_gatt_char(self, uuid: str) -> bytearray:
        self._require_connected()
        # Trittfrequenz und Leistung messbar; Ziel-Leistung und Indoor-Bike-Simulation unterstützt.
        values = {
            F.FITNESS_MACHINE_FEATURE: struct.pack("<II", (1 << 1) | (1 << 14), (1 << 3) | (1 << 13)),
            F.SUPPORTED_POWER_RANGE: struct.pack("<hhH", 0, 2000, 1),
            F.SUPPORTED_INCLINATION_RANGE: struct.pack("<hhH", -100, 150, 1),
        }
        try:
            return bytearray(values[str(uuid).lower()])
        except KeyError as exc:
            raise BleakError("Sim: Characteristic nicht lesbar") from exc

    async def write_gatt_char(self, uuid: str, data, response: bool | None = None) -> None:
        self._require_connected()
        uuid, data = str(uuid).lower(), bytes(data)
        self.writes.append((uuid, data))
        if uuid != F.FTMS_CONTROL_POINT:
            raise BleakError("Sim: Characteristic nicht schreibbar")
        if uuid not in self._subs:
            raise BleakError("Sim: Steuerpunkt nicht abonniert")
        self.ftms_writes.append(data)
        self._handle_control(data)

    def set_measurements(self, *, power_w: float | None = None, cadence_rpm: float | None = None,
                         speed_kmh: float | None = None) -> None:
        """Ändert synthetische Messwerte; Leistung bleibt bis zum nächsten ERG-Ziel konstant."""
        if power_w is not None:
            self.power_w = self._bounded(power_w, 0, 32767)
            self._desired_power = self._base_power = self.power_w
        if cadence_rpm is not None:
            self.cadence_rpm = self._bounded(cadence_rpm, 0, 32767.5)
        if speed_kmh is not None:
            self.speed_kmh = self._bounded(speed_kmh, 0, 655.35)
        self.notify_measurements()

    def _notify(self, uuid: str, data: bytes) -> None:
        callback = self._subs.get(uuid)
        if self._connected and callback:
            try:
                callback(None, bytearray(data))
            except Exception:  # noqa: BLE001
                log.exception("Sim-Rolle: Fehler im Notify-Callback")

    def _handle_control(self, data: bytes) -> None:
        op = data[0] if data else 0xff
        result = 1
        status = None
        if op not in (0x00, 0x05, 0x11, 0x07, 0x08):
            result = 2
        elif not data or len(data) != {0x00: 1, 0x05: 3, 0x11: 7, 0x07: 1, 0x08: 2}[op]:
            result = 3
        elif op == 0x08 and data[1] not in (1, 2):
            result = 3
        elif op != 0x00 and not self.control_granted:
            result = 5
        elif op == 0x00:
            self.control_granted = True
        elif op == 0x05:
            watts = struct.unpack_from("<h", data, 1)[0]
            if not 0 <= watts <= 2000:
                result = 3
            else:
                self.target_power_w = watts
                self._desired_power = float(watts)
                status = b"\x08" + data[1:]
        elif op == 0x11:
            self.grade_pct = struct.unpack_from("<h", data, 3)[0] / 100
            self.target_power_w = None
            # Höhere simulierte Steigung erhöht bei gleicher Trittfrequenz die nötige Leistung.
            self._desired_power = max(0.0, min(2000.0, self._base_power * (1 + self.grade_pct * 0.04)))
            status = b"\x12" + data[1:]
        elif op == 0x07:
            self.running = True
            status = b"\x04"
        elif op == 0x08:
            self.running = False
            status = b"\x02" + data[1:]
        self._notify(F.FTMS_CONTROL_POINT, bytes((0x80, op, result)))
        if status is not None:
            self._notify(F.FITNESS_MACHINE_STATUS, status)

    def notify_measurements(self) -> None:
        # Flags: Instantaneous Speed, Instantaneous Cadence, Instantaneous Power.
        data = struct.pack("<HHHh", 0x0044, round(self.speed_kmh * 100),
                           round(self.cadence_rpm * 2), round(self.power_w))
        self._notify(F.INDOOR_BIKE_DATA, data)
        if self.optional_sensors:
            crank = struct.pack("<HH", self._crank_revs & 0xffff, self._crank_event_ticks & 0xffff)
            self._notify(CP_MEASUREMENT, struct.pack("<Hh", 1 << 5, round(self.power_w)) + crank)
            self._notify(CSC_MEASUREMENT, b"\x02" + crank)

    def _step(self, dt: float) -> None:
        self.power_w += (self._desired_power - self.power_w) * (1 - math.exp(-dt / 3))
        self._sim_seconds += dt
        self._crank_fraction += self.cadence_rpm * dt / 60
        whole = int(self._crank_fraction)
        if whole:
            self._crank_fraction -= whole
            self._crank_revs += whole
            # Time of the last complete revolution, including fractional remainder.
            event_time = self._sim_seconds - self._crank_fraction * 60 / self.cadence_rpm
            self._crank_event_ticks = int(event_time * 1024)

    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        last = loop.time()
        while True:
            await asyncio.sleep(1 / self.time_scale)
            now = loop.time()
            self._step((now - last) * self.time_scale)
            last = now
            self.notify_measurements()


def sim_trainer_client_factory(device: SimulatedTrainerDevice):
    async def factory(address: str, disconnected_callback):
        if address != device.address:
            raise NotConnected("Rolle nicht gefunden")
        device.disconnected_callback = disconnected_callback
        return device
    return factory


async def sim_scan_trainer_devices(device: SimulatedTrainerDevice, timeout: float = 10.0) -> list[dict]:
    await asyncio.sleep(min(max(float(timeout), 0.0), 0.5) / max(device.time_scale, 1.0))
    if not device._available:
        return []
    services = [F.FTMS_SERVICE]
    if device.optional_sensors:
        services.extend((CP_SERVICE, CSC_SERVICE))
    return [{"name": device.name, "address": device.address, "rssi": -52, "services": services}]
