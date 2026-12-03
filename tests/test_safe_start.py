# SPDX-License-Identifier: EUPL-1.2
"""Sicherer Zustand beim Dienststart und sd_notify (alles mit Simulator)."""

import os
import socket
import tempfile
import time

import pytest
from fastapi.testclient import TestClient

from myrun_training import sdnotify
from myrun_training.ble import protocol as P
from myrun_training.config import Config, LimitsConfig, PathsConfig, TreadmillConfig
from myrun_training.web.app import create_app

TIME_SCALE = 30.0


def cfg(tmp_path, **tm):
    tm.setdefault("connect_on_start", True)      # altes Verhalten (Standard seit 03.12.2026: false), hier getestet
    return Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig(),
                  treadmill=TreadmillConfig(status_interval_s=2.0, reconnect_timeout_s=1.0, connect_timeout_s=2,
                                            **tm))


def wait(cond, timeout=10.0, what="Bedingung"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.03)
    raise AssertionError(f"Zeitüberschreitung: {what}")


def alarms(c):
    return [a for a in c.get("/api/training").json().get("alarms", []) if a["active"]]


def test_running_band_is_stopped_with_alarm(tmp_path):
    """Richtlinie on_service_start_running = "stop" (altes Verhalten)."""
    app = create_app(cfg(tmp_path, on_service_start_running="stop"), sim=True, time_scale=TIME_SCALE, sim_running=True)
    with TestClient(app) as c:
        st = app.state.app_state
        assert st.sim_device.running
        wait(lambda: st.safe_start_done, what="Prüfung beendet")
        stop = P.stop_payload()
        assert stop in st.sim_device.ftms_writes
        assert P.start_payload() not in st.sim_device.ftms_writes
        wait(lambda: not st.sim_device.running, what="Band gestoppt")
        al = alarms(c)
        assert [a["kind"] for a in al] == ["restart_band_stopped"]
        assert "Band lief und wurde gestoppt" in al[0]["message"]
        assert al[0]["level"] == "info"             # ruhig: ohne Training kein lauter Alarm (Entscheidung 01.12.2026)
        # nur erlaubte Textbefehle
        assert set(st.sim_device.text_commands) <= {"@DISABLE_PACE#", "@SSIUNITS#", "@RJSK_EN 1#", "@LJSK_EN 1#",
                                                     "@FWVER#", "@RERRORLOG#", "@STATUS#"}


def test_idle_band_needs_no_stop_and_no_alarm(tmp_path):
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        st = app.state.app_state
        wait(lambda: st.safe_start_done, what="Prüfung beendet")
        assert P.stop_payload() not in st.sim_device.ftms_writes
        assert alarms(c) == []
        assert c.get("/api/treadmill").json()["connected"] is True


def test_no_connection_alarm_and_retries(tmp_path):
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE)
    st = app.state.app_state
    st.safe_start_retry_s = 0.1
    dev = st.sim_device
    dev.allow_reconnect = False
    dev._unreachable = True
    with TestClient(app) as c:
        wait(lambda: any(a["kind"] == "no_connection_on_start" for a in alarms(c)), what="Alarm")
        a = [x for x in alarms(c) if x["kind"] == "no_connection_on_start"][0]
        assert a["level"] == "info" and "noch nicht verbunden" in a["message"] and "calm_message" not in a
        assert "ALARM" not in a["message"] and "physisch" not in a["message"]
        assert not st.safe_start_done
        dev._unreachable = False
        dev.allow_reconnect = True
        wait(lambda: st.safe_start_done, what="spätere Verbindung")
        assert alarms(c) == []
        assert c.get("/api/treadmill").json()["connected"] is True


def test_connect_on_start_false(tmp_path):
    app = create_app(cfg(tmp_path, connect_on_start=False), sim=True, time_scale=TIME_SCALE, sim_running=True)
    with TestClient(app) as c:
        time.sleep(0.3)
        st = app.state.app_state
        assert not st.tm.connected and st._safe_task is None
        assert c.get("/api/training").json().get("alarms", []) == []


