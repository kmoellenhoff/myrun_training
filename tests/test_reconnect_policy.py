# SPDX-License-Identifier: EUPL-1.2
"""Verhalten bei Verbindungsverlust und veraltetem Status (Entscheidung des Nutzers, 29.11.2026).

Standard `on_reconnect = "resume_if_short"`: kurze Trennung -> weiter; lange -> nur beobachten; Band steht -> pausiert.
Aufgestaute Befehle werden nie nachgeholt; ein während der Trennung angeforderter STOP wird immer gesendet."""

import asyncio

import pytest
from conftest import Rig, wait_until
from fastapi.testclient import TestClient
from test_engine import STOP, ERig, S, seg, workout
from test_web import make_config, setup_training, start_running, training, wait, wk

from myrun_training.ble import protocol as P
from myrun_training.ble import treadmill as T
from myrun_training.config import ConfigError, TreadmillConfig, validate, Config
from myrun_training.web.app import create_app

CONTROL_OPS = (P.OP_START, P.OP_SET_SPEED, P.OP_SET_INCLINE)
LONG_GAP_S = 0.8        # Echtzeit; mal time_scale 30 = 24 s Simulationszeit (> resume_window_s = 10)


def control_writes(sim, start=0):
    return [w for w in sim.ftms_writes[start:] if w[0] in CONTROL_OPS]


async def long_disconnect(er, real_s=LONG_GAP_S):
    """Verbindung bricht ab und bleibt `real_s` Sekunden (Echtzeit) weg."""
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    await asyncio.sleep(real_s)
    er.sim.allow_reconnect = True


@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


# --------------------------------------------------------------------------- Laufband-Schicht
async def test_reconnected_event_has_data_and_no_auto_stop_by_default():
    r = Rig()
    try:
        await r.running()
        n = len(r.sim.ftms_writes)
        r.sim.inject_disconnect()
        await wait_until(lambda: "reconnected" in r.kinds(), what="reconnected")
        await asyncio.sleep(0.3)
        ev = [e for e in r.events if e.kind == "reconnected"][0]
        assert ev.data["belt_running"] is True and ev.data["stop_pending_sent"] is False
        assert ev.data["state"].startswith("QSRunning") and ev.data["fault"] is False
        assert ev.data["disconnected_s"] >= 0
        assert "auto_stop" not in r.kinds() and STOP not in r.sim.ftms_writes[n:]
        assert r.sim.running                                    # Band läuft weiter
        assert control_writes(r.sim, n) == []                   # keine aufgestauten Befehle
    finally:
        await r.close()


@pytest.mark.parametrize("policy", ["resume_if_short", "listen_only", "stop"])
async def test_stop_requested_while_disconnected_is_always_sent(policy):
    r = Rig(tm_cfg={"on_reconnect": policy})
    try:
        await r.running()
        r.sim.allow_reconnect = False
        r.sim.inject_disconnect()
        await wait_until(lambda: "connection_lost" in r.kinds(), what="connection_lost")
        assert await r.tm.stop() is False
        n = len(r.sim.ftms_writes)
        r.sim.allow_reconnect = True
        await wait_until(lambda: "reconnected" in r.kinds(), timeout=6, what="reconnected")
        await wait_until(lambda: STOP in r.sim.ftms_writes[n:], what="STOP nach Wiederverbindung")
        ev = [e for e in r.events if e.kind == "reconnected"][0]
        assert ev.data["stop_pending_sent"] is True
        await wait_until(lambda: not r.sim.running, what="Band steht")
    finally:
        await r.close()


async def test_old_stop_does_not_leak_into_later_reconnect():
    r = Rig()
    try:
        await r.ready()
        assert await r.tm.stop() is True                 # normaler STOP bei Verbindung
        r.sim.inject_disconnect()
        await wait_until(lambda: "reconnected" in r.kinds(), what="reconnected")
        ev = [e for e in r.events if e.kind == "reconnected"][0]
        assert ev.data["stop_pending_sent"] is False
    finally:
        await r.close()


