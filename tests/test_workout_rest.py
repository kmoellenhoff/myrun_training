# SPDX-License-Identifier: EUPL-1.2
"""Server-Tests für Workout-Restdauer (`workout_remaining`) und Schrittvorschau (`upcoming_steps`).

Prüft ausschließlich das Anzeige-Feld im Snapshot (keine Änderung an Befehlen oder Sicherheitslogik)."""

import asyncio
import json

import pytest
from conftest import wait_until
from test_course_walk import load_walk
from test_engine import DONE, USER, ERig, S, seg, workout

from myrun_training.courses import catalog
from myrun_training.users import UserProfile
from myrun_training.workouts.model import Repeat, Segment


def seg_pace(label="s", dur=None, dist=None, pct0=100.0, pct1=None, i0=0.0, i1=None):
    return Segment(label=label, duration_s=dur, distance_m=dist, speed_mode="pace_pct",
                   pace_pct_start=pct0, pace_pct_end=pct0 if pct1 is None else pct1,
                   incline_pct_start=i0, incline_pct_end=i0 if i1 is None else i1)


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


@pytest.fixture(scope="module")
def island():
    return catalog.get_course("klaus_island")


async def _start_with_user(er, wk, user):
    er.engine.load(wk, user)
    await er.rig.tm.connect()
    rep = await er.engine.prepare()
    assert rep.ready and er.engine.state == S.ready
    await er.engine.start()


# --------------------------------------------------------------------------- Leerlauf / nicht aktiv
async def test_inactive_states_omit_workout_remaining_and_have_empty_upcoming(er):
    wk = workout(seg("Warm", dur=60, v0=6), seg("Hauptteil", dur=120, v0=9))
    er.engine.load(wk, USER)
    snap_idle = er.engine.snapshot()
    assert "workout_remaining" not in snap_idle
    assert snap_idle["upcoming_steps"] == []
    assert snap_idle["remaining_est_s"] is None

    await er.rig.tm.connect()
    rep = await er.engine.prepare()
    assert rep.ready
    snap_ready = er.engine.snapshot()
    assert "workout_remaining" not in snap_ready
    assert snap_ready["upcoming_steps"] == []
    assert snap_ready["remaining_est_s"] is None

    # Nach Abschluss ebenfalls kein workout_remaining und leere Vorschau
    await er.engine.start()
    await er.until_step(1)
    await er.engine.skip()
    await er.engine.skip()
    await er.until(*DONE)
    snap_done = er.engine.snapshot()
    assert "workout_remaining" not in snap_done
    assert snap_done["upcoming_steps"] == []
    assert snap_done["remaining_est_s"] is None
    er.assert_whitelist()


# --------------------------------------------------------------------------- Reine Zeitschritte
async def test_pure_time_workout_start_mid_and_repeats(er):
    wk = workout(
        seg("Einlaufen", dur=60, v0=6, i0=1.0),
        Repeat(2, [seg("Schnell", dur=45, v0=10), seg("Trab", dur=30, v0=6)]),
        seg("Auslaufen", dur=90, v0=5),
    )
    # Gesamtdauer: 60 + 2 * (45 + 30) + 90 = 300 s
    await er.go(wk)
    await er.until_step(1)

    s0 = er.engine.snapshot()
    json.dumps(s0)
    wr0 = s0["workout_remaining"]
    assert wr0["basis"] == "time"
    assert wr0["approx"] is False
    assert wr0["m"] is None
    assert wr0["s"] == pytest.approx(s0["current_step"]["remaining_s"] + 240.0, abs=0.11)
    assert s0["remaining_est_s"] == wr0["s"]

    # Mitten im ersten Schritt: Restzeit sinkt passend zur verstrichenen Schrittzeit
    await wait_until(lambda: er.engine.snapshot()["current_step"]["remaining_s"] <= 45.0,
                     what="Fortschritt im ersten Zeitschritt")
    s1 = er.engine.snapshot()
    wr1 = s1["workout_remaining"]
    assert wr1["basis"] == "time" and wr1["approx"] is False and wr1["m"] is None
    assert wr1["s"] < wr0["s"]
    assert wr1["s"] == pytest.approx(s1["current_step"]["remaining_s"] + 240.0, abs=0.11)
    assert s1["remaining_est_s"] == wr1["s"]
    er.assert_whitelist()


