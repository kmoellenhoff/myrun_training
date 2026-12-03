# SPDX-License-Identifier: EUPL-1.2
"""H13: Sprüche (Papagei) und Laufduell (Geisterkapitän): Spruchsammlung, reine Logik in Node, Einbindung (nur Anzeige)."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")
REQUIRED = ["start", "km", "interval_start_hard", "interval_held", "interval_missed", "ghost_overtaken_by_you",
            "ghost_overtakes_you", "ghost_gap_grows", "ghost_gap_shrinks", "you_gap_grows", "ghost_finished", "finish", "pause", "resume",
            "stadium", "summit", "crater", "lava", "lagoon_deck", "dolphin_bay", "bridge", "ferry",
            "mist_boat", "fireflies", "ghost_bay", "beacon"]
KNOWN_PLACEHOLDERS = {"gap_m", "gap_s", "km", "kmh"}
# Geschützte Namen und Zitate-Stichworte (Leitfaden docs/3D_THEMEN.md), als ganze Wörter
FORBIDDEN = ["monkey", "island", "guybrush", "threepwood", "lechuck", "elaine", "stan", "murray", "melee", "scumm", "kampfst", "kämpfst",
             "dreiköpfig", "dreikoepfig", "kuh", "bauer", "ellenlang"]
JSON_FILE = STATIC / "3d" / "sprueche.json"
JS_FILE = STATIC / "3d" / "sprueche.js"


def _data() -> dict:
    return json.loads(JSON_FILE.read_text(encoding="utf-8"))


def _write_js() -> None:      # `python tests/test_h13.py --write` erzeugt sprueche.js aus sprueche.json
    text = json.dumps(_data(), ensure_ascii=False, indent=1)
    JS_FILE.write_text("// Gleicher Inhalt wie sprueche.json (die Datei zur Pflege). Dateien unter 3d/ laden nichts per Netz, deshalb als Modul.\n"
                       "// Erzeugen: python tests/test_h13.py --write (der Test prüft die Gleichheit).\n"
                       f"export default {text};\n", encoding="utf-8")


def _node(script: str):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------------ Spruchsammlung
def test_json_valid_with_required_categories():
    d = _data()
    assert d["version"] == 1
    cats = d["categories"]
    for c in REQUIRED:
        assert c in cats, c
        assert 8 <= len(cats[c]) <= 15, (c, len(cats[c]))
    assert set(cats) == set(REQUIRED)
    for c in REQUIRED[-10:]:
        assert 8 <= len(cats[c]) <= 12


def test_texts_unique_short_known_placeholders_and_clean():
    cats = _data()["categories"]
    seen: set[str] = set()
    for c, texts in cats.items():
        assert len(set(texts)) == len(texts), c
        for t in texts:
            assert isinstance(t, str) and 5 <= len(t) <= 120, t
            assert t not in seen, f"doppelt: {t}"
            seen.add(t)
            assert set(re.findall(r"\{(\w+)\}", t)) <= KNOWN_PLACEHOLDERS, t
            assert t.count("{") == t.count("}") == len(re.findall(r"\{\w+\}", t)), t
            for w in FORBIDDEN:
                assert not re.search(rf"\b{w}\b", t, re.IGNORECASE), (w, t)
    assert all("{km}" in t for t in cats["km"])
    assert 8 <= len(cats["you_gap_grows"]) <= 12
    assert all("{gap_m}" in t for t in cats["you_gap_grows"])


def test_js_module_equals_json():
    out = _node(f"""
import S from '{JS_FILE.as_uri()}';
console.log(JSON.stringify(S));""")
    assert out == _data()


# ------------------------------------------------------------------ Logik in Node
HEAD = f"""
import {{ createBanter, kmCrossed, gapLevel, createDeck, mulberry32, hashSeed, FREQUENCY, SPEAKER, fill }} from '{(STATIC / '3d' / 'banter.js').as_uri()}';
import S from '{JS_FILE.as_uri()}';
const snap = (o = {{}}) => ({{ state: 'running', distance_m: 0, elapsed_s: 0, step_index: 1, current_step: {{ target_speed: {{ kmh: 8 }} }},
  telemetry: {{ speed_meas_kmh: 8 }}, ...o }});
