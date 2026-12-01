# SPDX-License-Identifier: EUPL-1.2
"""Lagunen-Atoll: Kurs und Wegenetz, Brücke zu Klaus Island (Archipel), GPS-Lage ohne Zusatzpakete, Abzeichen, Musik-Stimmung, Einbindung."""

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
from myrun_training.courses.lagoon_model import load_base
from myrun_training.virtual_course import haversine_m

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")


@pytest.fixture(scope="module")
def atoll():
    return catalog.get_course("lagunen_atoll")


def test_atoll_course_and_routes(atoll):
    validate_course3d(atoll)
    validate_course3d(catalog.get_course("lagunen_atoll_follow"))
    assert atoll["length_m"] == 7000 and atoll["scenery"]["theme"] == "lagoon"
    routes = {r["id"]: r for r in atoll["network"]["routes"]}
    assert set(routes) == {"ringrunde", "stegpfad", "sandbankschleife", "grosse_lagunenrunde"}
    assert routes["ringrunde"]["length_m"] == pytest.approx(7000, abs=0.5)
    assert all(6000 <= r["length_m"] <= 8000 for r in routes.values())
    heights = [h for e in atoll["network"]["edges"] for _d, h in e["elevation"]]
    assert max(heights) - min(heights) < 1.0                          # fast flach
    types = {o["type"] for o in atoll["scenery"]["objects"]}
    assert {"bar", "duck", "chest", "stilt_hut", "bridge_head", "pier"} <= types
    assert sum(1 for o in atoll["scenery"]["objects"] if o["type"] == "chest") == 6
    assert any(o.get("label") == "Zum Laufenden Fass" for o in atoll["scenery"]["objects"])
    assert atoll["scenery"]["lagoon"]["dolphins"]


def test_decks_are_flagged_and_flat_for_terrain_mode():
    ext = catalog.get_course("lagunen_atoll_archipel")
    ed = {e["id"]: e for e in ext["network"]["edges"]}
    assert all(ed[i].get("deck") for i in ("steg_nord", "steg_sued", "bank_zu", "bank_ab"))
    merged = A.merged_network("lagunen_atoll", {i: catalog.get_course(A.extended_id(i))["network"] for i in A.ISLANDS})
    flat = {e["local"] for e in merged["edges"] if e["island"] == "lagunen_atoll" and e.get("flat")}
    assert {"steg_nord", "steg_sued", "bank_zu", "bank_ab", "steg_ab", "steg_an"} <= flat                # Gelände-Modus: 0 %
    assert all(e["flat"] for e in merged["edges"] if e.get("transfer"))


def test_bridge_connects_klaus_and_atoll():
    k = catalog.get_course("klaus_island_archipel")
    a = catalog.get_course("lagunen_atoll_archipel")
    assert [f["style"] for f in k["scenery"]["ferries"]] == ["speedboat", "bridge", "lantern"]
    assert a["scenery"]["ferry"]["style"] == "bridge" and k["scenery"]["ferry"]["style"] == "speedboat"
    nk = {n["id"]: n for n in k["network"]["nodes"]}
    assert nk["n_faehre"]["default_edge"] == "kueste_1c" and nk["n_faehre_atoll"]["default_edge"] == "kueste_6b"     # auf der Insel bleiben
    ts = [t for t in A.TRANSFERS if "lagunen_atoll" in (t["from_course"], t["to_course"])]
    assert len(ts) == 2 and all(t["length_m"] == 20 and t["style"] == "bridge" for t in ts)
    # GPS: Brückenköpfe höchstens 3 km auseinander
    def geo(course, node):
        n = next(n for n in course["network"]["nodes"] if n["id"] == node)
        return build_geo_track(course).local_to_geo(n["x"], n["y"])
    gap = haversine_m(geo(k, "n_anleger_atoll"), geo(a, "n_anleger"))
    assert 500 < gap <= 3000


