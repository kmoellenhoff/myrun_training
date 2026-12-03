# SPDX-License-Identifier: EUPL-1.2
"""H11: Wegenetz – Validator, Klaus Island, Routenführung, Snapshot, Route-Choice-API, GPS und Historie."""

import copy
import math

import pytest
from fitdata import START, synthetic_run
from test_engine import USER, ERig, seg, workout
from test_gps3d import frames, pos
from test_island3d import _distance_to_path, _inside
from test_scene3d import choice, load_with
from test_web import client, training  # noqa: F401

from myrun_training.courses import catalog
from myrun_training.courses.course3d import Course3DError, validate_course3d
from myrun_training.courses.geomap import geo_track_for_choice
from myrun_training.courses.island3d import klaus_island_course3d
from myrun_training.courses.network import Network, RouteChoiceError, RouteGeometry, RouteTracker
from myrun_training.engine.recorder import SAMPLE_COLUMNS
from myrun_training.fit.export import build_fit
from myrun_training.history import HistoryStore
from myrun_training.virtual_course import haversine_m

BRANCH_NODES = {"n_dorf_ab": "dorf_a", "n_kap_ab": "kap_a", "n_gipfel_ab": "gipfel_a", "n_riff_ab": "riff_a"}
PLACES = {"Windseildorf", "Kap der Windlaternen", "Fächerpalmenhöhe", "Treibholzriff", "Salzmuschelkai",
          "Segelfalterbucht"}
TABU = ("monkey island", "guybrush", "lechuck", "elaine", "melee", "scumm", "murray", "stan ")


@pytest.fixture(scope="module")
def island():
    return catalog.get_course("klaus_island")


@pytest.fixture
def net(island):
    return Network(island["network"])


def _nudge(path, i):
    path[i] = [path[i][0] + 0.5, path[i][1] + 0.5]      # 0,7 m neben dem Knoten, Pfadabstände bleiben gültig


def mutated(island, fn):
    c = copy.deepcopy(island)
    fn(c["network"])
    return c


# ------------------------------------------------------------------ Validator
def test_course_without_network_stays_valid_and_unchanged():
    for cid in ("track_400", "beispiel_insel_fest"):
        assert "network" not in catalog.get_course(cid)


def test_island_course_with_network_is_valid(island):
    validate_course3d(island)
    assert island["kind"] == "island_fixed" and "network" in island


@pytest.mark.parametrize("name,fn,text", [
    ("Knoten fehlt", lambda n: n["edges"][0].update({"to": "gibt_es_nicht"}), "unbekannter Knoten"),
    ("Pfad beginnt falsch", lambda n: _nudge(n["edges"][0]["path"], 0), "Startknoten"),
    ("Pfad endet falsch", lambda n: _nudge(n["edges"][0]["path"], -1), "Zielknoten"),
    ("Länge stimmt nicht", lambda n: n["edges"][1].update({"length_m": n["edges"][1]["length_m"] + 5}), "length_m"),
    ("Höhenprofil endet falsch", lambda n: n["edges"][1]["elevation"][-1].__setitem__(0, n["edges"][1]["length_m"] + 3.0), "length_m"),
    ("Höhe am Knoten passt nicht", lambda n: n["edges"][10]["elevation"][-1].__setitem__(1, 40.0), "Höhe am Knoten"),
    ("Standardroute nicht zusammenhängend", lambda n: n["default_route"].__setitem__(1, n["default_route"][3]),
     "schließt nicht an"),
    ("Standardroute nicht geschlossen", lambda n: n.update(default_route=n["default_route"][:-1]), "geschlossen"),
    ("Standardroute unbekannte Kante", lambda n: n["default_route"].append("x"), "unbekannte Kante"),
    ("Route falsche Länge", lambda n: n["routes"][1].update({"length_m": 1.0}), "length_m"),
    ("Route nicht geschlossen", lambda n: n["routes"][1].update({"edges": n["routes"][1]["edges"][:-1]}),
     "geschlossen"),
    ("doppelte Kanten-ID", lambda n: n["edges"][1].update({"id": n["edges"][0]["id"]}), "doppelte"),
    ("doppelter Knoten", lambda n: n["nodes"][1].update({"id": n["nodes"][0]["id"]}), "doppelte"),
    ("Pfadabstand zu groß", lambda n: n["edges"][0]["path"].__setitem__(5, [5000.0, 0.0]), "höchstens 5 m"),
    ("Kante ohne Namen", lambda n: n["edges"][0].update({"name": ""}), "name"),
])
def test_validator_rejects_broken_network(island, name, fn, text):
    with pytest.raises(Course3DError, match=text):
        validate_course3d(mutated(island, fn))


