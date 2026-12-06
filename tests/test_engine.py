# SPDX-License-Identifier: EUPL-1.2
"""TrainingEngine gegen den GATT-Simulator (Zeitraffer, kurze Workouts)."""

import asyncio

import pytest
from conftest import TIME_SCALE, Rig, wait_until

from myrun_training.ble import protocol as P
from myrun_training.engine import EngineError, EngineState, TrainingEngine
from myrun_training.history import HistoryStore
from myrun_training.users import UserProfile
from myrun_training.workouts.model import Repeat, Segment, Workout

STOP = P.stop_payload()
S = EngineState
DONE = (S.finished, S.aborted)


def seg(label="s", dur=None, dist=None, v0=4.0, v1=None, i0=0.0, i1=None, mode="absolute", msgs=None):
    from myrun_training.workouts.model import Message
    return Segment(label=label, duration_s=dur, distance_m=dist, speed_mode=mode,
                   speed_kmh_start=v0 if mode == "absolute" else None,
                   speed_kmh_end=(v0 if v1 is None else v1) if mode == "absolute" else None,
                   incline_pct_start=i0, incline_pct_end=i0 if i1 is None else i1,
                   messages=[Message(o, t) for o, t in (msgs or [])])


def workout(*blocks, wid="test"):
    return Workout(id=wid, name="Test", blocks=list(blocks))


USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})


class ERig:
    def __init__(self, tmp_path, cap=False, tm_cfg=None, **sim_kw):
        self.rig = Rig(cap=cap, tm_cfg=tm_cfg, **sim_kw)
        self.history = HistoryStore(tmp_path)
        self.engine = TrainingEngine(self.rig.tm, self.rig.guard, time_scale=TIME_SCALE,
                                     history=self.history, software_version="test")
        self.sim, self.tm = self.rig.sim, self.rig.tm

    async def go(self, wk, start=True):
        self.engine.load(wk, USER)
        await self.rig.tm.connect()
        rep = await self.engine.prepare()
        assert rep.ready and self.engine.state == S.ready
        if start:
            await self.engine.start()

    async def until(self, *states, timeout=10.0):
        await wait_until(lambda: self.engine.state in states, timeout=timeout,
                         what=f"Zustand {[s.value for s in states]} (ist {self.engine.state.value})")

    async def until_step(self, n, timeout=10.0):
        await wait_until(lambda: self.engine.snapshot()["step_index"] >= n and self.engine.state == S.running,
                         timeout=timeout, what=f"Schritt {n}")

    async def settled(self, kmh=4.0):
        """Schritt läuft und das Soll-Tempo ist am Gerät angekommen."""
        await self.until_step(1)
        await wait_until(lambda: abs(self.sim.speed_set - kmh) < 1e-9 and self.engine.state == S.running,
                         what=f"Soll-Tempo {kmh}")

    def speeds(self):
        return [P.decode_speed_payload(w) for w in self.sim.ftms_writes if w[0] == P.OP_SET_SPEED and len(w) == 3]

    def assert_whitelist(self):
        for w in self.sim.ftms_writes:
            P.check_ftms_payload(w)
            assert w[:2] != bytes([8, 2]), "FTMS-Pause 08 02 ist nicht belegt und darf nie gesendet werden"
        for c in self.sim.text_commands:
            P.check_text_command(c)
            assert "SETDATE" not in c

    def history_summary(self):
        assert self.engine.run_id, "keine Historie gespeichert"
        return self.history.get("anna", self.engine.run_id, include_samples=True)

    async def close(self):
        await self.engine.close()
        await self.rig.close()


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


