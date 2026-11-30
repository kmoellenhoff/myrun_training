# SPDX-License-Identifier: EUPL-1.2
"""H17a/H17b: Piraten-Sportfest im Innenraum der 400-m-Bahn (Daten, Sicht-/Budgetregeln, reine Logik, Einbindung)."""

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from myrun_training.courses import track400 as t4
from myrun_training.courses.course3d import validate_course3d
from myrun_training.courses.track400 import generate_track400

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
HALF = t4._HALF_STRAIGHT_M
EDGE = t4._INNER_RADIUS_M          # Innenkante der Bahn
OBJECTS = generate_track400()["scenery"]["objects"]
NODE = shutil.which("node")


def _axis_dist(x: float, y: float) -> float:
    return math.hypot(max(abs(x) - HALF, 0.0), y)


def _rect(ob: dict) -> list[tuple[float, float]]:
    """Ecken des Grundrisses (lokal x/z, Drehung rot, Maßstab) in Kurskoordinaten."""
    _, hx, hz = t4.INTERIOR_DIMS[ob["type"]]
    s, r = ob["scale"], ob["rot"]
    pts = []
    for lx, lz in ((-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz)):
        lx, lz = lx * s, lz * s
        pts.append((ob["x"] + lx * math.cos(r) + lz * math.sin(r), ob["y"] + lx * math.sin(r) - lz * math.cos(r)))
    return pts


def _outline(ob: dict, per_edge: int = 12) -> list[tuple[float, float]]:
    c = _rect(ob)
    return [(a[0] + (b[0] - a[0]) * k / per_edge, a[1] + (b[1] - a[1]) * k / per_edge)
            for a, b in zip(c, c[1:] + c[:1]) for k in range(per_edge)]


def _height(ob: dict) -> float:
    return t4.INTERIOR_DIMS[ob["type"]][0] * ob["scale"]


def test_objects_deterministic_known_and_valid():
    a, b = generate_track400(), generate_track400()
    assert a == b and a["scenery"]["objects"] == b["scenery"]["objects"]
    validate_course3d(a)
    assert {o["type"] for o in OBJECTS} <= set(t4.INTERIOR_DIMS)
    types = {o["type"] for o in OBJECTS}
    for needed in ("monkey_statue_5", "map_decal", "pirate_ship", "shot_ring", "hammer_cage", "javelin_runway", "harpoon",
                   "barrel", "water_pit", "duck", "plank", "kraken", "sand_pit", "chest", "shovel", "wheelbarrow",
                   "dig_flag", "cannon", "hammock", "pirate_npc", "bottle", "palm"):
        assert needed in types, needed
    assert 4 <= sum(o["type"] == "chest" for o in OBJECTS) and sum(o["type"] == "cannon" for o in OBJECTS) == 2
    assert sum(o["type"] == "monkey_statue_5" for o in OBJECTS) == 1 and next(o for o in OBJECTS if o["type"] == "monkey_statue_5")["scale"] == 2.5


def test_budget_object_count():
    assert len(OBJECTS) <= t4.INTERIOR_OBJECT_BUDGET


def test_everything_inside_infield_and_nothing_on_the_track():
    for ob in OBJECTS:
        worst = max(_axis_dist(x, y) for x, y in _outline(ob))
        assert worst <= t4.LAWN_RADIUS_M - 0.2, (ob["type"], ob["x"], ob["y"], worst)


def test_sight_strip_and_tall_objects_keep_their_distance():
    for ob in OBJECTS:
        clearance = EDGE - max(_axis_dist(x, y) for x, y in _outline(ob))
        h = _height(ob)
        if h > t4.SIGHT_MAX_HEIGHT_M:
            assert clearance >= t4.SIGHT_STRIP_M, (ob["type"], clearance)
        if h >= t4.TALL_HEIGHT_M:
            assert clearance >= t4.TALL_CLEARANCE_M, (ob["type"], clearance)


def _overlap(a: list, b: list, margin: float = 0.3) -> bool:
    for poly in (a, b):
        for p, q in zip(poly, poly[1:] + poly[:1]):
            nx, ny = -(q[1] - p[1]), q[0] - p[0]
            n = math.hypot(nx, ny)
            nx, ny = nx / n, ny / n
            pa = [nx * x + ny * y for x, y in a]
            pb = [nx * x + ny * y for x, y in b]
            if max(pa) + margin < min(pb) or max(pb) + margin < min(pa):
                return False
    return True


