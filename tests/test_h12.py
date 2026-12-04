# SPDX-License-Identifier: EUPL-1.2
"""H12: Geister-Tempomacher (bester/letzter Lauf, feste Pace) und Tempo-Schrittweite 0,5 km/h."""

import asyncio
import csv
import inspect
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from conftest import wait_until
from test_engine import ERig, S, seg, workout
from test_scene3d import load_with
from test_web import USER as WEB_USER
from test_web import client, start_running, training, wait  # noqa: F401

from myrun_training.courses import catalog
from myrun_training.courses.scene3d import distance_position
from myrun_training.engine import EngineError
from myrun_training.engine import runner as runner_mod
from myrun_training.engine.recorder import SAMPLE_COLUMNS
from myrun_training.engine.runner import GhostRunner, TrainingEngine
from myrun_training.history import GHOST_MIN_DISTANCE_M, HistoryStore, ghost_course_key
from myrun_training.users import UserProfile

USER = UserProfile(id="laeufer_a", name="Läufer A", ref_paces_s_per_km={"10k": 360.0})
STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
SRC = Path(__file__).resolve().parents[1] / "src" / "myrun_training"


@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


@pytest.fixture
async def er_cap(tmp_path):
    r = ERig(tmp_path, cap=True)
    yield r
    await r.close()


# ------------------------------------------------------------------ Teil A: Schrittweite 0,5
def test_speed_step_is_half_kmh_everywhere():
    from myrun_training import cli
    assert cli.SPEED_STEP_KMH == 0.5
    cli_src = (SRC / "cli.py").read_text(encoding="utf-8")
    assert "0.1 if" not in cli_src and "(SPEED_STEP_KMH if" in cli_src
    # Oberfläche: großes +/− (Tempo ±5 %) statt der Tasten „Tempo −/+0,5“
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "createPlusMinus" in live and "SPEED_STEP_KMH" not in live and "speed_delta_kmh" not in live
    pm = (STATIC / "plus-minus-model.js").read_text(encoding="utf-8")
    assert "speed_delta_pct: d * PM_STEP_PCT" in pm and "delta_pct: d * PM_STEP_PCT" in pm
    walk = (STATIC / "walk-speed-ui.js").read_text(encoding="utf-8")
    assert "delta_kmh" not in walk and "−0,5" not in walk and "+0,5" not in walk


async def test_plus_half_step_is_capped_under_global_limit(er_cap):
    await er_cap.go(workout(seg("a", dur=60, v0=2.8)))
    await er_cap.until_step(1)
    await wait_until(lambda: abs(er_cap.sim.speed_set - 2.8) < 1e-9, what="Tempo 2,8")
    off = await er_cap.engine.adjust_speed(0.5)
    assert off == pytest.approx(0.2)                         # Plan 2,8 + 0,5 würde 3,3: gekappt auf 3,0
    assert er_cap.sim.speed_set == 3.0 and max(er_cap.speeds()) <= 3.0
    er_cap.assert_whitelist()


# ------------------------------------------------------------------ Kurs-Schlüssel
def test_course_key_basics():
    assert ghost_course_key(None, "w") is None
    assert ghost_course_key({"kind": "island_fixed"}, "w") is None        # ohne Kurs-ID
    k = ghost_course_key({"kind": "island_terrain", "id": "klaus_island", "route_id": "gipfelrunde", "loop_km": None}, "w1")
    assert k == {"kind": "island_terrain", "id": "klaus_island", "route_id": "gipfelrunde", "workout_id": None, "loop_km": None}
    gen = ghost_course_key({"kind": "workout_generated", "id": "workout_w1"}, "w1")
    assert gen["workout_id"] == "w1" and gen != ghost_course_key({"kind": "workout_generated", "id": "workout_w1"}, "w2")
    a = ghost_course_key({"kind": "loop_adapted", "id": "loop_x", "loop_km": 5.0}, "w1")
    assert a != ghost_course_key({"kind": "loop_adapted", "id": "loop_x", "loop_km": 6.0}, "w1")


# ------------------------------------------------------------------ Historie: Kandidaten und Zeitreihe
def rows_of(spec):
    """spec: [(state, elapsed_s, distance_m)] → Sample-Zeilen."""
    out = []
    for state, e, d in spec:
        row = {c: None for c in SAMPLE_COLUMNS}
        row.update(state=state, elapsed_s=e, distance_m=d, connected=True)
        out.append(row)
    return out