# --------------------------------------------------------------------------- Ablauf
async def test_full_flow_constant_ramp_repeat_distance(er):
    wk = workout(seg("Warm", dur=3, v0=4, i0=1),
                 seg("Rampe", dur=6, v0=4, v1=8, i0=0, i1=2),
                 Repeat(2, [seg("Schnell", dur=2, v0=7), seg("Locker", dur=2, v0=5)]),
                 seg("Strecke", dist=8, v0=6))
    await er.go(wk)
    await er.until(*DONE, timeout=20)
    e = er.engine
    assert e.state == S.finished and e.snapshot()["outcome"] == "finished"
    sm = er.history_summary()
    assert sm["outcome"] == "finished" and sm["stop_confirmed"] is True
    assert [lap["label"] for lap in sm["laps"]] == ["Warm", "Rampe", "Schnell", "Locker", "Schnell", "Locker", "Strecke"]
    assert all(lap["result"] == "fertig" for lap in sm["laps"])
    laps = {i: lap for i, lap in enumerate(sm["laps"])}
    assert 2.5 <= laps[0]["duration_s"] <= 4.5 and 5.5 <= laps[1]["duration_s"] <= 7.5
    assert 8 <= laps[6]["distance_m"] < 16                       # Distanz-Schritt endet nach >= 8 m
    assert len(sm["samples"]) >= 10 and sm["samples"][0]["state"] in ("running", "starting")
    assert sm["totals"]["distance_m"] > 8
    # Rampe: mehrere Zwischenwerte zwischen 4 und 8 km/h gesendet
    mid = [v for v in er.speeds() if 4.2 < v < 7.8]
    assert len(mid) >= 3
    assert 4.0 in er.speeds() and 7.0 in er.speeds() and 5.0 in er.speeds() and 6.0 in er.speeds()
    # Ende: STOP als letzter FTMS-Befehl
    assert er.sim.ftms_writes[-1] == STOP
    er.assert_whitelist()
    assert sm["errorlog_new"] == []


async def test_no_incline_command_before_stop_at_end(er):
    await er.go(workout(seg("a", dur=3, v0=4, i0=2.0)))
    await er.until(*DONE, timeout=15)
    assert er.engine.state == S.finished
    assert er.sim.ftms_writes[-1] == STOP
    assert er.sim.ftms_writes[-2] == P.incline_payload(2.0)    # kein Absenken vor dem STOP
    assert P.incline_payload(0.0) not in er.sim.ftms_writes
    assert er.sim.incline_set == 2.0
    i_start = er.sim.ftms_writes.index(P.start_payload())
    i_inc = er.sim.ftms_writes.index(P.incline_payload(2.0))
    assert i_inc > i_start


async def test_incline_is_sent_only_after_belt_runs_and_retried(er, monkeypatch):
    from myrun_training.errors import InclineNotAllowed
    real = er.tm.set_incline
    calls = {"n": 0}

    async def flaky(pct):
        calls["n"] += 1
        if calls["n"] == 1:
            raise InclineNotAllowed("Steigungsänderung nur bei laufendem Band")
        return await real(pct)

    monkeypatch.setattr(er.tm, "set_incline", flaky)
    await er.go(workout(seg("a", dur=4, v0=4, i0=1.5)))
    await wait_until(lambda: P.incline_payload(1.5) in er.sim.ftms_writes, what="Steigung gesendet")
    assert calls["n"] >= 2                                      # erster Versuch abgelehnt, im nächsten Tick neu
    assert er.sim.running and er.sim.meas_speed > 0.2
    await er.until(*DONE, timeout=15)


async def test_global_limit_limits_and_reports(er_cap):
    await er_cap.go(workout(seg("zu schnell", dur=3, v0=9)))
    await wait_until(lambda: any("global" in h for h in er_cap.engine.snapshot()["hints"]), what="Hinweis limited")
    await er_cap.until(*DONE, timeout=15)
    assert er_cap.engine.state == S.finished
    assert max(er_cap.speeds()) == 3.0 and 9.0 not in er_cap.speeds()
    assert er_cap.history_summary()["limits"]["max_speed_kmh"] == 3.0 and "phase0_lock" not in er_cap.history_summary()


async def test_hold_keeps_speed_and_sends_nothing(er):
    await er.go(workout(seg("a", dur=3, v0=5), seg("halten", dur=3, mode="hold")))
    await er.until_step(2)
    n = len(er.speeds())
    await er.until(*DONE, timeout=15)
    assert er.speeds()[:n].count(5.0) >= 1 and len(er.speeds()) == n


