# SPDX-License-Identifier: EUPL-1.2
"""H7: 3D-Katalog, Endpunkte, Auswahl beim Laden und Snapshot-Feld `scene3d`."""

import json

import pytest
from test_engine import USER, ERig, S, seg, workout
from test_web import USER as WEB_USER
from test_web import client, setup_training, start_running, training, wait, wk  # noqa: F401

from myrun_training.courses import catalog
from myrun_training.courses.course3d import validate_course3d
from myrun_training.courses.generate import generate_workout_course
from myrun_training.courses.scene3d import distance_position, height_at, interval_position
from myrun_training.web import api as web_api


# --------------------------------------------------------------------------- Katalog
def test_catalog_list_and_get_validated():
    items = catalog.list_courses()
    ids = {c["id"] for c in items}
    assert {"klaus_island", "klaus_island_follow", "track_400", "beispiel_insel_fest"} <= ids
    kinds = {c["id"]: c["kind"] for c in items}
    assert kinds["klaus_island"] == "island_fixed" and kinds["klaus_island_follow"] == "island_follow"
    assert kinds["track_400"] == "track_400"
    assert all(set(c) - {"routes"} == {"id", "name", "kind", "length_m"} for c in items)
    assert {r["id"] for r in next(c for c in items if c["id"] == "klaus_island")["routes"]} >= {"kuestenrunde"}
    for cid in ids:
        validate_course3d(catalog.get_course(cid))
    assert catalog.get_course("klaus_island") is catalog.get_course("klaus_island")      # einmal je Prozess


@pytest.mark.parametrize("bad", ["", "../x", "..%2fx", "Klaus", "a/b", "x" * 80, "klaus_island.json"])
def test_catalog_rejects_bad_ids(bad):
    with pytest.raises(Exception):
        catalog.get_course(bad)


# --------------------------------------------------------------------------- Endpunkte
def test_courses3d_endpoints(client):
    r = client.get("/api/courses3d")
    assert r.status_code == 200
    data = r.json()
    assert any(c["id"] == "klaus_island" for c in data["courses"])
    assert "workout_generated" in data["generators"]
    one = client.get("/api/courses3d/track_400")
    assert one.status_code == 200
    validate_course3d(one.json())
    assert client.get("/api/courses3d/gibt_es_nicht").status_code == 404
    for url in ("/api/courses3d/..%2f..%2fetc%2fpasswd", "/api/courses3d/%2e%2e", "/api/courses3d/A.B",
                "/api/courses3d/klaus_island.json"):
        assert client.get(url).status_code in (400, 404), url


def test_training_course3d_404_without_choice(client):
    assert client.get("/api/training/course3d").status_code == 404
    setup_training(client)
    r = client.get("/api/training/course3d")
    assert r.status_code == 404 and r.json()["detail"] == "Kein 3D-Kurs gewählt"
    assert "scene3d" not in training(client)


def load_with(c, course3d, workout=None):
    assert c.post("/api/users", json=WEB_USER).status_code in (201, 409)
    w = workout or wk()
    assert c.post("/api/workouts", json=w).status_code in (201, 409)
    return c.post("/api/training/load", json={"user": WEB_USER["id"], "workout": w["id"], "course3d": course3d})


@pytest.mark.parametrize("kind,cid,positioning", [
    ("island_fixed", "klaus_island", "distance"), ("island_follow", "klaus_island_follow", "distance"),
    ("track_400", "track_400", "distance"), ("workout_generated", None, "interval")])
def test_load_with_each_kind(client, kind, cid, positioning):
    r = load_with(client, {"kind": kind})
    assert r.status_code == 200, r.text
    course = client.get("/api/training/course3d").json()
    validate_course3d(course)
    assert course["kind"] == kind and (cid is None or course["id"] == cid)
    sc = r.json()["snapshot"]["scene3d"]
    assert sc["kind"] == kind and sc["positioning"] == positioning and sc["course_progress_m"] == 0.0
    assert sc["course_id"] == course["id"] and sc["length_m"] == course["length_m"]


def test_load_loop_adapted(client):
    r = load_with(client, {"kind": "loop_adapted", "loop_km": 5})
    if web_api.loop_generator() is None:
        assert r.status_code == 409 and "noch nicht verfügbar" in r.json()["detail"]
        assert client.get("/api/courses3d").json()["generators"] == ["workout_generated"]
        assert client.get("/api/training/course3d").status_code == 404
    else:
        assert r.status_code == 200, r.text
        assert client.get("/api/courses3d").json()["generators"] == ["workout_generated", "loop_adapted"]


