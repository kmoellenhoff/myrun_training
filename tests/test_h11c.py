# SPDX-License-Identifier: EUPL-1.2
"""H11c: Stadion als Ort auf Klaus Island (Wegenetz mit Schleifenkante, Route „Stadion“, Gelände, GPS) und die neue
Streckenauswahl beim Laden (Abbildung auf die API, Oberfläche)."""

import copy
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import wait_until
from test_engine import ERig, seg, workout
from test_h11b import island_choice, run_island
from test_web import client, training  # noqa: F401

from myrun_training.courses import catalog
from myrun_training.courses.course3d import Course3DError, validate_course3d
from myrun_training.courses.geomap import geo_track_for_choice
from myrun_training.courses.island_network import (
    STADIUM_CLEAR_M, stadium_distance, stadium_to_local, stadium_to_world,
)
from myrun_training.courses.network import Network, RouteChoiceError, RouteGeometry, RouteTracker
from myrun_training.courses.terrain_incline import band_incline_pct, raw_slope_pct
from myrun_training.courses.track400 import interior_objects, lap_path
from myrun_training.history import ghost_course_key
from myrun_training.users import UserProfile
from myrun_training.web.api import KIND_COURSE_IDS, parse_course3d_choice

NODE = shutil.which("node")
STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})


@pytest.fixture(scope="module")
def island():
    return catalog.get_course("klaus_island")


@pytest.fixture
def net(island):
    return Network(island["network"])


@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


def edge(island, edge_id):
    return next(e for e in island["network"]["edges"] if e["id"] == edge_id)


def point_in_polygon(p, poly):
    inside = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > p[1]) != (by > p[1]) and p[0] < (bx - ax) * (p[1] - ay) / (by - ay) + ax:
            inside = not inside
    return inside


# ------------------------------------------------------------------ Teil B: Netz mit Schleifenkante
def test_network_has_stadium_nodes_edges_and_route(island):
    n = island["network"]
    ids = {e["id"] for e in n["edges"]}
    assert {"kueste_1", "kueste_1b", "stadion_zufahrt", "stadion_runde", "stadion_zurueck"} <= ids
    nodes = {x["id"]: x for x in n["nodes"]}
    assert nodes["n_stadion_ab"]["name"] == "Weggabel Stadion" and nodes["n_stadion"]["default_edge"] == "stadion_zurueck"
    loop = edge(island, "stadion_runde")
    assert loop["from"] == loop["to"] == "n_stadion" and loop["length_m"] == 400.0
    assert loop["path"][0] == loop["path"][-1]
    assert edge(island, "stadion_zufahrt")["from"] == "n_stadion_ab" and edge(island, "stadion_zufahrt")["to"] == "n_stadion"
    assert edge(island, "stadion_zurueck")["to"] == "n_dorf_ab"
    net_ = Network(n)                       # Richtungsworte eindeutig: der Rückweg mündet tangential in die Küste
    assert net_.directions("stadion_zurueck", [e for e in net_.out["n_dorf_ab"] if not e.endswith("~r")]) == {"kueste_2": "geradeaus", "dorf_a": "links"}
    assert net_.directions("kueste_1", [e for e in net_.out["n_stadion_ab"] if not e.endswith("~r")]) == {"kueste_1b": "geradeaus", "stadion_zufahrt": "links"}
    assert net_.directions("stadion_zufahrt", [e for e in net_.out["n_stadion"] if not e.endswith("~r")]) == {"stadion_runde": "geradeaus", "stadion_zurueck": "rechts"}
    route = next(r for r in n["routes"] if r["id"] == "stadion")
    assert route["edges"] == ["stadion_runde"] and route["length_m"] == 400.0
    # die Küstenrunde bleibt unverändert 10 km lang, die erste Küstenkante ist an der Weggabel geteilt
    assert sum(edge(island, e)["length_m"] for e in n["default_route"]) == pytest.approx(10_000.0, abs=0.1)
    assert n["default_route"][:2] == ["kueste_1", "kueste_1b"]
    assert edge(island, "kueste_1")["length_m"] + edge(island, "kueste_1b")["length_m"] == pytest.approx(248.0, abs=0.1)