# --------------------------------------------------------------------------- Bedienung
async def test_pause_resume_time_not_counted_and_targets_reset(er):
    await er.go(workout(seg("lang", dur=8, v0=5, i0=1.0)))
    await er.until_step(1)
    await wait_until(lambda: er.engine.snapshot()["elapsed_s"] >= 2.0, what="2 s Training")
    await er.engine.pause()
    assert er.engine.state == S.paused and STOP in er.sim.ftms_writes
    e0 = er.engine.snapshot()["elapsed_s"]
    await asyncio.sleep(0.5)                                     # = 15 s Trainingszeit Pause
    assert er.engine.snapshot()["elapsed_s"] == e0
    starts = er.sim.ftms_writes.count(P.start_payload())
    await er.engine.resume()
    assert er.engine.state == S.running
    assert er.sim.ftms_writes.count(P.start_payload()) == starts + 1
    assert er.sim.ftms_writes.index(P.speed_payload(5.0), er.sim.ftms_writes.index(P.start_payload()) + 1) > 0
    assert er.sim.ftms_writes[-1] != STOP
    await er.until(*DONE, timeout=15)
    sm = er.history_summary()
    assert 7.5 <= sm["totals"]["elapsed_s"] <= 10.5               # Pausenzeit zählt nicht
    assert sm["totals"]["paused_s"] > 10
    assert er.sim.ftms_writes.count(P.incline_payload(1.0)) >= 2  # nach Resume erneut gesetzt
    er.assert_whitelist()


async def test_operations_in_wrong_state_raise(er):
    e = er.engine
    with pytest.raises(EngineError):
        await e.prepare()                                        # nichts geladen
    e.load(workout(seg("a", dur=30, v0=4)), USER)
    for coro in (e.start(), e.pause(), e.resume(), e.skip(), e.adjust_speed(0.1), e.adjust_incline(0.5)):
        with pytest.raises(EngineError):
            await coro
    assert e.state == S.idle
    await er.rig.tm.connect()
    await e.prepare()
    await e.start()
    await er.until_step(1)
    with pytest.raises(EngineError):
        await e.resume()
    with pytest.raises(EngineError):
        await e.start()
    with pytest.raises(EngineError):
        e.load(workout(seg("b", dur=3)), USER)                   # während des Trainings
    assert await e.stop() is True


async def test_skip_moves_on_and_last_step_ends(er):
    await er.go(workout(seg("a", dur=60, v0=4), seg("b", dur=60, v0=6)))
    await er.until_step(1)
    await er.engine.skip()
    assert er.engine.snapshot()["step_index"] == 2
    await wait_until(lambda: 6.0 in er.speeds(), what="Tempo Schritt 2")
    await er.engine.skip()
    assert er.engine.state in (S.finishing, S.finished)
    await er.until(S.finished)
    sm = er.history_summary()
    assert [lap["result"] for lap in sm["laps"]] == ["übersprungen", "übersprungen"]
    assert sm["outcome"] == "finished" and er.sim.ftms_writes[-1] == STOP