def test_archipelago_routes_with_bridge():
    for start, rid in (("klaus_island", "bruecke_atoll"), ("klaus_island", "atoll_huepfer"), ("lagunen_atoll", "bruecke_klaus_island"),
                       ("lagunen_atoll", "atoll_huepfer_atoll")):
        run = A.build_run(catalog.get_course(A.extended_id(catalog.ISLANDS[start]["scenery"])), rid, "scenery", catalog.get_course)
        route = next(r for r in run.tracker.net.routes if r["id"] == rid)
        assert any(run.tracker.net.edges[e].get("transfer") for e in route["edges"])
        assert {run.tracker.net.edges[e].get("island") for e in route["edges"]} >= {start, "lagunen_atoll" if start == "klaus_island" else "klaus_island"}


def test_locations_are_separate_and_near_without_extra_packages():
    origin, _c, path, _atoll = load_base()
    atoll_pts = [local_to_geo(x, y, *origin) for x, y in path[::25]]
    klaus = catalog.get_course("klaus_island")
    kpts = [local_to_geo(x, y, klaus["geo"]["origin_lat"], klaus["geo"]["origin_lon"]) for x, y in klaus["path"][::25]]
    vul = catalog.get_course("vulkaninsel")
    vpts = [local_to_geo(x, y, vul["geo"]["origin_lat"], vul["geo"]["origin_lon"]) for x, y in vul["path"][::25]]
    gap_k = min(haversine_m(p, q) for p in atoll_pts for q in kpts)
    gap_v = min(haversine_m(p, q) for p in atoll_pts for q in vpts)
    assert 1000 < gap_k < 3000 and gap_v > 5000                         # kein Überlappen
    assert all(40.0 < p[0] < 40.4 and 8.0 < p[1] < 8.4 for p in atoll_pts)      # Meer westlich von Klaus Island vor Sardinien


def test_badges_for_atoll():
    ids = {b["id"] for b in badges.badge_catalog()}
    assert {"route_ringrunde", "route_stegpfad", "route_sandbankschleife", "ueber_lagune", "ueber_bruecke", "ort_stelzenhain"} <= ids
    state = badges.empty_state()
    facts = {"run_id": "x1", "start": "2026-12-01", "finished": True, "distance_m": 6400.0, "course_id": "lagunen_atoll",
             "edge_counts": {"steg_nord": 1, "steg_sued": 1}, "nodes": ["n_pfahldorf"], "routes": ["stegpfad"], "duck": False,
             "islands": ["lagunen_atoll"], "ghost": None, "duel": (0, 0), "key": None, "avg_kmh": None}
    earned = badges.apply_facts(state, facts)
    assert {"ueber_lagune", "ort_stelzenhain", "route_stegpfad"} <= set(earned)