const withGhost = (o, gap, extra = {{}}) => snap({{ ...o, ghost: {{ mode: 'pace', label: 'Pace', gap_m: gap, gap_s: gap / 3, finished: false, ...extra }} }});
const cats = (arr) => arr.filter(Boolean).map((m) => m.category);
"""


def test_pure_helpers_and_deck():
    out = _node(HEAD + """
const rng = mulberry32(hashSeed('a'));
const deck = createDeck(['a', 'b', 'c', 'd'], rng);
const first = [deck.draw({}), deck.draw({}), deck.draw({}), deck.draw({})];
const second = [deck.draw({}), deck.draw({}), deck.draw({}), deck.draw({})];
const seqA = (() => { const d = createDeck(['a', 'b', 'c', 'd'], mulberry32(hashSeed('a'))); return [d.draw({}), d.draw({}), d.draw({})]; })();
const need = createDeck(['x {n}', 'y'], mulberry32(1));
console.log(JSON.stringify({
  km: [kmCrossed(990, 1003), kmCrossed(1003, 1010), kmCrossed(900, 3100), kmCrossed(null, 1500), kmCrossed(999.9, 1000)],
  levels: [gapLevel(10), gapLevel(25), gapLevel(120, 0), gapLevel(24, 1), gapLevel(19, 1), gapLevel(260, 0), gapLevel(190, 3)],
  first: first.slice().sort(), second: second.slice().sort(), noRepeatAtJoin: first[3] !== second[0], seqA, seqB: seqA.length,
  needs: [need.draw({}), need.draw({}), need.draw({ n: 1 })], fill: fill('{gap_m} m und {km}', { gap_m: 12, km: 3 }),
  rng: [mulberry32(5)() === mulberry32(5)(), mulberry32(5)() < 1]
}));""")
    assert out["km"] == [True, False, False, False, True]
    assert out["levels"] == [0, 1, 2, 1, 0, 3, 2]
    assert out["first"] == out["second"] == ["a", "b", "c", "d"] and out["noRepeatAtJoin"]
    assert out["needs"][0] == "y" and out["needs"][1] in ("y", "x {n}") and out["fill"] == "12 m und 3"
    assert out["rng"] == [True, True]


def test_start_km_pause_resume_finish_and_no_catchup():
    out = _node(HEAD + """
const b = createBanter({ seed: 's1', settings: { frequency: 'oft' } });
const log = [];
const feed = (o, t) => { const m = b.onSnapshot(snap(o), t * 1000); log.push(m ? m.category : null); return m; };
feed({ state: 'running', distance_m: 990, elapsed_s: 300 }, 0);                     // erster Snapshot (Neuladen): nur Stand
feed({ state: 'running', distance_m: 1003, elapsed_s: 304 }, 4);                    // km 1 liegt hinter dem ersten Stand -> km
feed({ state: 'paused', distance_m: 1003, elapsed_s: 310 }, 100);
feed({ state: 'resuming', distance_m: 1003, elapsed_s: 312 }, 102);
feed({ state: 'running', distance_m: 1004, elapsed_s: 316 }, 140);
feed({ state: 'finished', distance_m: 5000, elapsed_s: 900 }, 300);
const b2 = createBanter({ seed: 's1' });
const log2 = [];
for (const [st, d, t] of [['ready', 0, 0], ['starting', 0, 1], ['running', 0, 3], ['running', 500, 100]]) {
  const m = b2.onSnapshot(snap({ state: st, distance_m: d, elapsed_s: t }), t * 1000 + 1e6); log2.push(m ? m.category : null);
}
console.log(JSON.stringify({ log, log2, speakers: log.filter(Boolean).map((c) => SPEAKER[c]) }));""")
    assert out["log"] == [None, "km", "pause", "resume", None, "finish"] or out["log"][:3] == [None, "km", "pause"]
    assert out["log"][-1] == "finish" and "resume" in out["log"]
    assert out["log2"] == [None, None, "start", None]
    assert set(out["speakers"]) == {"papagei"}


def test_km_is_not_fired_by_a_page_reload_jump():
    out = _node(HEAD + """