async def test_adjust_speed_and_incline_persist_over_step_change_and_limits(er):
    await er.go(workout(seg("a", dur=60, v0=5, i0=1.0), seg("b", dur=60, v0=6, i0=0.0), seg("c", dur=60, mode="hold")))
    await er.until_step(1)
    await wait_until(lambda: abs(er.sim.speed_set - 5.0) < 1e-9, what="Tempo 5")
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Steigung 1")
    await er.engine.adjust_speed(0.1)
    off = await er.engine.adjust_speed(0.1)
    assert off == pytest.approx(0.2) and er.sim.speed_set == pytest.approx(5.2)
    assert await er.engine.adjust_incline(0.5) == pytest.approx(0.5) and er.sim.incline_set == 1.5
    assert er.engine.snapshot()["manual_offsets"] == {"speed_kmh": 0.2, "speed_pct": 0.0, "incline_pct": 0.5}
    await er.engine.skip()                       # Versatz bleibt über den Schrittwechsel (auch bei skip)
    assert er.engine.snapshot()["manual_offsets"] == {"speed_kmh": 0.2, "speed_pct": 0.0, "incline_pct": 0.5}
    await wait_until(lambda: abs(er.sim.speed_set - 6.2) < 1e-9 and er.sim.incline_set == 0.5, what="Plan + Versatz Schritt 2")
    await er.engine.skip()                       # hold: Plantempo 6 + Versatz, nicht doppelt
    await er.until_step(3)
    assert er.engine.snapshot()["current_step"]["target_speed"]["kmh"] == pytest.approx(6.2)
    assert abs(er.sim.speed_set - 6.2) < 1e-9
    # Zurücksetzen (getrennt und gemeinsam) sendet den Plan-Sollwert
    await er.engine.reset_offsets("speed")
    assert er.engine.snapshot()["manual_offsets"] == {"speed_kmh": 0.0, "speed_pct": 0.0, "incline_pct": 0.5}
    await wait_until(lambda: abs(er.sim.speed_set - 6.0) < 1e-9, what="Plantempo nach Reset")
    await er.engine.reset_offsets("all")
    assert er.engine.snapshot()["manual_offsets"] == {"speed_kmh": 0.0, "speed_pct": 0.0, "incline_pct": 0.0}
    await wait_until(lambda: er.sim.incline_set == 0.0, what="Plansteigung nach Reset")
    # Begrenzung: Steigung bleibt <= 12 % (globale Grenze), Tempo <= 20 km/h
    await er.engine.adjust_incline(40)
    assert er.sim.incline_set == 12.0
    await er.engine.adjust_speed(100)
    assert er.sim.speed_set == 20.0
    assert all(v <= 20.0 for v in er.speeds())
    sources = [e["message"] for e in er.engine.recorder.events if e["kind"] == "offset"]
    assert sources and all("Quelle: App" in m for m in sources)
    er.assert_whitelist()


async def test_adjust_speed_capped_by_global_limit(er_cap):
    await er_cap.go(workout(seg("a", dur=60, v0=2.5)))
    await er_cap.until_step(1)
    await wait_until(lambda: abs(er_cap.sim.speed_set - 2.5) < 1e-9, what="Tempo 2,5")
    for _ in range(8):
        await er_cap.engine.adjust_speed(0.1)
    assert er_cap.sim.speed_set == 3.0 and max(er_cap.speeds()) == 3.0
    assert er_cap.engine.snapshot()["manual_offsets"]["speed_kmh"] == pytest.approx(0.5)


async def test_adjust_offset_relative_to_capped_plan_speed(er_cap):
    """Plan 7,2 km/h unter globaler Grenze 3,0: Versatz bezieht sich auf 3,0, nicht auf 7,2."""
    await er_cap.go(workout(seg("a", dur=60, v0=7.2)))
    await er_cap.until_step(1)
    await wait_until(lambda: abs(er_cap.sim.speed_set - 3.0) < 1e-9, what="Tempo 3,0 (begrenzt)")
    assert await er_cap.engine.adjust_speed(0.2) == pytest.approx(0.0)       # schon am Maximum
    assert await er_cap.engine.adjust_speed(-0.2) == pytest.approx(-0.2)
    assert er_cap.sim.speed_set == pytest.approx(2.8)
    snap = er_cap.engine.snapshot()
    assert snap["manual_offsets"]["speed_kmh"] == pytest.approx(-0.2)
    assert snap["current_step"]["target_speed"]["kmh"] == pytest.approx(2.8)
    assert max(er_cap.speeds()) <= 3.0


async def test_user_stop_aborts_with_reason_and_history(er):
    await er.go(workout(seg("a", dur=60, v0=4, i0=1.0)))
    await er.until_step(1)
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Steigung")
    assert await er.engine.stop() is True
    assert er.engine.state == S.paused                          # STOP / Pause: Band hält, Training bleibt
    assert er.sim.ftms_writes[-1] == STOP
    await wait_until(lambda: er.engine.snapshot()["can_finish"], what="Band steht")
    assert await er.engine.finish() is True                     # Ende nur über „Training beenden“
    assert er.engine.state == S.aborted
    assert er.sim.ftms_writes[-2:] == [STOP, STOP]               # Pause-STOP und STOP beim Beenden
    assert P.incline_payload(0.0) not in er.sim.ftms_writes     # STOP senkt die Steigung nicht ab
    sm = er.history_summary()
    assert sm["outcome"] == "aborted" and sm["reason"] == "vom Nutzer beendet"
    assert sm["laps"][-1]["result"] == "abgebrochen"