# --------------------------------------------------------------------------- Reine Distanzschritte
async def test_pure_distance_workout_remaining_decreases_with_distance(er):
    wk = workout(
        seg("Abschnitt 1", dist=200, v0=10),
        seg("Abschnitt 2", dist=300, v0=12),
        seg("Abschnitt 3", dist=500, v0=8),
    )
    await er.go(wk)
    await er.until_step(1)

    s0 = er.engine.snapshot()
    wr0 = s0["workout_remaining"]
    assert wr0["basis"] == "distance"
    assert wr0["approx"] is False
    assert wr0["s"] is None
    assert wr0["m"] == pytest.approx(s0["current_step"]["remaining_m"] + 800.0, abs=0.11)
    assert s0["remaining_est_s"] is not None and s0["remaining_est_s"] > 0

    # Fortschritt abwarten und prüfen, dass die Restdistanz entsprechend sinkt
    await wait_until(lambda: er.engine.snapshot()["distance_m"] >= 40.0, what="mindestens 40 m gelaufen")
    s1 = er.engine.snapshot()
    wr1 = s1["workout_remaining"]
    assert wr1["basis"] == "distance" and wr1["approx"] is False and wr1["s"] is None
    assert wr1["m"] < wr0["m"]
    assert wr1["m"] == pytest.approx(s1["current_step"]["remaining_m"] + 800.0, abs=0.11)
    assert s1["remaining_est_s"] < s0["remaining_est_s"]
    er.assert_whitelist()


# --------------------------------------------------------------------------- Gemischte Workouts (pace_pct & Übergang)
async def test_mixed_workout_pace_pct_and_approx_turns_false_on_time_tail(er):
    # Nutzer-Referenzpace 10k = 360 s/km -> 10,0 km/h
    # Schritt 1: 400 m bei 120 % -> 12,0 km/h -> 400 / (12 / 3,6) = 120,0 s
    # Schritt 2: 60 s bei 80 % -> 8,0 km/h -> 60,0 s
    # Schritt 3: 90 s bei 90 % -> 9,0 km/h -> 90,0 s
    wk = workout(
        seg_pace("Tempodistanz", dist=400, pct0=120.0),
        seg_pace("Erholung", dur=60, pct0=80.0),
        seg_pace("Auslaufen", dur=90, pct0=90.0),
    )
    await er.go(wk)
    await er.until_step(1)

    s0 = er.engine.snapshot()
    wr0 = s0["workout_remaining"]
    assert wr0["basis"] == "mixed"
    assert wr0["approx"] is True
    assert wr0["m"] is None
    rem_m0 = s0["current_step"]["remaining_m"]
    expected_s0 = rem_m0 / (12.0 / 3.6) + 60.0 + 90.0
    assert wr0["s"] == pytest.approx(expected_s0, abs=0.15)
    assert s0["remaining_est_s"] == wr0["s"]

    # Nach Skip auf Schritt 2 bleiben nur noch Zeitschritte -> approx wird False
    await er.engine.skip()
    await er.until_step(2)
    s1 = er.engine.snapshot()
    wr1 = s1["workout_remaining"]
    assert wr1["basis"] == "mixed"
    assert wr1["approx"] is False
    assert wr1["m"] is None
    assert wr1["s"] == pytest.approx(s1["current_step"]["remaining_s"] + 90.0, abs=0.15)
    assert s1["remaining_est_s"] == wr1["s"]
    er.assert_whitelist()


