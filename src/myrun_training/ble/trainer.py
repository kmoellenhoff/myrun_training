# SPDX-License-Identifier: EUPL-1.2
"""Explizit verbundene FTMS-Rolle und lesende Cycling-Sensoren.

Ein Verbindungsaufbau ist passiv. Jeder Steuerbefehl passiert denselben serialisierten
Prüf- und Quittierungsweg; nach Zeitüberschreitung ist eine neue Verbindung nötig.
"""
from __future__ import annotations

import asyncio
import inspect
import math
import time
from dataclasses import asdict

from ..errors import CommandNotAllowed, CommandRejected, LimitViolation, NotConnected
from . import trainer_protocol as P
from .cycling_sensors import (CYCLING_POWER_SERVICE, CYCLING_POWER_MEASUREMENT,
                              CSC_SERVICE, CSC_MEASUREMENT, CyclingSensorDecoder)
from .coordinator import get_coordinator


def _uuid(value):
    value = str(value).lower()
    if len(value) == 4:
        return f"0000{value}-0000-1000-8000-00805f9b34fb"
    return value


async def scan_trainer_devices(timeout=10.0, coordinator=None):
    """FTMS-, Cycling-Power- und CSC-Angebote, absteigend nach Signalstärke."""
    from bleak import BleakScanner
    coord = coordinator or get_coordinator()
    async with coord.trainer_priority() as owner:
        async with coord.operation("Rollen-Scan", priority=True, owner=owner):
            found = await BleakScanner.discover(timeout=float(timeout), return_adv=True)
    wanted = {P.FTMS_SERVICE, CYCLING_POWER_SERVICE, CSC_SERVICE}
    rows = []
    for dev, adv in found.values():
        services = sorted({_uuid(u) for u in (adv.service_uuids or [])} & wanted)
        if services:
            rows.append(dict(name=dev.name or adv.local_name or "", address=dev.address,
                             rssi=adv.rssi, services=services))
    return sorted(rows, key=lambda row: -(row['rssi'] if row['rssi'] is not None else -999))


async def default_trainer_client_factory(address, disconnected_callback):
    from bleak import BleakClient, BleakScanner
    dev = await BleakScanner.find_device_by_address(address, timeout=5.0)
    if dev is None:
        raise NotConnected("Rolle nicht gefunden")
    return BleakClient(dev, disconnected_callback=disconnected_callback, timeout=10.0)


