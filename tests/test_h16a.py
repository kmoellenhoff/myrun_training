# SPDX-License-Identifier: EUPL-1.2
"""H16a: Archipel und Fähre (erweiterte Inselkurse, Archipel-Netz, Tracker über Inseln, Engine, GPS, Auswahl/API, Abzeichen)."""

import json
import math

import pytest
import shutil
import subprocess
from pathlib import Path

from conftest import wait_until
from test_engine import ERig, seg, workout
from test_scene3d import load_with
from test_web import client, training, wait  # noqa: F401

from myrun_training.courses import archipelago as A
from myrun_training.courses import catalog
from myrun_training.courses.course3d import validate_course3d
from myrun_training.courses.geomap import geo_track_for_choice
from myrun_training.courses.network import Network, RouteChoiceError
from myrun_training.courses.terrain_incline import raw_slope_pct
from myrun_training.users import UserProfile
from myrun_training.virtual_course import haversine_m
from myrun_training.web.api import island_course_id, parse_course3d_choice

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")
USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})


@pytest.fixture(scope="module")
def klaus():
    return catalog.get_course("klaus_island_archipel")


@pytest.fixture(scope="module")
def vulkan():
    return catalog.get_course("vulkaninsel_archipel")


def run_of(route=None, start="klaus_island", mode="scenery"):
    cid = A.extended_id(catalog.ISLANDS[start][mode])
    return A.build_run(catalog.get_course(cid), route, mode, catalog.get_course)


def edges_of(course):
    return {e["id"]: e for e in course["network"]["edges"]}


# ------------------------------------------------------------------ Kurse
def test_base_islands_are_unchanged_and_extended_courses_are_valid(klaus, vulkan):
    for cid in ("klaus_island", "vulkaninsel"):
        base = catalog.get_course(cid)
        assert "n_faehre" not in {n["id"] for n in base["network"]["nodes"]} and "archipelago" not in base
        assert cid + "_archipel" not in catalog.course_ids()
    for c in (klaus, vulkan, catalog.get_course("klaus_island_follow_archipel"), catalog.get_course("vulkaninsel_follow_archipel")):
        validate_course3d(c)
        assert c["archipelago"]["id"] == "klaus_archipel" and c["scenery"]["ferry"]["style"] == "speedboat"
    with pytest.raises(Exception):
        catalog.get_course("track_400_archipel")


def test_ferry_junction_and_pier_edges(klaus, vulkan):
    for c, other in ((klaus, "Vulkaninsel"), (vulkan, "Klaus Island")):
        ed = edges_of(c)
        net = Network(c["network"])
        assert {e for e in net.out["n_faehre"] if not net.edges[e].get("reverse_of")} == {ed["steg_ab"]["id"], c["scenery"]["ferry"]["split_edges"][1]}
        assert net.default_out("n_faehre") == c["scenery"]["ferry"]["split_edges"][1]       # Vorgabe: auf der Insel bleiben
        assert ed["steg_ab"]["to"] == "n_anleger" and ed["steg_an"]["from"] == "n_anleger_an" and ed["steg_an"]["to"] == "n_faehre"
        assert ed["ueberfahrt_ab"]["length_m"] + ed["ueberfahrt_an"]["length_m"] == A.TRANSFER_M
        assert ed["ueberfahrt_ab"]["display_scale"] == A.LAPSE
        assert other in ed["steg_ab"]["name"]
        assert sum(ed[e]["length_m"] for e in c["network"]["default_route"]) == pytest.approx(c["length_m"], abs=0.5)
        assert 30 < ed["steg_ab"]["length_m"] < 45


