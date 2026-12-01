# SPDX-License-Identifier: EUPL-1.2
"""Automatisch zur 3D-Ansicht beim Trainingsstart: Regeln (Node) und Verdrahtung in der Oberfläche (statisch)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def test_auto_3d_rules_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([node, "--test", str(ROOT / "tests" / "auto3d.test.mjs")], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr


def test_auto_3d_wiring_and_profile_switch_are_present():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "createAuto3d" in app and "auto3d.update(c.snap)" in app and "'#/3d'" in app
    users = (STATIC / "pages" / "users.js").read_text(encoding="utf-8")
    assert "auto-3d-on-start" in users and "Beim Trainingsstart automatisch zur 3D-Ansicht" in users
    assert "auto_3d_on_start: auto3d.checked" in users