const b = createBanter({ seed: 'x' });
const a = b.onSnapshot(snap({ distance_m: 100, elapsed_s: 10 }), 0);
const j = b.onSnapshot(snap({ distance_m: 2500, elapsed_s: 20 }), 1e6);          // Sprung über mehrere km: keine Marke
const k = b.onSnapshot(snap({ distance_m: 3001, elapsed_s: 30 }), 2e6);
console.log(JSON.stringify([a, j && j.category, k && k.category, k && k.text]));""")
    assert out[0] is None and out[1] is None and out[2] == "km" and "3" in out[3]


def test_ghost_overtaking_with_hysteresis_and_gap_levels():
    out = _node(HEAD + """
const b = createBanter({ seed: 'g', settings: { frequency: 'oft' } });
const seq = [];
let t = 0, el = 0;
const g = (gap, extra) => { t += 30; el += 30; const m = b.onSnapshot(withGhost({ elapsed_s: el, distance_m: el * 2 }, gap, extra), t * 1000); seq.push(m ? m.category : null); return m; };
g(0);        // erster Stand
g(3);        // innerhalb der Hysterese
g(8);        // du bist vorn (Stand), kein Ereignis
g(-3);       // noch innerhalb ±5 m: kein Überholen
g(-6);       // Geist überholt dich
g(-6.5);
g(-30);      // Rückstand über 25 m: waechst
g(-60);
g(-120);     // über 100 m: waechst
g(-90);      // noch nicht unter 80 m
g(-70);      // unter 80 m: schrumpft
g(-3);       // fast gleichauf: Stufe 0 (Rückfall unter 20) -> schrumpft  (Überholen erst bei > +5)
g(2);
g(9);        // Du überholst den Geist
g(40, { finished: true });
console.log(JSON.stringify(seq));""")
    assert out == [None, None, None, None, "ghost_overtakes_you", None, "ghost_gap_grows", None, "ghost_gap_grows", None,
                   "ghost_gap_shrinks", "ghost_gap_shrinks", None, "ghost_overtaken_by_you", "ghost_finished"]


def test_ghost_gap_grows_uses_gap_and_captain_speaker():
    out = _node(HEAD + """
const b = createBanter({ seed: 'g', settings: { frequency: 'oft' } });
b.onSnapshot(withGhost({ elapsed_s: 0 }, -10), 0);
const m = b.onSnapshot(withGhost({ elapsed_s: 30 }, -130), 60000);
console.log(JSON.stringify([m.category, m.speaker, m.text, m.text.includes('130') || m.text.includes('{')]));""")
    assert out[0] == "ghost_gap_grows" and out[1] == "kapitaen" and "{" not in out[2]


def test_lead_growth_thresholds_and_rearming():
    out = _node(HEAD + """
const b = createBanter({ settings: { frequency: 'oft', captain: false } });
const gaps = [24, 25, 20, 25, 19, 25, 99, 100, 80, 100, 79, 100, 249, 250, 200, 250, 199, 250];
const messages = gaps.map((gap, i) => b.onSnapshot(withGhost({}, gap), i * 30000));
console.log(JSON.stringify(messages));""")
    expected = {1: 25, 5: 25, 7: 100, 11: 100, 13: 250, 17: 250}
    assert len(out) == 18
    for i, message in enumerate(out):
        if i not in expected:
            assert message is None
            continue
        assert message["category"] == "you_gap_grows" and message["speaker"] == "papagei"
        assert f"{expected[i]} m" in message["text"] and "{" not in message["text"]
        assert not message["important"]


def test_lead_growth_baseline_missing_ghost_mute_and_minimum_interval():
    out = _node(HEAD + """
