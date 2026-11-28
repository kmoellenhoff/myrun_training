# SPDX-License-Identifier: EUPL-1.2
"""Datei- und Kalenderworkouts durch die Web-API, ohne echtes Konto oder Laufband."""

import base64
import json
from pathlib import Path

import httpx
import pytest
from garmin_fit_sdk import Encoder
from test_web import USER, client, training, wait, wk  # noqa: F401 (client ist eine Fixture)

from myrun_training.ble import protocol as P
from myrun_training.workouts.model import FORMAT, VERSION


def fit_workout(file_type="workout", low_speed=2000):
    encoder = Encoder()
    encoder.write_mesg({"mesg_num": 0, "type": file_type, "manufacturer": "development", "product": 0})
    encoder.write_mesg({"mesg_num": 26, "sport": "running", "num_valid_steps": 3, "wkt_name": "Intervalle"})
    encoder.write_mesg({"mesg_num": 27, "message_index": 0, "duration_type": "time", "duration_value": 60_000,
                        "target_type": "speed", "target_value": 0,
                        "custom_target_value_low": low_speed, "custom_target_value_high": 3000})
    encoder.write_mesg({"mesg_num": 27, "message_index": 1, "duration_type": "distance", "duration_value": 50_000,
                        "target_type": "grade"})
    encoder.write_mesg({"mesg_num": 27, "message_index": 2, "duration_type": "repeat_until_steps_cmplt",
                        "duration_value": 0, "target_type": "open", "target_value": 3})
    return bytes(encoder.close())


def test_fit_upload_preserves_blocks_and_warns_about_unsupported_grade(client):
    response = client.post("/api/workouts/import", files={"file": ("lauf.FIT", fit_workout())})
    assert response.status_code == 201, response.text
    data = response.json()
    block, = data["workout"]["blocks"]
    assert block["count"] == 3
    fast, hills = block["segments"]
    assert fast["duration_s"] == 60 and fast["speed_kmh_start"] == fast["speed_kmh_end"] == 9
    assert hills["distance_m"] == 500 and hills["speed_mode"] == "hold" and hills["incline_pct_start"] == 0
    assert any("Mittelwert" in warning for warning in data["warnings"])
    assert any("grade" in warning for warning in data["warnings"])

    activity = client.post("/api/workouts/import", files={"file": ("activity.fit", fit_workout("activity"))})
    assert activity.status_code == 400 and "geplantes Workout" in activity.json()["detail"]


def test_json_upload_retains_incline_and_requires_explicit_overwrite(client):
    workout = {**wk("huegel"), "format": FORMAT, "version": VERSION}
    workout["blocks"][0].update(incline_pct_start=2.0, incline_pct_end=5.0)
    files = {"file": ("huegel.json", json.dumps(workout))}
    assert client.post("/api/workouts/import", files=files).status_code == 201
    assert client.post("/api/workouts/import", files=files).status_code == 409
    assert client.post("/api/workouts/import?overwrite=true", files=files).status_code == 201
    stored = client.get("/api/workouts/huegel").json()["blocks"][0]
    assert (stored["incline_pct_start"], stored["incline_pct_end"]) == (2.0, 5.0)
    workout["blocks"][0]["messages"] = [{"offset_s": float("nan"), "text": "Ungültig"}]
    assert client.post("/api/workouts/import?overwrite=true", files={"file": ("huegel.json", json.dumps(workout))}).status_code == 400
    assert client.get("/api/workouts/huegel").json()["blocks"][0] == stored


def set_calendar_key(client):
    key = Path(client.app_state.config.paths.data_dir) / "secrets" / USER["id"] / "intervals-icu.key"
    key.parent.mkdir(parents=True)
    key.write_text("synthetic-key\n")
    key.chmod(0o600)
    return key


def mock_calendar(monkeypatch, upstream):
    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(transport=httpx.MockTransport(upstream), **kw))


