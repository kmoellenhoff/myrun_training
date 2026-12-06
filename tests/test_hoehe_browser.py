# SPDX-License-Identifier: EUPL-1.2
"""Höhenausgleich im Browser: 30-min-Bergauf-Workout im beschleunigten Simulator (nur mit Playwright/Chromium; sonst übersprungen)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_hoehe_browser(tmp_path):
    node, chromium = shutil.which("node"), os.environ.get("CHROMIUM")
    npm_root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip() if shutil.which("npm") else ""
    if not node or not chromium or not npm_root or not Path(npm_root, "playwright").exists():
        pytest.skip("Playwright/Chromium nicht vorhanden (CHROMIUM und globales playwright nötig)")
    env = {**os.environ, "NODE_PATH": npm_root, "TIME_SCALE": "20"}
    result = subprocess.run([node, str(ROOT / "tests/hoehe_browser_check.mjs"), str(tmp_path), "nachher"], capture_output=True, text=True, timeout=900, env=env, cwd=ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "hoehe browser ok" in result.stdout
