# SPDX-License-Identifier: EUPL-1.2
"""Strukturprüfung der Geisterdarstellung ohne Browser oder Netz."""
import re
from pathlib import Path


GHOST = Path(__file__).resolve().parents[1] / "src/myrun_training/web/static/3d/ghost.js"


def test_ghost_uses_existing_avatar_and_compensates_child_sign():
    source = GHOST.read_text(encoding="utf-8")
    assert re.search(r"createAvatar\(asset,\s*\{\s*ghost:\s*true\s*\}\)", source)
    assert re.search(r"avatar\.group\.add\(sign\.sprite\)", source)
    scale = re.search(r"avatar\.group\.scale\.setScalar\((\w+)\)", source)
    assert scale
    factor = re.escape(scale.group(1))
    assert re.search(r"sign\.sprite\.scale\.set\([^;]*?/\s*" + factor + r"\b[^;]*?/\s*" + factor + r"\b", source)
    assert re.search(r"sign\.sprite\.position\.y\s*=\s*[^;]+/\s*" + factor + r"\b", source)
    assert re.search(r"camera\.position\.distanceTo\(avatar\.group\.position\)", source)


def test_ghost_adds_no_network_or_render_calls():
    source = GHOST.read_text(encoding="utf-8")
    source = re.sub(r"//[^\n]*|/\*[\s\S]*?\*/", "", source)
    assert "api." not in source
    assert not re.search(r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource)\s*\(", source)
    assert not re.search(r"\.render\s*\(", source)