def test_calendar_filters_and_imports_without_starting_training(client, monkeypatch):
    user = USER["id"]
    assert client.post("/api/users", json=USER).status_code == 201
    url = f"/api/calendar/{user}"
    week = {"start": "2026-11-23", "end": "2026-11-29"}
    assert client.get(url, params=week).status_code == 503
    key = set_calendar_key(client)
    run = {"id": 314, "start_date_local": "2026-11-28T08:00:00", "category": "WORKOUT",
           "type": "Run", "name": "Geplanter Lauf"}

    def upstream(request):
        assert request.method == "GET"
        assert request.url.host == "intervals.icu" and request.url.path == "/api/v1/athlete/0/events"
        assert request.headers["Authorization"] == "Basic " + base64.b64encode(b"API_KEY:synthetic-key").decode()
        assert request.url.params["category"] == "WORKOUT"
        if request.url.params.get("ext") == "fit":
            assert request.url.params["newest"] == request.url.params["oldest"] == "2026-11-28"
            assert request.url.params["resolve"] == "true"
            return httpx.Response(200, json=[{**run, "workout_file_base64": base64.b64encode(fit_workout()).decode()}])
        assert [request.url.params[key] for key in ("oldest", "newest")] == list(week.values())
        return httpx.Response(200, json=[run, {**run, "id": 2, "type": "Ride"},
                                         {**run, "id": 3, "start_date_local": "2026-11-30T00:00:00"}])

    mock_calendar(monkeypatch, upstream)
    assert client.get(url, params=week).json() == {"events": [
        {"id": "314", "date": "2026-11-28", "name": "Geplanter Lauf", "workout_id": None}]}
    import_url = f"{url}/314/import?day=2026-11-28"
    assert client.post("/api/workouts", json=wk("icu-314")).status_code == 201
    assert client.get(url, params=week).json()["events"][0]["workout_id"] is None
    assert client.post(import_url).status_code == 409
    assert client.delete("/api/workouts/icu-314").status_code == 200
    response = client.post(import_url)
    assert response.status_code == 201, response.text
    assert response.json()["workout"]["id"] == "icu-314"
    assert client.get(url, params=week).json()["events"][0]["workout_id"] == "icu-314"
    assert client.post(import_url).status_code == 409
    assert client.app_state.sim_device.ftms_writes == []
    assert client.delete(f"/api/users/{user}").status_code == 200
    assert not key.exists()


@pytest.fixture
def planned_run(client, monkeypatch):
    assert client.post("/api/users", json=USER).status_code == 201
    set_calendar_key(client)
    run = {"id": 314, "start_date_local": "2026-11-28T08:00:00", "category": "WORKOUT",
           "type": "Run", "name": "Geplanter Lauf", "workout_file_base64": base64.b64encode(fit_workout()).decode()}

    def upstream(request):
        params = request.url.params
        assert params["oldest"] == params["newest"]
        assert params["ext"] == "fit" and params["resolve"] == "true"
        return httpx.Response(200, json=[run])

    mock_calendar(monkeypatch, upstream)
    return run


def test_calendar_preview_is_read_only_and_uses_the_exact_day(client, planned_run):
    url = f"/api/calendar/{USER['id']}/314"
    sim = client.app_state.sim_device
    library = client.get("/api/workouts").json()
    response = client.get(f"{url}/preview?day=2026-11-28")
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["workout"]["id"] == "icu-314" and preview["workout"]["source"] == "intervals.icu"
    assert preview["user"]["id"] == USER["id"] and len(preview["steps"]) == 6 and preview["profile_points"]
    assert preview["limits"]["max_speed_kmh"] == 3.0
    assert any("Mittelwert" in warning for warning in preview["warnings"])
    assert client.get(f"{url}/preview?day=2026-11-29").status_code == 404
    assert client.post(f"{url}/load", params={"day": "2026-11-29", "revision": preview["revision"]}).status_code == 404
    assert client.post(f"{url}/load").status_code == 400
    planned_run.pop("workout_file_base64")
    assert client.get(f"{url}/preview?day=2026-11-28").status_code == 422
    assert client.post(f"{url}/load", params={"day": "2026-11-28", "revision": preview["revision"]}).status_code == 422
    assert client.get("/api/workouts").json() == library
    assert training(client)["state"] == "idle" and not sim.writes