const b = createBanter({ settings: { frequency: 'normal' } });
const f = (gap, t) => b.onSnapshot(gap == null ? snap() : withGhost({}, gap), t * 1000)?.category ?? null;
const initial = [f(120, 0), f(125, 10), f(null, 20), f(130, 30), f(250, 40)];
const interval = [f(10, 45), f(25, 60), f(30, 85), f(100, 86)];
b.setSettings({ enabled: false });
const muted = f(250, 140);
b.setSettings({ enabled: true });
const unmuted = [f(260, 150), f(199, 155), f(250, 156)];
console.log(JSON.stringify({ initial, interval, muted, unmuted }));""")
    assert out == {
        "initial": [None, None, None, None, "you_gap_grows"],
        "interval": [None, None, None, "you_gap_grows"],
        "muted": None,
        "unmuted": [None, None, "you_gap_grows"],
    }


def test_duel_held_and_missed():
    out = _node(HEAD + """
function run(meas) {
  const b = createBanter({ seed: 'd', settings: { frequency: 'oft' } });
  const res = [];
  const step = (idx, kmh, el, m, extra = {}) => { const r = b.onSnapshot(withGhost({ step_index: idx, current_step: { target_speed: { kmh } }, elapsed_s: el, distance_m: el * 3,
      telemetry: { speed_meas_kmh: m } }, 10, extra), el * 1000 + 1e6); res.push(r ? [r.category, r.speaker, r.text] : null); };
  step(1, 8, 0, 8); step(1, 8, 5, 8);
  step(2, 12, 10, 8);                         // Auftakt: 12 > 8
  for (let e = 12; e <= 60; e += 3) step(2, 12, e, meas);
  step(3, 8, 63, 8);                          // Ende des Duells
  return res;
}
const held = run(11.8), missed = run(10.5);
const cat = (r) => r.filter(Boolean).map((x) => x[0]);
console.log(JSON.stringify({ held: cat(held), missed: cat(missed), heldTxt: held.filter(Boolean)[0][2], who: held.filter(Boolean).map((x) => x[1]) }));""")
    assert out["held"] == ["interval_start_hard", "interval_held"] and out["missed"] == ["interval_start_hard", "interval_missed"]
    assert "12" in out["heldTxt"] or "{" not in out["heldTxt"]
    assert set(out["who"]) == {"kapitaen"}


def test_duel_ignores_paused_time_and_easier_steps():
    out = _node(HEAD + """
const b = createBanter({ seed: 'd', settings: { frequency: 'oft' } });
const cats_ = [];
const f = (o, t) => { const m = b.onSnapshot(withGhost(o, 10), t * 1e6); cats_.push(m ? m.category : null); };
f({ step_index: 1, current_step: { target_speed: { kmh: 12 } }, elapsed_s: 0 }, 1);
f({ step_index: 2, current_step: { target_speed: { kmh: 8 } }, elapsed_s: 10 }, 2);           // langsamer: kein Auftakt
f({ step_index: 3, current_step: { target_speed: { kmh: 12 } }, elapsed_s: 20 }, 3);          // Auftakt
f({ state: 'paused', step_index: 3, current_step: { target_speed: { kmh: 12 } }, elapsed_s: 60, telemetry: { speed_meas_kmh: 0 } }, 4);
f({ step_index: 4, current_step: { target_speed: { kmh: 8 } }, elapsed_s: 62 }, 5);           // Messzeit < 10 s: keine Bewertung
console.log(JSON.stringify(cats_));""")
    assert out == [None, None, "interval_start_hard", "pause", "resume"]      # Schritt 4 nach der Pause: Messzeit < 10 s, keine Bewertung


def test_no_ghost_means_only_parrot_and_no_duel():
    out = _node(HEAD + """
