# SPDX-License-Identifier: EUPL-1.2
"""Node-Prüfungen zum tabbezogenen Zwischenstand des Startablaufs."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_start_flow_resume_logic_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    result = subprocess.run(
        [node, "--test", str(ROOT / "tests" / "start-flow-resume.test.mjs")],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
