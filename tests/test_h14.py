# SPDX-License-Identifier: EUPL-1.2
"""H14: Schatzkarte, Abzeichen, goldene Truhe (Auswertung gespeicherter Läufe, API, CLI, Oberfläche)."""

import copy
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from test_web import client  # noqa: F401

from myrun_training import badges
from myrun_training.courses import catalog
from myrun_training.engine.recorder import SAMPLE_COLUMNS
from myrun_training.history import HistoryStore

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")
USER = "laeufer_a"
NET = catalog.get_course("klaus_island")["network"]
EDGE = {e["id"]: e for e in NET["edges"]}
ROUTE = {r["id"]: r for r in NET["routes"]}
C_FIXED = {"kind": "island_fixed", "id": "klaus_island", "loop_km": None}
C_GEN = {"kind": "workout_generated", "id": "workout_kurz", "length_m": 2000.0}       # ohne Wegenetz


def edges_of(ids, first=0.0):
    """Kantenfolge wie in summary.json (`course3d.route.edges`) aus Kanten-IDs, Startdistanzen fortlaufend."""
    out, d = [], first
    for i in ids:
        out.append({"edge_id": i, "start_m": round(d, 3), "length_m": EDGE[i]["length_m"]})
        d += EDGE[i]["length_m"]
    return out, d


def rows(spec):
    out = []
    for state, e, d, *rest in spec:
        row = {c: None for c in SAMPLE_COLUMNS}
        row.update(state=state, elapsed_s=e, distance_m=d, connected=True)
        if rest:
            row.update(step_index=rest[0], speed_meas_kmh=rest[1])
        out.append(row)
    return out


def save(st, day, ids=None, *, dist=None, el=None, outcome="finished", route=True, course3d=None, ghost=None, steps=None,
         samples=None, user=USER, workout="kurz", hour=8):
    """Speichert einen synthetischen Lauf (Läufer A) und liefert die Lauf-ID. `ids` = gelaufene Kanten (ganz), `dist` ggf. kürzer."""
    c3 = copy.deepcopy(course3d if course3d is not None else C_FIXED)
    total = dist
    if ids is not None and c3.get("kind") in badges.ISLAND_KINDS:
        edges, end = edges_of(ids)
        total = end if dist is None else dist
        if route:
            c3["route"] = {"edges": edges, "choices": [], "deviates": False, "route_id": None}
    total = 1000.0 if total is None else total
    el = total / (10 / 3.6) if el is None else el
    start = datetime(2026, 11, day, hour, 0, 0, tzinfo=timezone.utc)
    s = {"start": start.isoformat(), "workout": {"id": workout, "name": "Kurz"}, "outcome": outcome,
         "totals": {"distance_m": total, "elapsed_s": el}, "course3d": c3}
    if ghost:
        s["ghost"] = ghost
    if steps:
        s["steps"] = steps
    return st.save(user, workout, start, s, samples if samples is not None else rows([("running", 0.0, 0.0), ("running", el, total)]))


COAST = list(ROUTE["kuestenrunde"]["edges"])


@pytest.fixture
def st(tmp_path):
    return HistoryStore(tmp_path)


