# SPDX-License-Identifier: EUPL-1.2
"""Modus „Strecke ablaufen“ (Entscheidung des Nutzers, 01.12.2026): Start, Stop und Tempo kommen von der Konsole des
Laufbands, die Steigung aus dem Gelände der Route; kein automatisches Ende, Ende nur mit Bestätigung in der Pause."""

import asyncio

import pytest
from conftest import wait_until
from test_engine import STOP, ERig, S
from test_h11b import island_choice, start_of  # noqa: F401
from fastapi.testclient import TestClient
from test_web import make_config, training, wait  # noqa: F401

from myrun_training.ble import protocol as P
from myrun_training.ble.sim_device import START_SPEED_KMH
from myrun_training.courses import catalog
from myrun_training.engine import EngineError
from myrun_training.users import UserProfile
from myrun_training.web.api import course_walk_workout

USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})
SPEED_OPS = (P.OP_SET_SPEED,)
START = P.start_payload()


@pytest.fixture(scope="module")
def island():
    return catalog.get_course("klaus_island")


def writes(sim, *ops, start=0):
    return [w for w in sim.ftms_writes[start:] if w[0] in ops]


def speeds(sim, start=0):
    return [P.decode_speed_payload(w) for w in writes(sim, P.OP_SET_SPEED, start=start)]


def inclines(sim, start=0):
    return [P.decode_incline_payload(w) for w in writes(sim, P.OP_SET_INCLINE, start=start)]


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


async def load_walk(er, island, *, route="gipfelrunde", user=USER, strength=100.0, prepare=True, console=True):
    """`console=True`: der Simulator nimmt den Konsolenstart trotzdem an (Fallback-Tests); False = wie das echte Gerät."""
    er.sim.console_start_after_init = console
    choice = island_choice(route=route)
    wk = course_walk_workout(island, choice)
    er.engine.load(wk, user)
    er.engine.set_course3d(island, choice, incline_source="terrain", terrain_strength_pct=strength)
    er.engine.set_course_walk()
    await er.rig.tm.connect()
    if prepare:
        rep = await er.engine.prepare()
        assert rep.ready and er.engine.state == S.ready
    return wk


async def console_run(er, kmh=2.0):
    """Start an der Konsole: Training beginnt ohne START der App."""
    assert er.sim.console_start(kmh)
    await er.until(S.running, timeout=5)
    await wait_until(lambda: er.engine.snapshot()["current_step"] is not None, what="Schritt")


async def console_halt(er):
    assert er.sim.console_stop()
    await er.until(S.paused, timeout=5)


# --------------------------------------------------------------------------- Laden
def test_workout_is_one_open_hold_step(island):
    wk = course_walk_workout(island, island_choice(route="gipfelrunde"))
    assert wk.name == "Strecke ablaufen: Gipfelrunde" and wk.id == "strecke-ablaufen"
    assert wk.to_dict()["blocks"][0]["speed_mode"] == "hold"
    assert course_walk_workout(island, island_choice()).name == "Strecke ablaufen: Küstenrunde"


async def test_ready_waits_and_sends_nothing(er, island):
    await load_walk(er, island)
    await asyncio.sleep(0.4)
    eng = er.engine
    snap = eng.snapshot()
    assert snap["state"] == "ready" and snap["course_walk"]["phase"] == "wait_start"
    assert any("mit „Start“ das Band starten" in h for h in snap["hints"])
    assert all(w[0] not in (P.OP_START, P.OP_SET_SPEED, P.OP_SET_INCLINE) for w in er.sim.ftms_writes)
    assert START not in er.sim.ftms_writes          # bis zum Klick auf „Start“ sendet die App nichts
    assert eng.state == S.ready


# --------------------------------------------------------------------------- Start per App (Normalfall am Gerät)
async def test_sim_console_start_is_ignored_after_ftms_init(er, island):
    await load_walk(er, island, console=False)      # wie das echte Gerät: Konsole ignoriert den Start (Fernsteuerung)
    assert er.sim.state == "QSWaitForStartRC"
    assert er.sim.console_start(2.0) is False
    await asyncio.sleep(0.4)
    assert er.sim.state == "QSWaitForStartRC" and er.sim.meas_speed == 0.0
    assert er.engine.state == S.ready and START not in er.sim.ftms_writes


