# SPDX-License-Identifier: EUPL-1.2
"""Software-Update aus der Weboberfläche: API (nur Dateien, keine Rechte) und statische Prüfung der Units."""

import json
import os
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrun_training.web import sysupdate
from myrun_training.web.app import create_app
from test_web import TIME_SCALE, make_config, start_running

INSTALL = Path(__file__).resolve().parents[1] / "install"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Echter (nicht simulierter) Betrieb mit Markierungsdatei; Simulatorband steht im Hintergrund trotzdem bereit."""
    marker = tmp_path / "web-update-enabled"
    marker.write_text("", encoding="utf-8")
    monkeypatch.setenv("MYRUN_WEB_UPDATE_MARKER", str(marker))
    app = create_app(make_config(tmp_path, cap=False), sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        c.app_state = app.state.app_state
        c.app_state.sim = False         # Simulatorband bleibt, nur die Update-Sperre für den Simulator entfällt
        c.data_dir = tmp_path / "data"
        c.marker = marker
        yield c


def status_doc(**kw):
    d = {"schema": 1, "action": "check", "running": False, "phase": "done", "result": "updates_available",
         "message": "2 neue Commits", "error": None, "started_at": "2026-12-01T10:00:00Z",
         "updated_at": "2026-12-01T10:00:05Z", "finished_at": "2026-12-01T10:00:05Z", "branch": "main",
         "current_commit": "aaaaaaaaaaaa", "current_subject": "alt", "remote_commit": "bbbbbbbbbbbb", "behind": 2,
         "ahead": 0, "commits": [{"sha": "bbbbbbb", "subject": "neu"}, {"sha": "ccccccc", "subject": "neuer"}],
         "commits_truncated": False, "before_commit": None, "after_commit": None, "rolled_back": False,
         "log": ["Zeile 1", "Zeile 2"]}
    d.update(kw)
    return d


def put_status(c, doc):
    c.data_dir.mkdir(parents=True, exist_ok=True)
    (c.data_dir / "update-status.json").write_text(json.dumps(doc), encoding="utf-8")


def request_file(c):
    return c.data_dir / "update-request"


def test_get_without_status(env):
    d = env.get("/api/system/update").json()
    assert d["available"] is True and d["unavailable_reason"] is None
    assert d["status"] is None and d["status_error"] is None
    assert d["running"] is False and d["request_pending"] is False and d["training_active"] is False
    assert d["version"]


def test_get_reads_status_and_whitelists_fields(env):
    doc = status_doc(geheim="nicht ausgeben", log=["x"] * 80)
    doc["commits"] = [{"sha": f"{i:07d}", "subject": "s"} for i in range(30)]
    put_status(env, doc)
    s = env.get("/api/system/update").json()["status"]
    assert s["result"] == "updates_available" and s["behind"] == 2 and s["current_commit"] == "aaaaaaaaaaaa"
    assert "geheim" not in s and len(s["log"]) == sysupdate.MAX_LOG_LINES and len(s["commits"]) == sysupdate.MAX_COMMITS


@pytest.mark.parametrize("content", ["{kaputt", "[1, 2]", ""])
def test_broken_status_file(env, content):
    env.data_dir.mkdir(parents=True, exist_ok=True)
    (env.data_dir / "update-status.json").write_text(content, encoding="utf-8")
    d = env.get("/api/system/update").json()
    assert d["status"] is None and d["status_error"] and d["running"] is False
    # Prüfen bleibt trotzdem möglich
    assert env.post("/api/system/update/check").status_code == 202


def test_stale_running_status_is_not_running(env):
    put_status(env, status_doc(running=True, phase="installing", result=None, updated_at="2026-01-01T00:00:00Z"))
    d = env.get("/api/system/update").json()
    assert d["running"] is False and d["status"]["stale"] is True
    put_status(env, status_doc(running=True, phase="installing", result=None,
                               updated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
    d = env.get("/api/system/update").json()
    assert d["running"] is True and d["status"]["stale"] is False
    assert env.post("/api/system/update/check").status_code == 409


def test_check_writes_request_file(env):
    r = env.post("/api/system/update/check")
    assert r.status_code == 202 and r.json()["request_pending"] is True and r.json()["running"] is True
    assert request_file(env).read_text(encoding="utf-8").strip() == "check"
    assert not list(env.data_dir.glob(".update-request*"))      # keine temporäre Datei übrig
    assert env.post("/api/system/update/check").status_code == 409      # läuft schon


def test_update_requires_confirm_and_writes_request(env):
    assert env.post("/api/system/update", json={}).status_code == 400
    assert env.post("/api/system/update", json={"confirm": "ja"}).status_code == 400
    assert not request_file(env).exists()
    r = env.post("/api/system/update", json={"confirm": True})
    assert r.status_code == 202, r.text
    assert request_file(env).read_text(encoding="utf-8").strip() == "update"


def test_update_blocked_during_training(env):
    start_running(env)
    assert env.get("/api/system/update").json()["training_active"] is True
    r = env.post("/api/system/update", json={"confirm": True})
    assert r.status_code == 409 and "Training" in r.json()["detail"]
    assert not request_file(env).exists()
    # Prüfen (nur git fetch) darf auch im Training angefordert werden
    assert env.post("/api/system/update/check").status_code == 202


def test_not_installed_gives_409_simulator_allowed(env, monkeypatch):
    env.marker.unlink()
    d = env.get("/api/system/update").json()
    assert d["available"] is False and d["unavailable_reason"] == "not_installed" and "install.sh" in d["unavailable_text"]
    for path, body in (("/api/system/update/check", {}), ("/api/system/update", {"confirm": True})):
        r = env.post(path, json=body)
        assert r.status_code == 409 and "install.sh" in r.json()["detail"]
    assert not request_file(env).exists()
    env.marker.write_text("", encoding="utf-8")
    env.app_state.sim = True            # Simulator (z. B. per Simulator-Schalter auf dem Pi): Update erlaubt
    d = env.get("/api/system/update").json()
    assert d["available"] is True and d["unavailable_reason"] is None
    assert env.post("/api/system/update/check").status_code == 202
    assert request_file(env).exists()


def test_foreign_origin_rejected(env):
    r = env.post("/api/system/update", json={"confirm": True}, headers={"Origin": "http://boese.example"})
    assert r.status_code == 403 and not request_file(env).exists()
    r = env.post("/api/system/update/check", headers={"Origin": "http://boese.example"})
    assert r.status_code == 403 and not request_file(env).exists()


def test_stuck_request_is_reported_and_replaced(env):
    env.data_dir.mkdir(parents=True, exist_ok=True)
    request_file(env).write_text("check\n", encoding="utf-8")
    old = time.time() - 600
    os.utime(request_file(env), (old, old))
    d = env.get("/api/system/update").json()
    assert d["request_pending"] is True and d["request_stuck"] is True and d["running"] is False
    assert env.post("/api/system/update", json={"confirm": True}).status_code == 202
    assert request_file(env).read_text(encoding="utf-8").strip() == "update"


def test_unwritable_data_dir_gives_500(env, monkeypatch):
    def boom(*_a, **_k):
        raise PermissionError("nein")
    monkeypatch.setattr(sysupdate, "write_request", boom)
    r = env.post("/api/system/update/check")
    assert r.status_code == 500 and "Anforderung" in r.json()["detail"]


def test_write_request_accepts_only_known_actions(tmp_path):
    with pytest.raises(ValueError):
        sysupdate.write_request(tmp_path, "rm -rf /")
    sysupdate.write_request(tmp_path, "check")
    assert (tmp_path / "update-request").read_text(encoding="utf-8") == "check\n"


def test_webservice_module_has_no_shell_or_subprocess():
    import ast
    for p in (Path(sysupdate.__file__), Path(sysupdate.__file__).parent / "api.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & {"subprocess", "shlex", "pty"}, p.name
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in {"subprocess", "shlex", "pty"}, p.name
            if isinstance(node, ast.Attribute) and node.attr in {"system", "popen", "execv", "execvp", "spawnv"}:
                raise AssertionError(f"{p.name}: Prozessaufruf {node.attr}")


# ------------------------------------------------------------------ Units und Installer (statisch)

def test_update_units_exist_and_run_as_root():
    svc = (INSTALL / "myrun-update.service").read_text(encoding="utf-8")
    pth = (INSTALL / "myrun-update.path").read_text(encoding="utf-8")
    assert "Type=oneshot" in svc and "User=root" in svc
    assert "ExecStart=/bin/bash @REPO_DIR@/install/web-update.sh" in svc
    assert "PathExists=/var/lib/myrun_training/update-request" in pth and "Unit=myrun-update.service" in pth
    assert "WantedBy=multi-user.target" in pth
    assert not re.search(r"^ExecStart=.*(\$|;|&&|\|)", svc, re.M)       # kein Parameter aus Anforderung oder Shell-Verkettung


def test_web_service_gets_no_new_rights():
    main = (INSTALL / "myrun-training.service").read_text(encoding="utf-8")
    assert "User=myrun" in main and "NoNewPrivileges=yes" in main and "ProtectSystem=strict" in main
    assert "ReadWritePaths=/var/lib/myrun_training" in main
    assert "sudo" not in main and "Update" not in main and "myrun-update" not in main
    for p in (INSTALL / "install.sh", INSTALL / "web-update.sh", INSTALL / "myrun-update.service"):
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"sudoers|visudo|/etc/sudoers|polkit|setcap|chmod [ug]\+s", text), p.name


def test_scripts_are_strict_and_executable():
    for name in ("web-update.sh",):
        p = INSTALL / name
        text = p.read_text(encoding="utf-8")
        assert text.startswith("#!/usr/bin/env bash") and "set -euo pipefail" in text
        assert os.access(p, os.X_OK)