# --------------------------------------------------------------------------- Wiederholungsblöcke & upcoming_steps
async def test_repeat_blocks_and_upcoming_steps_limit_and_metadata(er):
    wk = workout(
        seg("Warm", dur=120, v0=6),
        Repeat(3, [seg("Intervall", dur=60, v0=11), seg("Pause", dur=30, v0=5)]),
        seg("Cool", dur=120, v0=5),
    )
    # Gesamtdauer: 120 + 3 * (60 + 30) + 120 = 510 s, 8 aufgelöste Schritte
    await er.go(wk)
    await er.until_step(1)

    s0 = er.engine.snapshot()
    assert s0["step_count"] == 8
    assert "repeat_index" not in s0["current_step"]
    assert "repeat_count" not in s0["current_step"]
    assert s0["workout_remaining"]["s"] == pytest.approx(s0["current_step"]["remaining_s"] + 390.0, abs=0.11)

    up0 = s0["upcoming_steps"]
    assert len(up0) == 3                                       # höchstens 3 kommende Schritte
    assert [u["label"] for u in up0] == ["Intervall", "Pause", "Intervall"]
    assert [(u["repeat_index"], u["repeat_count"]) for u in up0] == [(1, 3), (1, 3), (2, 3)]
    assert s0["next_step"] == up0[0]

    # Auf Schritt 2 springen: aktueller Schritt trägt ebenfalls repeat_index/repeat_count
    await er.engine.skip()
    await er.until_step(2)
    s1 = er.engine.snapshot()
    assert s1["current_step"]["repeat_index"] == 1
    assert s1["current_step"]["repeat_count"] == 3
    assert len(s1["upcoming_steps"]) == 3
    assert [(u["repeat_index"], u["repeat_count"]) for u in s1["upcoming_steps"]] == [(1, 3), (2, 3), (2, 3)]
    er.assert_whitelist()


# --------------------------------------------------------------------------- Überspringen bis zum letzten Schritt
async def test_skip_updates_remaining_and_last_step_has_empty_upcoming(er):
    wk = workout(
        seg("S1", dur=100, v0=6),
        seg("S2", dur=80, v0=8),
        seg("S3", dur=60, v0=10),
        seg("S4", dur=40, v0=5),
    )
    await er.go(wk)
    await er.until_step(1)

    s1 = er.engine.snapshot()
    assert [u["label"] for u in s1["upcoming_steps"]] == ["S2", "S3", "S4"]
    assert s1["workout_remaining"]["s"] == pytest.approx(s1["current_step"]["remaining_s"] + 180.0, abs=0.11)

    await er.engine.skip()
    await er.until_step(2)
    s2 = er.engine.snapshot()
    assert [u["label"] for u in s2["upcoming_steps"]] == ["S3", "S4"]
    assert s2["workout_remaining"]["s"] == pytest.approx(s2["current_step"]["remaining_s"] + 100.0, abs=0.11)

    await er.engine.skip()
    await er.until_step(3)
    s3 = er.engine.snapshot()
    assert [u["label"] for u in s3["upcoming_steps"]] == ["S4"]
    assert s3["workout_remaining"]["s"] == pytest.approx(s3["current_step"]["remaining_s"] + 40.0, abs=0.11)

    await er.engine.skip()
    await er.until_step(4)
    s4 = er.engine.snapshot()
    assert s4["upcoming_steps"] == []
    assert s4["next_step"] is None
    assert s4["workout_remaining"]["s"] == pytest.approx(s4["current_step"]["remaining_s"], abs=0.11)
    er.assert_whitelist()


# --------------------------------------------------------------------------- Gekapptes Tempo (globale & Nutzergrenze)
async def test_capped_speed_global_limit_extends_distance_remaining_time(er_cap):
    # Globale Grenze in er_cap ist 3,0 km/h; Plan verlangt 12,0 km/h für 300 m -> gekappt 360 s statt 90 s
    wk = workout(
        seg("Warm", dur=60, v0=3.0),
        seg("Schnelle Strecke", dist=300, v0=12.0),
    )
    await er_cap.go(wk)
    await er_cap.until_step(1)

    snap = er_cap.engine.snapshot()
    wr = snap["workout_remaining"]
    assert wr["basis"] == "mixed" and wr["approx"] is True and wr["m"] is None
    expected_tail_s = 300.0 / (3.0 / 3.6)                      # 360,0 s statt 90,0 s
    assert wr["s"] == pytest.approx(snap["current_step"]["remaining_s"] + expected_tail_s, abs=0.15)
    assert wr["s"] > snap["current_step"]["remaining_s"] + 200.0
    er_cap.assert_whitelist()


