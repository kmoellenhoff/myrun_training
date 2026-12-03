# SPDX-License-Identifier: EUPL-1.2
"""Routenrest (Teil A): Server-Unit-Tests für `RouteTracker.route_progress` (benannte Routen, Abweichen, Wenden, Archipel)."""

import pytest

from myrun_training.courses.archipelago import build_run
from myrun_training.courses.catalog import get_course
from myrun_training.courses.network import Network, RouteTracker, bidirectional_network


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
def test_without_route_returns_none(klaus_net):
    tracker = RouteTracker(klaus_net)
    assert tracker.route_name is None
    assert tracker.route_progress(0.0) is None
    assert tracker.route_progress(500.0) is None

    arch = build_run(get_course("klaus_island_archipel"), None, "scenery", get_course).tracker
    assert arch.route_progress(0.0) is None
    assert arch.route_progress(250.0) is None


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
