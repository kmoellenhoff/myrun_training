# SPDX-License-Identifier: EUPL-1.2
"""Inselkarte 3D: Überhöhung nur über Optionen; die Laufansicht (ohne Optionen) bleibt gedeckelt und unverändert."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from myrun_training.courses import catalog

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")


def _node(script: str):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=90)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def course_file(tmp_path_factory):
    f = tmp_path_factory.mktemp("karte") / "course.json"
    f.write_text(json.dumps(catalog.get_course("klaus_island")), encoding="utf-8")
    return f


def _models(exag: float, course_file):
    url = (STATIC / "3d" / "terrain.js").as_uri()
    return _node(f"""
import {{ createPathModel }} from '{url}';
const course = JSON.parse((await import('fs')).readFileSync({json.dumps(str(course_file))}, 'utf8'));
const exag = {exag};
const f = (m) => ({{ factor: m.factor, maxY: m.maxY, minY: m.minDispY }});
console.log(JSON.stringify({{
  run: f(createPathModel(course, {{ exag, waterY: 0 }})),
  explicit90: f(createPathModel(course, {{ exag, waterY: 0, maxDisplayRange: 90 }})),
  open: f(createPathModel(course, {{ exag, waterY: 0, maxDisplayRange: Infinity }})),
}}));""")


def test_run_view_keeps_cap_and_factor_without_options(course_file):
    """Laufansicht (buildCourse ohne Optionen, exag 4 wie bisher): Deckel 90 m bleibt, Faktor unverändert."""
    prof = [p[1] for p in catalog.get_course("klaus_island")["elevation"]["profile"]]
    rng = max(prof) - min(prof)
    r = _models(4, course_file)
    assert rng * 4 > 90                                   # der Deckel greift auf Klaus Island
    assert r["run"]["factor"] == pytest.approx(90 / rng)
    assert r["run"] == r["explicit90"]
    assert r["run"]["maxY"] - 1.5 == pytest.approx(rng * r["run"]["factor"], abs=0.01)    # Höhenunterschied = Deckel (≤ 90 m)
    assert rng * r["run"]["factor"] <= 90.01


def test_map_option_lifts_cap(course_file):
    prof = [p[1] for p in catalog.get_course("klaus_island")["elevation"]["profile"]]
    rng = max(prof) - min(prof)
    r = _models(6, course_file)
    assert r["open"]["factor"] == 6 and r["run"]["factor"] < 2
    assert r["open"]["maxY"] - 1.5 == pytest.approx(rng * 6, abs=0.01)


def test_options_are_only_passed_by_the_island_map():
    """Nur die Inselkarte setzt maxDisplayRange/fineCell/waterSize; Laufansicht und andere Aufrufer nicht."""
    for path in STATIC.rglob("*.js"):
        if "vendor" in path.parts or path.name in ("islandmap.js", "scenery.js", "terrain.js"):
            continue
        assert not re.search(r"maxDisplayRange|fineCell|waterSize", path.read_text(encoding="utf-8")), path.name
    imap = (STATIC / "3d" / "islandmap.js").read_text(encoding="utf-8")
    assert "maxDisplayRange: Infinity" in imap and "fineCell" in imap and "EXAG_DEFAULT = 6" in imap
    scenery = (STATIC / "3d" / "scenery.js").read_text(encoding="utf-8")
    assert "opts.exag ?? 3" in scenery and "opts.maxDisplayRange != null" in scenery
    terrain = (STATIC / "3d" / "terrain.js").read_text(encoding="utf-8")
    assert "MAX_DISPLAY_RANGE_M = 90" in terrain and "maxDisplayRange = MAX_DISPLAY_RANGE_M" in terrain


def test_map_slider_is_remembered_with_guarded_storage():
    page = (STATIC / "pages" / "karte.js").read_text(encoding="utf-8")
    assert "myrun3d.karte.exag" in page and "Überhöhung" in page and "min: '1', max: '10'" in page
    assert "localStorage" not in page                      # nur über util.store (try/catch)
    util = (STATIC / "util.js").read_text(encoding="utf-8")
    assert "try {" in util[util.index("export function store"):]


def test_stadium_and_edge_models_follow_the_exaggeration(course_file):
    """Stadionfläche auf Höhe der Rundkante, Kantenmodelle mit demselben Faktor wie der Hauptweg."""
    course = catalog.get_course("klaus_island")
    url = (STATIC / "3d" / "terrain.js").as_uri()
    out = _node(f"""
import {{ createPathModel, createEdgeModel }} from '{url}';
const course = JSON.parse((await import('fs')).readFileSync({json.dumps(str(course_file))}, 'utf8'));
const res = {{}};
for (const [k, opt] of [['run', {{}}], ['map', {{ maxDisplayRange: Infinity }}]]) {{
  const main = createPathModel(course, {{ exag: k === 'map' ? 6 : 4, waterY: 0, ...opt }});
  const loop = course.network.edges.find((e) => e.id === course.scenery.stadium.loop_edge);
  const em = createEdgeModel(loop, main);
  res[k] = {{ f: main.factor, h0: em.hs[0], hl: em.hs[em.count - 1], alt: loop.elevation[0][1], expect: Math.max(main.minY, main.baseY + (loop.elevation[0][1] - main.pmin) * main.factor) }};
}}
console.log(JSON.stringify(res));""")
    for k in ("run", "map"):
        assert out[k]["h0"] == pytest.approx(out[k]["expect"], abs=0.01)
    assert out["map"]["f"] == 6 and out["run"]["f"] < 2
