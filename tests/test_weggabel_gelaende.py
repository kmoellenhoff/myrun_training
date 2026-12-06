# SPDX-License-Identifier: EUPL-1.2
"""Weggabeln im 3D-Gelände („Weg folgt Band“): Gelände liegt an keiner Gabel über dem Weg, Figur und Kamera stecken nicht im Boden.
Node-Prüfung mit den echten Modulen für alle Inselkurse mit Bandsteigung, alle Routen und mehrere Steigungsverläufe."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from myrun_training.courses import catalog

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/myrun_training/web/static"
FOLLOW_COURSES = ("klaus_island_follow", "vulkaninsel_follow", "lagunen_atoll_follow", "nebelinsel_follow")


def test_weggabel_gelaende_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    shutil.copytree(STATIC, tmp_path / "static")
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    courses = {cid: catalog.get_course(cid) for cid in FOLLOW_COURSES}
    (tmp_path / "courses.json").write_text(json.dumps(courses), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("weggabel_gelaende_check.mjs"), tmp_path / "check.mjs")
    result = subprocess.run([node, str(tmp_path / "check.mjs"), str(tmp_path / "courses.json")],
                            capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "weggabel ok" in result.stdout


def test_corridor_beachtet_hauptweg():
    src = (STATIC / "3d/scenery.js").read_text(encoding="utf-8")
    assert "main: model" in src            # Hauptweg zählt im Korridor mit (sonst Gelände über dem Weg an der Weggabel)
    live = (STATIC / "3d/live_terrain.js").read_text(encoding="utf-8")
    assert "models = models.concat([main])" in live      # Hauptweg ist Korridormodell (alle Anhebungen kommen aus dem Korridor)
    assert "flatReferenceModel(model)" in src            # Gelände-Anbieter sieht die Grundhöhe