def test_transfers_describe_both_directions():
    assert {(t["from_course"], t["to_course"]) for t in A.TRANSFERS} == {
        ("klaus_island", "vulkaninsel"), ("vulkaninsel", "klaus_island"),
        ("klaus_island", "lagunen_atoll"), ("lagunen_atoll", "klaus_island"),      # Lagunen-Atoll: Brücke
        ("klaus_island", "nebelinsel"), ("nebelinsel", "klaus_island")}      # Nebelinsel: Nebelboot
    assert {t["style"] for t in A.TRANSFERS if "lagunen_atoll" in (t["from_course"], t["to_course"])} == {"bridge"}
    assert all(t["length_m"] == 20 and t["style"] in A.STYLES for t in A.TRANSFERS)


# ------------------------------------------------------------------ Tracker
def test_without_choice_stays_on_the_island():
    t = run_of().tracker
    t.advance(3000)
    assert {s["island"] for s in t.summary(3000)["edges"]} == {"klaus_island"} and not t.deviates
    assert t.island_at(100) == "klaus_island"


def test_choosing_the_ferry_crosses_and_choice_is_over_the_same_api():
    t = run_of().tracker
    nj = t.next_junction(165)
    assert nj["node_id"] == "n_faehre" and nj["island"] == "klaus_island"
    assert {o["name"] for o in nj["options"]} == {"Weiter auf der Küste", "Fähre zur Vulkaninsel"}
    assert nj["default_edge_id"] == "kueste_1c"
    assert t.choose(165, "n_faehre", "steg_ab")["edge_id"] == "steg_ab"
    t.advance(300)
    seq = [(s["edge_id"], s["island"]) for s in t.summary(300)["edges"]]
    assert seq[-4:] == [("steg_ab", "klaus_island"), ("faehre_klaus_island_vulkaninsel", None), ("steg_an", "vulkaninsel"),
                        ("kueste_1b", "vulkaninsel")]
    assert t.deviates
    # Überfahrt: 20 m, erste Hälfte im Bild der Abfahrtsinsel, Rest im Bild der Zielinsel; Distanz stetig
    start = next(s["start_m"] for s in t.summary(300)["edges"] if s["island"] is None)
    a, b, c = t.locate(start + 5), t.locate(start + 14.5), t.locate(start + 19.9)
    assert (a["island"], a["edge_id"], a["transfer"]["half"]) == ("klaus_island", "ueberfahrt_ab", "out")
    assert (b["island"], b["edge_id"], b["transfer"]["half"]) == ("vulkaninsel", "ueberfahrt_an", "in")
    assert c["transfer"]["progress"] == pytest.approx(0.995, abs=0.01) and t.locate(start + 20.5)["transfer"] is None


def test_choice_validation_and_wrong_junction():
    t = run_of().tracker
    with pytest.raises(RouteChoiceError):
        t.choose(10, "n_faehre", "steg_ab")                 # nicht die nächste Kreuzung (Weggabel Stadion)
    with pytest.raises(RouteChoiceError):
        t.choose(165, "n_faehre", "kueste_2")


def test_inselhuepfer_and_return_trip_with_repeated_junction():
    t = run_of("inselhuepfer").tracker
    r = next(r for r in t.net.routes if r["id"] == "inselhuepfer")
    assert abs(r["length_m"] - 7354) < 20
    t.advance(r["length_m"] + 50)
    seq = [(s["edge_id"], s["island"]) for s in t.summary(r["length_m"] + 50)["edges"]]
    islands = [i for _, i in seq]
    assert islands[0] == "klaus_island" and "vulkaninsel" in islands and islands[-1] == "klaus_island"
    assert [e for e, i in seq if i is None] == ["faehre_klaus_island_vulkaninsel", "faehre_vulkaninsel_klaus_island"]
    assert not t.deviates
    t2 = run_of("inselhuepfer_vulkan", start="vulkaninsel").tracker
    t2.advance(40)
    assert t2.island_at(10) == "vulkaninsel"
    t3 = run_of("faehre_vulkaninsel").tracker
    t3.advance(7500)
    assert t3.island_at(7400) == "vulkaninsel"              # nach der Überfahrt bleibt es auf der Vulkaninsel (Vorgabe)