def save_run(store, day, *, course3d, workout_id="kurz", dist=1000.0, el=300.0, samples=None, user="laeufer_a"):
    start = datetime(2026, 11, day, 8, 0, 0, tzinfo=timezone.utc)
    summary = {"start": start.isoformat(), "workout": {"id": workout_id, "name": "Kurz"}, "outcome": "finished",
               "totals": {"distance_m": dist, "elapsed_s": el}}
    if course3d is not None:
        summary["course3d"] = course3d
    return store.save(user, workout_id, start, summary,
                      samples if samples is not None else rows_of([("running", 0.0, 0.0), ("running", el, dist)]))


C_ISLAND = {"kind": "island_fixed", "id": "klaus_island", "loop_km": None}


def test_candidates_best_last_and_filters(tmp_path):
    st = HistoryStore(tmp_path)
    key = ghost_course_key(C_ISLAND, "kurz")
    slow = save_run(st, 1, course3d=C_ISLAND, dist=1000, el=360)       # 10,0 km/h
    fast = save_run(st, 2, course3d=C_ISLAND, dist=1000, el=300)       # 12,0 km/h = bester
    newest = save_run(st, 3, course3d=C_ISLAND, dist=1000, el=330)     # letzter
    save_run(st, 4, course3d=C_ISLAND, dist=GHOST_MIN_DISTANCE_M - 1, el=60)                      # zu kurz
    save_run(st, 5, course3d={**C_ISLAND, "route_id": "gipfelrunde"})                             # andere Route
    save_run(st, 6, course3d={**C_ISLAND, "kind": "island_follow", "id": "klaus_island_follow"})  # anderer Kurs
    save_run(st, 7, course3d=None)                                                                # ohne 3D-Kurs
    save_run(st, 8, course3d=C_ISLAND, user="laeufer_b")                                          # anderer Nutzer
    cands = st.ghost_candidates("laeufer_a", key)
    assert [c["run_id"] for c in cands] == [newest, fast, slow]                                   # neueste zuerst
    assert st.ghost_pick("laeufer_a", key, "best")["run_id"] == fast
    assert st.ghost_pick("laeufer_a", key, "last")["run_id"] == newest
    assert st.ghost_pick("laeufer_a", ghost_course_key({**C_ISLAND, "route_id": "x"}, "kurz"), "best") is None
    assert st.ghost_candidates("laeufer_a", None) == []
    best = st.ghost_pick("laeufer_a", key, "best")
    assert best["avg_speed_kmh"] == 12.0 and best["pace_s_per_km"] == 300.0


def test_candidates_workout_bound_courses(tmp_path):
    st = HistoryStore(tmp_path)
    c = {"kind": "workout_generated", "id": "workout_kurz", "loop_km": None}
    run = save_run(st, 1, course3d=c, workout_id="kurz")
    save_run(st, 2, course3d={**c, "id": "workout_lang"}, workout_id="lang")
    assert [r["run_id"] for r in st.ghost_candidates("laeufer_a", ghost_course_key(c, "kurz"))] == [run]
    assert st.ghost_candidates("laeufer_a", ghost_course_key(c, "lang")) == []


def test_series_leaves_out_pauses_and_listen_only(tmp_path):
    st = HistoryStore(tmp_path)
    samples = rows_of(
        [("running", 0.0, 0.0), ("running", 5.0, 10.0), ("running", 10.0, 20.0),
         ("paused", 10.0, 20.0), ("paused", 10.0, 20.0),
         ("running", 10.0, 20.0), ("running", 15.0, 30.0),
         ("listen_only", 20.0, 40.0), ("listen_only", 25.0, 50.0),
         ("running", 25.0, 50.0), ("running", 30.0, 60.0)])
    run = save_run(st, 1, course3d=C_ISLAND, samples=samples)
    series = st.ghost_series("laeufer_a", run)
    assert series[0] == (0.0, 0.0)
    ts = [p[0] for p in series]
    assert ts == sorted(ts) and [p[1] for p in series] == sorted(p[1] for p in series)
    assert series[-1] == (20.0, 60.0)             # 15 s vor listen_only + 5 s danach; Pause und listen_only zählen nicht
    assert 15.0 in ts


