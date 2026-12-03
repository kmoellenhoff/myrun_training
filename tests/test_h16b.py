# SPDX-License-Identifier: EUPL-1.2
"""H16b: Vulkaninsel als eigenständige, direkt wählbare Insel (Kurs, Wegenetz, Höhen, GPS-Lage, Auswahl/API, Abzeichen)."""

import asyncio
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import wait_until
from test_engine import ERig, seg, workout
from test_scene3d import load_with
from test_web import client, start_running, training, wait  # noqa: F401

from myrun_training import badges
from myrun_training.courses import catalog
from myrun_training.courses.course3d import Course3DError, validate_course3d
from myrun_training.courses.geomap import build_geo_track, geo_track_for_choice
from myrun_training.courses.island3d import local_to_geo
from myrun_training.courses.network import Network, RouteTracker
from myrun_training.courses.terrain_incline import band_incline_pct, raw_slope_pct
from myrun_training.courses.volcano_island import BAR_LABEL, BREWERY_LABEL, volcano_island_course3d
from myrun_training.courses.volcano_model import RIM_H, RIM_R, load_base
from myrun_training.users import UserProfile
from myrun_training.virtual_course import haversine_m
from myrun_training.web.api import island_course_id, parse_course3d_choice

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")
USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})


@pytest.fixture(scope="module")
def volcano():
    return catalog.get_course("vulkaninsel")


@pytest.fixture(scope="module")
def follow():
    return catalog.get_course("vulkaninsel_follow")


@pytest.fixture(scope="module")
def klaus():
    return catalog.get_course("klaus_island")


def edges_of(course):
    return {e["id"]: e for e in course["network"]["edges"]}


def routes_of(course):
    return {r["id"]: r for r in course["network"]["routes"]}


def grades(edge, step=20.0):
    el = edge["elevation"]
    return [(b[1] - a[1]) / (b[0] - a[0]) * 100 for a, b in zip(el, el[1:]) if b[0] > a[0] and (b[0] - a[0]) <= step + 1e-6]


def start_of(course, route_id, edge_id):
    ed = edges_of(course)
    ids = routes_of(course)[route_id]["edges"]
    return sum(ed[e]["length_m"] for e in ids[:ids.index(edge_id)])


# ------------------------------------------------------------------ Kurs
def test_course_is_valid_deterministic_and_has_both_modes(volcano, follow):
    from myrun_training.courses.network import bidirectional_network
    again = volcano_island_course3d("island_fixed")
    again["network"] = bidirectional_network(again["network"])
    assert json.dumps(again, sort_keys=True) == json.dumps(volcano, sort_keys=True)          # fester Seed
    for c, kind, cid in ((volcano, "island_fixed", "vulkaninsel"), (follow, "island_follow", "vulkaninsel_follow")):
        validate_course3d(c)
        assert c["kind"] == kind and c["id"] == cid and c["closed"] is True and c["length_m"] == 7000.0
        assert c["scenery"]["theme"] == "volcano" and c["scenery"]["water_level_m"] == 0.0
    assert follow["elevation"] == {"mode": "follow_incline", "profile": []}
    assert volcano["elevation"]["mode"] == "static" and volcano["elevation"]["profile"][-1][0] == 7000.0
    assert {e["id"]: e["elevation"] for e in follow["network"]["edges"]} == {e["id"]: e["elevation"] for e in volcano["network"]["edges"]}
    with pytest.raises(Course3DError):
        volcano_island_course3d("mond")
    markers = {m["label"] for m in volcano["markers"]}
    assert {"Start", "Ziel", "1 km", "6 km"} <= markers and "7 km" not in markers


def test_catalog_lists_the_island_with_routes_and_maps_modes(volcano):
    ids = catalog.course_ids()
    assert "vulkaninsel" in ids and "vulkaninsel_follow" in ids and "klaus_island" in ids
    listed = {c["id"]: c for c in catalog.list_courses()}
    assert [r["id"] for r in listed["vulkaninsel"]["routes"]] == ["aschenkueste", "lavafeldweg", "serpentinen", "kraterrunde",
                                                                   "grosse_vulkanrunde"]
    assert listed["vulkaninsel_follow"]["routes"] == listed["vulkaninsel"]["routes"]
    assert catalog.island_of("vulkaninsel_follow") == "vulkaninsel" and catalog.island_of("klaus_island") == "klaus_island"
    assert catalog.island_of("track_400") is None and catalog.island_of(None) is None
    assert island_course_id("island_terrain", "vulkaninsel") == "vulkaninsel"
    assert island_course_id("island_follow", "vulkaninsel") == "vulkaninsel_follow"
    assert island_course_id("island_follow") == "klaus_island_follow"          # Vorgabe wie vor H16b