# --------------------------------------------------------------------------- Sicherheitsreaktionen
async def test_fault_aborts_and_stops(er):
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.settled(4.0)
    er.sim.inject_hardware_fault()
    await er.until(*DONE)
    assert er.engine.state == S.aborted and er.sim.ftms_writes[-1] == STOP
    sm = er.history_summary()
    assert "Hardwarefehler" in sm["reason"]
    assert any(a["kind"] == "fault" and a["active"] for a in er.engine.snapshot()["alarms"])
    assert sm["errorlog_new"] and sm["errorlog_new"][0][0] == "904"


async def test_safety_key_aborts(er):
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.settled(4.0)
    er.sim._notify(P.MACHINE_STATUS, bytes([0x03]))
    await er.until(*DONE)
    assert er.engine.state == S.aborted
    assert "Sicherheitsschlüssel" in er.history_summary()["reason"]
    assert er.sim.ftms_writes[-1] == STOP


async def test_connection_lost_then_reconnected_pauses_never_resumes_alone(tmp_path):
    """Richtlinie on_reconnect = "stop" (altes Verhalten)."""
    er = ERig(tmp_path, tm_cfg={"on_reconnect": "stop"})
    try:
        await _connection_lost_policy_stop(er)
    finally:
        await er.close()


async def _connection_lost_policy_stop(er):
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.settled(4.0)
    states = []
    q = er.engine.subscribe()
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, S.paused, timeout=5)
    await er.until(S.paused, timeout=10)                         # nach reconnected: pausiert
    while not q.empty():
        states.append(q.get_nowait()["state"])
    assert "connection_lost" in states
    await wait_until(lambda: not er.sim.running and er.sim.meas_speed < 0.1, what="Band wurde gestoppt (auto_stop)")
    assert "auto_stop" in er.rig.kinds() and STOP in er.sim.ftms_writes
    e0 = er.engine.snapshot()["elapsed_s"]
    starts = er.sim.ftms_writes.count(P.start_payload())
    await asyncio.sleep(0.4)                                     # kein automatisches Weiterlaufen
    assert er.engine.state == S.paused and er.engine.snapshot()["elapsed_s"] == e0
    assert er.sim.ftms_writes.count(P.start_payload()) == starts and not er.sim.running
    assert not any(a["active"] for a in er.engine.snapshot()["alarms"] if a["kind"] == "connection_lost")
    await er.engine.resume()                                     # nur auf Bedienung
    assert er.engine.state == S.running
    assert await er.engine.stop() is True


async def test_connection_never_returns_alarm_and_stop_unconfirmed(tmp_path):
    er = ERig(tmp_path, allow_reconnect=False)
    try:
        await er.go(workout(seg("a", dur=60, v0=4)))
        await er.settled(4.0)
        er.sim.inject_disconnect()
        await er.until(S.connection_lost)
        await wait_until(lambda: any(a["kind"] == "reconnect_failed" and a["active"]
                                     for a in er.engine.snapshot()["alarms"]), timeout=6, what="Alarm reconnect_failed")
        await asyncio.sleep(0.2)
        assert er.engine.state == S.connection_lost             # kein Weiterlaufen, kein stilles Ende
        assert await er.engine.stop() is False                  # STOP ohne Verbindung nicht möglich (wird gemerkt)
        assert er.engine.state == S.connection_lost             # Verbindungsverlust-Logik unverändert, kein Abbruch
        assert any(a["kind"] == "stop_unconfirmed" and a["active"] for a in er.engine.snapshot()["alarms"])
        # keine Sackgasse: „Training beenden“ bleibt bei verlorener Verbindung möglich und speichert den Lauf
        assert er.engine.snapshot()["can_finish"] is True
        await er.engine.finish()
        assert er.engine.state == S.aborted
        sm = er.history_summary()
        assert sm["stop_confirmed"] is False
        assert any(a["kind"] == "stop_unconfirmed" for a in sm["alarms"])
    finally:
        await er.close()