def test_validator_rejects_network_on_other_kinds(island):
    c = copy.deepcopy(catalog.get_course("track_400"))
    c["network"] = copy.deepcopy(island["network"])
    with pytest.raises(Course3DError, match="network"):
        validate_course3d(c)


def test_validator_default_route_must_match_course_length(island):
    c = copy.deepcopy(island)
    c["length_m"] = 9000.0
    c["elevation"]["profile"][-1][0] = 9000.0
    c["elevation"]["profile"] = [p for p in c["elevation"]["profile"] if p[0] <= 9000.0]
    with pytest.raises(Course3DError):
        validate_course3d(c)


# ------------------------------------------------------------------ Klaus Island
def test_island_network_shape(island):
    n = island["network"]
    assert len(n["nodes"]) == 16 and len([e for e in n["edges"] if not e.get("reverse_of")]) == 22      # H11c: Weggabel Stadion + Stadionknoten, geteilte erste Küstenkante, 3 Stadionkanten
    names = {x["name"] for x in n["nodes"]}
    assert PLACES <= names
    text = " ".join([x["name"] for x in n["nodes"]] + [e["name"] for e in n["edges"]]
                    + [r["name"] for r in n["routes"]]).lower()
    assert not any(t in text for t in TABU)
    assert {r["id"] for r in n["routes"]} >= {"kuestenrunde", "gipfelrunde", "leuchtturmschleife"}


def test_default_route_is_the_unchanged_coast_loop(island):
    n = island["network"]
    edges = {e["id"]: e for e in n["edges"]}
    joined = []
    for edge_id in n["default_route"]:
        pts = edges[edge_id]["path"]
        joined += pts if not joined else pts[1:]
    assert joined[:-1] == island["path"] and joined[-1] == island["path"][0]
    assert sum(edges[e]["length_m"] for e in n["default_route"]) == pytest.approx(10_000.0, abs=0.1)
    assert island["length_m"] == 10_000.0 and len(island["path"]) == 2500
    assert klaus_island_course3d("island_follow")["path"] == island["path"]


def test_routes_are_closed_with_correct_lengths(island):
    n = island["network"]
    edges = {e["id"]: e for e in n["edges"]}
    by_id = {r["id"]: r for r in n["routes"]}
    assert by_id["kuestenrunde"]["length_m"] == pytest.approx(10_000.0, abs=0.1)
    for r in n["routes"]:
        seq = r["edges"]
        assert edges[seq[-1]]["to"] == edges[seq[0]]["from"]
        assert all(edges[a]["to"] == edges[b]["from"] for a, b in zip(seq, seq[1:]))
        assert r["length_m"] == pytest.approx(sum(edges[e]["length_m"] for e in seq), abs=0.01)
    assert by_id["gipfelrunde"]["length_m"] > 10_050


def test_branches_lie_on_land_inside_the_outline(island):
    land = island["scenery"]["land"]
    coast = island["path"]
    for e in island["network"]["edges"]:
        if e["id"].startswith("kueste"):
            continue
        pts = e["path"]
        inner = [p for p in pts if _distance_to_path(p, coast) > 30.0]       # Anfang und Ende liegen an der Küste
        assert len(inner) > len(pts) // 2
        for p in inner:
            assert _inside(p, land), (e["id"], p)
            assert _distance_to_path(p, land) > 5.0, (e["id"], p)
        assert max(_distance_to_path(p, coast) for p in pts) > 40.0      # echte Abzweige ins Inselinnere