def test_klaus_island_is_unchanged(klaus):
    """Die Verallgemeinerung von island3d (Länge im Rahmen) ändert Klaus Island nicht."""
    assert klaus["length_m"] == 10000.0 and len(klaus["path"]) == 2500
    assert [r["id"] for r in klaus["network"]["routes"]][:2] == ["kuestenrunde", "dorfrunde"]


# ------------------------------------------------------------------ Wegenetz und Routen
def test_network_has_places_names_and_a_dock_node_without_edges(volcano):
    net = volcano["network"]
    nodes = {n["id"]: n for n in net["nodes"]}
    assert nodes["n_hafen"]["name"] == "Aschenkai" and nodes["n_kraterrand"]["name"] == "Kraterrand"
    assert nodes["n_lava"]["name"] == "Lavafeld Schwarzfurt" and nodes["n_kraterrand"]["default_edge"] == "rim_kurz"
    dock = nodes["n_anleger"]
    assert dock["name"] == "Fähranleger Aschenkai"
    assert not [e for e in net["edges"] if dock["id"] in (e["from"], e["to"])]          # H16a schließt ihn später an
    assert volcano["scenery"]["ferry"]["node"] == "n_anleger"
    pier = next(o for o in volcano["scenery"]["objects"] if o["type"] == "pier")
    head = next(o for o in volcano["scenery"]["objects"] if o["type"] == "ferry_dock")
    assert math.dist((pier["x"], pier["y"]), (head["x"], head["y"])) == pytest.approx(30.0, abs=6.0)
    assert (dock["x"], dock["y"]) == (head["x"], head["y"])
    # Anleger im Wasser: außerhalb des Landumrisses
    land = volcano["scenery"]["land"]
    inside = False
    for k in range(len(land)):
        (ax, ay), (bx, by) = land[k - 1], land[k]
        if (ay > dock["y"]) != (by > dock["y"]) and dock["x"] < (bx - ax) * (dock["y"] - ay) / (by - ay) + ax:
            inside = not inside
    assert not inside


def test_routes_lengths_and_edges(volcano):
    ed, rt = edges_of(volcano), routes_of(volcano)
    assert set(rt) == {"aschenkueste", "lavafeldweg", "serpentinen", "kraterrunde", "grosse_vulkanrunde"}
    assert rt["aschenkueste"]["length_m"] == pytest.approx(7000.0, abs=0.5)
    assert set(rt["aschenkueste"]["edges"]) == set(volcano["network"]["default_route"])
    assert {"serp_up", "rim_kurz", "abstieg"} <= set(rt["serpentinen"]["edges"]) and "rim_voll" not in rt["serpentinen"]["edges"]
    assert {"serp_up", "rim_voll", "abstieg"} <= set(rt["kraterrunde"]["edges"])
    assert {"lava_a", "lava_b"} <= set(rt["lavafeldweg"]["edges"]) and "serp_up" not in rt["lavafeldweg"]["edges"]
    assert {"lava_a", "lava_b", "serp_up", "rim_voll", "abstieg"} <= set(rt["grosse_vulkanrunde"]["edges"])
    assert 3 <= len(rt) <= 5
    for r in rt.values():
        assert r["length_m"] == pytest.approx(sum(ed[e]["length_m"] for e in r["edges"]), abs=0.1)
        assert r["edges"][0] == volcano["network"]["default_route"][0]            # jede Route beginnt am Hafen
    assert rt["serpentinen"]["length_m"] > 9000 and rt["kraterrunde"]["length_m"] > rt["serpentinen"]["length_m"]
    assert 800 < ed["rim_voll"]["length_m"] < 1400 and 200 < ed["rim_kurz"]["length_m"] < 500        # Kraterkante um ca. 235 m Radius


def test_tracker_follows_every_route_for_one_lap_and_repeats(volcano):
    net = Network(volcano["network"])
    for r in volcano["network"]["routes"]:
        t = RouteTracker(net, r["id"])
        t.advance(r["length_m"] * 2 - 1.0)
        seq = [s.edge_id for s in t.segments]
        assert seq[:len(r["edges"])] == r["edges"], r["id"]
        assert seq[len(r["edges"]):len(r["edges"]) * 2 - 1] == r["edges"][:len(r["edges"]) - 1], r["id"]     # nächste Runde


def test_default_at_the_serpentine_fork_is_the_coast_and_junction_options(volcano):
    net = Network(volcano["network"])
    t = RouteTracker(net)
    assert t.default_edge("n_serp_ab") == "kueste_2" and t.default_edge("n_lava_ab") == "kueste_4"
    j = RouteTracker(net, "kraterrunde").next_junction(1000.0)
    assert j["node_id"] == "n_serp_ab" and j["default_edge_id"] == "serp_up" and {o["edge_id"] for o in j["options"]} == {"kueste_2", "serp_up"}
    assert t.default_edge("n_kraterrand") == "rim_kurz"
    # Wahl an der Kraterkante: ganz herum statt kurz
    t2 = RouteTracker(net, "serpentinen")
    d_rim = start_of(volcano, "serpentinen", "rim_kurz")
    t2.choose(d_rim - 50.0, "n_kraterrand", "rim_voll")
    assert t2.position(d_rim + 10.0)[0] == "rim_voll" and t2.deviates


