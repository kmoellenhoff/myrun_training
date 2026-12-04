# SPDX-License-Identifier: EUPL-1.2
"""VORÜBERGEHEND (Entwicklung) – wird entfernt: Simulator-Schalter (API, Merker-Datei, Simulator-Läufe, Upload-Regeln)."""

import os
import stat
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from fitdata import START, synthetic_run
from test_garmin import env, linked, needs_fff        # noqa: F401 - Fixture env
from test_web import TIME_SCALE, USER, make_config, wait, wk

from myrun_training import cli
from myrun_training.engine.runner import TrainingEngine
from myrun_training.web import devsim
from myrun_training.web.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=TIME_SCALE)
    app.state.devsim_kill = lambda: app.state.__dict__.setdefault("killed", []).append(1)
    app.state.devsim_delay = 0.0
    with TestClient(app) as c:
        c.app = app
        c.app_state = app.state.app_state
        c.data = tmp_path / "data"
        yield c


def post(c, **body):
    return c.post("/api/dev/sim", json=body)


def killed(c):
    return c.app.state.__dict__.get("killed", [])


def test_get_status(client):
    assert client.get("/api/dev/sim").json() == {"sim": True, "forced_by_cli": False, "switchable": True, "reason": None,
                                                  "warning": None}


def test_post_requires_confirm_and_bool(client):
    assert post(client, enabled=False).status_code == 400
    assert post(client, enabled=False, confirm=False).status_code == 400
    assert post(client, enabled="ja", confirm=True).status_code == 400
    assert not (client.data / "dev-sim").exists() and killed(client) == []


def test_same_state_is_200_without_restart(client):
    r = post(client, enabled=True, confirm=True)
    assert r.status_code == 200 and r.json()["restarting"] is False
    assert killed(client) == [] and not getattr(client.app.state, "devsim_restart", False)


def test_switch_to_real_removes_marker_and_restarts(client):
    devsim.write_marker(client.data)
    r = post(client, enabled=False, confirm=True)
    assert r.status_code == 202 and r.json()["restarting"] is True
    assert not (client.data / "dev-sim").exists()
    assert client.app.state.devsim_restart is True
    assert killed(client) == [1]                    # Hintergrundaufgabe lief nach der Antwort


def test_switch_to_sim_writes_marker_mode_600(tmp_path):
    cfg = make_config(tmp_path)
    app = create_app(cfg, sim=False)
    app.state.devsim_kill = lambda: app.state.__dict__.setdefault("killed", []).append(1)
    app.state.devsim_delay = 0.0
    with TestClient(app) as c:
        assert c.get("/api/dev/sim").json()["sim"] is False
        r = c.post("/api/dev/sim", json={"enabled": True, "confirm": True})
        assert r.status_code == 202
    marker = tmp_path / "data" / "dev-sim"
    assert marker.exists() and stat.S_IMODE(os.stat(marker).st_mode) == 0o600
    assert not list((tmp_path / "data").glob("dev-sim.tmp"))
    assert devsim.marker_exists(cfg)


def test_forced_by_cli(client):
    client.app.state.devsim_forced = True
    d = client.get("/api/dev/sim").json()
    assert d["forced_by_cli"] is True and d["switchable"] is False and "--sim" in d["reason"]
    r = post(client, enabled=False, confirm=True)
    assert r.status_code == 409 and "--sim" in r.json()["detail"]
    assert post(client, enabled=True, confirm=True).status_code == 200
    assert killed(client) == []


def test_sim_training_does_not_block_switching_off(client):
    # Entscheidung des Nutzers 04.12.2026: Simulator abschalten geht immer; der Neustart beendet das Sim-Training.
    assert client.post("/api/users", json=USER).status_code == 201
    assert client.post("/api/workouts", json=wk("lang", dur=600)).status_code in (201, 409)
    assert client.post("/api/training/load", json={"user": "anna", "workout": "lang"}).status_code == 200
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: client.get("/api/training").json()["state"] in ("running", "warmup", "countdown", "starting"),
         what="aktiv")
    d = client.get("/api/dev/sim").json()
    assert d["switchable"] is True and d["reason"] is None and "Simulator-Training" in d["warning"]
    r = post(client, enabled=False, confirm=True)
    assert r.status_code == 202 and r.json() == {"restarting": True, "sim": False}
    assert not (client.data / "dev-sim").exists() and killed(client) == [1]
    client.post("/api/stop")


