# SPDX-License-Identifier: EUPL-1.2
"""Nebelinsel: Kurs und Wegenetz, Nebelboot zu Klaus Island (Archipel), GPS-Lage ohne Zusatzpakete, FIT-Pause, Abzeichen, Musik-Stimmung, Einbindung."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from myrun_training import badges
from myrun_training.courses import archipelago as A
from myrun_training.courses import catalog
from myrun_training.courses.course3d import validate_course3d
from myrun_training.courses.geomap import build_geo_track
from myrun_training.courses.island3d import local_to_geo
from myrun_training.courses.nebel_model import load_base
from myrun_training.virtual_course import haversine_m

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")


@pytest.fixture(scope="module")
def nebel():
    return catalog.get_course("nebelinsel")


def test_course_and_routes(nebel):
    validate_course3d(nebel)
    validate_course3d(catalog.get_course("nebelinsel_follow"))
    assert nebel["length_m"] == 9000 and nebel["scenery"]["theme"] == "nebel"
    routes = {r["id"]: r for r in nebel["network"]["routes"]}
    assert set(routes) == {"nebelkueste", "gluehwuermchenwald", "leuchtfeuerschleife", "grosse_nebelrunde"}
    assert routes["nebelkueste"]["length_m"] == pytest.approx(9000, abs=0.5)
    assert all(8000 <= r["length_m"] <= 10000 for r in routes.values())
    by = {e["id"]: e for e in nebel["network"]["edges"]}
    for e in by.values():                                                    # sanft wellig: Steigung höchstens 3 %
        for (d0, h0), (d1, h1) in zip(e["elevation"], e["elevation"][1:]):
            assert abs(h1 - h0) / (d1 - d0) < 0.03
    types = {o["type"] for o in nebel["scenery"]["objects"]}
    assert {"bar", "duck", "chest", "pier", "chapel", "beacon", "ghost_ship"} <= types
    assert sum(1 for o in nebel["scenery"]["objects"] if o["type"] == "chest") == 8
    assert any(o.get("label") == "Zum Laufenden Fass" for o in nebel["scenery"]["objects"])
    assert nebel["scenery"]["nebel"]["forest_edges"] and nebel["scenery"]["ferry"]["style"] == "lantern"


def test_lantern_boat_connects_klaus_and_nebel():
    k = catalog.get_course("klaus_island_archipel")
    n = catalog.get_course("nebelinsel_archipel")
    assert [f["style"] for f in k["scenery"]["ferries"]] == ["speedboat", "bridge", "lantern"]
    nk, nn = {x["id"]: x for x in k["network"]["nodes"]}, {x["id"]: x for x in n["network"]["nodes"]}
    assert nk["n_faehre_nebel"]["default_edge"] == "kueste_9b" and nn["n_faehre"]["default_edge"] == "kueste_1b"      # auf der Insel bleiben
    ts = [t for t in A.TRANSFERS if "nebelinsel" in (t["from_course"], t["to_course"])]
    assert len(ts) == 2 and all(t["length_m"] == 20 and t["style"] == "lantern" for t in ts)
    ek = {e["id"]: e for e in k["network"]["edges"]}
    assert ek["steg_ab_nebel"]["ferry"] and ek["kueste_9"]["length_m"] + ek["kueste_9b"]["length_m"] == pytest.approx(1000, abs=1)

    def geo(course, node):
        nd = next(x for x in course["network"]["nodes"] if x["id"] == node)
        return build_geo_track(course).local_to_geo(nd["x"], nd["y"])
    gap = haversine_m(geo(k, "n_anleger_nebel"), geo(n, "n_anleger"))
    assert 500 < gap <= 3000


def test_terrain_mode_flat_on_pier_and_transfer():
    merged = A.merged_network("nebelinsel", {i: catalog.get_course(A.extended_id(i))["network"] for i in A.ISLANDS})
    flat = {e["local"] for e in merged["edges"] if e["island"] == "nebelinsel" and e.get("flat")}
    assert {"steg_ab", "steg_an"} <= flat
    assert all(e["flat"] for e in merged["edges"] if e.get("transfer"))


@pytest.mark.parametrize("start,rid", [("klaus_island", "nebelboot"), ("klaus_island", "nebel_huepfer"),
                                        ("nebelinsel", "nebelboot_klaus_island"), ("nebelinsel", "nebel_huepfer_nebel")])
def test_archipelago_routes(start, rid):
    run = A.build_run(catalog.get_course(A.extended_id(catalog.ISLANDS[start]["scenery"])), rid, "scenery", catalog.get_course)
    route = next(r for r in run.tracker.net.routes if r["id"] == rid)
    assert any(run.tracker.net.edges[e].get("transfer") for e in route["edges"])
    assert {run.tracker.net.edges[e].get("island") for e in route["edges"]} >= {start, "nebelinsel" if start == "klaus_island" else "klaus_island"}


def test_locations_are_separate_without_extra_packages():
    origin, _c, path, _n = load_base()
    pts = [local_to_geo(x, y, *origin) for x, y in path[::25]]

    def other(cid):
        c = catalog.get_course(cid)
        return [local_to_geo(x, y, c["geo"]["origin_lat"], c["geo"]["origin_lon"]) for x, y in c["path"][::25]]
    gaps = {cid: min(haversine_m(p, q) for p in pts for q in other(cid)) for cid in ("klaus_island", "vulkaninsel", "lagunen_atoll")}
    assert 1000 < gaps["klaus_island"] < 3000 and gaps["vulkaninsel"] > 5000 and gaps["lagunen_atoll"] > 3000     # kein Überlappen
    assert all(40.0 < p[0] < 40.4 and 8.0 < p[1] < 8.6 for p in pts)


def test_fit_pauses_at_lantern_transfer():
    import io
    from datetime import datetime, timedelta, timezone

    fitdecode = pytest.importorskip("fitdecode")
    from myrun_training.courses.geomap import geo_track_for_choice
    from myrun_training.fit.export import build_fit

    start, rid = "klaus_island", "nebelboot"
    run = A.build_run(catalog.get_course(A.extended_id(start)), rid, "scenery", catalog.get_course)
    t = run.tracker
    total = next(r for r in t.net.routes if r["id"] == rid)["length_m"] + 60
    t.advance(total)
    choice = {"kind": "island_fixed", "id": A.extended_id(start), "archipelago": "klaus_archipel", "route": t.summary(total)}
    track = geo_track_for_choice(choice, total)
    assert len(track.transfer_ends()) == 1
    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    samples, d, n = [{"elapsed_s": 0.0, "wallclock": t0.isoformat(timespec="seconds"), "state": "starting", "step_index": 1,
                      "speed_meas_kmh": 0.0, "distance_m": 0.0, "connected": True}], 0.0, 0
    while d < total:
        n += 1
        d += 10.0
        samples.append({"elapsed_s": float(n), "wallclock": (t0 + timedelta(seconds=n)).isoformat(timespec="seconds"), "state": "running",
                        "step_index": 1, "speed_set_kmh": 36.0, "speed_meas_kmh": 36.0, "incline_set_pct": 0.0, "incline_meas_pct": 0.0,
                        "distance_m": round(d, 1), "hr_bpm": 120, "connected": True})
    samples.append({**samples[-1], "state": "finishing", "speed_meas_kmh": 0.0})
    summary = {"format": "myrun_training.run", "version": 1, "user_id": "anna", "start": t0.isoformat(),
               "end": (t0 + timedelta(seconds=n)).isoformat(), "time_scale": 1.0, "outcome": "finished", "workout": {"id": "t", "name": "T"},
               "steps": [{"index": 1, "duration_s": n}], "totals": {"elapsed_s": n, "distance_m": d}, "course3d": choice}
    data = build_fit(summary, samples, course3d=track)
    types = []
    with fitdecode.FitReader(io.BytesIO(data)) as r:
        for f in r:
            if f.frame_type == fitdecode.FIT_FRAME_DATA and f.name == "event":
                row = {x.name: x.value for x in f.fields}
                if row.get("event") == "timer":
                    types.append(row["event_type"])
    assert types.count("stop_all") == 2 and types.count("start") == 2          # virtuelle Pause an der Überfahrt plus Ende


def test_badges_for_nebel():
    ids = {b["id"] for b in badges.badge_catalog()}
    assert {"route_nebelkueste", "route_gluehwuermchenwald", "route_leuchtfeuerschleife", "route_grosse_nebelrunde", "ort_lichtung",
            "ort_mooskapelle", "ort_leuchtfeuer", "ort_geisterbucht", "durch_den_nebel"} <= ids
    state = badges.empty_state()
    facts = {"run_id": "n1", "start": "2026-12-01", "finished": True, "distance_m": 9600.0, "course_id": "nebelinsel",
             "edge_counts": {"wald_a": 1}, "nodes": ["n_kapelle", "n_lichtung"], "routes": ["gluehwuermchenwald"], "duck": False,
             "islands": ["nebelinsel"], "ghost": None, "duel": (0, 0), "key": None, "avg_kmh": None, "lanterns": 1}
    earned = badges.apply_facts(state, facts)
    assert {"ort_mooskapelle", "ort_lichtung", "route_gluehwuermchenwald", "durch_den_nebel"} <= set(earned)


def _node(script):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    url = (STATIC / "klang.js").as_uri()
    full = f"import {{ moodFor, isFog, createTriggers, FOG_PROGRESSION, MAX_OUT }} from '{url}';\n{script}"
    res = subprocess.run([NODE, "--input-type=module", "-e", full], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_fog_mood_is_slow_chillout():
    out = _node("""
