import asyncio
from types import SimpleNamespace

import pytest

from myrun_training.config import TrainerConfig
from myrun_training.engine.bike import BikeTrainingEngine
from myrun_training.users import UserProfile
from myrun_training.web.trainer_state import TrainerService
from myrun_training.workouts.model import Segment, Workout


def test_bike_live_ascent_requires_simulated_grade(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig())
    assert 'ascent_m' not in engine.snapshot()
    for elapsed, distance, grade in [(0, 0, 5), (1, 100, 5), (2, 200, 49), (5, 300, 10)]:
        engine.recorder.add_sample(state='running', elapsed_s=elapsed, distance_m=distance,
                                   incline_meas_pct=grade)
    assert engine.snapshot()['ascent_m'] == 20
    assert abs(engine.snapshot()['ascent_m'] - engine.build_summary()['totals']['ascent_m']) <= 1


@pytest.mark.asyncio
async def test_bike_sim_control_off_and_disconnect(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig(), tick_s=0.1)
    workout = Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)])
    engine.load(workout, UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare(defer_band=True)
    assert service.trainer is None
    await engine.start()
    await asyncio.sleep(.25)
    writes = service.sim_device.ftms_writes
    assert writes[0][0] == 0 and writes[1][0] == 7
    # Rampe 10 W/s: der erste Sollwert liegt weit unter dem Ziel (200 W), kein Sprung.
    assert all(int.from_bytes(x[1:], 'little', signed=True) <= 100 for x in writes if x[0] == 5)
    assert engine.snapshot()['sport'] == 'bike'
    await engine.set_erg(False)
    count = len(writes)
    await asyncio.sleep(.2)
    await engine.pause()
    assert len(writes) == count
    await engine.finish()
    assert len(writes) == count
    assert engine.build_summary()['sport'] == 'bike'
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_stop_during_connect_never_starts(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig())
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]),
        UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare(defer_band=True)
    real_connect = service.connect
    entered, release = asyncio.Event(), asyncio.Event()
    async def delayed_connect():
        entered.set()
        await release.wait()
        await real_connect()
    service.connect = delayed_connect
    task = asyncio.create_task(engine.start())
    await entered.wait()
    await engine.stop()
    release.set()
    await task
    assert not service.sim_device.ftms_writes
    assert not service.trainer.connected
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_loss_never_reconnects_or_sends(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig(), tick_s=.05)
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]),
        UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare(defer_band=True)
    await engine.start()
    await asyncio.sleep(.1)
    device = service.sim_device
    device.inject_disconnect()
    count, connections = len(device.ftms_writes), device.connects
    await asyncio.sleep(.15)
    assert engine.state.value == 'connection_lost'
    assert len(device.ftms_writes) == count
    assert device.connects == connections
    await engine.finish()
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_resume_after_loss_is_explicit(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig(), tick_s=.05)
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]),
        UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare(defer_band=True)
    await engine.start()
    service.sim_device.inject_disconnect()
    await asyncio.sleep(.1)
    assert engine.state.value == 'connection_lost'
    assert service.sim_device.connects == 1
    await engine.resume()
    assert engine.state.value == 'running'
    assert service.sim_device.connects == 2
    await engine.stop()
    await engine.finish()
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_sim_grade_is_signed_capped_and_ramped(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    now = [0.0]
    engine = BikeTrainingEngine(service, TrainerConfig(), clock=lambda: now[0], tick_s=1)
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]),
        UserProfile(id='test', name='Test', ftp_w=200, max_incline_pct=2))
    await engine.prepare()
    await engine.set_bike_mode('sim')
    await engine.start()
    engine._terrain_raw = -20
    for _ in range(6):
        now[0] += 1
        await _apply(engine)
    assert engine._sent_grade == -2
    engine._terrain_raw = 20
    now[0] += 1
    await _apply(engine)
    assert engine._sent_grade == -1.5
    await engine.stop()
    await engine.finish()
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_sim_fractional_grade_bounds_round_inward(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    now = [0.0]
    config = TrainerConfig(min_grade_pct=-2.346, max_grade_pct=2.346)
    engine = BikeTrainingEngine(service, config, clock=lambda: now[0], tick_s=1)
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]),
        UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare()
    await engine.set_bike_mode('sim')
    await engine.start()
    for slope, expected in ((20, 2.34), (-20, -2.34)):
        engine._terrain_raw = slope
        for _ in range(12):
            now[0] += 1
            await _apply(engine)
        assert engine._sent_grade == expected
    await engine.stop()
    await engine.finish()
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_sim_unrepresentable_grade_interval_sends_nothing(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig(min_grade_pct=0.001, max_grade_pct=0.009))
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]),
        UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare()
    await engine.set_bike_mode('sim')
    await engine.start()
    before = len(service.sim_device.ftms_writes)
    from myrun_training.engine.runner import EngineError
    with pytest.raises(EngineError, match='Kein darstellbarer'):
        await _apply(engine)
    assert len(service.sim_device.ftms_writes) == before
    await engine.stop()
    await engine.finish()
    await engine.close()
    await service.close()