def test_loop_edge_must_be_closed_and_default_edge_must_leave_the_node(island):
    broken = copy.deepcopy(island)
    next(e for e in broken["network"]["edges"] if e["id"] == "stadion_runde")["path"][-1] = [0.0, 0.0]
    with pytest.raises(Course3DError):
        validate_course3d(broken)
    broken = copy.deepcopy(island)
    next(n for n in broken["network"]["nodes"] if n["id"] == "n_stadion")["default_edge"] = "kueste_3"
    with pytest.raises(Course3DError, match="default_edge"):
        validate_course3d(broken)


def test_stadium_geometry_is_the_standard_track_moved_to_the_island(island):
    site = island["scenery"]["stadium"]
    loop = edge(island, "stadion_runde")["path"]
    local = lap_path()
    assert len(loop) == len(local) + 1
    for world, lp in zip(loop, local):
        wx, wy = stadium_to_world(site, tuple(lp))
        assert math.dist(world, (wx, wy)) < 0.01
        assert math.dist(stadium_to_local(site, tuple(world)), lp) < 0.01
    # Normmaße: Geraden 84,39 m, Radius 36,5 m + 0,3 m Messlinie (Start/Ziel am Ostende der südlichen Geraden)
    sx, sy = stadium_to_local(site, tuple(loop[0]))
    assert sx == pytest.approx(42.195, abs=0.01) and sy == pytest.approx(-36.8, abs=0.01)
    assert site["objects"] == interior_objects() and site["lap_m"] == 400.0
    assert site["loop_edge"] == "stadion_runde"


def test_stadium_site_is_dry_flat_and_free(island):
    site = island["scenery"]["stadium"]
    land = [tuple(p) for p in island["scenery"]["land"]]
    center = (site["x"], site["y"])
    assert point_in_polygon(center, land)
    # Wasser weit weg: Mittelpunkt, Torseite und alle Ecken der Fläche liegen im Land und weit hinter dem Strand
    for local in ((0, 0), (110, 0), (-110, 0), (0, -170), (0, 110), (130, -100)):
        p = stadium_to_world(site, local)
        assert point_in_polygon(p, land), local
    main = [tuple(p) for p in island["path"]]
    nearest = min(stadium_distance(site, p) for p in main)
    assert nearest > 120.0                                       # Fläche (Kern 92 m + Übergang 36 m) berührt die Küste nicht
    # keine fremden Wege auf der Fläche; die Zufahrt, der Rückweg und die Rundkante gehören dazu
    for e in island["network"]["edges"]:
        if e["id"].startswith(("stadion", "kueste_1")):
            continue
        assert min(stadium_distance(site, tuple(p)) for p in e["path"]) > 128.0, e["id"]
    # keine Palmen/Felsen im Stadionbereich
    for o in island["scenery"]["objects"]:
        assert stadium_distance(site, (o["x"], o["y"])) >= STADIUM_CLEAR_M, o


def test_stadium_edges_are_flat_and_return_falls_gently(island):
    net_ = island["network"]
    h = edge(island, "stadion_zufahrt")["elevation"]
    assert len({round(p[1], 3) for p in h}) == 1
    assert len({round(p[1], 3) for p in edge(island, "stadion_runde")["elevation"]}) == 1
    back = edge(island, "stadion_zurueck")["elevation"]
    assert back[0][1] >= back[-1][1] and all(b[1] <= a[1] + 1e-9 for a, b in zip(back, back[1:]))
    assert abs(back[0][1] - h[0][1]) < 0.01
    assert net_["default_route"][0] == "kueste_1"


# ------------------------------------------------------------------ Routenführung mit Schleife
def test_route_stadion_starts_on_the_loop_and_repeats(net):
    t = RouteTracker(net, "stadion")
    assert t.position(0.0) == ("stadion_runde", 0.0)
    t.advance(2_000.0)
    assert [s.edge_id for s in t.segments[:5]] == ["stadion_runde"] * 5
    assert t.segments[2].start_m == pytest.approx(800.0, abs=0.01)
    edge_id, off = t.position(1_050.0)
    assert edge_id == "stadion_runde" and off == pytest.approx(250.0, abs=0.01)
    assert t.deviates is False and t.taken == []
    j = t.next_junction(1_050.0)
    assert j["node_id"] == "n_stadion" and j["default_edge_id"] == "stadion_runde" and j["distance_m"] == pytest.approx(150.0, abs=0.01)
    assert {o["edge_id"] for o in j["options"]} == {"stadion_runde", "stadion_zurueck", "stadion_zufahrt~r"}


