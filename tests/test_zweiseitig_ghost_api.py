"""Ausdrückliche Auswahl einer aufgezeichneten Gegenrichtung über die API."""
from test_h12 import C_ISLAND, WEB_USER, load_ghost, save_run
from test_web import client  # noqa: F401


def test_select_recorded_reverse_run_by_id(client):
    user = WEB_USER["id"]
    assert client.post("/api/users", json=WEB_USER).status_code in (201, 409)
    segments = [
        {"edge_id": "kueste_1", "start_m": 0, "length_m": 50},
        {"edge_id": "kueste_1~r", "start_m": 50, "length_m": 50, "edge_offset_m": 50},
    ]
    run = save_run(client.app_state.history, 1, course3d={**C_ISLAND, "route": {"edges": segments}},
                   dist=600, el=300, user=user)
    candidates = client.get(f"/api/history/{user}/ghost_candidates", params={"kind": "island_fixed"})
    assert candidates.status_code == 200
    data = candidates.json()
    assert data["count"] == 0 and data["best"] is None and data["last"] is None
    assert [row["run_id"] for row in data["variants"]] == [run]
    assert "route_segments" not in data["variants"][0]

    response = load_ghost(client, {"mode": "best", "run_id": run}, {"kind": "island_fixed"})
    assert response.status_code == 200, response.text
    assert response.json()["ghost"]["active"] is True
    engine = client.app_state.engine
    assert engine._ghost.source_run_id == run
    assert engine._ghost_segments == [{**segments[0], "edge_offset_m": 0}, segments[1]]
    assert engine._ghost.series[-1] == (300.0, 600.0)
    client.post("/api/stop")
