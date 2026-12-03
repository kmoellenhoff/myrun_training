# SPDX-License-Identifier: EUPL-1.2
"""H11b: Route vorab wählen, Wegenetz bei „Weg folgt Band“, Modus „Insel steuert Steigung“ (Gelände) und Umschalten."""

import asyncio
import copy
from pathlib import Path

import pytest
from conftest import wait_until
from test_engine import ERig, S, seg, workout
from test_scene3d import load_with
from test_web import USER as WEB_USER
from test_web import client, start_running, training, wait  # noqa: F401
from test_web import wk as web_wk

from myrun_training.ble import protocol as P
from myrun_training.courses import catalog
from myrun_training.courses.network import Network, RouteChoiceError, RouteTracker
from myrun_training.courses.terrain_incline import band_incline_pct, raw_slope_pct
from myrun_training.engine import EngineError
from myrun_training.engine.runner import TERRAIN_STEP_S, ConfirmRequired
from myrun_training.users import UserProfile

USER = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})
STATIC_3D = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"


@pytest.fixture(scope="module")
def island():
    return catalog.get_course("klaus_island")


@pytest.fixture(scope="module")
def follow():
    return catalog.get_course("klaus_island_follow")


@pytest.fixture
def net(island):
    return Network(island["network"])


@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


@pytest.fixture
async def er_cap(tmp_path):
    r = ERig(tmp_path, cap=True)
    yield r
    await r.close()


def routes_of(island):
    return {r["id"]: r for r in island["network"]["routes"]}


def start_of(island, route_id, edge_id):
    edges = routes_of(island)[route_id]["edges"]
    net = {e["id"]: e for e in island["network"]["edges"]}
    return sum(net[e]["length_m"] for e in edges[:edges.index(edge_id)])


# ------------------------------------------------------------------ Teil A: RouteTracker mit Route
def test_all_routes_start_with_the_first_default_edge(island):
    for r in island["network"]["routes"]:
        if r["id"] == "stadion":                       # H11c: Start auf der Bahn an der Ziellinie
            assert r["edges"] == ["stadion_runde"]
            continue
        assert r["edges"][0] == island["network"]["default_route"][0], r["id"]


def test_tracker_follows_every_route_for_one_lap_and_repeats(island, net):
    for route in island["network"]["routes"]:
        t = RouteTracker(net, route["id"])
        t.advance(route["length_m"] * 2 + 1)
        lap = []
        for s in t.segments:
            if s.start_m < route["length_m"] - 0.5:
                lap.append(s.edge_id)
        assert lap == route["edges"], route["id"]                       # Länge einer Runde = Routenlänge
        assert t.segments[len(lap)].start_m == pytest.approx(route["length_m"], abs=0.01)
        assert [s.edge_id for s in t.segments[len(lap):2 * len(lap)]] == route["edges"]       # zweite Runde gleich
        assert t.deviates is False and t.taken == []


def test_default_edge_at_every_junction_is_the_route_edge(island, net):
    route = routes_of(island)["grosse_inselrunde"]
    t = RouteTracker(net, "grosse_inselrunde")
    nodes = {"n_dorf_ab": "dorf_a", "n_kap_ab": "kap_a", "n_gipfel_ab": "gipfel_a", "n_riff_ab": "riff_a"}
    for node, edge in nodes.items():
        assert t.default_edge(node) == edge
    assert t.default_edge("n_stadion_ab") == "kueste_1b"                 # H11c: ohne Stadionroute am Stadion vorbei
    d = 0.0
    seen = set()
    for _ in range(40):
        j = t.next_junction(d, 10_000)
        assert j is not None
        expect = {**nodes, "n_stadion_ab": "kueste_1b"}
        if j["node_id"] in expect:
            seen.add(j["node_id"])
            assert j["default_edge_id"] == expect[j["node_id"]]
        d += j["distance_m"] + 5.0
        if len(seen) == len(nodes) + 1:
            break
    assert seen == set(nodes) | {"n_stadion_ab"} and route["length_m"] > 10_000
    assert RouteTracker(net).default_edge("n_dorf_ab") == "kueste_2"         # ohne Route: Standardweg


