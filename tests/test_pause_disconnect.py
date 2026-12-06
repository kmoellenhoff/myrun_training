# SPDX-License-Identifier: EUPL-1.2
"""Lange Pause trennt die Verbindung, sehr lange Pause beendet das Training (Entscheidung des Nutzers, 06.12.2026).

Alles mit dem Simulator; die Zeiten werden über `AppState.pause_disconnect_s` / `pause_auto_finish_s` verkürzt."""

import time

import pytest
from fastapi.testclient import TestClient

from myrun_training.ble import protocol as P
from myrun_training.config import Config, ConfigError, LimitsConfig, PathsConfig, TreadmillConfig, validate
from myrun_training.web.app import create_app

TIME_SCALE = 30.0
USER = {"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}}
AUTO_REASON = "automatisch nach langer Pause beendet"


def seg(label, dur, v=2.0, i=0.0):
    return {"label": label, "duration_s": dur, "speed_mode": "absolute", "speed_kmh_start": v,
            "speed_kmh_end": v, "incline_pct_start": i, "incline_pct_end": i}


def wk(wid="lang", dur=3000):
    return {"id": wid, "name": "Lang", "blocks": [seg("A", dur), seg("B", dur)]}


def cfg(tmp_path, **tm):
    return Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig(max_speed_kmh=3.0),
                  treadmill=TreadmillConfig(status_interval_s=2.0, reconnect_timeout_s=1.0, connect_timeout_s=2, **tm))


def wait(cond, timeout=10.0, what="Bedingung"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.03)
    raise AssertionError(f"Zeitüberschreitung: {what}")


def training(c):
    return c.get("/api/training").json()


@pytest.fixture
def make(tmp_path):
    opened = []

    def _make(disc=0.6, fin=0.0, **tm):
        app = create_app(cfg(tmp_path, **tm), sim=True, time_scale=TIME_SCALE)
        st = app.state.app_state
        st.idle_disconnect_s = 0.3
        st.pause_disconnect_s, st.pause_auto_finish_s, st.pause_recheck_s = disc, fin, 0.3
        c = TestClient(app)
        c.__enter__()
        c.app_state = st
        opened.append(c)
        return c

    yield _make
    for c in opened:
        c.__exit__(None, None, None)


def start_and_pause(c, workout=None):
    assert c.post("/api/users", json=USER).status_code in (201, 409)
    w = workout or wk()
    assert c.post("/api/workouts", json=w).status_code in (201, 409)
    r = c.post("/api/training/load", json={"user": USER["id"], "workout": w["id"]})
    assert r.status_code == 200, r.text
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(c)["state"] == "running", what="running")
    assert c.post("/api/training/pause").status_code == 200
    wait(lambda: training(c)["state"] == "paused", what="paused")


def record_events(st):
    kinds = []
    st.tm.add_listener(lambda ev: kinds.append(ev.kind))
    return kinds


# --------------------------------------------------------------------------- Konfiguration
def test_config_defaults_and_validation():
    t = TreadmillConfig()
    assert t.pause_disconnect_s == 600 and t.pause_auto_finish_s == 1800
    validate(Config())
    for bad in (1, 59, 3601):
        c = Config()
        c.treadmill.pause_disconnect_s = bad
        with pytest.raises(ConfigError):
            validate(c)
    for bad in (1, 299, 14401):
        c = Config()
        c.treadmill.pause_auto_finish_s = bad
        with pytest.raises(ConfigError):
            validate(c)
    for ok in (0, 60, 3600):
        c = Config()
        c.treadmill.pause_disconnect_s, c.treadmill.pause_auto_finish_s = ok, 14400
        validate(c)
    for ok in (0, 300, 14400):
        c = Config()
        c.treadmill.pause_disconnect_s, c.treadmill.pause_auto_finish_s = 60, ok
        validate(c)
    c = Config()                                    # beide aktiv: Beenden muss nach dem Trennen kommen
    c.treadmill.pause_disconnect_s, c.treadmill.pause_auto_finish_s = 900, 900
    with pytest.raises(ConfigError):
        validate(c)
    c.treadmill.pause_disconnect_s = 0              # eines aus: keine Reihenfolge nötig
    validate(c)
    c.treadmill.pause_disconnect_s, c.treadmill.pause_auto_finish_s = 600, 0
    validate(c)


