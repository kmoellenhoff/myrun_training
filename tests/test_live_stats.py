# SPDX-License-Identifier: EUPL-1.2
"""Tests für inkrementelle Live-Durchschnitte (Ø-Pace, Ø-Tempo, Ø-Leistung, Ø-HF)."""

from __future__ import annotations

import asyncio

import pytest
from conftest import Rig

from myrun_training.config import TrainerConfig
from myrun_training.courses import catalog
from myrun_training.engine import EngineState, TrainingEngine
from myrun_training.engine.bike import BikeTrainingEngine
from myrun_training.engine.stats import MAX_WINDOW_SLICES, LiveStats
from myrun_training.users import UserProfile
from myrun_training.web.trainer_state import TrainerService
from myrun_training.workouts.model import Segment, Workout


USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, ftp_w=200)


def test_live_stats_rolling_km_under_exact_and_partial_split():
    stats = LiveStats(sport="run")
    # Erste 500 m mit 10 km/h (360 s/km -> 180 s für 500 m), HF 150
    for _ in range(5):
        stats.add(36.0, 100.0, speed_kmh=10.0, hr_bpm=150)
    snap = stats.snapshot(window="km")
    assert snap["window"] == "km"
    assert snap["total"]["avg_pace_s_per_km"] == pytest.approx(360.0)
    assert snap["total"]["avg_speed_kmh"] == pytest.approx(10.0)
    assert snap["total"]["avg_hr_bpm"] == pytest.approx(150.0)
    assert snap["current"]["avg_pace_s_per_km"] == pytest.approx(360.0)
    assert snap["current"]["avg_hr_bpm"] == pytest.approx(150.0)
    assert snap["current"]["distance_m"] == pytest.approx(500.0)

    # Weitere 500 m mit 12 km/h (300 s/km -> 150 s für 500 m), HF 170 -> exakt 1000 m
    for _ in range(5):
        stats.add(30.0, 100.0, speed_kmh=12.0, hr_bpm=170)
    snap = stats.snapshot(window="km")
    # 1000 m in 330 s -> 330 s/km; HF zeitgewichtet (180*150 + 150*170) / 330 = 159.09...
    assert snap["total"]["avg_pace_s_per_km"] == pytest.approx(330.0)
    assert snap["current"]["avg_pace_s_per_km"] == pytest.approx(330.0)
    assert snap["current"]["avg_hr_bpm"] == pytest.approx(159.1)
    assert snap["current"]["distance_m"] == pytest.approx(1000.0)

    # Noch ein großes Slice von 650 m mit 15 km/h (240 s/km -> 156 s), HF 180:
    # Fenster behält die letzten 1000 m: 650 m @ 240 s/km + 350 m @ 300 s/km (3,5 Slices -> teilweiser Split!)
    stats.add(156.0, 650.0, speed_kmh=15.0, hr_bpm=180)
    snap = stats.snapshot(window="km")
    # Fensterzeit = 156 s + 350/100 * 30 s = 156 + 105 = 261 s -> 261 s/km
    # Fenster-HF = (156*180 + 105*170) / 261 = 45930 / 261 = 175.977 -> 176.0
    assert snap["current"]["distance_m"] == pytest.approx(1000.0)
    assert snap["current"]["avg_pace_s_per_km"] == pytest.approx(261.0)
    assert snap["current"]["avg_hr_bpm"] == pytest.approx(176.0)
    # Gesamt: 1650 m in 486 s -> 294.5 s/km
    assert snap["total"]["avg_pace_s_per_km"] == pytest.approx(486.0 / 1.65, abs=0.1)