def test_series_is_thinned_and_keeps_the_end(tmp_path):
    st = HistoryStore(tmp_path)
    samples = rows_of([("running", float(i), i * 3.0) for i in range(0, 301)])
    run = save_run(st, 1, course3d=C_ISLAND, samples=samples, dist=900.0, el=300.0)
    series = st.ghost_series("laeufer_a", run)
    assert 55 <= len(series) <= 65 and series[-1] == (300.0, 900.0)


# ------------------------------------------------------------------ Rechenkern
def test_ghost_runner_pace_and_series():
    g = GhostRunner("pace", "p", pace_s_per_km=360.0)
    assert g.distance_at(60.0) == pytest.approx(166.667, abs=0.01)
    assert g.time_at(1000.0) == pytest.approx(360.0)
    s = GhostRunner("best", "b", series=[(0, 0), (60, 200), (120, 400)])
    assert s.distance_at(90) == pytest.approx(300.0) and s.distance_at(500) == 400.0
    assert s.time_at(300.0) == pytest.approx(90.0) and s.time_at(401.0) is None
    assert not s.finished_at(119.0) and s.finished_at(120.0)
    with pytest.raises(EngineError):
        GhostRunner("best", "b", series=[(0, 0)])


def test_set_ghost_validation():
    eng = TrainingEngine.__new__(TrainingEngine)
    eng._ghost = None
    eng._ghost_t = 0.0
    for bad in ({"mode": "x"}, {"mode": "pace"}, {"mode": "pace", "pace_s_per_km": 100},
                {"mode": "pace", "pace_s_per_km": 901}, {"mode": "pace", "pace_s_per_km": True}):
        with pytest.raises(EngineError):
            eng.set_ghost(bad)
    eng.set_ghost({"mode": "pace", "pace_s_per_km": 150})
    eng.set_ghost(None)
    assert eng._ghost is None


def test_ghost_code_never_touches_treadmill():
    for name in ("set_ghost", "_ghost_state", "_ghost_course_position", "_ghost_scene"):
        src = inspect.getsource(getattr(TrainingEngine, name))
        assert "self.tm" not in src and "_cmd_lock" not in src and "guard" not in src, name
    assert "self.tm" not in inspect.getsource(GhostRunner)


# ------------------------------------------------------------------ Engine mit Simulator
def hist(er):
    return er.history.get(USER.id, er.engine.run_id)


async def run_with_ghost(er, ghost, *, dur=3600, v=6.0, course=None, choice=None):
    er.engine.load(workout(seg(dur=dur, v0=v)), USER)
    if course is not None:
        er.engine.set_course3d(course, choice)
    if ghost is not None:
        er.engine.set_ghost(ghost)
    await er.rig.tm.connect()
    assert (await er.engine.prepare()).ready
    await er.engine.start()
    await er.until_step(1)


async def test_off_has_no_ghost_field_and_summary(er):
    await run_with_ghost(er, None)
    assert "ghost" not in er.engine.snapshot()
    assert await er.engine.stop() is True
    await wait_until(lambda: er.engine.snapshot()["can_finish"], what="Band steht")
    assert await er.engine.finish() is True                  # STOP = Pause, Ende über „Training beenden“
    assert "ghost" not in hist(er)


async def test_pace_ghost_distance_gap_signs_and_summary(er):
    await run_with_ghost(er, {"mode": "pace", "pace_s_per_km": 360.0})
    eng = er.engine
    g = eng.snapshot()["ghost"]
    assert g["mode"] == "pace" and g["label"] == "Pace 6:00 min/km" and g["finished"] is False
    eng._ghost_t = 60.0                                      # nach 60 s Laufzeit: 6:00 min/km = 166,7 m
    eng._distance = 200.0
    g = eng.snapshot()["ghost"]
    assert g["distance_m"] == pytest.approx(166.7, abs=0.1)
    assert g["gap_m"] == pytest.approx(33.3, abs=0.1) and g["gap_s"] == pytest.approx(12.0, abs=0.1)      # du bist vorn
    eng._distance = 100.0
    g = eng.snapshot()["ghost"]
    assert g["gap_m"] == pytest.approx(-66.7, abs=0.1) and g["gap_s"] == pytest.approx(-24.0, abs=0.1)   # Geist vorn
    er.assert_whitelist()
    assert await eng.stop() is True
    await wait_until(lambda: eng.snapshot()["can_finish"], what="Band steht")
    assert await eng.finish() is True
    sg = hist(er)["ghost"]
    assert sg["mode"] == "pace" and "final_gap_m" in sg and "final_gap_s" in sg and "source_run_id" not in sg