def test_missing_keys_in_old_config_use_defaults(tmp_path):
    from myrun_training.config import load_config
    f = tmp_path / "config.toml"
    f.write_text("[treadmill]\nconnect_on_start = false\nidle_disconnect_s = 30\n", encoding="utf-8")
    c = load_config(f)
    assert c.treadmill.pause_disconnect_s == 600 and c.treadmill.pause_auto_finish_s == 1800


# --------------------------------------------------------------------------- Laufband: Trennen
def test_disconnects_after_long_pause_without_connection_loss(make):
    c = make(disc=0.6)
    st = c.app_state
    kinds = record_events(st)
    start_and_pause(c)
    stops = st.sim_device.ftms_writes.count(P.stop_payload())
    assert training(c)["pause"]["disconnected"] is False and training(c)["pause"]["disconnect_in_s"] is not None
    wait(lambda: not st.tm.connected, what="getrennt")
    time.sleep(0.8)                                  # keine Wiederverbindung
    snap = training(c)
    assert not st.tm.connected and not st.tm.link_recovering
    assert snap["state"] == "paused" and snap["connected"] is False
    assert snap["pause"]["disconnected"] is True
    assert "connection_lost" not in kinds and "reconnected" not in kinds and "reconnect_failed" not in kinds
    assert st.sim_device.ftms_writes.count(P.stop_payload()) == stops          # Trennen ohne STOP
    alarms = [a for a in snap["alarms"] if a["active"]]
    assert not any(a["level"] == "critical" for a in alarms)
    info = [a for a in alarms if a["kind"] == "pause_disconnect"]
    assert len(info) == 1 and info[0]["level"] == "info"
    assert "getrennt" in info[0]["message"] and "„Fortsetzen“ verbindet neu" in info[0]["message"]
    assert not any(a["kind"] in ("connection_lost", "reconnect_failed") for a in alarms)


def test_countdown_hint_before_disconnect(make):
    c = make(disc=60.0)
    start_and_pause(c)
    snap = training(c)
    assert snap["pause"]["disconnect_in_s"] is not None and snap["pause"]["disconnect_in_s"] <= 60
    msg = [a for a in snap["alarms"] if a["kind"] == "pause_disconnect"][0]
    assert msg["level"] == "info" and "trennt in" in msg["message"]


def test_no_disconnect_while_belt_runs_then_later(make):
    c = make(disc=0.4)
    st = c.app_state
    st.pause_recheck_s = 0.3
    start_and_pause(c)
    st._belt_standing = lambda: False                # Band läuft (z. B. Konsole) bzw. Zustand unbekannt
    time.sleep(1.4)
    assert st.tm.connected and training(c)["state"] == "paused"
    del st._belt_standing
    wait(lambda: not st.tm.connected, what="später getrennt")


def test_no_disconnect_with_connect_on_start_true_but_auto_finish(make):
    c = make(disc=0.4, fin=1.2, connect_on_start=True)
    st = c.app_state
    wait(lambda: st.safe_start_done, what="Dienststart")
    start_and_pause(c)
    time.sleep(0.9)
    assert st.tm.connected and training(c)["state"] == "paused"
    wait(lambda: training(c)["state"] == "aborted", what="automatisch beendet")
    assert st.tm.connected                           # connect_on_start: bleibt verbunden


def test_counter_resets_on_resume(make):
    c = make(disc=1.6)
    st = c.app_state
    start_and_pause(c)
    time.sleep(0.9)
    assert c.post("/api/training/resume").status_code == 200
    assert training(c)["state"] == "running"
    assert c.post("/api/training/pause").status_code == 200
    wait(lambda: training(c)["state"] == "paused", what="paused")
    time.sleep(1.0)                                  # 1,9 s seit der ersten, nur ~1 s seit der zweiten Pause
    assert st.tm.connected
    wait(lambda: not st.tm.connected, what="nach der zweiten Pause getrennt")