async def test_capped_speed_user_limit_extends_distance_remaining_time(er):
    # Nutzergrenze 6,0 km/h; Referenz 10k = 10,0 km/h, 120 % = 12,0 km/h -> gekappt auf 6,0 km/h
    slow_user = UserProfile(id="bob", name="Bob", ref_paces_s_per_km={"10k": 360.0}, max_speed_kmh=6.0)
    wk = workout(
        seg_pace("Warm", dur=60, pct0=60.0),
        seg_pace("Tempostrecke", dist=1000, pct0=120.0),
    )
    await _start_with_user(er, wk, slow_user)
    await er.until_step(1)

    snap = er.engine.snapshot()
    wr = snap["workout_remaining"]
    assert wr["basis"] == "mixed" and wr["approx"] is True
    expected_tail_s = 1000.0 / (6.0 / 3.6)                     # 600,0 s statt 300,0 s
    assert wr["s"] == pytest.approx(snap["current_step"]["remaining_s"] + expected_tail_s, abs=0.15)
    er.assert_whitelist()


# --------------------------------------------------------------------------- Rampe & hold-Distanzschritt im Mix
async def test_mixed_workout_with_distance_ramp_and_hold_distance_step(er):
    # Schritt 1 (Zeit): 60 s bei 8,0 km/h (setzt prev_speed = 8,0 für Schritt 2)
    # Schritt 2 (Distanz, hold): 400 m -> übernimmt 8,0 km/h -> 400 / (8,0 / 3,6) = 180,0 s
    # Schritt 3 (Distanz, Rampe): 500 m von 6,0 auf 10,0 km/h -> Mittel 8,0 km/h -> 500 / (8,0 / 3,6) = 225,0 s
    wk = workout(
        seg("Basis", dur=60, v0=8.0),
        seg("Halten-Strecke", dist=400, mode="hold"),
        seg("Rampe-Strecke", dist=500, v0=6.0, v1=10.0),
    )
    await er.go(wk)
    await er.until_step(1)

    s1 = er.engine.snapshot()
    wr1 = s1["workout_remaining"]
    assert wr1["basis"] == "mixed" and wr1["approx"] is True
    expected_tail_1 = 400.0 / (8.0 / 3.6) + 500.0 / (8.0 / 3.6)
    assert wr1["s"] == pytest.approx(s1["current_step"]["remaining_s"] + expected_tail_1, abs=0.15)

    # Skip auf den hold-Distanzschritt: geerbtes Plantempo bleibt 8,0 km/h
    await er.engine.skip()
    await er.until_step(2)
    s2 = er.engine.snapshot()
    rem_m2 = s2["current_step"]["remaining_m"]
    expected_2 = rem_m2 / (8.0 / 3.6) + 500.0 / (8.0 / 3.6)
    assert s2["workout_remaining"]["s"] == pytest.approx(expected_2, abs=0.15)

    # Skip auf die Distanz-Rampe: aktueller Punkt + Endpunkt gemittelt (auch nach Fortschritt)
    await er.engine.skip()
    await er.until_step(3)
    await wait_until(lambda: er.engine.snapshot()["current_step"]["progress"] >= 0.1,
                     what="Fortschritt in der Distanz-Rampe")
    s3 = er.engine.snapshot()
    p3 = s3["current_step"]["progress"]
    rem_m3 = s3["current_step"]["remaining_m"]
    v_now = 6.0 + (10.0 - 6.0) * p3
    v_mean = (v_now + 10.0) / 2.0
    expected_3 = rem_m3 / (v_mean / 3.6)
    assert s3["workout_remaining"]["basis"] == "mixed" and s3["workout_remaining"]["approx"] is True
    assert s3["workout_remaining"]["s"] == pytest.approx(expected_3, abs=0.5)
    er.assert_whitelist()