async def test_ghost_time_follows_running_time_and_pause_holds_it(er):
    await run_with_ghost(er, {"mode": "pace", "pace_s_per_km": 360.0})
    eng = er.engine
    await wait_until(lambda: eng._ghost_t > 5.0, what="Geist-Zeit läuft")
    assert abs(eng._ghost_t - eng._elapsed) < 3.0
    await eng.pause()
    await er.until(S.paused)
    t1, d1 = eng._ghost_t, eng.snapshot()["ghost"]["distance_m"]
    await asyncio.sleep(0.4)
    assert eng._ghost_t == t1 and eng.snapshot()["ghost"]["distance_m"] == d1
    er.assert_whitelist()


async def test_series_ghost_stops_at_end(er):
    await run_with_ghost(er, {"mode": "best", "label": "Bester Lauf", "series": [(0, 0), (60, 200), (120, 400)],
                              "source_run_id": "20261101_080000_kurz"})
    eng = er.engine
    eng._ghost_t, eng._distance = 90.0, 250.0
    g = eng.snapshot()["ghost"]
    assert g["distance_m"] == pytest.approx(300.0) and g["finished"] is False and g["gap_m"] == pytest.approx(-50.0)
    eng._ghost_t, eng._distance = 500.0, 450.0
    g = eng.snapshot()["ghost"]
    assert g["distance_m"] == 400.0 and g["finished"] is True and g["gap_s"] is None        # du jenseits seines Ziels
    eng._distance = 300.0
    assert eng.snapshot()["ghost"]["gap_s"] == pytest.approx(90.0 - 500.0)
    assert await eng.stop() is True
    await wait_until(lambda: eng.snapshot()["can_finish"], what="Band steht")
    assert await eng.finish() is True
    assert hist(er)["ghost"]["source_run_id"] == "20261101_080000_kurz"


async def test_ghost_on_course_distance_and_route(er):
    island = catalog.get_course("klaus_island")
    choice = {"kind": "island_fixed", "id": "klaus_island", "loop_km": None}
    await run_with_ghost(er, {"mode": "pace", "pace_s_per_km": 360.0}, course=island, choice=choice)
    eng = er.engine
    eng._ghost_t = 1200.0                                    # 3333 m
    sc = eng.snapshot()["scene3d"]
    gd = 1200.0 * 1000 / 360.0
    assert sc["ghost_progress_m"] == pytest.approx(round(distance_position(island, gd), 1))
    assert sc["ghost_route_distance_m"] == pytest.approx(round(gd, 1))        # Insel hat ein Wegenetz
    assert "ghost_progress_m" in sc
    e2 = eng._route.pending.copy()
    eng.snapshot()
    assert eng._route.pending == e2                          # Anzeige verbraucht keine Wahl


async def test_ghost_on_interval_course_maps_via_planned_steps(er):
    from myrun_training.courses.generate import generate_workout_course
    wk = workout(seg("a", dur=600, v0=6.0), seg("b", dur=600, v0=12.0), wid="mix")
    course = generate_workout_course(wk, USER)
    er.engine.load(wk, USER)
    er.engine.set_course3d(course, {"kind": "workout_generated", "id": course["id"], "loop_km": None})
    er.engine.set_ghost({"mode": "pace", "pace_s_per_km": 360.0})
    steps = course["steps"]
    er.engine._ghost_t = 0.0
    assert er.engine.snapshot()["scene3d"]["ghost_progress_m"] == pytest.approx(steps[0]["start_m"], abs=0.1)
    er.engine._ghost_t = 360.0 * 1.0                         # 1000 m = Ende des 1. Schritts (6 km/h * 600 s = 1000 m)
    pos = er.engine.snapshot()["scene3d"]["ghost_progress_m"]
    assert steps[0]["end_m"] - 5 <= pos <= steps[1]["start_m"] + 5
    assert "ghost_route_distance_m" not in er.engine.snapshot()["scene3d"]


async def test_ghost_without_course_has_no_scene_fields(er):
    await run_with_ghost(er, {"mode": "pace", "pace_s_per_km": 300.0})
    snap = er.engine.snapshot()
    assert "ghost" in snap and "scene3d" not in snap