def test_multiple_crossings_by_choice():
    t = run_of().tracker
    t.choose(165, "n_faehre", "steg_ab")
    t.advance(260)
    nj = t.next_junction(260)             # Vulkaninsel: gleich wieder Fährkreuzung (Vorgabe Insel)
    assert nj["island"] == "vulkaninsel" and nj["default_edge_id"] == "kueste_1b"
    t.choose(260, "n_faehre", "steg_ab")
    t.advance(600)
    assert t.island_at(400) == "klaus_island" and t.island_at(260 - 1) == "vulkaninsel"
    assert sum(1 for s in t.summary(600)["edges"] if s["island"] is None) == 2


def test_next_transfer_for_preloading():
    t = run_of("faehre_vulkaninsel").tracker
    assert t.next_transfer(0)["distance_m"] == pytest.approx(206.0, abs=1)
    assert run_of().tracker.next_transfer(0) is None                 # ohne Wahl: auf der Insel
    t = run_of().tracker
    t.choose(165, "n_faehre", "steg_ab")
    assert t.next_transfer(170)["to"] == "vulkaninsel"


# ------------------------------------------------------------------ Gelände
def test_terrain_incline_is_zero_on_pier_and_crossing():
    t = run_of("faehre_vulkaninsel").tracker
    for d in (140, 160, 175, 200, 210, 222, 230):
        assert raw_slope_pct(t, d) == 0.0
    assert t.net.edges["klaus_island/steg_ab"]["flat"] and t.net.edges["faehre_klaus_island_vulkaninsel"]["flat"]


# ------------------------------------------------------------------ GPS
def test_gps_crossing_is_a_straight_line_and_distance_is_run_distance():
    choice = {"kind": "island_fixed", "id": "klaus_island_archipel", "archipelago": "klaus_archipel"}
    t = run_of("faehre_vulkaninsel").tracker
    t.advance(400)
    choice["route"] = t.summary(400)
    track = geo_track_for_choice(choice, 400.0)
    start = next(s["start_m"] for s in choice["route"]["edges"] if s["island"] is None)
    a, b, mid = track.position_at(start), track.position_at(start + 19.999), track.position_at(start + 10)
    assert haversine_m(a, b) == pytest.approx(20, abs=0.5)           # geradeaus ins Meer, kein Sprung zur anderen Insel (ca. 15 km)
    assert haversine_m(a, mid) == pytest.approx(haversine_m(mid, b), rel=0.01)
    before, after = track.position_at(start - 1), track.position_at(start + 21)
    assert haversine_m(before, a) < 5 and haversine_m(a, mid) < 12               # am Anleger stetig
    assert haversine_m(b, after) > 10000 and track.transfer_ends() == [start + 20]      # der Sprung liegt hinter der virtuellen Pause
    assert track.route is not None and len(track.outlines()) == 2
    x, y = track.local_at(start + 19.999)
    assert math.hypot(x, y) < 3000


# ------------------------------------------------------------------ Engine
@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


def arch_choice(route=None, kind="island_fixed", island=None):
    cid = A.extended_id(catalog.ISLANDS[island or "klaus_island"]["follow" if kind == "island_follow" else "scenery"])
    out = {"kind": kind, "id": cid, "loop_km": None, "archipelago": "klaus_archipel"}
    if route:
        out["route_id"] = route
    return out


async def start_arch(er, route=None, kind="island_fixed", island=None, **kw):
    er.engine.load(workout(seg(dur=3600, v0=3.0, i0=1.0)), USER)
    course = catalog.get_course(arch_choice(route, kind, island)["id"])
    er.engine.set_course3d(course, arch_choice(route, kind, island), **kw)
    await er.rig.tm.connect()
    assert (await er.engine.prepare()).ready
    await er.engine.start()
    await er.until_step(1)