async def test_status_stale_watchdog_stops_and_pauses(tmp_path):
    """Richtlinie on_status_stale = "stop" (altes Verhalten: Watchdog-STOP)."""
    er = ERig(tmp_path, tm_cfg={"on_status_stale": "stop"})
    try:
        await _status_stale_policy_stop(er)
    finally:
        await er.close()


async def _status_stale_policy_stop(er):
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.settled(4.0)
    er.sim.inject_text_silence(True)
    await er.until(S.paused, timeout=8)
    assert STOP in er.sim.ftms_writes
    assert any(a["kind"] == "status_stale" and a["active"] for a in er.engine.snapshot()["alarms"])
    e0 = er.engine.snapshot()["elapsed_s"]
    starts = er.sim.ftms_writes.count(P.start_payload())
    er.sim.inject_text_silence(False)
    await wait_until(lambda: not any(a["kind"] == "status_stale" and a["active"]
                                     for a in er.engine.snapshot()["alarms"]), timeout=10, what="status_ok")
    await asyncio.sleep(0.3)
    assert er.engine.state == S.paused and er.engine.snapshot()["elapsed_s"] == e0
    assert er.sim.ftms_writes.count(P.start_payload()) == starts


async def test_pause_survives_one_rejected_stop(er):
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.settled(4.0)
    er.sim.reject_next_stop = True
    # tm.stop() versucht nach Ablehnung Init + STOP erneut -> Erfolg; Pause gelingt trotzdem
    await er.engine.pause()
    assert er.engine.state == S.paused


async def test_engine_loop_exception_stops_and_saves(er, monkeypatch):
    async def boom(self):
        raise RuntimeError("kaputt")
    monkeypatch.setattr(TrainingEngine, "_apply_targets", boom)
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.until(*DONE)
    assert er.engine.state == S.aborted and er.sim.ftms_writes[-1] == STOP
    sm = er.history_summary()
    assert "Interner Fehler" in sm["reason"]


async def test_start_not_allowed_returns_to_ready(er):
    er.engine.load(workout(seg("a", dur=5, v0=4)), USER)
    await er.rig.tm.connect()
    await er.engine.prepare()
    er.sim.state = "QSRunningRC"                                 # Gerät nicht startbereit
    from myrun_training.errors import StartNotAllowed
    with pytest.raises(StartNotAllowed):
        await er.engine.start()
    assert er.engine.state == S.ready and P.start_payload() not in er.sim.ftms_writes


async def test_prepare_not_ready_stays_idle(er):
    er.engine.load(workout(seg("a", dur=5, v0=4)), USER)
    await er.rig.tm.connect()
    er.sim.inject_hardware_fault()
    rep = await er.engine.prepare()
    assert not rep.ready and er.engine.state == S.idle
    assert any("Hardwarefehler" in h for h in er.engine.snapshot()["hints"])
    assert er.engine.prepare_report.errorlog[0][0] == "904"


async def test_snapshot_is_json_and_complete(er):
    import json
    await er.go(workout(seg("a", dur=3, v0=5, msgs=[(1, "Hallo")]), seg("b", dur=3, v0=6)))
    await er.until_step(1)
    snap = er.engine.snapshot()
    json.dumps(snap)
    for k in ("state", "user", "workout", "step_index", "step_count", "current_step", "next_step", "elapsed_s",
              "remaining_est_s", "distance_m", "telemetry", "hr", "alarms", "hints", "profile", "manual_offsets"):
        assert k in snap
    assert snap["user"] == {"id": "anna", "name": "Anna", "avatar": "classic", "auto_3d_on_start": False, "bots": "off"}
    assert snap["step_count"] == 2 and snap["hr"] is None
    assert snap["current_step"]["target_speed"]["pace"] == "12:00" and snap["next_step"]["label"] == "b"
    assert len(snap["profile"]) == 2
    await er.until(*DONE, timeout=15)