def test_run_engine_rejects_bike_before_touching_device_or_guard():
    from unittest.mock import Mock
    from myrun_training.engine.runner import EngineError, TrainingEngine

    treadmill, guard = Mock(), Mock()
    engine = TrainingEngine(treadmill, guard)
    treadmill.reset_mock()
    guard.reset_mock()
    workout = Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)])
    with pytest.raises(EngineError, match='Sportart'):
        engine.load(workout, UserProfile(id='test', name='Test', ftp_w=200))
    treadmill.assert_not_called()
    assert treadmill.mock_calls == []
    assert guard.mock_calls == []


def _free_workout():
    return Workout(id='free', name='Frei', sport='bike', blocks=[Segment(duration_s=600, speed_mode='hold')])


def test_default_mode_free_is_sim_workout_is_erg(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig())
    user = UserProfile(id='test', name='Test', ftp_w=200)
    engine.load(_free_workout(), user)
    assert engine.mode == 'sim' and engine.snapshot()['bike']['mode'] == 'sim'
    engine.load(Workout(id='w', name='W', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=100)]), user)
    assert engine.mode == 'erg' and engine.snapshot()['bike']['mode'] == 'erg'

@pytest.mark.asyncio
async def test_free_ride_switch_to_erg_takes_measured_power_or_100(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig())
    engine.load(_free_workout(), UserProfile(id='test', name='Test'))
    await engine.set_bike_mode('erg')            # kein Messwert (Rolle nicht verbunden)
    assert engine.target_power_w == 100
    await engine.set_bike_mode('sim')
    engine.target_power_w = 0.0
    engine._measurements = lambda: (143.0, 80.0)
    await engine.set_bike_mode('erg')
    assert engine.target_power_w == 145
    await engine.set_bike_mode('sim')
    await engine.set_bike_mode('erg')            # Ziel bleibt bestehen
    assert engine.target_power_w == 145


@pytest.mark.asyncio
async def test_erg_ramp_10w_per_s_and_no_cap(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig(), tick_s=0.1, time_scale=60.0)
    engine.load(Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=120, speed_mode='power_pct', power_pct_start=250)]),
        UserProfile(id='test', name='Test', ftp_w=200))        # 500 W > 400 W: nicht gekappt
    await engine.prepare(defer_band=True)
    await engine.start()
    await asyncio.sleep(1.5)
    watts = [int.from_bytes(x[1:], 'little', signed=True) for x in service.sim_device.ftms_writes if x[0] == 5]
    assert watts and watts[0] <= 70 and max(watts) > 400    # über 400 W: keine globale Grenze
    assert all(b - a <= 61 for a, b in zip(watts, watts[1:]))   # Rampe 10 W/s (x60 Zeitraffer, 0,1 s Takt)
    await engine.close()
    await service.close()


# ---- FreeRide-Abschnitte und Intensität (Schaltung im ERG) ----
def _writes(service, op):
    out = []
    for x in service.sim_device.ftms_writes:
        if x[0] == op:
            out.append(int.from_bytes(x[3:5], 'little', signed=True) if op == 0x11 else int.from_bytes(x[1:], 'little', signed=True))
    return out


async def _apply(engine):
    engine._last_control_t = None          # dt = ein Takt (tick_s)
    await engine._apply_targets()


async def _manual_engine(tmp_path, blocks, tick_s=1.0):
    """Engine läuft, Hintergrundschleife gestoppt; Zielwerte werden von Hand mit _apply_targets gesetzt."""
    service = TrainerService(tmp_path, sim=True)
    service.store.save('SIM-BIKE-00-01', 'Rolle SIM')
    engine = BikeTrainingEngine(service, TrainerConfig(), tick_s=tick_s)
    engine.load(Workout(id='w', name='W', sport='bike', blocks=blocks), UserProfile(id='test', name='Test', ftp_w=200))
    await engine.prepare(defer_band=True)
    await engine.start()
    engine._loop_task.cancel()
    try:
        await engine._loop_task
    except asyncio.CancelledError:
        pass
    return service, engine


def _blocks():
    return [Segment(duration_s=600, speed_mode='power_pct', power_pct_start=100),    # 200 W
            Segment(duration_s=600, speed_mode='hold'),                                # FreeRide
            Segment(duration_s=600, speed_mode='power_pct', power_pct_start=50)]    # 100 W