const b = createBanter({ seed: 'n', settings: { frequency: 'oft' } });
const res = [];
const f = (o, t) => { const m = b.onSnapshot(snap(o), t * 1e6); res.push(m ? [m.category, m.speaker] : null); };
f({ step_index: 1, elapsed_s: 0, distance_m: 900 }, 1);
f({ step_index: 2, current_step: { target_speed: { kmh: 12 } }, elapsed_s: 10, distance_m: 1010 }, 2);    // Auftakt, aber ohne Geist kein Duell: km
f({ step_index: 3, current_step: { target_speed: { kmh: 8 } }, elapsed_s: 90, distance_m: 1400 }, 3);
console.log(JSON.stringify(res));""")
    assert out == [None, ["km", "papagei"], None]


def test_captain_switch_and_enabled_switch():
    out = _node(HEAD + """
const mk = (settings) => createBanter({ seed: 'c', settings: { frequency: 'oft', ...settings } });
const run = (b) => { b.onSnapshot(withGhost({ elapsed_s: 0 }, 10), 0); const m = b.onSnapshot(withGhost({ elapsed_s: 30 }, -10), 60000); return m ? [m.category, m.speaker] : null; };
const on = run(mk({})), noCap = run(mk({ captain: false })), off = run(mk({ enabled: false }));
const b = mk({ enabled: false });
b.onSnapshot(snap({ distance_m: 900 }), 0); b.onSnapshot(snap({ distance_m: 1005, elapsed_s: 5 }), 1e6);   // km verpasst, solange aus
b.setSettings({ enabled: true });
const afterOn = b.onSnapshot(snap({ distance_m: 1500, elapsed_s: 10 }), 2e6);
console.log(JSON.stringify({ on, noCap, off, afterOn }));""")
    assert out["on"] == ["ghost_overtakes_you", "kapitaen"] and out["noCap"] is None and out["off"] is None and out["afterOn"] is None


def test_min_gap_per_frequency_and_important_may_cut_in():
    out = _node(HEAD + """
function kmsGiven(freq, gapS) {
  const b = createBanter({ seed: 'f', settings: { frequency: freq } });
  let n = 0, d = 500, el = 0, t = 0;
  b.onSnapshot(snap({ distance_m: d, elapsed_s: el }), 0);
  for (let k = 0; k < 12; k++) {          // alle gapS Sekunden eine neue volle km-Marke
    d = 1000 * (k + 1); el += gapS; t += gapS;
    b.onSnapshot(snap({ distance_m: d - 5, elapsed_s: el - 0.1 }), (t - 0.1) * 1000);
    if (b.onSnapshot(snap({ distance_m: d + 5, elapsed_s: el }), t * 1000)) n++;
  }
  return n;
}
const sel = kmsGiven('selten', 30), nor = kmsGiven('normal', 30), oft = kmsGiven('oft', 30);
// wichtig drängelt vor: km (normal) gesperrt, dann Finish nach 10 s trotzdem
const b = createBanter({ seed: 'f', settings: { frequency: 'selten' } });
b.onSnapshot(snap({ distance_m: 900, elapsed_s: 0 }), 0);
const k = b.onSnapshot(snap({ distance_m: 1005, elapsed_s: 5 }), 5000);
const k2 = b.onSnapshot(snap({ distance_m: 2005, elapsed_s: 15 }), 15000);        // < 90 s: gesperrt
const fin = b.onSnapshot(snap({ state: 'finished', distance_m: 2100, elapsed_s: 20 }), 20000);  // 15 s nach km: wichtig
const fin2 = createBanter({ seed: 'f' });
fin2.onSnapshot(snap({ distance_m: 900 }), 0); const a1 = fin2.onSnapshot(snap({ distance_m: 1005, elapsed_s: 5 }), 5000);
const a2 = fin2.onSnapshot(snap({ state: 'finished', distance_m: 1010, elapsed_s: 6 }), 6000);      // nur 1 s später: auch wichtig gesperrt (< 8 s)
console.log(JSON.stringify({ sel, nor, oft, k: !!k, k2: !!k2, fin: fin && fin.category, a1: !!a1, a2: !!a2, freq: FREQUENCY }));""")
    assert out["freq"] == {"selten": 90, "normal": 45, "oft": 20}
    assert out["sel"] == 4 and out["nor"] == 6 and out["oft"] == 12            # 12 Marken im Abstand 30 s
    assert out["k"] and not out["k2"] and out["fin"] == "finish" and out["a1"] and not out["a2"]


def test_no_repeat_until_deck_is_through_and_seed_is_fixed():
    out = _node(HEAD + """