async def test_safety_key_and_fault_idle_are_quiet(er):
    """Ohne App-Training (z. B. nur an der Konsole trainiert): gezogener Schlüssel und Hardwarefehler nur ruhig."""
    from myrun_training.ble.treadmill import TreadmillEvent
    eng = er.engine
    eng._on_tm_event(TreadmillEvent("safety_key", "Schlüssel"))
    eng._on_tm_event(TreadmillEvent("fault", "QSHardwareFault"))
    shown = {x["kind"]: x for x in eng.snapshot()["alarms"]}
    assert shown["safety_key"]["level"] == "info" and shown["fault"]["level"] == "info"
    assert {a["kind"]: a["level"] for a in eng.alarms} == {"safety_key": "critical", "fault": "critical"}



async def test_status_stale_idle_is_quiet_but_loud_when_active(er):
    """Im Leerlauf nur ruhig (info); wurde der Alarm im Training ausgelöst, bleibt er kritisch (auch nach Abbruch)."""
    from myrun_training.ble.treadmill import TreadmillEvent
    eng = er.engine
    eng._on_tm_event(TreadmillEvent("status_stale", "Kein gültiger Status seit 9 s"))
    a = [x for x in eng.snapshot()["alarms"] if x["kind"] == "status_stale"][0]
    assert a["level"] == "info" and "quiet" not in a and "Kein gültiger" not in a["message"]
    assert eng.alarms[0]["level"] == "critical"                  # gespeichert unverändert
    eng._clear_alarm("status_stale")
    await er.go(workout(seg("a", dur=60, v0=4)))
    await er.settled(4.0)
    eng._alarm("status_stale", "x", "critical")
    a = [x for x in eng.snapshot()["alarms"] if x["kind"] == "status_stale" and x["active"]][0]
    assert a["level"] == "critical" and a["message"] == "x"


# --------------------------------------------------------------------------- Tempo-Versatz in Prozent (04.12.2026)
async def test_adjust_speed_pct_is_factor_over_steps_limit_reset_and_resume(er):
    await er.go(workout(seg("a", dur=60, v0=10), seg("b", dur=60, v0=16), seg("c", dur=60, mode="hold")))
    await er.until_step(1)
    await wait_until(lambda: abs(er.sim.speed_set - 10.0) < 1e-9, what="Tempo 10")
    assert await er.engine.adjust_speed_pct(5) == pytest.approx(5.0)
    assert er.sim.speed_set == pytest.approx(10.5)
    snap = er.engine.snapshot()["manual_offsets"]
    assert snap == {"speed_kmh": 0.0, "speed_pct": 5.0, "incline_pct": 0.0}
    ev = [e["message"] for e in er.engine.recorder.events if e["kind"] == "offset"]
    assert any("Versatz Tempo +5,0 %" in m for m in ev)
    await er.engine.skip()
    await wait_until(lambda: abs(er.sim.speed_set - 16.8) < 1e-9, what="Folgeschritt 16 x 1,05")
    # Pause und Fortsetzen: Plan x Faktor
    await er.engine.pause()
    await er.until(S.paused)
    await er.engine.resume()
    await er.until(S.running)
    await wait_until(lambda: abs(er.sim.speed_set - 16.8) < 1e-9, what="nach Resume")
    # Grenze +-50 %
    for _ in range(12):
        await er.engine.adjust_speed_pct(5)
    assert er.sim.speed_set == pytest.approx(20.0)       # +50 % wären 24; globale Grenze 20 kappt
    assert er.engine.snapshot()["manual_offsets"]["speed_pct"] == pytest.approx(25.0)   # aus gesendetem Wert zurückgerechnet
    for _ in range(25):
        await er.engine.adjust_speed_pct(-5)
    assert er.engine.snapshot()["manual_offsets"]["speed_pct"] == -50.0
    assert er.sim.speed_set == pytest.approx(8.0)
    await er.engine.reset_offsets("speed")
    assert er.engine.snapshot()["manual_offsets"]["speed_pct"] == 0.0
    await wait_until(lambda: abs(er.sim.speed_set - 16.0) < 1e-9, what="Plantempo nach Reset")
    er.assert_whitelist()