def test_elevation_profiles_match_terrain(island):
    edges = {e["id"]: e for e in island["network"]["edges"]}
    base = max(_grade(e) for e in edges.values() if e["id"].startswith("kueste"))
    for e in edges.values():
        assert _grade(e) <= 0.10 + 1e-9, e["id"]
        assert min(h for _, h in e["elevation"]) >= 1.5                  # nie unter Wasser
    assert _grade(edges["gipfel_a"]) > base                              # Gipfelweg ist steiler als die Küste
    assert max(h for _, h in edges["gipfel_a"]["elevation"]) > 55.0


def _grade(edge):
    el = edge["elevation"]
    return max(abs(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(el, el[1:]))


def test_network_is_deterministic():
    assert klaus_island_course3d("island_fixed")["network"] == klaus_island_course3d("island_fixed")["network"]


def test_follow_variant_has_the_same_network():
    follow = klaus_island_course3d("island_follow")
    assert follow["elevation"]["mode"] == "follow_incline" and follow["elevation"]["profile"] == []
    assert follow["network"] == klaus_island_course3d("island_fixed")["network"]


# ------------------------------------------------------------------ Routenführung
def test_tracker_default_route_repeats_the_loop(net):
    t = RouteTracker(net)
    for d, expect in ((0.0, ("kueste_1", 0.0)), (300.0, "kueste_2"), (9999.0, "kueste_10"), (10_000.5, "kueste_1"),
                      (20_300.0, "kueste_2")):
        edge, off = t.position(d)
        assert edge == (expect[0] if isinstance(expect, tuple) else expect), d
        assert 0 <= off <= net.length(edge) + 1e-6
    assert t.deviates is False and t.taken == []


def test_tracker_position_is_monotone_across_nodes_and_on_the_geometry(net, island):
    t = RouteTracker(net)
    t.choose(110.0, "n_dorf_ab", "dorf_a")             # H11c: die erste Kreuzung (Weggabel Stadion) liegt bei 100 m
    geom_last = None
    steps = [i * 5.0 for i in range(0, 700)]
    for d in steps:
        t.advance(d)
    summary = t.summary(steps[-1])
    starts = [e["start_m"] for e in summary["edges"]]
    assert starts == sorted(starts) and starts[0] == 0.0
    ends = [e["start_m"] + e["length_m"] for e in summary["edges"]]
    assert all(b == pytest.approx(a, abs=0.15) for a, b in zip(ends, starts[1:]))        # lückenlos
    g = RouteGeometry(island["network"], [(e["edge_id"], e["start_m"]) for e in summary["edges"]])
    prev = None
    for d in steps:
        x, y = g.local_at(d)
        if prev is not None:
            assert math.dist(prev, (x, y)) <= 5.0 + 0.01, (d, prev, (x, y))       # keine Sprünge über Knoten
        prev = (x, y)
        geom_last = d
    assert geom_last == steps[-1]


def test_tracker_choice_applies_at_next_junction_and_rejoins(net):
    t = RouteTracker(net)
    t.choose(110.0, "n_dorf_ab", "dorf_a")
    assert t.position(240.0)[0] == "kueste_1b"
    assert t.position(260.0)[0] == "dorf_a"
    assert t.position(260.0 + 574.1 + 5)[0] == "dorf_b"
    assert t.position(1400.0)[0] in ("kueste_3", "dorf_b")              # danach wieder die Küstenrunde
    assert t.position(2000.0)[0] == "kueste_4"
    assert t.deviates and t.taken == [{"node_id": "n_dorf_ab", "edge_id": "dorf_a", "at_m": 248.0}]
    # Wahl gilt nur einmal: eine Runde später wieder Standard
    assert t.position(10_000.0 + 400.0)[0] == "kueste_2"


def test_tracker_choosing_default_edge_is_no_deviation(net):
    t = RouteTracker(net)
    t.choose(110.0, "n_dorf_ab", "kueste_2")
    assert t.position(500.0)[0] == "kueste_2" and not t.deviates and t.taken == []


def test_tracker_late_and_invalid_choices(net):
    t = RouteTracker(net)
    with pytest.raises(RouteChoiceError) as e:
        t.choose(0.0, "n_kap_ab", "kap_a")                 # nicht die nächste Kreuzung
    assert e.value.kind == "conflict"
    with pytest.raises(RouteChoiceError) as e:
        t.choose(250.0, "n_dorf_ab", "dorf_a")             # zu spät: Kreuzung bei 248 m schon passiert
    assert e.value.kind == "conflict" and "nächste Kreuzung" in str(e.value)
    assert t.position(300.0)[0] == "kueste_2"              # die späte Wahl wirkte nicht rückwirkend
    for node, edge in (("gibt_es_nicht", "dorf_a"), ("n_kap_ab", "gibt_es_nicht"), ("n_kap_ab", "dorf_a")):
        with pytest.raises(RouteChoiceError) as e:
            t.choose(300.0, node, edge)
        assert e.value.kind == "invalid", (node, edge)
    assert t.pending == {}


def test_tracker_next_junction_only_within_200_m(net):
    t = RouteTracker(net)
    assert t.next_junction(0.0)["node_id"] == "n_stadion_ab" and t.next_junction(0.0)["distance_m"] == pytest.approx(100.0, abs=0.2)
    assert RouteTracker(net, "stadion").next_junction(0.0) is None                            # H11c: Rundkante, Kreuzung bei 400 m
    sj = RouteTracker(net, "stadion").next_junction(250.0)
    assert sj["node_id"] == "n_stadion" and sj["distance_m"] == pytest.approx(150.0, abs=0.2)
    assert sj["default_edge_id"] == "stadion_runde"
    j = t.next_junction(110.0)
    assert j["node_id"] == "n_dorf_ab" and j["distance_m"] == pytest.approx(138.0, abs=0.2)
    assert {o["edge_id"] for o in j["options"]} == {"kueste_2", "dorf_a", "stadion_zurueck~r"}
    assert {o["direction"] for o in j["options"]} >= {"geradeaus", "links"}
    assert j["default_edge_id"] == "kueste_2" and "chosen_edge_id" not in j
    assert all(o["length_m"] > 0 and o["name"] for o in j["options"])
    t.choose(110.0, "n_dorf_ab", "dorf_a")
    assert t.next_junction(110.0)["chosen_edge_id"] == "dorf_a"
    assert t.next_junction(300.0) is None                  # danach bis zur nächsten Kreuzung nichts


def test_junction_directions_for_all_junctions(net):
    for node in BRANCH_NODES:
        inc = net.incoming_edge(node)
        dirs = net.directions(inc, [e for e in net.out[node] if not net.edges[e].get("reverse_of")])
        assert sorted(dirs.values()) == ["geradeaus", "links"], node
        assert dirs[net.default_out(node)] == "geradeaus" and dirs[BRANCH_NODES[node]] == "links"


# ------------------------------------------------------------------ Engine-Snapshot, Aufzeichnung, Zusammenfassung
@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


def load_island(er):
    er.engine.load(workout(seg(dur=600, v0=8.0)), USER)
    er.engine.set_course3d(catalog.get_course("klaus_island"), choice("island_fixed", "klaus_island"))
    return er.engine


async def test_snapshot_network_fields_and_unchanged_progress(er):
    eng = load_island(er)
    sc = eng.snapshot()["scene3d"]
    assert sc["edge_id"] == "kueste_1" and sc["edge_offset_m"] == 0.0
    assert sc["next_junction"]["node_id"] == "n_stadion_ab"            # H11c: Weggabel Stadion bei 100 m
    eng._distance = 100.0
    sc = eng.snapshot()["scene3d"]
    assert sc["course_progress_m"] == 100.0 and sc["route_distance_m"] == 100.0
    eng._distance = 150.0
    sc = eng.snapshot()["scene3d"]
    assert sc["course_progress_m"] == 150.0 and sc["edge_id"] == "kueste_1b" and sc["edge_offset_m"] == pytest.approx(50.0, abs=0.1)
    nj = sc["next_junction"]
    assert nj["node_id"] == "n_dorf_ab" and nj["distance_m"] == pytest.approx(98.0, abs=0.2)
    eng._distance = 10_000.0 + 6600.0                       # wie bisher (H7): Lage modulo Länge
    sc = eng.snapshot()["scene3d"]
    assert sc["course_progress_m"] == 6600.0 and sc["edge_id"] == "kueste_8"


async def test_route_choice_engine_and_summary_and_sample_column(er):
    eng = load_island(er)
    eng._distance = 150.0
    assert eng.route_choice("n_dorf_ab", "dorf_a")["distance_m"] == pytest.approx(98.0, abs=0.2)
    assert eng.snapshot()["scene3d"]["next_junction"]["chosen_edge_id"] == "dorf_a"
    for d in (200.0, 250.0, 400.0, 700.0):
        eng._distance = d
        sc = eng.snapshot()["scene3d"]
    assert sc["edge_id"] == "dorf_a" and sc["edge_offset_m"] == pytest.approx(700.0 - 248.0, abs=0.2)
    assert eng._course_edge_id() == "dorf_a"
    route = eng.build_summary()["course3d"]["route"]
    assert route["deviates"] is True and route["choices"][0]["edge_id"] == "dorf_a"
    assert [e["edge_id"] for e in route["edges"]] == ["kueste_1", "kueste_1b", "dorf_a"]
    assert route["edges"][2]["start_m"] == pytest.approx(248.0, abs=0.2)
    assert "course_edge_id" in SAMPLE_COLUMNS
    eng.recorder.add_sample(state="running", course_edge_id=eng._course_edge_id())
    assert eng.recorder.samples[-1]["course_edge_id"] == "dorf_a"


async def test_route_choice_without_network_or_after_end(er):
    eng = er.engine
    eng.load(workout(seg(dur=600, v0=8.0)), USER)
    with pytest.raises(Exception, match="Wegenetz"):
        eng.route_choice("a", "b")
    eng.set_course3d(catalog.get_course("track_400"), choice("track_400", "track_400"))
    with pytest.raises(Exception, match="Wegenetz"):
        eng.route_choice("a", "b")
    snap = eng.snapshot()["scene3d"]
    assert "edge_id" not in snap and "next_junction" not in snap


async def test_broken_network_does_not_disturb_snapshot(er):
    eng = er.engine
    eng.load(workout(seg(dur=600, v0=8.0)), USER)
    broken = copy.deepcopy(catalog.get_course("klaus_island"))
    broken["network"]["edges"][0]["to"] = "gibt_es_nicht"            # absichtlich kaputt (nur diese Kopie)
    eng.set_course3d(broken, choice("island_fixed", "klaus_island"))
    eng._distance = 300.0
    snap = eng.snapshot()
    assert snap["scene3d"]["course_progress_m"] == 300.0 and "edge_id" not in snap["scene3d"]
    assert snap["state"] == "idle"


async def test_load_resets_route(er):
    eng = load_island(er)
    eng._distance = 150.0
    eng.route_choice("n_dorf_ab", "dorf_a")
    er.engine.load(workout(seg(dur=600, v0=8.0)), USER)
    assert er.engine._route is None and "scene3d" not in er.engine.snapshot()


# ------------------------------------------------------------------ API
def test_route_choice_api(client):
    r = client.post("/api/training/route_choice", json={"node_id": "n_dorf_ab", "edge_id": "dorf_a"})
    assert r.status_code == 409                                         # kein Training
    r = load_with(client, {"kind": "track_400"})
    assert r.status_code == 200
    r = client.post("/api/training/route_choice", json={"node_id": "n_dorf_ab", "edge_id": "dorf_a"})
    assert r.status_code == 409 and "Wegenetz" in r.json()["detail"]    # Kurs ohne Netz
    r = load_with(client, {"kind": "island_follow"})
    assert r.status_code == 200                                         # H11b: auch „Weg folgt Band“ hat das Netz
    client.app_state.engine._distance = 150.0                           # H11c: hinter der Weggabel Stadion (100 m)
    assert client.post("/api/training/route_choice", json={"node_id": "n_dorf_ab", "edge_id": "dorf_a"}).status_code == 200
    r = load_with(client, {"kind": "island_fixed"})
    assert r.status_code == 200, r.text
    sc = training(client)["scene3d"]
    assert sc["edge_id"] == "kueste_1"
    stadium = client.post("/api/training/route_choice", json={"node_id": "n_stadion_ab", "edge_id": "stadion_zufahrt"})
    assert stadium.status_code == 200 and stadium.json()["choice"]["edge_id"] == "stadion_zufahrt"
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    client.app_state.engine._distance = 150.0
    post = client.post
    for bad in ({}, {"node_id": "n_dorf_ab"}, {"node_id": 5, "edge_id": "dorf_a"}, {"node_id": "", "edge_id": "x"},
                {"node_id": "n_dorf_ab", "edge_id": "x" * 100},
                {"node_id": "gibt_es_nicht", "edge_id": "dorf_a"},
                {"node_id": "n_dorf_ab", "edge_id": "kap_a"}):
        assert post("/api/training/route_choice", json=bad).status_code == 400, bad
    assert post("/api/training/route_choice", json={"node_id": "n_hafen", "edge_id": "kueste_1"}).status_code == 409
    late = post("/api/training/route_choice", json={"node_id": "n_kap_ab", "edge_id": "kap_a"})
    assert late.status_code == 409 and "nächste Kreuzung" in late.json()["detail"]
    ok = post("/api/training/route_choice", json={"node_id": "n_dorf_ab", "edge_id": "dorf_a"})
    assert ok.status_code == 200 and ok.json()["choice"]["edge_id"] == "dorf_a"
    assert training(client)["scene3d"].get("next_junction", {}).get("chosen_edge_id") in (None, "dorf_a")
    assert post("/api/training/route_choice", content=b"x").status_code == 400
    eng = client.app_state.engine
    eng._distance = 300.0                                               # Kreuzung passiert: dieselbe Wahl ist zu spät
    assert post("/api/training/route_choice", json={"node_id": "n_dorf_ab", "edge_id": "kueste_2"}).status_code == 409
    assert training(client)["scene3d"]["edge_id"] == "dorf_a"


# ------------------------------------------------------------------ GPS und Historie
def scaled_run(factor=30.0):
    summary, samples = synthetic_run()
    for s in samples:
        s["distance_m"] = round(float(s["distance_m"]) * factor, 1)
    summary["totals"]["distance_m"] = samples[-1]["distance_m"]
    return summary, samples


ROUTE = {"edges": [{"edge_id": "kueste_1", "start_m": 0.0, "length_m": 100.0},
                   {"edge_id": "kueste_1b", "start_m": 100.0, "length_m": 148.0},
                   {"edge_id": "dorf_a", "start_m": 248.0, "length_m": 574.1},
                   {"edge_id": "dorf_b", "start_m": 822.1, "length_m": 444.4}],
         "choices": [{"node_id": "n_dorf_ab", "edge_id": "dorf_a", "at_m": 248.0}], "deviates": True}


def c3(route=None):
    d = {"kind": "island_fixed", "id": "klaus_island", "loop_km": None, "length_m": 10_000.0, "closed": True,
         "seed": 42, "name": "Klaus Island"}
    if route is not None:
        d["route"] = route
    return d


def local_of(g, lat, lon):
    return g.geo_to_local(lat, lon)


def test_geo_track_follows_chosen_edges(island):
    g = geo_track_for_choice(c3(ROUTE))
    assert g.route is not None
    default = geo_track_for_choice(c3())
    assert default.route is None
    # nach der Abzweigung weicht die Position von der Küstenrunde ab, davor nicht
    assert math.dist(g.local_at(100.0), default.local_at(100.0)) < 0.5
    assert math.dist(g.local_at(500.0), default.local_at(500.0)) > 50.0
    edges = {e["id"]: e for e in island["network"]["edges"]}
    x, y = g.local_at(248.0 + 574.1)
    node = next(n for n in island["network"]["nodes"] if n["id"] == "n_dorf")
    assert math.dist((x, y), (node["x"], node["y"])) < 1.0
    # ohne Abweichung: Läufe wie bisher
    same = dict(ROUTE, deviates=False)
    assert geo_track_for_choice(c3(same)).route is None
    assert edges["dorf_a"]["length_m"] == pytest.approx(574.083, abs=0.01)


def test_fit_follows_chosen_edge_sequence_not_default_loop():
    summary, samples = scaled_run()
    for s in samples:                                  # Lage-Spalte der Standardrunde wird für Netzläufe ignoriert
        if s["state"] == "running":
            s["course_progress_m"] = float(s["distance_m"])
    g = geo_track_for_choice(c3(ROUTE))
    d0 = next(float(x["distance_m"]) for x in samples if x["state"] == "running")
    data = build_fit(summary, samples, course3d=g)
    recs = frames(data)["record"]
    assert all(r.get("position_lat") is not None for r in recs)
    assert samples[-1]["distance_m"] > 400.0
    for r in recs:
        expected = g.position_at(r["distance"] + d0)
        assert haversine_m(pos(r), expected) < 1.0
    default = geo_track_for_choice(c3())
    far = [r for r in recs if r["distance"] + d0 > 400.0]
    assert far and any(haversine_m(pos(r), default.position_at(r["distance"] + d0)) > 30.0 for r in far)
    for a, b in zip(recs, recs[1:]):
        assert haversine_m(pos(a), pos(b)) <= (b["distance"] - a["distance"]) + 1.5      # keine Sprünge


def test_fit_without_deviation_is_identical_to_before():
    summary, samples = scaled_run()
    for s in samples:
        if s["state"] == "running":
            s["course_progress_m"] = float(s["distance_m"]) % 10_000.0
    plain = build_fit(summary, samples, course3d=geo_track_for_choice(c3()))
    flagged = build_fit(summary, samples, course3d=geo_track_for_choice(c3(dict(ROUTE, deviates=False))))
    assert frames(plain)["record"] == frames(flagged)["record"]


def test_history_track_follows_route_and_old_runs_unchanged(tmp_path):
    hs = HistoryStore(tmp_path)
    summary, samples = scaled_run()
    summary["course3d"] = c3(ROUTE)
    rid = hs.save("anna", "t", START, summary, samples)
    tr = hs.track("anna", rid)
    g = geo_track_for_choice(c3(ROUTE))
    assert tr["kind"] == "course3d" and len(tr["outline"]) >= 3 and len(tr["points"]) > 5
    ds = [float(r["distance_m"]) for r in samples if r["state"] == "running"]
    assert tr["points"][0] == pytest.approx(list(g.local_at(ds[0])), abs=0.1)
    assert tr["points"][-1] == pytest.approx(list(g.local_at(ds[-1])), abs=0.1)
    default = geo_track_for_choice(c3())
    assert math.dist(tr["points"][-1], default.local_at(ds[-1])) > 50.0       # Spur folgt dem Abzweig
    # derselbe Lauf ohne gespeicherte Kantenfolge (älterer Lauf): wie bisher auf der Küstenrunde
    summary2, samples2 = scaled_run()
    summary2["course3d"] = c3()
    rid2 = hs.save("anna", "t2", START, summary2, samples2)
    tr2 = hs.track("anna", rid2)
    assert tr2["points"][-1] == pytest.approx(list(default.local_at(ds[-1] - ds[0])), abs=0.1)
    assert hs.export_fit("anna", rid2).exists() and hs.export_fit("anna", rid).exists()


def test_fit_after_turn_follows_reversed_geometry():
    summary, samples = scaled_run()
    for sample in samples:
        if sample['state'] == 'running':
            sample['course_progress_m'] = float(sample['distance_m'])
    tracker = RouteTracker(Network(catalog.get_course('klaus_island')['network']))
    tracker.turn(150.0)
    tracker.advance(250.0)
    route = tracker.summary(250.0)
    geo = geo_track_for_choice(c3(route))
    data = build_fit(summary, samples, course3d=geo)
    recs = frames(data)['record']
    d0 = next(float(x['distance_m']) for x in samples if x['state'] == 'running')
    assert all(haversine_m(pos(r), geo.position_at(r['distance'] + d0)) < 1 for r in recs)
    assert haversine_m(geo.position_at(140), geo.position_at(160)) < 1
    assert haversine_m(geo.position_at(149), geo.position_at(151)) < 1
    assert all(haversine_m(pos(a), pos(b)) <= b['distance'] - a['distance'] + 1.5 for a, b in zip(recs, recs[1:]))