def _node(script):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    url = (STATIC / "klang.js").as_uri()
    full = f"import {{ moodFor, isLagoon, createTriggers, LAGOON_PROGRESSION, MAX_OUT }} from '{url}';\n{script}"
    res = subprocess.run([NODE, "--input-type=module", "-e", full], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_lagoon_mood_is_chillout():
    out = _node("""
const snap = (id, kmh) => ({ state: 'running', profile: [[0, 60, 5, 5], [60, 120, 12, 12]], current_step: { target_speed: { kmh } }, scene3d: { course_id: id } });
const tr = createTriggers(); tr.onSnapshot({ state: 'running', scene3d: {} });
console.log(JSON.stringify({ calm: moodFor(snap('lagunen_atoll', 4)), drive: moodFor(snap('lagunen_atoll_follow', 12)), arch: isLagoon(snap('lagunen_atoll_archipel', 5)),
  klaus: moodFor(snap('klaus_island', 4)), off: moodFor({ state: 'paused', scene3d: { course_id: 'lagunen_atoll' } }).mode,
  bridge: tr.onSnapshot({ state: 'running', scene3d: { transfer: { style: 'bridge' } } }), max: MAX_OUT }));""")
    assert out["calm"]["lagoon"] and 86 <= out["calm"]["bpm"] <= 94 and out["calm"]["mode"] == "calm"
    assert out["drive"]["lagoon"] and 94 <= out["drive"]["bpm"] <= 104 and out["arch"] and "lagoon" not in out["klaus"]
    assert out["off"] == "off" and out["bridge"] == [{"type": "ferry", "bridge": True}] and out["max"] == 0.12


def test_static_files_are_wired_and_clean():
    for name in ("lagoon.js", "lagoon_props.js", "deck.js", "ferry.js"):
        text = (STATIC / "3d" / name).read_text(encoding="utf-8")
        assert "api." not in text and "fetch(" not in text and "WebSocket" not in text
    assert "lagoon: LAGOON_THEME" in (STATIC / "3d" / "theme.js").read_text(encoding="utf-8")
    assert "lagoon: RAMP_LAGOON" in (STATIC / "karte-model.js").read_text(encoding="utf-8")
    assert "lagunen_atoll" in (STATIC / "course-choice.js").read_text(encoding="utf-8")
    assert "buildDeck" in (STATIC / "3d" / "ferry.js").read_text(encoding="utf-8")


# ------------------------------------------------------------------ GPS/FIT der Überfahrt (Fähre und Brücke)
@pytest.mark.parametrize("rid,start", [("bruecke_atoll", "klaus_island"), ("faehre_vulkaninsel", "klaus_island")])
def test_fit_pauses_at_transfer_without_gps_jump(rid, start):
    import io
    from datetime import datetime, timedelta, timezone

    fitdecode = pytest.importorskip("fitdecode")
    from myrun_training.courses.geomap import geo_track_for_choice
    from myrun_training.fit.export import build_fit

    run = A.build_run(catalog.get_course(A.extended_id(start)), rid, "scenery", catalog.get_course)
    t = run.tracker
    total = next(r for r in t.net.routes if r["id"] == rid)["length_m"] + 60
    t.advance(total)
    choice = {"kind": "island_fixed", "id": A.extended_id(start), "archipelago": "klaus_archipel", "route": t.summary(total)}
    track = geo_track_for_choice(choice, total)
    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    samples, d, wc = [{"elapsed_s": 0.0, "wallclock": t0.isoformat(timespec="seconds"), "state": "starting", "step_index": 1,
                       "speed_meas_kmh": 0.0, "distance_m": 0.0, "connected": True}], 0.0, t0
    n = 0
    while d < total:
        n += 1
        d += 10.0
        wc = t0 + timedelta(seconds=n)
        samples.append({"elapsed_s": float(n), "wallclock": wc.isoformat(timespec="seconds"), "state": "running", "step_index": 1,
                        "speed_set_kmh": 36.0, "speed_meas_kmh": 36.0, "incline_set_pct": 0.0, "incline_meas_pct": 0.0,
                        "distance_m": round(d, 1), "hr_bpm": 120, "connected": True})
    samples.append({**samples[-1], "state": "finishing", "speed_meas_kmh": 0.0})
    summary = {"format": "myrun_training.run", "version": 1, "user_id": "anna", "start": t0.isoformat(), "end": wc.isoformat(),
               "time_scale": 1.0, "outcome": "finished", "workout": {"id": "t", "name": "T"}, "steps": [{"index": 1, "duration_s": n}],
               "totals": {"elapsed_s": n, "distance_m": d}, "course3d": choice}
    data = build_fit(summary, samples, course3d=track)
    rows = []
    with fitdecode.FitReader(io.BytesIO(data)) as r:
        for f in r:
            if f.frame_type == fitdecode.FIT_FRAME_DATA and f.name in ("record", "event"):
                row = {x.name: x.value for x in f.fields}
                row["_t"] = f.name
                rows.append(row)
    events = [r for r in rows if r["_t"] == "event" and r.get("event") == "timer"]
    types = [e["event_type"] for e in events]
    assert types.count("stop_all") == 2 and types.count("start") == 2          # virtuelle Pause an der Überfahrt plus Ende
    running, last, jumps = False, None, 0
    dists = []
    for r in rows:
        if r["_t"] == "event" and r.get("event") == "timer":
            running = r["event_type"] == "start"
            last = None
        elif r["_t"] == "record" and r.get("position_lat") is not None:
            assert running                                                          # kein Record zwischen stop und start
            p = (r["position_lat"] * 180 / 2 ** 31, r["position_long"] * 180 / 2 ** 31)
            if last is not None and haversine_m(last, p) > 25:
                jumps += 1
            last = p
            dists.append(r["distance"])
    assert jumps == 0 and dists == sorted(dists) and len(dists) > 30                # Distanz stetig und monoton
