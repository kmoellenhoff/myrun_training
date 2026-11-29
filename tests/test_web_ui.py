# SPDX-License-Identifier: EUPL-1.2
"""Statische Weboberfläche: Dateien werden ausgeliefert, keine externen Ressourcen, kein innerHTML."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, LimitsConfig, PathsConfig
from myrun_training.web.app import STATIC_DIR, create_app

FILES = ["index.html", "app.js", "api.js", "ws.js", "style.css", "util.js", "chart.js", "sound.js", "ctx.js", "observe.js",
         "pages/live.js", "pages/training.js", "pages/calendar.js", "pages/library.js", "pages/editor.js", "pages/history.js",
         "pages/users.js", "pages/treadmill.js",
         "vendor/uplot/uPlot.iife.min.js", "vendor/uplot/uPlot.min.css", "vendor/uplot/LICENSE"]


@pytest.fixture
def client(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig(phase0_lock=True))
    with TestClient(create_app(cfg, sim=True)) as c:
        yield c


def test_root_is_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert 'id="stop"' in r.text and "Not-Stopp-Schlüssel" in r.text


@pytest.mark.parametrize("name", FILES)
def test_static_files_served(client, name):
    r = client.get("/" + name)
    assert r.status_code == 200, name
    assert len(r.content) > 100


def test_index_has_no_external_urls():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://", html)
    for line in re.findall(r"""(?:src|href)=["']([^"']+)["']""", html):
        assert not line.startswith(("http:", "https:", "//")), line


def test_own_sources_load_nothing_from_internet():
    for p in list(STATIC_DIR.glob("*.js")) + list(STATIC_DIR.glob("pages/*.js")) + [STATIC_DIR / "style.css"]:
        txt = p.read_text(encoding="utf-8")
        assert not re.search(r"https?://", txt), p.name
        assert "innerHTML" not in txt and "insertAdjacentHTML" not in txt and "document.write" not in txt, p.name


def test_license_present():
    assert "MIT License" in (Path(STATIC_DIR) / "vendor/uplot/LICENSE").read_text(encoding="utf-8")


def test_stop_and_start_confirmation_wired():
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    api_js = (STATIC_DIR / "api.js").read_text(encoding="utf-8")
    assert "/api/stop" in api_js and "confirm(" not in app_js         # STOP nie hinter einem Dialog
    assert "confirm: true" in api_js
