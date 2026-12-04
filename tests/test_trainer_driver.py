import asyncio
import struct

import pytest

from myrun_training.ble import trainer_protocol as P
from myrun_training.ble.cycling_sensors import CYCLING_POWER_MEASUREMENT
from myrun_training.ble.trainer import Trainer
from myrun_training.errors import CommandNotAllowed, CommandRejected, LimitViolation, NotConnected


class Client:
    def __init__(self, callback, *, sensor_only=False):
        self.callback = callback
        self.is_connected = False
        self.sensor_only = sensor_only
        self.subs = {}
        self.writes = []
        self.result = 1
        self.ack = True

    async def connect(self):
        self.is_connected = True

    async def disconnect(self):
        self.is_connected = False

    async def start_notify(self, uuid, cb):
        if self.sensor_only and uuid != CYCLING_POWER_MEASUREMENT:
            raise ValueError('missing')
        self.subs[uuid] = cb

    async def read_gatt_char(self, uuid):
        raise ValueError('missing')

    async def write_gatt_char(self, uuid, data, response=True):
        self.writes.append(bytes(data))
        if self.ack:
            self.subs[uuid](None, bytes([0x80, data[0], self.result]))

    def lose(self):
        self.is_connected = False
        self.callback(self)


def make_trainer(*, sensor_only=False, timeout=.03):
    clients = []
    def factory(address, cb):
        c = Client(cb, sensor_only=sensor_only)
        clients.append(c)
        return c
    return Trainer('test', min_grade_pct=-10, max_grade_pct=15,
                   ack_timeout_s=timeout, client_factory=factory), clients


@pytest.mark.asyncio
async def test_passive_connect_and_control_limits():
    trainer, clients = make_trainer()
    await trainer.connect()
    client = clients[-1]
    assert client.writes == []
    with pytest.raises(CommandNotAllowed):
        await trainer.set_target_power(100)
    assert client.writes == []
    trainer.set_control_enabled(True)
    with pytest.raises(LimitViolation):
        await trainer.set_target_power(-1)
    with pytest.raises(LimitViolation):
        await trainer.set_target_power(32768)
    with pytest.raises(LimitViolation):
        await trainer.set_simulation(16, min_grade_pct=-10, max_grade_pct=20)
    assert client.writes == []
    await trainer.set_target_power(150)
    assert client.writes == [b'\x00', b'\x05' + struct.pack('<h', 150)]
    trainer.set_control_enabled(False)
    with pytest.raises(CommandNotAllowed):
        await trainer.pause()
    assert len(client.writes) == 2
    await trainer.disconnect()


@pytest.mark.asyncio
async def test_sensor_only_never_controls():
    trainer, clients = make_trainer(sensor_only=True)
    await trainer.connect()
    trainer.set_control_enabled(True)
    with pytest.raises(CommandNotAllowed):
        await trainer.start()
    assert clients[-1].writes == []
    clients[-1].subs[CYCLING_POWER_MEASUREMENT](None, b'\x00\x00\x96\x00')
    assert trainer.power_sample.power_w == 150
    await trainer.disconnect()


@pytest.mark.asyncio
async def test_timeout_and_disconnect_invalidate_control():
    trainer, clients = make_trainer()
    await trainer.connect()
    client = clients[-1]
    trainer.set_control_enabled(True)
    client.ack = False
    with pytest.raises(asyncio.TimeoutError):
        await trainer.request_control()
    with pytest.raises(CommandNotAllowed):
        await trainer.request_control()
    assert len(client.writes) == 1
    await trainer.disconnect()
    await trainer.connect()
    trainer.set_control_enabled(True)
    client = clients[-1]
    client.ack = False
    pending = asyncio.create_task(trainer.request_control())
    await asyncio.sleep(.001)
    client.lose()
    with pytest.raises((CommandNotAllowed, NotConnected)):
        await pending
    assert not trainer.connected
    assert len(client.writes) == 1


@pytest.mark.asyncio
async def test_rejection_and_disabled_during_pending():
    trainer, clients = make_trainer()
    await trainer.connect()
    client = clients[-1]
    trainer.set_control_enabled(True)
    client.result = 4
    with pytest.raises(CommandRejected):
        await trainer.request_control()
    client.ack = False
    pending = asyncio.create_task(trainer.request_control())
    await asyncio.sleep(.001)
    trainer.set_control_enabled(False)
    with pytest.raises(CommandNotAllowed):
        await pending
    assert len(client.writes) == 2
    await trainer.disconnect()


@pytest.mark.asyncio
async def test_disable_while_waiting_prevents_stale_ack_reuse():
    trainer, clients = make_trainer()
    await trainer.connect()
    client = clients[-1]
    trainer.set_control_enabled(True)
    client.ack = False
    pending = asyncio.create_task(trainer.request_control())
    await asyncio.sleep(.001)
    trainer.set_control_enabled(False)
    with pytest.raises(CommandNotAllowed):
        await pending
    trainer.set_control_enabled(True)
    client.subs[P.FTMS_CONTROL_POINT](None, b'\x80\x00\x01')
    with pytest.raises(CommandNotAllowed):
        await trainer.request_control()
    assert client.writes == [b'\x00']
    await trainer.disconnect()