async def test_start_by_app_sends_start_and_no_speed_command(er, island):
    await load_walk(er, island, console=False)
    eng = er.engine
    await eng.start()
    await er.until(S.running, timeout=5)
    assert er.sim.ftms_writes.count(START) == 1
    assert eng.snapshot()["course_walk"]["phase"] == "running"
    snap = eng.snapshot()
    assert not any("mit „Start“ das Band starten" in h for h in snap["hints"])
    assert any("Tempo per App oder Konsole" in h for h in snap["hints"])
    await wait_until(lambda: eng.snapshot()["distance_m"] > 5, what="Distanz")
    await asyncio.sleep(0.5)
    assert speeds(er.sim) == []                     # das Band läuft mit dem Starttempo des Geräts
    assert er.sim.speed_set == pytest.approx(START_SPEED_KMH)
    assert eng.snapshot()["manual_offsets"]["speed_kmh"] == 0.0
    er.assert_whitelist()
    ev = [e["message"] for e in eng.recorder.events]
    assert any(m == "Training gestartet" for m in ev)


async def test_start_by_app_incline_from_terrain_and_speed_via_app(er, island):
    await load_walk(er, island, console=False)
    eng = er.engine
    await eng.start()
    await er.until(S.running, timeout=5)
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    await wait_until(lambda: er.sim.incline_set > 4.0, what="Gipfelsteigung aus dem Gelände")
    assert speeds(er.sim) == []
    await eng.set_walk_speed(speed_kmh=10)
    assert speeds(er.sim) == [10.0] and er.sim.speed_set == pytest.approx(10.0)


async def test_start_by_app_over_limit_is_capped(er_cap, island):
    await load_walk(er_cap, island, console=False)
    eng = er_cap.engine
    await eng.start()
    await er_cap.until(S.running, timeout=5)
    er_cap.sim.console_set_speed(9.0)               # Konsole bei laufendem Band: über der globalen Grenze (3 km/h)
    await wait_until(lambda: er_cap.sim.speed_set <= 3.0 + 1e-9, what="Kappung")
    assert all(v <= 3.0 + 1e-9 for v in speeds(er_cap.sim))


async def test_double_start_sends_one_start(er, island):
    await load_walk(er, island, console=False)
    eng = er.engine
    await asyncio.gather(eng.start(), eng.start())
    await er.until(S.running, timeout=5)
    await eng.start()                               # läuft schon: kein Fehler, kein zweites 0x07
    assert er.sim.ftms_writes.count(START) == 1
    assert eng.state == S.running


async def test_start_button_after_console_start_sends_no_second_start(er, island):
    await load_walk(er, island)                     # Fallback: dieses Gerät erlaubt den Konsolenstart
    eng = er.engine
    assert er.sim.console_start(2.0)
    await eng.start()                               # Start-Knopf, Band läuft schon: kein 0x07
    await er.until(S.running, timeout=5)
    await asyncio.sleep(0.4)
    assert START not in er.sim.ftms_writes
    assert er.sim.ftms_writes.count(START) == 0 and eng.state == S.running
    await eng.start()
    assert START not in er.sim.ftms_writes


async def test_stop_pauses_then_resume_by_app_without_speed_restore(er, island):
    await load_walk(er, island, console=False)
    eng = er.engine
    await eng.start()
    await er.until(S.running, timeout=5)
    await eng.set_walk_speed(speed_kmh=12)
    assert await eng.stop()
    await er.until(S.paused, timeout=5)
    await wait_until(lambda: er.sim.state == "QSWaitForStartRC", what="Band steht")
    n_speed = len(speeds(er.sim))
    await eng.resume()
    await er.until(S.running, timeout=5)
    assert er.sim.ftms_writes.count(START) == 2     # Start + Weiter, jeweils über den START-Pfad
    await asyncio.sleep(0.5)
    assert len(speeds(er.sim)) == n_speed           # kein Wiederherstellen des letzten Tempos (12 km/h)
    assert er.sim.speed_set != pytest.approx(12.0)
    assert any("Tempo per App oder Konsole" in h for h in eng.snapshot()["hints"])
    er.assert_whitelist()


async def test_console_stop_pauses_then_resume_by_app(er, island):
    await load_walk(er, island, console=False)
    eng = er.engine
    await eng.start()
    await er.until(S.running, timeout=5)
    await console_halt(er)
    assert eng.snapshot()["course_walk"]["phase"] == "paused"
    await wait_until(lambda: er.sim.state == "QSWaitForStartRC", what="Band steht")
    await eng.resume()
    await er.until(S.running, timeout=5)
    assert er.sim.ftms_writes.count(START) == 2
    assert speeds(er.sim) == []


