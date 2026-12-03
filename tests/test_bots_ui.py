# SPDX-License-Identifier: EUPL-1.2
"""Mitläufer (Bots): Rechenlogik (Node) und Verdrahtung in der Oberfläche (statisch). Reine Anzeige, nichts geht ans Band."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def read(rel: str) -> str:
    return (STATIC / rel).read_text(encoding="utf-8")


def test_bots_model_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([node, "--test", str(ROOT / "tests" / "bots_model.test.mjs")], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr


def test_model_is_pure_and_sends_nothing():
    src = read("3d/bots_model.js")
    for bad in ("import ", "THREE", "fetch(", "WebSocket", "api."):
        assert bad not in src
    ui = read("3d/bots.js")
    for bad in ("fetch(", "WebSocket", "api.", "request("):
        assert bad not in ui


def test_wiring_in_scene_live_and_api():
    assert "bots," in read("3d/motion.js") or "bots = null" in read("3d/motion.js")
    motion = read("3d/motion.js")
    assert "bots.update(snapshot, path, course)" in motion and "bots.update(null, path, course)" in motion and "bots.tick(dt, path," in motion
    view = read("3d/view.js")
    assert "createBots(engine" in view and "bots.dispose()" in view and "createFpsGuard" in view and "noteQualityChange" in view
    assert "userBots: (id, level) => request('PUT', `/api/users/${q(id)}/bots`, { level })" in read("api.js")
    live = read("pages/live.js")
    assert "createBotsCard()" in live and "botsCard.el" in live and "botsCard.dispose()" in live
    scene = read("pages/scene3d.js")
    assert "botsMenu({ up: true })" in scene and "tools.prepend(botsUi.el)" in scene and "stopBots();" in scene and "onBotsReduced" in scene
    ui = read("bots-ui.js")
    assert "Mitläufer (Bots)" in ui and "api.userBots(user.id, level)" in ui and "myrun.bots.open" in ui
    assert "pointer-events: none" in read("bots.css")


def test_avatar_options_keep_defaults():
    src = read("3d/avatar.js")
    assert "opts.tint" in src and "opts.castShadow !== false" in src