const snap = (id, kmh) => ({ state: 'running', profile: [[0, 60, 5, 5], [60, 120, 12, 12]], current_step: { target_speed: { kmh } }, scene3d: { course_id: id } });
const tr = createTriggers(); tr.onSnapshot({ state: 'running', scene3d: {} });
console.log(JSON.stringify({ calm: moodFor(snap('nebelinsel', 4)), drive: moodFor(snap('nebelinsel_follow', 12)), arch: isFog(snap('nebelinsel_archipel', 5)),
  lagoon: moodFor(snap('lagunen_atoll', 4)), off: moodFor({ state: 'paused', scene3d: { course_id: 'nebelinsel' } }).mode,
  lantern: tr.onSnapshot({ state: 'running', scene3d: { transfer: { style: 'lantern' } } }), max: MAX_OUT, n: FOG_PROGRESSION.length }));""")
    assert out["calm"]["fog"] and 80 <= out["calm"]["bpm"] <= 83 and out["calm"]["mode"] == "calm"
    assert out["drive"]["fog"] and 85 <= out["drive"]["bpm"] <= 90 and out["arch"] and "fog" not in out["lagoon"]
    assert out["off"] == "off" and out["lantern"] == [{"type": "ferry", "bridge": False, "lantern": True}] and out["max"] == 0.12 and out["n"] == 8


def test_fog_music_runs_with_fake_audio_and_alarm_wins():
    out = _node("""
