# SPDX-License-Identifier: EUPL-1.2
"""Bike API lifecycle with the real app and trainer simulator."""
from fastapi.testclient import TestClient
from myrun_training.config import Config, PathsConfig
from myrun_training.web.app import create_app


def test_bike_sim_lifecycle_and_device_isolation(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / 'data')))
    app = create_app(cfg, sim=True, time_scale=10)
    with TestClient(app) as c:
        # Rad-Engine und Rad-Oberfläche sind über /api/sports freigeschaltet
        assert c.get('/api/sports').json()[1] == {'id': 'bike', 'name': 'Radfahren', 'device': 'trainer', 'available': True}
        assert c.post('/api/users', json={'id': 'rider', 'name': 'Rider', 'ref_paces': {'10k': '6:00'}, 'ftp_w': 200}).status_code == 201
        bike = {'id': 'bike', 'name': 'Bike', 'sport': 'bike', 'blocks': [{'label': 'ride', 'duration_s': 600, 'speed_mode': 'hold'}]}
        assert c.post('/api/workouts', json=bike).status_code == 201
        assert c.post('/api/training/load', json={'user': 'rider', 'workout': 'bike'}).status_code == 400
        assert c.put('/api/trainer/known', json={'address': 'SIM-BIKE-00-01', 'name': 'Simulator'}).status_code == 200
        r = c.post('/api/training/load', json={'user': 'rider', 'workout': 'bike', 'sport': 'bike'})
        assert r.status_code == 200, r.text
        assert r.json()['snapshot']['sport'] == 'bike'
        st = app.state.app_state
        assert not st.tm.connected and st.trainer_service.trainer is None
        assert c.post('/api/stop').status_code == 200
        assert not st.tm.connected and st.trainer_service.trainer is None
        r = c.post('/api/training/connect', json={})
        assert r.status_code == 200, r.text
        assert r.json()['bike']['trainer_connected']
        assert c.put('/api/training/bike/mode', json={'mode': 'sim'}).status_code == 200
        r = c.post('/api/training/bike/gear', json={'delta': 1})
        assert r.status_code == 200
        bike_snap = r.json()['bike']
        assert bike_snap['gear'] == 13 and bike_snap['erg_offset_pct'] == 0           # Steigung: Gang, kein Offset
        assert bike_snap['effective_mode'] == 'sim' and bike_snap['free_section'] is False
        assert c.put('/api/training/bike/target_power', json={'watts': 130}).status_code == 200
        assert c.post('/api/training/start', json={'confirm': True}).status_code == 200
        assert not st.tm.connected
        assert c.post('/api/training/stop').status_code == 200
        assert not st.tm.connected


def test_bike_free_ride_uses_island_terrain(tmp_path):
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / "data"))), sim=True)
    with TestClient(app) as c:
        assert c.post("/api/users", json={"id": "rider", "name": "Rider", "ref_paces": {"10k": "6:00"}}).status_code == 201
        r = c.post("/api/training/load_course", json={"user": "rider", "sport": "bike", "course3d": {"kind": "island_terrain"}})
        assert r.status_code == 200, r.text
        assert r.json()["snapshot"]["sport"] == "bike"
        assert not app.state.app_state.tm.connected
        assert c.get("/api/training/course3d").status_code == 200


def test_ghost_and_treasure_are_sport_scoped(tmp_path, monkeypatch):
    from myrun_training import badges
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / 'data'))), sim=True)
    with TestClient(app) as c:
        assert c.post('/api/users', json={'id': 'rider', 'name': 'Rider', 'ref_paces': {'10k': '6:00'}}).status_code == 201
        seen = []
        history = app.state.app_state.history
        monkeypatch.setattr(history, 'ghost_candidates', lambda user, key: seen.append(key) or [])
        monkeypatch.setattr(history, 'ghost_variants', lambda user, key: [])
        url = '/api/history/rider/ghost_candidates'
        assert c.get(url, params={'kind': 'island_terrain'}).status_code == 200
        assert c.get(url, params={'kind': 'island_terrain', 'sport': 'bike'}).status_code == 200
        assert seen[0] != seen[1]
        monkeypatch.setattr(badges, 'view', lambda history, user, sport: {'sport': sport})
        assert c.get('/api/users/rider/treasure').json() == {'sport': 'run'}
        assert c.get('/api/users/rider/treasure?sport=bike').json() == {'sport': 'bike'}
        assert c.get('/api/users/rider/treasure?sport=swim').status_code == 400


def test_bike_gear_in_erg_workout_changes_intensity(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / 'data')))
    app = create_app(cfg, sim=True, time_scale=10)
    with TestClient(app) as c:
        assert c.post('/api/users', json={'id': 'rider', 'name': 'Rider', 'ref_paces': {'10k': '6:00'}, 'ftp_w': 200}).status_code == 201
        workout = {'id': 'w', 'name': 'W', 'sport': 'bike', 'blocks': [
            {'label': 'a', 'duration_s': 600, 'speed_mode': 'power_pct', 'power_pct_start': 100},
            {'label': 'frei', 'duration_s': 600, 'speed_mode': 'hold'}]}
        assert c.post('/api/workouts', json=workout).status_code == 201
        assert c.put('/api/trainer/known', json={'address': 'SIM-BIKE-00-01', 'name': 'Simulator'}).status_code == 200
        assert c.post('/api/training/load', json={'user': 'rider', 'workout': 'w', 'sport': 'bike'}).status_code == 200
        assert c.post('/api/training/connect', json={}).status_code == 200
        r = c.post('/api/training/bike/gear', json={'delta': 1})
        assert r.status_code == 200
        b = r.json()['bike']
        assert (b['mode'], b['effective_mode'], b['erg_offset_pct'], b['gear']) == ('erg', 'erg', 5, 12)
        assert b['target_power_w'] == 210
        assert c.post('/api/training/bike/gear', json={'delta': 2}).status_code == 400