def test_route_stadion_leave_after_a_choice_and_rejoin_the_coast(net):
    t = RouteTracker(net, "stadion")
    t.choose(300.0, "n_stadion", "stadion_zurueck")
    assert t.position(399.0)[0] == "stadion_runde" and t.position(401.0)[0] == "stadion_zurueck"
    assert t.deviates and t.taken == [{"node_id": "n_stadion", "edge_id": "stadion_zurueck", "at_m": 400.0}]
    back = net.length("stadion_zurueck")
    assert t.position(400.0 + back + 5.0)[0] == "kueste_2"                 # danach die Küste (kein Zurück ins Stadion)
    # ohne Wahl: weiter im Kreis
    t2 = RouteTracker(net, "stadion")
    t2.advance(3_000.0)
    assert {s.edge_id for s in t2.segments} == {"stadion_runde"}


def test_turn_into_the_stadium_and_out_again_from_the_coast(net):
    t = RouteTracker(net)                                               # Küstenrunde, am Hafen gestartet
    j = t.next_junction(0.0)
    assert j["node_id"] == "n_stadion_ab" and j["distance_m"] == pytest.approx(100.0, abs=0.1)
    dirs = {o["edge_id"]: o["direction"] for o in j["options"]}
    assert dirs == {"stadion_zufahrt": "links", "kueste_1b": "geradeaus"} and j["default_edge_id"] == "kueste_1b"
    t.choose(50.0, "n_stadion_ab", "stadion_zufahrt")
    d_node = 100.01 + net.length("stadion_zufahrt")
    assert t.position(120.0)[0] == "stadion_zufahrt"
    # am Stadionknoten: Vorgabe „Zurück zur Küste“, hier zwei Runden gewählt
    j = t.next_junction(d_node - 80.0)
    assert j["node_id"] == "n_stadion" and j["default_edge_id"] == "stadion_zurueck"
    dirs = {o["edge_id"]: o["direction"] for o in j["options"]}
    assert dirs["stadion_runde"] == "geradeaus" and dirs["stadion_zurueck"] == "rechts"
    assert "stadion_runde~r" in dirs
    t.choose(d_node - 80.0, "n_stadion", "stadion_runde")
    assert t.position(d_node + 10.0)[0] == "stadion_runde"
    t.choose(d_node + 200.0, "n_stadion", "stadion_runde")              # zweite Runde
    assert t.position(d_node + 410.0)[0] == "stadion_runde" and t.segments[-1].start_m == pytest.approx(d_node + 400.0, abs=0.1)
    out_at = d_node + 800.0                                             # dritte Passage ohne Wahl: Vorgabe zur Küste
    assert t.position(out_at + 10.0)[0] == "stadion_zurueck"
    back = net.length("stadion_zurueck")
    assert t.position(out_at + back + 5.0)[0] == "kueste_2"             # zurück auf der Küste hinter dem Dorfabzweig
    assert t.deviates and [c["edge_id"] for c in t.taken] == ["stadion_zufahrt", "stadion_runde", "stadion_runde"]
    summary = t.summary(out_at + back + 5.0)
    assert [e["edge_id"] for e in summary["edges"]] == [
        "kueste_1", "stadion_zufahrt", "stadion_runde", "stadion_runde", "stadion_zurueck", "kueste_2"]


def test_edges_ahead_and_upcoming_work_with_loops(net):
    t = RouteTracker(net, "stadion")
    ahead = t.edges_ahead(10.0, 1_300.0)
    assert [e for e, _ in ahead] == ["stadion_runde"] * 4
    assert t.pending == {} and len(t.segments) >= 1
    t.choose(100.0, "n_stadion", "stadion_zurueck")
    ahead = t.edges_ahead(10.0, 600.0)
    assert [e for e, _ in ahead][:2] == ["stadion_runde", "stadion_zurueck"]
    up = t.upcoming(10.0)
    assert up[0] == "n_stadion" and up[1] == "stadion_runde" and up[2] == pytest.approx(390.0, abs=0.01)