def test_alarm_in_websocket_snapshot(tmp_path):
    app = create_app(cfg(tmp_path, on_service_start_running="stop"), sim=True, time_scale=TIME_SCALE, sim_running=True)
    with TestClient(app) as c:
        wait(lambda: app.state.app_state.safe_start_done)
        with c.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
        assert msg["type"] == "snapshot"
        assert any(a["kind"] == "restart_band_stopped" for a in msg["data"]["alarms"])


# ---------------------------------------------------------------- Dienststart: nur beobachten
def test_running_band_is_only_observed_no_stop(tmp_path):
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE, sim_running=True)
    with TestClient(app) as c:
        st = app.state.app_state
        dev = st.sim_device
        wait(lambda: st.safe_start_done, what="Prüfung beendet")
        time.sleep(0.3)
        assert dev.running
        assert P.stop_payload() not in dev.ftms_writes                 # kein STOP
        assert not any(w[0] in (P.OP_START, P.OP_SET_SPEED, P.OP_SET_INCLINE) for w in dev.ftms_writes)
        al = alarms(c)
        assert [a["kind"] for a in al] == ["service_observe"] and al[0]["level"] == "info"
        # Band läuft ohne Training (evtl. Konsole): ruhig, kein Alarm; STOP bleibt verfügbar
        assert "Bedienung an der Konsole" in al[0]["message"] and "die App beobachtet nur" in al[0]["message"]
        snap = c.get("/api/training").json()
        assert snap["service_observe"]["reason"] == "service_start"
        # Training laden solange das Band läuft: 409
        c.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "5:30"}})
        seg = {"type": "segment", "label": "A", "duration_s": 600, "speed_mode": "absolute",
               "speed_kmh_start": 2.0, "speed_kmh_end": 2.0, "incline_pct_start": 0, "incline_pct_end": 0}
        assert c.post("/api/workouts", json={"id": "kurz", "name": "Kurz", "blocks": [seg]}).status_code == 201
        wk = "kurz"
        r = c.post("/api/training/load", json={"user": "anna", "workout": wk})
        assert r.status_code == 409 and "läuft" in r.json()["detail"]
        # STOP über /api/stop wirkt
        assert c.post("/api/stop").json()["stop_confirmed"] is True
        assert P.stop_payload() in dev.ftms_writes
        wait(lambda: not dev.running and dev.meas_speed < 0.1, what="Band steht")
        wait(lambda: alarms(c) == [], what="Alarm weg, sobald das Band steht")
        assert c.get("/api/training").json()["service_observe"] is None
        assert c.post("/api/training/load", json={"user": "anna", "workout": wk}).status_code == 200
        for w in dev.ftms_writes:
            P.check_ftms_payload(w)


def test_band_runs_out_clears_observe_alarm(tmp_path):
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE, sim_running=True)
    with TestClient(app) as c:
        st = app.state.app_state
        wait(lambda: st.safe_start_done and alarms(c), what="Alarm")
        st.sim_device.state = "QSWaitForStartRC"                     # Konsole hat gestoppt
        st.sim_device.speed_set = 0.0
        wait(lambda: alarms(c) == [], what="Alarm weg")
        assert P.stop_payload() not in st.sim_device.ftms_writes


def test_unreadable_state_observes_without_stop(tmp_path):
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE, sim_running=True)
    st = app.state.app_state
    st.safe_start_retry_s = 0.2
    st.sim_device.inject_text_silence(True)
    from myrun_training.ble import treadmill as T
    T.TEXT_TIMEOUT_S, old = 0.3, T.TEXT_TIMEOUT_S
    try:
        with TestClient(app) as c:
            wait(lambda: any(a["kind"] == "service_observe" for a in alarms(c)), timeout=15, what="Alarm")
            a = [x for x in alarms(c) if x["kind"] == "service_observe"][0]
            assert "unbekannt" in a["message"] and a["level"] == "info"
            assert "Vor dem Training Band prüfen" in a["message"]
            assert c.get("/api/training").json()["service_observe"]["reason"] == "state_unknown"
            assert P.stop_payload() not in st.sim_device.ftms_writes
            st.sim_device.inject_text_silence(False)                 # Status wieder lesbar
            wait(lambda: st.safe_start_done, timeout=15, what="Prüfung")
            assert P.stop_payload() not in st.sim_device.ftms_writes
            assert st.service_observe is not None and st.service_observe["reason"] == "service_start"
    finally:
        T.TEXT_TIMEOUT_S = old


