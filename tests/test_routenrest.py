# SPDX-License-Identifier: EUPL-1.2
"""Routenrest & Höhenprofil (Teil A + B): Server-Tests für `RouteTracker.route_progress`, `RouteTracker.route_profile`,
Engine-Snapshots (`scene3d`) sowie Node-Wrapper und Asset-Auslieferung."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_course_walk import load_walk
from test_engine import USER, ERig, S, seg, workout

from myrun_training.courses.archipelago import build_run
from myrun_training.courses.catalog import get_course
from myrun_training.courses.generate import generate_workout_course
from myrun_training.courses.network import Network, RouteTracker, bidirectional_network
from myrun_training.courses.scene3d import height_at
from myrun_training.history import ghost_course_key
from myrun_training.web.api import course_walk_workout


@pytest.fixture(scope="module")
def klaus_net():
    return Network(get_course("klaus_island")["network"])


def _synthetic_repeated_network() -> Network:
    """Synthetisches Wegenetz mit Sequenz-Route [A, B, C, B, D] (je 100 m; B wird zweimal durchlaufen)."""
    raw = {
        "nodes": [
            {"id": "n0", "x": 0.0, "y": 0.0, "name": "Start"},
            {"id": "n1", "x": 100.0, "y": 0.0, "name": "Knoten 1"},
            {"id": "n2", "x": 200.0, "y": 0.0, "name": "Knoten 2"},
            {"id": "n3", "x": 300.0, "y": 0.0, "name": "Ziel"},
        ],
        "edges": [
            {"id": "A", "from": "n0", "to": "n1", "name": "Kante A", "length_m": 100.0,
             "path": [[0.0, 0.0], [100.0, 0.0]], "elevation": [[0.0, 10.0], [100.0, 10.0]]},
            {"id": "B", "from": "n1", "to": "n2", "name": "Kante B", "length_m": 100.0,
             "path": [[100.0, 0.0], [200.0, 0.0]], "elevation": [[0.0, 10.0], [100.0, 10.0]]},
            {"id": "C", "from": "n2", "to": "n1", "name": "Schleife C", "length_m": 100.0,
             "path": [[200.0, 0.0], [150.0, 50.0], [100.0, 0.0]], "elevation": [[0.0, 10.0], [100.0, 10.0]]},
            {"id": "D", "from": "n2", "to": "n3", "name": "Kante D", "length_m": 100.0,
             "path": [[200.0, 0.0], [300.0, 0.0]], "elevation": [[0.0, 10.0], [100.0, 10.0]]},
            {"id": "E", "from": "n3", "to": "n0", "name": "Rückweg E", "length_m": 100.0,
             "path": [[300.0, 0.0], [150.0, -50.0], [0.0, 0.0]], "elevation": [[0.0, 10.0], [100.0, 10.0]]},
        ],
        "default_route": ["A", "B", "D", "E"],
        "routes": [
            {"id": "doppel_b", "name": "Doppel-B-Sequenz", "edges": ["A", "B", "C", "B", "D"],
             "length_m": 500.0, "sequence": True},
        ],
    }
    return Network(bidirectional_network(raw))


# ------------------------------------------------------------------ Ohne Route
def test_without_route_tracks_default_without_changing_choice(klaus_net):
    tracker = RouteTracker(klaus_net)
    assert tracker.route_id is None and tracker.route_name is None
    assert tracker.route_progress(0.0) == {
        "route_id": None, "name": "Küstenrunde 10 km", "total_m": 10000.0,
        "done_m": 0.0, "remaining_m": 10000.0, "state": "on",
    }
    assert tracker.default_edge("n_dorf_ab") == "kueste_2"
    assert tracker.route_progress(500.0)["remaining_m"] == 9500.0
    assert tracker.route_progress(10000.0)["state"] == "done"
    assert tracker.summary(10000.0)["route_id"] is None


def test_default_route_deviation_and_rejoin(klaus_net):
    tracker = RouteTracker(klaus_net)
    tracker.choose(150.0, "n_dorf_ab", "dorf_a")
    assert tracker.route_progress(260.0)["state"] == "off"
    assert tracker.route_progress(1500.0)["state"] == "on"


@pytest.mark.parametrize("island,name,total", [("klaus_island", "Küstenrunde 10 km", 10000.0),
                                                   ("vulkaninsel", "Aschenküste 7 km", 7000.0),
                                                   ("lagunen_atoll", "Atollring 7 km", 7000.0),
                                                   ("nebelinsel", "Nebelküste 9 km", 9000.0)])
def test_archipelago_default_progress_uses_start_island(island, name, total):
    tracker = build_run(get_course(island + "_archipel"), None, "scenery", get_course).tracker
    for edge_id in tracker.net.default_route:
        assert tracker.default_edge(tracker.net.edges[edge_id]["from"]) == edge_id
    progress = tracker.route_progress(250.0)
    assert progress["name"] == name
    assert progress["route_id"] is None
    assert progress["state"] == "on"
    assert progress["done_m"] == 250.0
    assert progress["remaining_m"] == total - 250.0
    assert tracker.summary(250.0)["route_id"] is None


# ------------------------------------------------------------------ Benannte Inselroute
@pytest.mark.parametrize("route_id", ["kuestenrunde", "dorfrunde"])
def test_named_route_progress_monotone_and_finishes(klaus_net, route_id):
    tracker = RouteTracker(klaus_net, route_id)
    route_meta = next(r for r in klaus_net.routes if r["id"] == route_id)
    expected_total = round(route_meta["length_m"], 1)

    p0 = tracker.route_progress(0.0)
    assert p0 == {
        "route_id": route_id,
        "name": route_meta["name"],
        "total_m": expected_total,
        "done_m": 0.0,
        "remaining_m": expected_total,
        "state": "on",
    }

    prev_done = 0.0
    prev_rem = expected_total
    for d in (150.0, 500.0, 2500.0, 6000.0, 9500.0):
        p = tracker.route_progress(d)
        assert p["state"] == "on"
        assert p["done_m"] > prev_done
        assert p["remaining_m"] < prev_rem
        assert p["done_m"] == pytest.approx(d, abs=0.15)
        assert p["done_m"] + p["remaining_m"] == pytest.approx(p["total_m"], abs=0.15)
        prev_done, prev_rem = p["done_m"], p["remaining_m"]

    # Am Routenende und danach im offenen Weiterlauf bleibt state == "done"
    for d in (route_meta["length_m"], route_meta["length_m"] + 500.0, route_meta["length_m"] + 2500.0):
        done = tracker.route_progress(d)
        assert done == {
            "route_id": route_id,
            "name": route_meta["name"],
            "total_m": expected_total,
            "done_m": expected_total,
            "remaining_m": 0.0,
            "state": "done",
        }

    # Auch nach einem Wenden im offenen Lauf bleibt die geschaffte Route "done"
    tracker.turn(route_meta["length_m"] + 2600.0)
    assert tracker.route_progress(route_meta["length_m"] + 2650.0)["state"] == "done"


# ------------------------------------------------------------------ Abweichen und Rückkehr
def test_deviation_at_junction_and_rejoin_main_route(klaus_net):
    # Auf der Küstenrunde bei n_dorf_ab (248 m) auf den Nebenweg dorf_a/dorf_b abbiegen
    tracker = RouteTracker(klaus_net, "kuestenrunde")
    assert tracker.route_progress(150.0)["state"] == "on"

    tracker.choose(150.0, "n_dorf_ab", "dorf_a")
    assert tracker.route_progress(240.0)["state"] == "on"

    # Auf dorf_a und dorf_b abseits der Route
    for d in (260.0, 700.0, 1000.0):
        edge_id, _ = tracker.position(d)
        assert edge_id in ("dorf_a", "dorf_b")
        off = tracker.route_progress(d)
        assert off["state"] == "off"
        assert off["done_m"] is None
        assert off["remaining_m"] is None
        assert off["route_id"] == "kuestenrunde"
        assert off["total_m"] == pytest.approx(10_000.0, abs=0.1)

    # Nach Rückkehr auf kueste_3 zählt der Rest ab kueste_3 weiter
    rejoin_d = 1500.0
    edge_id, edge_off = tracker.position(rejoin_d)
    assert edge_id == "kueste_3"
    idx_k3 = tracker._route_edges.index("kueste_3")
    expected_done = tracker._route_cum[idx_k3] + edge_off
    back = tracker.route_progress(rejoin_d)
    assert back["state"] == "on"
    assert back["done_m"] == pytest.approx(expected_done, abs=0.15)
    assert back["remaining_m"] == pytest.approx(10_000.0 - expected_done, abs=0.15)

    # Weiterlaufen bis zum Routenende
    end_d = rejoin_d + (10_000.0 - expected_done) + 5.0
    assert tracker.route_progress(end_d)["state"] == "done"


# ------------------------------------------------------------------ Wenden auf derselben Kante und über Knotengrenze
def test_turn_on_same_edge_and_turn_back(klaus_net):
    tracker = RouteTracker(klaus_net, "kuestenrunde")
    assert tracker.route_progress(50.0)["done_m"] == pytest.approx(50.0, abs=0.1)

    # Wenden bei 50 m -> sofort abseits
    tracker.turn(50.0)
    off = tracker.route_progress(50.0)
    assert off["state"] == "off" and off["done_m"] is None and off["remaining_m"] is None
    assert tracker.route_progress(65.0)["state"] == "off"

    # 20 m zurückgelaufen (Position 30 m auf kueste_1), wieder vorwärts wenden
    tracker.turn(70.0)
    back = tracker.route_progress(70.0)
    assert back["state"] == "on"
    assert back["done_m"] == pytest.approx(30.0, abs=0.1)
    assert back["remaining_m"] == pytest.approx(9970.0, abs=0.1)

    # Weitere 15 m vorwärts -> 45 m geschafft
    later = tracker.route_progress(85.0)
    assert later["state"] == "on"
    assert later["done_m"] == pytest.approx(45.0, abs=0.1)
    assert later["remaining_m"] == pytest.approx(9955.0, abs=0.1)


def test_turn_across_node_boundary_and_return(klaus_net):
    tracker = RouteTracker(klaus_net, "dorfrunde")
    k1_len = klaus_net.length("kueste_1")          # 100 m
    assert tracker.position(k1_len + 10.0)[0] == "kueste_1b"
    assert tracker.route_progress(k1_len + 10.0)["done_m"] == pytest.approx(k1_len + 10.0, abs=0.1)

    # Bei 110 m wenden -> 10 m zurück bis n_stadion_ab, dann 20 m zurück auf kueste_1~r
    tracker.turn(k1_len + 10.0)
    assert tracker.route_progress(k1_len + 15.0)["state"] == "off"
    d_back_on_k1 = k1_len + 10.0 + 30.0            # 140 m: 20 m auf kueste_1~r (80 m vom Start)
    assert tracker.position(d_back_on_k1)[0] == "kueste_1~r"
    assert tracker.route_progress(d_back_on_k1)["state"] == "off"

    # Wieder vorwärts wenden -> landet bei 80 m auf kueste_1
    tracker.turn(d_back_on_k1)
    p = tracker.route_progress(d_back_on_k1)
    assert p["state"] == "on"
    assert p["done_m"] == pytest.approx(k1_len - 20.0, abs=0.15)
    assert p["done_m"] + p["remaining_m"] == pytest.approx(p["total_m"], abs=0.15)

    # Weiter über kueste_1b vorwärts -> Fortschritt wächst glatt über die Knotengrenze
    p_next = tracker.route_progress(d_back_on_k1 + 35.0)
    assert p_next["state"] == "on"
    assert p_next["done_m"] == pytest.approx(k1_len + 15.0, abs=0.15)


def test_turn_at_exact_node_boundary(klaus_net):
    tracker = RouteTracker(klaus_net, "kuestenrunde")
    boundary = klaus_net.length("kueste_1")
    tracker.turn(boundary)
    assert tracker.route_progress(boundary)["state"] == "off"
    assert tracker.route_progress(boundary + 25.0)["state"] == "off"
    tracker.turn(boundary + 25.0)
    p = tracker.route_progress(boundary + 25.0)
    assert p["state"] == "on"
    assert p["done_m"] == pytest.approx(boundary - 25.0, abs=0.15)


# ------------------------------------------------------------------ Stadion-Route (400 m Schleife)
def test_stadium_loop_route_progress(klaus_net):
    tracker = RouteTracker(klaus_net, "stadion")
    for d in (0.0, 125.0, 399.0):
        p = tracker.route_progress(d)
        assert p["state"] == "on"
        assert p["total_m"] == 400.0
        assert p["done_m"] == pytest.approx(d, abs=0.1)
        assert p["remaining_m"] == pytest.approx(400.0 - d, abs=0.1)

    for d in (400.0, 450.0, 1200.0):
        p = tracker.route_progress(d)
        assert p["state"] == "done"
        assert p["done_m"] == 400.0
        assert p["remaining_m"] == 0.0

    # Wenden auf der Stadionrunde -> off -> wieder vorwärts -> on -> fertig
    t2 = RouteTracker(klaus_net, "stadion")
    t2.turn(100.0)
    assert t2.route_progress(120.0)["state"] == "off"
    t2.turn(150.0)                                 # 50 m zurückgelaufen -> 50 m vom Start
    p_back = t2.route_progress(150.0)
    assert p_back["state"] == "on"
    assert p_back["done_m"] == pytest.approx(50.0, abs=0.1)
    assert p_back["remaining_m"] == pytest.approx(350.0, abs=0.1)
    assert t2.route_progress(500.0)["state"] == "done"


# ------------------------------------------------------------------ Archipel-Routen
@pytest.mark.parametrize("route_id", ["faehre_vulkaninsel", "inselhuepfer"])
def test_archipelago_routes_progress_and_completion(route_id):
    course = get_course("klaus_island_archipel")
    tracker = build_run(course, route_id, "scenery", get_course).tracker
    total = tracker._route_cum[-1]
    assert total > 200.0

    # Stichproben über Startinsel, Fähre und Zielinsel (bzw. Rückfahrt bei inselhuepfer)
    checkpoints = [0.0, 50.0, total * 0.25, total * 0.5, total * 0.85, total - 1.0]
    prev_done = -1.0
    for d in checkpoints:
        p = tracker.route_progress(d)
        assert p["route_id"] == route_id
        assert p["state"] == "on"
        assert p["done_m"] > prev_done
        assert p["done_m"] == pytest.approx(d, abs=0.15)
        assert p["done_m"] + p["remaining_m"] == pytest.approx(p["total_m"], abs=0.15)
        prev_done = p["done_m"]

    # Nach Routenende "done" (auch weiter im offenen Lauf)
    for d in (total, total + 100.0, total + 1000.0):
        done = tracker.route_progress(d)
        assert done["state"] == "done"
        assert done["done_m"] == pytest.approx(round(total, 1), abs=0.1)
        assert done["remaining_m"] == 0.0


def test_archipelago_turn_and_continue_reaches_done():
    course = get_course("klaus_island_archipel")
    tracker = build_run(course, "faehre_vulkaninsel", "scenery", get_course).tracker
    total = tracker._route_cum[-1]

    tracker.turn(20.0)
    assert tracker.route_progress(25.0)["state"] == "off"
    tracker.turn(30.0)                             # 10 m zurück -> 10 m vom Start
    p = tracker.route_progress(30.0)
    assert p["state"] == "on"
    assert p["done_m"] == pytest.approx(10.0, abs=0.15)
    assert tracker.route_progress(30.0 + (total - 10.0) + 1.0)["state"] == "done"


# ------------------------------------------------------------------ Synthetische Sequenz mit wiederholter Kante [A, B, C, B, D]
def test_sequence_route_distinguishes_repeated_edge():
    net = _synthetic_repeated_network()
    tracker = RouteTracker(net, "doppel_b")

    # 1. Besuch von B (Index 1: 100..200 m)
    p1 = tracker.route_progress(150.0)
    assert p1["state"] == "on" and p1["done_m"] == 150.0 and p1["remaining_m"] == 350.0

    # Auf C (Index 2: 200..300 m)
    p2 = tracker.route_progress(250.0)
    assert p2["state"] == "on" and p2["done_m"] == 250.0 and p2["remaining_m"] == 250.0

    # 2. Besuch von B (Index 3: 300..400 m)
    p3 = tracker.route_progress(350.0)
    assert p3["state"] == "on" and p3["done_m"] == 350.0 and p3["remaining_m"] == 150.0

    # D fertig -> done ab 500 m, bleibt done im Weiterlauf auf E
    assert tracker.route_progress(499.0)["state"] == "on"
    assert tracker.route_progress(500.0) == {
        "route_id": "doppel_b",
        "name": "Doppel-B-Sequenz",
        "total_m": 500.0,
        "done_m": 500.0,
        "remaining_m": 0.0,
        "state": "done",
    }
    assert tracker.route_progress(550.0)["state"] == "done"


def test_sequence_route_reverse_from_c_to_first_b_returns_to_index_1():
    net = _synthetic_repeated_network()
    tracker = RouteTracker(net, "doppel_b")

    # Bis 20 m auf C laufen (d = 220 m, pos = 2)
    assert tracker.position(220.0) == ("C", pytest.approx(20.0))
    assert tracker.route_progress(220.0)["done_m"] == 220.0

    # Wenden auf C~r, 20 m zurück zum Knoten n2 und 30 m weiter rückwärts auf B~r (d = 270 m)
    tracker.turn(220.0)
    assert tracker.route_progress(230.0)["state"] == "off"
    assert tracker.position(270.0) == ("B~r", pytest.approx(30.0))
    assert tracker.route_progress(270.0)["state"] == "off"

    # Wieder vorwärts wenden auf B -> muss beim ERSTEN B (Index 1: 100 + 70 = 170 m) landen, NICHT bei Index 3 (370 m)!
    tracker.turn(270.0)
    p = tracker.route_progress(270.0)
    assert p["state"] == "on"
    assert p["done_m"] == pytest.approx(170.0, abs=0.1)
    assert p["remaining_m"] == pytest.approx(330.0, abs=0.1)


def test_sequence_route_reverse_from_second_b_to_c_returns_to_index_2():
    net = _synthetic_repeated_network()
    tracker = RouteTracker(net, "doppel_b")

    # Bis 20 m auf dem ZWEITEN B laufen (d = 320 m, pos = 3)
    assert tracker.position(320.0) == ("B", pytest.approx(20.0))
    assert tracker.route_progress(320.0)["done_m"] == 320.0

    # Wenden auf B~r, bei n1 ausdrücklich auf C~r wählen (da B zweimal vorkommt, wäre Vorgabe A~r)
    tracker.turn(320.0)
    tracker.choose(325.0, "n1", "C~r")
    assert tracker.position(360.0) == ("C~r", pytest.approx(20.0))
    assert tracker.route_progress(360.0)["state"] == "off"

    # Wieder vorwärts wenden auf C -> landet bei Index 2 (200 + 80 = 280 m)
    tracker.turn(360.0)
    p = tracker.route_progress(360.0)
    assert p["state"] == "on"
    assert p["done_m"] == pytest.approx(280.0, abs=0.1)
    assert p["remaining_m"] == pytest.approx(220.0, abs=0.1)


# ================================================================== Teil B: RouteTracker.route_profile
def _synthetic_sloped_network() -> Network:
    """Einfacher Rundkurs mit einer 200-m-Rampe (+10 % Steigung, 0 -> 20 m) und Rückkante."""
    raw = {
        "nodes": [
            {"id": "n0", "x": 0.0, "y": 0.0, "name": "Tal"},
            {"id": "n1", "x": 200.0, "y": 0.0, "name": "Hang"},
        ],
        "edges": [
            {"id": "rampe", "from": "n0", "to": "n1", "name": "Rampe", "length_m": 200.0,
             "path": [[0.0, 0.0], [200.0, 0.0]],
             "elevation": [[0.0, 0.0], [50.0, 5.0], [100.0, 10.0], [150.0, 15.0], [200.0, 20.0]]},
            {"id": "abfahrt", "from": "n1", "to": "n0", "name": "Abfahrt", "length_m": 200.0,
             "path": [[200.0, 0.0], [100.0, 50.0], [0.0, 0.0]],
             "elevation": [[0.0, 20.0], [200.0, 0.0]]},
        ],
        "default_route": ["rampe", "abfahrt"],
        "routes": [],
    }
    return Network(bidirectional_network(raw))


def _synthetic_dense_network(edge_count: int = 30, edge_len: float = 50.0, pts_per_edge: int = 15) -> Network:
    """Ring mit vielen kurzen Kanten und vielen Stützpunkten zum Prüfen des 200-Punkte-Limits."""
    nodes = [{"id": f"n{i}", "x": float(i * edge_len), "y": 0.0, "name": f"N{i}"} for i in range(edge_count)]
    edges = []
    for i in range(edge_count):
        nxt = (i + 1) % edge_count
        elev = [[round(edge_len * k / pts_per_edge, 3), round((i % 5) + 0.2 * k, 3)] for k in range(pts_per_edge + 1)]
        edges.append({
            "id": f"e{i}", "from": f"n{i}", "to": f"n{nxt}", "name": f"E{i}",
            "length_m": edge_len, "path": [[float(i * edge_len), 0.0], [float((i + 1) * edge_len), 0.0]],
            "elevation": elev,
        })
    raw = {"nodes": nodes, "edges": edges, "default_route": [f"e{i}" for i in range(edge_count)], "routes": []}
    return Network(bidirectional_network(raw))


def test_route_profile_walked_and_ahead_window_monotonic(klaus_net):
    tracker = RouteTracker(klaus_net, "kuestenrunde")

    # Am Start: Fenster beginnt bei 0,0 m und reicht mindestens 2500 m voraus
    p0 = tracker.route_profile(0.0, back_m=1000.0, ahead_m=2500.0)
    assert 2 <= len(p0) <= 200
    assert p0[0][0] == 0.0
    assert p0[-1][0] >= 2500.0
    assert all(p0[i][0] <= p0[i + 1][0] for i in range(len(p0) - 1))

    # Mitten im Lauf: gelaufener Abschnitt (back_m) + Vorschau (ahead_m)
    d = 1800.0
    pts = tracker.route_profile(d, back_m=1000.0, ahead_m=2500.0)
    cur = tracker.segment_at(d)
    assert 2 <= len(pts) <= 200
    assert pts[0][0] <= d <= pts[-1][0]
    assert pts[0][0] == pytest.approx(max(0.0, cur.start_m - 1000.0), abs=0.2)
    assert pts[-1][0] == pytest.approx(cur.end_m + 2500.0, abs=0.2)
    assert all(pts[i][0] <= pts[i + 1][0] for i in range(len(pts) - 1))


def test_route_profile_changes_on_junction_choice(klaus_net):
    # Kurz vor n_gipfel_ab (~4900,1 m auf kueste_6): Vorgabe ist kueste_7, Wahl gipfel_a steigt auf 60 m
    tracker = RouteTracker(klaus_net, "kuestenrunde")
    d = 4800.0
    prof_coast = tracker.route_profile(d, back_m=500.0, ahead_m=1500.0)
    assert tracker.pending == {}

    tracker.choose(d, "n_gipfel_ab", "gipfel_a")
    prof_peak = tracker.route_profile(d, back_m=500.0, ahead_m=1500.0)
    assert tracker.pending == {"n_gipfel_ab": "gipfel_a"}  # route_profile verbraucht pending nicht
    assert prof_peak is not prof_coast
    assert prof_peak != prof_coast

    # Bei ~5662 m (Ende von gipfel_a) liegt die Höhe am Gipfel bei 60 m, auf der Küstenkante deutlich niedriger
    peak_max = max(h for t, h in prof_peak if 4900.0 <= t <= 5800.0)
    coast_at_summit_dist = height_at(prof_coast, 5662.0)
    assert peak_max >= 59.0
    assert peak_max - coast_at_summit_dist > 20.0


def test_route_profile_turn_reverses_slope_synthetic_and_real(klaus_net):
    # 1) Synthetische +10-%-Rampe: vor dem Wenden steigend, direkt danach fallend
    syn = RouteTracker(_synthetic_sloped_network())
    syn.turn(100.0)
    pts = syn.route_profile(100.0, back_m=100.0, ahead_m=100.0)
    h_before = height_at(pts, 50.0)
    h_turn = height_at(pts, 100.0)
    h_after = height_at(pts, 150.0)
    assert h_turn - h_before == pytest.approx(5.0, abs=0.1)
    assert h_after - h_turn == pytest.approx(-5.0, abs=0.1)

    # 2) Echte Insel: Klaus Island auf gipfel_a (steiler Anstieg Richtung Gipfel)
    t_klaus = RouteTracker(klaus_net, "gipfelrunde")
    idx_ga = t_klaus._route_edges.index("gipfel_a")
    d_mid = t_klaus._route_cum[idx_ga] + klaus_net.length("gipfel_a") * 0.5
    t_klaus.turn(d_mid)
    p_klaus = t_klaus.route_profile(d_mid, back_m=300.0, ahead_m=300.0)
    slope_before = height_at(p_klaus, d_mid) - height_at(p_klaus, d_mid - 100.0)
    slope_after = height_at(p_klaus, d_mid + 100.0) - height_at(p_klaus, d_mid)
    assert slope_before > 1.0
    assert slope_after < -1.0
    assert slope_after == pytest.approx(-slope_before, abs=0.3)

    # 3) Echte Insel: Vulkaninsel auf kueste_2 (stetige Steigung)
    v_net = Network(get_course("vulkaninsel")["network"])
    t_vulk = RouteTracker(v_net)
    d_v = v_net.length("kueste_1") + 500.0
    t_vulk.turn(d_v)
    p_vulk = t_vulk.route_profile(d_v, back_m=400.0, ahead_m=400.0)
    vb = height_at(p_vulk, d_v) - height_at(p_vulk, d_v - 150.0)
    va = height_at(p_vulk, d_v + 150.0) - height_at(p_vulk, d_v)
    assert vb * va < 0
    assert va == pytest.approx(-vb, abs=0.25)


def test_route_profile_max_points_cap():
    tracker = RouteTracker(_synthetic_dense_network())
    pts = tracker.route_profile(500.0, back_m=500.0, ahead_m=2500.0)
    assert len(pts) == 200
    assert all(pts[i][0] <= pts[i + 1][0] for i in range(len(pts) - 1))
    assert pts[0][0] <= 500.0 <= pts[-1][0]

    pts_small = tracker.route_profile(500.0, back_m=500.0, ahead_m=2500.0, max_points=50)
    assert len(pts_small) == 50
    assert pts_small[0] == pts[0]
    assert pts_small[-1] == pts[-1]


def test_route_profile_cache_hit_and_invalidation(klaus_net, monkeypatch):
    tracker = RouteTracker(klaus_net, "kuestenrunde")
    calls = 0
    orig_edges_ahead = tracker.edges_ahead

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return orig_edges_ahead(*args, **kwargs)

    monkeypatch.setattr(tracker, "edges_ahead", counted)

    # Auf derselben Kante (kueste_1: 0..100 m): exakter Cache-Treffer ohne Neuberechnung
    p0 = tracker.route_profile(10.0)
    assert calls == 1
    p1 = tracker.route_profile(15.0)
    p2 = tracker.route_profile(30.0)
    assert p1 is p0
    assert p2 is p0
    assert calls == 1

    # Kreuzungswahl (pending ändert sich) -> Neuberechnung
    tracker.choose(30.0, "n_stadion_ab", "stadion_zufahrt")
    p_choose = tracker.route_profile(30.0)
    assert p_choose is not p0
    assert calls == 2
    assert tracker.route_profile(35.0) is p_choose
    assert calls == 2

    # Wenden -> Neuberechnung
    tracker.turn(35.0)
    p_turn = tracker.route_profile(35.0)
    assert p_turn is not p_choose
    assert calls == 3
    assert tracker.route_profile(40.0) is p_turn
    assert calls == 3

    # Kantenwechsel auf frischem Tracker -> Neuberechnung
    t2 = RouteTracker(klaus_net, "kuestenrunde")
    pa = t2.route_profile(50.0)
    pb = t2.route_profile(120.0)  # auf kueste_1b
    assert pb is not pa


def test_route_profile_archipelago_continuous_across_transfer():
    course = get_course("klaus_island_archipel")
    tracker = build_run(course, "faehre_vulkaninsel", "scenery", get_course).tracker
    # Distanz der Übergangskante (Fähre Klaus Island -> Vulkaninsel) ermitteln
    transfer_start = 0.0
    transfer_len = 0.0
    for eid in tracker._route_edges:
        edge = tracker.net.edges[eid]
        if edge.get("transfer"):
            transfer_len = float(edge["length_m"])
            break
        transfer_start += float(edge["length_m"])
    assert transfer_len > 0.0

    mid = transfer_start + transfer_len * 0.5
    pts = tracker.route_profile(mid, back_m=300.0, ahead_m=1500.0)
    assert 2 <= len(pts) <= 200
    assert pts[0][0] == 0.0
    assert pts[-1][0] >= transfer_start + transfer_len + 1500.0 - 0.5
    assert all(pts[i][0] <= pts[i + 1][0] for i in range(len(pts) - 1))

    # Stetiger Übergang von Klaus Island -> Steg -> Überfahrt -> Vulkaninsel (kein Sprung > 2 m am Übergang)
    h_pre = height_at(pts, transfer_start - 10.0)
    h_ferry = height_at(pts, mid)
    h_post = height_at(pts, transfer_start + transfer_len + 10.0)
    assert abs(h_ferry - h_pre) < 2.0
    assert abs(h_post - h_ferry) < 2.0


# ================================================================== Engine-Snapshot-Tests
@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


@pytest.mark.parametrize("route_id", ["dorfrunde", "kuestenrunde"])
async def test_engine_snapshot_course_walk_named_route(er, route_id):
    island = get_course("klaus_island")
    await load_walk(er, island, route=route_id, console=False)
    await er.engine.start()
    await er.until(S.running)

    snap = er.engine.snapshot()
    json.dumps(snap)
    sc = snap["scene3d"]
    rp = sc["route_progress"]
    assert rp["state"] == "on"
    assert rp["route_id"] == route_id
    assert isinstance(rp["name"], str) and rp["name"]
    assert rp["done_m"] >= 0.0
    assert rp["total_m"] > 0.0
    assert rp["remaining_m"] >= 0.0
    assert rp["done_m"] + rp["remaining_m"] == pytest.approx(rp["total_m"], abs=0.2)

    prof = sc["route_profile"]
    assert isinstance(prof, list) and 2 <= len(prof) <= 200
    assert all(prof[i][0] <= prof[i + 1][0] for i in range(len(prof) - 1))
    er.assert_whitelist()


async def test_engine_snapshot_course_walk_without_route(er):
    island = get_course("klaus_island")
    choice = {"kind": "island_fixed", "course_id": "klaus_island"}
    wk = course_walk_workout(island, choice)
    er.sim.console_start_after_init = False
    er.engine.load(wk, USER)
    er.engine.set_course3d(island, choice, incline_source="terrain", terrain_strength_pct=100.0)
    er.engine.set_course_walk()
    snap = er.engine.snapshot()
    json.dumps(snap)
    sc = snap["scene3d"]
    assert sc["route_progress"]["name"] == "Küstenrunde 10 km"
    assert sc["route_progress"]["route_id"] is None
    assert sc["route_progress"]["state"] == "on"
    course = er.engine.course3d_choice
    assert not course.get("route_id")
    historical_course = {**course, "id": "klaus_island"}
    assert ghost_course_key(historical_course, wk.id)["route_id"] is None
    assert ghost_course_key(historical_course, wk.id) != ghost_course_key({**historical_course, "route_id": "kuestenrunde"}, wk.id)
    assert isinstance(sc["route_profile"], list) and 2 <= len(sc["route_profile"]) <= 200
    er.assert_whitelist()


async def test_engine_snapshot_island_follow_omits_route_profile(er):
    follow = get_course("klaus_island_follow")
    wk = workout(seg("Lauf", dur=60, v0=8))
    er.engine.load(wk, USER)
    er.engine.set_course3d(follow, {"kind": "island_follow", "course_id": "klaus_island_follow", "route_id": "kuestenrunde"})

    snap = er.engine.snapshot()
    json.dumps(snap)
    sc = snap["scene3d"]
    assert "route_profile" not in sc
    assert sc["route_progress"]["route_id"] == "kuestenrunde"
    er.assert_whitelist()


async def test_engine_snapshot_non_network_courses_omit_route_fields(er):
    wk = workout(seg("Warm", dur=60, v0=8), seg("Haupt", dur=120, v0=10))
    er.engine.load(wk, USER)

    # Stadionkurs ohne Wegenetz
    er.engine.set_course3d(get_course("track_400"), {"kind": "track_400"})
    sc_track = er.engine.snapshot()["scene3d"]
    assert "route_progress" not in sc_track
    assert "route_profile" not in sc_track

    # Generierter Workout-Kurs ohne Wegenetz
    er.engine.set_course3d(generate_workout_course(wk, USER), {"kind": "workout_generated"})
    sc_gen = er.engine.snapshot()["scene3d"]
    assert "route_progress" not in sc_gen
    assert "route_profile" not in sc_gen


# ================================================================== Node-Wrapper & Asset-Auslieferung
def test_routenrest_formatting_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    root = Path(__file__).resolve().parent.parent
    res = subprocess.run([node, "--test", str(root / "tests" / "routenrest.test.mjs")],
                         capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr


def test_route_progress_asset_served(tmp_path):
    from fastapi.testclient import TestClient

    from myrun_training.config import Config, LimitsConfig, PathsConfig
    from myrun_training.web.app import STATIC_DIR, create_app

    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as client:
        r = client.get("/route-progress.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
        assert r.text == (STATIC_DIR / "route-progress.js").read_text(encoding="utf-8")