def test_other_routes_pass_the_stadium_without_a_turn(net, island):
    for route in island["network"]["routes"]:
        if route["id"] == "stadion":
            continue
        assert "stadion_zufahrt" not in route["edges"]
        t = RouteTracker(net, route["id"])
        t.advance(route["length_m"] + 100.0)
        assert not any(s.edge_id.startswith("stadion") for s in t.segments), route["id"]


# ------------------------------------------------------------------ Steigung: im Stadion 0 %
def test_terrain_slope_is_zero_in_the_stadium_and_on_the_access(net):
    t = RouteTracker(net, "stadion")
    for d in range(0, 3_000, 37):
        assert band_incline_pct(raw_slope_pct(t, float(d)), 100.0) == 0.0
    t = RouteTracker(net)
    t.choose(10.0, "n_stadion_ab", "stadion_zufahrt")
    zufahrt_end = 100.01 + net.length("stadion_zufahrt")
    for d in range(120, int(zufahrt_end) - 45, 10):                      # Zufahrt komplett flach (Fenster 40 m)
        assert raw_slope_pct(t, float(d)) == pytest.approx(0.0, abs=1e-9), d
    t.choose(zufahrt_end - 10.0, "n_stadion", "stadion_runde")
    t.advance(zufahrt_end + 405.0)
    for d in range(int(zufahrt_end) + 5, int(zufahrt_end) + 360, 25):          # auf der Bahn flach
        assert band_incline_pct(raw_slope_pct(t, float(d)), 100.0) == 0.0
    t2 = RouteTracker(net, "stadion")
    t2.choose(100.0, "n_stadion", "stadion_zurueck")
    for d in range(405, 400 + int(net.length("stadion_zurueck")) - 45, 15):    # der Rückweg fällt: nie bergauf
        assert band_incline_pct(raw_slope_pct(t2, float(d)), 100.0) == 0.0


async def test_terrain_mode_in_the_stadium_sends_flat_incline(er, island):
    await run_island(er, island, route="stadion", strength=100.0)
    eng = er.engine
    eng._distance = 1_234.0
    await wait_until(lambda: eng.snapshot()["terrain_incline_pct"] is not None, what="Basis")
    snap = eng.snapshot()
    assert snap["terrain_raw_pct"] == pytest.approx(0.0, abs=1e-9) and snap["terrain_incline_pct"] == 0.0
    assert snap["scene3d"]["edge_id"] == "stadion_runde" and snap["scene3d"]["edge_offset_m"] == pytest.approx(34.0, abs=0.2)
    await wait_until(lambda: er.sim.incline_set == 0.0, what="Band flach")
    er.assert_whitelist()


# ------------------------------------------------------------------ GPS, FIT, Historie
def test_gps_of_stadium_laps_repeats_and_stays_on_the_track(island):
    choice = {"kind": "island_fixed", "id": "klaus_island", "route_id": "stadion", "length_m": 10_000.0, "closed": True}
    route = {"route_id": "stadion", "deviates": False,
             "edges": [{"edge_id": "stadion_runde", "start_m": 400.0 * i, "length_m": 400.0} for i in range(5)]}
    g = geo_track_for_choice({**choice, "route": route})
    assert g.route is not None
    for d in (0.0, 57.0, 199.0, 331.0):
        assert math.dist(g.local_at(d), g.local_at(d + 400.0)) < 0.01
        assert math.dist(g.local_at(d), g.local_at(d + 1600.0)) < 0.01
    site = island["scenery"]["stadium"]
    for d in range(0, 800, 40):
        lx, ly = stadium_to_local(site, g.local_at(float(d)))
        gx = max(abs(lx) - 42.195, 0.0)
        assert math.hypot(gx, ly) == pytest.approx(36.8, abs=0.1) or abs(abs(ly) - 36.8) < 0.1, d      # Messlinie
    lat, lon = g.position_at(10.0)
    assert 39.0 < lat < 41.0 and 8.0 < lon < 9.0


