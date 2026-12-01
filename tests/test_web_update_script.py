# SPDX-License-Identifier: EUPL-1.2
"""install/web-update.sh in einem temporären Git-Repo mit falschem systemctl/curl/uv (kein root, nichts am System)."""

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parents[1] / "install"
pytestmark = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("git") is None or shutil.which("flock") is None,
                                reason="bash, git oder flock fehlt")

FAKE_SYSTEMCTL = """#!/bin/sh
echo "systemctl $*" >> "$FAKE_DIR/calls"
case "$1" in
    is-active) [ -e "$FAKE_DIR/inactive" ] && exit 3; exit 0 ;;
esac
exit 0
"""
# /api/training: oberstes "state" aus der Datei training (Standard idle), danach ein verschachteltes "running".
# /api/info: gesund, solange VERSION im Checkout nicht BROKEN enthält.
FAKE_CURL = """#!/bin/sh
for a in "$@"; do url="$a"; done
echo "curl $url" >> "$FAKE_DIR/calls"
case "$url" in
    */api/training)
        st=$(cat "$FAKE_DIR/training" 2>/dev/null || echo idle)
        [ "$st" = unreachable ] && exit 7
        printf '{"state":"%s","telemetry":{"state":"running"}}' "$st"; exit 0 ;;
    */api/info)
        grep -q BROKEN "$FAKE_REPO/VERSION" && exit 22
        echo '{}'; exit 0 ;;
esac
exit 22
"""
FAKE_UV = """#!/bin/sh
echo "uv $*" >> "$FAKE_DIR/calls"
echo "Installiere von https://nutzer:geheim123@example.invalid/x.git"
[ -e "$FAKE_DIR/uv_fail" ] && exit 1
exit 0
"""
FAKE_PY = "#!/bin/sh\n[ -e \"$FAKE_DIR/garmin\" ] && exit 0\nexit 1\n"