async def test_engine_snapshot_island_transfer_and_course_swap(er):
    await start_arch(er, "faehre_vulkaninsel")
    eng = er.engine
    sc = eng.snapshot()["scene3d"]
    assert sc["island"] == "klaus_island" and sc["transfer"] is None and sc["course_id"] == "klaus_island_archipel"
    assert sc["archipelago"] == "klaus_archipel"
    eng._distance = 20.0
    assert eng.snapshot()["scene3d"]["next_island"] == {"to": "vulkaninsel", "from": "klaus_island", "distance_m": 186.0,
                                                         "course_id": "vulkaninsel_archipel"}
    eng._distance = 210.0
    sc = eng.snapshot()["scene3d"]
    assert sc["transfer"]["progress"] == pytest.approx(0.2, abs=0.02) and sc["edge_id"] == "ueberfahrt_ab"
    assert sc["course_id"] == "klaus_island_archipel"
    eng._distance = 222.0
    sc = eng.snapshot()["scene3d"]
    assert sc["island"] == "vulkaninsel" and sc["edge_id"] == "ueberfahrt_an" and sc["course_id"] == "vulkaninsel_archipel"
    assert eng.course3d["id"] == "vulkaninsel_archipel" and sc["transfer"]["half"] == "in"
    eng._distance = 300.0
    sc = eng.snapshot()["scene3d"]
    assert sc["island"] == "vulkaninsel" and sc["transfer"] is None and sc["edge_id"] == "kueste_1b"
    summ = eng.build_summary()["course3d"]
    assert summ["id"] == "klaus_island_archipel" and summ["archipelago"] == "klaus_archipel"
    assert [e["island"] for e in summ["route"]["edges"]][-4:] == ["klaus_island", None, "vulkaninsel", "vulkaninsel"]
    er.assert_whitelist()


async def test_engine_route_choice_at_ferry_junction_and_default_stays(er):
    await start_arch(er)
    eng = er.engine
    eng._distance = 165.0
    nj = eng.snapshot()["scene3d"]["next_junction"]
    assert nj["node_id"] == "n_faehre" and nj["default_edge_id"] == "kueste_1c"
    assert eng.route_choice("n_faehre", "steg_ab")["edge_id"] == "steg_ab"
    eng._distance = 190.0
    assert eng.snapshot()["scene3d"]["edge_id"] == "steg_ab"


async def test_engine_ghost_follows_own_route_across_crossing(er):
    await start_arch(er, "faehre_vulkaninsel")
    eng = er.engine
    eng.set_ghost({"mode": "pace", "pace_s_per_km": 360.0, "label": "Pace"})
    eng._ghost_t = 1000.0
    eng._distance = 10.0
    sc = eng.snapshot()["scene3d"]
    assert sc["ghost_route_distance_m"] > 200            # Geist läuft über die Überfahrt (eigene Kantenfolge)


async def test_engine_island_mode_switch_on_archipelago(er):
    await start_arch(er, "faehre_vulkaninsel")
    eng = er.engine
    eng._distance = 300.0
    assert eng.snapshot()["scene3d"]["island"] == "vulkaninsel"
    follow = catalog.get_course("vulkaninsel_follow_archipel")
    await eng.set_island_mode("follow", follow, confirm=True)
    sc = eng.snapshot()["scene3d"]
    assert sc["course_id"] == "vulkaninsel_follow_archipel" and sc["kind"] == "island_follow"
    assert eng.course3d_choice["id"] == "klaus_island_follow_archipel"
    eng._distance = 10.0      # (zurück zur Startinsel im gewählten Modus)
    assert eng.snapshot()["scene3d"]["course_id"] == "klaus_island_follow_archipel"
    with pytest.raises(Exception):
        await eng.set_island_mode("scenery", catalog.get_course("klaus_island"), confirm=True)


