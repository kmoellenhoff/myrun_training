# SPDX-License-Identifier: EUPL-1.2
"""Statische Prüfungen und Node-Tests für die Live-Trainingswerte (training-stats.js)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest
from test_web_ui import client  # noqa: F401


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def test_training_stats_module_is_pure_and_safe():
    path = STATIC / "training-stats.js"
    assert path.is_file()
    code = path.read_text(encoding="utf-8")
    for forbidden in ("innerHTML", "outerHTML", "document.", "window.", "fetch(", "api.", "http://", "https://"):
        assert forbidden not in code, f"{forbidden} darf in reinem Modul training-stats.js nicht vorkommen"


def test_training_stats_node_tests():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht installiert")
    res = subprocess.run([node, "--test", str(ROOT / "tests" / "training_stats.test.mjs")],
                         capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stdout + res.stderr


def test_hud_and_live_wire_training_stats():
    hud_js = (STATIC / "3d" / "hud.js").read_text(encoding="utf-8")
    assert "../training-stats.js" in hud_js
    assert "formatTrainingStats" in hud_js
    assert "s3d-hud-stats" in hud_js
    assert "s3d-hud-stats-compact" in hud_js

    hud_css = (STATIC / "3d" / "hud.css").read_text(encoding="utf-8")
    assert ".s3d-hud-stats" in hud_css
    assert ".s3d-hud-stats-compact" in hud_css

    live_js = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "../training-stats.js" in live_js
    assert "formatTrainingStats" in live_js
    assert "statcell" in live_js

    style_css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert ".val.statcell" in style_css


def test_training_stats_served(client):
    resp = client.get("/training-stats.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]
    assert resp.text == (STATIC / "training-stats.js").read_text(encoding="utf-8")