# ------------------------------------------------------------------ Höhen und Steigungen
def test_serpentines_are_steep_but_below_ten_percent(volcano):
    ed = edges_of(volcano)
    for eid in ("serp_up", "abstieg"):
        e = ed[eid]
        g = [abs(x) for x in grades(e)]
        assert 2000 < e["length_m"] < 3000
        assert max(g) <= 10.0 + 1e-6 and 0.6 * len(g) < sum(1 for x in g if 6.0 <= x <= 10.0), (eid, max(g))    # Abschnitte von 6 bis 10 %
        mean = abs(e["elevation"][-1][1] - e["elevation"][0][1]) / e["length_m"] * 100
        assert 7.0 <= mean <= 9.5
    up, down = ed["serp_up"]["elevation"], ed["abstieg"]["elevation"]
    assert up[-1][1] == pytest.approx(201.0, abs=0.5) and down[0][1] == pytest.approx(201.0, abs=0.5)
    assert 150 <= RIM_H <= 250 and max(p[1] for e in volcano["network"]["edges"] for p in e["elevation"]) == pytest.approx(RIM_H - 4, abs=4.0)


def test_volcano_is_much_steeper_than_klaus_island(volcano, klaus):
    def steepest(course):
        return max(abs(x) for e in course["network"]["edges"] for x in grades(e))
    def climb(course):
        return max(abs(e["elevation"][-1][1] - e["elevation"][0][1]) for e in course["network"]["edges"])
    assert steepest(volcano) >= 9.0 and climb(volcano) > 190 and climb(klaus) < 70


def test_coast_is_nearly_flat_and_node_heights_match(volcano):
    ed = edges_of(volcano)
    assert all(abs(x) < 4.0 for i in ed if i.startswith("kueste") for x in grades(ed[i]))
    assert ed["kueste_1"]["elevation"][0][1] == pytest.approx(1.5)            # Hafen niedrig (Steg, Anleger)
    for a, b in (("kueste_1", "serp_up"), ("kueste_2", "serp_up")):
        pass
    assert ed["serp_up"]["elevation"][0][1] == pytest.approx(ed["kueste_1"]["elevation"][-1][1], abs=0.01)
    assert ed["abstieg"]["elevation"][-1][1] == pytest.approx(ed["kueste_2"]["elevation"][-1][1], abs=0.01)
    for rim in ("rim_kurz", "rim_voll"):
        assert ed[rim]["elevation"][0][1] == ed[rim]["elevation"][-1][1] == pytest.approx(201.0)
        assert max(abs(x) for x in grades(ed[rim])) < 5.0
    assert min(p[1] for e in ed.values() for p in e["elevation"]) >= 1.5 - 1e-9


def test_terrain_slope_and_band_incline_on_the_serpentines(volcano):
    net = Network(volcano["network"])
    t = RouteTracker(net, "serpentinen")
    d0 = start_of(volcano, "serpentinen", "serp_up")
    raws = [raw_slope_pct(t, d0 + 100.0 + k * 40.0) for k in range(50)]
    assert 6.0 < sum(raws) / len(raws) < 10.0 and max(raws) <= 10.6 and min(raws) > 3.0
    assert max(band_incline_pct(r) for r in raws) >= 9.0                      # ungekappt bis ca. 10 %
    assert raw_slope_pct(t, start_of(volcano, "serpentinen", "abstieg") + 600.0) < -5.0           # bergab: negativ ...
    assert band_incline_pct(raw_slope_pct(t, start_of(volcano, "serpentinen", "abstieg") + 600.0)) == 0.0        # ... also 0 %