def git(cwd, *args, check=True):
    env = {**os.environ, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null"}
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, timeout=60)
    if check:
        assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Rig:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.remote = tmp / "remote.git"
        self.repo = tmp / "checkout"
        self.other = tmp / "other"
        self.fake = tmp / "fake"
        self.data = tmp / "data"
        self.app = tmp / "app"
        self.conf = tmp / "conf"
        self.units = tmp / "units"
        for d in (self.fake, self.data, self.conf, self.units, self.app / "venv" / "bin"):
            d.mkdir(parents=True)
        subprocess.run(["git", "init", "--bare", "-b", "main", str(self.remote)], check=True, capture_output=True)
        subprocess.run(["git", "init", "-b", "main", str(self.repo)], check=True, capture_output=True)
        shutil.copytree(INSTALL, self.repo / "install")
        (self.repo / "VERSION").write_text("1\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "Start")
        git(self.repo, "remote", "add", "origin", str(self.remote))
        git(self.repo, "push", "-u", "origin", "main")
        subprocess.run(["git", "clone", str(self.remote), str(self.other)], check=True, capture_output=True)
        for name, text in (("systemctl", FAKE_SYSTEMCTL), ("curl", FAKE_CURL), ("uv", FAKE_UV)):
            self.script(self.fake / name, text)
        self.script(self.app / "venv" / "bin" / "python", FAKE_PY)
        self.env = {**os.environ, "PATH": f"{self.fake}:{os.environ['PATH']}", "FAKE_DIR": str(self.fake),
                    "FAKE_REPO": str(self.repo), "MYRUN_WU_DATA_DIR": str(self.data), "MYRUN_WU_APP_DIR": str(self.app),
                    "MYRUN_WU_CONF_DIR": str(self.conf), "MYRUN_WU_UNIT_DIR": str(self.units),
                    "MYRUN_WU_UV": str(self.fake / "uv"), "MYRUN_WU_LOCK": str(tmp / "lock"),
                    "MYRUN_WU_HEALTH_TIMEOUT": "3", "MYRUN_SELINUX": "0", "MYRUN_BT_GROUP": "0",
                    "GIT_CONFIG_GLOBAL": "/dev/null"}

    @staticmethod
    def script(path: Path, text: str):
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def remote_commit(self, subject, version=None):
        git(self.other, "pull", "-q", "--ff-only")
        (self.other / "VERSION").write_text((version or subject) + "\n", encoding="utf-8")
        git(self.other, "commit", "-qam", subject)
        git(self.other, "push", "-q", "origin", "main")

    def head(self, short=True):
        return git(self.repo, "rev-parse", "--short=12", "HEAD") if short else git(self.repo, "rev-parse", "HEAD")

    def run(self, word="update", extra_env=None):
        if word is not None:
            (self.data / "update-request").write_text(word + "\n", encoding="utf-8")
        r = subprocess.run(["bash", str(self.repo / "install" / "web-update.sh")], capture_output=True, text=True,
                           env={**self.env, **(extra_env or {})}, timeout=120)
        return r

    def status(self):
        return json.loads((self.data / "update-status.json").read_text(encoding="utf-8"))

    def calls(self):
        f = self.fake / "calls"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def uv_calls(self):
        return [c for c in self.calls() if c.startswith("uv ")]

    def restarts(self):
        return [c for c in self.calls() if c == "systemctl restart myrun-training.service"]


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def test_check_reports_new_commits(rig):
    old = rig.head()
    rig.remote_commit("Erste Änderung")
    rig.remote_commit('Zweite "Änderung" mit \\ und\tTab')
    r = rig.run("check")
    assert r.returncode == 0, r.stdout + r.stderr
    s = rig.status()
    assert s["action"] == "check" and s["result"] == "updates_available" and s["running"] is False
    assert s["behind"] == 2 and s["ahead"] == 0 and s["branch"] == "main" and s["current_commit"] == old
    assert [c["subject"] for c in s["commits"]] == ['Zweite "Änderung" mit \\ und\tTab', "Erste Änderung"]
    assert s["remote_commit"] == git(rig.other, "rev-parse", "--short=12", "HEAD")
    assert s["commits_truncated"] is False and s["finished_at"] and s["error"] is None
    assert rig.head() == old                                      # check ändert nichts
    assert not (rig.data / "update-request").exists()              # Anforderung gelöscht
    assert rig.uv_calls() == [] and rig.restarts() == []
    assert (rig.data / "update-status.json").stat().st_mode & 0o644 == 0o644


def test_check_up_to_date_and_truncation(rig):
    r = rig.run("check")
    assert r.returncode == 0
    s = rig.status()
    assert s["result"] == "up_to_date" and s["behind"] == 0 and s["commits"] == []
    for i in range(25):
        rig.remote_commit(f"C{i}")
    rig.run("check")
    s = rig.status()
    assert s["behind"] == 25 and len(s["commits"]) == 20 and s["commits_truncated"] is True


def test_update_fast_forward(rig):
    old = rig.head()
    rig.remote_commit("Neu", "2")
    r = rig.run("update")
    assert r.returncode == 0, r.stdout + r.stderr
    s = rig.status()
    assert s["result"] == "ok" and s["rolled_back"] is False and s["before_commit"] == old
    assert s["after_commit"] == rig.head() == git(rig.other, "rev-parse", "--short=12", "HEAD") != old
    assert (rig.repo / "VERSION").read_text(encoding="utf-8") == "2\n"
    uv = rig.uv_calls()
    assert len(uv) == 1 and "pip install" in uv[0] and "--reinstall-package myrun_training" in uv[0]
    assert uv[0].endswith(str(rig.repo)) and "[garmin]" not in uv[0]
    assert len(rig.restarts()) == 1
    assert any(c == "systemctl is-active --quiet myrun-training.service" for c in rig.calls())
    assert any(c.endswith("/api/info") for c in rig.calls())
    assert s["log"] and s["running"] is False


def test_update_keeps_garmin_extra(rig):
    rig.remote_commit("Neu", "2")
    (rig.fake / "garmin").write_text("", encoding="utf-8")
    assert rig.run("update").returncode == 0
    assert rig.uv_calls()[0].endswith(f"{rig.repo}[garmin]")


def test_update_when_already_current_does_nothing(rig):
    r = rig.run("update")
    assert r.returncode == 0
    assert rig.status()["result"] == "up_to_date" and rig.uv_calls() == [] and rig.restarts() == []


def test_non_fast_forward_aborts(rig):
    (rig.repo / "lokal.txt").write_text("x", encoding="utf-8")
    git(rig.repo, "add", "-A")
    git(rig.repo, "commit", "-qm", "Lokal")
    local = rig.head()
    rig.remote_commit("Remote", "2")
    r = rig.run("update")
    assert r.returncode != 0
    s = rig.status()
    assert s["result"] == "error" and "Fast-Forward" in s["message"] and s["ahead"] == 1 and s["behind"] == 1
    assert rig.head() == local and rig.uv_calls() == [] and rig.restarts() == []
    # „Prüfen“ meldet dieselbe Lage ohne Fehler-Exit
    rig.run("check")
    assert rig.status()["result"] == "error" and "Fast-Forward" in rig.status()["message"]


def test_dirty_checkout_aborts(rig):
    rig.remote_commit("Remote", "2")
    (rig.repo / "VERSION").write_text("lokal geändert\n", encoding="utf-8")
    r = rig.run("update")
    assert r.returncode != 0
    s = rig.status()
    assert s["result"] == "error" and "lokale Änderungen" in s["message"]
    assert rig.uv_calls() == [] and rig.restarts() == []


@pytest.mark.parametrize("state", ["running", "paused", "starting", "connection_lost", "finishing"])
def test_training_active_aborts(rig, state):
    rig.remote_commit("Neu", "2")
    old = rig.head()
    (rig.fake / "training").write_text(state, encoding="utf-8")
    r = rig.run("update")
    assert r.returncode == 0
    s = rig.status()
    assert s["result"] == "aborted" and state in s["message"] and "Training" in s["message"]
    assert rig.head() == old and rig.uv_calls() == [] and rig.restarts() == []


def test_training_state_idle_with_nested_running_does_not_block(rig):
    """Das erste "state" zählt (oberste Ebene), nicht ein verschachteltes: idle trotz "running" in der Telemetrie."""
    rig.remote_commit("Neu", "2")
    assert rig.run("update").returncode == 0 and rig.status()["result"] == "ok"


def test_service_unreachable_means_no_training(rig):
    rig.remote_commit("Neu", "2")
    (rig.fake / "training").write_text("unreachable", encoding="utf-8")
    assert rig.run("update").returncode == 0 and rig.status()["result"] == "ok"


def test_failed_health_check_rolls_back(rig):
    old = rig.head()
    rig.remote_commit("Kaputt", "BROKEN")
    r = rig.run("update")
    assert r.returncode != 0
    s = rig.status()
    assert s["result"] == "rolled_back" and s["rolled_back"] is True and s["running"] is False
    assert s["before_commit"] == old and s["after_commit"] == old and s["current_commit"] == old
    assert "nicht innerhalb von 3 s gesund" in s["error"] and "zurückgerollt" in s["message"]
    assert rig.head() == old and (rig.repo / "VERSION").read_text(encoding="utf-8") == "1\n"
    assert len(rig.uv_calls()) == 2 and len(rig.restarts()) == 2
    assert any("Zurückrollen" in line for line in s["log"]) and len(s["log"]) <= 50


def test_install_failure_rolls_back(rig):
    old = rig.head()
    rig.remote_commit("Neu", "2")
    (rig.fake / "uv_fail").write_text("", encoding="utf-8")
    r = rig.run("update")
    assert r.returncode != 0
    s = rig.status()
    assert s["result"] == "rollback_failed" and rig.head() == old        # Neuinstallation des alten Stands scheitert ebenfalls
    (rig.fake / "uv_fail").unlink()
    git(rig.repo, "merge", "-q", "--ff-only", "origin/main")
    # nur der erste Installationsversuch scheitert
    git(rig.repo, "reset", "-q", "--hard", old)
    rig.script(rig.fake / "uv", FAKE_UV.replace('[ -e "$FAKE_DIR/uv_fail" ] && exit 1',
                                                '[ "$(grep -c "^uv " "$FAKE_DIR/calls")" -le 1 ] && exit 1'))
    (rig.fake / "calls").unlink()
    r = rig.run("update")
    s = rig.status()
    assert s["result"] == "rolled_back" and rig.head() == old and len(rig.restarts()) == 1


def test_secrets_in_log_are_masked(rig):
    rig.remote_commit("Neu", "2")
    assert rig.run("update").returncode == 0
    text = (rig.data / "update-status.json").read_text(encoding="utf-8")
    assert "geheim123" not in text and "nutzer:" not in text and "https://***@example.invalid" in text


def test_unknown_request_is_ignored(rig):
    r = rig.run("rm -rf /; update")
    assert r.returncode == 0
    assert not (rig.data / "update-request").exists() and not (rig.data / "update-status.json").exists()
    assert rig.uv_calls() == [] and rig.restarts() == []


def test_symlink_request_is_ignored(rig, tmp_path):
    target = tmp_path / "ziel"
    target.write_text("update\n", encoding="utf-8")
    (rig.data / "update-request").symlink_to(target)
    rig.remote_commit("Neu", "2")
    r = rig.run(None)
    assert r.returncode == 0 and not (rig.data / "update-request").is_symlink() and not (rig.data / "update-request").exists()
    assert target.exists() and rig.uv_calls() == []


def test_status_symlink_is_not_followed(rig, tmp_path):
    target = tmp_path / "wichtig.txt"
    target.write_text("unberuehrt", encoding="utf-8")
    (rig.data / "update-status.json").symlink_to(target)
    (rig.data / "update-status.json.new").symlink_to(target)
    assert rig.run("check").returncode == 0
    assert target.read_text(encoding="utf-8") == "unberuehrt"
    assert not (rig.data / "update-status.json").is_symlink() and rig.status()["result"] == "up_to_date"


def test_concurrent_run_is_locked_out(rig):
    import fcntl
    with open(rig.tmp / "lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rig.remote_commit("Neu", "2")
        r = rig.run("update")
    assert r.returncode == 0 and "läuft bereits" in r.stdout
    assert not (rig.data / "update-request").exists() and not (rig.data / "update-status.json").exists()
    assert rig.uv_calls() == []


def test_no_branch_or_foreign_upstream_is_rejected(rig):
    git(rig.repo, "remote", "add", "fremd", str(rig.remote))
    git(rig.repo, "fetch", "-q", "fremd")
    git(rig.repo, "branch", "-q", "--set-upstream-to=fremd/main", "main")
    rig.remote_commit("Neu", "2")
    assert rig.run("update").returncode != 0
    s = rig.status()
    assert s["result"] == "error" and "origin" in s["message"] and rig.uv_calls() == []
    git(rig.repo, "checkout", "-q", "--detach")
    assert rig.run("check").returncode != 0 and "Branch" in rig.status()["message"]


def test_status_is_valid_json_while_running(rig):
    """Zwischenstand: während des Laufs steht running=true und die Phase in der Statusdatei."""
    rig.remote_commit("Neu", "2")
    rig.script(rig.fake / "uv", FAKE_UV.replace('echo "Installiere', 'cp "$MYRUN_WU_DATA_DIR/update-status.json" "$FAKE_DIR/zwischen.json"\necho "Installiere'))
    assert rig.run("update").returncode == 0
    mid = json.loads((rig.fake / "zwischen.json").read_text(encoding="utf-8"))
    assert mid["running"] is True and mid["phase"] == "installing" and mid["result"] is None


def test_units_are_refreshed_and_use_checkout_path(rig):
    rig.remote_commit("Neu", "2")
    assert rig.run("update").returncode == 0
    assert (rig.units / "myrun-training.service").exists()
    assert "systemctl daemon-reload" in rig.calls()