def test_unreadable_state_policy_stop_sends_stop(tmp_path):
    app = create_app(cfg(tmp_path, on_service_start_running="stop"), sim=True, time_scale=TIME_SCALE,
                     sim_running=True)
    st = app.state.app_state
    st.safe_start_retry_s = 0.2
    st.sim_device.inject_text_silence(True)
    from myrun_training.ble import treadmill as T
    T.TEXT_TIMEOUT_S, old = 0.3, T.TEXT_TIMEOUT_S
    try:
        with TestClient(app):
            wait(lambda: P.stop_payload() in st.sim_device.ftms_writes, timeout=15, what="vorsorglicher STOP")
    finally:
        T.TEXT_TIMEOUT_S = old


def test_sim_disconnect_endpoint_only_in_sim(tmp_path):
    app = create_app(cfg(tmp_path, connect_on_start=False), sim=False)
    with TestClient(app) as c:
        assert c.post("/api/sim/disconnect", json={"seconds": 3}).status_code in (404, 405)   # nicht registriert
    app = create_app(cfg(tmp_path, connect_on_start=False), sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        assert c.post("/api/sim/disconnect", json={}).status_code == 400
        assert c.post("/api/sim/disconnect", json={"seconds": 1}).status_code == 200


# ---------------------------------------------------------------- sd_notify
@pytest.mark.parametrize("abstract", [False, True])
def test_sd_notify(abstract):
    d = tempfile.mkdtemp(prefix="sdn")
    name = os.path.join(d, "notify.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as srv:
        srv.bind("\0" + "myrun_test_" + os.path.basename(d) if abstract else name)
        srv.settimeout(2.0)
        env = {"NOTIFY_SOCKET": ("@" + "myrun_test_" + os.path.basename(d)) if abstract else name}
        assert sdnotify.notify("READY=1", env) is True
        assert srv.recv(100) == b"READY=1"
        assert sdnotify.notify("WATCHDOG=1", env) is True
        assert srv.recv(100) == b"WATCHDOG=1"
    os.environ.pop("NOTIFY_SOCKET", None)


def test_sd_notify_without_socket():
    assert sdnotify.notify("READY=1", {}) is False
    assert sdnotify.notify("READY=1", {"NOTIFY_SOCKET": "relativ"}) is False
    assert sdnotify.notify("READY=1", {"NOTIFY_SOCKET": "/nicht/vorhanden/x.sock"}) is False


def test_watchdog_interval():
    assert sdnotify.watchdog_interval({}) == 10.0
    assert sdnotify.watchdog_interval({"WATCHDOG_USEC": "30000000"}) == 10.0
    assert sdnotify.watchdog_interval({"WATCHDOG_USEC": "3000000"}) == 1.0


def test_service_sends_ready_and_watchdog(tmp_path, monkeypatch):
    d = tempfile.mkdtemp(prefix="sdn")
    name = os.path.join(d, "n.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as srv:
        srv.bind(name)
        srv.settimeout(5.0)
        monkeypatch.setenv("NOTIFY_SOCKET", name)
        monkeypatch.setenv("WATCHDOG_USEC", "3000000")      # Intervall 1 s
        app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE)
        with TestClient(app):
            got = [srv.recv(100) for _ in range(2)]
        assert got[0] == b"READY=1" and got[1] == b"WATCHDOG=1"


def test_calm_alarm_becomes_loud_when_training_is_busy(tmp_path):
    """Dienst-Alarme mit ruhiger Darstellung werden mit aktivem Training wieder laut (Stufe critical, Originaltext)."""
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE)
    with TestClient(app):
        st = app.state.app_state
        wait(lambda: st.safe_start_done, what="Prüfung beendet")
        st._service_alarm("no_connection_on_start", "Originaltext", "critical", calm_message="ruhig")
        a = [x for x in st.snapshot()["alarms"] if x["kind"] == "no_connection_on_start"][0]
        assert (a["level"], a["message"]) == ("info", "ruhig")
        st.engine_busy = lambda: True
        a = [x for x in st.snapshot()["alarms"] if x["kind"] == "no_connection_on_start"][0]
        assert (a["level"], a["message"]) == ("critical", "Originaltext")