def test_calendar_load_requires_current_confirmation_and_preserves_the_training_limits(client, planned_run):
    url = f"/api/calendar/{USER['id']}/314"
    day = "2026-11-28"
    revision = client.get(f"{url}/preview", params={"day": day}).json()["revision"]
    load_url = f"{url}/load?day={day}&revision={revision}"
    start_url = "/api/training/start"
    history_url = f"/api/history/{USER['id']}"
    sim = client.app_state.sim_device
    library = client.get("/api/workouts").json()
    assert client.post(load_url, headers={"Origin": "https://example.test"}).status_code == 403
    response = client.post(load_url)
    assert response.status_code == 200, response.text
    loaded = response.json()
    assert loaded["prepare"]["ready"] and loaded["snapshot"]["state"] == "ready"
    assert loaded["snapshot"]["workout"]["id"] == "icu-314"
    assert loaded["snapshot"]["limits"]["max_speed_kmh"] == 3.0
    first_load_id = loaded["snapshot"]["load_id"]
    load_id = client.post(load_url).json()["snapshot"]["load_id"]
    assert load_id and load_id != first_load_id
    assert training(client)["load_id"] == load_id
    assert client.post(start_url, json={"load_id": load_id}).status_code == 400
    assert client.post(start_url, json={"confirm": True}).status_code == 409
    assert client.post(start_url, json={"confirm": True, "load_id": first_load_id}).status_code == 409
    assert training(client)["state"] == "ready"
    assert all(write[0] != P.OP_START for write in sim.ftms_writes)
    assert client.get(history_url).json() == []
    assert client.get("/api/workouts").json() == library

    assert client.post(start_url, json={"confirm": True, "load_id": load_id}).status_code == 200
    wait(lambda: training(client)["state"] == "running" and sim.speed_set == 3.0, what="Tempo 3,0")
    assert client.post(load_url).status_code == 409
    assert training(client)["load_id"] == load_id
    assert client.post("/api/stop").json()["stop_confirmed"]
    assert client.get(history_url).json()[0]["workout_id"] == "icu-314"
    assert client.get("/api/workouts").json() == library


def test_calendar_load_rejects_changes_since_preview_without_touching_the_band(client, planned_run):
    url = f"/api/calendar/{USER['id']}/314"
    day = {"day": "2026-11-28"}
    preview = client.get(f"{url}/preview", params=day).json()
    assert client.post(f"{url}/load", params=day).status_code == 400

    planned_run["workout_file_base64"] = base64.b64encode(fit_workout(low_speed=2500)).decode()
    response = client.post(f"{url}/load", params={**day, "revision": preview["revision"]})
    assert response.status_code == 409 and "Vorschau" in response.json()["detail"]
    updated = client.get(f"{url}/preview", params=day).json()
    assert updated["workout"]["id"] == preview["workout"]["id"]
    assert updated["steps"] != preview["steps"] and updated["revision"] != preview["revision"]

    profile = {**USER, "max_speed_kmh": 2.5, "max_incline_pct": 4.0}
    assert client.put(f"/api/users/{USER['id']}", json=profile).status_code == 200
    assert client.post(f"{url}/load", params={**day, "revision": updated["revision"]}).status_code == 409
    latest = client.get(f"{url}/preview", params=day).json()
    assert latest["limits"]["max_speed_kmh"] == 2.5 and latest["limits"]["max_incline_pct"] == 4.0
    assert latest["revision"] != updated["revision"]
    snapshot = training(client)
    assert snapshot["limits"]["max_speed_kmh"] == 3.0
    assert snapshot["state"] == "idle" and snapshot["load_id"] is None
    assert not client.app_state.sim_device.writes
