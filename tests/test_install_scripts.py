# SPDX-License-Identifier: EUPL-1.2
"""Installationsskripte: Syntax und --dry-run (ohne root, ohne etwas zu ändern)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parents[1] / "install"
SCRIPTS = ["install.sh", "update.sh", "uninstall.sh", "common.sh", "web-update.sh"]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash fehlt")


def bash(*args, env=None):
    full_env = {**os.environ, **(env or {})}
    return subprocess.run(["bash", *args], capture_output=True, text=True, timeout=60, env=full_env)


def host_env(fedora: bool) -> dict:
    """Unabhängig vom Testrechner: Fedora mit aktivem SELinux und geschlossenem Port, Debian ohne beides."""
    return ({"MYRUN_SELINUX": "1", "MYRUN_FIREWALLD": "closed"} if fedora
            else {"MYRUN_SELINUX": "0", "MYRUN_FIREWALLD": "absent"})


def dry_install(*args, env=None):
    env = dict(env or {})
    fedora = "fedora" in args or "fedora" in env.get("OS_RELEASE_FILE", "") or (
        "OS_RELEASE_FILE" in env and "ID=fedora" in Path(env["OS_RELEASE_FILE"]).read_text(encoding="utf-8"))
    env = {**host_env(fedora), **env}
    r = bash(str(INSTALL / "install.sh"), "--dry-run", "--yes", *args, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout


def detect(tmp_path, content, override=""):
    """Führt detect_os mit einer gefälschten os-release-Datei aus; liefert die erkannten Werte."""
    f = tmp_path / "os-release"
    f.write_text(content, encoding="utf-8")
    script = (f'. "{INSTALL}/common.sh"; OS_RELEASE_FILE="{f}"; OS_OVERRIDE="{override}"; detect_os; '
              'echo "$OS_FAMILY|$OS_ID|$OS_VERSION_ID|$OS_CODENAME"')
    return bash("-c", script)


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
    r = bash(str(INSTALL / "install.sh"), "--dry-run", "--yes", "--os", "debian", "--with-garmin", "--port", "8123")
    assert r.returncode == 0, r.stderr
    out = r.stdout
    for needle in ("apt-get install -y bluez curl ca-certificates", "useradd --system", "--groups bluetooth",
                   "python3 -m venv /opt/myrun_training/bootstrap", "uv python install 3.13",
                   "uv venv --python 3.13 /opt/myrun_training/venv", "[garmin]",
                   "/etc/myrun_training/config.toml", "port = 8123", "/var/lib/myrun_training/secrets",
                   "/etc/systemd/system/myrun-training.service", "systemctl daemon-reload",
                   "systemctl enable --now myrun-training.service", "bluetoothctl power on",
                   "Nutzergrenze", "Not-Stopp-Schlüssel", "http://", ".local:8123"):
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


# ------------------------------------------------------------------ Systemerkennung

FEDORA_45 = 'NAME="Fedora Linux"\nID=fedora\nVERSION_ID=45\nPRETTY_NAME="Fedora Linux 45"\n'
BOOKWORM = 'ID=debian\nVERSION_ID="12"\nVERSION_CODENAME=bookworm\n'
RASPBIAN_LIKE = 'ID=raspbian\nID_LIKE=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n'
UBUNTU = 'ID=ubuntu\nID_LIKE=debian\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n'
ROCKY = 'ID=rocky\nID_LIKE="rhel centos fedora"\nVERSION_ID="9.4"\n'
ARCH = 'ID=arch\n'


@pytest.mark.parametrize("content,expected", [
    (FEDORA_45, "fedora|fedora|45|"),
    (BOOKWORM, "debian|debian|12|bookworm"),
    (RASPBIAN_LIKE, "debian|raspbian|13|trixie"),
    (UBUNTU, "debian|ubuntu|24.04|noble"),
    (ROCKY, "fedora|rocky|9.4|"),
    (ARCH, "|arch||"),
])
def test_detect_os(tmp_path, content, expected):
    r = detect(tmp_path, content)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == expected


def test_detect_os_override_and_missing_file(tmp_path):
    assert detect(tmp_path, FEDORA_45, override="debian").stdout.strip().startswith("debian|fedora|")
    assert detect(tmp_path, ARCH, override="fedora").stdout.strip().startswith("fedora|arch|")
    r = detect(tmp_path, ARCH, override="windows")
    assert r.returncode != 0 and "--os" in r.stderr
    script = f'. "{INSTALL}/common.sh"; OS_RELEASE_FILE=/nonexistent; detect_os; echo "[$OS_FAMILY]"'
    assert bash("-c", script).stdout.strip() == "[]"


def test_unsupported_system_aborts_but_dry_run_warns(tmp_path):
    f = tmp_path / "os-release"
    f.write_text(ARCH, encoding="utf-8")
    env = {"OS_RELEASE_FILE": str(f)}
    r = bash(str(INSTALL / "install.sh"), "--yes", env=env)
    assert r.returncode != 0
    r = bash(str(INSTALL / "install.sh"), "--dry-run", "--yes", env=env)
    assert r.returncode == 0 and "nicht unterstütztes System" in r.stderr and "apt-get" in r.stdout


def test_install_uses_detected_family(tmp_path):
    f = tmp_path / "os-release"
    f.write_text(FEDORA_45, encoding="utf-8")
    out = dry_install(env={"OS_RELEASE_FILE": str(f)})
    assert "Familie fedora, Version 45" in out and "dnf install -y" in out and "apt-get" not in out


def test_bad_os_and_python_options():
    r = bash(str(INSTALL / "install.sh"), "--dry-run", "--os", "windows")
    assert r.returncode != 0 and "--os" in r.stderr
    for bad in ("3.11", "2.7", "abc", "3"):
        r = bash(str(INSTALL / "install.sh"), "--dry-run", "--python", bad)
        assert r.returncode != 0 and "Python-Version" in r.stderr, bad


# ------------------------------------------------------------------ Trockenläufe je Familie

def test_dry_run_fedora_plain():
    out = dry_install("--os", "fedora", env={"MYRUN_BT_GROUP": "0"})
    assert "+ dnf install -y bluez python3.14 uv\n" in out
    assert "gcc" not in out and "apt-get" not in out and "uv python install" not in out
    assert "venv --python /usr/bin/python3.14 /opt/myrun_training/venv" in out
    assert "/opt/myrun_training/bootstrap" not in out
    assert "--groups bluetooth" not in out and "usermod" not in out
    assert "sed -i /^SupplementaryGroups=bluetooth$/d /etc/systemd/system/myrun-training.service" in out
    assert "firewall-cmd --permanent --add-port=8080/tcp" in out and "firewall-cmd --reload" in out
    assert "restorecon -R /opt/myrun_training /var/lib/myrun_training /etc/myrun_training" in out
    assert "systemctl enable --now bluetooth.service" in out and "rfkill unblock bluetooth" in out
    assert "bluetoothctl power on" in out
    assert "systemctl enable --now myrun-training.service" in out


def test_dry_run_fedora_garmin_python_option():
    out = dry_install("--os", "fedora", "--with-garmin", "--python", "3.13", env={"MYRUN_BT_GROUP": "0"})
    assert "+ dnf install -y bluez python3.13 uv gcc python3.13-devel redhat-rpm-config\n" in out
    assert "venv --python /usr/bin/python3.13" in out and "[garmin]" in out


def test_dry_run_fedora_no_service():
    out = dry_install("--os", "fedora", "--no-service", "--port", "80", env={"MYRUN_BT_GROUP": "0"})
    assert "systemctl enable --now myrun-training.service" not in out and "myrun-training.service /etc" not in out
    assert "systemctl daemon-reload" not in out
    assert "--add-port=80/tcp" in out
    assert "sudo -u myrun /opt/myrun_training/venv/bin/myrun-training --config /etc/myrun_training/config.toml serve" in out
    assert "--config /etc/myrun_training/config.toml --sim serve" in out
    assert "systemd-inhibit" in out


def test_dry_run_debian_plain_and_garmin():
    out = dry_install("--os", "debian")
    assert "+ apt-get install -y bluez curl ca-certificates python3-venv\n" in out
    assert "gcc" not in out and "dnf" not in out
    assert "uv python install 3.13" in out and "venv --python 3.13 /opt/myrun_training/venv" in out
    assert "--groups bluetooth" in out and "SupplementaryGroups" not in out
    assert "restorecon" not in out
    out = dry_install("--os", "debian", "--with-garmin", "--python", "3.12")
    assert "python3-venv gcc libc6-dev" in out and "uv python install 3.12" in out


def test_dry_run_debian_no_service():
    out = dry_install("--os", "debian", "--no-service")
    assert "systemctl enable --now myrun-training.service" not in out
    assert "--no-service" in out and "serve" in out


def test_update_and_uninstall_fedora_dry_run():
    r = bash(str(INSTALL / "update.sh"), "--dry-run", "--os", "fedora", env={"MYRUN_BT_GROUP": "0", **host_env(True)})
    assert r.returncode == 0, r.stderr
    assert "/usr/bin/uv pip install" in r.stdout and "restorecon" in r.stdout
    assert "systemctl restart myrun-training.service" in r.stdout


def test_uninstall_removes_only_own_firewall_ports(tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fc = fake_bin / "firewall-cmd"
    fc.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fc.chmod(0o755)
    path = f"{fake_bin}:{os.environ['PATH']}"
    marker = tmp_path / "ports"
    marker.write_text("8080/tcp\n", encoding="utf-8")
    r = bash(str(INSTALL / "uninstall.sh"), "--dry-run", env={"FIREWALL_MARKER": str(marker), "PATH": path})
    assert r.returncode == 0, r.stderr
    assert "firewall-cmd --permanent --remove-port=8080/tcp" in r.stdout and "firewall-cmd --reload" in r.stdout
    r = bash(str(INSTALL / "uninstall.sh"), "--dry-run",
             env={"FIREWALL_MARKER": str(tmp_path / "fehlt"), "PATH": path})
    assert "remove-port" not in r.stdout


def test_render_unit_without_bluetooth_group():
    base = f'SCRIPT_DIR="{INSTALL}"; . "{INSTALL}/common.sh"; '
    without = bash("-c", base + "MYRUN_BT_GROUP=0; render_unit").stdout
    with_group = bash("-c", base + "MYRUN_BT_GROUP=1; render_unit").stdout
    assert "SupplementaryGroups" not in without and "SupplementaryGroups=bluetooth" in with_group
    assert with_group.replace("SupplementaryGroups=bluetooth\n", "") == without


# ------------------------------------------------------------------ Web-Update (root-Units, Marker)

@pytest.mark.parametrize("family", ["debian", "fedora"])
def test_dry_run_installs_web_update_units(family):
    out = dry_install("--os", family, env={"MYRUN_BT_GROUP": "0"})
    for needle in ("install -m 644 " + str(INSTALL) + "/myrun-update.service /etc/systemd/system/myrun-update.service",
                   "install -m 644 " + str(INSTALL) + "/myrun-update.path /etc/systemd/system/myrun-update.path",
                   "sed -i s|@REPO_DIR@|" + str(INSTALL.parent) + "|g /etc/systemd/system/myrun-update.service",
                   "systemctl enable --now myrun-update.path",
                   "install -m 644 /dev/null /etc/myrun_training/web-update-enabled"):
        assert needle in out, needle
    assert out.index("myrun-update.service /etc/systemd") < out.index("enable --now myrun-update.path")


def test_dry_run_no_web_update_and_no_service():
    out = dry_install("--os", "debian", "--no-web-update")
    assert "übersprungen (--no-web-update)" in out
    assert "enable --now myrun-update.path" not in out and "/dev/null" not in out
    assert "rm -f /etc/myrun_training/web-update-enabled" in out
    out = dry_install("--os", "fedora", "--no-service", env={"MYRUN_BT_GROUP": "0"})
    assert "myrun-update.path" not in out and "web-update-enabled" not in out


def test_uninstall_removes_web_update_units():
    r = bash(str(INSTALL / "uninstall.sh"), "--dry-run")
    assert r.returncode == 0
    assert "systemctl disable --now myrun-update.path" in r.stdout
    assert "rm -f /etc/systemd/system/myrun-update.path /etc/systemd/system/myrun-update.service /etc/myrun_training/web-update-enabled" in r.stdout
    assert "update-request" in r.stdout and "update-status.json" in r.stdout


def test_update_dry_run_keeps_lock_free_and_refreshes_units():
    r = bash(str(INSTALL / "update.sh"), "--dry-run")
    assert r.returncode == 0, r.stderr
    assert "myrun-training.service" in r.stdout


def test_training_state_reads_top_level_state(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    curl = fake / "curl"
    curl.write_text("#!/bin/sh\nprintf '%s' \"$FAKE_BODY\"\n", encoding="utf-8")
    curl.chmod(0o755)
    base = f'. "{INSTALL}/common.sh"; CONF_DIR="{tmp_path}"; '
    env = {"PATH": f"{fake}:{os.environ['PATH']}"}
    r = bash("-c", base + "training_state", env={**env, "FAKE_BODY": '{"state":"idle","telemetry":{"state":"running"}}'})
    assert r.stdout == "idle"
    r = bash("-c", base + "training_state", env={**env, "FAKE_BODY": '{"x":1}'})
    assert r.stdout == "unknown"
    r = bash("-c", base + "training_state_active paused && echo ja; training_state_active idle || echo nein")
    assert r.stdout.split() == ["ja", "nein"]


# ------------------------------------------------------------------ Warnung bei beibehaltener Konfiguration

def check_config(tmp_path, content):
    f = tmp_path / "config.toml"
    f.write_text(content, encoding="utf-8")
    r = bash("-c", f'. "{INSTALL}/common.sh"; check_existing_config "{f}"')
    assert r.returncode == 0, r.stderr
    assert f.read_text(encoding="utf-8") == content          # nichts wird verändert
    return r


@pytest.mark.parametrize("line", ["connect_on_start = true", "connect_on_start=true", "  connect_on_start   =   true  ",
                                  "connect_on_start = true  # alt"])
def test_existing_config_with_connect_on_start_true_warns(tmp_path, line):
    r = check_config(tmp_path, f"[treadmill]\n{line}\n")
    assert "WARNUNG" in r.stderr and "connect_on_start = true" in r.stderr
    assert "connect_on_start = false" in r.stderr and "dauerhaft verbunden" in r.stderr


@pytest.mark.parametrize("content", ["[treadmill]\nconnect_on_start = false\n",
                                     "[treadmill]\n# connect_on_start = true\n",
                                     "[treadmill]\n  # connect_on_start = true\n", "[treadmill]\n"])
def test_existing_config_without_connect_on_start_true_is_quiet(tmp_path, content):
    assert "WARNUNG" not in check_config(tmp_path, content).stderr


def test_existing_config_names_missing_new_keys(tmp_path):
    r = check_config(tmp_path, "[treadmill]\nconnect_on_start = false\nidle_disconnect_s = 30\n")
    assert "prestart_disconnect_s, pause_disconnect_s, pause_auto_finish_s" in r.stdout
    assert "idle_disconnect_s," not in r.stdout and "Standardwerte" in r.stdout
    full = ("[treadmill]\nidle_disconnect_s = 30\nprestart_disconnect_s = 300\n"
            "pause_disconnect_s = 600\npause_auto_finish_s = 1800\n")
    assert "fehlen" not in check_config(tmp_path, full).stdout


def test_install_calls_config_check_when_config_is_kept():
    text = (INSTALL / "install.sh").read_text(encoding="utf-8")
    assert 'check_existing_config "$CONF_DIR/config.toml"' in text
