# SPDX-License-Identifier: EUPL-1.2
"""H17c: Piraten-Fans auf den Tribünen mit La-Ola-Welle, Papagei auf dem Flutlichtmast, Geisterschiff auf dem Meer
(reine Logik, Aufbau und Budget per Node, Einbindung in scenery.js)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")
D3 = (STATIC / "3d").as_posix()


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _node(script: str):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=180)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------------ statische Prüfungen
def test_h17c_is_wired_and_pure_display():
    for name in ("3d/stadium_props.js", "3d/stadium_fun.js"):
        txt = _read(name)
        assert "api." not in txt and "fetch(" not in txt and "WebSocket" not in txt and "innerHTML" not in txt, name
        assert not re.search(r"https?://", txt), name
    scenery, props = _read("3d/scenery.js"), _read("3d/props.js")
    assert scenery.count("// ===== H17c Anfang") >= 3 and scenery.count("// ===== H17c Ende") == scenery.count("// ===== H17c Anfang")
    assert "buildStadiumCrowd" in scenery and "buildGhostShip" in scenery and "findSeaSpot" in scenery
    assert "addStadiumH17c(" in scenery and scenery.count("addStadiumH17c(") >= 3          # Definition, Insel, track_400
    assert "userData.placements" in props
    sp = _read("3d/stadium_props.js")
    assert "export function buildStadiumCrowd" in sp and "export function buildGhostShip" in sp and "InstancedMesh" in sp
    fun = _read("3d/stadium_fun.js")
    assert "waveAge" in fun and "kmCrossed(st.dist, dist)) { st.glowAge = 0; st.waveAge = 0; }" in fun       # gleiche Auslösung wie die Affenaugen
    for name in ("3d/hud.js", "3d/engine.js", "3d/quality.js", "3d/avatar.js", "3d/ghost.js", "3d/motion.js"):
        assert "stadium_props" not in _read(name) and "buildStadiumCrowd" not in _read(name), name


# ------------------------------------------------------------------ reine Logik
def test_pure_logic_in_node():
    out = _node(f"""
import * as F from '{D3}/stadium_fun.js';
const L = F.TRACK_L, R = F.TRACK_R;
const us = [[0, 63], [42.2, 63], [60, 40], [100, 0], [60, -40], [0, -63], [-60, -40], [-100, 0], [-60, 40], [-40, 63]].map(([x, z]) => F.ringFraction(x, z));
const lv = (a, u) => F.waveLevel(a, u);
const ends = F.waveDuration();
const r = {{
  us, ends,
  inRange: us.every((u) => u >= 0 && u < 1),
  w: [lv(-1, 0.3), lv(0, 0), lv(0.575, 0), lv(1.3, 0), lv(F.WAVE.lapS * 0.5 + 0.575, 0.5), lv(F.WAVE.lapS * 0.5 + 0.575, 0.1), lv(F.WAVE.lapS * 1.5 + 0.575, 0.5), lv(ends + 1, 0.9)],
  jitter: F.waveLevel(0.575, 0, 0.5),
  act: [F.waveModuleActive(0.1, 0, 0.1), F.waveModuleActive(5, 0, 0.1), F.waveModuleActive(8.2, 0, 0.1), F.waveModuleActive(12, 0, 1), F.waveModuleActive(-1, 0, 1)],
  vis: [F.crowdVisible(false, 100), F.crowdVisible(true, 310), F.crowdVisible(false, 310), F.crowdVisible(true, 400), F.crowdVisible(false, 299)],
  seats: [F.seatSlots().length, F.seatSlots(0.66).length, F.seatSlots()[0], F.seatSlots().at(-1).row],
  parrot: [F.parrotPose(0.3).flapping, F.parrotPose(5).flapping, F.parrotPose(11.7).flapping, F.parrotPose(11.7).wing > 0, F.parrotPose(5).wing,
           Math.max(...Array.from({{ length: 400 }}, (_, i) => Math.abs(F.parrotPose(i * 0.05).nod))) > 0.1],
}};
const ground = (x, z) => (Math.hypot(x, z - 0) < 300 ? 3 : -5);       // Land bis 300 m, dahinter Meer
r.sea = [F.findSeaSpot(ground, 0, {{ dir: [0, 1], from: 215, to: 700, extra: 40 }}), F.findSeaSpot(() => 3, 0, {{ dir: [0, 1], from: 215, to: 700 }})];
console.log(JSON.stringify(r));""")
    assert out["inRange"]
    # Reihenfolge entlang der Laufrichtung ab der Ziellinie: Kurve 1, Gegengerade, Kurve 2, Zielgerade
    assert out["us"][1] > 0.99 or out["us"][1] < 0.01             # Ziellinie
    assert 0.0 < out["us"][3] < 0.3 and 0.3 < out["us"][5] < 0.5 and 0.6 < out["us"][7] < 0.7 and 0.85 < out["us"][0] < 0.95
    assert out["us"][3] < out["us"][5] < out["us"][7] < out["us"][0]
    w = out["w"]
    assert w[0] == 0 and w[1] == 0 and w[2] == pytest.approx(1.0) and w[3] == 0              # steht ~1 s, dann wieder sitzen
    assert w[4] == pytest.approx(1.0) and w[5] == 0 and w[6] == pytest.approx(1.0) and w[7] == 0    # zweite Runde der Welle, danach Ruhe
    assert 0 < out["jitter"] < 0.5                                   # Verzögerung verschiebt die Phase
    assert out["ends"] == pytest.approx(8 * 2 + 1.15 + 0.2)
    assert out["act"] == [True, False, True, True, False]
    assert out["vis"] == [True, True, False, False, True]
    assert out["seats"][0] == 12 * 25 and out["seats"][1] == 12 * 26 and out["seats"][3] == 11
    assert out["seats"][2]["x"] == pytest.approx(-8.4) and out["seats"][2]["y"] == pytest.approx(2.03)
    assert out["parrot"][:5] == [True, False, True, True, 0] and out["parrot"][5] is True
    near, none = out["sea"]
    assert near is not None and near["r"] == pytest.approx(340, abs=10) and none is None


def test_wave_starts_at_every_full_km_like_the_monkey_eyes():
    out = _node(f"""
