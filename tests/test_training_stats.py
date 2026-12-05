# SPDX-License-Identifier: EUPL-1.2
"""Statische Prüfungen und Node-Tests für die Live-Trainingswerte (training-stats.js)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest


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
