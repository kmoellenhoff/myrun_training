# SPDX-License-Identifier: EUPL-1.2
"""Radprofilwerte in der Nutzerliste."""

from fastapi.testclient import TestClient

from myrun_training.config import Config, PathsConfig, TreadmillConfig
from myrun_training.web.app import create_app


def test_user_list_cycling_fields_match_individual_profiles(tmp_path):
    config = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")),
                    treadmill=TreadmillConfig(connect_on_start=False))
    app = create_app(config, sim=True)
    users = [
        {"id": "rad-a", "name": "Rad A", "ref_paces": {"10k": "6:00"},
         "ftp_w": 220, "weight_kg": 72.5, "max_power_w": 350},
        {"id": "rad-b", "name": "Rad B", "ref_paces": {"10k": "5:30"},
         "ftp_w": 180, "weight_kg": 65.0, "max_power_w": 280},
        {"id": "rad-c", "name": "Rad C", "ref_paces": {"10k": "7:00"}},
    ]
    fields = ("ftp_w", "weight_kg", "max_power_w")
    with TestClient(app) as client:
        for user in users:
            assert client.post("/api/users", json=user).status_code == 201
        response = client.get("/api/users")
        assert response.status_code == 200
        listed = {user["id"]: user for user in response.json()}
        assert set(listed) == {user["id"] for user in users}
        for user in users:
            single = client.get(f"/api/users/{user['id']}")
            assert single.status_code == 200
            assert {field: listed[user["id"]][field] for field in fields} == {
                field: single.json()[field] for field in fields
            } == {field: user.get(field) for field in fields}