def test_deviation_and_return_to_route_at_next_junction(island, net):
    t = RouteTracker(net, "gipfelrunde")
    up = t.upcoming(110.0)
    assert up[0] == "n_dorf_ab"
    t.choose(110.0, "n_dorf_ab", "dorf_a")                                   # Abweichung von der Route
    t.advance(start_of(island, "grosse_inselrunde", "kap_a") + 100.0)
    edges = [s.edge_id for s in t.segments]
    assert "dorf_a" in edges and "dorf_b" in edges and "kap_a" not in edges
    assert "gipfel_a" in edges or t.segments[-1].edge_id.startswith("kueste")
    assert t.deviates is True and t.taken[0]["edge_id"] == "dorf_a"
    t.advance(20_000.0)
    assert "gipfel_a" in [s.edge_id for s in t.segments]                   # spätere Kreuzung folgt wieder der Route
    assert "kap_a" not in [s.edge_id for s in t.segments]


def test_choice_equal_to_route_is_no_deviation(net):
    t = RouteTracker(net, "dorfrunde")
    t.choose(110.0, "n_dorf_ab", "dorf_a")
    t.advance(1000.0)
    assert t.deviates is False and t.taken == []
    assert t.summary(1000.0)["route_id"] == "dorfrunde"


def test_unknown_route_is_an_error(net):
    with pytest.raises(RouteChoiceError, match="Route"):
        RouteTracker(net, "gibt_es_nicht")


def test_edges_ahead_does_not_consume_choices(net):
    t = RouteTracker(net)
    t.choose(110.0, "n_dorf_ab", "dorf_a")
    ahead = t.edges_ahead(110.0, 400.0)
    assert [e for e, _ in ahead][:2] == ["kueste_1b", "dorf_a"]
    assert t.pending == {"n_dorf_ab": "dorf_a"} and len(t.segments) == 2


# ------------------------------------------------------------------ Teil C: Geländesteigung
def test_terrain_incline_values_against_profile(island, net):
    t = RouteTracker(net, "gipfelrunde")
    d0 = start_of(island, "gipfelrunde", "gipfel_a")
    edge = net.edges["gipfel_a"]
    prof = edge["elevation"]

    def h(off):
        from myrun_training.courses.scene3d import height_at
        return height_at(prof, off)

    for off in (10.0, edge["length_m"] * 0.5, edge["length_m"] - 50.0):
        raw = raw_slope_pct(t, d0 + off)
        assert raw == pytest.approx((h(off + 40.0) - h(off)) / 40.0 * 100.0, abs=1e-6)
    peak = max(raw_slope_pct(t, d0 + o) for o in range(0, int(edge["length_m"]) - 50, 20))
    assert 4.0 < peak < 9.0                                                 # Gipfelweg > 4 %


def test_terrain_window_looks_ahead_across_the_edge_end(island, net):
    t = RouteTracker(net, "gipfelrunde")
    end = start_of(island, "gipfelrunde", "gipfel_b")
    a = raw_slope_pct(t, end - 20.0)                                         # Fenster reicht in die nächste Kante
    assert a != 0.0 and len(t.segments) >= 1


def test_band_incline_strength_downhill_and_steps():
    assert band_incline_pct(6.0, 100) == 6.0
    assert band_incline_pct(6.0, 50) == 3.0
    assert band_incline_pct(6.0, 0) == 0.0
    assert band_incline_pct(-3.0, 100) == 0.0                               # bergab → 0
    assert band_incline_pct(3.3, 100) == 3.5 and band_incline_pct(3.2, 100) == 3.0
    assert band_incline_pct(4.9, 150) == 5.0                                # Stärke wird auf 0..100 begrenzt
    for raw in (0.1, 1.74, 2.26, 7.77):
        v = band_incline_pct(raw, 100)
        assert v * 2 == int(v * 2)


# ------------------------------------------------------------------ Engine
def island_choice(kind="island_terrain", route=None):
    out = {"kind": kind, "id": "klaus_island", "loop_km": None}
    if route:
        out["route_id"] = route
    return out


async def run_island(er, island, *, route="gipfelrunde", kind="island_terrain", strength=100.0, dur=3600, v=3.0,
                     erg=True):
    er.engine.load(workout(seg(dur=dur, v0=v, i0=1.0)), USER)
    if kind == "island_terrain":
        er.engine.set_course3d(island, island_choice(kind, route), incline_source="terrain",
                               terrain_strength_pct=strength)
    else:
        er.engine.set_course3d(island, island_choice(kind, route))
    await er.rig.tm.connect()
    rep = await er.engine.prepare()
    assert rep.ready
    if not erg:
        await er.engine.set_erg(False)
    await er.engine.start()
    await er.until_step(1)