import {{ createStadiumFun }} from '{D3}/stadium_fun.js';
const log = [];
const crowd = {{ center: {{ x: 0, z: 0 }}, setVisible(v) {{ log.push(['vis', v]); }}, setWave(a) {{ log.push(['wave', +a.toFixed(1)]); }} }};
const parrot = {{ at: {{ x: 90, z: 74 }}, pose(t) {{ log.push(['parrot']); }} }};
const ghost = {{ tick(t, f) {{ log.push(['ghost']); }} }};
const parts = {{ statue: {{ yaw: 0, glow: 0, heads: [], setGlow(a) {{ log.push(['glow']); }} }}, ship: {{ setLap() {{}} }}, cannons: [] }};
const snap = (d) => ({{ distance_m: d, step_index: 1, current_step: {{ target_speed: {{ kmh: 8 }} }}, scene3d: {{ course_id: 'x' }} }});
const f = createStadiumFun(parts, {{ courseId: 'x', quality: 'hoch' }});
f.addParts({{ crowd, parrot, ghost }});
f.onSnapshot(snap(990));                          // erste Messung: nichts
f.tick(0.5, 1, {{ x: 10, z: 10 }});
const before = log.filter((e) => e[0] === 'wave').length; log.length = 0;
f.onSnapshot(snap(1003));                         // 1 km (= 2,5 Runden): Welle
f.tick(0.5, 2, {{ x: 10, z: 10 }}); f.tick(0.5, 3, {{ x: 10, z: 10 }});
const waves = log.filter((e) => e[0] === 'wave').map((e) => e[1]);
const glowAlso = log.some((e) => e[0] === 'glow');
log.length = 0;
for (let t = 4; t < 25; t += 1) f.tick(1, t, {{ x: 10, z: 10 }});      // Welle läuft aus und setzt zurück
const tail = log.filter((e) => e[0] === 'wave').map((e) => e[1]);
log.length = 0;
f.tick(1, 30, {{ x: 900, z: 900 }});               // weit weg: Fans aus, Papagei steht still
const far = {{ vis: log.filter((e) => e[0] === 'vis').map((e) => e[1]), parrot: log.some((e) => e[0] === 'parrot') }};
const slow = createStadiumFun(parts, {{ courseId: 'x', quality: 'niedrig' }}); slow.addParts({{ crowd }}); log.length = 0;
slow.onSnapshot(snap(990)); slow.onSnapshot(snap(1003)); slow.tick(1, 1, {{ x: 0, z: 0 }});
console.log(JSON.stringify({{ before, waves, glowAlso, tailEnd: tail.at(-1), tailLen: tail.length, far, low: log.length }}));""")
    assert out["before"] == 0
    assert out["waves"][:2] == [0.5, 1.0] and out["glowAlso"] is True
    assert out["tailEnd"] == -1 and out["tailLen"] > 5
    assert out["far"] == {"vis": [False], "parrot": False}
    assert out["low"] == 0


# ------------------------------------------------------------------ Aufbau, Budget, Sitzplätze
_GLB = f"""
import fs from 'fs';
const proxy = () => new Proxy(function(){{}}, {{ get: (t, k) => (k === 'measureText' ? () => ({{ width: 10 }}) : k === Symbol.toPrimitive ? () => 0 : proxy()), apply: () => proxy(), set: () => true }});
globalThis.document = {{ createElement: () => ({{ width: 0, height: 0, getContext: () => proxy() }}) }};
const D = '{D3}/';
const {{ GLTFLoader }} = await import(D + '../vendor/three/loaders/GLTFLoader.js');
const {{ createProps }} = await import(D + 'props.js');
const SP = await import(D + 'stadium_props.js');
const F = await import(D + 'stadium_fun.js');
const buf = fs.readFileSync(D + 'assets/grandstand.glb');
const gltf = await new Promise((res, rej) => new GLTFLoader().parse(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), '', res, rej));
let geo; gltf.scene.traverse((o) => {{ if (o.isMesh) geo = o.geometry; }});
"""


def test_crowd_build_budget_and_seats_match_the_grandstand_model():
    out = _node(_GLB + """
