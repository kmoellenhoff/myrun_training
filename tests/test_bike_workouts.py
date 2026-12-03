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