async def test_terrain_mode_sends_incline_from_terrain(er, island):
    await run_island(er, island)
    eng = er.engine
    snap = eng.snapshot()
    assert snap["incline_source"] == "terrain" and snap["island_mode"] == "terrain"
    assert snap["terrain_strength_pct"] == 100.0
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    await wait_until(lambda: er.sim.incline_set > 4.0, what="Gipfelsteigung > 4 %")
    snap = eng.snapshot()
    assert snap["terrain_raw_pct"] > 4.0 and snap["terrain_incline_pct"] % 0.5 == 0
    await wait_until(lambda: eng.snapshot()["terrain_sent_pct"] == pytest.approx(er.sim.incline_set), what="gesendet")
    assert er.sim.incline_set < 9.0
    er.assert_whitelist()


async def test_terrain_ignores_plan_incline_and_flat_start(er, island):
    await run_island(er, island)                                           # Plan sagt 1 %, Gelände am Start ~ 0
    await wait_until(lambda: er.engine.snapshot()["terrain_incline_pct"] is not None, what="Basis")
    assert er.engine.snapshot()["terrain_incline_pct"] != 1.0 or er.engine.snapshot()["terrain_raw_pct"] >= 0.75


async def test_terrain_rate_limit_and_min_delta(er, island, monkeypatch):
    eng = er.engine
    eng.load(workout(seg(dur=600, v0=3.0)), USER)
    eng.set_course3d(island, island_choice(route="gipfelrunde"), incline_source="terrain")
    t = {"now": 1000.0}
    monkeypatch.setattr(eng, "_clock", lambda: t["now"])
    d0 = start_of(island, "gipfelrunde", "gipfel_a")
    eng._distance = d0 + 300.0
    eng._terrain_refresh()
    first = eng._terrain_base
    assert first is not None and first > 0                                  # erster Wert sofort
    eng._distance = d0 + 900.0
    eng._terrain_refresh()
    assert eng._terrain_base == first                                       # zu früh: gehalten
    t["now"] += TERRAIN_STEP_S / eng.time_scale + 0.01
    far = band_incline_pct(raw_slope_pct(eng._route, eng._distance))
    eng._terrain_refresh()
    if abs(far - first) >= 0.5:
        assert eng._terrain_base == far
    base = eng._terrain_base
    eng._distance += 1.0                                                    # Änderung < 0,5 %: bleibt
    t["now"] += 10.0
    eng._terrain_refresh()
    assert abs(eng._terrain_base - base) < 0.5 or eng._terrain_base == band_incline_pct(raw_slope_pct(eng._route, eng._distance))


async def test_terrain_offset_adds_and_console_offset_is_against_terrain_base(er, island):
    await run_island(er, island)
    eng = er.engine
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 400.0
    await wait_until(lambda: er.sim.incline_set > 3.0, what="Steigung")
    off = await eng.adjust_incline(1.0)
    assert off == pytest.approx(1.0)
    base = eng.snapshot()["terrain_incline_pct"]
    assert er.sim.incline_set == pytest.approx(base + 1.0, abs=0.5 + 1e-6)
    eng._on_console_setpoint({"what": "incline", "value": base + 2.0})
    assert eng._off_incline == pytest.approx(2.0, abs=0.11)
    await eng.reset_offsets("incline")
    assert eng.snapshot()["manual_offsets"]["incline_pct"] == 0.0


async def test_terrain_respects_user_max_incline(tmp_path, island):
    r = ERig(tmp_path)
    try:
        user = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, max_incline_pct=3.0)
        r.engine.load(workout(seg(dur=3600, v0=3.0)), user)
        r.engine.set_course3d(island, island_choice(route="gipfelrunde"), incline_source="terrain")
        await r.rig.tm.connect()
        await r.engine.prepare()
        await r.engine.start()
        await r.until_step(1)
        r.engine._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
        await wait_until(lambda: r.sim.incline_set >= 2.5, what="Steigung")
        await asyncio.sleep(0.3)
        assert r.sim.incline_set <= 3.0 + 1e-9
    finally:
        await r.close()


