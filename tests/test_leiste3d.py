# SPDX-License-Identifier: EUPL-1.2
"""3D-Bedienleiste, Statusanzeigen, ERG-Knopf und Minikarte: Node-Logiktests und statische Verdrahtung."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_web_ui import client  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


@pytest.mark.parametrize("test_file", ["leiste3d_logic.test.mjs", "minimap.test.mjs"])
def test_node_logic_suites(test_file):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([node, "--test", str(ROOT / "tests" / test_file)], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize("asset", ["erg-ui.js", "3d/toolbar_model.js", "3d/minimap_model.js", "3d/minimap.js"])
def test_new_assets_served_and_safe(client, asset):
    response = client.get(f"/{asset}")
    assert response.status_code == 200, asset
    assert "javascript" in response.headers["content-type"]
    source = (STATIC / asset).read_text(encoding="utf-8")
    assert response.text == source
    assert not re.search(r"https?://|['\"`]//|url\(\s*//", source)
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert sink not in source
    if asset.startswith("3d/"):
        for forbidden in ("api.", "/api/", "fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon"):
            assert forbidden not in source, asset


def test_shared_erg_control_requires_confirmation_and_is_reused():
    erg = (STATIC / "erg-ui.js").read_text(encoding="utf-8")
    assert "export function renderErgConfirm" in erg
    assert "export function createErgControl" in erg
    assert "api.erg(false)" in erg and "api.erg(true)" in erg
    assert "Niemand ungesichert auf dem Band?" in erg
    assert "ERG einschalten" in erg and "Abbrechen" in erg
    # Beide Ansichten nutzen denselben Baustein statt einer Kopie
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    scene = (STATIC / "pages" / "scene3d.js").read_text(encoding="utf-8")
    assert "createErgControl" in live and "../erg-ui.js" in live
    assert "createErgControl" in scene and "../erg-ui.js" in scene
    assert "api.erg(" not in scene


def test_3d_leiste_wiring_and_styles():
    scene = (STATIC / "pages" / "scene3d.js").read_text(encoding="utf-8")
    assert "createToolbarTimer" in scene and "createMinimap" in scene
    assert "startIslandSwitch(tools)" in scene
    assert "startErg(box, tools)" in scene
    assert "startMinimap(box, tools)" in scene
    assert "startToolbarAutoHide(box, tools)" in scene
    assert "KEY_MINIMAP" in scene and "hud.revealStatus" in scene

    hud_js = (STATIC / "3d" / "hud.js").read_text(encoding="utf-8")
    assert "createStatusVisibility" in hud_js and "revealStatus" in hud_js and "is-faded" in hud_js

    hud_css = (STATIC / "3d" / "hud.css").read_text(encoding="utf-8")
    assert "text-shadow:" in hud_css and ".s3d-hud-badge.is-faded" in hud_css
    assert ".s3d-minimap" in hud_css and ".s3d-erg-confirm" in hud_css and ".s3d-island-panel" in hud_css

    style_css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert ".s3d-tools.is-hidden" in style_css and "pointer-events: none" in style_css
    assert "transition: opacity" in style_css