async def test_finish_needs_pause_after_app_start(er, island):
    await load_walk(er, island, console=False)
    eng = er.engine
    await eng.start()
    await er.until(S.running, timeout=5)
    with pytest.raises(EngineError):
        await eng.finish()                          # laufend: kein Ende
    await eng.stop()
    await er.until(S.paused, timeout=5)
    await wait_until(lambda: not eng._belt_running_now(), what="Band steht")
    await asyncio.sleep(0.3)
    assert eng.state == S.paused                    # kein automatisches Ende
    assert await eng.finish()
    assert eng.snapshot()["outcome"] == "finished"


# --------------------------------------------------------------------------- Start an der Konsole (Fallback)
async def test_console_start_begins_training_without_start_or_speed_commands(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    eng = er.engine
    assert eng.snapshot()["course_walk"]["phase"] == "running"
    assert not any("Band an der Konsole starten" in h for h in eng.snapshot()["hints"])
    await wait_until(lambda: eng.snapshot()["distance_m"] > 5, what="Distanz")
    er.sim.console_set_speed(2.6)
    await asyncio.sleep(0.5)
    assert START not in er.sim.ftms_writes
    assert speeds(er.sim) == []
    assert er.sim.speed_set == pytest.approx(2.6)                   # die Konsole bestimmt das Tempo
    assert eng.snapshot()["manual_offsets"]["speed_kmh"] == 0.0
    er.assert_whitelist()
    ev = [e["message"] for e in eng.recorder.events]
    assert any("Start an der Konsole" in m for m in ev)
    assert not any(s == "starting" for s in [r["state"] for r in eng.recorder.samples])


async def test_incline_from_terrain_only_with_running_belt(er, island):
    await load_walk(er, island)
    eng = er.engine
    await asyncio.sleep(0.3)
    assert inclines(er.sim) == []                                  # Band steht: nichts
    await console_run(er, 2.5)
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    await wait_until(lambda: er.sim.incline_set > 4.0, what="Gipfelsteigung")
    snap = eng.snapshot()
    assert snap["terrain_incline_pct"] > 4.0 and snap["incline_source"] == "terrain"
    await wait_until(lambda: eng.snapshot()["terrain_sent_pct"] == pytest.approx(er.sim.incline_set), what="gesendet")
    n = len(inclines(er.sim))
    await console_halt(er)
    await asyncio.sleep(0.5)
    assert speeds(er.sim) == [] and START not in er.sim.ftms_writes
    # Band steht (Pause): keine Steigungsbefehle mehr
    m = len(er.sim.ftms_writes)
    await asyncio.sleep(0.5)
    assert er.sim.ftms_writes[m:] == []


async def test_console_incline_becomes_offset_against_terrain(er, island):
    await load_walk(er, island)
    await console_run(er, 2.5)
    await wait_until(lambda: len(inclines(er.sim)) >= 1, what="erste Steigung")
    await asyncio.sleep(0.3)
    base = er.engine.snapshot()["terrain_incline_pct"]
    er.sim.console_set_incline(base + 1.5)
    await wait_until(lambda: er.engine.snapshot()["manual_offsets"]["incline_pct"] == pytest.approx(1.5), what="Versatz")


# --------------------------------------------------------------------------- Kappung
async def test_speed_over_global_limit_is_capped(er_cap, island):
    er = er_cap
    await load_walk(er, island)
    await console_run(er, 1.2)
    await asyncio.sleep(0.3)
    assert speeds(er.sim) == []                                    # unter der Grenze: kein Tempo-Befehl
    er.sim.console_set_speed(8.0)                                  # globale Grenze 3,0 (Fixture cap)
    await wait_until(lambda: abs(er.sim.speed_set - 3.0) < 1e-9, what="auf 3,0 gekappt")
    assert set(speeds(er.sim)) == {3.0}
    await wait_until(lambda: any("über der Grenze" in h and "global" in h
                                 for h in er.engine.snapshot()["hints"]), what="Hinweis Kappung")
    await asyncio.sleep(0.5)
    assert len(speeds(er.sim)) <= 3                                # Ratenbegrenzung, kein Dauerfeuer
    assert START not in er.sim.ftms_writes
    er.assert_whitelist()


async def test_speed_over_user_limit_is_capped_and_below_is_left_alone(tmp_path, island):
    user = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, max_speed_kmh=6.0)
    er = ERig(tmp_path)
    try:
        await load_walk(er, island, user=user)
        await console_run(er, 1.2)
        er.sim.console_set_speed(5.9)
        await asyncio.sleep(0.4)
        assert speeds(er.sim) == []
        er.sim.console_set_speed(9.0)
        await wait_until(lambda: abs(er.sim.speed_set - 6.0) < 1e-9, what="auf 6,0 gekappt")
        assert set(speeds(er.sim)) == {6.0}
    finally:
        await er.close()


