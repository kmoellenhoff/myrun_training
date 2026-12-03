# SPDX-License-Identifier: EUPL-1.2
"""Anzeige der geltenden Leistungsgrenze im Rad-Snapshot."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, PathsConfig, TrainerConfig
from myrun_training.engine.bike import BikeTrainingEngine
from myrun_training.users import UserProfile
from myrun_training.web.app import create_app
from myrun_training.web.trainer_state import TrainerService
from myrun_training.workouts.model import Segment, Workout


@pytest.mark.parametrize(
    ('user_limit', 'device_limit', 'expected'),
    [(200, 300, 200), (500, 300, 300), (500, 600, 400), (None, None, 400)],
)
def test_display_limit_uses_all_existing_bounds(tmp_path, user_limit, device_limit, expected):
    service = TrainerService(tmp_path, sim=True)
    engine = BikeTrainingEngine(service, TrainerConfig(max_power_w=400))
    assert engine.snapshot()['bike']['max_power_w'] is None
    engine.load(
        Workout(id='bike', name='Bike', sport='bike', blocks=[
            Segment(duration_s=120, speed_mode='hold')]),
        UserProfile(id='test', name='Test', max_power_w=user_limit),
    )
    if device_limit is not None:
        service.trainer = SimpleNamespace(connected=False, power_range=SimpleNamespace(maximum=device_limit),
                                          inclination_range=None)
    assert engine.snapshot()['bike']['max_power_w'] == expected


def test_bike_limit_in_simulator_api_snapshot(tmp_path):
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / 'data'))), sim=True)
    with TestClient(app) as client:
        assert client.post('/api/users', json={'id': 'rider', 'name': 'Rider',
                           'ref_paces': {'10k': '6:00'}, 'max_power_w': 180}).status_code == 201
        workout = {'id': 'bike', 'name': 'Bike', 'sport': 'bike', 'blocks': [
            {'duration_s': 600, 'speed_mode': 'hold'}]}
        assert client.post('/api/workouts', json=workout).status_code == 201
        response = client.post('/api/training/load', json={'user': 'rider', 'workout': 'bike', 'sport': 'bike'})
        assert response.status_code == 200, response.text
        assert response.json()['snapshot']['bike']['max_power_w'] == 180