@pytest.mark.asyncio
async def test_simulator_driver_integration():
    from myrun_training.ble.sim_trainer import SimulatedTrainerDevice, sim_trainer_client_factory
    sim = SimulatedTrainerDevice()
    trainer = Trainer(sim.address, min_grade_pct=-10, max_grade_pct=15,
                      client_factory=sim_trainer_client_factory(sim))
    await trainer.connect()
    assert not sim.ftms_writes
    sim.notify_measurements()
    assert trainer.telemetry.power_w == 150
    assert trainer.power_sample.power_w == 150
    trainer.set_control_enabled(True)
    await trainer.set_target_power(200)
    assert sim.target_power_w == 200
    await trainer.disconnect()
    await sim.close()


@pytest.mark.asyncio
async def test_measurements_independent_freshness_and_sensor_fallback():
    now = [0.0]
    clients = []
    def factory(address, cb):
        c = Client(cb)
        clients.append(c)
        return c
    trainer = Trainer('test', min_grade_pct=-10, max_grade_pct=15,
                      client_factory=factory, clock=lambda: now[0])
    await trainer.connect()
    client = clients[-1]
    bike = client.subs[P.INDOOR_BIKE_DATA]
    # First FTMS packet carries power and cadence without speed; next carries speed only.
    bike(None, struct.pack('<HHh', 1 | (1 << 2) | (1 << 6), 180, 160))
    now[0] = 3
    bike(None, struct.pack('<HH', 0, 2500))
    assert trainer.measurements() == {'power_w': 160, 'cadence_rpm': 90, 'speed_kmh': 25}
    # Cycling Power instant watts; CSC reports crank events, whose second sample yields cadence.
    client.subs[CYCLING_POWER_MEASUREMENT](None, struct.pack('<Hh', 0, 120))
    from myrun_training.ble.cycling_sensors import CSC_MEASUREMENT
    csc = client.subs[CSC_MEASUREMENT]
    csc(None, struct.pack('<BHH', 2, 1, 1024))
    now[0] = 4
    csc(None, struct.pack('<BHH', 2, 2, 2048))
    now[0] = 6
    assert trainer.measurements() == {'power_w': 120, 'cadence_rpm': 60, 'speed_kmh': 25}
    now[0] = 10
    assert trainer.measurements() == {'power_w': None, 'cadence_rpm': None, 'speed_kmh': None}
    client.lose()
    assert trainer.measurements() == {'power_w': None, 'cadence_rpm': None, 'speed_kmh': None}


@pytest.mark.asyncio
async def test_declared_unsupported_modes_never_write():
    trainer, clients = make_trainer()
    await trainer.connect()
    trainer.set_control_enabled(True)
    trainer.feature = P.FitnessMachineFeature(0, 0)
    with pytest.raises(CommandNotAllowed):
        await trainer.set_target_power(100)
    with pytest.raises(CommandNotAllowed):
        await trainer.set_simulation(1, min_grade_pct=-10, max_grade_pct=15)
    assert clients[-1].writes == []


@pytest.mark.asyncio
async def test_disable_cannot_overtake_write_initiation():
    trainer, clients = make_trainer()
    await trainer.connect()
    trainer.set_control_enabled(True)
    original_check = trainer._check
    scheduled = False
    def check():
        nonlocal scheduled
        original_check()
        if not scheduled:
            scheduled = True
            asyncio.get_running_loop().call_soon(trainer.set_control_enabled, False)
    trainer._check = check
    # The write starts in the same task as the guard, before the queued disable.
    await trainer.request_control()
    assert clients[-1].writes == [b'\x00']
    await asyncio.sleep(0)
    with pytest.raises(CommandNotAllowed):
        await trainer.pause()


@pytest.mark.asyncio
async def test_encoded_simulation_grade_obeys_fractional_limits_before_control():
    trainer, clients = make_trainer()
    await trainer.connect()
    trainer.set_control_enabled(True)
    with pytest.raises(LimitViolation):
        await trainer.set_simulation(2.346, min_grade_pct=-10, max_grade_pct=2.346)
    with pytest.raises(LimitViolation):
        await trainer.set_simulation(-2.346, min_grade_pct=-2.346, max_grade_pct=10)
    assert clients[-1].writes == []
    await trainer.set_simulation(2.34, min_grade_pct=-10, max_grade_pct=2.346)
    assert clients[-1].writes[-1][0] == 0x11
    await trainer.disconnect()


@pytest.mark.asyncio
async def test_target_power_above_400_without_range_and_device_range_cap():
    trainer, clients = make_trainer()
    await trainer.connect()
    trainer.set_control_enabled(True)
    await trainer.set_target_power(650)
    assert clients[-1].writes[-1] == b'\x05' + struct.pack('<h', 650)
    trainer.power_range = P.SupportedRange(0, 500, 1)
    with pytest.raises(LimitViolation):
        await trainer.set_target_power(501)
    await trainer.set_target_power(500)