def test_old_runs_with_the_unsplit_first_edge_keep_their_track(island):
    old = {"edges": [{"edge_id": "kueste_1", "start_m": 0.0, "length_m": 248.0},
                     {"edge_id": "dorf_a", "start_m": 248.0, "length_m": 574.1}],
           "choices": [{"node_id": "n_dorf_ab", "edge_id": "dorf_a", "at_m": 248.0}], "deviates": True}
    c = {"kind": "island_fixed", "id": "klaus_island", "length_m": 10_000.0, "closed": True, "route": old}
    g = geo_track_for_choice(c)
    coast = geo_track_for_choice({**c, "route": None})
    for d in (0.0, 50.0, 120.0, 200.0, 247.0):
        assert math.dist(g.local_at(d), coast.local_at(d)) < 0.5, d       # auf der Küste wie früher, kein Sprung
    # neue Läufe mit Zufahrt werden nicht „repariert“
    new = {"edges": [{"edge_id": "kueste_1", "start_m": 0.0, "length_m": 100.0},
                     {"edge_id": "stadion_zufahrt", "start_m": 100.0, "length_m": 190.6}], "deviates": True}
    g3 = geo_track_for_choice({**c, "route": new})
    assert RouteGeometry(island["network"], [("kueste_1", 0.0), ("stadion_zufahrt", 100.0)]).local_at(150.0) == g3.route.local_at(150.0)


def test_old_track_400_courses_and_history_keys_still_work():
    course = catalog.get_course("track_400")
    assert course["kind"] == "track_400" and course["length_m"] == 400.0
    assert KIND_COURSE_IDS["track_400"] == "track_400"
    g = geo_track_for_choice({"kind": "track_400", "id": "track_400"})
    assert g.route is None and len(g.outline()) >= 3
    k1 = ghost_course_key({"kind": "island_fixed", "id": "klaus_island", "route_id": "stadion"}, "w")
    k2 = ghost_course_key({"kind": "island_fixed", "id": "klaus_island"}, "w")
    k3 = ghost_course_key({"kind": "island_terrain", "id": "klaus_island", "route_id": "stadion"}, "w")
    assert k1["route_id"] == "stadion" and k2["route_id"] is None and k1 != k2 and k1 != k3


# ------------------------------------------------------------------ Teil A: Auswahl -> API
def test_api_accepts_the_stadium_route_for_every_island_kind(client):
    for kind in ("island_fixed", "island_follow", "island_terrain"):
        choice = parse_course3d_choice({"course3d": {"kind": kind, "route_id": "stadion"}})
        assert choice["kind"] == kind and choice["route_id"] == "stadion"
    r = client.get("/api/courses3d").json()
    island = next(c for c in r["courses"] if c["id"] == "klaus_island")
    assert {"id": "stadion", "name": "Stadion (400-m-Bahn)", "length_m": 400.0} in island["routes"]
    assert island["routes"][0]["id"] == "kuestenrunde"


def _node(script: str):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_ui_choice_mapping_for_all_combinations_in_node(island):
    url = (STATIC / "course-choice.js").as_uri()
    out = _node(f"""
import * as C from '{url}';
const rows = [];
const routes = {json.dumps([r["id"] for r in island["network"]["routes"]])};
for (const course of ['island', 'workout', 'none']) for (const incline of ['workout', 'terrain']) for (const view of ['scenery', 'follow'])
  for (const loop of [false, true]) for (const route of routes) {{
    const st = {{ ...C.DEFAULT_STATE, course, incline, view, loop, loop_km: 7.5, route }};
    rows.push({{ st, choice: C.stateToChoice(st, 60), q2: C.showInclineQuestion(st), q3: C.showViewQuestion(st) }});
  }}
console.log(JSON.stringify(rows));""")
    seen = set()
    for row in out:
        st, choice = row["st"], row["choice"]
        if st["course"] == "none":
            assert choice is None
            continue
        if st["course"] == "workout":
            assert choice == ({"kind": "loop_adapted", "loop_km": 7.5} if st["loop"] else {"kind": "workout_generated"})
            assert not row["q2"] and not row["q3"]
        else:
            expect = ("island_terrain" if st["incline"] == "terrain" else "island_follow" if st["view"] == "follow"
                      else "island_fixed")
            assert choice["kind"] == expect
            assert choice.get("route_id") == (None if st["route"] == "kuestenrunde" else st["route"])
            assert (choice.get("terrain_strength_pct") == 60.0) == (expect == "island_terrain")
            assert row["q2"] is True and row["q3"] is (st["incline"] == "workout")
            seen.add(expect)
        parsed = parse_course3d_choice({"course3d": choice})                  # die API nimmt jede Abbildung an
        assert parsed["kind"] == choice["kind"]
        if choice.get("route_id"):
            assert parsed["route_id"] == choice["route_id"]
    assert seen == {"island_fixed", "island_follow", "island_terrain"}


