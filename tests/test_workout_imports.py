# SPDX-License-Identifier: EUPL-1.2
"""Datei- und Kalenderimport durch die Web-API, ohne echtes Konto oder Laufband."""

import base64
import json
from pathlib import Path

import httpx
from garmin_fit_sdk import Encoder
from test_web import USER, client, wk  # noqa: F401 (client ist eine Fixture)

from myrun_training.workouts.model import FORMAT, VERSION


def fit_workout(file_type="workout"):
    encoder = Encoder()
    encoder.write_mesg({"mesg_num": 0, "type": file_type, "manufacturer": "development", "product": 0})
    encoder.write_mesg({"mesg_num": 26, "sport": "running", "num_valid_steps": 3, "wkt_name": "Intervalle"})
    encoder.write_mesg({"mesg_num": 27, "message_index": 0, "duration_type": "time", "duration_value": 60_000,
                        "target_type": "speed", "target_value": 0,
                        "custom_target_value_low": 2000, "custom_target_value_high": 3000})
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


def test_calendar_filters_and_imports_without_starting_training(client, monkeypatch):
    user = USER["id"]
    assert client.post("/api/users", json=USER).status_code == 201
    url = f"/api/calendar/{user}"
    week = {"start": "2026-11-23", "end": "2026-11-29"}
    assert client.get(url, params=week).status_code == 503
    key = Path(client.app_state.config.paths.data_dir) / "secrets" / user / "intervals-icu.key"
    key.parent.mkdir(parents=True)
    key.write_text("synthetic-key\n")
    key.chmod(0o600)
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

    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(transport=httpx.MockTransport(upstream), **kw))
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