const n = S.categories.km.length;
function texts(seed) {
  const b = createBanter({ seed, settings: { frequency: 'oft' } });
  const res = []; let d = 0, el = 0, t = 0;
  b.onSnapshot(snap({ distance_m: 0 }), 0);
  for (let k = 1; k <= 2 * n; k++) { d = k * 1000; el += 100; t += 100; b.onSnapshot(snap({ distance_m: d - 5, elapsed_s: el - 0.1 }), t * 1000 - 100);
    const m = b.onSnapshot(snap({ distance_m: d + 5, elapsed_s: el }), t * 1000); res.push(m.text.replace(/\\d+/, '#')); }
  return res;
}
const a = texts('lauf1'), a2 = texts('lauf1'), c = texts('lauf2');
const firstRound = a.slice(0, n), secondRound = a.slice(n);
console.log(JSON.stringify({ n, same: JSON.stringify(a) === JSON.stringify(a2), differs: JSON.stringify(a) !== JSON.stringify(c),
  unique1: new Set(firstRound).size, unique2: new Set(secondRound).size, join: firstRound[n - 1] !== secondRound[0] }));""")
    assert out["same"] and out["differs"] and out["unique1"] == out["n"] == out["unique2"] and out["join"]


def test_places_stadium_and_summit_once_per_passage():
    out = _node(HEAD + """
const b = createBanter({ seed: 'p', settings: { frequency: 'oft' } });
const res = [];
let t = 0, el = 0;
const f = (edge) => { t += 30; el += 30; const m = b.onSnapshot(snap({ elapsed_s: el, distance_m: el, scene3d: edge ? { edge_id: edge, edge_offset_m: 10 } : undefined }), t * 1000); res.push(m ? m.category : null); };
f('kueste_1');          // Stand
f('stadion_zufahrt'); f('stadion_runde'); f('stadion_runde'); f('stadion_zurueck'); f('kueste_2');
f('stadion_zufahrt');   // zweite Passage
f('kueste_6'); f('gipfel_a'); f('gipfel_b'); f('gipfel_b'); f('kueste_9');
const reload = createBanter({ seed: 'p' }), r = [];
r.push(reload.onSnapshot(snap({ scene3d: { edge_id: 'stadion_runde' }, elapsed_s: 0 }), 0));      // Neuladen mitten im Stadion
r.push(reload.onSnapshot(snap({ scene3d: { edge_id: 'stadion_runde' }, elapsed_s: 5 }), 1e6));
console.log(JSON.stringify({ res, reload: r }));""")
    assert out["res"] == [None, "stadium", None, None, None, None, "stadium", None, None, "summit", None, None]
    assert out["reload"] == [None, None]


def test_new_run_resets_state_and_ignores_garbage():
    out = _node(HEAD + """