async def test_erg_off_sends_no_commands_at_all(er_cap, island):
    er = er_cap
    await load_walk(er, island)
    await er.engine.set_erg(False)
    await console_run(er, 1.2)
    er.sim.console_set_speed(8.0)
    er.engine._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    await asyncio.sleep(0.8)
    # ERG aus (Entscheidung 01.12.2026): keine Steigungs-/START-Befehle; nur die Kappung über der Grenze bleibt
    await wait_until(lambda: er.sim.speed_set == pytest.approx(3.0), what="Kappung auf die Grenze")
    assert [w for w in er.sim.ftms_writes if w[0] in (P.OP_START, P.OP_SET_INCLINE)] == []
    assert len(speeds(er.sim)) == 1 and speeds(er.sim)[0] == pytest.approx(3.0)
    assert er.engine.state == S.running


# --------------------------------------------------------------------------- Pause und Weiter
async def test_console_stop_pauses_without_command_and_console_start_continues(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    eng = er.engine
    await wait_until(lambda: eng.snapshot()["elapsed_s"] > 3, what="Zeit läuft")
    n = len(er.sim.ftms_writes)
    await console_halt(er)
    assert eng.snapshot()["course_walk"]["phase"] == "paused"
    assert STOP not in er.sim.ftms_writes[n:]                      # Stopp kam von der Konsole, die App sendet nichts
    t1, d1 = eng.snapshot()["elapsed_s"], eng.snapshot()["distance_m"]
    await wait_until(lambda: er.sim.state.startswith("QSWaitForStart"), what="Band steht")
    await asyncio.sleep(0.5)
    assert eng.state == S.paused
    assert eng.snapshot()["elapsed_s"] == pytest.approx(t1, abs=0.5)    # Pause zählt nicht
    er.sim.console_start(2.2)
    await er.until(S.running, timeout=5)
    await asyncio.sleep(0.5)
    assert START not in er.sim.ftms_writes and speeds(er.sim) == []
    await wait_until(lambda: eng.snapshot()["elapsed_s"] > t1 + 2, what="Zeit läuft weiter")
    assert eng.snapshot()["distance_m"] > d1
    # zweite Pause und zweiter Start
    await console_halt(er)
    await wait_until(lambda: er.sim.state.startswith("QSWaitForStart"), what="Band steht")
    er.sim.console_start(1.8)
    await er.until(S.running, timeout=5)
    sm_events = [e["message"] for e in eng.recorder.events]
    assert sum("Fortgesetzt (Start an der Konsole" in m for m in sm_events) == 2
    er.assert_whitelist()


async def test_stop_button_sends_stop_and_pauses_not_ends(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    eng = er.engine
    ok = await eng.stop()                                          # wie der STOP-Knopf (`/api/stop`)
    assert ok is True and eng.state == S.paused
    assert er.sim.ftms_writes[-1] == STOP
    assert eng.run_id is None and eng.snapshot()["outcome"] is None
    await asyncio.sleep(0.6)
    assert eng.state == S.paused                                   # nicht zurück, solange das Band ausläuft
    await wait_until(lambda: er.sim.state.startswith("QSWaitForStart"), what="Band steht")
    await asyncio.sleep(0.3)
    assert eng.state == S.paused
    er.sim.console_start(2.0)
    await er.until(S.running, timeout=5)
    assert eng.snapshot()["course_walk"]["phase"] == "running"
    # STOP in der Pause: geht ebenfalls raus, bleibt Pause
    await console_halt(er)
    n = len(er.sim.ftms_writes)
    assert await eng.stop() is True
    assert er.sim.ftms_writes[n:].count(STOP) == 1 and eng.state == S.paused


async def test_pause_button_then_resume_by_app_after_console_start(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    await er.engine.pause()
    assert er.engine.state == S.paused
    await er.engine.resume()                        # Weiter per App: START über den Workout-Pfad
    await er.until(S.running, timeout=5)
    assert er.sim.ftms_writes.count(START) == 1 and speeds(er.sim) == []
    with pytest.raises(EngineError):
        await er.engine.resume()                    # nur aus der Pause


async def test_unconfirmed_stop_keeps_training_and_alarm(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    er.sim.reject_next_stop = True
    await er.engine.stop()
    assert er.engine.state in (S.paused, S.running) and er.engine.state not in (S.finished, S.aborted)
    assert er.engine.run_id is None


async def test_rejected_incline_never_aborts_the_walk(er, island, monkeypatch):
    from myrun_training.errors import CommandRejected
    await load_walk(er, island)
    calls = []

    async def rejecting(pct):
        calls.append(pct)
        raise CommandRejected("Steigung abgelehnt (OPERATION_FAILED)", P.OP_SET_INCLINE, 4)

    monkeypatch.setattr(er.tm, "set_incline", rejecting)
    await console_run(er, 2.0)
    await wait_until(lambda: er.engine._cw_cmds_off, what="Steigungsbefehle abgeschaltet")
    n = len(calls)
    await asyncio.sleep(0.5)
    assert len(calls) == n and n >= 3                              # danach keine weiteren Versuche
    assert er.engine.state == S.running and er.engine.run_id is None
    assert any("keine Steigungsbefehle" in h or "Steigungsbefehle" in h for h in er.engine.snapshot()["hints"])


# --------------------------------------------------------------------------- Ende
async def test_finish_only_in_pause_with_stopped_belt(er, island):
    await load_walk(er, island)
    eng = er.engine
    with pytest.raises(EngineError, match="Pause"):
        await eng.finish()                                         # bereit: nichts zu beenden
    await console_run(er, 2.0)
    with pytest.raises(EngineError, match="Pause"):
        await eng.finish()                                         # Band läuft
    assert eng.state == S.running
    await console_halt(er)
    await wait_until(lambda: er.sim.state.startswith("QSWaitForStart"), what="Band steht")
    await wait_until(lambda: eng.snapshot()["course_walk"]["can_finish"], what="Beenden möglich")
    ok = await eng.finish()
    assert ok is True and eng.state == S.finished and eng.snapshot()["outcome"] == "finished"
    sm = er.history_summary()
    assert sm["workout"]["name"] == "Strecke ablaufen: Gipfelrunde" and sm["course_walk"] is True
    assert sm["outcome"] == "finished" and sm["course3d"]["route_id"] == "gipfelrunde"
    assert sm["incline_source_periods"] and sm["incline_source_periods"][0]["source"] == "terrain"
    assert sm["totals"]["distance_m"] > 1 and len(sm["samples"]) >= 3
    assert START not in er.sim.ftms_writes and speeds(er.sim) == []


async def test_no_automatic_end_after_long_standstill_or_route_end(er, island):
    await load_walk(er, island)
    eng = er.engine
    await console_run(er, 2.0)
    eng._distance = 30_000.0                                       # weit hinter dem Routenende (Runden laufen weiter)
    await asyncio.sleep(0.5)
    assert eng.state == S.running and eng.snapshot()["step_index"] == 1
    assert eng.snapshot()["scene3d"] is not None
    await console_halt(er)
    await asyncio.sleep(2.0)                                       # 60 s Engine-Zeit Stillstand und mehr
    assert eng.state == S.paused and eng.run_id is None
    assert eng.snapshot()["state"] == "paused"
    with pytest.raises(EngineError):
        await eng.skip()


async def test_forbidden_controls_in_walk_mode(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    for coro in (er.engine.adjust_speed(0.5), er.engine.skip()):
        with pytest.raises(EngineError):
            await coro
    with pytest.raises(EngineError, match="Gelände"):
        await er.engine.set_island_mode("scenery", catalog.get_course("klaus_island"), confirm=True)


async def test_other_modes_keep_old_behaviour(tmp_path):
    from test_engine import seg, workout
    r = ERig(tmp_path)
    try:
        await r.go(workout(seg("a", dur=60, v0=2.0)))
        await r.settled(2.0)
        assert r.engine.snapshot()["course_walk"] is None
        with pytest.raises(EngineError, match="nur in der Pause"):
            await r.engine.finish()
        assert START in r.sim.ftms_writes
        assert await r.engine.stop() is True
        assert r.engine.state == S.paused                          # STOP = Pause auch im normalen Workout
        await wait_until(lambda: r.engine.snapshot()["can_finish"], what="Band steht")
        assert await r.engine.finish() is True                     # Ende nur über „Training beenden“
        assert r.engine.state == S.aborted
    finally:
        await r.close()


# --------------------------------------------------------------------------- Verbindungsverlust (unverändert)
async def test_short_disconnect_resumes_with_belt_running(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    n = len(er.sim.ftms_writes)
    er.sim.inject_disconnect()
    await wait_until(lambda: er.engine.state in (S.connection_lost, S.running), what="Verlust")
    await wait_until(lambda: er.engine.state == S.running and er.tm.connected, timeout=8, what="wieder verbunden")
    await asyncio.sleep(0.4)
    assert START not in er.sim.ftms_writes[n:] and STOP not in er.sim.ftms_writes[n:]
    assert speeds(er.sim) == []


async def test_stop_during_connection_loss_is_still_sent_after_reconnect(er, island):
    await load_walk(er, island)
    await console_run(er, 2.0)
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    assert await er.engine.stop() is False                         # nicht bestätigbar, aber vorgemerkt
    assert er.engine.state == S.connection_lost                    # kein Ende
    er.sim.allow_reconnect = True
    await er.until(S.paused, timeout=8)
    assert er.sim.ftms_writes[-1] == STOP and er.engine.run_id is None


# --------------------------------------------------------------------------- Web
@pytest.fixture
def client(tmp_path):
    """Altes Verhalten (`connect_on_start = true`): Das Band ist schon vor „Start“ verbunden, so dass ein Start an der
    Konsole erkannt wird. Der Ablauf mit Verbindung erst beim Start steht in test_connect_on_demand.py."""
    from myrun_training.web.app import create_app
    cfg = make_config(tmp_path)
    cfg.treadmill.connect_on_start = True
    app = create_app(cfg, sim=True, time_scale=30.0)
    with TestClient(app) as c:
        c.app_state = app.state.app_state
        wait(lambda: c.app_state.safe_start_done, what="Dienststart-Prüfung")
        yield c


def walk_body(route="gipfelrunde", strength=100):
    return {"user": "anna", "course3d": {"kind": "island_terrain", "route_id": route, "terrain_strength_pct": strength}}


def test_web_load_course_flow(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}})
    for bad in ({"user": "anna"}, {"user": "anna", "course3d": {"kind": "island_fixed"}},
                {"user": "anna", "course3d": {"kind": "workout_generated"}}, {"course3d": {"kind": "island_terrain"}}):
        assert client.post("/api/training/load_course", json=bad).status_code == 400
    r = client.post("/api/training/load_course", json=walk_body())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["prepare"]["ready"] is True and d["snapshot"]["state"] == "ready"
    assert d["snapshot"]["workout"]["name"] == "Strecke ablaufen: Gipfelrunde"
    assert d["snapshot"]["course_walk"]["phase"] == "wait_start"
    assert d["snapshot"]["limits"]["max_speed_kmh"] == 3.0
    dev = client.app_state.sim_device
    # Wie am Gerät: die Konsole ignoriert den Start, solange die App ferngesteuert hat
    r = client.post("/api/sim/console_belt", json={"action": "start", "speed_kmh": 2.0})
    assert r.status_code == 409 and dev.state == "QSWaitForStartRC"
    assert client.post("/api/training/start", json={}).status_code == 400              # Sicherheitsbestätigung fehlt
    assert P.start_payload() not in dev.ftms_writes
    # Start per App (derselbe Pfad wie bei Workouts), danach kein Tempo-Befehl
    r = client.post("/api/training/start", json={"confirm": True, "load_id": d["snapshot"]["load_id"]})
    assert r.status_code == 200, r.text
    wait(lambda: training(client)["state"] == "running", what="running")
    assert dev.ftms_writes.count(P.start_payload()) == 1
    assert not [w for w in dev.ftms_writes if w[0] == P.OP_SET_SPEED]
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200      # läuft schon: kein zweiter START
    assert dev.ftms_writes.count(P.start_payload()) == 1
    assert client.post("/api/training/resume", json={}).status_code == 409                    # nur aus der Pause
    assert client.post("/api/training/skip", json={}).status_code == 409
    assert client.post("/api/training/finish", json={}).status_code == 400               # Bestätigung fehlt
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 409      # Band läuft
    # STOP-Knopf -> Pause, nicht Ende
    r = client.post("/api/stop", json={})
    assert r.status_code == 200 and r.json()["stop_confirmed"] is True
    wait(lambda: training(client)["state"] == "paused", what="paused")
    assert training(client)["outcome"] is None
    wait(lambda: dev.state.startswith("QSWaitForStart"), what="Band steht")
    wait(lambda: training(client)["course_walk"]["can_finish"], what="can_finish")
    # Weiter per App (kein Tempo wiederhergestellt)
    assert client.post("/api/training/resume", json={}).status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running 2")
    assert dev.ftms_writes.count(P.start_payload()) == 2
    assert not [w for w in dev.ftms_writes if w[0] == P.OP_SET_SPEED]
    # Fallback: Gerät, das den Konsolenstart erlaubt (Schalter im Simulator)
    assert client.post("/api/sim/console_belt", json={"action": "stop"}).status_code == 200
    wait(lambda: training(client)["state"] == "paused", what="paused 1b")
    wait(lambda: dev.state.startswith("QSWaitForStart"), what="Band steht 2")
    assert client.post("/api/sim/console_belt", json={"action": "start", "works_after_init": True}).status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running 3")
    assert dev.ftms_writes.count(P.start_payload()) == 2                                        # kein zusätzlicher START
    assert client.post("/api/sim/console_belt", json={"action": "stop"}).status_code == 200
    wait(lambda: training(client)["state"] == "paused", what="paused 2")
    wait(lambda: training(client)["course_walk"]["can_finish"], what="can_finish 2")
    r = client.post("/api/training/finish", json={"confirm": True})
    assert r.status_code == 200, r.text
    wait(lambda: training(client)["state"] == "finished", what="finished")
    run_id = training(client)["run_id"]
    assert run_id
    runs = client.get("/api/history/anna").json()
    assert runs and "Strecke ablaufen: Gipfelrunde" in str(runs[0])
    assert dev.ftms_writes.count(P.start_payload()) == 2 and not [w for w in dev.ftms_writes if w[0] == P.OP_SET_SPEED]


def test_web_sim_console_belt_validates(client):
    assert client.post("/api/sim/console_belt", json={"action": "x"}).status_code == 400
    assert client.post("/api/sim/console_belt", json={"action": "stop"}).status_code == 409


# --------------------------------------------------------------------------- Tempo per App (Nachtrag 01.12.2026)
async def test_app_speed_steps_relative_to_console_setpoint(er, island):
    await load_walk(er, island)
    await console_run(er, 6.0)
    eng = er.engine
    await asyncio.sleep(0.3)
    er.sim.console_set_speed(7.0)
    await asyncio.sleep(0.3)
    assert await eng.set_walk_speed(delta_kmh=0.5) == pytest.approx(7.5)
    assert await eng.set_walk_speed(delta_kmh=-0.5) == pytest.approx(7.0)
    assert await eng.set_walk_speed(delta_kmh=-0.5) == pytest.approx(6.5)
    assert speeds(er.sim) == [7.5, 7.0, 6.5]
    assert er.sim.speed_set == pytest.approx(6.5)
    assert eng.snapshot()["manual_offsets"]["speed_kmh"] == 0.0
    er.sim.console_set_speed(8.0)                                  # Konsole gleichberechtigt: letzter Wert gilt
    await asyncio.sleep(0.5)
    assert er.sim.speed_set == pytest.approx(8.0) and speeds(er.sim) == [7.5, 7.0, 6.5]
    assert START not in er.sim.ftms_writes
    assert eng.state == S.running
    er.assert_whitelist()


async def test_app_quick_speed_is_capped_by_global_limit(er_cap, island):
    er = er_cap
    await load_walk(er, island)
    await console_run(er, 1.2)
    await asyncio.sleep(0.3)
    assert await er.engine.set_walk_speed(speed_kmh=10) == pytest.approx(3.0)
    assert speeds(er.sim) == [3.0] and er.sim.speed_set == pytest.approx(3.0)
    assert any("global" in h for h in er.engine.snapshot()["hints"])
    assert await er.engine.set_walk_speed(delta_kmh=0.5) == pytest.approx(3.0)      # +0,5 über der Grenze: gekappt
    assert set(speeds(er.sim)) == {3.0}
    er.assert_whitelist()


async def test_app_speed_quick_values_up_to_user_limit(tmp_path, island):
    user = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, max_speed_kmh=13.0)
    er = ERig(tmp_path)
    try:
        await load_walk(er, island, user=user)
        await console_run(er, 2.0)
        assert await er.engine.set_walk_speed(speed_kmh=12) == pytest.approx(12.0)
        assert await er.engine.set_walk_speed(speed_kmh=15) == pytest.approx(13.0)
        assert speeds(er.sim) == [12.0, 13.0]
    finally:
        await er.close()


async def test_app_speed_rejects_when_not_allowed(er_cap, island):
    er = er_cap
    eng = er.engine
    await load_walk(er, island)
    with pytest.raises(EngineError):                              # Zustand ready
        await eng.set_walk_speed(speed_kmh=10)
    await console_run(er, 1.2)
    for kw in ({"speed_kmh": 11}, {"speed_kmh": 10, "delta_kmh": 0.5}, {"delta_kmh": 1.0}, {}):
        with pytest.raises(EngineError):                          # nur Schnellwahl oder ±0,5
            await eng.set_walk_speed(**kw)
    assert speeds(er.sim) == []
    await eng.set_erg(False)                                      # ERG aus: nichts senden
    with pytest.raises(EngineError, match="ERG"):
        await eng.set_walk_speed(speed_kmh=10)
    assert speeds(er.sim) == []
    await eng.set_erg(True, confirm=True)
    await console_halt(er)                                        # Pause: Zustand paused
    with pytest.raises(EngineError):
        await eng.set_walk_speed(delta_kmh=0.5)
    assert speeds(er.sim) == [] and START not in er.sim.ftms_writes


async def test_app_speed_needs_running_belt(er, island):
    await load_walk(er, island)
    await console_run(er, 1.2)
    er.sim.console_stop()                                         # Band steht, Zustand noch running (Telemetrie-Takt)
    await wait_until(lambda: not er.engine._belt_running_now(), what="Band steht")
    if er.engine.state == S.running:
        with pytest.raises(EngineError, match="Band"):
            await er.engine.set_walk_speed(speed_kmh=10)
    assert speeds(er.sim) == []


async def test_app_speed_not_in_other_modes(tmp_path):
    from test_engine import seg, workout
    r = ERig(tmp_path)
    try:
        await r.go(workout(seg("a", dur=60, v0=2.0)))
        with pytest.raises(EngineError, match="Strecke ablaufen"):
            await r.engine.set_walk_speed(speed_kmh=10)
    finally:
        await r.close()


def test_web_set_speed_endpoint(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}})
    assert client.post("/api/training/set_speed", json={"speed_kmh": 10}).status_code == 409      # kein Training
    assert client.post("/api/training/load_course", json=walk_body()).status_code == 200
    dev = client.app_state.sim_device
    assert client.post("/api/training/set_speed", json={"speed_kmh": 10}).status_code == 409      # nicht running
    assert client.post("/api/sim/console_belt", json={"action": "start", "speed_kmh": 2.0,
                                                      "works_after_init": True}).status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running")
    for bad in ({}, {"speed_kmh": 10, "delta_kmh": 0.5}, {"speed_kmh": "x"}, {"speed_kmh": 11}, {"delta_kmh": 2},
                {"delta_pct": 25}, {"delta_pct": "x"}, {"delta_pct": 5, "speed_kmh": 10}):
        assert client.post("/api/training/set_speed", json=bad).status_code in (400, 409), bad
    assert not [w for w in dev.ftms_writes if w[0] == P.OP_SET_SPEED]
    r = client.post("/api/training/set_speed", json={"speed_kmh": 10})
    assert r.status_code == 200, r.text
    assert dev.speed_set == pytest.approx(3.0)                    # globale Grenze 3,0
    assert [P.decode_speed_payload(w) for w in dev.ftms_writes if w[0] == P.OP_SET_SPEED] == [3.0]
    assert P.start_payload() not in dev.ftms_writes


# --------------------------------------------------------------------------- Tempo in Prozent (04.12.2026)
async def test_app_speed_pct_steps_on_current_speed(er, island):
    await load_walk(er, island)
    await console_run(er, 6.0)
    await asyncio.sleep(0.3)
    er.sim.console_set_speed(10.0)
    await asyncio.sleep(0.3)
    eng = er.engine
    assert await eng.set_walk_speed(delta_pct=5) == pytest.approx(10.5)
    assert await eng.set_walk_speed(delta_pct=-5) == pytest.approx(10.0)   # 10,5 * 0,95 = 9,975 -> 10,0
    er.sim.console_set_speed(3.0)
    await asyncio.sleep(0.3)
    assert await eng.set_walk_speed(delta_pct=5) == pytest.approx(3.2)         # 3,15 -> kaufmännisch 3,2
    er.sim.console_set_speed(1.0)
    await asyncio.sleep(0.3)
    assert await eng.set_walk_speed(delta_pct=5) == pytest.approx(1.1)         # 1,05 -> mindestens +0,1
    er.sim.console_set_speed(1.2)
    await asyncio.sleep(0.3)
    assert await eng.set_walk_speed(delta_pct=-5) == pytest.approx(1.1)        # 1,14 -> 1,1 (mindestens -0,1)
    assert await eng.set_walk_speed(delta_pct=-5) == pytest.approx(1.0)
    assert eng.snapshot()["manual_offsets"]["speed_pct"] == 0.0
    er.assert_whitelist()


async def test_app_speed_pct_validation(er, island):
    await load_walk(er, island)
    await console_run(er, 6.0)
    await asyncio.sleep(0.3)
    for kw in ({"delta_pct": 0}, {"delta_pct": 25}, {"delta_pct": 5, "delta_kmh": 0.5}, {"delta_pct": float("nan")}):
        with pytest.raises(EngineError):
            await er.engine.set_walk_speed(**kw)