import { createKlang } from '""" + (STATIC / "klang.js").as_uri() + """';
const nodes = [];
const param = () => ({ value: 0, setValueAtTime(v) { this.value = v; }, exponentialRampToValueAtTime() {}, linearRampToValueAtTime() {}, setTargetAtTime() {}, cancelScheduledValues() {} });
const mk = (kind) => { const n = { kind, gain: param(), frequency: param(), delayTime: param(), Q: param(), connect(x) { return x; }, start() {}, stop() {} }; nodes.push(n); return n; };
const ac = { state: 'running', currentTime: 0, sampleRate: 8000, destination: {}, createGain: () => mk('gain'), createOscillator: () => mk('osc'), createBufferSource: () => mk('src'),
  createBiquadFilter: () => mk('filter'), createDelay: () => mk('delay'), createBuffer: (c, n) => ({ getChannelData: () => new Float32Array(n) }) };
const flags = { alarm: false };
const k = createKlang({ audio: () => ac, alarm: () => flags.alarm, settings: { music: true, volume: 100 } });
k.onSnapshot({ state: 'running', step_index: 1, step_count: 2, profile: [[0, 60, 5, 5]], current_step: { target_speed: { kmh: 4 } }, scene3d: { course_id: 'nebelinsel' } });
for (let i = 0; i < 40; i++) { ac.currentTime += 0.5; k.tick(); }
const bars = k.debug().stats.music_bars, g = nodes[0].gain.value;
flags.alarm = true; k.tick();
console.log(JSON.stringify({ bars, g, alarmGain: nodes[0].gain.value, fog: k.debug().events.some((e) => e.fog === true) }));""")
    assert out["bars"] >= 5 and out["fog"] and 0 < out["g"] <= 0.12 and out["alarmGain"] == 0


def test_static_files_are_wired_and_clean():
    for name in ("nebel.js", "nebel_props.js", "ferry.js"):
        text = (STATIC / "3d" / name).read_text(encoding="utf-8")
        assert "api." not in text and "fetch(" not in text and "WebSocket" not in text
    assert "nebel: NEBEL_THEME" in (STATIC / "3d" / "theme.js").read_text(encoding="utf-8")
    assert "nebel: RAMP_FOG" in (STATIC / "karte-model.js").read_text(encoding="utf-8")
    assert "nebelinsel" in (STATIC / "course-choice.js").read_text(encoding="utf-8")
    assert "createNebelFeatures" in (STATIC / "3d" / "scenery.js").read_text(encoding="utf-8")
    assert "InstancedMesh" in (STATIC / "3d" / "nebel.js").read_text(encoding="utf-8")      # Glühwürmchen instanziert
