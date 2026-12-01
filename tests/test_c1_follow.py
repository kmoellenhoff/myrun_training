# SPDX-License-Identifier: EUPL-1.2
"""C1: Live-Höhen und Objektanker mit den echten JavaScript-Modulen prüfen."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from myrun_training.courses import catalog


STATIC = Path(__file__).resolve().parents[1] / "src/myrun_training/web/static"


def test_live_network_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    shutil.copytree(STATIC, tmp_path / "static")
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    (tmp_path / "klaus_follow.json").write_text(json.dumps(catalog.get_course("klaus_island_follow")), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("c1_follow_check.mjs"), tmp_path / "check.mjs")
    result = subprocess.run([node, str(tmp_path / "check.mjs")], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_ground_anchors_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    shutil.copytree(STATIC / "3d", tmp_path / "static/3d")
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("c1_anchors_check.mjs"), tmp_path / "check.mjs")
    result = subprocess.run([node, str(tmp_path / "check.mjs")], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("course_id", "extended", "land", "deck"), [
    ("lagunen_atoll_follow", False, "ring_3", "steg_nord"),
    ("klaus_island_follow", True, "kueste_1b", "steg_ab"),
    ("klaus_island_follow", True, "kueste_6", "steg_ab_atoll"),
    ("vulkaninsel_follow", True, "kueste_1", "steg_ab"),
])
def test_fixed_crossings_node(tmp_path, course_id, extended, land, deck):
    from myrun_training.courses.archipelago import extend_course

    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    course = catalog.get_course(course_id)
    if extended:
        course = extend_course(course)
    shutil.copytree(STATIC, tmp_path / "static")
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    (tmp_path / "crossing.json").write_text(json.dumps(course), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("c1_deck_check.mjs"), tmp_path / "check.mjs")
    result = subprocess.run([node, str(tmp_path / "check.mjs"), land, deck], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