def test_live_stats_segment_reset_and_standstill_exclusion():
    stats = LiveStats(sport="run")
    # Stillstand zählt nicht (dd=0, speed <= 0.3)
    stats.add(20.0, 0.0, speed_kmh=0.0, hr_bpm=95)
    stats.add(10.0, 0.0, speed_kmh=0.2, hr_bpm=100)
    empty = stats.snapshot(window="segment")
    assert empty["total"]["avg_pace_s_per_km"] is None
    assert empty["total"]["avg_hr_bpm"] is None
    assert empty["current"]["avg_pace_s_per_km"] is None

    # Segment 1: 10 km/h (360 s/km), HF 145
    stats.add(60.0, 60.0 * 10.0 / 3.6, speed_kmh=10.0, hr_bpm=145)
    s1 = stats.snapshot(window="segment")
    assert s1["current"]["avg_pace_s_per_km"] == pytest.approx(360.0)
    assert s1["current"]["avg_hr_bpm"] == pytest.approx(145.0)

    # Segmentwechsel -> Segment auf 0, Gesamt bleibt
    stats.reset_segment()
    mid = stats.snapshot(window="segment")
    assert mid["current"]["avg_pace_s_per_km"] is None
    assert mid["current"]["avg_hr_bpm"] is None
    assert mid["total"]["avg_pace_s_per_km"] == pytest.approx(360.0)

    # Segment 2: 12 km/h (300 s/km), HF 165
    stats.add(60.0, 60.0 * 12.0 / 3.6, speed_kmh=12.0, hr_bpm=165)
    s2 = stats.snapshot(window="segment")
    assert s2["current"]["avg_pace_s_per_km"] == pytest.approx(300.0)
    assert s2["current"]["avg_hr_bpm"] == pytest.approx(165.0)
    # Gesamt: 120 s für (1000/6 + 200) m = 366.6667 m -> 327.3 s/km, HF 155.0
    assert s2["total"]["avg_pace_s_per_km"] == pytest.approx(327.3, abs=0.1)
    assert s2["total"]["avg_hr_bpm"] == pytest.approx(155.0)


def test_live_stats_without_hr_never_returns_zero():
    stats = LiveStats(sport="run")
    stats.add(30.0, 100.0, speed_kmh=12.0, hr_bpm=None)
    stats.add(30.0, 100.0, speed_kmh=12.0, hr_bpm=0)
    snap = stats.snapshot(window="km")
    assert snap["total"]["avg_hr_bpm"] is None
    assert snap["current"]["avg_hr_bpm"] is None
    assert "avg_power_w" not in snap["total"]


def test_live_stats_bike_speed_power_and_hr():
    stats = LiveStats(sport="bike")
    # 200 W bei 30 km/h für 60 s (500 m)
    stats.add(60.0, 500.0, speed_kmh=30.0, hr_bpm=148, power_w=200)
    # 300 W bei 36 km/h für 60 s (600 m) -> total 1100 m
    stats.add(60.0, 600.0, speed_kmh=36.0, hr_bpm=168, power_w=300)
    snap = stats.snapshot(window="km")
    assert "avg_pace_s_per_km" not in snap["total"]
    assert "avg_pace_s_per_km" not in snap["current"]
    assert snap["total"]["avg_speed_kmh"] == pytest.approx(33.0)
    assert snap["total"]["avg_power_w"] == pytest.approx(250.0)
    assert snap["total"]["avg_hr_bpm"] == pytest.approx(158.0)
    # Rollierender km: 600 m (60 s @ 300 W, 168 bpm) + 400 m (48 s @ 200 W, 148 bpm) = 108 s für 1000 m
    assert snap["current"]["distance_m"] == pytest.approx(1000.0)
    assert snap["current"]["avg_speed_kmh"] == pytest.approx(1000.0 / 108.0 * 3.6, abs=0.02)
    assert snap["current"]["avg_power_w"] == pytest.approx((60 * 300 + 48 * 200) / 108.0, abs=0.1)
    assert snap["current"]["avg_hr_bpm"] == pytest.approx((60 * 168 + 48 * 148) / 108.0, abs=0.1)


