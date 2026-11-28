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
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE, sim_running=True)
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
    app = create_app(cfg(tmp_path), sim=True, time_scale=TIME_SCALE, sim_running=True)
    with TestClient(app) as c:
        wait(lambda: app.state.app_state.safe_start_done)
        with c.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
        assert msg["type"] == "snapshot"
        assert any(a["kind"] == "restart_band_stopped" for a in msg["data"]["alarms"])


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