async def test_terrain_sends_nothing_with_erg_off_paused_or_before_start(er, island):
    eng = er.engine
    eng.load(workout(seg(dur=3600, v0=3.0)), USER)
    eng.set_course3d(island, island_choice(route="gipfelrunde"), incline_source="terrain")
    await er.rig.tm.connect()
    await eng.prepare()
    assert eng.state == S.ready
    n = len(er.sim.ftms_writes)
    await asyncio.sleep(0.2)
    assert not [w for w in er.sim.ftms_writes[n:] if w[0] == P.OP_SET_INCLINE]    # nicht bei stehendem Band
    await eng.start()
    await er.until_step(1)
    await eng.set_erg(False)
    n = len(er.sim.ftms_writes)
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    await asyncio.sleep(0.4)
    assert not [w for w in er.sim.ftms_writes[n:] if w[0] in (P.OP_SET_INCLINE, P.OP_SET_SPEED)]     # ERG aus
    await eng.set_erg(True, confirm=True)
    await wait_until(lambda: er.sim.incline_set > 3.0, what="ERG an: Gelände sofort")
    await eng.pause()
    n = len(er.sim.ftms_writes)
    eng._distance += 300.0
    await asyncio.sleep(0.4)
    assert not [w for w in er.sim.ftms_writes[n:] if w[0] == P.OP_SET_INCLINE]    # Pause


async def test_global_limit_still_caps_speed_in_terrain_mode(er_cap, island):
    await run_island(er_cap, island, v=5.0)
    await asyncio.sleep(0.2)
    assert er_cap.sim.speed_set <= 3.0 + 1e-9
    er_cap.assert_whitelist()


async def test_incline_source_periods_in_summary(er, island, follow):
    await run_island(er, island)
    eng = er.engine
    await eng.set_island_mode("scenery", island, confirm=True)
    await eng.set_island_mode("terrain", island, strength=50.0, confirm=True)
    s = eng.build_summary()
    periods = s["incline_source_periods"]
    assert [p["strength_pct"] for p in periods] == [100.0, 50.0]
    assert all(p["source"] == "terrain" and p["to_s"] >= p["from_s"] for p in periods)
    assert any(e["kind"] == "incline_source" for e in s["events"])
    assert s["course3d"]["route_id"] == "gipfelrunde" and s["course3d"]["kind"] == "island_terrain"


async def test_island_mode_switch_keeps_tracker_and_changes_course(er, island, follow):
    await run_island(er, island, kind="island_fixed", route="grosse_inselrunde")
    eng = er.engine
    assert eng.snapshot()["island_mode"] == "scenery" and eng.snapshot()["incline_source"] == "plan"
    tracker = eng._route
    eng._distance = start_of(island, "grosse_inselrunde", "dorf_a") + 300.0
    before = eng.snapshot()["scene3d"]
    await eng.set_island_mode("follow", follow, confirm=True)
    sc = eng.snapshot()["scene3d"]
    assert eng._route is tracker and sc["course_id"] == "klaus_island_follow" and sc["kind"] == "island_follow"
    assert sc["edge_id"] == before["edge_id"] == "dorf_a" and sc["route_distance_m"] == before["route_distance_m"]
    assert eng.snapshot()["island_mode"] == "follow" and eng.course3d is follow
    assert eng.course3d_choice["id"] == "klaus_island_follow" and eng.course3d_choice["route_id"] == "grosse_inselrunde"
    await eng.set_island_mode("terrain", island, strength=80.0, confirm=True)
    snap = eng.snapshot()
    assert snap["incline_source"] == "terrain" and snap["terrain_strength_pct"] == 80.0
    assert snap["scene3d"]["course_id"] == "klaus_island" and eng._route is tracker


async def test_island_mode_needs_confirm_when_incline_changes(er, island, follow):
    await run_island(er, island, kind="island_fixed", route="gipfelrunde")           # Plan: 1 %
    eng = er.engine
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Plan 1 %")
    with pytest.raises(ConfirmRequired) as ei:
        await eng.set_island_mode("terrain", island)
    assert ei.value.preview["incline_pct"] > 4.0 and ei.value.preview["current_pct"] == 1.0
    assert eng.snapshot()["incline_source"] == "plan" and er.sim.incline_set == 1.0     # nichts passiert
    await eng.set_island_mode("terrain", island, confirm=True)
    await wait_until(lambda: er.sim.incline_set > 4.0, what="Gelände nach confirm")
    with pytest.raises(ConfirmRequired):                                                # Stärke ändert die Steigung
        await eng.set_island_mode("terrain", island, strength=30.0)
    await eng.set_island_mode("terrain", island, strength=30.0, confirm=True)
    await wait_until(lambda: er.sim.incline_set < 3.0, what="Stärke 30 %")
    await eng.set_island_mode("scenery", island, confirm=True)
    await wait_until(lambda: er.sim.incline_set == 1.0, what="zurück auf den Plan")