const b = createBanter({ seed: 'r', settings: { frequency: 'oft' } });
b.onSnapshot(snap({ distance_m: 4000, elapsed_s: 900 }), 0);
const a = b.onSnapshot(snap({ state: 'idle', distance_m: 0, elapsed_s: 0, step_index: 0 }), 1e6);
const z = [b.onSnapshot(null, 0), b.onSnapshot({}, 2e6), b.onSnapshot({ state: 'running', telemetry: null, ghost: { gap_m: 'x' } }, 3e6)];
console.log(JSON.stringify([a, z]));""")
    assert out == [None, [None, None, None]]


def test_island_places_and_transfers_once_per_passage():
    out = _node(HEAD + """
const cases = [
  ['vulkaninsel', ['rim_kurz', 'rim_voll'], 'crater'],
  ['vulkaninsel', ['lava_a', 'lava_b'], 'lava'],
  ['lagunen_atoll', ['steg_nord', 'steg_sued'], 'lagoon_deck'],
  ['lagunen_atoll', ['ring_5'], 'dolphin_bay'],
  ['nebelinsel', ['wald_b'], 'fireflies'], ['nebelinsel', ['kueste_5'], 'ghost_bay'],
  ['nebelinsel', ['feuer_b'], 'beacon'],
];
const result = cases.map(([island, edges, cat]) => {
  const b = createBanter({ settings: { frequency: 'oft' } }); let t = 0;
  const f = (edge, course = island) => b.onSnapshot(snap({ scene3d: { course_id: course, edge_id: edge } }), (t += 30) * 1000)?.category ?? null;
  const seq = [f('other'), f(edges[0]), f(edges[edges.length - 1]), f('other'), f(edges[0])];
  const reload = createBanter();
  const sc = (edge) => snap({ scene3d: { course_id: island, edge_id: edge } });
  const afterReload = [reload.onSnapshot(sc(edges[0]), 0), reload.onSnapshot(sc(edges[edges.length - 1]), 1e6)];
  return { cat, seq, afterReload };
});
const transfers = [
 ['bruecke_klaus_island_lagunen_atoll', 'bridge'], ['bruecke_lagunen_atoll_klaus_island', 'bridge'],
 ['faehre_klaus_island_vulkaninsel', 'ferry'], ['faehre_vulkaninsel_klaus_island', 'ferry'],
 ['nebelboot_klaus_island_nebelinsel', 'mist_boat'], ['nebelboot_nebelinsel_klaus_island', 'mist_boat']
].map(([id, cat]) => {
  const b = createBanter(); const f = (transfer, island, time) => b.onSnapshot(snap({scene3d: {island, edge_id: 'ueberfahrt_ab', transfer}}), time)?.category ?? null;
  const tr = {id}; const seq = [f(null, 'klaus_island', 0), f(tr, 'klaus_island', 60000), f(tr, 'nebelinsel', 120000), f(null, 'nebelinsel', 180000), f(tr, 'nebelinsel', 240000)];
  const reload = createBanter(); reload.onSnapshot(snap({scene3d: {island: 'klaus_island', transfer: tr}}), 0);
  const middle = reload.onSnapshot(snap({scene3d: {island: 'nebelinsel', transfer: tr}}), 1e6);
  return {cat, seq, middle};
});
const other = createBanter(); other.onSnapshot(snap({scene3d: {course_id:'klaus_island', edge_id:'kueste_4'}}), 0);
const wrongIsland = other.onSnapshot(snap({scene3d: {course_id:'klaus_island', edge_id:'kueste_5'}}), 1e6);
console.log(JSON.stringify({ result, transfers, wrongIsland }));""")
    for case in out["result"] + out["transfers"]:
        assert case["seq"] == [None, case["cat"], None, None, case["cat"]]
    assert all(case["afterReload"] == [None, None] for case in out["result"])
    assert all(case["middle"] is None for case in out["transfers"])
    assert out["wrongIsland"] is None


def test_island_places_obey_frequency_and_do_not_catch_up_after_mute():
    out = _node(HEAD + """
