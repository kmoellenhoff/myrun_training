# SPDX-License-Identifier: EUPL-1.2
"""C3: Nebelboot-Routen mit eigenem Startpunkt am Wrackstrand, Delfine nah am Steg, Mini-Karten mit Lagune als Wasser."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from myrun_training.courses import archipelago as A
from myrun_training.courses import catalog
from myrun_training.courses.geomap import geo_track_for_choice

ROUTES = ("nebelboot_wrackstrand", "nebel_huepfer_wrackstrand")
REPO = Path(__file__).resolve().parent.parent


def _run(rid: str):
    return A.build_run(catalog.get_course(A.extended_id("klaus_island")), rid, "scenery", catalog.get_course)


@pytest.mark.parametrize("rid", ROUTES)
def test_route_starts_at_wrackstrand_with_early_crossing(rid):
    t = _run(rid).tracker
    route = next(r for r in t.net.routes if r["id"] == rid)
    assert route["edges"][0] == "klaus_island/kueste_9" and route["start_node"] == "n_riff_ab"
    loc = t.locate(1.0)
    assert (loc["island"], loc["edge_id"]) == ("klaus_island", "kueste_9")
    # Überfahrt nach Küstenstück (480 m) und Steg (36 m): kommt nach rund 516 m, nicht erst nach 8,2 km
    d = 0.0
    while t.locate(d)["transfer"] is None:
        d += 1.0
    assert 500 <= d <= 530
    assert t.locate(d + 25)["island"] == "nebelinsel"


def test_route_lengths_and_return():
    nets = {i: catalog.get_course(A.extended_id(i))["network"] for i in A.ISLANDS}
    routes = {r["id"]: r for r in A.merged_network("klaus_island", nets)["routes"]}
    assert routes["nebelboot_wrackstrand"]["length_m"] == pytest.approx(571.8, abs=1.0)
    assert 9500 < routes["nebel_huepfer_wrackstrand"]["length_m"] < 9800
    back = routes["nebel_huepfer_wrackstrand"]["edges"]
    assert back[-2] == "nebelboot_nebelinsel_klaus_island" and back[-1] == "klaus_island/steg_an_nebel"
    opts = next(o for o in A.route_options(catalog.get_course) if o["island"] == "klaus_island")
    assert {r["id"] for r in opts["archipelago_routes"] if r.get("start_node")} == set(ROUTES)


def test_gps_starts_at_route_start_node():
    run = _run("nebelboot_wrackstrand")
    t = run.tracker
    t.advance(700.0)
    choice = {"kind": "island_fixed", "id": A.extended_id("klaus_island"), "archipelago": "klaus_archipel", "route": t.summary(700.0)}
    track = geo_track_for_choice(choice, 700.0)
    k = catalog.get_course("klaus_island_archipel")
    n = next(x for x in k["network"]["nodes"] if x["id"] == "n_riff_ab")
    ref = k["geo"]
    start = track.route.geo_at(0.0)
    k_lat = 111320.0
    dx = (start[1] - ref["origin_lon"]) * k_lat * math.cos(math.radians(ref["origin_lat"]))
    dy = (start[0] - ref["origin_lat"]) * k_lat
    assert math.hypot(dx - n["x"], dy - n["y"]) < 5.0


def test_dolphin_pods_near_decks():
    atoll = catalog.get_course("lagunen_atoll")
    pods = atoll["scenery"]["lagoon"]["dolphins"]
    decks = [e["path"] for e in atoll["network"]["edges"] if e["id"] in ("steg_nord", "steg_sued")]

    def near(p):
        return min(math.hypot(p["x"] - x, p["y"] - y) for path in decks for x, y in path)
    close = [p for p in pods if near(p) <= 30.0]
    assert 1 <= len(close) <= 3 and all(p["r"] <= 12 for p in close)
    assert len(pods) >= 7


def test_dolphins_stay_off_in_low_quality():
    src = (REPO / "src/myrun_training/web/static/3d/lagoon.js").read_text(encoding="utf-8")
    assert "if (!low) {" in src and "(lg.dolphins || [])" in src


def test_mini_maps_draw_lagoon_as_water(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_island_map", REPO / "tools/make_island_map.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "atoll.png"
    mod.render(str(out), 1200, "lagunen_atoll")
    from PIL import Image
    im = Image.open(out).convert("RGB")
    # Mini-Karte „Atollring“: Mitte der Karte ist Lagunenwasser (kein Sandton wie die Landfläche)
    water = [(84, 176, 184), (96, 206, 196)]
    src = (REPO / "tools/make_island_map.py").read_text(encoding="utf-8")
    assert "lagoon_outline(course, lag)" in src and im.size[0] == 1200
    assert any(sum(abs(a - b) for a, b in zip(px, w)) < 12 for w in water for px in im.getdata())