// Sitzflächen (Scheitelfarbe der Sitze) im Modell: Höhe je Reihe
const g = geo.index ? geo.toNonIndexed() : geo, p = g.attributes.position, c = g.attributes.color, ys = new Set();
for (let i = 0; i < p.count; i += 3) {
  if (Math.abs(p.getY(i) - p.getY(i + 1)) < 1e-4 && Math.abs(p.getY(i) - p.getY(i + 2)) < 1e-4 && Math.abs(c.getX(i) - 0.03) < 0.02 && Math.abs(c.getZ(i) - 0.20) < 0.03 && p.getY(i) > 1) ys.add(+p.getY(i).toFixed(2));
}
const rows = [...ys].sort((a, b) => a - b);
const slots = F.seatSlots();
const props = createProps('hoch', { grandstand: geo });
const st = props.make('stadium', { y: 1.52, gate: true });
const stand = st.getObjectByName('grandstand');
const pl = stand.userData.placements;
const res = {};
for (const q of ['niedrig', 'mittel', 'hoch']) {
  const b = SP.buildStadiumCrowd({ placements: pl, y: 1.52, quality: q });
  const cr = b.parts.crowd;
  res[q] = { stats: b.stats, crowd: !!cr, parrot: !!b.parts.parrot, modules: cr ? cr.modules.length : 0, count: cr ? cr.count : 0,
    instanced: b.group.children.filter((o) => o.isInstancedMesh).length, vis: cr ? (cr.setVisible(false), b.group.visible) : null };
  if (cr && q === 'hoch') {
    cr.setWave(0.5); const mid = cr.modules.some((m) => m.dirty); cr.setWave(7.5); cr.setWave(-1);
    res.waveDirtyAfterEnd = cr.modules.some((m) => m.dirty); res.waveMid = mid;
    const m0 = cr.modules[0], i0 = m0.seats[0];
    res.seatY = [i0.py, 1.52 + F.SEAT_GRID.y0, m0.fans.instanceMatrix.array[13]];
    res.fits = cr.modules.every((m) => m.seats.every((s) => s.py >= 1.52 + 2.0 * 0.6 - 0.01 && s.py <= 1.52 + 8.6 * 1.13 + 0.01));
    res.maxBoundingR = Math.max(...cr.modules.map((m) => m.fans.boundingSphere.radius));
  }
  b.dispose();
}
const gh = SP.buildGhostShip();
res.ghost = gh.stats; res.ghostParts = Object.keys(gh.parts);
res.nPlacements = pl.length; res.rows = rows; res.slotsRows = slots.slice(0, 12 * 25).filter((s, i) => i % 25 === 0).map((s) => +s.y.toFixed(2));
console.log(JSON.stringify(res));""")
    assert out["nPlacements"] == 22                                     # 24 Module, zwei Lücken für Zufahrt und Rückweg
    assert out["rows"] == pytest.approx(out["slotsRows"], abs=0.03) and len(out["rows"]) == 12      # Sitzplätze liegen auf den Sitzen des Modells
    low, mid, hi = out["niedrig"], out["mittel"], out["hoch"]
    assert low["crowd"] is False and low["parrot"] is True and low["stats"]["fans"] == 0 and low["instanced"] == 0          # „niedrig“: nur Papagei, statisch
    assert mid["crowd"] and hi["crowd"] and mid["instanced"] >= 22 and hi["instanced"] <= 2 * 22          # ein (bzw. zwei) Instanznetz(e) je Modul
    assert 1500 < mid["count"] < hi["count"] < 6000
    assert hi["stats"]["triangles"] < 130_000 and mid["stats"]["triangles"] < 80_000                     # Budget Publikum
    assert out["waveMid"] is True and out["waveDirtyAfterEnd"] is False
    assert out["fits"] is True
    assert out["ghost"]["triangles"] < 1000 and out["ghostParts"] == ["ghost"]
