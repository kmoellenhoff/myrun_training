# SPDX-License-Identifier: EUPL-1.2
"""Verbindung zum Laufband nur beim Training (Entscheidung des Nutzers, 03.12.2026), alles mit dem Simulator.

Standard `connect_on_start = false`: Der Dienst verbindet weder beim Start noch beim Laden, sondern erst beim Druck auf
„Start“; ca. `idle_disconnect_s` nach Trainingsende wird getrennt. Zeiten werden über `AppState.idle_disconnect_s`
verkürzt, nie wirklich 30 s gewartet."""

import time

import pytest
from fastapi.testclient import TestClient

from myrun_training.ble import protocol as P
from myrun_training.config import Config, ConfigError, LimitsConfig, PathsConfig, TreadmillConfig, validate
from myrun_training.web.app import create_app

TIME_SCALE = 30.0
USER = {"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}}


def seg(label, dur, v=2.0, i=0.0):
    return {"label": label, "duration_s": dur, "speed_mode": "absolute", "speed_kmh_start": v,
            "speed_kmh_end": v, "incline_pct_start": i, "incline_pct_end": i}


def wk(wid="kurz", dur=600):
    return {"id": wid, "name": "Kurz", "blocks": [seg("A", dur), seg("B", dur)]}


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


def load(c, workout=None):
    assert c.post("/api/users", json=USER).status_code in (201, 409)
    w = workout or wk()
    assert c.post("/api/workouts", json=w).status_code in (201, 409)
    r = c.post("/api/training/load", json={"user": USER["id"], "workout": w["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["prepare"]["ready"] is True
    return r.json()


@pytest.fixture
def make(tmp_path):
    """App mit Standardkonfiguration (connect_on_start = false); `idle_disconnect_s` kurz."""
    opened = []

    def _make(idle_s=0.3, sim_running=False, **tm):
        app = create_app(cfg(tmp_path, **tm), sim=True, time_scale=TIME_SCALE, sim_running=sim_running)
        app.state.app_state.idle_disconnect_s = idle_s
        c = TestClient(app)
        c.__enter__()
        c.app_state = app.state.app_state
        opened.append(c)
        return c

    yield _make
    for c in opened:
        c.__exit__(None, None, None)


# --------------------------------------------------------------------------- Konfiguration
def test_config_defaults_and_validation():
    t = TreadmillConfig()
    assert t.connect_on_start is False and t.idle_disconnect_s == 30
    for bad in (0, 4, 601):
        c = Config()
        c.treadmill.idle_disconnect_s = bad
        with pytest.raises(ConfigError):
            validate(c)


# --------------------------------------------------------------------------- Dienststart und Laden
def test_service_start_does_not_connect_even_with_running_band(make):
    c = make(sim_running=True)
    time.sleep(0.4)
    st = c.app_state
    assert not st.tm.connected and st._safe_task is None
    assert st.sim_device.text_commands == [] and st.sim_device.ftms_writes == []
    d = c.get("/api/training").json()
    assert d["connected"] is False and d["band_connect"] == "on_start"
    assert d.get("alarms", []) == []
    assert c.get("/api/treadmill").json()["connected"] is False


def test_connect_on_start_true_keeps_old_behaviour(make):
    c = make(connect_on_start=True)
    st = c.app_state
    wait(lambda: st.safe_start_done, what="Prüfung beendet")
    assert st.tm.connected
    assert c.get("/api/training").json()["band_connect"] == "always"
    # altes Verhalten: Laden bereitet das Band vor, kein Trennen nach Trainingsende
    load(c)
    assert st.engine.band_prepared
    st.arm_idle_disconnect(st.engine)
    assert st._idle_task is None


def test_load_does_not_connect(make):
    c = make()
    r = load(c)
    st = c.app_state
    assert r["snapshot"]["state"] == "ready" and r["snapshot"]["connected"] is False
    assert not st.tm.connected and st.sim_device.ftms_writes == [] and st.sim_device.text_commands == []


# --------------------------------------------------------------------------- Start
def test_start_connects_prepares_and_starts(make):
    c = make()
    st = c.app_state
    load(c)
    r = c.post("/api/training/start", json={"confirm": True})
    assert r.status_code == 200, r.text
    assert st.tm.connected and st.engine.band_prepared
    wait(lambda: training(c)["state"] == "running", what="running")
    assert P.start_payload() in st.sim_device.ftms_writes
    assert "@FWVER#" in st.sim_device.text_commands          # Vorbereitung wie früher beim Laden
    assert st.engine.prepare_report is not None and st.engine.prepare_report.ready
    assert c.get("/api/training").json()["connected"] is True


def test_start_connection_failure_is_503_and_nothing_started(make):
    c = make()
    st = c.app_state
    load(c)
    st.sim_device.allow_reconnect = False
    st.sim_device._unreachable = True
    r = c.post("/api/training/start", json={"confirm": True})
    assert r.status_code == 503
    assert "Verbindung zum Laufband fehlgeschlagen" in r.json()["detail"] and "nichts gestartet" in r.json()["detail"]
    assert training(c)["state"] == "ready"
    assert not st.tm.connected
    assert P.start_payload() not in st.sim_device.ftms_writes
    # später erneut: Band erreichbar -> Start klappt
    st.sim_device._unreachable = False
    st.sim_device.allow_reconnect = True
    r = c.post("/api/training/start", json={"confirm": True})
    assert r.status_code == 200, r.text
    wait(lambda: training(c)["state"] == "running", what="running")


def test_start_with_band_not_ready_is_409_and_disconnects(make):
    c = make(sim_running=True)
    st = c.app_state
    load(c)
    r = c.post("/api/training/start", json={"confirm": True})
    assert r.status_code == 409 and "nicht startbereit" in r.json()["detail"]
    assert training(c)["state"] == "ready" and not st.tm.connected
    assert P.start_payload() not in st.sim_device.ftms_writes
    assert P.stop_payload() not in st.sim_device.ftms_writes


# --------------------------------------------------------------------------- Trennen nach Trainingsende
def finish_short_training(c):
    load(c, wk(dur=20))
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(c)["state"] == "finished", timeout=20, what="Training fertig")


def test_disconnects_after_training_end(make):
    c = make(idle_s=0.4)
    st = c.app_state
    finish_short_training(c)
    wait(lambda: not st.tm.connected, what="getrennt")
    snap = c.get("/api/training").json()
    assert snap["state"] == "finished" and snap["connected"] is False
    assert not st.tm.connected


def test_no_disconnect_while_belt_runs_and_later_check(make):
    c = make(idle_s=0.3)
    st = c.app_state
    st._belt_standing = lambda: False           # Band läuft noch (z. B. Bedienung an der Konsole)
    finish_short_training(c)
    time.sleep(1.2)
    assert st.tm.connected                      # bleibt verbunden, es wird wiederholt geprüft
    stops = st.sim_device.ftms_writes.count(P.stop_payload())
    del st._belt_standing                       # Band steht wieder
    wait(lambda: not st.tm.connected, what="später getrennt")
    assert st.sim_device.ftms_writes.count(P.stop_payload()) == stops     # kein STOP beim automatischen Trennen


def test_no_disconnect_when_new_training_loaded(make):
    c = make(idle_s=1.0)
    st = c.app_state
    finish_short_training(c)
    load(c, wk("zweites", dur=600))             # neues Training im Fenster geladen (Band noch verbunden)
    assert st.tm.connected
    time.sleep(1.6)
    assert st.tm.connected
    assert training(c)["state"] == "ready"
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(c)["state"] == "running", what="running")


def test_no_disconnect_while_training_active(make):
    c = make(idle_s=0.2)
    st = c.app_state
    load(c)
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(c)["state"] == "running", what="running")
    c.portal.call(st.arm_idle_disconnect, st.engine)   # selbst ein (irrtümlicher) Aufruf trennt nie ein laufendes Training
    time.sleep(0.8)
    assert st.tm.connected and training(c)["state"] == "running"


def test_manual_connect_stays_until_disconnect(make):
    c = make(idle_s=0.2)
    st = c.app_state
    assert c.post("/api/treadmill/connect").status_code == 200
    time.sleep(0.8)
    assert st.tm.connected                      # kein Training beendet: bleibt verbunden
    assert c.post("/api/treadmill/disconnect").status_code == 200
    assert not st.tm.connected


# --------------------------------------------------------------------------- STOP ohne Verbindung
def test_stop_without_connection_connects_and_stops(make):
    c = make(idle_s=0.3, sim_running=True)
    st = c.app_state
    assert not st.tm.connected and st.sim_device.running
    r = c.post("/api/stop").json()
    assert r["stop_confirmed"] is True, r
    assert P.stop_payload() in st.sim_device.ftms_writes
    wait(lambda: not st.sim_device.running, what="Band gestoppt")
    wait(lambda: not st.tm.connected, what="danach wieder getrennt")


def test_stop_without_connection_fails_with_clear_message(make):
    c = make()
    st = c.app_state
    st.sim_device.allow_reconnect = False
    st.sim_device._unreachable = True
    r = c.post("/api/stop")
    assert r.status_code == 200 and r.json()["stop_confirmed"] is False
    assert "Not-Stopp-Schlüssel" in r.json()["message"]


def test_training_stop_route_connects_when_needed(make):
    c = make(idle_s=5)
    st = c.app_state
    load(c)
    assert not st.tm.connected
    r = c.post("/api/training/stop").json()
    assert r["stop_confirmed"] is True and P.stop_payload() in st.sim_device.ftms_writes


# --------------------------------------------------------------------------- keine automatische Wiederverbindung
def test_no_auto_reconnect_outside_training(make):
    c = make()
    st = c.app_state
    assert c.post("/api/treadmill/connect").status_code == 200
    assert c.post("/api/sim/disconnect", json={"seconds": 30}).status_code == 200     # 30 s Simulationszeit = 1 s real
    wait(lambda: not st.tm.connected, what="Verbindung weg")
    time.sleep(3.0)                              # danach dürfte eine Wiederverbindung längst gelingen
    assert st.sim_device.allow_reconnect
    assert not st.tm.connected
    assert st.tm._reconnect_task is None or st.tm._reconnect_task.done()


def test_training_connection_loss_still_reconnects(make):
    c = make()
    st = c.app_state
    load(c)
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(c)["state"] == "running", what="running")
    assert c.post("/api/sim/disconnect", json={"seconds": 3}).status_code == 200
    wait(lambda: not st.tm.connected, what="Verbindung weg")
    assert training(c)["state"] in ("connection_lost", "running", "listen_only")
    wait(lambda: st.tm.connected, timeout=15, what="Wiederverbindung während des Trainings")


