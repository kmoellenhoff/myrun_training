# SPDX-License-Identifier: EUPL-1.2
"""Synthetische Rolle: GATT-Verhalten, Steuerung und Sensoren."""
import struct

import pytest
from bleak.exc import BleakError

from myrun_training.ble import trainer_protocol as F
from myrun_training.ble.cycling_sensors import CyclingSensorDecoder
from myrun_training.ble.sim_trainer import (
    SimulatedTrainerDevice, CP_MEASUREMENT, CSC_MEASUREMENT,
    sim_scan_trainer_devices, sim_trainer_client_factory,
)


@pytest.fixture
async def dev():
    device = SimulatedTrainerDevice()
    await device.connect()
    yield device
    await device.close()


async def test_features_measurements_and_optional_sensor_cadence(dev):
    assert bytes(await dev.read_gatt_char(F.FITNESS_MACHINE_FEATURE)) == struct.pack(
        "<II", (1 << 1) | (1 << 14), (1 << 3) | (1 << 13))
    assert struct.unpack("<hhH", await dev.read_gatt_char(F.SUPPORTED_POWER_RANGE)) == (0, 2000, 1)
    data = {}
    for uuid in (F.INDOOR_BIKE_DATA, CP_MEASUREMENT, CSC_MEASUREMENT):
        data[uuid] = []
        await dev.start_notify(uuid, lambda _s, payload, u=uuid: data[u].append(bytes(payload)))
    dev.set_measurements(power_w=220, cadence_rpm=90, speed_kmh=31.5)
    assert struct.unpack("<HHHh", data[F.INDOOR_BIKE_DATA][-1]) == (0x44, 3150, 180, 220)
    decoder = CyclingSensorDecoder()
    assert decoder.feed_power(data[CP_MEASUREMENT][-1]).power_w == 220
    decoder.feed_csc(data[CSC_MEASUREMENT][-1])
    dev._step(2)
    dev.notify_measurements()
    assert decoder.feed_csc(data[CSC_MEASUREMENT][-1]).cadence_rpm == pytest.approx(90, rel=0.01)


async def test_control_responses_and_measurement_ramp(dev):
    acks, statuses = [], []
    await dev.start_notify(F.FTMS_CONTROL_POINT, lambda _s, d: acks.append(bytes(d)))
    await dev.start_notify(F.FITNESS_MACHINE_STATUS, lambda _s, d: statuses.append(bytes(d)))
    async def write(data):
        await dev.write_gatt_char(F.FTMS_CONTROL_POINT, data, response=True)
    await write(b"\x05\xc8\x00")
    await write(b"\x00")
    await write(b"\x07")
    await write(b"\x05\xc8\x00")
    assert dev.target_power_w == 200 and dev.running
    dev._step(3)
    assert 150 < dev.power_w < 200
    await write(b"\x11\x00\x00\xfa\x00\x04\x33")
    assert dev.grade_pct == 2.5 and dev.target_power_w is None
    await write(b"\x08\x02")
    await write(b"\x02\x00\x00")
    assert not dev.running
    assert acks == [bytes.fromhex(x) for x in (
        "80 05 05", "80 00 01", "80 07 01", "80 05 01", "80 11 01", "80 08 01", "80 02 02")]
    assert statuses == [bytes.fromhex(x) for x in (
        "04", "08 c8 00", "12 00 00 fa 00 04 33", "02 02")]


async def test_disconnect_availability_and_read_only_sensors(dev):
    called = []
    factory = sim_trainer_client_factory(dev)
    assert await factory(dev.address, called.append) is dev
    dev.inject_disconnect()
    assert called == [dev]
    with pytest.raises(BleakError):
        await dev.read_gatt_char(F.FITNESS_MACHINE_FEATURE)
    await dev.connect()
    with pytest.raises(BleakError):
        await dev.write_gatt_char(CP_MEASUREMENT, b"\x00")
    dev.set_available(False)
    assert not await sim_scan_trainer_devices(dev, timeout=0)
    with pytest.raises(BleakError):
        await dev.connect()
    dev.set_available(True)
    assert (await sim_scan_trainer_devices(dev, timeout=0))[0]["address"] == dev.address
    await dev.connect()