async def test_hold_first_step_and_capped_distance_ramp(er):
    # Nutzer-Referenz 10k = 10,0 km/h, Nutzergrenze 6,0 km/h:
    # Schritt 1 (hold, Distanz 300 m) -> Fallback 10,0 km/h, gekappt auf 6,0 km/h -> 180,0 s
    # Schritt 2 (Distanz-Rampe 600 m von 4,0 auf 12,0 km/h) -> gekappt auf 4,0..6,0 km/h -> Mittel 5,0 km/h -> 432,0 s
    # Schritt 3 (Zeit 60 s) -> 60,0 s
    capped_user = UserProfile(id="carla", name="Carla", ref_paces_s_per_km={"10k": 360.0}, max_speed_kmh=6.0)
    wk = workout(
        seg("Start-Hold", dist=300, mode="hold"),
        seg("Gekappte Rampe", dist=600, v0=4.0, v1=12.0),
        seg("Auslaufen", dur=60, v0=4.0),
    )
    await _start_with_user(er, wk, capped_user)
    await er.until_step(1)

    snap = er.engine.snapshot()
    wr = snap["workout_remaining"]
    assert wr["basis"] == "mixed" and wr["approx"] is True and wr["m"] is None
    rem_m1 = snap["current_step"]["remaining_m"]
    expected = rem_m1 / (6.0 / 3.6) + 600.0 / (5.0 / 3.6) + 60.0
    assert wr["s"] == pytest.approx(expected, abs=0.15)
    er.assert_whitelist()


# --------------------------------------------------------------------------- Pause friert Restdauer ein
async def test_pause_freezes_workout_remaining(er):
    wk = workout(seg("Warm", dur=120, v0=6), seg("Strecke", dist=400, v0=8))
    await er.go(wk)
    await er.until_step(1)
    await wait_until(lambda: er.engine.snapshot()["elapsed_s"] >= 2.0, what="Training angelaufen")

    await er.engine.pause()
    assert er.engine.state == S.paused
    wr_before = dict(er.engine.snapshot()["workout_remaining"])
    est_before = er.engine.snapshot()["remaining_est_s"]

    await asyncio.sleep(0.35)                                  # ~10,5 s Trainingszeit in Pause
    snap_after = er.engine.snapshot()
    assert snap_after["workout_remaining"] == wr_before
    assert snap_after["remaining_est_s"] == est_before
    er.assert_whitelist()


# --------------------------------------------------------------------------- Strecke ablaufen (course_walk)
async def test_course_walk_omits_workout_remaining_and_upcoming_steps(er, island):
    await load_walk(er, island, console=False)
    await er.engine.start()
    await er.until(S.running)
    await wait_until(lambda: er.engine.snapshot()["state"] == "running", what="Strecke ablaufen aktiv")

    snap = er.engine.snapshot()
    assert snap["course_walk"] is not None
    assert "workout_remaining" not in snap
    assert snap["upcoming_steps"] == []
    assert snap["remaining_est_s"] is None
    assert snap["next_step"] is None
    er.assert_whitelist()


# --------------------------------------------------------------------------- Oberfläche (Node-Tests & Verdrahtung)
def test_workout_rest_formatting_in_node():
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    root = Path(__file__).resolve().parent.parent
    res = subprocess.run([node, "--test", str(root / "tests" / "workout_rest.test.mjs")],
                         capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr


def test_workout_steps_asset_served_and_wired(tmp_path):
    from fastapi.testclient import TestClient

    from myrun_training.config import Config, LimitsConfig, PathsConfig
    from myrun_training.web.app import STATIC_DIR, create_app

    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as client:
        r = client.get("/workout-steps.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
        assert r.text == (STATIC_DIR / "workout-steps.js").read_text(encoding="utf-8")

    for rel in ("3d/hud.js", "pages/live.js"):
        src = (STATIC_DIR / rel).read_text(encoding="utf-8")
        assert "../workout-steps.js" in src, rel
        assert "formatWorkoutRemaining" in src and "selectUpcomingSteps" in src, rel