# ------------------------------------------------------------------ Kulisse
def test_scenery_landmarks_duck_and_chests(volcano):
    objs = volcano["scenery"]["objects"]
    by = {}
    for o in objs:
        by.setdefault(o["type"], []).append(o)
    assert {o["label"] for o in by["bar"]} == {BAR_LABEL} and by["brewery"][0]["label"] == BREWERY_LABEL == "Grog-Brauerei am Krater"
    assert len(by["chest"]) == 6 and [o["label"] for o in by["chest"]] == [f"{k} km" for k in range(1, 7)]
    assert len(by["duck"]) == 1 and by["pier"] and by["ferry_dock"]
    assert not by.get("monkey_statue_5") and not by.get("lighthouse")        # eigene Wahrzeichen, nichts von Klaus Island
    for kind in ("rock", "dead_tree", "ash_bush", "basalt"):
        assert len(by[kind]) >= 10, kind
    assert len(objs) < 1200                                                        # Leistungsbudget (instanziert)
    v = volcano["scenery"]["volcano"]
    assert v["rim_h"] == RIM_H and v["rim_r"] == RIM_R and len(v["flows"]) >= 3 and len(v["radii"]) == 72
    brew = by["brewery"][0]
    assert RIM_R < math.dist((brew["x"], brew["y"]), (v["cx"], v["cy"])) < RIM_R + 60                 # am Kraterrand
    # Gummiente: auf der Küstenkante vor dem Ziel, aber nicht an einer km-Marke
    duck = badges.duck_spot("vulkaninsel")
    assert duck is not None and duck[0] == "kueste_6"
    for o in by["chest"]:
        assert math.dist((o["x"], o["y"]), (by["duck"][0]["x"], by["duck"][0]["y"])) > 100


def test_objects_keep_off_the_roads_and_the_sea(volcano):
    pts = [tuple(p) for e in volcano["network"]["edges"] for p in e["path"]]
    land = volcano["scenery"]["land"]
    def inside(x, y):
        c = False
        for k in range(len(land)):
            (ax, ay), (bx, by) = land[k - 1], land[k]
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                c = not c
        return c
    for o in volcano["scenery"]["objects"]:
        if o["type"] in ("rock", "dead_tree", "ash_bush"):
            assert inside(o["x"], o["y"]), o
            assert min(math.dist((o["x"], o["y"]), p) for p in pts[::3]) > 3.5, o


# ------------------------------------------------------------------ GPS
def test_geo_position_is_a_checked_spot_west_of_klaus_island(volcano, klaus):
    origin, crater, path, _ = load_base()
    assert volcano["geo"] == {"origin_lat": origin[0], "origin_lon": origin[1]}
    assert 40.0 < origin[0] < 40.4 and 8.0 < origin[1] < 8.3                                  # Meer vor Sardiniens Westküste
    d_centres = haversine_m((volcano["geo"]["origin_lat"], volcano["geo"]["origin_lon"]),
                            (klaus["geo"]["origin_lat"], klaus["geo"]["origin_lon"]))
    assert 12_000 < d_centres < 20_000                                                        # „in der Nähe“, innerhalb des geprüften Radius
    track = build_geo_track(volcano)
    assert track.uses_course_geo is True and track.scale == 1.0
    kp = [local_to_geo(x, y, klaus["geo"]["origin_lat"], klaus["geo"]["origin_lon"]) for x, y in klaus["path"][::25]]
    vp = [track.local_to_geo(*p) for e in volcano["network"]["edges"] for p in e["path"][::10]]
    assert min(haversine_m(a, b) for a in vp for b in kp) > 8_000                           # Abstand zu Klaus Island
    assert max(haversine_m((origin[0], origin[1]), p) for p in vp) < 1_700                  # Insel mit Anleger bleibt klein


def test_geo_track_for_choice_follows_the_chosen_route(volcano):
    t = RouteTracker(Network(volcano["network"]), "kraterrunde")
    choice = {"kind": "island_terrain", "id": "vulkaninsel", "route": t.summary(5000.0), "route_id": "kraterrunde"}
    track = geo_track_for_choice(choice, 5000.0)
    assert track.route is not None and track.course_id == "vulkaninsel"
    lat0, lon0 = track.position_at(0.0)
    lat1, lon1 = track.position_at(3400.0)                                               # auf der Serpentine/Kraterrand
    assert haversine_m((lat0, lon0), (lat1, lon1)) > 300
    follow_choice = {"kind": "island_follow", "id": "vulkaninsel_follow"}
    assert geo_track_for_choice(follow_choice, 0.0).course_id == "vulkaninsel_follow"


def test_location_check_script_with_optional_packages():
    pytest.importorskip("global_land_mask")
    pytest.importorskip("timezonefinder")
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "check_course_location.py"), "--island", "vulkaninsel"],
                         capture_output=True, text=True, timeout=300)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "Ergebnis: bestanden" in res.stdout and "Europe/Rome" in res.stdout


def test_make_script_reproduces_the_stored_coast(tmp_path):
    out = tmp_path / "v.json"
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_vulkaninsel.py"), "-o", str(out)], check=True, capture_output=True)
    stored = ROOT / "src" / "myrun_training" / "courses" / "islands" / "vulkaninsel.json"
    assert json.loads(out.read_text(encoding="utf-8")) == json.loads(stored.read_text(encoding="utf-8"))
    assert "courses/islands/*.json" in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    from myrun_training.virtual_course import course_ids
    assert "vulkaninsel" not in course_ids()                          # kein virtueller GPS-Kurs der Nutzer