async def test_adjust_speed_pct_rounding_keeps_exact_steps(er):
    # Reine Rundung des gesendeten Tempos darf den Prozentversatz nicht verschieben: + und − führen exakt auf 0 zurück.
    await er.go(workout(seg("a", dur=60, v0=9.3)))
    await er.until_step(1)
    await wait_until(lambda: abs(er.sim.speed_set - 9.3) < 1e-9, what="Tempo 9,3")
    assert await er.engine.adjust_speed_pct(5) == 5.0
    assert await er.engine.adjust_speed_pct(5) == 10.0
    assert await er.engine.adjust_speed_pct(-5) == 5.0
    assert await er.engine.adjust_speed_pct(-5) == 0.0
    assert er.sim.speed_set == pytest.approx(9.3)


async def test_adjust_speed_pct_capped_by_limit_recomputes_pct(er_cap):
    await er_cap.go(workout(seg("a", dur=60, v0=2.5)))
    await er_cap.until_step(1)
    await wait_until(lambda: abs(er_cap.sim.speed_set - 2.5) < 1e-9, what="Tempo 2,5")
    for _ in range(6):
        await er_cap.engine.adjust_speed_pct(5)
    assert er_cap.sim.speed_set == 3.0 and max(er_cap.speeds()) == 3.0
    mo = er_cap.engine.snapshot()["manual_offsets"]
    assert mo["speed_pct"] == pytest.approx(20.0) and mo["speed_kmh"] == 0.0           # nicht weiter gewachsen
    assert await er_cap.engine.adjust_speed_pct(-5) == pytest.approx(15.0)


async def test_pct_and_kmh_offsets_combine_console_stays_kmh_and_reset_clears_both(er):
    await er.go(workout(seg("a", dur=60, v0=10), seg("b", dur=60, v0=16)))
    await er.until_step(1)
    await wait_until(lambda: abs(er.sim.speed_set - 10.0) < 1e-9, what="Tempo 10")
    await er.engine.adjust_speed_pct(10)                         # 11,0
    await er.engine.adjust_speed(0.5)                            # 11,5 (km/h additiv, kein Umrechnen)
    mo = er.engine.snapshot()["manual_offsets"]
    assert mo["speed_pct"] == 10.0 and mo["speed_kmh"] == 0.5 and er.sim.speed_set == pytest.approx(11.5)
    await asyncio.sleep(0.5)
    er.sim.console_set_speed(12.0)                               # Konsole: Ist = Konsolenwert, Versatz in km/h
    await wait_until(lambda: er.engine.snapshot()["manual_offsets"]["speed_kmh"] == pytest.approx(1.0), what="km/h-Versatz")
    assert er.engine.snapshot()["manual_offsets"]["speed_pct"] == 10.0
    assert er.engine.snapshot()["current_step"]["target_speed"]["kmh"] == pytest.approx(12.0)
    await er.engine.skip()                                       # Folgeschritt: Plan x Faktor + km/h
    await wait_until(lambda: abs(er.sim.speed_set - 18.6) < 1e-9, what="16 x 1,1 + 1,0")
    await er.engine.reset_offsets("speed")
    mo = er.engine.snapshot()["manual_offsets"]
    assert mo["speed_pct"] == 0.0 and mo["speed_kmh"] == 0.0
    await wait_until(lambda: abs(er.sim.speed_set - 16.0) < 1e-9, what="Plan")


async def test_adjust_speed_pct_refused_without_target_speed(er):
    await er.go(workout(seg("a", dur=60, mode="hold")))
    await er.until_step(1)
    with pytest.raises(EngineError, match="Soll-Tempo"):
        await er.engine.adjust_speed_pct(5)


async def test_old_summary_without_speed_pct_stays_readable(er):
    await er.go(workout(seg("a", dur=3, v0=5)))
    await er.until(S.finished, timeout=20)
    sm = er.history_summary()
    assert sm["outcome"] == "finished" and "manual_offsets" not in sm      # Versatz wird nicht in der Summary gespeichert