def test_live_stats_window_slice_cap_and_efficiency():
    stats = LiveStats(sport="run")
    for _ in range(MAX_WINDOW_SLICES + 500):
        # Sehr kleine Distanz pro Tick (0.05 m -> ~525 m total, unter 1000 m)
        stats.add(0.05, 0.05, speed_kmh=3.6, hr_bpm=130)
    assert len(stats._slices) <= MAX_WINDOW_SLICES
    snap = stats.snapshot(window="km")
    assert snap["current"]["avg_speed_kmh"] == pytest.approx(3.6, abs=0.05)
    assert snap["current"]["avg_hr_bpm"] == pytest.approx(130.0)


def test_running_engine_workout_segments_pause_and_hr_match_summary():
    now = [0.0]
    hr_val = [150]
    rig = Rig()
    engine = TrainingEngine(rig.tm, rig.guard, clock=lambda: now[0], hr_source=lambda: hr_val[0])
    wk = Workout(id="w", name="Zwei Schritte", blocks=[
        Segment(label="Warmup", duration_s=100, speed_mode="absolute", speed_kmh_start=10.0, speed_kmh_end=10.0),
        Segment(label="Tempo", duration_s=100, speed_mode="absolute", speed_kmh_start=12.0, speed_kmh_end=12.0),
    ])
    engine.load(wk, USER)
    engine._state = EngineState.running
    engine._begin_step(0)
    engine._last_acct = now[0]

    # Schritt 1: 60 s bei 10 km/h, HF 150
    rig.tm.telemetry.speed_meas_kmh = 10.0
    for _ in range(60):
        now[0] += 1.0
        engine._account()
    s1 = engine.snapshot()["stats"]
    assert s1["window"] == "segment"
    assert s1["total"]["avg_pace_s_per_km"] == pytest.approx(360.0, abs=0.2)
    assert s1["current"]["avg_pace_s_per_km"] == pytest.approx(360.0, abs=0.2)
    assert s1["total"]["avg_hr_bpm"] == pytest.approx(150.0)
    assert s1["current"]["avg_hr_bpm"] == pytest.approx(150.0)

    # Pause: 40 s vergehen, HF sinkt auf 90, Band steht -> darf Durchschnitte nicht verändern
    engine._state = EngineState.paused
    rig.tm.telemetry.speed_meas_kmh = 0.0
    hr_val[0] = 90
    for _ in range(40):
        now[0] += 1.0
        engine._account()
    sp = engine.snapshot()["stats"]
    assert sp["total"]["avg_pace_s_per_km"] == pytest.approx(360.0, abs=0.2)
    assert sp["total"]["avg_hr_bpm"] == pytest.approx(150.0)

    # Schritt 2: 60 s bei 12 km/h, HF 170
    engine._state = EngineState.running
    engine._begin_step(1)
    rig.tm.telemetry.speed_meas_kmh = 12.0
    hr_val[0] = 170
    for _ in range(60):
        now[0] += 1.0
        engine._account()
    s2 = engine.snapshot()["stats"]
    assert s2["window"] == "segment"
    assert s2["current"]["avg_pace_s_per_km"] == pytest.approx(300.0, abs=0.2)
    assert s2["current"]["avg_hr_bpm"] == pytest.approx(170.0)
    assert s2["total"]["avg_hr_bpm"] == pytest.approx(160.0)

    # Vergleich mit Endabrechnung (avg_hr_bpm stimmt überein)
    summary = engine.build_summary()
    assert s2["total"]["avg_hr_bpm"] == pytest.approx(summary["totals"]["avg_hr_bpm"], abs=0.2)


