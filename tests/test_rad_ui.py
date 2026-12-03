# SPDX-License-Identifier: EUPL-1.2
"""Rad-Oberfläche: Logiktests (Node) und Reinheit von bike-ui-model.js."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def test_rad_ui_logic_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run(
        [node, "--test", str(ROOT / "tests" / "rad_ui.test.mjs")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_bike_ui_model_is_pure_es_module():
    src = (STATIC / "bike-ui-model.js").read_text(encoding="utf-8")
    for forbidden in ("window", "document", "fetch", "api.", "innerHTML", "insertAdjacentHTML", "WebSocket"):
        assert forbidden not in src, f"Verbotener Bezeichner in bike-ui-model.js: {forbidden}"
    assert not re.search(r"https?://", src), "Keine externen URLs in bike-ui-model.js erlaubt"