def test_real_hardware_training_blocks_switch(client):
    st = client.app_state
    st.sim = False                       # wie echtes Laufband/echte Rolle
    st.engine_busy = lambda: True
    d = client.get("/api/dev/sim").json()
    assert d["switchable"] is False and "echter Hardware" in d["reason"]
    r = post(client, enabled=True, confirm=True)
    assert r.status_code == 409 and "echter Hardware" in r.json()["detail"]
    assert not (client.data / "dev-sim").exists() and killed(client) == []


def test_observed_or_unknown_band_only_warns(client):
    st = client.app_state
    st.sim = False
    st.engine_busy = lambda: False
    st.band_observed_running = lambda: "Der Zustand des Bandes ist unbekannt: Band physisch prüfen, ggf. STOP"
    d = client.get("/api/dev/sim").json()
    assert d["switchable"] is True and d["reason"] is None and "unbekannt" in d["warning"]
    r = post(client, enabled=True, confirm=True)
    assert r.status_code == 202 and (client.data / "dev-sim").exists() and killed(client) == [1]


def test_cmd_serve_marker_starts_simulator(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    seen = {}
    monkeypatch.setattr("uvicorn.Server.run", lambda self, *a, **kw: seen.update(app=self.config.app))
    args = SimpleNamespace(sim=False, time_scale=None, host="127.0.0.1", port=1, allow_origin=None, sim_running=False)
    assert cli.cmd_serve(args, cfg) == cli.RC_OK
    assert seen["app"].state.app_state.sim is False and seen["app"].state.devsim_forced is False
    devsim.write_marker(tmp_path / "data")
    assert cli.cmd_serve(args, cfg) == cli.RC_OK
    assert seen["app"].state.app_state.sim is True and seen["app"].state.devsim_forced is False
    devsim.remove_marker(tmp_path / "data")
    args.sim = True
    cli.cmd_serve(args, cfg)
    assert seen["app"].state.app_state.sim is True and seen["app"].state.devsim_forced is True


def test_cmd_serve_exit_code_75_after_restart_request(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)

    def fake_run(self, *a, **kw):
        self.config.app.state.devsim_restart = True
    monkeypatch.setattr("uvicorn.Server.run", fake_run)
    args = SimpleNamespace(sim=True, time_scale=None, host="127.0.0.1", port=1, allow_origin=None, sim_running=False)
    assert cli.cmd_serve(args, cfg) == 75


# --------------------------------------------------------------------------- Simulator-Läufe kennzeichnen
def test_sim_run_marked_simulated_in_summary_and_list(client):
    assert client.post("/api/users", json=USER).status_code == 201
    assert client.post("/api/workouts", json=wk("s5", dur=3)).status_code in (201, 409)
    assert client.post("/api/training/load", json={"user": "anna", "workout": "s5"}).status_code == 200
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: client.get("/api/training").json()["state"] in ("finished", "aborted"), timeout=60, what="Ende")
    run = client.get("/api/training").json()["run_id"]
    assert client.get(f"/api/history/anna/{run}").json()["simulated"] is True
    assert client.get("/api/history/anna").json()[0]["simulated"] is True


def test_real_engine_does_not_mark():
    assert TrainingEngine.simulated is False


# --------------------------------------------------------------------------- Upload-Regeln
def mark_simulated(env):          # noqa: F811
    env.hist.update_summary("anna", env.run, {"simulated": True})


@needs_fff
def test_simulated_run_no_auto_upload_but_manual_ok(env):          # noqa: F811
    linked(env)
    u = env.users.get("anna")
    u.garmin.upload_enabled = True
    uploaded = []
    env.svc.on_uploaded = lambda uid, rid: uploaded.append((uid, rid))      # Strava-Haken (gemockt)
    mark_simulated(env)
    env.svc.on_run_saved(u, env.run)
    assert env.svc.wait(10)
    assert "upload" not in env.hist.get("anna", env.run) and uploaded == []
    # auch der direkte Auto-Pfad lädt nicht hoch
    env.svc.schedule_upload("anna", env.run, auto=True)
    assert env.svc.wait(10)
    up = env.hist.get("anna", env.run)["upload"]
    assert up["state"] == "skipped" and "Simulator" in up["message"] and uploaded == []
    # manuell funktioniert, Strava-Haken schließt sich an
    env.svc.schedule_upload("anna", env.run)
    assert env.svc.wait(30)
    assert env.hist.get("anna", env.run)["upload"]["state"] == "ok"
    assert uploaded == [("anna", env.run)]


