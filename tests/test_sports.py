# SPDX-License-Identifier: EUPL-1.2
"""Tests für Sportarten-Liste (sports.py) und Endpunkt GET /api/sports."""

import pytest
from fastapi.testclient import TestClient

from myrun_training import sports
from myrun_training.config import Config, LimitsConfig, PathsConfig
from myrun_training.web.app import create_app


@pytest.fixture
def client(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as c:
        yield c


def test_sports_module_defaults():
    assert sports.BIKE_AVAILABLE is False
    assert sports.list_sports() == [
        {"id": "run", "name": "Laufen", "device": "treadmill", "available": True},
        {"id": "bike", "name": "Radfahren", "device": "trainer", "available": False},
    ]


def test_api_sports_default(client):
    r = client.get("/api/sports")
    assert r.status_code == 200
    assert r.json() == [
        {"id": "run", "name": "Laufen", "device": "treadmill", "available": True},
        {"id": "bike", "name": "Radfahren", "device": "trainer", "available": False},
    ]


def test_api_sports_bike_available_toggle(client, monkeypatch):
    monkeypatch.setattr(sports, "BIKE_AVAILABLE", True)
    r = client.get("/api/sports")
    assert r.status_code == 200
    data = r.json()
    assert data == [
        {"id": "run", "name": "Laufen", "device": "treadmill", "available": True},
        {"id": "bike", "name": "Radfahren", "device": "trainer", "available": True},
    ]
