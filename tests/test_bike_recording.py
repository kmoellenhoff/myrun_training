from datetime import timedelta

from fitdata import START, synthetic_run
from test_fit_export import frames
from myrun_training.engine.recorder import Recorder, SAMPLE_COLUMNS
from myrun_training.history import HistoryStore, ghost_course_key
from myrun_training.badges import load_state, view
from myrun_training.fit.export import build_fit
from myrun_training.strava import StravaService


def test_bike_fit_and_legacy_run_bytes():
    summary, samples = synthetic_run()
    legacy = build_fit(summary, samples)
    summary['sport'] = 'run'
    assert build_fit(summary, samples) == legacy
    summary['sport'] = 'bike'
    for row in samples:
        row.update(power_w=180, cadence_rpm=85)
    decoded = frames(build_fit(summary, samples))
    assert decoded['session'][0]['sport'] == 'cycling'
    assert decoded['session'][0]['sub_sport'] == 'indoor_cycling'
    assert all(lap['sport'] == 'cycling' for lap in decoded['lap'])
    assert decoded['record'][0]['power'] == 180
    assert decoded['record'][0]['cadence'] == 85
    assert decoded['record'][0]['heart_rate'] == 100


def test_record_history_isolation(tmp_path):
    store = HistoryStore(tmp_path)
    summary, samples = synthetic_run()
    run = store.save('anna', 'test', START, summary, samples)
    old_csv = store.samples_path('anna', run).read_bytes()
    run_state = load_state(store, 'anna')
    rec = Recorder(sport='bike')
    rec.add_sample(state='running', power_w=200, cadence_rpm=90)
    bike = store.save('anna', 'test', START + timedelta(seconds=1), {**summary, 'sport': 'bike'}, rec.samples)
    assert store.samples_path('anna', run).read_bytes() == old_csv
    assert old_csv.splitlines()[0].decode().split(',') == list(SAMPLE_COLUMNS)
    assert store.get('anna', bike, True)['samples'][0]['power_w'] == '200'
    assert load_state(store, 'anna') == run_state
    assert load_state(store, 'anna', 'bike')['applied'] == [bike]
    assert view(store, 'anna', 'bike')['last_run_id'] == bike
    assert {r['sport'] for r in store.list('anna')} == {'run', 'bike'}
    course = {'kind': 'fixed', 'id': 'test'}
    assert ghost_course_key(course, 'test') != ghost_course_key(course, 'test', sport='bike')


def test_strava_filters_sport():
    s, _ = synthetic_run()
    a = {'id': 1, 'start_date': s['start'], 'elapsed_time': 120, 'distance': 92, 'type': 'Run'}
    b = {**a, 'id': 2, 'type': 'Ride', 'sport_type': 'VirtualRide'}
    assert StravaService.match_activity([a, b], s) == (1, False)
    assert StravaService.match_activity([a, b], {**s, 'sport': 'bike'}) == (2, False)


def test_bike_virtual_course_has_gps():
    class Course:
        def position_at(self, distance):
            return (48.0 + distance / 1000000, 11.0)

    summary, samples = synthetic_run()
    summary['sport'] = 'bike'
    decoded = frames(build_fit(summary, samples, course=Course()))
    assert decoded['session'][0]['sport'] == 'cycling'
    assert decoded['session'][0]['sub_sport'] == 'virtual_activity'
    assert decoded['record'][0]['position_lat'] is not None