@needs_fff
def test_real_run_still_auto_uploads(env):          # noqa: F811
    linked(env)
    u = env.users.get("anna")
    u.garmin.upload_enabled = True
    env.svc.on_run_saved(u, env.run)
    assert env.svc.wait(30)
    assert env.hist.get("anna", env.run)["upload"]["state"] == "ok"


def test_ui_wiring_static():
    from myrun_training.web.app import STATIC_DIR
    rd = lambda p: (STATIC_DIR / p).read_text(encoding="utf-8")
    assert "devsim_panel.js" in rd("pages/settings.js")
    assert "devSim:" in rd("api.js") and "devSimSet:" in rd("api.js") and "/api/dev/sim" in rd("api.js")
    assert "simuliert" in rd("pages/history.js") and "kein automatischer Upload" in rd("pages/history.js")
    assert "VORÜBERGEHEND" in rd("pages/devsim_panel.js")
    assert "api.info()" in rd("pages/devsim_panel.js")


# --------------------------------------------------------------------------- echter Ablauf im Unterprozess (ohne Mock)
def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _spawn(tmp_path, port):
    import shutil
    import subprocess
    import sys
    cfgfile = tmp_path / "config.toml"
    cfgfile.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    exe = shutil.which("myrun-training", path=os.path.dirname(sys.executable)) or shutil.which("myrun-training")
    return subprocess.Popen([exe, "--config", str(cfgfile), "serve", "--host", "127.0.0.1", "--port", str(port)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _api(port, method, path, body=None):
    import json
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read())


def _wait_up(port):
    def up():
        try:
            return _api(port, "GET", "/api/info")[0] == 200
        except OSError:
            return False
    wait(up, timeout=30, what="Dienst erreichbar")


def test_real_process_restart_exit_code_75(tmp_path):
    port = _free_port()
    marker = tmp_path / "data" / "dev-sim"
    devsim.write_marker(tmp_path / "data")
    p = _spawn(tmp_path, port)
    try:
        _wait_up(port)
        assert _api(port, "GET", "/api/dev/sim")[1]["sim"] is True
        assert _api(port, "POST", "/api/dev/sim", {"enabled": False, "confirm": True})[0] == 202
        assert p.wait(timeout=30) == 75
        assert not marker.exists()
        p = _spawn(tmp_path, port)
        _wait_up(port)
        assert _api(port, "GET", "/api/dev/sim")[1]["sim"] is False
        assert _api(port, "POST", "/api/dev/sim", {"enabled": True, "confirm": True})[0] == 202
        assert p.wait(timeout=30) == 75
        assert marker.exists() and stat.S_IMODE(os.stat(marker).st_mode) == 0o600
    finally:
        if p.poll() is None:
            p.kill()


def test_real_process_plain_sigterm_is_not_75(tmp_path):
    import signal
    port = _free_port()
    p = _spawn(tmp_path, port)
    try:
        _wait_up(port)
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=30) != 75
    finally:
        if p.poll() is None:
            p.kill()


def test_same_state_during_training_does_not_restart(client):
    assert client.post("/api/users", json=USER).status_code == 201
    assert client.post("/api/workouts", json=wk("lang2", dur=600)).status_code in (201, 409)
    assert client.post("/api/training/load", json={"user": "anna", "workout": "lang2"}).status_code == 200
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: client.get("/api/training").json()["state"] in ("running", "warmup", "countdown", "starting"),
         what="aktiv")
    r = post(client, enabled=True, confirm=True)
    assert r.status_code == 200 and r.json()["restarting"] is False
    assert killed(client) == [] and not getattr(client.app.state, "devsim_restart", False)
    client.post("/api/stop")
