# SPDX-License-Identifier: EUPL-1.2
"""H2: lokal ausgeliefertes HUD und lesende Einbindung in die 3D-Seite."""

import re

import pytest
from test_web_ui import client  # noqa: F401

from myrun_training.web.app import STATIC_DIR


@pytest.mark.parametrize(("asset", "media_type"), [("hud.js", "javascript"), ("hud.css", "text/css")])
def test_hud_assets_served(client, asset, media_type):
    response = client.get(f"/3d/{asset}")
    assert response.status_code == 200
    assert media_type in response.headers["content-type"]
    assert response.text == (STATIC_DIR / "3d" / asset).read_text(encoding="utf-8")


@pytest.mark.parametrize("asset", ["3d/hud.js", "3d/hud.css", "pages/scene3d.js"])
def test_hud_uses_local_resources_and_safe_dom(asset):
    source = (STATIC_DIR / asset).read_text(encoding="utf-8")
    assert not re.search(r"https?://|['\"`]//|url\(\s*//", source)
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert sink not in source


def test_hud_module_has_no_renderer_or_control_dependency():
    source = (STATIC_DIR / "3d/hud.js").read_text(encoding="utf-8")
    assert re.search(r"\bexport\s+function\s+createHud\s*\(", source)
    for name in ("update", "dispose"):
        assert re.search(rf"\b{name}\b", source)
    css = (STATIC_DIR / "3d/hud.css").read_text(encoding="utf-8")
    assert ".s3d-hud" in css

    for asset in ("3d/hud.js", "pages/scene3d.js"):
        script = (STATIC_DIR / asset).read_text(encoding="utf-8")
        if asset == "pages/scene3d.js":     # H5/H6: nur den Kurs lesen, H11: nur die Wegwahl senden (siehe test_web_ui)
            for allowed in ("'../api.js'", "api.course3dById(", "api.course3d(", "api.routeChoice(", "api.turnAround("):
                script = script.replace(allowed, "")
        for entry in ("api.", "/api/", "fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "navigator.bluetooth"):
            assert entry not in script, asset
    assert "../vendor/three/" not in source and "engine.js" not in source
    assert not re.search(r"getContext\(\s*['\"]webgl", source, re.IGNORECASE)


def test_scene_subscribes_to_existing_context_and_keeps_global_stop():
    scene = (STATIC_DIR / "pages/scene3d.js").read_text(encoding="utf-8")
    assert "../3d/hud.js" in scene and "../3d/hud.css" in scene
    assert "...ctx.snap" in scene and "link_status: ctx.link" in scene and "ctx.on(paintHud)" in scene
    assert "unsubHud()" in scene and "hud.dispose()" in scene
    assert "createHud(box, { showStop: false })" in scene
    assert 'id="stop"' in (STATIC_DIR / "index.html").read_text(encoding="utf-8")