def test_load_loop_adapted_with_generator(client, monkeypatch):
    seen = {}

    def fake(workout, user, loop_km):
        seen["km"] = loop_km
        c = json.loads(json.dumps(generate_workout_course(workout, user)))
        c["kind"], c["id"] = "loop_adapted", "loop_test"
        return c

    monkeypatch.setattr(web_api, "loop_generator", lambda: fake)
    r = load_with(client, {"kind": "loop_adapted", "loop_km": 4.5})
    assert r.status_code == 200, r.text
    assert seen["km"] == 4.5
    assert r.json()["snapshot"]["scene3d"]["positioning"] == "interval"
    assert "loop_adapted" in client.get("/api/courses3d").json()["generators"]


@pytest.mark.parametrize("bad", [{"kind": "wolke"}, {}, "island_fixed", {"kind": 5}, {"kind": "loop_adapted"},
                                 {"kind": "loop_adapted", "loop_km": -1}, {"kind": "loop_adapted", "loop_km": 1e9},
                                 {"kind": "loop_adapted", "loop_km": True}])
def test_load_invalid_course3d_is_400(client, bad):
    assert load_with(client, bad).status_code == 400


def test_load_without_choice_keeps_no_course(client):
    load_with(client, {"kind": "track_400"})
    assert client.get("/api/training/course3d").status_code == 200
    setup_training(client)                      # erneut laden ohne Wahl
    assert client.get("/api/training/course3d").status_code == 404
    assert "scene3d" not in training(client)


def test_summary_records_choice(client):
    start_running(client)
    assert "course3d" not in client.app_state.engine.build_summary()      # ohne Wahl kein Vermerk
    assert client.post("/api/stop").status_code == 200
    wait(lambda: training(client)["state"] == "paused", what="Pause")
    wait(lambda: client.get("/api/training").json()["can_finish"], what="Band steht")
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 200
    wait(lambda: training(client)["state"] in ("aborted", "finished"), what="Ende")
    assert load_with(client, {"kind": "track_400"}).status_code == 200
    s = client.app_state.engine.build_summary()
    assert s["course3d"] == {"kind": "track_400", "id": "track_400", "loop_km": None, "name": "400-m-Bahn",
                             "length_m": 400.0, "closed": True, "seed": 0}      # H10: Geometrie für GPS-Nachbau


# --------------------------------------------------------------------------- Rechenfunktionen
def test_height_and_positions():
    prof = [[0.0, 0.0], [100.0, 10.0], [200.0, 0.0]]
    assert height_at(prof, 50) == 5.0 and height_at(prof, 150) == 5.0
    assert height_at(prof, -5) == 0.0 and height_at(prof, 999) == 0.0 and height_at([], 3) == 0.0
    closed = {"closed": True, "length_m": 400.0}
    assert distance_position(closed, 1050.0) == pytest.approx(250.0)
    assert distance_position({"closed": False, "length_m": 400.0}, 1050.0) == 400.0
    c = {"length_m": 1000.0, "steps": [{"start_m": 0, "end_m": 400}, {"start_m": 400, "end_m": 900}]}
    assert interval_position(c, 1, 0.5, finished=False) == pytest.approx(650.0)
    assert interval_position(c, 1, 7.0, finished=False) == 900.0
    assert interval_position(c, 1, 0.5, finished=True) == 1000.0


# --------------------------------------------------------------------------- Engine-Snapshot
@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


def choice(kind, cid):
    return {"kind": kind, "id": cid, "loop_km": None}




async def test_snapshot_distance_modulo_closed(er):
    er.engine.load(workout(seg(dur=600, v0=8.0)), USER)
    assert "scene3d" not in er.engine.snapshot()
    track = catalog.get_course("track_400")
    er.engine.set_course3d(track, choice("track_400", "track_400"))
    er.engine._distance = 1050.0
    sc = er.engine.snapshot()["scene3d"]
    assert sc == {"course_id": "track_400", "kind": "track_400", "positioning": "distance",
                  "course_progress_m": 250.0, "altitude_rel_m": 0.0, "length_m": 400.0, "closed": True}