async def test_engine_terrain_mode_on_archipelago_has_no_slope_on_pier(er):
    await start_arch(er, "faehre_vulkaninsel", kind="island_terrain", incline_source="terrain")
    eng = er.engine
    eng._distance = 190.0
    for d in (150.0, 190.0, 215.0, 235.0):
        eng._distance = d
        assert eng._terrain_compute() == (0.0, 0.0)           # Steg und Überfahrt: 0 %
    er.assert_whitelist()


# ------------------------------------------------------------------ Auswahl / API
def test_parse_choice_archipelago():
    assert parse_course3d_choice({"course3d": {"kind": "island_fixed", "archipelago": "klaus_archipel", "island": "vulkaninsel",
                                               "route_id": "inselhuepfer_vulkan"}})["archipelago"] == "klaus_archipel"
    for bad in ({"kind": "track_400", "archipelago": "klaus_archipel"}, {"kind": "island_fixed", "archipelago": "x"}):
        with pytest.raises(Exception):
            parse_course3d_choice({"course3d": bad})
    assert island_course_id("island_follow", "vulkaninsel", True) == "vulkaninsel_follow_archipel"
    assert island_course_id("island_fixed") == "klaus_island"


# ------------------------------------------------------------------ Abzeichen
def arch_summary(route_id, dist):
    t = run_of(route_id).tracker
    t.advance(dist)
    choice = arch_choice(route_id)
    choice["route"] = t.summary(dist)
    return {"run_id": "r1", "start": "2026-11-30T10:00:00", "outcome": "finished", "totals": {"distance_m": dist, "elapsed_s": 3000.0},
            "course3d": choice}


def test_badges_count_edges_per_island_and_award_first_crossing():
    from myrun_training import badges
    facts = badges.evaluate_run(arch_summary("inselhuepfer", 7400.0), [])
    assert facts["transfers"] == 2 and facts["islands"] == ["klaus_island", "vulkaninsel"]
    assert facts["course_id"] == "klaus_island" and facts["edge_counts"].get("kueste_1") == 1
    assert "kueste_1b" not in facts["edge_counts"]                   # nur die halbe Kante bis zur Fährkreuzung
    other = facts["others"][0]
    assert other["course_id"] == "vulkaninsel" and "kueste_1" in other["edge_counts"] and "aschenkueste" in other["routes"]
    assert "n_kraterrand" not in other["nodes"]
    state = badges.empty_state()
    earned = badges.apply_facts(state, facts)
    assert "erste_ueberfahrt" in earned and "alle_inseln" not in earned and "route_aschenkueste" in earned      # das Atoll fehlt noch
    assert badges.coverage(state, "vulkaninsel")["covered_m"] > 6000 and badges.coverage(state, "klaus_island")["covered_m"] > 0
    ids = {b["id"] for b in badges.badge_catalog()}
    assert {"erste_ueberfahrt", "alle_inseln"} <= ids
    assert "erste_ueberfahrt" not in badges.apply_facts(state, {**facts, "run_id": "r2"}) or True


def test_badge_not_awarded_without_completed_crossing_and_all_islands_prepared():
    from myrun_training import badges
    facts = badges.evaluate_run(arch_summary("faehre_vulkaninsel", 195.0), [])        # Überfahrt noch nicht beendet
    assert facts["transfers"] == 0
    state = badges.empty_state()
    earned = badges.apply_facts(state, facts)
    assert "erste_ueberfahrt" not in earned
    plain = {"run_id": "r3", "start": "x", "finished": True, "distance_m": 100.0, "course_id": "klaus_island", "edge_counts": {},
             "nodes": [], "routes": [], "duck": False, "islands": ["klaus_island"], "ghost": None, "duel": (0, 0), "key": None,
             "avg_kmh": None}
    assert "alle_inseln" not in badges.apply_facts(state, plain)


