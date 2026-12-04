# SPDX-License-Identifier: EUPL-1.2
"""Startablauf, Menü, Einstellungen und Weiterleitungen: Logiktests (Node) und Verdrahtung (statisch)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def test_startablauf_logic_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run(
        [node, "--test", str(ROOT / "tests" / "startablauf.test.mjs")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_app_navigation_routes_and_wiring():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "resolveRoute" in app
    assert "confirm(" not in app
    assert "start: () => import('./pages/start.js')" in app
    assert "einstellungen: () => import('./pages/settings.js')" in app

    nav_match = re.search(r"const NAV = \{(.*?)\};", app, re.DOTALL)
    assert nav_match, "NAV nicht gefunden"
    entries = {
        quoted or bare: label
        for quoted, bare, label in re.findall(r"(?:'([^']+)'|\b(\w+)):\s*'([^']+)'", nav_match.group(1))
    }
    assert entries == {
        "start": "Training", "live": "Live", "3d": "Strecke 3D", "historie": "Historie",
        "kalender": "Kalender", "bibliothek": "Bibliothek", "karte": "Inselkarte",
        "einstellungen": "Einstellungen",
    }

    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'class="brand" href="#/start"' in html


def test_settings_page_and_auto3d_wiring():
    settings = (STATIC / "pages" / "settings.js").read_text(encoding="utf-8")
    assert "import('./users.js')" in settings
    assert "import('./treadmill.js')" in settings
    assert "#/einstellungen/nutzer" in settings
    assert "#/einstellungen/geraete" in settings

    auto3d = (STATIC / "auto-3d.js").read_text(encoding="utf-8")
    assert "'start'" in auto3d


def test_internal_links_point_to_start_and_settings():
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "#/einstellungen/nutzer" in live
    assert "#/start?${new URLSearchParams({ user: s.user.id, ready: '1' })}" in live
    assert "auf der Seite „Start“." in live
    assert "'#/start'" in live
    assert "#/training" not in live
    assert "#/nutzer" not in live

    library = (STATIC / "pages" / "library.js").read_text(encoding="utf-8")
    assert "#/start?workout=" in library
    assert "#/training" not in library
    assert "#/nutzer" not in library

    calendar = (STATIC / "pages" / "calendar.js").read_text(encoding="utf-8")
    assert "#/einstellungen/nutzer" in calendar
    assert "#/training" not in calendar
    assert "#/nutzer" not in calendar


def test_style_has_startablauf_and_settings_classes():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    for cls in (
        ".settings-tabs",
        ".start-steps",
        ".start-steps-list",
        ".start-step",
        ".start-cards",
        ".start-what-cards",
        ".start-card",
        ".start-badge",
        ".start-nav",
        ".start-device-grid",
        ".start-summary-list",
    ):
        assert cls in css, cls

