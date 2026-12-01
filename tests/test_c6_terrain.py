# SPDX-License-Identifier: EUPL-1.2
"""C6: Gelände folgt dem Weg bei „Weg folgt Band“ – Node-Prüfung der Korridor-Logik und statische Absicherung der Kulisse."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from myrun_training.courses import catalog

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/myrun_training/web/static"


def test_corridor_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    shutil.copytree(STATIC, tmp_path / "static")
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    (tmp_path / "klaus_follow.json").write_text(json.dumps(catalog.get_course("klaus_island_follow")), encoding="utf-8")
    (tmp_path / "klaus_scenery.json").write_text(json.dumps(catalog.get_course("klaus_island")), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("c6_corridor_check.mjs"), tmp_path / "check.mjs")
    result = subprocess.run([node, str(tmp_path / "check.mjs")], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


def test_scenery_only_follow_gets_corridor():
    src = (STATIC / "3d/scenery.js").read_text(encoding="utf-8")
    assert "liveTerrainEnabled(model" in src
    assert "providerBranches = followTerrain ? null : branchIndex" in src      # Kulisse: Abzweig-Index wie bisher
    assert "if (followTerrain) {" in src
    assert "adaptive: model.follow" in src


def test_live_terrain_pure():
    src = (STATIC / "3d/live_terrain.js").read_text(encoding="utf-8")
    for bad in ("api.", "fetch(", "WebSocket", "THREE"):
        assert bad not in src
