# SPDX-License-Identifier: EUPL-1.2
"""Installationsskripte: Syntax und --dry-run (ohne root, ohne etwas zu ändern)."""

import shutil
import subprocess
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parents[1] / "install"
SCRIPTS = ["install.sh", "update.sh", "uninstall.sh", "common.sh"]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash fehlt")


def bash(*args):
    return subprocess.run(["bash", *args], capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("name", SCRIPTS)
def test_syntax(name):
    r = bash("-n", str(INSTALL / name))
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck nicht installiert")
def test_shellcheck():
    r = subprocess.run(["shellcheck", "-x", "-s", "bash", *[str(INSTALL / n) for n in SCRIPTS]],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_install_dry_run_prints_all_steps():
    r = bash(str(INSTALL / "install.sh"), "--dry-run", "--yes", "--with-garmin", "--port", "8123")
    assert r.returncode == 0, r.stderr
    out = r.stdout
    for needle in ("apt-get install -y bluez curl ca-certificates", "useradd --system", "--groups bluetooth",
                   "python3 -m venv /opt/myrun_training/bootstrap", "uv python install 3.12",
                   "uv venv --python 3.12 /opt/myrun_training/venv", "[garmin]",
                   "/etc/myrun_training/config.toml", "port = 8123", "/var/lib/myrun_training/secrets",
                   "/etc/systemd/system/myrun-training.service", "systemctl daemon-reload",
                   "systemctl enable --now myrun-training.service", "bluetoothctl power on",
                   "Phase-0-Sperre", "Not-Stopp-Schlüssel", "http://", ".local:8123"):
        assert needle in out, needle
    assert "curl | sh" not in out and "| sh" not in out


def test_install_dry_run_rejects_bad_port():
    r = bash(str(INSTALL / "install.sh"), "--dry-run", "--port", "abc")
    assert r.returncode != 0 and "Port" in r.stderr


def test_uninstall_and_update_dry_run():
    r = bash(str(INSTALL / "uninstall.sh"), "--dry-run", "--purge")
    assert r.returncode == 0 and "rm -rf /etc/myrun_training /var/lib/myrun_training" in r.stdout
    r = bash(str(INSTALL / "uninstall.sh"), "--dry-run")
    assert r.returncode == 0 and "rm -rf /etc/myrun_training" not in r.stdout and "--purge" in r.stdout
    r = bash(str(INSTALL / "update.sh"), "--dry-run")
    assert r.returncode == 0, r.stderr
    assert "git -C" in r.stdout and "systemctl restart myrun-training.service" in r.stdout


def test_service_unit():
    text = (INSTALL / "myrun-training.service").read_text(encoding="utf-8")
    for line in ("Type=notify", "WatchdogSec=30", "User=myrun", "SupplementaryGroups=bluetooth",
                 "Environment=MYRUN_TRAINING_CONFIG=/etc/myrun_training/config.toml",
                 "ExecStart=/opt/myrun_training/venv/bin/myrun-training serve", "Restart=on-failure",
                 "RestartSec=5", "NoNewPrivileges=yes", "ProtectSystem=strict",
                 "ReadWritePaths=/var/lib/myrun_training", "ProtectHome=yes", "PrivateTmp=yes", "UMask=0077"):
        assert line in text, line