# ------------------------------------------------------------------ API-Abbildung (rückwärtskompatibel)
def parse(choice):
    return parse_course3d_choice({"course3d": choice})


def test_api_choice_accepts_island_and_keeps_old_choices_unchanged():
    assert parse({"kind": "island_fixed"}) == {"kind": "island_fixed", "loop_km": None, "route_id": None}            # alt: Klaus Island
    assert parse({"kind": "island_fixed", "island": "klaus_island"}) == {"kind": "island_fixed", "loop_km": None, "route_id": None}
    v = parse({"kind": "island_terrain", "island": "vulkaninsel", "route_id": "serpentinen", "terrain_strength_pct": 40})
    assert v == {"kind": "island_terrain", "loop_km": None, "route_id": "serpentinen", "island": "vulkaninsel", "terrain_strength_pct": 40.0}
    assert parse({"kind": "island_follow", "island": "vulkaninsel"})["island"] == "vulkaninsel"
    for bad in ({"kind": "island_fixed", "island": "mond"}, {"kind": "island_fixed", "island": 5},
                {"kind": "track_400", "island": "vulkaninsel"}, {"kind": "workout_generated", "island": "vulkaninsel"},
                {"kind": "loop_adapted", "loop_km": 5, "island": "klaus_island"}):
        with pytest.raises(Exception) as e:
            parse(bad)
        assert getattr(e.value, "status_code", 400) == 400


@pytest.mark.parametrize("kind,cid", [("island_fixed", "vulkaninsel"), ("island_follow", "vulkaninsel_follow"),
                                      ("island_terrain", "vulkaninsel")])
def test_api_load_volcano_for_each_kind(client, kind, cid):
    r = load_with(client, {"kind": kind, "island": "vulkaninsel", "route_id": "kraterrunde"})
    assert r.status_code == 200, r.text
    snap = training(client)
    assert snap["scene3d"]["course_id"] == cid and client.get("/api/training/course3d").json()["id"] == cid
    assert snap["island_mode"] == {"island_fixed": "scenery", "island_follow": "follow", "island_terrain": "terrain"}[kind]
    choice = client.app_state.engine.course3d_choice
    assert choice["id"] == cid and choice["route_id"] == "kraterrunde"
    assert client.app_state.engine._route.route_id == "kraterrunde"
    client.post("/api/stop")


def test_api_load_rejects_klaus_routes_on_the_volcano_and_vice_versa(client):
    assert load_with(client, {"kind": "island_fixed", "island": "vulkaninsel", "route_id": "gipfelrunde"}).status_code == 400
    assert load_with(client, {"kind": "island_fixed", "route_id": "kraterrunde"}).status_code == 400          # Klaus Island hat sie nicht
    assert load_with(client, {"kind": "island_fixed", "island": "vulkaninsel", "route_id": "stadion"}).status_code == 400
    assert load_with(client, {"kind": "island_fixed", "island": "mond"}).status_code == 400
    assert load_with(client, {"kind": "island_fixed", "route_id": "gipfelrunde"}).status_code == 200          # alt unverändert
    assert client.get("/api/training/course3d").json()["id"] == "klaus_island"


