# SPDX-License-Identifier: EUPL-1.2
"""Auslieferung und Verdrahtung des Editors und der Schrittanzeige."""

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, LimitsConfig, PathsConfig
from myrun_training.web.app import STATIC_DIR, create_app

ROOT = Path(__file__).resolve().parent.parent


def test_editor_and_step_modules_are_served(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as client:
        for path in ("pages/editor.js", "editor-model.js", "editor-presets.js", "editor-pace.js", "workout-steps.js"):
            response = client.get("/" + path)
            assert response.status_code == 200, path
            assert len(response.content) > 100, path


def test_editor_uses_recursive_model_and_depth_limit():
    editor = (STATIC_DIR / "pages/editor.js").read_text(encoding="utf-8")
    assert "from '../editor-model.js'" in editor
    for token in ("mapBlocks(", "moveBlock(", "MAX_REPEAT_DEPTH", "+ Wiederholung in Wiederholung"):
        assert token in editor, token


def test_live_and_3d_use_step_display_module():
    for path in ("pages/live.js", "3d/hud.js"):
        source = (STATIC_DIR / path).read_text(encoding="utf-8")
        assert "from '../workout-steps.js'" in source, path
        for token in ("formatStepLabel(", "formatWorkoutRemaining(", "selectUpcomingSteps("):
            assert token in source, (path, token)


def test_editor_model_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    result = subprocess.run([node, "--test", str(ROOT / "tests/editor-model.test.mjs")],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def test_absolute_pace_preview_returns_resolved_ramp(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as client:
        user = {"id": "test", "name": "Test", "ref_paces": {"10k": "6:00"}}
        assert client.post("/api/users", json=user).status_code == 201
        draft = {"name": "Pace", "sport": "run", "blocks": [{"label": "Rampe", "duration_s": 120,
                 "speed_mode": "pace_absolute", "pace_s_per_km_start": 301, "pace_s_per_km_end": 400}]}
        response = client.post("/api/workouts/validate", params={"user": "test"}, json=draft)
    assert response.status_code == 200
    result = response.json()
    assert result["valid"] is True
    step, = result["steps"]
    assert (step["speed_start_kmh"], step["speed_end_kmh"]) == (12.0, 9.0)
    assert result["summary"]["total_est_duration_s"] == 120