def test_large_objects_do_not_overlap():
    big = {"monkey_statue_5", "pirate_ship", "hammer_cage", "hammock", "shot_ring", "cannon", "water_pit", "sand_pit",
           "javelin_runway", "palm", "chest"}
    items = [o for o in OBJECTS if o["type"] in big and not o.get("buried")]
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            assert not _overlap(_rect(a), _rect(b)), (a["type"], b["type"])


def test_chests_at_every_100m_and_duck_spot_zero_in_pit():
    rim = [o for o in OBJECTS if o["type"] == "chest" and not o.get("buried")]
    assert len(rim) == 4
    pit = next(o for o in OBJECTS if o["type"] == "water_pit")
    duck = next(o for o in OBJECTS if o["type"] == "duck")
    assert (duck["x"], duck["y"]) == (pit["x"] + t4.DUCK_SPOTS[0][0], pit["y"] + t4.DUCK_SPOTS[0][1])
    assert len(t4.DUCK_SPOTS) == 5 and pit["rot"] == 0
    ship = next(o for o in OBJECTS if o["type"] == "pirate_ship")
    assert ship["y"] > 0                                  # Gegengerade
    assert all(o["y"] < 0 for o in OBJECTS if o["type"] in ("shot_ring", "hammer_cage", "javelin_runway", "cannon"))   # Zielgerade
    assert next(o for o in OBJECTS if o["type"] == "water_pit")["x"] > 0 > next(o for o in OBJECTS if o["type"] == "sand_pit")["x"]


def test_other_courses_untouched():
    other = generate_track400()
    assert other["kind"] == "track_400" and other["length_m"] == 400.0 and other["scenery"]["theme"] == "stadium"
    from myrun_training.courses import island3d
    assert not any(o["type"] in t4.INTERIOR_DIMS and o["type"] not in ("palm", "chest", "duck", "monkey_statue_5", "bar")
                   for o in island3d.__dict__.get("generate_island", lambda: {"scenery": {"objects": []}})()["scenery"]["objects"]
                   ) if hasattr(island3d, "generate_island") else True


# ------------------------------------------------------------------ statische Prüfungen
def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_new_modules_are_pure_display_and_wired():
    for name in ("3d/stadium_props.js", "3d/stadium_fun.js"):
        txt = _read(name)
        assert "api." not in txt and "fetch(" not in txt and "WebSocket" not in txt and "innerHTML" not in txt, name
        assert not re.search(r"https?://", txt), name
    scenery, view = _read("3d/scenery.js"), _read("3d/view.js")
    assert "// ===== H17 Anfang" in scenery and "// ===== H17 Ende" in scenery and "buildStadiumInfield" in scenery
    assert "createStadiumFun" in scenery and "stadiumFun" in view and "// ===== H17 Anfang" in view
    props = _read("3d/stadium_props.js")
    assert "export function buildStadiumInfield" in props and "InstancedMesh" in props
    for t in ("monkey_statue_5", "map_decal", "pirate_ship", "shot_ring", "hammer_cage", "javelin_runway", "harpoon", "cannon",
              "water_pit", "kraken", "sand_pit", "wheelbarrow", "hammock", "pirate_npc", "bottle", "dig_flag", "cannonball_pile"):
        assert f"'{t}'" in props, t
    assert "Runde" in props and "LOW_TYPES" in props


