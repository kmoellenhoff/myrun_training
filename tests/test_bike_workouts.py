import pytest

from myrun_training.users import UserProfile
from myrun_training.workouts.library import WorkoutLibrary
from myrun_training.workouts.model import Segment, Workout, WorkoutError, power_at, resolve
from myrun_training.workouts.zwo import import_zwo, export_zwo


def test_bike_power_roundtrip_and_resolution(tmp_path):
    data = b'''<workout_file><name>Test</name><sportType>BIKE</sportType><workout>
      <Warmup Duration="120" PowerLow="0.5" PowerHigh="1.2"/>
      <IntervalsT Repeat="2" OnDuration="30" OffDuration="60" OnPower="1.5" OffPower="0.3"/>
      <FreeRide Duration="20"/></workout></workout_file>'''
    workout, _ = import_zwo(data, 'bike.zwo')
    library = WorkoutLibrary(tmp_path)
    library.save(workout)
    workout = library.get(workout.id)
    assert library.list()[0]['sport'] == 'bike'
    user = UserProfile(id='test', name='Test', ftp_w=200)
    steps = resolve(workout, user)
    assert (steps[0].power_w_start, steps[0].power_w_end, power_at(steps[0], .5)) == (100, 240, 170)
    assert steps[1].power_w_start == 300
    assert steps[-1].power_w_start is None
    assert power_at(steps[-1], .5) is None
    xml, _ = export_zwo(workout)
    assert '<sportType>bike</sportType>' in xml
    assert 'PowerLow="0.5" PowerHigh="1.2"' in xml
    assert 'pace=' not in xml
    restored, _ = import_zwo(xml, 'bike.zwo')
    assert restored.blocks[0].power_pct_end == 120


def test_missing_or_invalid_ftp_and_free_ride():
    w = Workout(id='bike', name='Bike', sport='bike', blocks=[
        Segment(duration_s=60, speed_mode='power_pct', power_pct_start=80)])
    user = UserProfile(id='test', name='Test')
    for ftp in (None, 0, float('nan'), True, 2001):
        user.ftp_w = ftp
        with pytest.raises(WorkoutError, match='FTP'):
            resolve(w, user)
    w.blocks = [Segment(duration_s=60, speed_mode='hold')]
    assert resolve(w, user)[0].power_w_start is None


def test_sport_structure_and_legacy_serialization():
    old = Workout(id='run', name='Run', blocks=[Segment(duration_s=60, pace_pct_start=100)])
    payload = old.to_dict()
    assert 'sport' not in payload
    assert Workout.from_dict(payload).to_dict() == payload
    with pytest.raises(WorkoutError, match='Radworkouts'):
        Workout(id='bike', name='Bike', sport='bike', blocks=old.blocks).validate()
    with pytest.raises(WorkoutError, match='nur für Radworkouts'):
        Workout(id='run', name='Run', blocks=[Segment(duration_s=1, speed_mode='power_pct', power_pct_start=50)]).validate()


def test_cycling_fit_power_targets_and_absolute_zwo():
    from garmin_fit_sdk import Encoder
    from myrun_training.workouts.fit import import_fit

    def fit(low, high):
        enc = Encoder()
        enc.write_mesg({'mesg_num': 0, 'type': 'workout', 'manufacturer': 'development', 'product': 0})
        enc.write_mesg({'mesg_num': 26, 'sport': 'cycling', 'num_valid_steps': 1, 'wkt_name': 'Rad'})
        enc.write_mesg({'mesg_num': 27, 'message_index': 0, 'duration_type': 'time', 'duration_value': 60000,
                        'target_type': 'power', 'target_value': 0,
                        'custom_target_value_low': low, 'custom_target_value_high': high})
        return bytes(enc.close())

    user = UserProfile(id='test', name='Test', ftp_w=200)
    percent, warnings = import_fit(fit(80, 100))
    assert percent.sport == 'bike' and percent.blocks[0].power_pct_start == 90
    assert resolve(percent, user)[0].power_w_start == 180
    assert any('Mittelwert' in warning for warning in warnings)
    absolute, _ = import_fit(fit(1150, 1250))
    assert absolute.blocks[0].speed_mode == 'power_absolute'
    user.ftp_w = None
    assert resolve(absolute, user)[0].power_w_start == 200
    with pytest.raises(WorkoutError, match='FTP'):
        export_zwo(absolute, user)
    user.ftp_w = 250
    assert 'Power="0.8"' in export_zwo(absolute, user)[0]
    with pytest.raises(WorkoutError, match='gemischter'):
        import_fit(fit(100, 1200))
