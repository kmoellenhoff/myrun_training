# SPDX-License-Identifier: EUPL-1.2
"""Auto-Lap im Nutzerprofil (Wunsch des Nutzers 05.12.2026): beim freien Training nach jeweils N km eine neue Runde;
reine Aufzeichnung, nie im Workout."""

import asyncio

import pytest
from test_course_walk import console_run, island, load_walk  # noqa: F401
from test_course_walk import er  # noqa: F401
from test_engine import ERig, S
from test_fit_export import frames

from myrun_training.config import TrainerConfig
from myrun_training.engine.bike import BikeTrainingEngine
from myrun_training.users import UserError
from myrun_training.fit.export import build_fit
from myrun_training.users import AutoLapSettings, UserProfile
from myrun_training.web.trainer_state import TrainerService
from myrun_training.workouts.model import Segment, Workout


def profile(**auto) -> UserProfile:
    return UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, ftp_w=200,
                       auto_lap=AutoLapSettings(**auto))


# --------------------------------------------------------------------------- Profil
def test_profile_defaults_and_roundtrip():
    p = UserProfile.from_dict({"id": "a", "name": "A", "ref_paces_s_per_km": {"10k": 360}})   # altes Profil ohne Feld
    assert p.auto_lap == AutoLapSettings(False, 1.0, 5.0)
    d = profile(enabled=True, run_km=0.5, bike_km=10.0).to_dict()
    assert d["auto_lap"] == {"enabled": True, "run_km": 0.5, "bike_km": 10.0}
    assert UserProfile.from_dict(d).auto_lap == AutoLapSettings(True, 0.5, 10.0)


@pytest.mark.parametrize("auto", [{"run_km": 0.1}, {"run_km": 11}, {"bike_km": 0.5}, {"bike_km": 51},
                                  {"enabled": "ja"}, {"run_km": "1"}])
def test_profile_validation(auto):
    with pytest.raises(UserError):
        profile(**auto).validate()


def test_profile_limits_accepted():
    profile(run_km=0.2, bike_km=1.0).validate()
    profile(run_km=10.0, bike_km=50.0).validate()


# --------------------------------------------------------------------------- Lauf
async def walk_distance(er, total_m, step_m=500.0):
    """Schiebt die Distanz in Schritten vor (wie ein Gerätezuwachs) und lässt jeweils einen Tick laufen."""
    eng = er.engine
    done = 0.0
    while done < total_m:
        add = min(step_m, total_m - done)
        eng._dist_base += add
        done += add
        await asyncio.sleep(0.25)


async def run_and_finish(er, island, user, total_m):
    await load_walk(er, island, user=user)
    await console_run(er, 2.0)
    eng = er.engine
    start = eng._distance
    await walk_distance(er, total_m)
    assert await eng.stop() is True
    await asyncio.sleep(0.3)
    assert eng.recorder.open_lap is not None
    return eng, start


async def test_run_free_with_auto_lap(er, island):
    eng, _ = await run_and_finish(er, island, profile(enabled=True, run_km=1.0), 3500.0)
    await eng.finish()
    laps = eng.recorder.laps
    assert [lp.result for lp in laps[:-1]] == ["Auto-Lap"] * (len(laps) - 1)
    assert len(laps) == 4
    assert [lp.label for lp in laps] == ["Runde 1", "Runde 2", "Runde 3", "Runde 4"]
    assert all(lp.index == laps[0].index for lp in laps)
    assert all(1000 <= lp.distance_m < 1700 for lp in laps[:3])
    assert laps[3].distance_m > 0 and laps[3].result != "Auto-Lap"
    assert all(lp.distance_m > 0 for lp in laps)
    assert sum(lp.distance_m for lp in laps) == pytest.approx(eng._distance, abs=1.5)
    assert any(e["message"].startswith("Auto-Lap: Runde 1 (") for e in eng.recorder.events)
    assert all(w[0] in (0x00, 0x03, 0x07, 0x08) for w in er.sim.ftms_writes)    # Auto-Lap sendet nichts (nur Start/Stop)
    assert not any("Schritt 2" in e["message"] for e in eng.recorder.events)     # kein Schrittwechsel
    # FIT: vier Runden, die Auto-Runden mit Auslöser Distanz
    summary = eng.build_summary()
    f = frames(build_fit(summary, eng.recorder.samples))
    assert len(f["lap"]) == 4
    assert [lp["lap_trigger"] for lp in f["lap"]][:3] == ["distance"] * 3
    assert all(lp["total_distance"] > 0 for lp in f["lap"])


async def test_run_free_without_auto_lap(er, island):
    eng, _ = await run_and_finish(er, island, profile(enabled=False), 3500.0)
    await eng.finish()
    assert len(eng.recorder.laps) == 1 and eng.recorder.laps[0].label != "Runde 1"


async def test_no_auto_lap_when_not_course_walk(er, island):
    """Workout (kein freies Training): die Runden sind die Schritte, Auto-Lap greift nie."""
    eng = er.engine
    eng.load(Workout(id="w", name="W", blocks=[Segment(label="Lauf", duration_s=600, speed_mode="hold")]), profile(enabled=True))
    assert eng._auto_lap_m() is None
    await er.rig.tm.connect()
    await eng.prepare()
    assert eng._auto_lap_m() is None


# --------------------------------------------------------------------------- Rad
@pytest.mark.asyncio
async def test_bike_free_with_auto_lap(tmp_path):
    service = TrainerService(tmp_path, sim=True)
    service.store.save("SIM-BIKE-00-01", "Rolle SIM")
    eng = BikeTrainingEngine(service, TrainerConfig(), tick_s=0.1)
    eng.load(Workout(id="b", name="B", sport="bike", blocks=[Segment(duration_s=1_000_000, speed_mode="hold")]),
             profile(enabled=True, run_km=1.0, bike_km=5.0))
    eng._course_walk = True            # freies Fahren (ohne Insel-Gelände im Test)
    await eng.prepare(defer_band=True)
    await eng.start()
    for _ in range(12):                # 12 x 1 km
        eng._dist_base += 1000.0
        await asyncio.sleep(0.25)
    assert [lp.result for lp in eng.recorder.laps] == ["Auto-Lap"] * 2          # 5-km-Abstand, nicht 1 km
    assert eng.recorder.open_lap.label == "Runde 3"
    await eng.pause()
    await eng.finish()
    laps = eng.recorder.laps
    assert len(laps) == 3 and all(lp.distance_m > 0 for lp in laps)
    assert all(5000 <= lp.distance_m < 6100 for lp in laps[:2])
    await eng.close()
    await service.close()
