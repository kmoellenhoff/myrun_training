# SPDX-License-Identifier: EUPL-1.2
"""Höhenausgleich bei „Weg folgt Band“: langes Bergauf-Workout mit den echten Modulen (Zusatzhöhe, Kamera über Grund, keine Steilwand)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from myrun_training.courses import catalog

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/myrun_training/web/static"
FOLLOW_COURSES = ("klaus_island_follow", "vulkaninsel_follow", "lagunen_atoll_follow", "nebelinsel_follow")


def test_hoehenausgleich_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    shutil.copytree(STATIC, tmp_path / "static")
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    courses = {cid: catalog.get_course(cid) for cid in FOLLOW_COURSES}
    (tmp_path / "courses.json").write_text(json.dumps(courses), encoding="utf-8")
    for name in ("weggabel_gelaende_check.mjs", "hoehe_probe.mjs"):
        shutil.copyfile(ROOT / "tests" / name, tmp_path / name)
    result = subprocess.run([node, str(tmp_path / "hoehe_probe.mjs"), str(tmp_path / "courses.json"), "assert"],
                            capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "hoehe ok" in result.stdout