def state_of(st):
    return json.loads((badges.treasure_path(st, USER)).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ Schatzkarte: Kanten und Abdeckung
def test_edges_counted_only_when_completed_and_coverage(st):
    save(st, 1, COAST[:3], dist=sum(EDGE[i]["length_m"] for i in COAST[:2]) + 50)        # dritte Kante nur angelaufen
    ed = state_of(st)["courses"]["klaus_island"]["edges"]
    assert set(ed) == {"kueste_1", "kueste_1b"} and ed["kueste_1"]["count"] == 1 and ed["kueste_1"]["first"].startswith("2026-11-01")
    save(st, 2, COAST[:2])
    save(st, 3, ["kueste_1", "stadion_zufahrt", "stadion_runde", "stadion_runde", "stadion_zurueck", "kueste_1b"])
    ed = state_of(st)["courses"]["klaus_island"]["edges"]
    assert ed["kueste_1"]["count"] == 3 and ed["kueste_1"]["first"].startswith("2026-11-01") and ed["stadion_runde"]["count"] == 2
    v = badges.view(st, USER)
    c = v["courses"]["klaus_island"]
    total = sum(e["length_m"] for e in NET["edges"] if not e.get("reverse_of"))
    got = sum(EDGE[i]["length_m"] for i in ed)
    assert c["coverage_pct"] == pytest.approx(got / total * 100, abs=0.1) and 0 < c["coverage_pct"] < 10
    assert v["aliases"] == {"klaus_island_follow": "klaus_island", "vulkaninsel_follow": "vulkaninsel",
                            "lagunen_atoll_follow": "lagunen_atoll", "nebelinsel_follow": "nebelinsel"}      # H16b, Lagunen-Atoll, Nebelinsel


def test_legacy_edge_sequences_are_normalised(st):
    """Läufe vor der Weggabel Stadion kennen kueste_1 nur ungeteilt (248 m): kueste_1b wird ergänzt."""
    old = [{"edge_id": "kueste_1", "start_m": 0.0, "length_m": 248.0}, {"edge_id": "dorf_a", "start_m": 248.0, "length_m": 574.0}]
    start = datetime(2026, 11, 1, 8, tzinfo=timezone.utc)
    s = {"start": start.isoformat(), "workout": {"id": "kurz", "name": "Kurz"}, "outcome": "finished",
         "totals": {"distance_m": 900.0, "elapsed_s": 300.0}, "course3d": {**C_FIXED, "route": {"edges": old}}}
    st.save(USER, "kurz", start, s, rows([("running", 0.0, 0.0), ("running", 300.0, 900.0)]))
    ed = state_of(st)["courses"]["klaus_island"]["edges"]
    assert set(ed) == {"kueste_1", "kueste_1b", "dorf_a"}


def test_run_without_stored_route_follows_the_default_route(st):
    save(st, 1, dist=1500.0, route=False, ids=COAST)         # vor H11: keine Kantenfolge gespeichert
    ed = state_of(st)["courses"]["klaus_island"]["edges"]
    assert set(ed) == {"kueste_1", "kueste_1b", "kueste_2", "kueste_3"}      # 100 + 148 + 1000 + 252 = 1500 m


def test_runs_without_network_course_still_count_distance(st):
    save(st, 1, dist=5200.0, course3d={"kind": "workout_generated", "id": "workout_kurz", "length_m": 5200.0})
    s = state_of(st)
    assert s["courses"] == {} and {"dist_1k", "dist_5k"} <= set(s["badges"]) and "dist_10k" not in s["badges"]


# ------------------------------------------------------------------ Abzeichen
def earned(st):
    return set(state_of(st)["badges"])


def gsave(st, day, **kw):
    """Lauf auf einem Kurs ohne Wegenetz (nur Distanz, Geist, Duell, Bestleistung zählen)."""
    return save(st, day, course3d=C_GEN, **kw)


def test_distance_badges_and_half_marathon(st):
    gsave(st, 1, dist=999.0)
    assert earned(st) == set()
    gsave(st, 2, dist=1000.0)
    assert earned(st) == {"dist_1k"}
    gsave(st, 3, dist=10000.0)
    gsave(st, 4, dist=badges.HALF_MARATHON_M - 1)
    assert earned(st) == {"dist_1k", "dist_5k", "dist_10k"}
    gsave(st, 5, dist=badges.HALF_MARATHON_M)
    assert "dist_hm" in earned(st) and state_of(st)["badges"]["dist_1k"]["count"] == 4


def test_coast_route_and_each_route_and_all_routes_and_all_ways(st):
    save(st, 1, COAST[:-1], dist=9000.0)
    assert "kuestenrunde" not in earned(st)
    save(st, 2, COAST)
    assert "kuestenrunde" in earned(st) and "route_dorfrunde" not in earned(st)
    for rid in ("dorfrunde", "leuchtturmschleife", "gipfelrunde", "wrackstrand"):
        save(st, 3, ROUTE[rid]["edges"])
        assert f"route_{rid}" in earned(st)
    assert "alle_routen" not in earned(st)          # Stadion fehlt noch
    save(st, 4, ["kueste_1", "stadion_zufahrt", "stadion_runde", "stadion_zurueck"])
    assert "route_stadion" in earned(st) and "ort_stadion" in earned(st)
    assert "alle_routen" not in earned(st) and "route_grosse_inselrunde" not in earned(st)
    save(st, 5, ROUTE["grosse_inselrunde"]["edges"])
    assert {"route_grosse_inselrunde", "alle_routen", "alle_wege"} <= earned(st)
    assert badges.view(st, USER)["courses"]["klaus_island"]["coverage_pct"] == 100.0


def test_places_and_stadium_laps(st):
    save(st, 1, ROUTE["gipfelrunde"]["edges"])
    assert {"ort_gipfel"} <= earned(st) and "ort_kap" not in earned(st)
    save(st, 2, ROUTE["grosse_inselrunde"]["edges"])
    assert {"ort_gipfel", "ort_kap", "ort_dorf", "ort_riff"} <= earned(st)
    save(st, 3, ["kueste_1", "stadion_zufahrt"] + ["stadion_runde"] * 9)
    assert "ort_stadion" in earned(st) and "stadion_10" not in earned(st)
    save(st, 4, ["kueste_1", "stadion_zufahrt"] + ["stadion_runde"] * 10)
    assert "stadion_10" in earned(st)


def test_ghost_badges_need_a_lead_and_a_finished_run(st):
    gsave(st, 1, dist=1000.0, ghost={"mode": "best", "final_gap_m": 0.0})
    gsave(st, 2, dist=1000.0, ghost={"mode": "best", "final_gap_m": -12.0})
    assert earned(st) & {"geist_geschlagen", "geist_pace"} == set()
    gsave(st, 3, dist=1000.0, ghost={"mode": "pace", "final_gap_m": 30.0}, outcome="aborted")
    assert earned(st) & {"geist_geschlagen", "geist_pace"} == set()
    gsave(st, 4, dist=1000.0, ghost={"mode": "last", "final_gap_m": 5.0})
    assert "geist_geschlagen" in earned(st) and "geist_pace" not in earned(st)
    gsave(st, 5, dist=1000.0, ghost={"mode": "pace", "final_gap_m": 1.0})
    assert "geist_pace" in earned(st)


def _steps(targets):
    return [{"index": i + 1, "speed_start_kmh": t, "speed_end_kmh": t} for i, t in enumerate(targets)]


def _duel_samples(targets, means, secs=30):
    spec, e, d = [], 0.0, 0.0
    for i, m in enumerate(means):
        for _ in range(secs):
            spec.append(("running", e, d, i + 1, m))
            e += 1.0
            d += m / 3.6
    spec.append(("running", e, d, len(means), means[-1]))
    return rows(spec), d, e


def test_duel_held_rule(st):
    targets = [8.0, 12.0, 8.0, 12.0, 8.0]                  # zwei schnellere Intervalle
    held = [8.0, 11.8, 8.0, 12.0, 8.0]                     # 11,8 >= 12 - 0,3: gehalten
    smp, d, e = _duel_samples(targets, held)
    save(st, 1, dist=d, el=e, steps=_steps(targets), samples=smp)
    assert "duell_gehalten" in earned(st)
    missed = [8.0, 11.6, 8.0, 12.0, 8.0]                   # 11,6 < 11,7
    smp, d, e = _duel_samples(targets, missed)
    save(st, 2, dist=d, el=e, steps=_steps(targets), samples=smp, user="laeufer_b")
    assert "duell_gehalten" not in set(json.loads((badges.treasure_path(st, "laeufer_b")).read_text())["badges"])
    # nur ein schnelleres Intervall oder abgebrochener Lauf: kein Abzeichen
    t1 = [8.0, 12.0, 8.0]
    smp, d, e = _duel_samples(t1, [8.0, 12.0, 8.0])
    save(st, 3, dist=d, el=e, steps=_steps(t1), samples=smp, user="laeufer_c")
    assert "duell_gehalten" not in set(json.loads((badges.treasure_path(st, "laeufer_c")).read_text())["badges"])
    smp, d, e = _duel_samples(targets, held)
    save(st, 4, dist=d, el=e, steps=_steps(targets), samples=smp, user="laeufer_d", outcome="aborted")
    assert "duell_gehalten" not in set(json.loads((badges.treasure_path(st, "laeufer_d")).read_text())["badges"])


def test_duel_only_counts_running_state_and_ignores_unmeasured_intervals():
    targets = [8.0, 12.0, 8.0, 12.0]
    smp, d, e = _duel_samples(targets, [8.0, 12.0, 8.0, 12.0], secs=5)       # nur 5 s je Intervall: nicht bewertet
    assert badges.duel_stats({"steps": _steps(targets)}, smp) == (0, 0)
    smp, d, e = _duel_samples(targets, [8.0, 12.0, 8.0, 12.0], secs=30)
    for r in smp[30:60]:
        r["state"] = "paused"                               # Pause zählt nicht als Messzeit
    assert badges.duel_stats({"steps": _steps(targets)}, smp) == (1, 1)
    assert badges.duel_stats({"steps": _steps(targets), "limits": {"max_speed_kmh": 3.0}}, smp) == (0, 0)   # alle Soll gekappt auf die Grenze 3,0


# ------------------------------------------------------------------ Gummiente
def test_duck_hidden_until_found_then_in_view(st):
    eid, off = badges.duck_spot("klaus_island")
    ids = COAST[:COAST.index(eid) + 1]
    start = sum(EDGE[i]["length_m"] for i in ids[:-1])
    save(st, 1, ids[:-1], dist=start + 10)
    v = badges.view(st, USER)
    assert v["duck_found"] is False and "gummiente" not in {b["id"] for b in v["badges"]}
    assert "gummiente" not in json.dumps(v).lower().replace('"duck_found"', "") and "gummi" not in json.dumps(v).lower()
    save(st, 2, ids, dist=start + off - 16.0)                  # 16 m davor: noch nicht gefunden
    assert "gummiente" not in earned(st)
    save(st, 3, ids, dist=start + off - 14.0)                  # innerhalb ±15 m
    assert "gummiente" in earned(st)
    v = badges.view(st, USER)
    assert v["duck_found"] is True and any(b["id"] == "gummiente" and b["earned"] for b in v["badges"])
    assert state_of(st)["badges"]["gummiente"]["run_id"].startswith("20261103")


def test_duck_not_found_on_other_courses(st):
    save(st, 1, dist=12000.0, course3d={"kind": "workout_generated", "id": "workout_kurz", "length_m": 12000.0})
    assert "gummiente" not in earned(st)


def test_duck_spot_is_deterministic_and_on_the_network():
    eid, off = badges.duck_spot("klaus_island")
    assert eid in EDGE and 0 <= off <= EDGE[eid]["length_m"]
    assert badges.duck_spot("track_400") is None


# ------------------------------------------------------------------ Goldene Truhe
def golden(st, rid):
    return "goldene_truhe" in st.get(USER, rid)["badges_earned"]


def test_golden_chest_first_run_never_second_faster_yes(st):
    a = gsave(st, 1, dist=2000.0, el=600.0)
    assert "goldene_truhe" not in earned(st) and not golden(st, a)
    b = gsave(st, 2, dist=2000.0, el=700.0)               # langsamer
    assert "goldene_truhe" not in earned(st)
    c = gsave(st, 3, dist=2000.0, el=550.0)               # schneller als alle: Bestleistung
    assert golden(st, c)
    assert state_of(st)["badges"]["goldene_truhe"]["run_id"].split("_")[0] == "20261103"
    d = gsave(st, 4, dist=2000.0, el=500.0)               # nochmals besser: wieder gemeldet, Zähler erhöht
    assert golden(st, d) and state_of(st)["badges"]["goldene_truhe"]["count"] == 2
    e = gsave(st, 5, dist=2000.0, el=600.0)
    assert not golden(st, e) and not golden(st, b) and not golden(st, a)


def test_golden_chest_is_per_course_and_needs_finished_and_distance(st):
    follow = {"kind": "island_follow", "id": "klaus_island_follow"}
    gsave(st, 1, dist=2000.0, el=600.0)
    gsave(st, 2, dist=2000.0, el=100.0, outcome="aborted")
    gsave(st, 3, dist=400.0, el=10.0)                                      # unter 500 m
    save(st, 4, dist=2000.0, el=100.0, course3d=follow)                    # anderer Kurs: erster Lauf dort
    save(st, 5, dist=2000.0, el=100.0, course3d={**C_GEN, "id": "workout_anders"}, workout="anders")   # anderes Workout
    assert "goldene_truhe" not in earned(st)
    save(st, 6, dist=2000.0, el=90.0, course3d=follow)
    assert "goldene_truhe" in earned(st)


# ------------------------------------------------------------------ Neuberechnung, Fehler, Dateien
def test_rebuild_is_idempotent_and_equals_incremental(st):
    save(st, 1, COAST, el=3600.0)
    save(st, 2, ROUTE["gipfelrunde"]["edges"], el=3000.0)
    save(st, 3, dist=2000.0, ghost={"mode": "best", "final_gap_m": 4.0})
    inc = state_of(st)
    ids = {r["run_id"]: st.get(USER, r["run_id"])["badges_earned"] for r in st.list(USER)}
    one = badges.rebuild(st, USER)
    two = badges.rebuild(st, USER)
    assert one == two == inc == state_of(st)
    assert ids == {r["run_id"]: st.get(USER, r["run_id"])["badges_earned"] for r in st.list(USER)}


def test_missing_treasure_is_built_from_old_runs(st):
    save(st, 1, COAST)
    (badges.treasure_path(st, USER)).unlink()
    v = badges.view(st, USER)                            # Nutzer vor H14: einmalige Berechnung
    assert any(b["id"] == "kuestenrunde" and b["earned"] for b in v["badges"])
    assert (badges.treasure_path(st, USER)).is_file()
    (badges.treasure_path(st, USER)).write_text("kaputt", encoding="utf-8")
    save(st, 2, dist=1000.0)                              # unlesbare Datei: Neuberechnung beim nächsten Lauf
    assert earned(st) >= {"kuestenrunde", "dist_1k"}


def test_failing_badges_never_prevent_saving(st, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("kaputt")
    monkeypatch.setattr(badges, "award_run", boom)
    rid = save(st, 1, dist=1000.0)
    assert st.get(USER, rid)["workout"]["id"] == "kurz" and st.last_award_error and "kaputt" in st.last_award_error
    monkeypatch.undo()
    save(st, 2, dist=1000.0)
    assert st.last_award_error is None


def test_broken_run_is_skipped_by_rebuild(st):
    save(st, 1, dist=1000.0)
    bad = save(st, 2, dist=1000.0)
    (st.run_dir(USER, bad) / "samples.csv").unlink()
    state = badges.rebuild(st, USER)
    assert state["badges"]["dist_1k"]["count"] == 2 and bad not in state["applied"]      # C4: Abzeichen gehen nie verloren


def test_out_of_order_run_triggers_rebuild(st):
    save(st, 5, dist=2000.0, el=600.0)
    save(st, 2, dist=2000.0, el=500.0)                   # älterer Lauf wird nachträglich gespeichert
    s = state_of(st)
    assert s["applied"] == sorted(s["applied"]) and s["last_run_id"] == s["applied"][-1]


def test_treasure_file_has_no_personal_data(st):
    save(st, 1, COAST)
    text = (badges.treasure_path(st, USER)).read_text(encoding="utf-8")
    assert "Läufer" not in text and "duck" not in text and "Gummi" not in text
    assert not list(badges.treasure_path(st, USER).parent.glob(".treasure*"))      # atomar: keine Reste


# ------------------------------------------------------------------ API und CLI
def _api_run(client, ids=None, dist=1000.0):
    c = client
    assert c.post("/api/users", json={"id": USER, "name": "Läufer A", "ref_paces": {"10k": "6:00"}}).status_code in (201, 409)
    return c.app_state.history


def test_api_treasure_shape_and_rebuild(client):
    st = _api_run(client)
    r = client.get(f"/api/users/{USER}/treasure")
    assert r.status_code == 200
    d = r.json()
    assert d["courses"]["klaus_island"]["coverage_pct"] == 0.0 and d["new_badges_of_last_run"] == [] and d["duck_found"] is False
    assert all(not b["earned"] for b in d["badges"]) and "gummiente" not in {b["id"] for b in d["badges"]}
    assert d["courses"]["klaus_island"]["places"] and not any(p["reached"] for p in d["courses"]["klaus_island"]["places"])
    save(st, 1, ROUTE["gipfelrunde"]["edges"])
    d = client.get(f"/api/users/{USER}/treasure").json()
    c = d["courses"]["klaus_island"]
    assert c["edges"]["gipfel_a"] == {"count": 1, "first": c["edges"]["gipfel_a"]["first"]} and c["coverage_pct"] > 50
    assert {p["node_id"] for p in c["places"] if p["reached"]} >= {"n_gipfel", "n_stadion"} - {"n_stadion"}
    assert {b["id"] for b in d["new_badges_of_last_run"]} == {b["id"] for b in d["badges"] if b["earned"]} and d["last_run_id"]
    for b in d["badges"]:
        assert {"id", "name", "description", "icon", "group", "earned", "date", "run_id", "count"} <= set(b)
    d2 = client.post(f"/api/users/{USER}/treasure/rebuild").json()
    assert d2 == d
    assert client.get("/api/users/gibtsnicht/treasure").status_code == 404
    assert client.post("/api/users/gibtsnicht/treasure/rebuild").status_code == 404


def test_api_run_summary_carries_badges_earned(client):
    st = _api_run(client)
    rid = save(st, 1, COAST)
    s = client.get(f"/api/history/{USER}/{rid}").json()
    assert "kuestenrunde" in s["badges_earned"] and "dist_10k" in s["badges_earned"]


def test_cli_badges(tmp_path, capsys):
    from myrun_training import cli
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    assert cli.main(["--config", str(cfg), "users", "add", "--id", USER, "--name", "Läufer A", "--pace-10k", "6:00"]) in (0, 2)
    st = HistoryStore(tmp_path / "data")
    save(st, 1, COAST)
    (badges.treasure_path(st, USER)).unlink()
    capsys.readouterr()
    assert cli.main(["--config", str(cfg), "badges", "rebuild", "--user", USER]) == 0
    out = capsys.readouterr().out
    assert "neu berechnet" in out and "Strandläufer" in out and "[x]" in out and "% des Wegenetzes" in out
    assert cli.main(["--config", str(cfg), "badges", "list", "--user", USER]) == 0
    assert cli.main(["--config", str(cfg), "badges", "list", "--user", "gibtsnicht"]) == 2


# ------------------------------------------------------------------ Oberfläche (statisch)
def _src(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_treasure_js_is_pure_display_logic():
    src = _src("3d/treasure.js")
    for forbidden in ("api.", "fetch(", "WebSocket", "document.", "localStorage", "import "):
        assert forbidden not in src, forbidden
    for f in ("treasure-ui.js", "treasure.css"):
        assert (STATIC / f).is_file()
    ui = _src("treasure-ui.js")
    assert "fetch(" not in ui and "localStorage" not in ui and "api.treasure(" in ui


def test_pages_are_wired_with_marked_blocks():
    karte, hist, live, scene = _src("pages/karte.js"), _src("pages/history.js"), _src("pages/live.js"), _src("pages/scene3d.js")
    assert "H14 Anfang" in karte and "H14 Ende" in karte and "treasure-ui.js" in karte and "Meine Schatzkarte" in karte
    assert "treasure-ui.js" in hist and "badges_earned" in hist
    assert "// ===== H14 Anfang" in live and "// ===== H14 Ende" in live and "new_badges_of_last_run" in live
    assert "// ===== H14 Anfang" in scene and "// ===== H14 Ende" in scene and "duckToast" in scene and "goldenChestEffect" in scene
    api = _src("api.js")
    assert "/treasure`" in api and "treasure/rebuild" in api


def test_duck_stays_hidden_on_the_map_until_found():
    karte = _src("pages/karte.js")
    assert "'duck'" in karte and "skipType(o.type, tv.duck)" in karte and "withoutDuck(course)" in karte
    assert not re.search(r"SKIP_TYPES = new Set\([^)]*duck", karte)              # nicht mehr fest ausgeblendet, sondern vom Fund abhängig
    assert "duck: !!(on && treasure.duck_found)" in karte


def test_every_server_badge_icon_has_a_drawing():
    names = _node_json(f"""
import {{ ICON_NAMES }} from '{(STATIC / '3d' / 'treasure.js').as_uri()}';
console.log(JSON.stringify(ICON_NAMES));""")
    for b in badges.badge_catalog():
        assert b["icon"] in names, b


def test_no_hardcoded_network_ids_in_new_js():
    forbidden = {r["id"] for r in NET["routes"]} | {e["id"] for e in NET["edges"]} | {n["id"] for n in NET["nodes"]} | {r["name"] for r in NET["routes"]}
    for name in ("3d/treasure.js", "treasure-ui.js", "pages/karte.js"):
        src = _src(name)
        for f in forbidden:
            assert f not in src, f"{name}: feste Kennung {f!r}"


def test_new_js_names_no_protected_terms():
    for name in ("3d/treasure.js", "treasure-ui.js", "treasure.css"):
        text = _src(name).lower()
        for w in ("monkey island", "guybrush", "lechuck", "scumm", "melee"):
            assert w not in text


# ------------------------------------------------------------------ Logik in Node
def _node_json(script: str):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run([NODE, "--input-type=module"], input=script, capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


HEAD = f"import * as T from '{(STATIC / '3d' / 'treasure.js').as_uri()}';\n"


def test_passage_tiers_and_styles():
    out = _node_json(HEAD + """
console.log(JSON.stringify({ tiers: [0, 1, 2, 3, 4, 9, 10, 99].map(T.passageTier),
  fog: T.edgeStyle(0), one: T.edgeStyle(1), many: T.edgeStyle(12),
  styles: T.edgeStyles(['a', 'b', 'c'], { a: { count: 2 }, b: { count: 0 } }) }));""")
    assert out["tiers"] == [0, 1, 2, 2, 3, 3, 4, 4]
    assert out["fog"]["fog"] is True and out["fog"]["dash"] and out["one"]["fog"] is False and out["one"]["dash"] is None
    assert out["fog"]["opacity"] < out["one"]["opacity"] < out["many"]["opacity"] and out["one"]["width"] < out["many"]["width"]
    assert [out["styles"][k]["tier"] for k in "abc"] == [2, 0, 0]


def test_text_helpers_and_grouping():
    out = _node_json(HEAD + """
const bs = [{ id: 'a', group: 'X', earned: true, name: 'A', description: 'd', date: '2026-11-03T08:00:00+00:00', count: 2 }, { id: 'b', group: 'Y', earned: false, name: 'B', description: 'e' }, { id: 'c', group: 'X', earned: false, name: 'C', description: 'f' }];
console.log(JSON.stringify({ pct: T.fmtPct(37.54), cov: T.coverageText({ coverage_pct: 12 }), date: T.dateDe('2026-11-03T08:00:00+00:00'),
  groups: T.groupBadges(bs, ['Y', 'X', 'Z']).map((g) => [g.group, g.badges.length, g.earned]), auto: T.groupBadges(bs).map((g) => g.group),
  n: T.earnedCount(bs), gold: [T.hasGolden(['x', 'goldene_truhe']), T.hasGolden([]), T.hasGolden(null)], title: [T.badgeTitle(bs[0]), T.badgeTitle(bs[1])] }));""")
    assert out["pct"] == "37,5 %" and out["cov"] == "12,0 % des Wegenetzes gelaufen" and out["date"] == "03.11.2026"
    assert out["groups"] == [["Y", 1, 0], ["X", 2, 1]] and out["auto"] == ["X", "Y"] and out["n"] == 1
    assert out["gold"] == [True, False, False]
    assert "03.11.2026, 2×" in out["title"][0] and out["title"][1] == "B – e"


def test_duck_spot_matches_the_server_and_watcher_fires_once():
    course = catalog.get_course("klaus_island")
    server = badges.duck_spot("klaus_island")
    out = _node_json(HEAD + f"""
const course = {json.dumps({"network": {"edges": [{"id": e["id"], "path": e["path"], "length_m": e["length_m"], "reverse_of": e.get("reverse_of")} for e in NET["edges"]]},
                             "scenery": {"objects": [o for o in course["scenery"]["objects"] if o["type"] == "duck"]}})};
const spot = T.duckSpot(course);
const w = T.createDuckWatcher(spot);
const snap = (edge, off, dist, state = 'running') => ({{ state, scene3d: {{ edge_id: edge, edge_offset_m: off, route_distance_m: dist }} }});
const r = [];
r.push(w.update(snap(spot.edge_id, spot.offset_m - 40, 100), 'k'));      // zu weit weg
r.push(w.update(snap('andere', spot.offset_m, 110), 'k'));              // andere Kante
r.push(w.update(snap(spot.edge_id, spot.offset_m - 14, 120), 'k'));     // im Radius: meldet
r.push(w.update(snap(spot.edge_id, spot.offset_m, 125), 'k'));          // nur einmal
r.push(w.update(snap(spot.edge_id, spot.offset_m, 5), 'k'));            // Distanz zurückgesetzt: neuer Lauf
r.push(w.update(snap(spot.edge_id, spot.offset_m, 6, 'paused'), 'k2')); // Pause: keine Meldung
const none = T.duckSpot({{ network: {{ edges: [] }}, scenery: {{ objects: [] }} }});
const late = T.createDuckWatcher(spot);
const reverse = T.createDuckWatcher(spot).update(snap(spot.edge_id + '~r', spot.length_m - spot.offset_m, 100), 'r');
console.log(JSON.stringify({{ spot, r, none, reverse, late: late.update(snap(spot.edge_id, spot.offset_m + 30, 500), 'z') }}));""")
    assert (out["spot"]["edge_id"], out["spot"]["offset_m"]) == server
    assert out["r"] == [False, False, True, False, True, False] and out["none"] is None and out["late"] is False
    assert out["reverse"] is True


# ------------------------------------------------------------------ C4: dauerhafte Abzeichen, Löschen, Start
def test_c4_delete_keeps_badges_and_updates_map(st):
    r1 = save(st, 1, COAST)
    r2 = save(st, 2, ["stadion_zufahrt", "stadion_runde", "stadion_zurueck"])
    before = badges.view(st, USER)
    assert "kueste_1" in state_of(st)["courses"]["klaus_island"]["edges"]
    got = {b["id"] for b in before["badges"] if b["earned"]}
    assert "kuestenrunde" in got
    st.delete(USER, r1)
    after = badges.view(st, USER)
    assert {b["id"] for b in after["badges"] if b["earned"]} >= got            # nichts verloren
    ed = state_of(st)["courses"]["klaus_island"]["edges"]
    assert "kueste_1" not in ed and "stadion_runde" in ed                      # Karte spiegelt die vorhandenen Läufe
    assert after["courses"]["klaus_island"]["coverage_pct"] < before["courses"]["klaus_island"]["coverage_pct"]
    kept = json.loads(badges.badges_path(st, USER).read_text(encoding="utf-8"))["badges"]
    assert kept["kuestenrunde"]["run_id"] == r1                                  # Lauf-ID nur zur Info
    st.delete(USER, r2)                                                          # letzter Lauf weg: Abzeichen bleiben
    assert {b["id"] for b in badges.view(st, USER)["badges"] if b["earned"]} >= got
    assert state_of(st)["courses"].get("klaus_island", {"edges": {}})["edges"] == {}


def test_c4_delete_never_fails_when_recompute_breaks(st, monkeypatch):
    rid = save(st, 1, COAST)
    monkeypatch.setattr(badges, "rebuild", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kaputt")))
    st.delete(USER, rid)
    assert not (st.dir / USER / rid).exists()


def test_c4_migration_of_old_treasure_file(st):
    save(st, 1, COAST)
    path = badges.treasure_path(st, USER)
    old = json.loads(path.read_text(encoding="utf-8"))
    old["badges"]["alt_abzeichen_ohne_regel"] = {"date": "2026-10-01", "run_id": "x", "count": 3, "last_run_id": "x"}
    path.write_text(json.dumps(old), encoding="utf-8")
    badges.badges_path(st, USER).unlink()                    # Zustand vor C4: nur treasure.json
    v = badges.view(st, USER)
    assert any(b["id"] == "kuestenrunde" and b["earned"] for b in v["badges"])
    perm = json.loads(badges.badges_path(st, USER).read_text(encoding="utf-8"))["badges"]
    assert perm["alt_abzeichen_ohne_regel"]["count"] == 3 and "kuestenrunde" in perm
    badges.rebuild(st, USER)                                  # Neuberechnung entfernt nichts
    assert "alt_abzeichen_ohne_regel" in json.loads(badges.badges_path(st, USER).read_text(encoding="utf-8"))["badges"]
    assert not list(badges.treasure_path(st, USER).parent.glob(".*.tmp"))


def test_c4_rebuild_is_additive_new_rule_adds_nothing_lost(st, monkeypatch):
    save(st, 1, COAST)
    perm = badges.badges_path(st, USER)
    data = json.loads(perm.read_text(encoding="utf-8"))
    del data["badges"]["dist_1k"]                              # „neue Regel“: heute verdient, damals nicht gespeichert
    data["badges"]["frueher_vergeben"] = {"date": "2026-09-01", "run_id": "weg", "count": 1, "last_run_id": "weg"}
    perm.write_text(json.dumps(data), encoding="utf-8")
    t = badges.treasure_path(st, USER)
    ts = json.loads(t.read_text(encoding="utf-8"))
    ts["badges"] = {}
    t.write_text(json.dumps(ts), encoding="utf-8")
    state = badges.rebuild(st, USER)
    assert "dist_1k" in state["badges"] and "frueher_vergeben" in state["badges"] and "kuestenrunde" in state["badges"]
    assert badges.rebuild(st, USER) == state


def test_c4_merge_badges_keeps_oldest_and_max_count():
    a = {"x": {"date": "1", "run_id": "a", "count": 2, "last_run_id": "a"}}
    b = {"x": {"date": "2", "run_id": "b", "count": 1, "last_run_id": "b"}, "y": {"date": "3", "run_id": "c", "count": 1, "last_run_id": "c"}}
    m = badges.merge_badges(a, b)
    assert m["x"]["run_id"] == "a" and m["x"]["count"] == 2 and "y" in m and set(badges.merge_badges(m, {})) == {"x", "y"}


def test_c4_api_rebuild_and_delete(client):
    st = _api_run(client)
    rid = save(st, 1, COAST)
    assert client.get(f"/api/users/{USER}/treasure").json()["courses"]["klaus_island"]["coverage_pct"] > 0
    assert client.delete(f"/api/history/{USER}/{rid}").status_code == 200
    v = client.get(f"/api/users/{USER}/treasure").json()
    assert v["courses"]["klaus_island"]["coverage_pct"] == 0 and any(b["id"] == "kuestenrunde" and b["earned"] for b in v["badges"])
    assert client.post(f"/api/users/{USER}/treasure/rebuild").status_code == 200
    assert any(b["id"] == "kuestenrunde" and b["earned"] for b in client.get(f"/api/users/{USER}/treasure").json()["badges"])


def test_c4_cli_rebuild_keeps_badges(tmp_path, capsys):
    from myrun_training import cli
    assert cli  # nur Import-Prüfung; Ablauf deckt test_cli_badges ab
    st = HistoryStore(tmp_path)
    save(st, 1, COAST)
    state = badges.rebuild(st, USER)
    assert "kuestenrunde" in state["badges"]


def test_c4_button_removed_from_map_page():
    karte = _src("pages/karte.js")
    assert "Neu berechnen" not in karte and "treasureRebuild" not in karte and "tRebuild" not in karte


def _profile():
    from myrun_training.users import UserProfile
    return UserProfile.from_dict({"id": USER, "name": "A", "ref_paces_s_per_km": {"10k": 360.0}})


def test_c4_startup_catchup_runs_in_background_and_waits_for_training(tmp_path):
    import asyncio
    import threading
    st = HistoryStore(tmp_path / "data")
    save(st, 1, COAST)
    badges.treasure_path(st, USER).unlink()
    badges.badges_path(st, USER).unlink(missing_ok=True)
    busy = {"v": True}
    from myrun_training.config import Config
    from myrun_training.web.state import AppState
    cfg = Config()
    cfg.paths.data_dir = str(tmp_path / "data")
    calls = []
    real = badges.rebuild

    async def scenario():
        state = AppState(cfg, sim=True)
        state.treasure_wait_s = 0.01
        state.engine_busy = lambda: busy["v"]
        state.users.save(_profile())
        def spy(h, u):
            calls.append((u, threading.current_thread() is not threading.main_thread()))
            return real(h, u)
        import myrun_training.badges as b
        b.rebuild = spy
        try:
            t = asyncio.get_running_loop().create_task(state._treasure_catchup())
            await asyncio.sleep(0.2)                       # Training aktiv: nichts passiert, Ereignisschleife frei
            assert not t.done() and calls == [] and not badges.treasure_path(st, USER).exists()
            busy["v"] = False                              # Lauf gespeichert
            await asyncio.wait_for(t, 10)
        finally:
            b.rebuild = real
    asyncio.run(scenario())
    assert calls == [(USER, True)]                         # im Thread
    assert any(b["id"] == "kuestenrunde" and b["earned"] for b in badges.view(st, USER)["badges"])


def test_c4_startup_catchup_errors_are_only_logged(tmp_path, monkeypatch):
    import asyncio
    from myrun_training.config import Config
    from myrun_training.web.state import AppState
    st = HistoryStore(tmp_path / "data")
    save(st, 1, COAST)
    cfg = Config()
    cfg.paths.data_dir = str(tmp_path / "data")
    monkeypatch.setattr(badges, "rebuild", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kaputt")))

    async def scenario():
        state = AppState(cfg, sim=True)
        state.users.save(_profile())
        await state._treasure_catchup()
    asyncio.run(scenario())


def test_reverse_edge_counts_once_and_partial_turn_does_not_count(monkeypatch):
    net = {"edges": [
        {"id": "weg", "from": "a", "to": "b", "length_m": 100},
        {"id": "weg~r", "reverse_of": "weg", "from": "b", "to": "a", "length_m": 100},
    ], "routes": []}
    monkeypatch.setattr(badges, "duck_spot", lambda _course: ("weg", 30.0))
    full = badges._part_facts("test", net, [("weg~r", 0, 100, 0)], 100)
    assert full["edge_counts"] == {"weg": 1}
    assert full["nodes"] == ["a"] and full["duck"]
    partial = badges._part_facts("test", net, [("weg~r", 0, 20, 50)], 20)
    assert partial["edge_counts"] == {} and partial["duck"]
    before = badges._part_facts("test", net, [("weg~r", 0, 10, 0)], 10)
    assert not before["duck"]


def test_reverse_passes_share_coverage_and_partial_turn_does_not_complete():
    length = EDGE["kueste_1"]["length_m"]
    def evaluate(entries, distance):
        summary = {"run_id": "r", "start": "2026-01-01", "outcome": "finished",
                   "totals": {"distance_m": distance, "elapsed_s": 100},
                   "course3d": {**C_FIXED, "route": {"edges": entries}}}
        return badges.evaluate_run(summary, [])

    both = evaluate([
        {"edge_id": "kueste_1", "start_m": 0, "length_m": length},
        {"edge_id": "kueste_1~r", "start_m": length, "length_m": length},
    ], 2 * length)
    assert both["edge_counts"] == {"kueste_1": 2}
    state = badges.empty_state()
    badges.apply_facts(state, both)
    assert badges.coverage(state, "klaus_island")["covered_m"] == pytest.approx(length, abs=0.1)
    partial = evaluate([
        {"edge_id": "kueste_1", "start_m": 0, "length_m": length / 2},
        {"edge_id": "kueste_1~r", "start_m": length / 2, "length_m": length / 2, "edge_offset_m": length / 2},
    ], length)
    assert partial["edge_counts"] == {}
    state = badges.empty_state()
    badges.apply_facts(state, partial)
    assert badges.coverage(state, "klaus_island")["covered_m"] == 0


def test_archipelago_split_reverse_pass_and_partial_turn():
    from myrun_training.courses import archipelago
    ext = catalog.get_course(archipelago.extended_id("klaus_island"))["network"]
    lengths = {e["id"]: e["length_m"] for e in ext["edges"]}
    a, b = "kueste_1b~r", "kueste_1c~r"
    seq = badges._unsplit("klaus_island", ext, NET, [(b, 0, lengths[b], 0), (a, lengths[b], lengths[a], 0)])
    result = badges._part_facts("klaus_island", NET, seq, lengths[a] + lengths[b])
    assert result["edge_counts"] == {"kueste_1b": 1}
    partial = badges._unsplit("klaus_island", ext, NET, [
        (b, 0, lengths[b] / 2, 0),
        ("kueste_1c", lengths[b] / 2, lengths[b] / 2, lengths[b] / 2),
    ])
    assert badges._part_facts("klaus_island", NET, partial, lengths[b])["edge_counts"] == {}