# ------------------------------------------------------------------ Logik in Node
def _node(script: str, module: bool = True):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_fun_pure_logic_in_node():
    url = (STATIC / "3d" / "stadium_fun.js").as_uri()
    out = _node(f"""
import * as F from '{url}';
const r = {{
  km: [F.kmCrossed(990, 1003), F.kmCrossed(1003, 1010), F.kmCrossed(2990, 3003), F.kmCrossed(900, 3100), F.kmCrossed(1200, 800), F.kmCrossed(null, 1500), F.kmCrossed(999.9, 1000)],
  km_lap: [F.lapOf(1000), F.lapOf(1000) === 3, F.lapOf(0), F.lapOf(399.9), F.lapOf(400), F.lapOf(2500)],
  duck: [1, 2, 3, 4, 5, 6, 11].map((l) => F.duckSpotIndex(l)),
  step: [F.speedStepUp(8, 10), F.speedStepUp(10, 8), F.speedStepUp(8, 8), F.speedStepUp(null, 8)],
  chest: [F.chestShouldOpen(false, 5), F.chestShouldOpen(true, 80), F.chestShouldOpen(false, 80), F.chestShouldOpen(true, 200)],
  turn: [F.turnToward(0, 1, 0.1), F.turnToward(0, -1, 0.1), F.turnToward(3.0, -3.0, 0.5) > 3.0, F.turnToward(0, 0.05, 0.1)],
  glow: [F.glowLevel(-1), F.glowLevel(0), F.glowLevel(0.35) > 0.8, F.glowLevel(3) > 0.8, F.glowLevel(5.9) < 0.2, F.glowLevel(6)],
}};
console.log(JSON.stringify(r));""")
    assert out["km"] == [True, False, True, False, False, False, True]      # 990 → 1003 m = 2,5 Runden zählt; 2990 → 3003 m auch
    assert out["km_lap"] == [3, True, 1, 1, 2, 7]
    assert out["duck"][:5] == [0, 2, 4, 1, 3] and out["duck"][5] == 0 and len(set(out["duck"][:2])) == 2
    assert all(out["duck"][i] != out["duck"][i + 1] for i in range(4))
    assert out["step"] == [True, False, False, False]
    assert out["chest"] == [True, True, False, False]
    assert out["turn"][0] == pytest.approx(0.1) and out["turn"][1] == pytest.approx(-0.1) and out["turn"][2] and out["turn"][3] == pytest.approx(0.05)
    assert out["glow"] == [0, 0, True, True, True, 0]


def test_fun_reacts_to_snapshots_with_fake_parts_in_node():
    url = (STATIC / "3d" / "stadium_fun.js").as_uri()
    out = _node(f"""
import {{ createStadiumFun }} from '{url}';
const log = [];
const parts = {{
  statue: {{ yaw: 0, glow: 0, heads: [{{ center: {{ x: 0, z: 0 }}, pivot: {{ rotation: {{ y: 0 }} }} }}], setGlow(a) {{ this.glow = a; log.push(['glow', +a.toFixed(2)]); }} }},
  ship: {{ at: {{ x: 0, z: 0 }}, setLap(n) {{ log.push(['lap', n]); }} }},
  cannons: [{{ at: {{ x: 0, z: 0 }}, shoot() {{ log.push(['shot']); }} }}],
  duck: {{ obj: {{ position: {{ x: 0, y: 0, z: 0 }}, rotation: {{}} }}, baseY: 0, place(i) {{ log.push(['duck', i]); }} }},
  pirate: {{ at: {{ x: 0, z: 0 }}, pose(a) {{ log.push(['pirate', +a.toFixed(1)]); }} }},
}};
const snap = (d, step, kmh) => ({{ distance_m: d, step_index: step, current_step: {{ target_speed: {{ kmh }} }}, scene3d: {{ course_id: 'x' }} }});
const f = createStadiumFun(parts, {{ courseId: 'x', quality: 'hoch' }});
f.onSnapshot(snap(2480, 2, 10));              // erste Messung (Neuladen) -> nur Runde 7, keine Glut, kein Schuss
const first = log.slice(); log.length = 0;
f.onSnapshot(snap(2501, 2, 10));              // 2,5 km: Marke 2000 ist laengst vorbei, 2500 nicht gemeint -> keine Glut
f.onSnapshot(snap(2999, 2, 10)); f.onSnapshot(snap(3002, 2, 10));   // 3000 m
f.tick(0.5, 1, {{ x: 5, z: 5 }});
const glow = log.filter((e) => e[0] === 'glow').length > 0;
log.length = 0;
f.onSnapshot(snap(3010, 3, 12));              // Intervallwechsel mit hoeherem Tempo
f.tick(0.5, 2, {{ x: 5, z: 5 }});
const second = log.map((e) => e[0]);
const other = createStadiumFun(parts, {{ courseId: 'y', quality: 'hoch' }}); log.length = 0; other.onSnapshot(snap(5000, 1, 8));
console.log(JSON.stringify({{ first, glow, second, other: log.length, dbg: f.debug().dist }}));""")
    assert out["first"] == [["lap", 7], ["duck", 2]]      # 2480 m = Runde 7; Neuladen: keine Glut, kein Schuss
    assert out["glow"] is True and "shot" in out["second"] and "pirate" in out["second"]
    assert out["other"] == 0 and out["dbg"] == 3010


