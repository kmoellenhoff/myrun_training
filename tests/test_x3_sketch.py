# SPDX-License-Identifier: EUPL-1.2
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fitdata import START, synthetic_run
from test_h16a import run_of
from myrun_training.history import HistoryStore
from myrun_training.images import _course_sketch
from myrun_training.courses.geomap import geo_track_for_choice


class CanvasRecorder:
    def __init__(self):
        self.lines, self.polys = [], []
    def rect(self, *a, **kw): pass
    def line(self, pts, fill, width=1): self.lines.append((pts, fill))
    def poly(self, pts, fill): self.polys.append(pts)
    def ellipse(self, *a, **kw): pass
    def text(self, *a, **kw): pass


def test_pillow_open_and_archipelago_outlines():
    open_course = {"outline": [[0, 0], [100, 100], [200, 0]], "closed": False, "name": "Offen"}
    run = {"points": [[0, 0], [50, 50], [100, 100]]}
    c = CanvasRecorder()
    _course_sketch(c, (0, 0, 400, 300), open_course, run)
    assert not c.polys and all(line[0] != line[-1] for line, _ in c.lines)
    c = CanvasRecorder()
    arch = {**open_course, "closed": True, "outlines": [open_course["outline"], [[300, 0], [350, 50], [400, 0]]]}
    _course_sketch(c, (0, 0, 400, 300), arch, run)
    assert len(c.polys) == 2 and all(line[0] == line[-1] for line, _ in c.lines[:2])
    assert c.lines[-1][0][0] != c.lines[-1][0][-1]


def test_saved_archipelago_track_and_overview(tmp_path, monkeypatch):
    tracker = run_of("faehre_vulkaninsel").tracker
    tracker.advance(400)
    choice = {"kind": "island_fixed", "id": "klaus_island_archipel", "archipelago": "klaus_archipel", "route": tracker.summary(400)}
    summary, samples = synthetic_run()
    summary["course3d"] = choice
    running = [s for s in samples if s.get("state") == "running"]
    for i, sample in enumerate(running):
        sample["distance_m"] = 400 * i / max(1, len(running) - 1)
    hs = HistoryStore(tmp_path)
    rid = hs.save("anna", "test", START, summary, samples)
    tr = hs.track("anna", rid, max_points=30)
    geo = geo_track_for_choice(choice, 400)
    assert tr["closed"] is True and len(tr["outlines"]) == 2
    assert len(tr["points"]) <= 31
    assert tr["points"][-1] == pytest.approx(geo.local_at(400), abs=0.1)
    import myrun_training.images as images
    real = images.render_overview
    seen = []
    def capture(data, course, track):
        seen.append((course, track))
        return real(data, course, track)
    monkeypatch.setattr(images, "render_overview", capture)
    assert hs.make_images("anna", rid, "Anna")["state"] == "ok"
    assert seen[0][0]["outlines"] == tr["outlines"] and seen[0][1]["points"]


def test_svg_open_closed_and_archipelago():
    node = shutil.which("node")
    if not node:
        pytest.skip("node fehlt")
    path = Path(__file__).resolve().parents[1] / "src/myrun_training/web/static/course-map.js"
    script = '''
const fs = require('fs');
class Element { constructor(tag) { this.tag=tag; this.attrs={}; this.children=[]; } setAttribute(k,v) {this.attrs[k]=v;} append(...x) {this.children.push(...x);} }
global.document = {createElementNS: (_, tag) => new Element(tag)};
let source = fs.readFileSync(process.argv[1], 'utf8').replace('export function courseSketch', 'function courseSketch');
source += `\nconst pts=[[0,0],[100,100],[200,0]], run={points:[[0,0],[50,50],[100,100]]};\nconsole.log(JSON.stringify([courseSketch({points:pts,local:true,closed:false},run),courseSketch({points:pts,local:true,closed:true},run),courseSketch({points:pts,local:true,closed:true,outlines:[pts,[[300,0],[350,50],[400,0]]]},run)]));`;
eval(source);
'''
    svgs = json.loads(subprocess.check_output([node, '-e', script, str(path)], text=True))
    paths = [[x['attrs'] for x in svg['children'] if x['tag'] == 'path'] for svg in svgs]
    assert not paths[0][0]['d'].endswith('Z') and paths[0][0]['fill'] == 'none'
    assert paths[1][0]['d'].endswith('Z')
    assert all(p['d'].endswith('Z') for p in paths[2][:2])
    assert all(not p[-1]['d'].endswith('Z') for p in paths)


def test_saved_open_course_passes_closed_flag(tmp_path):
    summary, samples = synthetic_run()
    summary["course3d"] = {"kind": "workout_generated", "id": "workout_generated", "length_m": 1000, "seed": 42}
    hs = HistoryStore(tmp_path)
    rid = hs.save("anna", "offen", START, summary, samples)
    tr = hs.track("anna", rid, max_points=5)
    assert tr["closed"] is False and len(tr["points"]) <= 6
    assert tr["outline"][0] != tr["outline"][-1]
    assert hs.make_images("anna", rid, "Anna")["state"] == "ok"


def test_photo_map_uses_explicit_closed(monkeypatch):
    import myrun_training.photo_map as pm
    c = CanvasRecorder()
    monkeypatch.setattr(pm, "Canvas", lambda *a: c)
    c.png = lambda: b"png"
    track = {"coords": "local", "outline": [[0, 0], [100, 100], [0.1, 0]], "closed": False}
    pm.render_photo_map(track, [])
    assert not c.polys and c.lines[0][0][0] != c.lines[0][0][-1]
    c.lines.clear()
    pm.render_photo_map({**track, "closed": True}, [])
    assert len(c.polys) == 1 and c.lines[0][0][0] == c.lines[0][0][-1]