async def test_island_mode_erg_off_needs_no_confirm_and_sends_nothing(er, island, follow):
    await run_island(er, island, kind="island_fixed", route="gipfelrunde", erg=False)
    eng = er.engine
    eng._distance = start_of(island, "gipfelrunde", "gipfel_a") + 500.0
    n = len(er.sim.ftms_writes)
    await eng.set_island_mode("terrain", island)
    await asyncio.sleep(0.3)
    assert eng.snapshot()["incline_source"] == "terrain" and eng.snapshot()["erg_enabled"] is False
    assert not [w for w in er.sim.ftms_writes[n:] if w[0] in (P.OP_SET_INCLINE, P.OP_SET_SPEED)]


async def test_island_mode_validation(er, island, follow):
    eng = er.engine
    eng.load(workout(seg(dur=600, v0=3.0)), USER)
    with pytest.raises(EngineError, match="nicht umschaltbar"):
        await eng.set_island_mode("follow", follow)                            # Zustand idle
    eng.set_course3d(catalog.get_course("track_400"), {"kind": "track_400", "id": "track_400", "loop_km": None})
    await er.rig.tm.connect()
    await eng.prepare()
    with pytest.raises(EngineError, match="Insel-Kurs"):
        await eng.set_island_mode("terrain", island)
    with pytest.raises(EngineError):
        eng.set_course3d(catalog.get_course("track_400"), {"kind": "track_400"}, incline_source="terrain")
    with pytest.raises(EngineError):
        eng.set_course3d(island, island_choice(), incline_source="mond")
    with pytest.raises(EngineError):
        eng._clean_strength(120)


async def test_follow_island_has_network_and_junction_choice(er, follow):
    er.engine.load(workout(seg(dur=600, v0=3.0)), USER)
    er.engine.set_course3d(follow, island_choice("island_follow", "dorfrunde"))
    sc = er.engine.snapshot()["scene3d"]
    assert sc["edge_id"] == "kueste_1"
    er.engine._distance = 150.0
    nj = er.engine.snapshot()["scene3d"]["next_junction"]
    assert nj["default_edge_id"] == "dorf_a"                                    # Routenvorgabe
    er.engine.route_choice("n_dorf_ab", "kueste_2")
    assert er.engine._route.pending == {"n_dorf_ab": "kueste_2"}
    assert er.engine.snapshot()["island_mode"] == "follow"


# ------------------------------------------------------------------ API
def test_api_course_list_has_routes(client):
    courses = client.get("/api/courses3d").json()["courses"]
    island = next(c for c in courses if c["id"] == "klaus_island")
    ids = {r["id"] for r in island["routes"]}
    assert {"kuestenrunde", "gipfelrunde", "grosse_inselrunde"} <= ids
    assert all(set(r) == {"id", "name", "length_m"} for r in island["routes"])
    follow = next(c for c in courses if c["id"] == "klaus_island_follow")
    assert follow["routes"] == island["routes"]


@pytest.mark.parametrize("kind", ["island_fixed", "island_follow", "island_terrain"])
def test_api_load_with_route_id(client, kind):
    r = load_with(client, {"kind": kind, "route_id": "gipfelrunde"})
    assert r.status_code == 200, r.text
    snap = training(client)
    assert snap["island_mode"] == {"island_fixed": "scenery", "island_follow": "follow", "island_terrain": "terrain"}[kind]
    assert snap["incline_source"] == ("terrain" if kind == "island_terrain" else "plan")
    assert client.app_state.engine.course3d_choice["route_id"] == "gipfelrunde"
    assert client.app_state.engine._route.route_id == "gipfelrunde"
    client.post("/api/stop")


def test_api_load_island_terrain_sets_terrain_and_strength(client):
    assert load_with(client, {"kind": "island_terrain", "terrain_strength_pct": 40}).status_code == 200
    snap = training(client)
    assert snap["incline_source"] == "terrain" and snap["terrain_strength_pct"] == 40.0
    assert client.get("/api/training/course3d").json()["id"] == "klaus_island"
    assert client.app_state.engine.course3d_choice["kind"] == "island_terrain"


@pytest.mark.parametrize("bad", [
    {"kind": "island_fixed", "route_id": "gibt_es_nicht"}, {"kind": "island_terrain", "route_id": 5},
    {"kind": "track_400", "route_id": "gipfelrunde"}, {"kind": "workout_generated", "route_id": "x"},
    {"kind": "island_fixed", "route_id": ""}, {"kind": "island_fixed", "terrain_strength_pct": 50},
    {"kind": "island_terrain", "terrain_strength_pct": 101}, {"kind": "island_terrain", "terrain_strength_pct": -1},
    {"kind": "island_terrain", "terrain_strength_pct": "x"}])
