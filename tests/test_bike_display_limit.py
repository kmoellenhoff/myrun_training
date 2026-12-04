# SPDX-License-Identifier: EUPL-1.2
"""Gerätebereich der Rolle im Rad-Snapshot (keine Nutzer-/Konfig-Leistungsgrenze mehr)."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, PathsConfig, TrainerConfig
from myrun_training.engine.bike import BikeTrainingEngine
from myrun_training.users import UserProfile
from myrun_training.web.app import create_app
from myrun_training.web.trainer_state import TrainerService
from myrun_training.workouts.model import Segment, Workout


def _engine(tmp_path, device_limit, profile_extra=None):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig())
    assert engine.snapshot()['bike']['max_power_w'] is None
    engine.load(
        Workout(id='bike', name='Bike', sport='bike', blocks=[
            Segment(duration_s=120, speed_mode='hold')]),
        UserProfile.from_dict({'id': 'test', 'name': 'Test', 'ref_paces_s_per_km': {'10k': 360},
                               **(profile_extra or {})}),
    )
    if device_limit is not None:
        service.trainer = SimpleNamespace(connected=False, power_range=SimpleNamespace(maximum=device_limit, minimum=0),
                                          inclination_range=None)
    return engine


@pytest.mark.parametrize(('device_limit', 'expected'), [(300, 300), (600, 600), (None, None)])
def test_snapshot_shows_only_device_range(tmp_path, device_limit, expected):
    assert _engine(tmp_path, device_limit).snapshot()['bike']['max_power_w'] == expected


def test_old_profile_power_limit_is_ignored(tmp_path):
    engine = _engine(tmp_path, None, {'max_power_w': 100})
    assert engine.snapshot()['bike']['max_power_w'] is None
    assert not hasattr(engine.user, 'max_power_w')


@pytest.mark.asyncio
async def test_target_above_400_without_device_range(tmp_path):
    engine = _engine(tmp_path, None)
    assert await engine.set_target_power(650) == 650
    assert await engine.set_target_power(0) == 0
    with pytest.raises(Exception):
        await engine.set_target_power(-5)


@pytest.mark.asyncio
async def test_target_capped_at_device_range(tmp_path):
    engine = _engine(tmp_path, 500)
    assert await engine.set_target_power(650) == 500


def test_bike_limit_in_simulator_api_snapshot(tmp_path):
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / 'data'))), sim=True)
    with TestClient(app) as client:
        # Altes Profil-/Oberflächenformat mit max_power_w wird ohne Fehler angenommen und ignoriert.
        r = client.post('/api/users', json={'id': 'rider', 'name': 'Rider',
                        'ref_paces': {'10k': '6:00'}, 'max_power_w': 180})
        assert r.status_code == 201 and 'max_power_w' not in r.json()
        workout = {'id': 'bike', 'name': 'Bike', 'sport': 'bike', 'blocks': [
            {'duration_s': 600, 'speed_mode': 'hold'}]}
        assert client.post('/api/workouts', json=workout).status_code == 201
        response = client.post('/api/training/load', json={'user': 'rider', 'workout': 'bike', 'sport': 'bike'})
        assert response.status_code == 200, response.text
        assert response.json()['snapshot']['bike']['max_power_w'] is None
