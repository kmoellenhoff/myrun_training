# SPDX-License-Identifier: EUPL-1.2
"""Datei- und Kalenderworkouts durch die Web-API, ohne echtes Konto oder Laufband."""

import base64
import json
from datetime import datetime, timezone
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
        {"id": "314", "date": "2026-11-28", "name": "Geplanter Lauf", "workout_id": None, "sport": "run"}]}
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
        return httpx.Response(200, json=[run, {**run, "id": 315}])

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
    assert "scene3d" not in loaded["snapshot"] and "ghost" not in loaded
    first_load_id = loaded["snapshot"]["load_id"]
    response = client.post(load_url, json={})
    assert response.status_code == 200, response.text
    loaded = response.json()
    assert "scene3d" not in loaded["snapshot"] and "ghost" not in loaded
    load_id = loaded["snapshot"]["load_id"]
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
    wait(lambda: training(client)["state"] == "paused", what="Pause")
    wait(lambda: client.get("/api/training").json()["can_finish"], what="Band steht")
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 200
    wait(lambda: training(client)["state"] in ("aborted", "finished"), what="Ende")
    assert client.get(history_url).json()[0]["workout_id"] == "icu-314"
    assert client.get("/api/workouts").json() == library


def test_calendar_load_rejects_changes_since_preview_without_touching_the_band(client, planned_run):
    url = f"/api/calendar/{USER['id']}/314"
    day = {"day": "2026-11-28"}
    preview = client.get(f"{url}/preview", params=day).json()
    assert client.post(f"{url}/load", params=day).status_code == 400

    planned_run["workout_file_base64"] = base64.b64encode(fit_workout(low_speed=2500)).decode()
    response = client.post(f"{url}/load", params={**day, "revision": preview["revision"]},
                           json={"course3d": {"kind": "workout_generated"}, "ghost": {"mode": "best"}})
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


def calendar_load_url(client, event_id=314):
    url = f"/api/calendar/{USER['id']}/{event_id}"
    day = "2026-11-28"
    preview = client.get(f"{url}/preview", params={"day": day})
    assert preview.status_code == 200, preview.text
    return f"{url}/load?day={day}&revision={preview.json()['revision']}"


def test_calendar_load_with_klaus_island_and_pace_ghost(client, planned_run):
    response = client.post(calendar_load_url(client), json={
        "course3d": {"kind": "island_fixed", "island": "klaus_island", "route_id": "gipfelrunde"},
        "ghost": {"mode": "pace", "pace_s_per_km": 330},
    })
    assert response.status_code == 200, response.text
    loaded = response.json()
    snapshot = loaded["snapshot"]
    assert snapshot["state"] == "ready" and snapshot["workout"]["id"] == "icu-314"
    assert snapshot["scene3d"]["course_id"] == "klaus_island"
    assert client.app_state.engine.course3d_choice["route_id"] == "gipfelrunde"
    assert loaded["ghost"] == {"mode": "pace", "active": True, "note": None}
    assert snapshot["ghost"]["label"] == "Pace 5:30 min/km"
    assert snapshot["limits"]["max_speed_kmh"] == 3.0
    assert all(write[0] != P.OP_START for write in client.app_state.sim_device.ftms_writes)


@pytest.mark.parametrize("body, detail", [
    ({"content": "{}", "headers": {"Content-Type": "text/plain"}}, "Content-Type application/json erforderlich"),
    ({"content": "{", "headers": {"Content-Type": "application/json"}}, "Ungültiges JSON"),
    ({"json": []}, "JSON-Objekt erwartet"),
    ({"json": {"course3d": {"kind": "loop_adapted", "loop_km": 0}}}, "course3d.loop_km"),
    ({"json": {"course3d": {"kind": "island_fixed", "island": []}}}, "course3d.island"),
    ({"json": {"course3d": {"kind": "island_fixed", "route_id": "unbekannt"}}}, "course3d.route_id: unbekannte Route"),
    ({"json": {"ghost": {"mode": "pace", "pace_s_per_km": "5:30"}}}, "ghost.pace_s_per_km"),
])
def test_calendar_load_rejects_invalid_options_without_touching_the_band(client, planned_run, body, detail):
    response = client.post(calendar_load_url(client), **body)
    assert response.status_code == 400 and detail in response.json()["detail"]
    assert training(client)["state"] == "idle"
    assert client.app_state.engine is None and not client.app_state.sim_device.writes