# --------------------------------------------------------------------------- Engine: kurze Trennung
async def test_short_loss_resumes_without_stop(er):
    await er.go(workout(seg("a", dur=60, v0=4, i0=1.0)))
    await er.settled(4.0)
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Steigung gesetzt")
    n = len(er.sim.ftms_writes)
    el0 = er.engine.snapshot()["elapsed_s"]
    states = []
    q = er.engine.subscribe()
    er.sim.inject_disconnect()
    await wait_until(lambda: any(s.get("state") == "connection_lost" for s in _drain(q, states)), what="lost")
    await wait_until(lambda: er.engine.state == S.running, timeout=10, what="läuft weiter")
    assert STOP not in er.sim.ftms_writes[n:]
    # Sollwerte neu gesendet (nach Init), nichts anderes
    await wait_until(lambda: P.speed_payload(4.0) in er.sim.ftms_writes[n:]
                     and P.incline_payload(1.0) in er.sim.ftms_writes[n:], what="Sollwerte erneut gesendet")
    assert P.start_payload() not in er.sim.ftms_writes[n:]
    snap = er.engine.snapshot()
    al = [a for a in snap["alarms"] if a["kind"] == "resumed_after_reconnect"]
    assert al and al[0]["active"] and al[0]["level"] == "warning" and "läuft weiter" in al[0]["message"]
    assert snap["reconnect"]["policy"] == "resume_if_short"
    assert not any(a["active"] for a in snap["alarms"] if a["kind"] == "connection_lost")
    assert snap["elapsed_s"] > el0                      # Zeit zählt weiter
    assert any("läuft weiter" in e["message"] for e in er.engine.recorder.events)
    er.assert_whitelist()
    assert await er.engine.stop() is True


def _drain(q, acc):
    while not q.empty():
        acc.append(q.get_nowait())
    return acc


async def test_short_loss_counts_gap_as_training_time(er):
    """Die Trennungsdauer wird der Trainingszeit gutgeschrieben (das Band lief ja)."""
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    e = er.engine
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    t_lost = e._clock()
    el0 = e._elapsed
    await asyncio.sleep(0.2)                            # 6 s Simulationszeit
    er.sim.allow_reconnect = True
    await er.until(S.running, timeout=10)
    gap = (e._clock() - t_lost) * er.engine.time_scale
    assert e._elapsed - el0 >= 0.8 * min(gap, 6.0)
    assert e._step_elapsed >= 0.8 * min(gap, 6.0)                 # auch der Schrittfortschritt läuft weiter


# --------------------------------------------------------------------------- Engine: lange Trennung
async def test_long_loss_listen_only_no_commands_then_take_control(er):
    await er.go(workout(seg("a", dur=600, v0=4, i0=1.0)))
    await er.settled(4.0)
    e = er.engine
    await long_disconnect(er)
    await er.until(S.listen_only, timeout=10)
    snap = e.snapshot()
    assert snap["state"] == "listen_only" and snap["listen_reason"] == "reconnect_long"
    assert snap["reconnect"]["disconnected_s"] > snap["reconnect"]["window_s"]
    assert snap["takeover"]["speed"]["kmh"] == 4.0 and snap["takeover"]["incline_pct"] == 1.0
    assert snap["can_take_control"] is True
    al = [a for a in snap["alarms"] if a["kind"] == "listen_only" and a["active"]]
    assert al and al[0]["level"] == "critical" and "nur beobachtet" in al[0]["message"]
    n = len(er.sim.ftms_writes)
    step_el, el, ns = e._step_elapsed, e._elapsed, len(e.recorder.samples)
    dist = e._distance
    await asyncio.sleep(0.5)
    assert control_writes(er.sim, n) == [] and STOP not in er.sim.ftms_writes[n:]   # keine 0x02/0x03/0x07/0x08
    assert er.sim.running
    assert e._step_elapsed == step_el                   # Fortschritt eingefroren
    assert e._elapsed > el and len(e.recorder.samples) > ns and e._distance > dist
    lap_before = e.recorder.open_lap
    assert lap_before is not None and lap_before.label != "Konsole"   # keine Extra-Runde (Entscheidung 05.12.2026)
    # Übernehmen
    await e.take_control()
    assert e.state == S.running
    await wait_until(lambda: P.speed_payload(4.0) in er.sim.ftms_writes[n:]
                     and P.incline_payload(1.0) in er.sim.ftms_writes[n:], what="Sollwerte gesendet")
    assert P.start_payload() not in er.sim.ftms_writes[n:]
    assert e.recorder.open_lap is lap_before                # dieselbe Runde läuft weiter
    assert not any(a["active"] for a in e.snapshot()["alarms"] if a["kind"] == "listen_only")
    await wait_until(lambda: e._step_elapsed > step_el, what="Schritt läuft weiter")
    assert e._step_elapsed - step_el < e._elapsed - el  # der Konsolenabschnitt zählte nicht zum Schritt
    assert await e.stop() is True
    assert e.state == S.paused                          # STOP / Pause statt Abbruch
    await wait_until(lambda: e.snapshot()["can_finish"], what="Band steht")
    assert await e.finish() is True
    sm = er.history_summary()
    assert "Konsole" not in [lap["label"] for lap in sm["laps"]]
    er.assert_whitelist()