@pytest.mark.asyncio
async def test_free_section_effective_mode_and_smooth_transitions(tmp_path):
    service, engine = await _manual_engine(tmp_path, _blocks())
    engine._terrain_raw = 4.0
    engine._measurements = lambda: (163.4, 80.0)
    assert engine._step().power_w_start == 200 and engine._effective_mode() == 'erg'
    await _apply(engine)
    assert engine.snapshot()['bike']['effective_mode'] == 'erg' and not engine.snapshot()['bike']['free_section']
    engine._begin_step(1)
    b = engine.snapshot()['bike']
    assert engine._step().power_w_start is None
    assert (b['mode'], b['effective_mode'], b['free_section'], b['target_power_w']) == ('erg', 'sim', True, None)
    await _apply(engine)
    grades = _writes(service, 0x11)
    assert grades == [50]                                   # Rampe startet bei 0 %: erster Takt 0,5 %, kein Sprung auf 4 %
    await _apply(engine)
    assert _writes(service, 0x11)[-1] == 100                # 0,5 %/s
    n_power = len(_writes(service, 5))
    engine._begin_step(2)
    assert engine.snapshot()['bike']['effective_mode'] == 'erg'
    await _apply(engine)
    watts = _writes(service, 5)
    assert len(watts) == n_power + 1 and watts[-1] == 153   # ab Messwert 163 W, Rampe 10 W/s Richtung 100 W
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_erg_offset_scales_target_clamps_and_persists(tmp_path):
    service, engine = await _manual_engine(tmp_path, _blocks())
    assert engine.snapshot()['bike']['erg_offset_pct'] == 0
    await engine.shift_gear(1)
    b = engine.snapshot()['bike']
    assert b['erg_offset_pct'] == 5 and b['gear'] == 12 and b['target_power_w'] == pytest.approx(210)
    assert engine.erg_preview()['target_power_w'] == pytest.approx(210)
    await engine.shift_gear(-1)
    await engine.shift_gear(-1)
    assert engine.snapshot()['bike']['target_power_w'] == pytest.approx(190)
    for _ in range(20):
        await engine.shift_gear(-1)
    assert engine.snapshot()['bike']['erg_offset_pct'] == -50
    assert engine.snapshot()['bike']['target_power_w'] == pytest.approx(100)
    for _ in range(30):
        await engine.shift_gear(1)
    assert engine.snapshot()['bike']['erg_offset_pct'] == 50
    engine._begin_step(2)                                    # wirkt in Folgeschritten (100 W -> 150 W)
    assert engine.snapshot()['bike']['target_power_w'] == pytest.approx(150)
    assert engine.build_summary()['erg_offset_pct_final'] == 50
    await engine.close()
    await service.close()


def test_erg_offset_reset_on_load(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig())
    user = UserProfile(id='test', name='Test', ftp_w=200)
    engine.load(Workout(id='w', name='W', sport='bike', blocks=_blocks()), user)
    engine.erg_offset_steps = 3
    engine.load(Workout(id='w', name='W', sport='bike', blocks=_blocks()), user)
    assert engine.erg_offset_steps == 0 and engine.snapshot()['bike']['erg_offset_pct'] == 0


@pytest.mark.asyncio
async def test_erg_offset_jump_is_ramped_and_device_range_caps(tmp_path):
    service, engine = await _manual_engine(tmp_path, _blocks())
    for _ in range(3):
        await _apply(engine)
    before = _writes(service, 5)[-1]
    assert before == 30                                      # 10 W/s ab Minimum 0 nach 3 Takten
    engine.erg_offset_steps = 10                              # Sprung auf 300 W Ziel
    await _apply(engine)
    assert _writes(service, 5)[-1] - before == 10
    cap = 40
    service.trainer.power_range = SimpleNamespace(minimum=0, maximum=cap)
    await _apply(engine)
    assert _writes(service, 5)[-1] <= cap
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_shift_in_sim_changes_gear_not_offset_and_free_section_uses_gear(tmp_path):
    service, engine = await _manual_engine(tmp_path, _blocks())
    engine._begin_step(1)                                    # FreeRide im ERG-Workout: Gang
    await engine.shift_gear(1)
    assert (engine.gear, engine.erg_offset_steps) == (13, 0)
    engine._begin_step(0)
    await engine.shift_gear(1)
    assert (engine.gear, engine.erg_offset_steps) == (13, 1)
    await engine.set_bike_mode('sim')
    await engine.shift_gear(-1)
    assert (engine.gear, engine.erg_offset_steps) == (12, 1)
    await engine.close()
    await service.close()


@pytest.mark.asyncio
async def test_free_ride_in_erg_shift_changes_target_by_5_percent(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig())
    engine.load(_free_workout(), UserProfile(id='test', name='Test'))
    await engine.set_bike_mode('erg')
    assert engine.target_power_w == 100
    await engine.shift_gear(1)
    assert engine.target_power_w == 105 and engine.gear == 12 and engine.erg_offset_steps == 0
    engine.target_power_w = 40.0
    await engine.shift_gear(1)
    assert engine.target_power_w == 45                       # mindestens 5 W
    await engine.shift_gear(-1)
    assert engine.target_power_w == 40
    engine.target_power_w = 3.0
    await engine.shift_gear(-1)
    assert engine.target_power_w == 0
    engine.target_power_w = 400.0
    await engine.shift_gear(1)
    assert engine.target_power_w == 420
    await service.close()