# --------------------------------------------------------------------------- STOP während des Verbindens
def test_stop_during_start_connect_prevents_start(make):
    import asyncio
    c = make()
    st = c.app_state
    load(c)
    orig = st.tm.connect

    async def slow_connect():
        await asyncio.sleep(0.8)
        await orig()

    st.tm.connect = slow_connect
    import threading
    res = {}
    t = threading.Thread(target=lambda: res.update(r=c.post("/api/training/start", json={"confirm": True})))
    t.start()
    time.sleep(0.25)
    stop = c.post("/api/stop")
    t.join(15)
    assert stop.status_code == 200 and stop.json()["stop_confirmed"] is True
    assert res["r"].status_code == 409 and "STOP" in res["r"].json()["detail"]
    assert training(c)["state"] == "ready"
    assert P.start_payload() not in st.sim_device.ftms_writes
    assert P.stop_payload() in st.sim_device.ftms_writes


# --------------------------------------------------------------------------- Strecke ablaufen
def test_course_walk_connects_on_start(make):
    from test_course_walk import walk_body
    c = make()
    st = c.app_state
    assert c.post("/api/users", json=USER).status_code in (201, 409)
    r = c.post("/api/training/load_course", json=walk_body())
    assert r.status_code == 200, r.text
    assert r.json()["prepare"]["ready"] is True and not st.tm.connected
    r = c.post("/api/training/start", json={"confirm": True, "load_id": r.json()["snapshot"]["load_id"]})
    assert r.status_code == 200, r.text
    wait(lambda: training(c)["state"] == "running", what="running")
    assert st.tm.connected and st.sim_device.ftms_writes.count(P.start_payload()) == 1


def test_course_walk_start_with_belt_running_sends_no_start(make):
    from test_course_walk import walk_body
    c = make(sim_running=True)
    st = c.app_state
    assert c.post("/api/users", json=USER).status_code in (201, 409)
    r = c.post("/api/training/load_course", json=walk_body())
    assert r.status_code == 200, r.text
    r = c.post("/api/training/start", json={"confirm": True, "load_id": r.json()["snapshot"]["load_id"]})
    assert r.status_code == 200, r.text
    wait(lambda: training(c)["state"] == "running", what="running (Band lief schon)")
    assert P.start_payload() not in st.sim_device.ftms_writes