@pytest.mark.parametrize("choice, course_prefix", [
    ({"kind": "workout_generated"}, "workout"),
    ({"kind": "loop_adapted", "loop_km": 5}, "loop"),
])
def test_calendar_load_picks_best_and_last_ghosts_for_the_same_event_and_course(client, planned_run, choice, course_prefix):
    user = USER["id"]
    url = calendar_load_url(client)
    response = client.post(url, json={"course3d": choice})
    assert response.status_code == 200, response.text
    snapshot = response.json()["snapshot"]
    workout_id = snapshot["workout"]["id"]
    assert workout_id == "icu-314"
    course = client.app_state.engine.course3d_choice
    assert course["id"] == f"{course_prefix}_icu-314"
    assert course["loop_km"] == choice.get("loop_km")

    def save_previous_run(day, elapsed_s):
        start = datetime(2026, 11, day, 8, tzinfo=timezone.utc)
        summary = {"start": start.isoformat(), "workout": snapshot["workout"], "course3d": course,
                   "outcome": "finished", "totals": {"distance_m": 1000, "elapsed_s": elapsed_s}}
        samples = [{"state": "running", "elapsed_s": 0, "distance_m": 0},
                   {"state": "running", "elapsed_s": elapsed_s, "distance_m": 1000}]
        return client.app_state.history.save(user, workout_id, start, summary, samples)

    best = save_previous_run(25, 300)
    last = save_previous_run(26, 330)
    candidates_url = f"/api/history/{user}/ghost_candidates"
    params = {**choice, "workout_id": workout_id}
    if course_prefix == "loop":
        params["id"] = course["id"]
    candidates = client.get(candidates_url, params=params).json()
    assert candidates["count"] == 2
    assert candidates["best"]["run_id"] == best and candidates["last"]["run_id"] == last

    for mode, run_id in (("best", best), ("last", last)):
        response = client.post(url, json={"course3d": choice, "ghost": {"mode": mode}})
        assert response.status_code == 200, response.text
        assert response.json()["ghost"] == {"mode": mode, "active": True, "note": None}
        assert client.app_state.engine._ghost.source_run_id == run_id

    other_event_url = calendar_load_url(client, event_id=315)
    response = client.post(other_event_url, json={"course3d": choice, "ghost": {"mode": "last"}})
    assert response.status_code == 200, response.text
    loaded = response.json()
    assert loaded["snapshot"]["workout"]["id"] == "icu-315"
    assert loaded["snapshot"]["scene3d"]["course_id"] == f"{course_prefix}_icu-315"
    assert not loaded["ghost"]["active"] and "Noch kein früherer Lauf" in loaded["ghost"]["note"]

    if course_prefix == "loop":
        response = client.post(url, json={"course3d": {**choice, "loop_km": 6}, "ghost": {"mode": "best"}})
        assert response.status_code == 200, response.text
        loaded = response.json()
        assert loaded["snapshot"]["scene3d"]["course_id"] == course["id"]
        assert client.get("/api/training/course3d").json()["length_m"] == 6000
        assert not loaded["ghost"]["active"] and "Noch kein früherer Lauf" in loaded["ghost"]["note"]
        assert client.get(candidates_url, params={**params, "loop_km": 6}).json()["count"] == 0


def test_calendar_bike_fit_preview_load_and_sport_mismatch(client, monkeypatch):
    user = {**USER, 'ftp_w': 200}
    assert client.post('/api/users', json=user).status_code == 201
    set_calendar_key(client)
    encoder = Encoder()
    encoder.write_mesg({'mesg_num': 0, 'type': 'workout', 'manufacturer': 'development', 'product': 0})
    encoder.write_mesg({'mesg_num': 26, 'sport': 'cycling', 'num_valid_steps': 1, 'wkt_name': 'Rad'})
    encoder.write_mesg({'mesg_num': 27, 'message_index': 0, 'duration_type': 'time', 'duration_value': 60000,
                        'target_type': 'power', 'target_value': 0,
                        'custom_target_value_low': 80, 'custom_target_value_high': 100})
    bike_fit = bytes(encoder.close())
    ride = {'id': 42, 'start_date_local': '2026-11-28T08:00:00', 'category': 'WORKOUT',
            'type': 'Ride', 'name': 'Rad', 'workout_file_base64': base64.b64encode(bike_fit).decode()}
    run = {**ride, 'id': 43, 'type': 'Run', 'name': 'Lauf',
           'workout_file_base64': base64.b64encode(fit_workout()).decode()}
    def upstream(request):
        return httpx.Response(200, json=[ride, run])
    mock_calendar(monkeypatch, upstream)
    url = f'/api/calendar/{USER["id"]}'
    week = {'start': '2026-11-28', 'end': '2026-11-28'}
    assert [r['sport'] for r in client.get(url, params=week).json()['events']] == ['run']
    assert [r['sport'] for r in client.get(url, params={**week, 'sport': 'bike'}).json()['events']] == ['bike']
    params = {'day': '2026-11-28', 'sport': 'bike'}
    preview = client.get(f'{url}/42/preview', params=params)
    assert preview.status_code == 200, preview.text
    assert preview.json()['workout']['sport'] == 'bike'
    assert preview.json()['steps'][0]['power_w_start'] == 180
    assert client.get(f'{url}/42/preview', params={'day': '2026-11-28'}).status_code == 404
    loaded = client.post(f'{url}/42/load', params={**params, 'revision': preview.json()['revision']})
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()['snapshot']['sport'] == 'bike'
    assert not client.app_state.tm.connected and client.app_state.trainer_service.trainer is None
    ride['workout_file_base64'] = base64.b64encode(fit_workout()).decode()
    assert client.get(f'{url}/42/preview', params=params).status_code == 400
    assert client.post(f'{url}/42/import', params=params).status_code == 400
    run['workout_file_base64'] = base64.b64encode(bike_fit).decode()
    assert client.get(f'{url}/43/preview', params={'day': '2026-11-28'}).status_code == 400