# --------------------------------------------------------------------------- Laufband: Fortsetzen / STOP
def test_resume_reconnects_prepares_and_continues(make):
    c = make(disc=0.5)
    st = c.app_state
    start_and_pause(c)
    wait(lambda: not st.tm.connected, what="getrennt")
    fw = st.sim_device.text_commands.count("@FWVER#")
    starts = st.sim_device.ftms_writes.count(P.start_payload())
    r = c.post("/api/training/resume")
    assert r.status_code == 200, r.text
    wait(lambda: training(c)["state"] == "running", what="running")
    assert st.tm.connected and st.engine.link_released is False
    assert st.sim_device.text_commands.count("@FWVER#") == fw + 1               # Vorbereitung wie beim Start
    assert st.sim_device.ftms_writes.count(P.start_payload()) == starts + 1
    assert training(c).get("pause") is None


def test_resume_connect_failure_keeps_paused_with_message(make):
    c = make(disc=0.5)
    st = c.app_state
    start_and_pause(c)
    wait(lambda: not st.tm.connected, what="getrennt")
    starts = st.sim_device.ftms_writes.count(P.start_payload())
    st.sim_device.allow_reconnect = False
    st.sim_device._unreachable = True
    r = c.post("/api/training/resume")
    assert r.status_code == 503 and "bleibt pausiert" in r.json()["detail"]
    snap = training(c)
    assert snap["state"] == "paused" and not st.tm.connected
    assert st.sim_device.ftms_writes.count(P.start_payload()) == starts
    assert snap["pause"]["disconnected"] is True
    st.sim_device._unreachable = False
    st.sim_device.allow_reconnect = True
    assert c.post("/api/training/resume").status_code == 200
    wait(lambda: training(c)["state"] == "running", what="running")


def test_stop_in_disconnected_pause_connects_and_stops(make):
    c = make(disc=0.5)
    st = c.app_state
    start_and_pause(c)
    wait(lambda: not st.tm.connected, what="getrennt")
    stops = st.sim_device.ftms_writes.count(P.stop_payload())
    r = c.post("/api/stop").json()
    assert r["stop_confirmed"] is True, r
    assert st.sim_device.ftms_writes.count(P.stop_payload()) > stops     # frische Verbindung: Init, dann STOP
    assert training(c)["state"] == "paused"
    # die Pause dauert an: nach derselben Zeit wird wieder getrennt
    wait(lambda: not st.tm.connected, what="erneut getrennt")
    assert training(c)["state"] == "paused"


# --------------------------------------------------------------------------- Laufband: automatisch beenden
def test_auto_finish_saves_run_like_manual_finish(make):
    c = make(disc=0.5, fin=1.5)
    st = c.app_state
    start_and_pause(c)
    wait(lambda: not st.tm.connected, what="getrennt")
    wait(lambda: training(c)["state"] == "aborted", what="automatisch beendet")
    snap = training(c)
    assert snap["reason"] == AUTO_REASON and snap["outcome"] == "aborted" and snap["run_id"]
    assert not any(a["kind"] == "stop_unconfirmed" and a["active"] for a in snap["alarms"])
    assert not any(a["level"] == "critical" and a["active"] for a in snap["alarms"])
    runs = st.history.list(USER["id"])
    assert len(runs) == 1 and runs[0]["reason"] == AUTO_REASON and runs[0]["outcome"] == "aborted"
    assert not st.tm.connected                       # danach bleibt es getrennt (kein Verbinden nur zum Beenden)


def test_auto_finish_while_connected_sends_stop_and_disconnects_later(make):
    c = make(disc=0.0, fin=1.0)
    st = c.app_state
    start_and_pause(c)
    stops = st.sim_device.ftms_writes.count(P.stop_payload())
    wait(lambda: training(c)["state"] == "aborted", what="automatisch beendet")
    assert training(c)["reason"] == AUTO_REASON and st.engine._stop_confirmed is True
    assert st.sim_device.ftms_writes.count(P.stop_payload()) == stops + 1
    wait(lambda: not st.tm.connected, what="normales Trennen nach Trainingsende")
    assert len(st.history.list(USER["id"])) == 1