def _finite(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise LimitViolation("Ungültiger Grenz- oder Zielwert") from None
    if not math.isfinite(v):
        raise LimitViolation("Ungültiger Grenz- oder Zielwert")
    return v


class Trainer:
    def __init__(self, address, name="", *, min_grade_pct, max_grade_pct,
                 client_factory=None, coordinator=None, ack_timeout_s=3.0, clock=time.monotonic):
        self.address, self.name = address, name
        self.min_grade_pct, self.max_grade_pct = _finite(min_grade_pct), _finite(max_grade_pct)
        if self.min_grade_pct > self.max_grade_pct:
            raise LimitViolation("Ungültige Rollengrenzen")
        self._clock = clock
        self._readings = {"ftms": {}, "power": {}, "csc": {}}
        self._factory = client_factory or default_trainer_client_factory
        self._coordinator = coordinator or get_coordinator()
        self._timeout = _finite(ack_timeout_s)
        if self._timeout <= 0:
            raise ValueError("ack_timeout_s muss positiv sein")
        self._client = None
        self._connected = False
        self._control_enabled = False
        self._has_control = False
        self._control_available = False
        self._uncertain = False
        self._generation = 0
        self._connection_epoch = 0
        self._pending = None
        self._lock = asyncio.Lock()
        self._decoder = CyclingSensorDecoder()
        self.telemetry = None
        self.power_sample = None
        self.csc_sample = None
        self.feature = self.power_range = self.inclination_range = self.machine_status = None
        self.last_error = None

    @property
    def connected(self):
        return self._connected and self._client is not None and getattr(self._client, "is_connected", True)

    def status(self):
        def convert(value):
            if value is None:
                return None
            result = asdict(value)
            return {k: v.hex() if isinstance(v, bytes) else v for k, v in result.items()}
        return {"address": self.address, "name": self.name, "connected": self.connected,
                "control_enabled": self._control_enabled, "control_available": self._control_available,
                "telemetry": convert(self.telemetry), "power_sensor": convert(self.power_sample),
                "csc_sensor": convert(self.csc_sample), "feature": convert(self.feature),
                "power_range": convert(self.power_range), "inclination_range": convert(self.inclination_range),
                "machine_status": convert(self.machine_status), "error": self.last_error}

    def measurements(self, max_age_s=5):
        """Aktuelle Einzelwerte, mit lesendem Sensor-Fallback bei veralteten FTMS-Feldern."""
        age_limit = _finite(max_age_s)
        if age_limit < 0:
            raise ValueError("max_age_s muss nichtnegativ sein")
        result = {"power_w": None, "cadence_rpm": None, "speed_kmh": None}
        if not self.connected:
            return result
        now = self._clock()
        for field in result:
            sources = ("ftms", "power", "csc") if field != "speed_kmh" else ("ftms", "csc", "power")
            for source in sources:
                reading = self._readings[source].get(field)
                if reading is not None and 0 <= now - reading[1] <= age_limit:
                    result[field] = reading[0]
                    break
        return result

    def _record(self, source, sample):
        now = self._clock()
        for field in ("power_w", "cadence_rpm", "speed_kmh"):
            value = getattr(sample, field, None)
            if value is not None:
                self._readings[source][field] = (value, now)

    def _invalidate(self):
        self._generation += 1
        self._has_control = False
        if self._pending is not None and not self._pending.done():
            self._uncertain = True
            self._pending.set_exception(CommandNotAllowed("Rollensteuerung unterbrochen"))

    def set_control_enabled(self, enabled: bool):
        if not isinstance(enabled, bool):
            raise TypeError("enabled muss bool sein")
        if not enabled:
            self._invalidate()
        self._control_enabled = enabled

    def _lost(self, client):
        if client is not self._client:
            return
        self._connected = False
        self._control_enabled = False
        self._control_available = False
        self._connection_epoch += 1
        self._invalidate()
        self._decoder.reset()
        for readings in self._readings.values():
            readings.clear()
        self.telemetry = self.power_sample = self.csc_sample = None
        self.last_error = "Verbindung verloren"

    async def connect(self):
        if self.connected:
            return
        if not self.address:
            raise ValueError("Keine Rollenadresse")
        self._control_enabled = False
        self._uncertain = False
        self._invalidate()
        self._decoder.reset()
        for readings in self._readings.values():
            readings.clear()
        self.telemetry = self.power_sample = self.csc_sample = None
        client = None
        try:
            async with self._coordinator.trainer_priority() as owner:
                async with self._coordinator.operation("Rolle verbinden", priority=True, owner=owner):
                    client = self._factory(self.address, self._lost)
                    if inspect.isawaitable(client):
                        client = await client
                    self._client = client
                    await asyncio.wait_for(client.connect(), 10.0)
            self._connected = bool(getattr(client, "is_connected", True))
            if not self._connected:
                raise NotConnected("Rolle nicht verbunden")
            # Fehlende optionale Charakteristiken sind bei reinen Sensoren normal.
            self._connection_epoch += 1
            epoch = self._connection_epoch
            async def subscribe(uuid, callback):
                def on_notify(sender, data):
                    if self._client is client and self._connection_epoch == epoch and self._connected:
                        callback(sender, data)
                try:
                    await client.start_notify(uuid, on_notify)
                    return True
                except Exception:
                    return False
            bike = await subscribe(P.INDOOR_BIKE_DATA, self._on_bike)
            control = await subscribe(P.FTMS_CONTROL_POINT, self._on_control) if bike else False
            self._control_available = bike and control
            await subscribe(P.FITNESS_MACHINE_STATUS, self._on_status)
            await subscribe(CYCLING_POWER_MEASUREMENT, self._on_power)
            await subscribe(CSC_MEASUREMENT, self._on_csc)
            for attr, uuid, parser in (("feature", P.FITNESS_MACHINE_FEATURE, P.parse_feature),
                                       ("power_range", P.SUPPORTED_POWER_RANGE, P.parse_power_range),
                                       ("inclination_range", P.SUPPORTED_INCLINATION_RANGE, P.parse_inclination_range)):
                try:
                    setattr(self, attr, parser(await client.read_gatt_char(uuid)))
                except Exception:
                    setattr(self, attr, None)
            if not self.connected:
                raise NotConnected("Verbindung beim Aufbau verloren")
            self.last_error = None
        except BaseException:
            self._connected = False
            self._client = None
            self._control_available = False
            self._invalidate()
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:
                    pass
            raise

    async def disconnect(self):
        client, self._client = self._client, None
        self._connected = False
        self._control_enabled = False
        self._control_available = False
        self._connection_epoch += 1
        self._invalidate()
        self._decoder.reset()
        for readings in self._readings.values():
            readings.clear()
        self.telemetry = self.power_sample = self.csc_sample = None
        if client is not None:
            await client.disconnect()

    def _on_bike(self, sender, data):
        try:
            self.telemetry = P.parse_indoor_bike_data(data)
            self._record("ftms", self.telemetry)
        except ValueError:
            pass

    def _on_status(self, sender, data):
        try:
            self.machine_status = P.parse_machine_status(data)
        except ValueError:
            pass

    def _on_power(self, sender, data):
        sample = self._decoder.feed_power(data)
        if sample is not None:
            self.power_sample = sample
            self._record("power", sample)

    def _on_csc(self, sender, data):
        sample = self._decoder.feed_csc(data)
        if sample is not None:
            self.csc_sample = sample
            self._record("csc", sample)

    def _on_control(self, sender, data):
        if self._pending is not None and not self._pending.done():
            try:
                response = P.parse_control_point_response(data, self._pending_opcode)
            except ValueError:
                return
            self._pending.set_result(response)

    def _check(self):
        if not self.connected:
            raise NotConnected("Rolle nicht verbunden")
        if not self._control_enabled or not self._control_available or self._uncertain:
            raise CommandNotAllowed("Rollensteuerung nicht verfügbar oder deaktiviert")

    async def _transaction(self, payload):
        payload = P.check_control_point_payload(payload)
        async with self._lock:
            self._check()
            generation = self._generation
            future = asyncio.get_running_loop().create_future()
            self._pending, self._pending_opcode = future, payload[0]
            try:
                async with asyncio.timeout(self._timeout):
                    await self._client.write_gatt_char(P.FTMS_CONTROL_POINT, payload, response=True)
                self._check()
                if generation != self._generation:
                    raise CommandNotAllowed("Rollensteuerung unterbrochen")
                response = await asyncio.wait_for(future, self._timeout)
                self._check()
                if generation != self._generation:
                    raise CommandNotAllowed("Rollensteuerung unterbrochen")
                if not response.success:
                    self._has_control = False
                    raise CommandRejected("Rolle hat Befehl abgelehnt", opcode=payload[0], result=response.result_code)
            except (CommandNotAllowed, NotConnected, CommandRejected):
                raise
            except BaseException:
                # Ein abgebrochener Schreibvorgang kann bereits am Gerät angekommen sein.
                self._uncertain = True
                self._has_control = False
                raise
            finally:
                if self._pending is future:
                    self._pending = None
                if future.done() and not future.cancelled():
                    future.exception()  # consume invalidation if write itself failed
                elif not future.done():
                    future.cancel()

    async def request_control(self):
        await self._transaction(P.request_control_payload())
        self._has_control = True

    async def _require_control(self):
        if not self._has_control:
            await self.request_control()

    async def set_target_power(self, watts, *, max_power_w=None):
        # Keine Nutzer-/Konfigurationsgrenze; nur Gerätebereich (und optional ein übergebenes Maximum).
        watts = _finite(watts)
        cap = 32767.0 if max_power_w is None else _finite(max_power_w)  # FTMS-Feld ist sint16
        if watts < 0 or watts > min(cap, 32767.0) or not watts.is_integer():
            raise LimitViolation("Zielleistung außerhalb der Grenzen")
        if self.power_range is not None and not self.power_range.minimum <= watts <= self.power_range.maximum:
            raise LimitViolation("Zielleistung außerhalb des Gerätebereichs")
        if self.feature is not None and not self.feature.target_power_supported:
            raise CommandNotAllowed("Rolle unterstützt keine Zielleistung")
        payload = P.target_power_payload(int(watts))
        await self._require_control()
        await self._transaction(payload)

    async def set_simulation(self, grade_pct, *, min_grade_pct, max_grade_pct):
        grade, lo, hi = _finite(grade_pct), _finite(min_grade_pct), _finite(max_grade_pct)
        if not max(lo, self.min_grade_pct) <= grade <= min(hi, self.max_grade_pct):
            raise LimitViolation("Steigung außerhalb der Grenzen")
        if self.inclination_range is not None and not self.inclination_range.minimum <= grade <= self.inclination_range.maximum:
            raise LimitViolation("Steigung außerhalb des Gerätebereichs")
        if self.feature is not None and not self.feature.simulation_supported:
            raise CommandNotAllowed("Rolle unterstützt keine Simulation")
        payload = P.simulation_payload(0.0, grade, 0.004, 0.51)
        # FTMS kodiert in Hundertstelprozent; das gerundete Drahtformat muss
        # dieselben Grenzen einhalten wie der Eingabewert.
        encoded_grade = int.from_bytes(payload[3:5], "little", signed=True) / 100
        if not max(lo, self.min_grade_pct) <= encoded_grade <= min(hi, self.max_grade_pct):
            raise LimitViolation("Kodierte Steigung außerhalb der Grenzen")
        if (self.inclination_range is not None and not
                self.inclination_range.minimum <= encoded_grade <= self.inclination_range.maximum):
            raise LimitViolation("Kodierte Steigung außerhalb des Gerätebereichs")
        await self._require_control()
        await self._transaction(payload)

    async def start(self):
        await self._require_control()
        await self._transaction(P.start_payload())

    async def pause(self):
        await self._require_control()
        await self._transaction(P.pause_payload())