def test_ui_restores_old_saved_values_in_node():
    url = (STATIC / "course-choice.js").as_uri()
    out = _node(f"""
import * as C from '{url}';
const r = C.restoreState;
console.log(JSON.stringify({{
  none_saved: r(null), old_none: r({{ kind: 'none', loop_km: 5 }}),
  old_fixed: r({{ kind: 'island_fixed', loop_km: 5 }}, ''), old_follow_route: r({{ kind: 'island_follow' }}, 'gipfelrunde'),
  old_terrain: r({{ kind: 'island_terrain' }}, 'dorfrunde'), old_workout: r({{ kind: 'workout_generated' }}),
  old_loop: r({{ kind: 'loop_adapted', loop_km: 12 }}), old_track: r({{ kind: 'track_400' }}),
  garbage: r({{ kind: 'quatsch' }}), v2: r(JSON.parse(C.serializeState({{ course: 'island', route: 'stadion', incline: 'terrain', view: 'follow', loop: false, loop_km: 5 }}))),
  v2_bad: r({{ v: 2, course: 'x', route: 5, incline: 'y', view: 'z', loop: 'ja' }}),
  back: C.choiceToState({{ kind: 'island_terrain', route_id: 'stadion' }}),
}}));""")
    d = {"course": "island", "route": "kuestenrunde", "incline": "workout", "view": "scenery", "loop": False, "loop_km": 5}
    assert out["none_saved"] == d and out["old_none"]["course"] == "none"
    assert out["old_fixed"] == d
    assert out["old_follow_route"] == {**d, "route": "gipfelrunde", "view": "follow"}
    assert out["old_terrain"] == {**d, "route": "dorfrunde", "incline": "terrain"}
    assert out["old_workout"]["course"] == "workout" and out["old_workout"]["loop"] is False
    assert out["old_loop"]["course"] == "workout" and out["old_loop"]["loop"] is True and out["old_loop"]["loop_km"] == 12
    assert out["old_track"] == {**d, "route": "stadion"}                    # 400-m-Bahn -> Klaus Island, Route Stadion
    assert out["garbage"] == d
    assert out["v2"] == {**d, "route": "stadion", "incline": "terrain", "view": "follow"}
    assert out["v2_bad"] == d
    assert out["back"] == {**d, "route": "stadion", "incline": "terrain"}


def test_ui_texts_and_cards_in_the_source():
    js = (STATIC / "course-choice-ui.js").read_text(encoding="utf-8")
    logic = (STATIC / "course-choice.js").read_text(encoding="utf-8")
    for text in ("Klaus Island", "Workout-Strecke", "Keine 3D-Strecke", "aus dem Workout", "aus dem Gelände der Insel",
                 "feste Kulisse", "Weg folgt Band", "als Runde von", "1  Strecke", "2  Steigung", "3  Darstellung"):
        assert text in js, text
    assert "track_400" in logic and "island_terrain" in logic and "loop_adapted" in logic and "workout_generated" in logic
    assert "fetch(" not in logic and "api." not in logic


def test_new_3d_files_have_no_network_access():
    for name in ("scenery.js", "terrain.js", "route.js", "stadium_fun.js", "props.js"):
        text = (STATIC / "3d" / name).read_text(encoding="utf-8")
        assert "fetch(" not in text and "WebSocket" not in text and not re.search(r"\bapi\.", text), name