# ------------------------------------------------------------------ API
BAD_GHOSTS = [
    "x", {"mode": "fast"}, {"mode": "pace"}, {"mode": "pace", "pace_s_per_km": 149}, {"mode": "pace", "pace_s_per_km": 901},
    {"mode": "pace", "pace_s_per_km": "360"}, {"mode": "pace", "pace_s_per_km": True},
    {"mode": "best", "pace_s_per_km": 360}, {"mode": "pace", "pace_s_per_km": 360, "run_id": "20261101_080000_kurz"},
    {"mode": "best", "run_id": "../x"}, {"mode": "best", "run_id": 5},
]


@pytest.mark.parametrize("bad", BAD_GHOSTS)
def test_api_rejects_bad_ghost(client, bad):
    assert client.post("/api/users", json=WEB_USER).status_code in (201, 409)
    from test_web import wk
    w = wk()
    assert client.post("/api/workouts", json=w).status_code in (201, 409)
    r = client.post("/api/training/load", json={"user": WEB_USER["id"], "workout": w["id"], "ghost": bad})
    assert r.status_code == 400, r.text


def load_ghost(client, ghost, course3d=None):
    assert client.post("/api/users", json=WEB_USER).status_code in (201, 409)
    from test_web import wk
    w = wk()
    assert client.post("/api/workouts", json=w).status_code in (201, 409)
    body = {"user": WEB_USER["id"], "workout": w["id"], "ghost": ghost}
    if course3d:
        body["course3d"] = course3d
    return client.post("/api/training/load", json=body)


def test_api_pace_ghost_without_course(client):
    r = load_ghost(client, {"mode": "pace", "pace_s_per_km": 330})
    assert r.status_code == 200, r.text
    assert r.json()["ghost"] == {"mode": "pace", "active": True, "note": None}
    g = training(client)["ghost"]
    assert g["mode"] == "pace" and g["label"] == "Pace 5:30 min/km" and g["distance_m"] == 0.0
    client.post("/api/stop")


def test_api_off_and_missing_ghost_are_the_same(client):
    for ghost in (None, {"mode": "off"}):
        r = load_ghost(client, ghost)
        assert r.status_code == 200 and "ghost" not in r.json() and "ghost" not in training(client)
        client.post("/api/stop")