def test_api_load_rejects_bad_route_or_strength(client, bad):
    assert load_with(client, bad).status_code == 400


def test_api_island_mode_switch_and_preview(client):
    start_running(client)
    r = client.post("/api/training/load", json={"user": "anna", "workout": "kurz"})  # Training läuft: nicht neu laden
    assert r.status_code == 409
    client.post("/api/training/stop")
    wait(lambda: training(client)["state"] == "paused", what="Pause")
    wait(lambda: client.get("/api/training").json()["can_finish"], what="Band steht")
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 200
    wait(lambda: training(client)["state"] in ("aborted", "finished"), what="Ende")
    assert load_with(client, {"kind": "island_fixed", "route_id": "gipfelrunde"}).status_code == 200
    r = client.post("/api/training/start", json={"confirm": True})
    assert r.status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running")
    eng = client.app_state.engine
    wait(lambda: client.app_state.engine.tm.telemetry.speed_meas_kmh and client.app_state.engine.tm.telemetry.speed_meas_kmh > 0.5,
         what="Band läuft")
    assert client.post("/api/training/island_mode", json={"mode": "mond"}).status_code == 400
    assert client.post("/api/training/island_mode", json={"mode": "terrain", "terrain_strength_pct": 500}).status_code == 400
    assert client.post("/api/training/island_mode", json={"mode": "terrain", "confirm": "ja"}).status_code == 400
    eng._distance = start_of(catalog.get_course("klaus_island"), "gipfelrunde", "gipfel_a") + 500.0
    r = client.post("/api/training/island_mode", json={"mode": "terrain"})
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["needs_confirm"] is True and body["preview"]["incline_pct"] > 4.0 and "Steigung" in body["detail"]
    assert training(client)["incline_source"] == "plan"
    tracker = eng._route
    r = client.post("/api/training/island_mode", json={"mode": "terrain", "confirm": True, "terrain_strength_pct": 100})
    assert r.status_code == 200, r.text
    assert r.json()["incline_source"] == "terrain" and eng._route is tracker
    r = client.post("/api/training/island_mode", json={"mode": "follow", "confirm": True})
    assert r.status_code == 200
    snap = r.json()
    assert snap["island_mode"] == "follow" and snap["scene3d"]["course_id"] == "klaus_island_follow"
    assert client.get("/api/training/course3d").json()["id"] == "klaus_island_follow"
    assert snap["scene3d"]["edge_id"].startswith(("kueste", "gipfel"))


def test_api_island_mode_without_island_course_is_409(client):
    assert client.post("/api/training/island_mode", json={"mode": "follow"}).status_code == 409      # kein Training
    assert load_with(client, {"kind": "track_400"}).status_code == 200
    assert client.post("/api/training/island_mode", json={"mode": "follow"}).status_code == 409
    assert load_with(client, {"kind": "island_fixed"}).status_code == 200
    assert client.post("/api/training/island_mode", json={"mode": "scenery"}).status_code == 200      # gleicher Modus: nichts


def test_summary_route_id_makes_gps_follow_the_route(island):
    from myrun_training.courses.geomap import geo_track_for_choice
    net = Network(island["network"])
    t = RouteTracker(net, "dorfrunde")
    summary = t.summary(2000.0)
    choice = {"kind": "island_terrain", "id": "klaus_island", "route": summary, "route_id": "dorfrunde"}
    track = geo_track_for_choice(choice, 2000.0)
    assert track.route is not None


def test_static_3d_files_stay_free_of_api_access():
    for p in (STATIC_3D / "3d").glob("*.js"):
        text = p.read_text(encoding="utf-8")
        assert "api." not in text and "fetch(" not in text and "WebSocket" not in text, p.name


def test_frontend_wiring_h11b():
    read = lambda rel: (STATIC_3D / rel).read_text(encoding="utf-8")        # noqa: E731
    assert "islandMode:" in read("api.js") and "/api/training/island_mode" in read("api.js")
    scene = read("pages/scene3d.js")
    assert "// ===== H11b Anfang" in scene and "// ===== H11b Ende" in scene
    assert "course-choice.js" in read("course-choice-ui.js")                # H11c: Abbildung der Auswahl auf die API
    assert "route_id" in read("course-choice.js") and "island_terrain" in read("course-choice.js")
    assert "createIslandSwitch" in read("pages/live.js")
    assert "setLiveNet" in read("3d/scenery.js") and "net.track = self" in read("3d/route.js")