const b = createBanter({settings: {frequency: 'normal'}});
const f = (edge, t) => b.onSnapshot(snap({scene3d: {course_id:'vulkaninsel', edge_id:edge}}), t * 1000)?.category ?? null;
const seq = [f('other', 0), f('rim_kurz', 1), f('lava_a', 2), f('lava_b', 60), f('other', 61)];
b.setSettings({enabled:false}); seq.push(f('lava_a', 120));
b.setSettings({enabled:true}); seq.push(f('lava_b', 180), f('other', 181), f('lava_a', 240));
console.log(JSON.stringify(seq));""")
    assert out == [None, "crater", None, None, None, None, None, None, "lava"]


def test_island_trigger_ids_match_course_networks():
    from myrun_training.courses import archipelago, catalog

    edges = lambda island: {e["id"] for e in catalog.get_course(island)["network"]["edges"]}
    assert {"rim_kurz", "rim_voll", "lava_a", "lava_b"} <= edges("vulkaninsel")
    assert {"steg_nord", "steg_sued", "ring_5"} <= edges("lagunen_atoll")
    assert {"wald_b", "kueste_5", "feuer_b"} <= edges("nebelinsel")
    assert {t["id"] for t in archipelago.TRANSFERS} == {
        "bruecke_klaus_island_lagunen_atoll", "bruecke_lagunen_atoll_klaus_island",
        "faehre_klaus_island_vulkaninsel", "faehre_vulkaninsel_klaus_island",
        "nebelboot_klaus_island_nebelinsel", "nebelboot_nebelinsel_klaus_island",
    }


# ------------------------------------------------------------------ Einbindung / Regeln
def test_static_rules_and_wiring():
    banter = (STATIC / "3d" / "banter.js").read_text(encoding="utf-8")
    for bad in ("api.", "fetch(", "WebSocket", "THREE", "localStorage"):
        assert bad not in banter, bad
    assert "from './sprueche.js'" in banter
    sprueche_js = JS_FILE.read_text(encoding="utf-8")
    assert "fetch(" not in sprueche_js and "api." not in sprueche_js
    ui = (STATIC / "banter-ui.js").read_text(encoding="utf-8")
    assert "fetch(" not in ui and "api.js" not in ui and "innerHTML" not in ui and "speechSynthesis" not in ui
    assert "aria-live" in ui and "store(KEY" in ui and "./3d/banter.js" in ui
    scene = (STATIC / "pages" / "scene3d.js").read_text(encoding="utf-8")
    assert "// ===== H13 Anfang" in scene and "// ===== H13 Ende =====" in scene and "stopBanter()" in scene and "startBanter(box, tools)" in scene
    assert "../banter-ui.js" in scene
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "// ===== H13 Anfang" in live and "// ===== H13 Ende =====" in live and "createLine" in live and "detachBanter()" in live
    css = (STATIC / "3d" / "banter.css").read_text(encoding="utf-8")
    assert "banter-bubble" in css and "prefers-reduced-motion" in css and "https:" not in css
    # der Auftrag nennt die Sprüche als reine Anzeige: der Server wird nicht berührt
    assert not re.search(r"\bapi\.\w+\(", ui)


if __name__ == "__main__":
    if "--write" in sys.argv:
        _write_js()
        print("sprueche.js geschrieben")


def test_island_place_banter_fires_on_reverse_edge():
    out = _node(HEAD + """
const b = createBanter({settings: {frequency: 'oft'}});
const sc = edge => snap({scene3d: {course_id: 'lagunen_atoll', edge_id: edge}});
b.onSnapshot(sc('other'), 0);
const first = b.onSnapshot(sc('ring_5~r'), 60000)?.category ?? null;
const same = b.onSnapshot(sc('ring_5'), 120000)?.category ?? null;
console.log(JSON.stringify([first, same]));""")
    assert out == ["dolphin_bay", None]
