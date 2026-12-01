# SPDX-License-Identifier: EUPL-1.2
"""CLI mit Simulator (kurze Läufe, Zeitraffer)."""

import signal
import subprocess
import sys
import time

from myrun_training.cli import main

SIM = ["--sim", "--time-scale", "30"]


def test_status_sim(capsys):
    assert main(SIM + ["status"]) == 0
    out = capsys.readouterr().out
    assert "SIM_FW" in out and "QSWaitForStartRC" in out
    assert "902" in out


def test_run_sim_short(capsys):
    assert main(SIM + ["run", "--speed", "2", "--duration", "2", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Tempo 2,0 km/h gesetzt." in out
    assert "STOP bestätigt" in out and "Band physisch prüfen" in out
    assert "begrenzt" not in out


def test_run_sim_global_limit_reports_clamp(capsys, tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n[limits]\nmax_speed_kmh = 8\n', encoding="utf-8")
    assert main(["--config", str(cfg)] + SIM + ["run", "--speed", "10", "--incline", "1.5", "--duration", "1", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "begrenzt" in out and "global" in out
    assert "Tempo 8,0 km/h gesetzt." in out
    assert "Steigung 1,5 % gesetzt." in out


def test_run_invalid_speed_does_not_connect(capsys):
    assert main(SIM + ["run", "--speed", "0.2", "--yes"]) == 2
    out = capsys.readouterr().out
    assert "Mindesttempo" in out and "Verbinde" not in out


def test_config_error_returns_2(tmp_path, capsys):
    p = tmp_path / "c.toml"
    p.write_text("[limits]\nmax_speed_kmh = 99\n", encoding="utf-8")
    assert main(["--config", str(p), "--sim", "status"]) == 2
    assert "Konfigurationsfehler" in capsys.readouterr().out


def test_scan_sim(capsys):
    assert main(["--sim", "scan"]) == 0
    assert "MyRun SIM" in capsys.readouterr().out


def test_ctrl_c_during_run_stops_belt():
    p = subprocess.Popen([sys.executable, "-m", "myrun_training.cli", "--sim", "--time-scale", "30",
                          "run", "--speed", "2", "--yes"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = ""
    t0 = time.monotonic()
    buf = []
    # warten, bis das Band läuft (Ausgabe "Tempo ... gesetzt"), dann SIGINT
    import os
    import select
    fd = p.stdout.fileno()
    while time.monotonic() - t0 < 15:
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            chunk = os.read(fd, 4096).decode()
            buf.append(chunk)
            if "gesetzt." in "".join(buf):
                break
    p.send_signal(signal.SIGINT)
    rest, _ = p.communicate(timeout=15)
    out = "".join(buf) + rest
    assert p.returncode == 130, out
    assert "Strg+C" in out and "STOP bestätigt" in out