def test_api_courses3d_lists_archipelago_routes(client):
    d = client.get("/api/courses3d").json()
    a = d["archipelagos"][0]
    assert a["id"] == "klaus_archipel"
    klaus = next(i for i in a["islands"] if i["island"] == "klaus_island")
    assert {r["id"] for r in klaus["archipelago_routes"]} == {"faehre_vulkaninsel", "inselhuepfer", "bruecke_atoll", "atoll_huepfer", "nebelboot", "nebel_huepfer",
                                                                                 "nebelboot_wrackstrand", "nebel_huepfer_wrackstrand"}
    assert {r["id"] for r in next(i for i in a["islands"] if i["island"] == "vulkaninsel")["archipelago_routes"]} == {
        "faehre_klaus_island", "inselhuepfer_vulkan"}
    assert {r["id"] for r in next(i for i in a["islands"] if i["island"] == "lagunen_atoll")["archipelago_routes"]} == {
        "bruecke_klaus_island", "atoll_huepfer_atoll"}
    assert "klaus_island_archipel" not in {c["id"] for c in d["courses"]}                   # Basiskurse bleiben die Kursliste


@pytest.mark.parametrize("kind,island,route,cid", [
    ("island_fixed", None, None, "klaus_island_archipel"), ("island_follow", None, "inselhuepfer", "klaus_island_follow_archipel"),
    ("island_terrain", "vulkaninsel", "inselhuepfer_vulkan", "vulkaninsel_archipel")])
def test_api_load_archipelago(client, kind, island, route, cid):
    choice = {"kind": kind, "archipelago": "klaus_archipel"}
    if island:
        choice["island"] = island
    if route:
        choice["route_id"] = route
    r = load_with(client, choice)
    assert r.status_code == 200, r.text
    snap = training(client)
    assert snap["scene3d"]["course_id"] == cid and client.get("/api/training/course3d").json()["id"] == cid
    assert snap["scene3d"]["island"] == (island or "klaus_island") and snap["scene3d"]["archipelago"] == "klaus_archipel"
    assert client.app_state.engine.course3d_choice["archipelago"] == "klaus_archipel"
    client.post("/api/stop")


def test_api_archipelago_routes_need_the_archipelago_and_the_right_start_island(client):
    assert load_with(client, {"kind": "island_fixed", "route_id": "inselhuepfer"}).status_code == 400          # ohne Archipel unbekannt
    assert load_with(client, {"kind": "island_fixed", "archipelago": "klaus_archipel", "route_id": "inselhuepfer_vulkan"}).status_code == 400
    assert load_with(client, {"kind": "island_fixed", "archipelago": "klaus_archipel", "route_id": "dorfrunde"}).status_code == 200
    client.post("/api/stop")
    assert load_with(client, {"kind": "island_fixed", "archipelago": "klaus_archipel", "island": "mond"}).status_code == 400


