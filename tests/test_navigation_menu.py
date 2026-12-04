# SPDX-License-Identifier: EUPL-1.2
"""Node-Prüfungen zur zustandsabhängigen Navigation."""

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, LimitsConfig, PathsConfig
from myrun_training.web.app import create_app

ROOT = Path(__file__).resolve().parent.parent


def test_navigation_menu_logic_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    result = subprocess.run(
        [node, "--test", str(ROOT / "tests" / "navigation-menu.test.mjs")],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_navigation_menu_module_is_served(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as client:
        response = client.get("/navigation-menu.js")
    assert response.status_code == 200
    assert "navigationMenu" in response.text