def test_running_engine_course_walk_uses_rolling_km_and_omits_hr_without_strap():
    now = [0.0]
    rig = Rig()
    engine = TrainingEngine(rig.tm, rig.guard, clock=lambda: now[0], hr_source=lambda: None)
    wk = Workout(id="cw", name="Strecke ablaufen", blocks=[
        Segment(label="Offen", duration_s=86400, speed_mode="absolute", speed_kmh_start=8.0, speed_kmh_end=8.0),
    ])
    engine.load(wk, USER)
    course = catalog.get_course("klaus_island")
    engine.set_course3d(course, {"kind": "island", "id": "klaus_island"}, incline_source="terrain")
    engine.set_course_walk()
    engine._state = EngineState.running
    engine._begin_step(0)
    engine._last_acct = now[0]

    # 360 s @ 10 km/h = 1000 m (360 s/km)
    rig.tm.telemetry.speed_meas_kmh = 10.0
    for _ in range(360):
        now[0] += 1.0
        engine._account()

    # 300 s @ 12 km/h = 1000 m (300 s/km) -> letzter km komplett @ 12 km/h
    rig.tm.telemetry.speed_meas_kmh = 12.0
    for _ in range(300):
        now[0] += 1.0
        engine._account()

    snap = engine.snapshot()["stats"]
    assert snap["window"] == "km"
    assert snap["current"]["avg_pace_s_per_km"] == pytest.approx(300.0, abs=0.5)
    assert snap["total"]["avg_pace_s_per_km"] == pytest.approx(330.0, abs=0.5)
    assert snap["total"]["avg_hr_bpm"] is None
    assert snap["current"]["avg_hr_bpm"] is None


@pytest.mark.asyncio
async def test_bike_engine_live_stats_free_and_workout(tmp_path):
    now = [0.0]
    hr_val = [152]
    power_val = [180.0]
    service = TrainerService(tmp_path, sim=True)
    service.store.save("SIM-BIKE-00-01", "Rolle SIM")
    await service.connect()
    engine = BikeTrainingEngine(service, TrainerConfig(), clock=lambda: now[0], hr_source=lambda: hr_val[0])
    engine._measurements = lambda: (power_val[0], 85.0)

    # Workout mit 2 Segmenten
    wk = Workout(id="bike_w", name="Bike", sport="bike", blocks=[
        Segment(label="Locker", duration_s=120, speed_mode="power_pct", power_pct_start=75),
        Segment(label="Schwelle", duration_s=120, speed_mode="power_pct", power_pct_start=100),
    ])
    engine.load(wk, USER)
    engine._state = EngineState.running
    engine._begin_step(0)
    engine._last_acct = now[0]
    for _ in range(30):
        now[0] += 1.0
        engine._account()

    s1 = engine.snapshot()["stats"]
    assert s1["window"] == "segment"
    assert s1["total"]["avg_power_w"] == pytest.approx(180.0, abs=1.0)
    assert s1["current"]["avg_power_w"] == pytest.approx(180.0, abs=1.0)
    assert s1["total"]["avg_speed_kmh"] > 10.0
    assert s1["total"]["avg_hr_bpm"] == pytest.approx(152.0)
    assert "avg_pace_s_per_km" not in s1["total"]

    # Segment 2 mit höherer Leistung
    engine._begin_step(1)
    power_val[0] = 240.0
    hr_val[0] = 172
    for _ in range(30):
        now[0] += 1.0
        engine._account()
    s2 = engine.snapshot()["stats"]
    assert s2["current"]["avg_power_w"] == pytest.approx(240.0, abs=1.0)
    assert s2["total"]["avg_power_w"] == pytest.approx(210.0, abs=1.0)
    assert s2["current"]["avg_hr_bpm"] == pytest.approx(172.0)
    assert s2["total"]["avg_hr_bpm"] == pytest.approx(162.0)

    # Freies Fahren -> window == "km", Zähler frisch zurückgesetzt
    await engine.pause()
    await engine.finish()
    engine.load(wk, USER)
    course = catalog.get_course("klaus_island")
    engine.set_course3d(course, {"kind": "island", "id": "klaus_island"}, incline_source="terrain")
    engine.set_course_walk()
    free_snap = engine.snapshot()["stats"]
    assert free_snap["window"] == "km"
    assert free_snap["total"]["avg_power_w"] is None
    assert free_snap["total"]["avg_hr_bpm"] is None

    await engine.close()
    await service.close()