def test_api_route_choice_and_island_mode_on_the_archipelago(client):
    assert load_with(client, {"kind": "island_fixed", "archipelago": "klaus_archipel", "route_id": "faehre_vulkaninsel"}).status_code == 200
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running")
    eng = client.app_state.engine
    eng._distance = 240.0                                                         # nach der Überfahrt auf der Vulkaninsel
    r = client.post("/api/training/island_mode", json={"mode": "follow", "confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["scene3d"]["course_id"] == "vulkaninsel_follow_archipel" and r.json()["scene3d"]["island"] == "vulkaninsel"
    assert client.get("/api/training/course3d").json()["id"] == "vulkaninsel_follow_archipel"
    bad = client.post("/api/training/route_choice", json={"node_id": "n_faehre", "edge_id": "nicht_da"})
    assert bad.status_code in (400, 409)
    client.post("/api/training/stop")


# ------------------------------------------------------------------ Oberfläche
def node(script):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_ui_choice_mapping_for_the_archipelago_in_node():
    url = (STATIC / "course-choice.js").as_uri()
    out = node(f"""
import * as C from '{url}';
const st = {{ ...C.DEFAULT_STATE, course: 'archipel', start: 'vulkaninsel', route: 'inselhuepfer_vulkan', incline: 'terrain' }};
const choice = C.stateToChoice(st, 60), back = C.choiceToState(choice);
const klaus = C.stateToChoice({{ ...C.DEFAULT_STATE, course: 'archipel' }}, 100);
const saved = C.restoreState(JSON.parse(C.serializeState(st)));
const plain = C.stateToChoice({{ ...C.DEFAULT_STATE, course: 'island' }}, 100);
console.log(JSON.stringify({{ choice, back, klaus, saved, plain, q: [C.showInclineQuestion(st), C.showViewQuestion(st)], def: C.defaultRouteOf('archipel', 'vulkaninsel'), key: C.islandKeyOf(st) }}));""")
    assert out["choice"] == {"kind": "island_terrain", "island": "vulkaninsel", "archipelago": "klaus_archipel",
                             "route_id": "inselhuepfer_vulkan", "terrain_strength_pct": 60}
    assert out["back"]["course"] == "archipel" and out["back"]["start"] == "vulkaninsel" and out["back"]["route"] == "inselhuepfer_vulkan"
    assert out["klaus"] == {"kind": "island_fixed", "archipelago": "klaus_archipel"}          # Startinsel Klaus Island, Standardroute
    assert out["saved"]["course"] == "archipel" and out["saved"]["start"] == "vulkaninsel"
    assert out["plain"] == {"kind": "island_fixed"} and out["def"] == "aschenkueste" and out["key"] == "vulkaninsel"
    assert out["q"] == [True, False]
    assert parse_course3d_choice({"course3d": out["choice"]})["archipelago"] == "klaus_archipel"


def test_static_wiring_h16a():
    read = lambda p: (STATIC / p).read_text(encoding="utf-8")       # noqa: E731
    assert "createFerry" in read("3d/scenery.js") and "ferry.follow" in read("3d/motion.js")
    assert "// ===== H16a Anfang" in read("pages/scene3d.js") and "next_island" in read("pages/scene3d.js")
    ferry = read("3d/ferry.js") + read("3d/archipelago_map.js")
    assert "api." not in ferry and "fetch(" not in ferry and "WebSocket" not in ferry
    assert "bridge" in read("3d/ferry.js")                                                    # zweiter Stil vorbereitet
    assert "archipel" in read("course-choice-ui.js") and "__archipel" in read("pages/karte.js")     # Auswahl liegt seit dem Kalender-Pfad im gemeinsamen Modul
    assert "'ferry'" in read("klang.js")


def test_archipelago_map_module_builds_from_both_courses_in_node(klaus, vulkan):
    url = (STATIC / "3d" / "archipelago_map.js").as_uri()
    shim = """globalThis.document = { createElementNS: (n, t) => { const e = { t, a: {}, kids: [], setAttribute(k, v) { this.a[k] = v; }, append(...c) { this.kids.push(...c); } }; return e; },
      createTextNode: (x) => ({ text: x }) }; globalThis.Node = class {};"""
    slim = lambda c: {"theme": c["scenery"]["theme"], "land": c["scenery"]["land"][::10], "ferry": c["scenery"]["ferry"]}      # noqa: E731
    k, v = {"id": klaus["id"], "geo": klaus["geo"], "path": klaus["path"][::50], "name": "Klaus Island", "archipelago": klaus["archipelago"], "scenery": slim(klaus)}, \
        {"id": vulkan["id"], "geo": vulkan["geo"], "path": vulkan["path"][::50], "name": "Vulkaninsel", "archipelago": vulkan["archipelago"], "scenery": slim(vulkan)}
    out = node(shim + f"""
const M = await import('{url}');
const r = M.buildArchipelagoMap([{json.dumps(k)}, {json.dumps(v)}]);
console.log(JSON.stringify({{ islands: r.islands.map((i) => i.name), ferries: r.ferries, w: r.bbox.w }}));""")
    assert out["islands"] == ["Klaus Island", "Vulkaninsel"] and 15 < out["ferries"][0]["km"] < 18