async def test_snapshot_distance_static_altitude(er):
    er.engine.load(workout(seg(dur=600, v0=8.0)), USER)
    island = catalog.get_course("klaus_island")
    er.engine.set_course3d(island, choice("island_fixed", "klaus_island"))
    er.engine._distance = 10_000.0 + 6500.0
    sc = er.engine.snapshot()["scene3d"]
    assert sc["course_progress_m"] == 6500.0
    assert sc["altitude_rel_m"] == pytest.approx(height_at(island["elevation"]["profile"], 6500.0), abs=0.06)
    assert sc["altitude_rel_m"] > 10.0


async def test_snapshot_interval_progress_pause_end(er):
    wk3 = workout(seg("a", dur=100, v0=6.0), seg("b", dist=500, v0=8.0, i0=3.0), seg("c", dur=100, v0=6.0))
    er.engine.load(wk3, USER)
    course = generate_workout_course(wk3, USER)
    er.engine.set_course3d(course, choice("workout_generated", course["id"]))
    steps = course["steps"]
    eng = er.engine
    assert eng.snapshot()["scene3d"]["course_progress_m"] == 0.0
    eng._state = S.running
    eng._begin_step(1)
    eng._distance = 250.0
    eng._step_dist0 = 0.0
    sc = eng.snapshot()["scene3d"]
    mid = steps[1]["start_m"] + 0.5 * (steps[1]["end_m"] - steps[1]["start_m"])
    assert sc["positioning"] == "interval" and sc["course_progress_m"] == pytest.approx(mid, abs=0.06)
    assert sc["altitude_rel_m"] == pytest.approx(height_at(course["elevation"]["profile"], mid), abs=0.06)
    eng._state = S.paused                       # Pause: Fortschritt eingefroren, Position bleibt
    assert eng.snapshot()["scene3d"]["course_progress_m"] == sc["course_progress_m"]
    eng._state = S.finished
    eng._outcome = "finished"
    assert eng.snapshot()["scene3d"]["course_progress_m"] == pytest.approx(course["length_m"], abs=0.06)


async def test_snapshot_follow_incline_altitude_rises(er):
    er.engine.load(workout(seg(dur=600, v0=8.0)), USER)
    follow = catalog.get_course("klaus_island_follow")
    er.engine.set_course3d(follow, choice("island_follow", "klaus_island_follow"))
    assert er.engine.snapshot()["scene3d"]["altitude_rel_m"] == 0.0
    rows = [{"state": "running", "distance_m": float(100 * i), "incline_set_pct": 4.0, "incline_meas_pct": 4.0,
             "elapsed_s": float(30 * i)} for i in range(1, 11)]
    er.engine.recorder.samples.extend(rows)
    er.engine._distance = 1000.0
    sc = er.engine.snapshot()["scene3d"]
    assert sc["altitude_rel_m"] == pytest.approx(36.0, abs=0.2)     # 900 m * 4 % (erster Punkt zählt 0)
    er.engine.recorder.samples.append({"state": "running", "distance_m": 1100.0, "incline_set_pct": 49.0,
                                       "incline_meas_pct": 49.0, "elapsed_s": 331.0})        # Ausreißer wird gefiltert
    er.engine._distance = 1100.0
    assert er.engine.snapshot()["scene3d"]["altitude_rel_m"] == pytest.approx(40.0, abs=0.2)


async def test_broken_course_does_not_disturb_snapshot(er):
    er.engine.load(workout(seg(dur=600, v0=8.0)), USER)
    er.engine.set_course3d({"kind": "track_400"}, choice("track_400", "x"))
    snap = er.engine.snapshot()
    assert "scene3d" not in snap and snap["state"] == "idle"
    er.engine.set_course3d({"id": "x", "kind": "workout_generated", "length_m": 100.0, "steps": []}, choice("workout_generated", "x"))
    assert er.engine.snapshot()["scene3d"]["positioning"] == "distance"


def test_real_loop_generator_signature_and_load(client):
    """adapt.generate_adapted_course (H3c) wird von loop_generator() gefunden und beim Laden benutzt (kein 409)."""
    gen = web_api.loop_generator()
    assert gen is not None
    r = load_with(client, {"kind": "loop_adapted", "loop_km": 5})
    assert r.status_code == 200, r.text
    course = client.get("/api/training/course3d").json()
    validate_course3d(course)
    assert course["kind"] == "loop_adapted" and course["closed"] is True
    assert r.json()["snapshot"]["scene3d"]["kind"] == "loop_adapted"
