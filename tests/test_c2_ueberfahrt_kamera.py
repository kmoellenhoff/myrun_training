# SPDX-License-Identifier: EUPL-1.2
"""C2: Kameraführung bei Steg und Überfahrt (3d/ferrycam.js, reine Funktionen) und statische Verdrahtung."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/myrun_training/web/static"


def test_ferrycam_node_tests():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    r = subprocess.run([node, "--test", str(ROOT / "tests/ferrycam.test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_ferrycam_verdrahtung_und_netzfrei():
    cam = (STATIC / "3d/ferrycam.js").read_text(encoding="utf-8")
    for verboten in ("api.", "fetch(", "WebSocket"):
        assert verboten not in cam
    assert "ferryShot" in (STATIC / "3d/motion.js").read_text(encoding="utf-8")
    assert "shot" in (STATIC / "3d/camera.js").read_text(encoding="utf-8")
    ferry = (STATIC / "3d/ferry.js").read_text(encoding="utf-8")
    assert "shotInfo" in ferry and "figureDrop" in ferry
