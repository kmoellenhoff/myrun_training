# SPDX-License-Identifier: EUPL-1.2
"""Anzeige der Rad-Schrittziele und unveränderte Laufprofile."""
from fastapi.testclient import TestClient

from myrun_training.config import Config, PathsConfig
from myrun_training.web.app import create_app


def test_bike_steps_and_profile_include_resolved_power(tmp_path):
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / 'data'))), sim=True)
    with TestClient(app) as c:
        assert c.post('/api/users', json={'id': 'rider', 'name': 'Rider', 'ref_paces': {'10k': '6:00'}, 'ftp_w': 200}).status_code == 201
        workout = {'id': 'bike', 'name': 'Bike', 'sport': 'bike', 'blocks': [
            {'label': 'Ramp', 'duration_s': 600, 'speed_mode': 'power_pct', 'power_pct_start': 50, 'power_pct_end': 120},
            {'label': 'Absolute', 'duration_s': 600, 'speed_mode': 'power_absolute', 'power_w_start': 210, 'power_w_end': 230},
            {'label': 'Free', 'duration_s': 600, 'speed_mode': 'hold'},
        ]}
        r = c.post('/api/workouts', json=workout)
        assert r.status_code == 201, r.text
        profile = c.get('/api/workouts/bike/resolved', params={'user': 'rider'}).json()['profile_points']
        assert all(len(p) == 6 for p in profile)
        assert c.put('/api/trainer/known', json={'address': 'SIM-BIKE-00-01', 'name': 'Simulator'}).status_code == 200
        r = c.post('/api/training/load', json={'user': 'rider', 'workout': 'bike', 'sport': 'bike'})
        assert r.status_code == 200, r.text
        bike_profile = r.json()['snapshot']['profile']
        assert [p[:6] for p in bike_profile] == profile
        assert [p[6:] for p in bike_profile] == [[100, 240], [210, 230], [None, None]]
        assert c.post('/api/training/connect', json={}).status_code == 200
        r = c.post('/api/training/start', json={'confirm': True})
        assert r.status_code == 200, r.text
        snap = c.get('/api/training').json()
        assert (snap['current_step']['power_w_start'], snap['current_step']['power_w_end']) == (100, 240)
        assert (snap['next_step']['power_w_start'], snap['next_step']['power_w_end']) == (210, 230)
        assert [(s['power_w_start'], s['power_w_end']) for s in snap['upcoming_steps']] == [(210, 230), (None, None)]


def test_hold_only_bike_and_run_profile_shapes(tmp_path):
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / 'data'))), sim=True)
    with TestClient(app) as c:
        assert c.post('/api/users', json={'id': 'rider', 'name': 'Rider', 'ref_paces': {'10k': '6:00'}}).status_code == 201
        for sport in ('run', 'bike'):
            workout = {'id': sport, 'name': sport, 'sport': sport, 'blocks': [
                {'label': 'Free', 'duration_s': 600, 'speed_mode': 'hold'}]}
            r = c.post('/api/workouts', json=workout)
            assert r.status_code == 201, r.text
            points = c.get(f'/api/workouts/{sport}/resolved', params={'user': 'rider'}).json()['profile_points']
            assert points == [[0, 600, None, None, 0, 0]]
            if sport == 'bike':
                assert c.put('/api/trainer/known', json={'address': 'SIM-BIKE-00-01', 'name': 'Simulator'}).status_code == 200
                loaded = c.post('/api/training/load', json={'user': 'rider', 'workout': sport, 'sport': sport})
                assert loaded.status_code == 200, loaded.text
                assert loaded.json()['snapshot']['profile'] == [[0, 600, None, None, 0, 0, None, None]]


async def test_run_snapshot_step_and_profile_shape_unchanged(tmp_path):
    from test_engine import ERig, seg, workout

    rig = ERig(tmp_path)
    try:
        await rig.go(workout(seg('One', dur=600, v0=6), seg('Two', dur=600, v0=8)))
        snap = rig.engine.snapshot()
        for step in (snap['current_step'], snap['next_step'], *snap['upcoming_steps']):
            assert 'power_w_start' not in step and 'power_w_end' not in step
        assert all(len(point) == 6 for point in snap['profile'])
    finally:
        await rig.close()