def test_auto_finish_not_while_belt_runs_then_later(make):
    c = make(disc=0.0, fin=0.8)
    st = c.app_state
    start_and_pause(c)
    st._belt_standing = lambda: False
    time.sleep(1.8)
    assert training(c)["state"] == "paused" and st.history.list(USER["id"]) == []
    del st._belt_standing
    wait(lambda: training(c)["state"] == "aborted", what="später beendet")


def test_manual_finish_in_disconnected_pause_raises_no_stop_alarm(make):
    c = make(disc=0.5)
    st = c.app_state
    start_and_pause(c)
    wait(lambda: not st.tm.connected, what="getrennt")
    r = c.post("/api/training/finish", json={"confirm": True})
    assert r.status_code == 200, r.text
    snap = training(c)
    assert snap["state"] == "aborted" and snap["reason"] == "vom Nutzer beendet"
    assert not any(a["kind"] == "stop_unconfirmed" and a["active"] for a in snap["alarms"])


def test_auto_finish_off_and_disconnect_off(make):
    c = make(disc=0.0, fin=0.0)
    st = c.app_state
    start_and_pause(c)
    time.sleep(1.0)
    assert st.tm.connected and training(c)["state"] == "paused" and training(c).get("pause") is None


# --------------------------------------------------------------------------- Rolle (Radtraining)
def bike_session(c):
    st = c.app_state
    assert c.post("/api/users", json={"id": "rider", "name": "Rider", "ref_paces": {"10k": "6:00"}, "ftp_w": 200}).status_code in (201, 409)
    bike = {"id": "bike", "name": "Bike", "sport": "bike",
            "blocks": [{"label": "ride", "duration_s": 3000, "speed_mode": "hold"}]}
    assert c.post("/api/workouts", json=bike).status_code in (201, 409)
    assert c.put("/api/trainer/known", json={"address": "SIM-BIKE-00-01", "name": "Simulator"}).status_code == 200
    r = c.post("/api/training/load", json={"user": "rider", "workout": "bike", "sport": "bike"})
    assert r.status_code == 200, r.text
    assert c.post("/api/training/connect", json={}).status_code == 200
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(c)["state"] == "running", what="running")
    assert c.post("/api/training/pause").status_code == 200
    wait(lambda: training(c)["state"] == "paused", what="paused")
    return st


def test_bike_disconnects_in_pause_resume_reconnects(make):
    c = make(disc=0.5)
    st = bike_session(c)
    wait(lambda: not st.trainer_service.status()["connected"], what="Rolle getrennt")
    time.sleep(0.8)
    snap = training(c)
    assert snap["state"] == "paused"                 # kein connection_lost
    assert snap["pause"]["disconnected"] is True
    info = [a for a in snap["alarms"] if a["kind"] == "pause_disconnect"]
    assert info and info[0]["level"] == "info" and "Rolle getrennt" in info[0]["message"]
    assert not any(a["level"] == "critical" and a["active"] for a in snap["alarms"])
    dev = st.trainer_service.sim_device
    connects = dev.connects
    r = c.post("/api/training/resume")
    assert r.status_code == 200, r.text
    wait(lambda: training(c)["state"] == "running", what="running")
    assert dev.connects == connects + 1 and st.trainer_service.status()["connected"]


def test_bike_resume_connect_failure_keeps_paused(make):
    c = make(disc=0.5)
    st = bike_session(c)
    wait(lambda: not st.trainer_service.status()["connected"], what="Rolle getrennt")
    st.trainer_service.sim_device.set_available(False)
    r = c.post("/api/training/resume")
    assert r.status_code == 503 and "bleibt pausiert" in r.json()["detail"]
    assert training(c)["state"] == "paused"
    st.trainer_service.sim_device.set_available(True)
    assert c.post("/api/training/resume").status_code == 200


def test_bike_auto_finish_saves_run(make):
    c = make(disc=0.5, fin=1.5)
    st = bike_session(c)
    wait(lambda: training(c)["state"] in ("aborted", "finished"), what="automatisch beendet")
    snap = training(c)
    assert snap["reason"] == AUTO_REASON and snap["run_id"]
    runs = st.history.list("rider")
    assert len(runs) == 1 and runs[0]["reason"] == AUTO_REASON
    assert not st.trainer_service.status()["connected"]