_BUILD = """
const proxy = () => new Proxy(function(){}, { get: (t, k) => (k === 'measureText' ? () => ({ width: 10 }) : k === Symbol.toPrimitive ? () => 0 : proxy()), apply: () => proxy(), set: () => true });
globalThis.document = { createElement: () => ({ width: 0, height: 0, getContext: () => proxy() }) };
const D = '%(dir)s/';
const { createProps } = await import(D + 'props.js');
const { createStadiumProps, buildStadiumInfield, STADIUM_TYPES } = await import(D + 'stadium_props.js');
const { THREE } = await import(D + 'engine.js');
const objects = %(objects)s;
const props = createProps('hoch', {});
const out = { dims: {}, stats: {}, low: null };
const sp = createStadiumProps(props, 'hoch');
for (const t of STADIUM_TYPES) {
  if (['cannonball_pile', 'cannonball', 'dig_flag', 'chest'].includes(t)) continue;
  const o = sp.make(t); o.updateMatrixWorld(true);
  const b = new THREE.Box3(); let any = false;
  o.traverse((m) => { if (m.isMesh && m.geometry) { m.geometry.computeBoundingBox(); const bb = m.geometry.boundingBox.clone().applyMatrix4(m.matrixWorld); if (any) b.union(bb); else { b.copy(bb); any = true; } } });
  out.dims[t] = [b.max.y, Math.max(Math.abs(b.min.x), b.max.x), Math.max(Math.abs(b.min.z), b.max.z)];
}
const hoch = buildStadiumInfield(props, { objects, quality: 'hoch' });
const low = buildStadiumInfield(props, { objects, quality: 'niedrig' });
out.stats = hoch.stats; out.low = low.stats;
out.parts = { statue: !!hoch.parts.statue, heads: hoch.parts.statue.heads.length, chests: hoch.parts.chests.count, cannons: hoch.parts.cannons.length, duck: !!hoch.parts.duck && hoch.parts.duck.spots.length, pirate: !!hoch.parts.pirate, ship: !!hoch.parts.ship };
out.lowParts = { statue: !!low.parts.statue, ship: !!low.parts.ship, chests: low.parts.chests.count, cannons: low.parts.cannons.length, pirate: !!low.parts.pirate };
console.log(JSON.stringify(out));
"""


def test_models_match_dimension_table_and_budget_in_node():
    script = _BUILD % {"dir": (STATIC / "3d").as_posix(), "objects": json.dumps(OBJECTS)}
    out = _node(script)
    for kind, (h, hx, hz) in out["dims"].items():
        th, thx, thz = t4.INTERIOR_DIMS[kind]
        assert h <= th + 0.05 and hx <= thx + 0.05 and hz <= thz + 0.05, (kind, (h, hx, hz), (th, thx, thz))
    assert out["stats"]["objects"] == len([o for o in OBJECTS if o["type"] != "palm"]) and len(OBJECTS) <= t4.INTERIOR_OBJECT_BUDGET   # Palmen: props.instanced
    print(out["stats"], out["low"])
    assert 5000 < out["stats"]["triangles"] < t4.INTERIOR_TRIANGLE_BUDGET
    assert out["parts"] == {"statue": True, "heads": 5, "chests": 5, "cannons": 2, "duck": 5, "pirate": True, "ship": True}
    # Stufe „niedrig“: nur Statue, Schiff, Truhen, Karte
    assert out["lowParts"] == {"statue": True, "ship": True, "chests": 5, "cannons": 0, "pirate": False}
    assert out["low"]["triangles"] < out["stats"]["triangles"] / 2
