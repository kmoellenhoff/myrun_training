# SPDX-License-Identifier: EUPL-1.2
"""Wenden bleibt reine Routenführung, auch über die REST-Schnittstelle."""
from unittest.mock import AsyncMock

import pytest
from myrun_training.engine import EngineState
from test_scene3d import load_with
from test_web import client  # noqa: F401


@pytest.mark.parametrize("state", [EngineState.running, EngineState.paused])
def test_turn_api_preserves_distance_and_sends_no_belt_commands(client, state, monkeypatch):
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    eng = client.app_state.engine
    monkeypatch.setattr(eng, "_state", state)
    eng._distance = 40.1234
    eng._apply_targets = AsyncMock()
    before = list(eng.tm._client.ftms_writes) if hasattr(eng.tm, "_client") and hasattr(eng.tm._client, "ftms_writes") else None
    response = client.post("/api/training/turn_around")
    assert response.status_code == 200, response.text
    result = response.json()["turn"]
    assert result["edge_id"] == "kueste_1~r"
    assert result["at_m"] == 40.1234
    scene = eng.snapshot()["scene3d"]
    assert scene["route_distance_m"] == 40.1
    assert scene["route_turn"] == result
    assert scene["route_segments"][-1]["edge_offset_m"] == result["edge_offset_m"]
    assert scene["route_segments"][-1]["start_m"] == 40.1234
    assert client.post("/api/training/turn_around").status_code == 409
    eng._apply_targets.assert_not_awaited()
    if before is not None:
        assert eng.tm._client.ftms_writes == before
    eng._state = EngineState.idle


def test_turn_rejects_missing_network_and_inactive_training(client):
    assert client.post("/api/training/turn_around").status_code == 409
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    assert client.post("/api/training/turn_around").status_code == 409
    assert client.app_state.engine.snapshot()["scene3d"]["can_turn"] is False


def test_reload_clears_turn_and_invalid_ghost_route(client, monkeypatch):
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    eng = client.app_state.engine
    monkeypatch.setattr(eng, "_state", EngineState.running)
    eng._distance = 20
    assert client.post("/api/training/turn_around").status_code == 200
    eng._state = EngineState.idle
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    eng = client.app_state.engine
    assert eng._last_turn_time is None and eng._route_turn is None
    eng.set_ghost({"mode": "last", "series": [(0, 0), (100, 100)],
                   "route_segments": [{"edge_id": "x", "start_m": "kaputt"}]})
    assert eng._ghost_segments is None
    assert eng.snapshot()["scene3d"]
    eng.set_ghost(None)
    assert eng._ghost_segments is None


def test_ghost_divergence_hides_immediately(client):
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    eng = client.app_state.engine
    eng.set_ghost({"mode": "last", "series": [(0, 0), (1000, 1000)], "route_segments": [
        {"edge_id": "kueste_1", "start_m": 0, "length_m": 100},
        {"edge_id": "stadion_zufahrt", "start_m": 100, "length_m": 200},
    ]})
    eng._distance = 100.1
    assert eng._ghost_matches_route() is False
    assert "ghost_route_distance_m" not in eng.snapshot()["scene3d"]


def test_reverse_branch_is_replayed_without_turn(client):
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    eng = client.app_state.engine
    eng._distance = 150
    eng.route_choice("n_dorf_ab", "stadion_zurueck~r")
    eng._distance = 250
    scene = eng.snapshot()["scene3d"]
    assert scene["edge_id"] == "stadion_zurueck~r"
    assert "route_turn" not in scene
    assert scene["route_segments"][-1]["edge_id"] == "stadion_zurueck~r"
    assert scene["route_segments"][-1]["start_m"] == pytest.approx(248, abs=0.2)