@pytest.mark.parametrize("mode", ["best", "last"])
def test_api_best_without_run_is_a_note_not_an_error(client, mode):
    r = load_ghost(client, {"mode": mode}, {"kind": "track_400"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ghost"]["active"] is False and "Noch kein früherer Lauf auf dieser Strecke" in d["ghost"]["note"]
    assert "ghost" not in d["snapshot"] and any("Noch kein früherer Lauf" in h for h in d["snapshot"]["hints"])
    client.post("/api/stop")


def test_api_best_without_3d_course_is_a_note(client):
    r = load_ghost(client, {"mode": "best"})
    assert r.status_code == 200 and r.json()["ghost"]["active"] is False
    assert "3D-Strecke" in r.json()["ghost"]["note"]


def seed_track_runs(client):
    st = client.app_state.history
    c = {"kind": "track_400", "id": "track_400", "loop_km": None}
    slow = save_run(st, 1, course3d=c, dist=1000, el=360, user=WEB_USER["id"],
                    samples=rows_of([("running", 0.0, 0.0), ("running", 360.0, 1000.0)]))
    fast = save_run(st, 2, course3d=c, dist=1000, el=300, user=WEB_USER["id"],
                    samples=rows_of([("running", 0.0, 0.0), ("running", 300.0, 1000.0)]))
    return slow, fast


@pytest.mark.parametrize("mode,expect", [("best", 1), ("last", 1)])
def test_api_ghost_from_history(client, mode, expect):
    assert client.post("/api/users", json=WEB_USER).status_code in (201, 409)
    slow, fast = seed_track_runs(client)
    r = load_ghost(client, {"mode": mode}, {"kind": "track_400"})
    assert r.status_code == 200, r.text
    assert r.json()["ghost"]["active"] is True
    g = training(client)["ghost"]
    assert g["mode"] == mode and g["label"].startswith("Bester Lauf" if mode == "best" else "Letzter Lauf")
    assert "ghost_progress_m" in training(client)["scene3d"]
    assert client.app_state.engine._ghost.source_run_id == (fast if mode == "best" else fast)    # beide: Lauf vom 2.
    client.post("/api/stop")


def test_api_ghost_candidates_endpoint(client):
    assert client.post("/api/users", json=WEB_USER).status_code in (201, 409)
    empty = client.get(f"/api/history/{WEB_USER['id']}/ghost_candidates", params={"kind": "track_400"}).json()
    assert empty == {"count": 0, "best": None, "last": None}
    slow, fast = seed_track_runs(client)
    d = client.get(f"/api/history/{WEB_USER['id']}/ghost_candidates", params={"kind": "track_400"}).json()
    assert d["count"] == 2 and d["best"]["run_id"] == fast and d["last"]["run_id"] == fast
    assert client.get(f"/api/history/{WEB_USER['id']}/ghost_candidates", params={"kind": "nope"}).status_code == 400
    assert client.get(f"/api/history/{WEB_USER['id']}/ghost_candidates",
                      params={"kind": "workout_generated"}).status_code == 400          # Kurs-ID nicht ableitbar


def test_api_history_list_has_ghost_result(client):
    st = client.app_state.history
    run = save_run(st, 1, course3d=C_ISLAND, user=WEB_USER["id"])
    st.update_summary(WEB_USER["id"], run, {"ghost": {"mode": "pace", "label": "Pace 6:00 min/km",
                                                       "final_gap_m": 120.0, "final_gap_s": 40.0}})
    row = next(r for r in client.get(f"/api/history/{WEB_USER['id']}").json() if r["run_id"] == run)
    assert row["ghost"]["final_gap_m"] == 120.0


# ------------------------------------------------------------------ Frontend (statisch)
def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def test_frontend_wiring_h12():
    ghost = read("3d/ghost.js")
    for bad in ("api.", "fetch(", "WebSocket"):
        assert bad not in ghost and bad not in read("3d/ghost.css")
    assert "createGhost" in read("3d/view.js") and "ghost" in read("3d/motion.js")
    assert "ghost: true" in ghost and "opts.ghost" in read("3d/avatar.js")
    scene = read("pages/scene3d.js")
    assert "// ===== H12 Anfang" in scene and "// ===== H12 Ende" in scene and "createGhostBadge" in scene
    assert "ghost" in read("api.js") and "ghostCandidates" in read("api.js")
    launch = read("workout-launch.js")
    assert "createGhostChooser" in launch and "ghost.value()" in launch
    for page in ("pages/start.js", "pages/calendar.js"):
        assert "workoutLaunch(" in read(page) and "launch.choices" in read(page)
    ui = read("ghost-ui.js")
    assert "myrun.ghost." in ui and "Feste Pace" in ui and "Bester Lauf" in ui
    assert "ghostGap" in read("pages/live.js") and "ghostSummaryText" in read("pages/history.js")
    assert "avatar.group.visible = camera.mode !== 'ego'" in read("3d/motion.js")      # nur die eigene Figur wird ausgeblendet
    assert "visible = active" in ghost                                                 # der Geist bleibt in der Ego-Ansicht sichtbar


def test_ghost_ui_texts_and_pace_parsing_in_node():
    import json
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    # ghost-ui.js importiert api.js/util.js (Browser-Module); dort nur Funktionen ohne DOM-Zugriff beim Import prüfen
    src = (STATIC / "ghost-ui.js").read_text(encoding="utf-8")
    pure = re.sub(r"^import .*$", "", src, flags=re.M)
    pure = pure.replace("export ", "")
    tmp = "const api = {}, h = () => ({}), num = (v) => String(v), store = () => null;\n" + pure + """
const out = [parsePaceInput('6:00'), parsePaceInput('2:29'), parsePaceInput('15:01'), parsePaceInput('15:00'), parsePaceInput('abc'),
  ghostGap({ gap_m: 12.4, gap_s: 3.2 }).text, ghostGap({ gap_m: -30, gap_s: -9 }).text, ghostGap({ gap_m: 0.2 }).text,
  ghostSummaryText({ label: 'Pace 6:00', final_gap_m: 120, final_gap_s: 40 }), ghostSummaryText(null)];
console.log(JSON.stringify(out));
"""
    res = subprocess.run([node, "--input-type=commonjs", "-e", tmp], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [360, None, None, 900, None, "Geist: 12 m hinter dir · 3 s", "Geist: 30 m vor dir · 9 s",
                                      "Geist: gleichauf", "Geist (Pace 6:00): 120 m voraus (40 s)", None]