async def test_listen_only_policy_applies_to_short_loss_too(tmp_path):
    er = ERig(tmp_path, tm_cfg={"on_reconnect": "listen_only"})
    try:
        await er.go(workout(seg("a", dur=60, v0=4)))
        await er.settled(4.0)
        er.sim.inject_disconnect()
        await er.until(S.listen_only, timeout=10)
        assert er.engine.snapshot()["reconnect"]["policy"] == "listen_only"
    finally:
        await er.close()


async def test_distance_step_stays_frozen_in_listen_only(er):
    await er.go(workout(seg("a", dist=2000, v0=6)))
    await er.settled(6.0)
    e = er.engine
    await long_disconnect(er)
    await er.until(S.listen_only, timeout=10)
    p0 = e._progress(e._step())
    await asyncio.sleep(0.6)
    assert abs(e._progress(e._step()) - p0) < 1e-6 and e._distance > 0


async def test_listen_only_belt_runs_out_goes_paused(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    await long_disconnect(er)
    await er.until(S.listen_only, timeout=10)
    er.sim.state, er.sim.speed_set = "QSWaitForStartRC", 0.0        # Läufer abgestiegen / Konsole STOP
    await er.until(S.paused, timeout=8)
    assert any("ausgelaufen" in h for h in er.engine.snapshot()["hints"])
    assert not any(a["active"] for a in er.engine.snapshot()["alarms"] if a["kind"] == "listen_only")
    assert er.engine.recorder.open_lap is not None and er.engine.recorder.open_lap.label != "Konsole"


async def test_take_control_with_standing_belt_pauses(er):
    from myrun_training.engine import EngineError
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    await long_disconnect(er)
    await er.until(S.listen_only, timeout=10)
    er.sim.state, er.sim.speed_set, er.sim.meas_speed = "QSWaitForStartRC", 0.0, 0.0
    try:
        await er.engine.take_control()
    except EngineError as ex:
        assert "steht" in str(ex)
    assert er.engine.state == S.paused


async def test_take_control_wrong_state(er):
    from myrun_training.engine import EngineError
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    with pytest.raises(EngineError):
        await er.engine.take_control()
    assert await er.engine.stop() is True


async def test_stop_and_pause_from_listen_only(tmp_path):
    for how in ("stop", "pause"):
        er = ERig(tmp_path / how)
        try:
            await er.go(workout(seg("a", dur=600, v0=4)))
            await er.settled(4.0)
            await long_disconnect(er)
            await er.until(S.listen_only, timeout=10)
            n = len(er.sim.ftms_writes)
            if how == "stop":
                assert await er.engine.stop() is True
                assert er.engine.state == S.paused          # STOP = Pause, kein Abbruch
            else:
                await er.engine.pause()
                assert er.engine.state == S.paused
            assert STOP in er.sim.ftms_writes[n:]
            assert control_writes(er.sim, n) == []
        finally:
            await er.close()


async def test_loss_in_listen_only_returns_to_connection_lost(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    await long_disconnect(er)
    await er.until(S.listen_only, timeout=10)
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, S.listen_only, timeout=5)
    await wait_until(lambda: er.engine.state in (S.connection_lost, S.listen_only), what="Zustand")
    await asyncio.sleep(0.5)
    assert er.engine.state == S.listen_only             # nach der Wiederverbindung wieder nur beobachten


# --------------------------------------------------------------------------- Engine: Sonderfälle
async def test_stop_requested_during_loss_is_sent_after_reconnect(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    assert await er.engine.stop() is False              # nicht bestätigt (keine Verbindung), STOP wird gemerkt
    assert er.engine.state == S.connection_lost         # Verbindungsverlust-Logik unverändert
    n = len(er.sim.ftms_writes)
    er.sim.allow_reconnect = True
    await wait_until(lambda: STOP in er.sim.ftms_writes[n:], timeout=8, what="STOP nach Wiederverbindung")
    await wait_until(lambda: not er.sim.running, what="Band steht")
    assert control_writes(er.sim, n) == []
    await er.until(S.paused, timeout=8)                 # nach der Wiederverbindung: Pause (gemerkter STOP gesendet)
    assert not any(a["kind"] == "stop_unconfirmed" and a["active"] for a in er.engine.snapshot()["alarms"])


async def test_belt_stopped_during_loss_goes_paused(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    er.sim.state, er.sim.speed_set = "QSWaitForStartRC", 0.0     # Band stoppte von selbst (Läufererkennung)
    er.sim.meas_speed = 0.0
    er.sim.allow_reconnect = True
    await er.until(S.paused, timeout=10)
    assert er.sim.ftms_writes.count(P.start_payload()) == 1       # nur der erste START
    await er.engine.stop()


async def test_fault_after_reconnect_aborts(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    er.sim.inject_hardware_fault()
    er.sim.allow_reconnect = True
    await er.until(S.aborted, S.finished, timeout=10)
    assert er.engine.state == S.aborted and "Hardwarefehler" in er.history_summary()["reason"]
    assert er.sim.ftms_writes[-1] == STOP


# --------------------------------------------------------------------------- status_stale
@pytest.fixture
def fast_text_timeout(monkeypatch):
    monkeypatch.setattr(T, "TEXT_TIMEOUT_S", 0.4)


async def test_status_stale_goes_listen_only_no_commands_then_take_control(tmp_path, fast_text_timeout):
    from myrun_training.engine import EngineError
    er = ERig(tmp_path, tm_cfg={"stale_auto_resume_s": 0})       # Knopf-Pfad: automatisches Fortsetzen aus
    try:
        await _stale_button_flow(er, EngineError)
    finally:
        await er.close()


async def _stale_button_flow(er, EngineError):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    e = er.engine
    er.sim.inject_text_silence(True)
    await er.until(S.listen_only, timeout=8)
    n = len(er.sim.ftms_writes)
    snap = e.snapshot()
    assert snap["listen_reason"] == "status_stale" and snap["can_take_control"] is False
    assert any(a["kind"] == "status_stale" and a["active"] for a in snap["alarms"])
    assert "antwortet nicht auf Statusabfragen" in [a for a in snap["alarms"] if a["kind"] == "listen_only"][0]["message"]
    assert STOP not in er.sim.ftms_writes                # kein Watchdog-STOP
    step_el = e._step_elapsed
    await asyncio.sleep(0.4)
    assert control_writes(er.sim, n) == [] and STOP not in er.sim.ftms_writes[n:]
    assert e._step_elapsed == step_el
    with pytest.raises(EngineError):                     # kein frischer Status: Übernehmen nicht möglich
        await e.take_control()
    assert e.state == S.listen_only
    er.sim.inject_text_silence(False)
    await wait_until(lambda: e.snapshot()["can_take_control"], timeout=10, what="status_ok")
    assert e.state == S.listen_only                      # hebt den Zustand nicht automatisch auf
    await e.take_control()
    assert e.state == S.running
    assert await e.stop() is True
    er.assert_whitelist()


async def _into_stale_listen_only(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    er.sim.inject_text_silence(True)
    await er.until(S.listen_only, timeout=8)
    assert er.engine.snapshot()["listen_reason"] == "status_stale"


async def test_stale_auto_resume_within_window(tmp_path, fast_text_timeout):
    er = ERig(tmp_path, tm_cfg={"stale_auto_resume_s": 60})      # 60 s Trainingszeit = 2 s Echtzeit
    try:
        await _into_stale_listen_only(er)
        n = len(er.sim.ftms_writes)
        er.sim.inject_text_silence(False)
        await er.until(S.running, timeout=10)
        await wait_until(lambda: control_writes(er.sim, n), what="Soll-Werte gesendet")
        await wait_until(lambda: any("automatisch übernommen" in h for h in er.engine.snapshot()["hints"]),
                         what="Hinweis")
        snap = er.engine.snapshot()
        assert not any(a["kind"] == "listen_only" and a["active"] for a in snap["alarms"])
        assert STOP not in er.sim.ftms_writes
        assert await er.engine.stop() is True
        er.assert_whitelist()
    finally:
        await er.close()


async def test_stale_no_auto_resume_after_window(tmp_path, fast_text_timeout):
    er = ERig(tmp_path, tm_cfg={"stale_auto_resume_s": 6})       # 6 s Trainingszeit = 0,2 s Echtzeit
    try:
        await _into_stale_listen_only(er)
        await asyncio.sleep(0.8)                                  # deutlich länger als die Frist
        n = len(er.sim.ftms_writes)
        er.sim.inject_text_silence(False)
        await wait_until(lambda: er.engine.snapshot()["can_take_control"], timeout=10, what="status_ok")
        await asyncio.sleep(0.5)
        assert er.engine.state == S.listen_only and control_writes(er.sim, n) == []
        await er.engine.take_control()
        assert er.engine.state == S.running
        assert await er.engine.stop() is True
    finally:
        await er.close()


async def test_stale_auto_resume_off_keeps_old_behaviour(tmp_path, fast_text_timeout):
    er = ERig(tmp_path, tm_cfg={"stale_auto_resume_s": 0})
    try:
        await _into_stale_listen_only(er)
        er.sim.inject_text_silence(False)
        await wait_until(lambda: er.engine.snapshot()["can_take_control"], timeout=10, what="status_ok")
        await asyncio.sleep(0.5)
        assert er.engine.state == S.listen_only
        assert await er.engine.stop() is True
    finally:
        await er.close()


async def test_stale_auto_resume_belt_stopped_pauses(tmp_path, fast_text_timeout):
    er = ERig(tmp_path, tm_cfg={"stale_auto_resume_s": 60})
    try:
        await _into_stale_listen_only(er)
        er.sim.state, er.sim.speed_set, er.sim.meas_speed = "QSWaitForStartRC", 0.0, 0.0   # Band steht
        er.sim.inject_text_silence(False)
        await er.until(S.paused, timeout=10)
        assert er.engine.state == S.paused
    finally:
        await er.close()


def test_stale_threshold_default_15s_and_3x_interval():
    r = Rig()
    try:
        assert r.tm.config.status_stale_s == 15.0
        assert r.tm.status_stale_after_s == pytest.approx(15.0 / r.tm.time_scale)    # 3 x 2 s = 6 s < 15 s
        r2 = Rig()
        r2.cfg.status_interval_s = 10.0
        assert r2.tm.status_stale_after_s == pytest.approx(30.0 / r2.tm.time_scale)  # 3 x 10 s > 15 s
        r3 = Rig(tm_cfg={"status_stale_s": 6.0})
        assert r3.tm.status_stale_after_s == pytest.approx(6.0 / r3.tm.time_scale)
    finally:
        pass


async def test_stop_works_with_silent_text_channel_in_listen_only(er, fast_text_timeout):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    er.sim.inject_text_silence(True)
    await er.until(S.listen_only, timeout=8)
    assert await er.engine.stop() is True                # FTMS-STOP unabhängig vom Textkanal
    assert STOP in er.sim.ftms_writes and er.engine.state == S.paused


# --------------------------------------------------------------------------- Konfiguration
def test_config_validation_messages():
    def bad(**kw):
        c = Config(treadmill=TreadmillConfig(**kw))
        with pytest.raises(ConfigError) as ei:
            validate(c)
        return str(ei.value)
    assert "on_reconnect" in bad(on_reconnect="egal")
    assert "resume_window_s" in bad(resume_window_s=0.5)
    assert "resume_window_s" in bad(resume_window_s=31)
    assert "on_service_start_running" in bad(on_service_start_running="x")
    assert "on_status_stale" in bad(on_status_stale="x")
    assert "status_stale_s" in bad(status_stale_s=5)
    assert "status_stale_s" in bad(status_stale_s=61)
    assert "stale_auto_resume_s" in bad(stale_auto_resume_s=-1)
    assert "stale_auto_resume_s" in bad(stale_auto_resume_s=61)
    validate(Config(treadmill=TreadmillConfig(status_stale_s=6, stale_auto_resume_s=0)))
    validate(Config(treadmill=TreadmillConfig(status_stale_s=60, stale_auto_resume_s=60)))
    assert TreadmillConfig().status_stale_s == 15.0 and TreadmillConfig().stale_auto_resume_s == 15.0
    validate(Config(treadmill=TreadmillConfig(on_reconnect="stop", resume_window_s=30,
                                              on_service_start_running="stop", on_status_stale="stop")))
    assert TreadmillConfig().on_reconnect == "resume_if_short" and TreadmillConfig().resume_window_s == 10


# --------------------------------------------------------------------------- Web-API
@pytest.fixture
def client(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=30.0)
    with TestClient(app) as c:
        c.app_state = app.state.app_state
        yield c


def test_api_take_control_validation(client):
    assert client.post("/api/training/take_control", json={"confirm": True}).status_code == 409   # kein Training
    start_running(client)
    assert client.post("/api/training/take_control", json={}).status_code == 400
    assert client.post("/api/training/take_control", json={"confirm": "ja"}).status_code == 400
    assert client.post("/api/training/take_control", json={"confirm": True}).status_code == 409   # falscher Zustand
    client.post("/api/stop")


def test_api_long_disconnect_listen_only_take_control_flow(client):
    start_running(client, workout=wk("lang", dur=600, v=2.0))
    sim = client.app_state.sim_device
    assert client.post("/api/sim/disconnect", json={"seconds": 24}).status_code == 200
    wait(lambda: training(client)["state"] == "listen_only", timeout=15, what="listen_only")
    snap = training(client)
    assert snap["takeover"]["speed"]["kmh"] == 2.0 and snap["listen_reason"] == "reconnect_long"
    n = len(sim.ftms_writes)
    import time
    time.sleep(0.4)
    assert control_writes(sim, n) == []
    r = client.post("/api/training/take_control", json={"confirm": True})
    assert r.status_code == 200 and r.json()["state"] == "running"
    assert client.post("/api/stop").json()["stop_confirmed"] is True


def test_api_stop_during_disconnect_is_sent_after_reconnect(client):
    start_running(client, workout=wk("lang", dur=600, v=2.0))
    sim = client.app_state.sim_device
    client.post("/api/sim/disconnect", json={"seconds": 15})
    wait(lambda: training(client)["state"] == "connection_lost", what="connection_lost")
    assert client.post("/api/stop").json()["stop_confirmed"] is False
    n = len(sim.ftms_writes)
    wait(lambda: STOP in sim.ftms_writes[n:], timeout=15, what="STOP nach Wiederverbindung")
    wait(lambda: training(client)["state"] == "paused", what="Pause nach Wiederverbindung")   # statt Abbruch
    wait(lambda: not sim.running, what="Band steht")
    for w in sim.ftms_writes:
        P.check_ftms_payload(w)


# --------------------------------------------------------------------------- Kommandozeile
async def test_cli_take_control_command(er):
    from myrun_training.cli import _take_control_command

    class Reader:
        q = asyncio.Queue()

    class Sess:
        interrupted = asyncio.Event()

    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    await _take_control_command(er.engine, Reader, Sess)            # falscher Zustand: nur Hinweis
    assert er.engine.state == S.running
    await long_disconnect(er)
    await er.until(S.listen_only, timeout=10)
    Reader.q.put_nowait("nein")
    await _take_control_command(er.engine, Reader, Sess)            # nicht bestätigt
    assert er.engine.state == S.listen_only
    Reader.q.put_nowait("ja")
    await _take_control_command(er.engine, Reader, Sess)
    assert er.engine.state == S.running
    assert await er.engine.stop() is True