def test_api_island_mode_switch_stays_on_the_volcano(client):
    assert load_with(client, {"kind": "island_fixed", "island": "vulkaninsel", "route_id": "serpentinen"}).status_code == 200
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running")
    eng = client.app_state.engine
    tracker = eng._route
    r = client.post("/api/training/island_mode", json={"mode": "follow", "confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["island_mode"] == "follow" and r.json()["scene3d"]["course_id"] == "vulkaninsel_follow" and eng._route is tracker
    r = client.post("/api/training/island_mode", json={"mode": "terrain", "confirm": True, "terrain_strength_pct": 70})
    assert r.status_code == 200 and r.json()["scene3d"]["course_id"] == "vulkaninsel" and r.json()["incline_source"] == "terrain"
    r = client.post("/api/training/island_mode", json={"mode": "scenery", "confirm": True})
    assert r.status_code == 200 and r.json()["scene3d"]["course_id"] == "vulkaninsel"
    assert eng.course3d_choice["id"] == "vulkaninsel" and eng.course3d_choice["route_id"] == "serpentinen"
    client.post("/api/training/stop")


def test_api_ghost_candidates_know_the_island(client):
    r = client.get("/api/history/anna/ghost_candidates", params={"kind": "island_fixed", "island": "vulkaninsel", "route_id": "serpentinen"})
    assert r.status_code == 200 and r.json() == {"count": 0, "best": None, "last": None}
    assert client.get("/api/history/anna/ghost_candidates", params={"kind": "island_fixed", "island": "mond"}).status_code == 400
    from myrun_training.history import ghost_course_key
    assert ghost_course_key({"kind": "island_fixed", "id": "vulkaninsel", "route_id": "kraterrunde"}, None) != \
        ghost_course_key({"kind": "island_fixed", "id": "klaus_island", "route_id": "kraterrunde"}, None)       # eigener Geist-Kurs-Schlüssel
    assert ghost_course_key({"kind": "island_fixed", "id": "vulkaninsel"}, None)["id"] == "vulkaninsel"


# ------------------------------------------------------------------ Gelände-Modus über den bestehenden Pfad (SafetyGuard)
@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


async def run_terrain(er, course, route, user=USER, dur=3600, v=3.0):
    er.engine.load(workout(seg(dur=dur, v0=v, i0=1.0)), user)
    er.engine.set_course3d(course, {"kind": "island_terrain", "id": course["id"], "loop_km": None, "route_id": route},
                           incline_source="terrain", terrain_strength_pct=100.0)
    await er.rig.tm.connect()
    rep = await er.engine.prepare()
    assert rep.ready
    await er.engine.start()
    await er.until_step(1)


async def test_steep_serpentines_are_capped_by_the_user_limit(tmp_path, volcano):
    r = ERig(tmp_path)
    try:
        capped = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, max_incline_pct=6.0)
        await run_terrain(r, volcano, "serpentinen", user=capped)
        r.engine._distance = start_of(volcano, "serpentinen", "serp_up") + 900.0
        await wait_until(lambda: r.sim.incline_set >= 5.5, what="Steigung bis zur Grenze")
        snap = r.engine.snapshot()
        assert snap["terrain_raw_pct"] > 6.5                                       # das Gelände ist steiler ...
        await asyncio.sleep(0.4)
        assert r.sim.incline_set <= 6.0 + 1e-9                                      # ... die Grenze (SafetyGuard) kappt serverseitig
        r.assert_whitelist()                                                         # keine neuen Befehle
    finally:
        await r.close()


async def test_terrain_mode_on_the_volcano_follows_ramp_limit_and_goes_flat_downhill(er, volcano):
    await run_terrain(er, volcano, "serpentinen")
    eng = er.engine
    d0 = start_of(volcano, "serpentinen", "serp_up")
    eng._distance = d0 + 900.0
    await wait_until(lambda: er.sim.incline_set > 6.5, what="Gelände steil")
    assert er.sim.incline_set <= 12.0                                                 # Grenze des SafetyGuard (Standard)
    assert eng.snapshot()["terrain_incline_pct"] % 0.5 == 0
    eng._distance = start_of(volcano, "serpentinen", "abstieg") + 500.0                # bergab: 0 %
    eng._terrain_refresh()
    await wait_until(lambda: eng.snapshot()["terrain_incline_pct"] == 0.0, what="bergab 0 %")
    er.assert_whitelist()


async def test_global_limit_still_caps_speed_on_the_volcano(tmp_path, volcano):
    r = ERig(tmp_path, cap=True)
    try:
        await run_terrain(r, volcano, "kraterrunde", v=6.0)
        await asyncio.sleep(0.2)
        assert r.sim.speed_set <= 3.0 + 1e-9
    finally:
        await r.close()


# ------------------------------------------------------------------ Abzeichen (H14)
def summary_for(course_id, route_id, distance, kind="island_fixed"):
    t = RouteTracker(Network(catalog.get_course(course_id)["network"]), route_id)
    choice = {"kind": kind, "id": course_id, "route_id": route_id, "route": t.summary(distance)}
    return {"run_id": "20261130T080000", "start": "2026-11-30T08:00:00+00:00", "outcome": "finished", "workout": {"id": "kurz"},
            "totals": {"distance_m": distance, "elapsed_s": distance / 2.5}, "course3d": choice}


def test_badges_for_the_volcano_places_and_routes(volcano):
    cat = badges.badge_catalog()
    ids = [b["id"] for b in cat]
    assert len(ids) == len(set(ids))                                                  # keine doppelten Abzeichen-IDs
    assert {"route_aschenkueste", "route_lavafeldweg", "route_serpentinen", "route_kraterrunde", "route_grosse_vulkanrunde",
            "ort_kraterrand", "ort_lavafeld", "kuestenrunde", "route_dorfrunde"} <= set(ids)
    by = {b["id"]: b for b in cat}
    assert by["ort_kraterrand"]["name"] == "Kraterrand erreicht" and by["route_aschenkueste"]["icon"] == "lorbeer"
    assert by["kuestenrunde"]["name"] == "Strandläufer"                                  # Klaus Island unverändert
    # Lauf bis zum Kraterrand: Ort + Teilstrecke, noch keine Route
    d_rim = start_of(volcano, "kraterrunde", "rim_voll") + 5.0
    facts = badges.evaluate_run(summary_for("vulkaninsel", "kraterrunde", d_rim), [])
    assert facts["course_id"] == "vulkaninsel" and "n_kraterrand" in facts["nodes"] and "kraterrunde" not in facts["routes"]
    state = badges.empty_state()
    earned = badges.apply_facts(state, facts)
    assert "ort_kraterrand" in earned and "route_kraterrunde" not in state["badges"] and "ort_lavafeld" not in state["badges"]
    # vollständige Kraterrunde und Lavafeld
    full = badges.evaluate_run({**summary_for("vulkaninsel", "grosse_vulkanrunde", 12000.0), "run_id": "20261130T090000"}, [])
    earned = badges.apply_facts(state, full)
    assert {"ort_lavafeld", "route_grosse_vulkanrunde"} <= set(state["badges"]) and "route_kraterrunde" not in state["badges"]
    for n, (route, bid) in enumerate((("kraterrunde", "route_kraterrunde"), ("lavafeldweg", "route_lavafeldweg"),
                                      ("serpentinen", "route_serpentinen"), ("aschenkueste", "route_aschenkueste"))):
        rl = routes_of(volcano)[route]["length_m"]
        badges.apply_facts(state, badges.evaluate_run({**summary_for("vulkaninsel", route, rl + 5.0), "run_id": f"20261201T0{n}0000"}, []))
        assert bid in state["badges"], bid
    assert "alle_routen" in state["badges"]                                            # alle Routen der Insel gelaufen
    # die Schatzkarte der Klaus-Insel bleibt getrennt
    assert set(state["courses"]) == {"vulkaninsel"}


def test_badges_follow_variant_shares_the_treasure_map_and_duck_stays_secret(tmp_path):
    s = summary_for("vulkaninsel_follow", "aschenkueste", 7005.0, kind="island_follow")
    facts = badges.evaluate_run(s, [])
    assert facts["course_id"] == "vulkaninsel" and "aschenkueste" in facts["routes"]
    assert facts["duck"] is True                                                      # Lauf kam an der Ente vorbei
    from myrun_training.history import HistoryStore
    st = HistoryStore(tmp_path)
    view = badges.view(st, "anna")
    assert "gummiente" not in {b["id"] for b in view["badges"]} and view["duck_found"] is False   # geheim bis gefunden
    place_ids = {p["node_id"] for p in view["courses"]["vulkaninsel"]["places"]}
    assert place_ids == {"n_kraterrand", "n_abstiegsgabel", "n_lava"}                 # der Anleger ohne Kanten ist (noch) kein Ort
    assert view["aliases"]["vulkaninsel_follow"] == "vulkaninsel"
    assert badges.coverage(badges.empty_state(), "vulkaninsel")["length_m"] > 14000


# ------------------------------------------------------------------ Oberfläche (Quelltext und Node)
def node(script):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_ui_choice_mapping_for_the_volcano_in_node(volcano):
    url = (STATIC / "course-choice.js").as_uri()
    out = node(f"""
import * as C from '{url}';
const rows = [];
const routes = {json.dumps([r["id"] for r in volcano["network"]["routes"]])};
for (const incline of ['workout', 'terrain']) for (const view of ['scenery', 'follow']) for (const route of routes) {{
  const st = {{ ...C.DEFAULT_STATE, course: 'vulkaninsel', incline, view, route }};
  const choice = C.stateToChoice(st, 55);
  rows.push({{ st, choice, back: C.choiceToState(choice), q2: C.showInclineQuestion(st), q3: C.showViewQuestion(st) }});
}}
const klaus = C.stateToChoice({{ ...C.DEFAULT_STATE, course: 'island' }}, 100);
const restored = C.restoreState(JSON.parse(C.serializeState({{ ...C.DEFAULT_STATE, course: 'vulkaninsel', route: 'serpentinen', view: 'follow' }})));
const noRoute = C.restoreState({{ v: 2, course: 'vulkaninsel' }});
console.log(JSON.stringify({{ rows, klaus, restored, noRoute, def: C.defaultRouteOf('vulkaninsel'), isl: [C.isIsland('island'), C.isIsland('vulkaninsel'), C.isIsland('workout')] }}));""")
    for row in out["rows"]:
        st, ch = row["st"], row["choice"]
        kind = "island_terrain" if st["incline"] == "terrain" else "island_follow" if st["view"] == "follow" else "island_fixed"
        assert ch["kind"] == kind and ch["island"] == "vulkaninsel"
        assert ch.get("route_id") == (None if st["route"] == "aschenkueste" else st["route"])          # Standardroute der Insel: ohne route_id
        assert (ch.get("terrain_strength_pct") == 55.0) == (kind == "island_terrain")
        assert row["q2"] is True and row["q3"] is (st["incline"] == "workout")
        assert row["back"]["course"] == "vulkaninsel" and row["back"]["route"] == st["route"]
        parsed = parse(ch)                                                         # die API nimmt jede Abbildung an
        assert parsed["kind"] == kind and parsed["island"] == "vulkaninsel"
    assert out["klaus"] == {"kind": "island_fixed"}                                    # Klaus Island: ohne island, wie vor H16b
    assert out["restored"]["course"] == "vulkaninsel" and out["restored"]["route"] == "serpentinen" and out["restored"]["view"] == "follow"
    assert out["noRoute"]["route"] == "aschenkueste" and out["def"] == "aschenkueste" and out["isl"] == [True, True, False]


def test_ui_texts_and_wiring_of_the_volcano_card():
    js = (STATIC / "course-choice-ui.js").read_text(encoding="utf-8")
    for text in ("Vulkaninsel", "Klaus Island", "Workout-Strecke", "Keine 3D-Strecke", "1  Strecke", "aschenkueste", "kraterrunde"):
        assert text in js, text
    assert js.index("'Klaus Island'") < js.index("'Vulkaninsel'") < js.index("'Workout-Strecke'")        # Reihenfolge der Karten
    assert "params.island = course.island" in (STATIC / "ghost-ui.js").read_text(encoding="utf-8")
    karte = (STATIC / "pages" / "karte.js").read_text(encoding="utf-8")
    assert "brewery" in karte and "map_exag" in karte and "myrun3d.karte.exag" in karte


def test_volcano_theme_music_icons_and_files_have_no_network_access():
    theme = (STATIC / "3d" / "theme.js").read_text(encoding="utf-8")
    assert "volcano: VOLCANO_THEME" in theme and "Grog-Brauerei am Krater" in theme and "Aschenkai" in theme
    klang = (STATIC / "klang.js").read_text(encoding="utf-8")
    assert "isVolcano" in klang and "SCALE_VOLCANO" in klang
    icons = (STATIC / "3d" / "treasure.js").read_text(encoding="utf-8")
    assert "krater:" in icons and "lava:" in icons
    for name in ("volcano.js", "volcano_math.js", "volcano_props.js", "scenery.js"):
        text = (STATIC / "3d" / name).read_text(encoding="utf-8")
        assert "fetch(" not in text and "WebSocket" not in text and not re.search(r"\bapi\.", text), name
    scenery = (STATIC / "3d" / "scenery.js").read_text(encoding="utf-8")
    assert "// ===== H16b Anfang" in scenery and "// ===== H16b Ende" in scenery and "} else if (stadium) {" in scenery


def test_music_mood_for_the_volcano_in_node():
    url = (STATIC / "klang.js").as_uri()
    out = node(f"""
import {{ moodFor, isVolcano }} from '{url}';
const snap = (id) => ({{ state: 'running', scene3d: {{ course_id: id }}, current_step: {{ target_speed: {{ kmh: 10 }} }}, profile: [[0, 0, 10, 10]] }});
console.log(JSON.stringify({{ v: moodFor(snap('vulkaninsel')), vf: moodFor(snap('vulkaninsel_follow')), k: moodFor(snap('klaus_island')),
  off: moodFor({{ state: 'paused', scene3d: {{ course_id: 'vulkaninsel' }} }}), is: [isVolcano(snap('vulkaninsel')), isVolcano(snap('klaus_island')), isVolcano(null)] }}));""")
    assert out["v"]["volcano"] is True and out["vf"]["volcano"] is True and "volcano" not in out["k"]
    assert out["v"]["mode"] == out["k"]["mode"] and out["v"]["bpm"] == out["k"]["bpm"]            # Tempo-Logik unverändert
    assert out["off"] == {"mode": "off", "bpm": 0, "high": False} and out["is"] == [True, False, False]


def test_js_cone_model_matches_the_python_model(volcano):
    """Dieselbe Kegelformel in Python (volcano_model.py) und JavaScript (volcano_math.js)."""
    _, _, _, vol = load_base()
    rng_pts = []
    for k in range(40):
        th = k * 0.157
        for r in (60.0, 140.0, 236.0, 300.0, 520.0, 800.0, 1000.0):
            rng_pts.append((vol.cx + r * math.cos(th), vol.cy + r * math.sin(th)))
    url = (STATIC / "3d" / "volcano_math.js").as_uri()
    out = node(f"""
import {{ coneAt }} from '{url}';
const vol = {json.dumps(volcano["scenery"]["volcano"])};
console.log(JSON.stringify({json.dumps(rng_pts)}.map(([x, y]) => coneAt(vol, x, y))));""")
    for (x, y), h in zip(rng_pts, out):
        assert h == pytest.approx(vol.height(x, y), abs=0.02), (x, y)
    assert max(out) == pytest.approx(RIM_H, abs=1.0) and min(out) >= 1.4
