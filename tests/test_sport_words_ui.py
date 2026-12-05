# SPDX-License-Identifier: EUPL-1.2
"""Sportabhängige Texte in Geist, Liveansicht und Historie."""

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, LimitsConfig, PathsConfig
from myrun_training.web.app import STATIC_DIR, create_app

ROOT = Path(__file__).resolve().parent.parent


def test_sport_words_module_is_served(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as client:
        response = client.get("/sport-words.js")
        assert response.status_code == 200 and "sportWords" in response.text


def test_sport_words_are_wired_to_known_sport():
    for path in ("ghost-ui.js", "pages/live.js", "pages/history.js"):
        source = (STATIC_DIR / path).read_text(encoding="utf-8")
        assert "sport-words.js" in source and "sportWords(" in source, path
    ghost = (STATIC_DIR / "ghost-ui.js").read_text(encoding="utf-8")
    assert "sportWords(sportOf())" in ghost
    live = (STATIC_DIR / "pages/live.js").read_text(encoding="utf-8")
    assert ".saved" in live and ".continue" in live


def test_sport_words_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    result = subprocess.run([node, "--test", str(ROOT / "tests/sport-words.test.mjs")],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
