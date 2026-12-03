# SPDX-License-Identifier: EUPL-1.2
"""H14: Schatzkarte, Abzeichen und goldene Truhe – reine Auswertung gespeicherter Läufe (keine Befehle ans Laufband).

Aus einem gespeicherten Lauf (summary.json und samples.csv, Kantenfolge `course3d.route` des Wegenetzes H11/H11c, Geist-Ergebnis
H12, Runden und Schritte) entstehen „Fakten“ (`evaluate_run`). Der Fortschritt je Nutzer liegt lokal in
`<data_dir>/treasure/<user>/treasure.json` (atomar geschrieben):

- `courses[<kurs>].edges[<kante>] = {count, first}`: Passagen je Kante des Wegenetzes (nur vollständig gelaufene Kanten)
- `badges[<id>] = {date, run_id, count, last_run_id}`: einmal je Nutzer erhalten (Datum und Lauf des ersten Mal); `count` zählt die
  Läufe, die die Bedingung erfüllen
- `bests[<kursschlüssel>]`: beste Durchschnittsgeschwindigkeit je Kurs (Schlüssel wie beim Geist, H12) für die goldene Truhe
- `applied`: bereits eingerechnete Läufe (das Einrechnen ist idempotent), `last_run_id`/`last_new`: letzter Lauf und seine Abzeichen

Neuberechnung aus allen Läufen: `rebuild` (CLI `badges rebuild --user`, `POST /api/users/{id}/treasure/rebuild`). Die Gummiente
bleibt geheim: ohne Fund erscheint sie weder in der Abzeichenliste noch in den API-Antworten; ihre Lage steht nur im Kurs.
Fehler beim Auswerten dürfen das Speichern eines Laufs nie verhindern (siehe `HistoryStore.save`)."""

from __future__ import annotations

import json
import logging
import math
import os
from functools import lru_cache
from pathlib import Path

from .courses import catalog
from .courses.course3d import Course3DError
from .courses.geomap import _legacy_edges, course_from_choice
from .courses.network import Network, RouteTracker, base_edge_id
from .errors import MyRunError

log = logging.getLogger(__name__)

TREASURE_NAME = "treasure.json"
BADGES_NAME = "badges.json"          # C4: dauerhafte Abzeichen, unabhängig von den Läufen
BADGES_FORMAT = "myrun_training.badges"
FORMAT = "myrun_training.treasure"
VERSION = 1

ISLAND_KINDS = ("island_fixed", "island_follow", "island_terrain")     # Kurse mit Wegenetz
EDGE_TOLERANCE_M = 2.0              # eine Kante gilt als gelaufen, wenn die Distanz ihr Ende (minus 2 m) erreicht hat
DUCK_RADIUS_M = 15.0                # Gummiente gefunden: Lauf kam bis auf 15 m an die Stelle heran
HALF_MARATHON_M = 21097.5
MIN_GOLD_DISTANCE_M = 500.0         # wie die Geist-Kandidaten (H12)
HARD_STEP_KMH = 0.5                 # schnelleres Intervall: Soll mindestens so viel höher als im Schritt davor (wie H13)
HELD_TOLERANCE_KMH = 0.3            # gehalten: Mittel >= Soll - 0,3 (wie H13)
MIN_EVAL_S = 10.0                   # kürzere Messzeit im Intervall wird nicht bewertet (wie H13)
MAX_DT_S = 5.0                      # größere Zeitsprünge zwischen Samples zählen nicht als Messzeit
MIN_DUEL_INTERVALS = 2              # „alle schnelleren Intervalle“: mindestens zwei bewertete
STADIUM_LAPS_BADGE = 10
SECRET_DUCK = "gummiente"
GOLDEN = "goldene_truhe"
FIRST_CROSSING = "erste_ueberfahrt"       # H16a
ALL_ISLANDS = "alle_inseln"
BRIDGE_CROSSING = "ueber_bruecke"         # Lagunen-Atoll: Brücke
OVER_LAGOON = "ueber_lagune"              # Lagunen-Atoll: beide Stegstücke über die Lagune in einem Lauf
LAGOON_DECKS = ("steg_nord", "steg_sued")
FOG_CROSSING = "durch_den_nebel"          # Nebelinsel: Nebelboot (eigenes Abzeichen)

GROUPS = ("Inselrunden", "Archipel", "Orte", "Distanz", "Geist und Duell", "Bestleistung", "Geheimnis")

# Statische Abzeichen: (id, Gruppe, Symbol, Name, Beschreibung)
_STATIC = (
    ("alle_routen", "Inselrunden", "kompass", "Routenmeister", "Jede Route der Insel einmal vollständig gelaufen."),
    ("alle_wege", "Inselrunden", "karte", "Alle Wege", "Jeden Weg des Wegenetzes mindestens einmal gelaufen (100 % der Karte)."),
    (FIRST_CROSSING, "Archipel", "faehre", "Erste Überfahrt", "Zum ersten Mal mit der Fähre (Speedboot) auf eine andere Insel gefahren."),
    (ALL_ISLANDS, "Archipel", "karte", "Alle Inseln betreten", "Jede Insel des Klaus-Archipels mindestens einmal betreten."),
    ("ort_gipfel", "Orte", "gipfel", "Gipfelstürmer", "Die Fächerpalmenhöhe, den Inselgipfel, erreicht."),
    ("ort_kap", "Orte", "leuchtturm", "Lichtwärter", "Das Kap der Windlaternen mit dem Leuchtturm erreicht."),
    ("ort_dorf", "Orte", "dorf", "Seildorf-Besucher", "Das Windseildorf erreicht."),
    ("ort_riff", "Orte", "riff", "Riffgänger", "Das Treibholzriff erreicht."),
    ("ort_stadion", "Orte", "tribuene", "Eingelaufen", "Das Stadion am Salzmuschelkai betreten."),
    ("ort_kraterrand", "Orte", "krater", "Kraterrand erreicht", "Den Kraterrand der Vulkaninsel über die Serpentinen erreicht."),
    ("ort_lavafeld", "Orte", "lava", "Lavafeld-Läufer", "Das Lavafeld Schwarzfurt auf der Vulkaninsel durchquert."),
    ("ort_seeschwalbenbank", "Orte", "sandbank", "Seeschwalben-Gast", "Die Seeschwalbenbank, eine Sandbank im Lagunen-Atoll, betreten."),
    ("ort_stelzenhain", "Orte", "pfahl", "Stelzenhain-Besucher", "Den Stelzenhain mit den Pfahlhütten mitten in der Lagune erreicht."),
    ("ort_delfinbucht", "Orte", "delfin", "Delfinfreund", "Die Delfinbucht im Lagunen-Atoll erreicht."),
    (OVER_LAGOON, "Orte", "steg", "Über die Lagune", "Den Stegpfad einmal ganz über die Lagune gelaufen: auf den Holzstegen von Ufer zu Ufer."),
    (BRIDGE_CROSSING, "Archipel", "bruecke", "Über die Brücke", "Zum ersten Mal über die Brücke zwischen Klaus Island und dem Lagunen-Atoll gelaufen."),
    ("ort_lichtung", "Orte", "gluehwuermchen", "Glühwürmchen-Freund", "Die Glühwürmchenlichtung im Nebelwald der Nebelinsel erreicht."),
    ("ort_mooskapelle", "Orte", "kapelle", "Kapellenpilger", "Die verlassene Mooskapelle auf der Waldkuppe der Nebelinsel erreicht."),
    ("ort_leuchtfeuer", "Orte", "feuer", "Feuerwächter", "Das Leuchtfeuer auf der Irrlichthöhe der Nebelinsel erreicht."),
    ("ort_geisterbucht", "Orte", "geisterschiff", "Geisterbucht-Gast", "Die Geisterbucht mit dem Geisterschiff auf der Nebelinsel erreicht."),
    (FOG_CROSSING, "Archipel", "nebelboot", "Durch den Nebel", "Zum ersten Mal mit dem Nebelboot zwischen Klaus Island und der Nebelinsel durch den Nebel gefahren."),
    ("stadion_10", "Orte", "tribuene", "Zehn Runden Stadion", "Zehn Stadionrunden in einem Lauf."),
    ("dist_1k", "Distanz", "strecke", "Erster Kilometer", "Einen Kilometer in einem Lauf geschafft."),
    ("dist_5k", "Distanz", "strecke", "Fünf Kilometer", "Fünf Kilometer in einem Lauf geschafft."),
    ("dist_10k", "Distanz", "strecke", "Zehn Kilometer", "Zehn Kilometer in einem Lauf geschafft."),
    ("dist_hm", "Distanz", "lorbeer", "Halbmarathon", "21,1 km in einem Lauf geschafft."),
    ("geist_geschlagen", "Geist und Duell", "geist", "Geist geschlagen",
     "Den besten oder letzten eigenen Lauf als Geist hinter dir gelassen."),
    ("geist_pace", "Geist und Duell", "geist", "Pace-Geist bezwungen", "Den Geist mit fester Pace im Ziel geschlagen."),
    ("duell_gehalten", "Geist und Duell", "duell", "Standhaft im Duell",
     "Alle schnelleren Intervalle eines Laufs gehalten (mindestens zwei, Mittel höchstens 0,3 km/h unter Soll)."),
    (GOLDEN, "Bestleistung", "truhe_gold", "Goldene Truhe",
     "Persönliche Bestleistung auf demselben Kurs (höchste Durchschnittsgeschwindigkeit, mindestens der zweite Lauf dort)."),
    (SECRET_DUCK, "Geheimnis", "ente", "Gummiente gefunden", "Die versteckte Gummiente am Wegrand entdeckt."),
)
SECRET_IDS = frozenset({SECRET_DUCK})

# Ortsknoten des Wegenetzes -> Abzeichen (die Knoten-IDs stammen aus courses/island_network.py)
PLACE_BADGES = {"n_gipfel": "ort_gipfel", "n_kap": "ort_kap", "n_dorf": "ort_dorf", "n_riff": "ort_riff", "n_stadion": "ort_stadion",
                "n_kraterrand": "ort_kraterrand", "n_lava": "ort_lavafeld",      # H16b: Vulkaninsel
                "n_sandbank": "ort_seeschwalbenbank", "n_pfahldorf": "ort_stelzenhain", "n_delfin": "ort_delfinbucht",      # Lagunen-Atoll
                "n_lichtung": "ort_lichtung", "n_kapelle": "ort_mooskapelle", "n_feuer": "ort_leuchtfeuer",
                "n_geisterbucht": "ort_geisterbucht"}      # Nebelinsel
# Namen der Routenabzeichen; unbekannte Routen heißen „<Routenname> gelaufen“
_ROUTE_NAMES = {
    "kuestenrunde": ("Strandläufer", "Die Küstenrunde einmal vollständig um die Insel gelaufen."),
    "dorfrunde": ("Dorfrunde", "Die Dorfrunde einmal vollständig gelaufen."),
    "leuchtturmschleife": ("Leuchtturmschleife", "Die Leuchtturmschleife einmal vollständig gelaufen."),
    "gipfelrunde": ("Gipfelrunde", "Die Gipfelrunde einmal vollständig gelaufen."),
    "wrackstrand": ("Wrackstrand-Runde", "Die Wrackstrand-Runde einmal vollständig gelaufen."),
    "grosse_inselrunde": ("Große Inselrunde", "Die Große Inselrunde mit allen Abzweigen einmal vollständig gelaufen."),
    "stadion": ("Noch eine Runde", "Die Stadionrunde einmal vollständig gelaufen."),
    # H16b: Vulkaninsel
    "aschenkueste": ("Aschenläufer", "Die Aschenküste (7 km) einmal vollständig um die Vulkaninsel gelaufen."),
    "lavafeldweg": ("Lavafeldweg", "Den Lavafeldweg einmal vollständig gelaufen."),
    "serpentinen": ("Serpentinen-Bezwinger", "Die Serpentinen zum Gipfel hinauf und auf der anderen Seite wieder hinunter gelaufen."),
    "kraterrunde": ("Kraterrunde", "Die Kraterrunde einmal ganz um den Krater gelaufen."),
    "grosse_vulkanrunde": ("Große Vulkanrunde", "Die Große Vulkanrunde mit Lavafeld und Krater einmal vollständig gelaufen."),
    # Lagunen-Atoll
    "ringrunde": ("Atollläufer", "Den Atollring (7 km) einmal vollständig um die Lagune gelaufen."),
    "stegpfad": ("Stegpfad-Läufer", "Den Stegpfad über die Lagune einmal vollständig gelaufen."),
    "sandbankschleife": ("Sandbank-Bummler", "Die Sandbankschleife über die Seeschwalbenbank einmal vollständig gelaufen."),
    "grosse_lagunenrunde": ("Große Lagunenrunde", "Die Große Lagunenrunde mit Sandbank und Stegpfad einmal vollständig gelaufen."),
    # Nebelinsel
    "nebelkueste": ("Nebelläufer", "Die Nebelküste (9 km) einmal vollständig um die Nebelinsel gelaufen."),
    "gluehwuermchenwald": ("Glühwürmchen-Wanderer", "Den Glühwürmchenwald mit Lichtung und Mooskapelle einmal vollständig gelaufen."),
    "leuchtfeuerschleife": ("Leuchtfeuer-Läufer", "Die Leuchtfeuer-Schleife hinauf zur Irrlichthöhe einmal vollständig gelaufen."),
    "grosse_nebelrunde": ("Große Nebelrunde", "Die Große Nebelrunde mit Glühwürmchenwald und Leuchtfeuer einmal vollständig gelaufen."),
}


class BadgeError(MyRunError):
    """Abzeichen konnten nicht ausgewertet werden."""


# ------------------------------------------------------------------ Kurse mit Wegenetz
def canonical_course_id(course_id: str) -> str:
    """„Weg folgt Band“ (`<id>_follow`) und der erweiterte Archipel-Kurs (`<id>_archipel`, H16a) haben dasselbe Wegenetz wie die feste
    Insel: eine gemeinsame Schatzkarte."""
    if isinstance(course_id, str) and course_id.endswith("_archipel"):
        course_id = course_id[:-len("_archipel")]
    return course_id[:-len("_follow")] if isinstance(course_id, str) and course_id.endswith("_follow") else course_id


@lru_cache(maxsize=1)
def network_courses() -> dict[str, dict]:
    """Kurse mit Wegenetz (nur lesen), je Schatzkarte ein Eintrag: {kurs-id: kurs}."""
    out: dict[str, dict] = {}
    for cid in catalog.course_ids():
        if canonical_course_id(cid) != cid:
            continue
        try:
            c = catalog.get_course(cid)
        except Course3DError:
            continue
        if (c.get("network") or {}).get("edges"):
            out[cid] = c
    return out


def route_badge_id(network: dict, route: dict) -> str:
    """ID des Routenabzeichens: die Küstenrunde von Klaus Island (= dessen Standardroute) heißt `kuestenrunde`; die Routen
    anderer Inseln (H16b) heißen `route_<id>`, auch ihre Küstenrunde."""
    if route["id"] == "kuestenrunde" and set(route["edges"]) == set(network.get("default_route") or ()):
        return "kuestenrunde"
    return f"route_{route['id']}"


def route_badges(courses: dict[str, dict] | None = None) -> list[dict]:
    out = []
    for course in (courses if courses is not None else network_courses()).values():
        net = course["network"]
        for r in net.get("routes") or []:
            bid = route_badge_id(net, r)
            name, desc = _ROUTE_NAMES.get(r["id"]) or (f"{r['name']} gelaufen", f"Die Route „{r['name']}“ einmal vollständig gelaufen.")
            out.append({"id": bid, "group": "Inselrunden", "icon": "lorbeer" if set(r["edges"]) == set(net.get("default_route") or ()) else "kompass",
                        "name": name, "description": desc, "route_id": r["id"]})
    return out


def badge_catalog() -> list[dict]:
    """Alle Abzeichen in Anzeigereihenfolge: Routenabzeichen (aus den Wegenetzen), dann die festen."""
    base = [{"id": b[0], "group": b[1], "icon": b[2], "name": b[3], "description": b[4]} for b in _STATIC]
    first, rest = [b for b in base if b["group"] == "Inselrunden"], [b for b in base if b["group"] != "Inselrunden"]
    rb = route_badges()
    rb.sort(key=lambda b: (b["id"] != "kuestenrunde",))
    return rb + first + rest


@lru_cache(maxsize=8)
def duck_spot(course_id: str) -> tuple[str, float] | None:
    """Lage der Gummiente als (Kante, Versatz in m): nächster Wegpunkt des Wegenetzes zum Objekt `duck`; None ohne Ente.
    Nur serverseitig; die Lage wird nie ausgegeben."""
    course = network_courses().get(course_id)
    if course is None:
        return None
    duck = next((o for o in (course.get("scenery") or {}).get("objects") or [] if o.get("type") == "duck"), None)
    if duck is None:
        return None
    px, py = float(duck["x"]), float(duck["y"])
    best: tuple[float, str, float] | None = None
    for e in course["network"]["edges"]:
        if e.get("reverse_of"):
            continue
        pts = e["path"]
        acc = 0.0
        for a, b in zip(pts, pts[1:]):
            seg = math.dist(a, b)
            if seg > 0:
                t = max(0.0, min(1.0, ((px - a[0]) * (b[0] - a[0]) + (py - a[1]) * (b[1] - a[1])) / (seg * seg)))
                d = math.hypot(px - (a[0] + (b[0] - a[0]) * t), py - (a[1] + (b[1] - a[1]) * t))
                if best is None or d < best[0]:
                    best = (d, e["id"], acc + t * seg)
            acc += seg
    return None if best is None else (best[1], round(best[2], 1))


# ------------------------------------------------------------------ Auswertung eines Laufs
def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _course_of(summary: dict) -> dict | None:
    choice = summary.get("course3d")
    if not isinstance(choice, dict) or choice.get("kind") not in ISLAND_KINDS:
        return None
    try:
        course = course_from_choice(choice, 0.0)
    except Exception:       # noqa: BLE001 - unbekannter Kurs: ohne Schatzkarte weiter
        return None
    return course if (course.get("network") or {}).get("edges") else None


def _route_edges(summary: dict, course: dict, d_end: float) -> list[tuple[str, float]]:
    """Gelaufene Kantenfolge (ID, Startdistanz), auch partiell betretene Kanten. Alte Läufe ohne gespeicherte Folge (vor H11)
    laufen die Standardroute; Folgen aus der Zeit vor der Weggabel Stadion werden über `_legacy_edges` normalisiert."""
    net = course["network"]
    known = {e["id"] for e in net["edges"]}
    choice = summary.get("course3d") or {}
    route = choice.get("route")
    if isinstance(route, dict) and route.get("edges"):
        stored = [(str(e["edge_id"]), float(e["start_m"])) for e in route["edges"] if isinstance(e, dict) and "edge_id" in e]
        stored = [s for s in stored if s[0] in known]
        if stored:
            return _legacy_edges(net, stored)
    route_id = choice.get("route_id") if choice.get("route_id") in {r["id"] for r in net.get("routes") or []} else None
    tracker = RouteTracker(Network(net), route_id)
    tracker.advance(d_end)
    return [(s.edge_id, s.start_m) for s in tracker.segments if s.start_m <= d_end]


def _contains_run(seq: list[str], part: list[str]) -> bool:
    n = len(part)
    return n > 0 and any(seq[i:i + n] == part for i in range(len(seq) - n + 1))


def duel_stats(summary: dict, samples: list[dict]) -> tuple[int, int]:
    """(bewertete schnellere Intervalle, davon gehaltene): Regel wie H13 (Soll mindestens 0,5 km/h über dem Schritt davor, Mittel
    der Ist-Geschwindigkeit nur im Zustand `running` mindestens Soll - 0,3 km/h, mindestens 10 s Messzeit)."""
    lim = summary.get("limits") or {}
    cap = _num(lim.get("max_speed_kmh"))
    targets: dict[int, float | None] = {}
    for s in summary.get("steps") or []:
        a, b = _num(s.get("speed_start_kmh")), _num(s.get("speed_end_kmh"))
        t = None if a is None else (a if b is None else (a + b) / 2)
        if t is not None and cap is not None:
            t = min(t, cap)
        targets[int(s.get("index") or 0)] = t
    sums: dict[int, list[float]] = {}
    prev = None
    for row in samples:
        if row.get("state") != "running":
            prev = None
            continue
        e, v, idx = _num(row.get("elapsed_s")), _num(row.get("speed_meas_kmh")), _num(row.get("step_index"))
        if e is None or idx is None:
            prev = None
            continue
        idx = int(idx)
        if prev is not None and prev[0] == idx and v is not None and 0 < e - prev[1] <= MAX_DT_S:
            acc = sums.setdefault(idx, [0.0, 0.0])
            acc[0] += v * (e - prev[1])
            acc[1] += e - prev[1]
        prev = (idx, e)
    hard = held = 0
    for idx, t in targets.items():
        before = targets.get(idx - 1)
        if t is None or before is None or t < before + HARD_STEP_KMH:
            continue
        acc = sums.get(idx)
        if not acc or acc[1] < MIN_EVAL_S:
            continue
        hard += 1
        if acc[0] / acc[1] >= t - HELD_TOLERANCE_KMH:
            held += 1
    return hard, held


def course_key_text(summary: dict) -> str | None:
    from .history import ghost_course_key
    key = ghost_course_key(summary.get("course3d"), (summary.get("workout") or {}).get("id"))
    return None if key is None else json.dumps(key, sort_keys=True, ensure_ascii=False)


def evaluate_run(summary: dict, samples: list[dict]) -> dict:
    """Fakten eines Laufs für die Abzeichen (reine Funktion von summary.json und samples.csv)."""
    totals = summary.get("totals") or {}
    run_samples = [r for r in samples if r.get("state") == "running"]
    dists = [d for d in (_num(r.get("distance_m")) for r in run_samples) if d is not None]
    d_end = _num(totals.get("distance_m"))
    if d_end is None:
        d_end = (max(dists) - min(dists)) if dists else 0.0
    elapsed = _num(totals.get("elapsed_s")) or 0.0
    finished = summary.get("outcome") == "finished"
    facts: dict = {"run_id": summary.get("run_id"), "start": summary.get("start"), "finished": finished,
                   "distance_m": d_end, "elapsed_s": elapsed,
                   "avg_kmh": (d_end / elapsed * 3.6) if elapsed > 0 else None, "key": course_key_text(summary),
                   "course_id": None, "edge_counts": {}, "nodes": [], "routes": [], "duck": False,
                   "ghost": None, "duel": duel_stats(summary, samples)}
    g = summary.get("ghost")
    if finished and isinstance(g, dict) and (_num(g.get("final_gap_m")) or 0.0) > 0:
        facts["ghost"] = "pace" if g.get("mode") == "pace" else "run"
    course = _course_of(summary)
    if course is None:
        return facts
    if isinstance(course.get("archipelago"), dict):
        return _evaluate_archipelago(summary, course, d_end, facts)
    net = course["network"]
    by_id = {e["id"]: e for e in net["edges"]}
    facts["course_id"] = canonical_course_id(course["id"])
    facts["islands"] = [facts["course_id"]]
    seq = _route_edges(summary, course, d_end)
    stored = {(str(e["edge_id"]), float(e["start_m"])): e for e in ((summary.get("course3d") or {}).get("route") or {}).get("edges", []) if isinstance(e, dict) and "edge_id" in e and "start_m" in e}
    entries = []
    for eid, start in seq:
        rec = stored.get((eid, start), {})
        entries.append((eid, start, float(rec.get("length_m", by_id[eid]["length_m"])), float(rec.get("edge_offset_m", 0))))
    facts.update(_part_facts(facts["course_id"], net, entries, d_end))
    return facts


def _part_facts(course_id: str, net: dict, seq: list[tuple[str, float, float]], d_end: float, routes_seq: list[list[str]] | None = None) -> dict:
    """Fakten einer Insel: Passagen je Kante (nur vollständige Kanten), erreichte Knoten, vollständig gelaufene Routen, Ente.
    `seq`: (Kante, Startdistanz, gelaufene Länge der Kante); `routes_seq`: zusammenhängende Besuche (Standard: eine Folge)."""
    by_id = {e["id"]: e for e in net["edges"]}
    out: dict = {"edge_counts": {}, "nodes": [], "routes": [], "duck": False}
    done: list[str] = []
    for entry in seq:
        edge_id, start, length = entry[:3]
        offset = entry[3] if len(entry) > 3 else 0.0
        if offset <= EDGE_TOLERANCE_M and length >= float(by_id[edge_id]["length_m"]) - EDGE_TOLERANCE_M and d_end >= start + length - EDGE_TOLERANCE_M:
            done.append(edge_id)
            base = base_edge_id(edge_id)
            out["edge_counts"][base] = out["edge_counts"].get(base, 0) + 1
    out["nodes"] = sorted({by_id[i]["to"] for i in done})
    visits = routes_seq if routes_seq is not None else [done]
    out["routes"] = [r["id"] for r in net.get("routes") or [] if any(_contains_run(v, list(r["edges"])) for v in visits)]
    spot = duck_spot(course_id)
    if spot is not None:
        for entry in seq:
            eid, start, length = entry[:3]
            offset = entry[3] if len(entry) > 3 else 0.0
            if base_edge_id(eid) != spot[0]:
                continue
            target = float(by_id[eid]["length_m"]) - spot[1] if eid != spot[0] else spot[1]
            travelled = min(length, max(0.0, d_end - start))
            if offset - DUCK_RADIUS_M <= target <= offset + travelled + DUCK_RADIUS_M:
                out["duck"] = True
                break
    return out


def _unsplit(island: str, ext_net: dict, base_net: dict, entries: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    """Erweiterte Kanten einer Insel (H16a) auf die Kanten des Basisnetzes zurückführen: Stege entfallen, die durch eine Fährkreuzung
    (oder Brückenkreuzung) geteilten Küstenkanten zählen erst, wenn beide Hälften gelaufen sind (auch nacheinander vor und nach einer
    Überfahrt). Eine Insel kann mehrere Kreuzungen haben (Klaus Island: Fähre und Atollbrücke)."""
    from .courses import archipelago
    stubs: set[str] = set()
    pair_of: dict[str, tuple[str, str]] = {}
    for site in archipelago.SITES[island]:
        stubs |= {k + site["suffix"] for k in ("steg_ab", "steg_an", "ueberfahrt_ab", "ueberfahrt_an")}
        pair_of[site["split_edge"]] = pair_of[site["second_id"]] = (site["split_edge"], site["second_id"])
    out: list[tuple[str, float, float] | None] = []
    pending: dict[tuple[str, str], dict[str, tuple[float, float]]] = {}
    slots: dict[tuple[str, str], int] = {}      # Platz der zuerst gelaufenen Hälfte (die Kante steht dort in der Folge)
    for entry in entries:
        edge_id, start, length = entry[:3]
        offset = entry[3] if len(entry) > 3 else 0.0
        base_id = base_edge_id(edge_id)
        reverse = edge_id != base_id
        if base_id in stubs:
            continue
        base_pair = pair_of.get(base_id)
        pair = tuple(x + ("~r" if reverse else "") for x in base_pair) if base_pair else None
        if pair is not None:
            first, second = pair
            pend = pending.setdefault(pair, {})
            if not pend:
                slots[pair] = len(out)
                out.append(None)
            if offset > EDGE_TOLERANCE_M or length < float(next(e for e in ext_net["edges"] if e["id"] == edge_id)["length_m"]) - EDGE_TOLERANCE_M:
                pend.clear()
                continue
            pend[edge_id] = (start, length)
            if first in pend and second in pend:
                end = max(s + ln for s, ln in pend.values())
                size = pend[first][1] + pend[second][1]
                out[slots[pair]] = (first, end - size, size)
                pend.clear()
            continue
        out.append((edge_id, start, length, offset))
    return [e for e in out if e is not None]


def _evaluate_archipelago(summary: dict, course: dict, d_end: float, facts: dict) -> dict:
    """Archipel-Lauf (H16a): Kanten je Insel zählen (Schatzkarte je Insel), Überfahrten und betretene Inseln."""
    from .courses import archipelago
    route = (summary.get("course3d") or {}).get("route") or {}
    stored = [e for e in route.get("edges") or [] if isinstance(e, dict) and "edge_id" in e]
    visits: list[tuple[str | None, list[tuple[str, float, float]]]] = []
    crossings = 0
    for e in stored:
        island, start, length = e.get("island"), float(e["start_m"]), float(e["length_m"])
        if island is None:       # Überfahrt: gilt als vollzogen, wenn die Distanz ihr Ende erreicht hat
            if d_end >= start + length - EDGE_TOLERANCE_M:
                crossings += 1
            visits.append((None, []))
            continue
        if not visits or visits[-1][0] != island:
            visits.append((island, []))
        seg_len = min(length, max(0.0, d_end - start)) if d_end < start + length else length
        visits[-1][1].append((str(e["edge_id"]), start, seg_len, float(e.get("edge_offset_m", 0))))
    facts["transfers"] = crossings
    facts["bridges"] = sum(1 for e in stored if e.get("island") is None and str(e.get("edge_id", "")).startswith("bruecke_")
                           and d_end >= float(e["start_m"]) + float(e["length_m"]) - EDGE_TOLERANCE_M)
    facts["lanterns"] = sum(1 for e in stored if e.get("island") is None and str(e.get("edge_id", "")).startswith("nebelboot_")
                            and d_end >= float(e["start_m"]) + float(e["length_m"]) - EDGE_TOLERANCE_M)
    facts["islands"] = []
    parts: dict[str, dict] = {}
    for island, entries in visits:
        if island is None or not entries:
            continue
        cid = island
        ext = catalog.get_course(archipelago.extended_id(catalog.ISLANDS[island]["scenery"]))
        base = catalog.get_course(catalog.ISLANDS[island]["scenery"])
        seq = _unsplit(island, ext["network"], base["network"], entries)
        if island not in facts["islands"]:
            facts["islands"].append(island)
        full = {x["id"]: float(x["length_m"]) for x in base["network"]["edges"]}
        part = _part_facts(cid, base["network"], seq, d_end,
                           routes_seq=[[entry[0] for entry in seq if (entry[3] if len(entry) > 3 else 0) <= EDGE_TOLERANCE_M and entry[2] >= full[entry[0]] - EDGE_TOLERANCE_M]])
        acc = parts.setdefault(cid, {"edge_counts": {}, "nodes": set(), "routes": set(), "duck": False})
        for k, n in part["edge_counts"].items():
            acc["edge_counts"][k] = acc["edge_counts"].get(k, 0) + n
        acc["nodes"] |= set(part["nodes"])
        acc["routes"] |= set(part["routes"])
        acc["duck"] = acc["duck"] or part["duck"]
    start_island = course["archipelago"]["island"]
    main = parts.pop(start_island, {"edge_counts": {}, "nodes": set(), "routes": set(), "duck": False})
    facts["course_id"] = start_island
    for key in ("edge_counts", "duck"):
        facts[key] = main[key]
    facts["nodes"], facts["routes"] = sorted(main["nodes"]), sorted(main["routes"])
    facts["others"] = [{"course_id": cid, "edge_counts": p["edge_counts"], "nodes": sorted(p["nodes"]), "routes": sorted(p["routes"]),
                        "duck": p["duck"]} for cid, p in parts.items()]
    if start_island not in facts["islands"]:
        facts["islands"].insert(0, start_island)
    return facts


# ------------------------------------------------------------------ Fortschritt je Nutzer
def empty_state() -> dict:
    return {"format": FORMAT, "version": VERSION, "courses": {}, "badges": {}, "bests": {}, "applied": [],
            "last_run_id": None, "last_new": []}


def coverage(state: dict, course_id: str) -> dict:
    course = network_courses().get(course_id)
    edges = ((state.get("courses") or {}).get(course_id) or {}).get("edges") or {}
    if course is None:
        return {"coverage_pct": 0.0, "length_m": 0.0, "covered_m": 0.0}
    physical = [e for e in course["network"]["edges"] if not e.get("reverse_of")]
    total = sum(float(e["length_m"]) for e in physical)
    covered = sum(float(e["length_m"]) for e in physical if (edges.get(e["id"]) or {}).get("count", 0) > 0)
    return {"coverage_pct": round(covered / total * 100.0, 1) if total else 0.0, "length_m": round(total, 1),
            "covered_m": round(covered, 1)}


def apply_facts(state: dict, facts: dict) -> list[str]:
    """Rechnet einen Lauf in den Fortschritt ein (idempotent je Lauf-ID). Liefert die in diesem Lauf erhaltenen Abzeichen
    (neue und – nur bei der goldenen Truhe – wiederholte), in Katalogreihenfolge."""
    run_id = facts.get("run_id")
    if not run_id or run_id in state["applied"]:
        return []
    state["applied"].append(run_id)
    when = facts.get("start") or ""
    earned: list[str] = []
    badges = state["badges"]

    def award(bid: str, always_report: bool = False) -> None:
        rec = badges.get(bid)
        if rec is None:
            badges[bid] = {"date": when, "run_id": run_id, "count": 1, "last_run_id": run_id}
            earned.append(bid)
        else:
            rec["count"] = int(rec.get("count", 0)) + 1
            rec["last_run_id"] = run_id
            if always_report:
                earned.append(bid)

    for part in [facts, *(facts.get("others") or [])]:
        cid = part.get("course_id")
        if not cid:
            continue
        c = state["courses"].setdefault(cid, {"edges": {}, "nodes": {}})
        course = network_courses().get(cid)
        net = course["network"] if course else {"routes": [], "edges": []}
        if "nodes" not in c:  # Altdaten aus den bis dahin bekannten Hinrichtungen übernehmen.
            c["nodes"] = {}
            for edge in net["edges"]:
                rec = c["edges"].get(edge["id"])
                if not edge.get("reverse_of") and rec and rec.get("count", 0) > 0:
                    node, date = edge["to"], rec["first"]
                    if node not in c["nodes"] or date < c["nodes"][node]:
                        c["nodes"][node] = date
        for edge_id, n in part["edge_counts"].items():
            rec = c["edges"].get(edge_id)
            if rec is None:
                c["edges"][edge_id] = {"count": n, "first": when}
            else:
                rec["count"] += n
        for r in net.get("routes") or []:
            if r["id"] in part["routes"]:
                award(route_badge_id(net, r))
        if net["routes"] and all(route_badge_id(net, r) in badges for r in net["routes"]):
            if "alle_routen" not in badges:
                award("alle_routen")
        for node in part["nodes"]:
            if "nodes" in c:
                c["nodes"].setdefault(node, when)
            if node in PLACE_BADGES:
                award(PLACE_BADGES[node])
        if cid == "lagunen_atoll" and all(part["edge_counts"].get(e, 0) >= 1 for e in LAGOON_DECKS):
            award(OVER_LAGOON)
        loop = ((course or {}).get("scenery") or {}).get("stadium", {}).get("loop_edge")
        if loop and part["edge_counts"].get(loop, 0) >= STADIUM_LAPS_BADGE:
            award("stadion_10")
        if course and coverage(state, cid)["coverage_pct"] >= 100.0 and "alle_wege" not in badges:
            award("alle_wege")
        if part.get("duck"):
            award(SECRET_DUCK)
    visited = state.setdefault("visited", [])            # H16a: betretene Inseln (Start oder Überfahrt)
    for island in facts.get("islands") or []:
        if island not in visited:
            visited.append(island)
    if (facts.get("transfers") or 0) >= 1:
        award(FIRST_CROSSING)
    if (facts.get("bridges") or 0) >= 1:
        award(BRIDGE_CROSSING)
    if (facts.get("lanterns") or 0) >= 1:
        award(FOG_CROSSING)
    from .courses import archipelago
    if set(archipelago.ISLANDS) <= set(visited):
        award(ALL_ISLANDS) if ALL_ISLANDS not in badges else None
    d = facts.get("distance_m") or 0.0
    for bid, limit in (("dist_1k", 1000.0), ("dist_5k", 5000.0), ("dist_10k", 10000.0), ("dist_hm", HALF_MARATHON_M)):
        if d >= limit:
            award(bid)
    if facts.get("ghost") == "pace":
        award("geist_pace")
    elif facts.get("ghost") == "run":
        award("geist_geschlagen")
    hard, held = facts.get("duel") or (0, 0)
    if facts.get("finished") and hard >= MIN_DUEL_INTERVALS and held == hard:
        award("duell_gehalten")
    key, avg = facts.get("key"), facts.get("avg_kmh")
    if facts.get("finished") and key and avg is not None and d >= MIN_GOLD_DISTANCE_M:
        best = state["bests"].get(key)
        if best is None:
            state["bests"][key] = {"avg_speed_kmh": round(avg, 3), "run_id": run_id, "runs": 1}
        else:
            best["runs"] += 1
            if round(avg, 3) > float(best["avg_speed_kmh"]):
                best.update(avg_speed_kmh=round(avg, 3), run_id=run_id)
                award(GOLDEN, always_report=True)
    order = {b["id"]: i for i, b in enumerate(badge_catalog())}
    earned.sort(key=lambda b: order.get(b, 999))
    state["last_run_id"], state["last_new"] = run_id, earned
    return earned


# ------------------------------------------------------------------ Ablage und Ablauf
def treasure_path(history, user_id: str, sport: str = "run") -> Path:
    history._user_dir(user_id)       # prüft die Nutzer-ID
    return history.dir.parent / "treasure" / user_id / ("treasure_bike.json" if sport == "bike" else TREASURE_NAME)


def badges_path(history, user_id: str, sport: str = "run") -> Path:
    return treasure_path(history, user_id, sport).with_name("badges_bike.json" if sport == "bike" else BADGES_NAME)


def _read_json(path: Path) -> dict | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _write_json(path: Path, data: dict) -> None:
    """Atomar schreiben (temporäre Datei, dann ersetzen)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def merge_badges(stored: dict, new: dict) -> dict:
    """C4: vereinigt Abzeichen additiv. Nie entfernen; bei beiden Seiten bleiben Datum und Lauf-ID des ältesten Eintrags
    (`stored`), der Zähler ist der größere."""
    out = {k: dict(v) for k, v in (stored or {}).items() if isinstance(v, dict)}
    for bid, rec in (new or {}).items():
        if not isinstance(rec, dict):
            continue
        cur = out.get(bid)
        if cur is None:
            out[bid] = dict(rec)
        elif int(rec.get("count", 0)) > int(cur.get("count", 0)):
            cur["count"] = int(rec["count"])
            if rec.get("last_run_id"):
                cur["last_run_id"] = rec["last_run_id"]
    return out


def stored_badges(history, user_id: str, sport: str = "run") -> dict:
    """Alle dauerhaft gespeicherten Abzeichen: badges.json, zusammen mit den Abzeichen einer vorhandenen treasure.json
    (Übernahme älterer Dateien, auch bei anderer Version)."""
    perm = (_read_json(badges_path(history, user_id, sport)) or {}).get("badges")
    old = (_read_json(treasure_path(history, user_id, sport)) or {}).get("badges")
    return merge_badges(perm if isinstance(perm, dict) else {}, old if isinstance(old, dict) else {})


def _persist_badges(history, user_id: str, badges: dict, sport: str = "run") -> dict:
    """Vereinigt `badges` mit der dauerhaften Ablage, schreibt badges.json (nur bei Änderung) und liefert das Ergebnis."""
    merged = merge_badges(stored_badges(history, user_id, sport), badges)
    cur = (_read_json(badges_path(history, user_id, sport)) or {}).get("badges")
    if cur != merged:
        _write_json(badges_path(history, user_id, sport), {"format": BADGES_FORMAT, "version": 1, "badges": merged})
    return merged


def load_state(history, user_id: str, sport: str = "run") -> dict | None:
    """Gespeicherter Fortschritt oder None (fehlt, unlesbar, andere Version). Die Abzeichen kommen aus der dauerhaften
    Ablage (C4); ältere treasure.json-Dateien werden dabei übernommen."""
    st = _read_json(treasure_path(history, user_id, sport))
    ok = st is not None and st.get("format") == FORMAT and st.get("version") == VERSION and all(
        k in st for k in ("courses", "badges", "bests", "applied"))
    if not ok:
        return None
    try:
        with history._treasure_lock:
            st["badges"] = _persist_badges(history, user_id, st["badges"], sport)
    except OSError as e:
        log.warning("badges.json für %s nicht geschrieben: %s", user_id, e)
        st["badges"] = stored_badges(history, user_id, sport)
    return st


def save_state(history, user_id: str, state: dict, sport: str = "run") -> None:
    """Schreibt zuerst die dauerhaften Abzeichen (nie weniger als vorher), dann treasure.json (Wege-Karte)."""
    state["badges"] = _persist_badges(history, user_id, state["badges"], sport)
    _write_json(treasure_path(history, user_id, sport), state)


def _run_ids(history, user_id: str) -> list[str]:
    from .history import RUN_ID_RE
    udir = history._user_dir(user_id)
    if not udir.is_dir():
        return []
    return sorted(d.name for d in udir.iterdir() if d.is_dir() and RUN_ID_RE.match(d.name))


def _facts_of(history, user_id: str, run_id: str) -> dict:
    s = history.get(user_id, run_id, include_samples=True)
    samples = s.pop("samples", [])
    s["run_id"] = run_id
    return evaluate_run(s, samples)


def _store_earned(history, user_id: str, run_id: str, earned: list[str]) -> None:
    history.update_summary(user_id, run_id, {"badges_earned": earned})


def rebuild(history, user_id: str, sport: str = "run") -> dict:
    """Neuberechnung aus allen gespeicherten Läufen (chronologisch, idempotent). Die Wege-Karte spiegelt genau die vorhandenen
    Läufe; Abzeichen werden nur hinzugefügt, nie entfernt (C4). Schreibt treasure.json, badges.json und `badges_earned`
    in jede summary.json (nur bei Änderung). Unlesbare Läufe werden übersprungen."""
    with history._treasure_lock:
        kept = stored_badges(history, user_id, sport)
        state = empty_state()
        for run_id in _run_ids(history, user_id):
            try:
                if (history.get(user_id, run_id).get("sport") or "run") != sport:
                    continue
                facts = _facts_of(history, user_id, run_id)
                earned = apply_facts(state, facts)
                if (history.get(user_id, run_id).get("badges_earned")) != earned:
                    _store_earned(history, user_id, run_id, earned)
            except Exception as e:      # noqa: BLE001 - ein defekter Lauf darf die Neuberechnung nicht stoppen
                log.warning("Lauf %s/%s bei den Abzeichen übersprungen: %s", user_id, run_id, e)
        state["badges"] = merge_badges(kept, state["badges"])
        save_state(history, user_id, state, sport)
        return state


def award_run(history, user_id: str, run_id: str) -> list[str]:
    """Rechnet den eben gespeicherten Lauf ein, schreibt treasure.json und `badges_earned` in summary.json. Fehlt der
    Fortschritt (erstes Mal, ältere Läufe vorhanden) oder ist der Lauf nicht der neueste, wird neu berechnet."""
    sport = history.get(user_id, run_id).get("sport") or "run"
    with history._treasure_lock:
        state = load_state(history, user_id, sport)
        if state is None or (state.get("last_run_id") or "") > run_id:
            state = None
    if state is None:
        return rebuild(history, user_id, sport)["last_new"]
    with history._treasure_lock:
        facts = _facts_of(history, user_id, run_id)
        earned = apply_facts(state, facts)
        save_state(history, user_id, state, sport)
    _store_earned(history, user_id, run_id, earned)
    return earned


# ------------------------------------------------------------------ Ansicht für die API
def view(history, user_id: str, sport: str = "run") -> dict:
    """Antwort von GET /api/users/{id}/treasure. Fehlt der Fortschritt, aber Läufe sind da (Nutzer vor H14), wird er einmal
    berechnet."""
    state = load_state(history, user_id, sport)
    if state is None:
        if _run_ids(history, user_id):
            state = rebuild(history, user_id, sport)
        else:
            state = empty_state()
            state["badges"] = stored_badges(history, user_id, sport)       # C4: Abzeichen bleiben auch ohne Läufe
    earned = state["badges"]
    items = []
    for b in badge_catalog():
        rec = earned.get(b["id"])
        if rec is None and b["id"] in SECRET_IDS:
            continue                    # die Gummiente bleibt geheim, bis sie gefunden wurde
        items.append({**{k: v for k, v in b.items() if k != "route_id"}, "earned": rec is not None,
                      "date": rec["date"] if rec else None, "run_id": rec["run_id"] if rec else None,
                      "count": rec["count"] if rec else 0})
    by_id = {b["id"]: b for b in items}
    courses = {}
    for cid, course in network_courses().items():
        net = course["network"]
        edges = ((state["courses"].get(cid) or {}).get("edges")) or {}
        coast = {n for e in net["edges"] if e["id"] in set(net.get("default_route") or ()) for n in (e["from"], e["to"])}
        saved = state["courses"].get(cid) or {}
        reached: dict[str, str] = dict(saved.get("nodes") or {})
        if "nodes" not in saved:  # Alte Schatzkarten speichern nur Kanten.
            for e in net["edges"]:
                if e.get("reverse_of"):
                    continue
                rec = edges.get(e["id"])
                if rec and rec.get("count", 0) > 0 and (e["to"] not in reached or rec["first"] < reached[e["to"]]):
                    reached[e["to"]] = rec["first"]
        touched = {end for e in net["edges"] for end in (e["from"], e["to"])}      # H16b: Anleger ohne Kanten ist (noch) kein Ort
        places = [{"node_id": n["id"], "name": n["name"], "x": n["x"], "y": n["y"], "reached": n["id"] in reached,
                   "first": reached.get(n["id"])} for n in net["nodes"] if n["id"] not in coast and n["id"] in touched]
        courses[cid] = {"name": course["name"], "edges": {k: dict(v) for k, v in edges.items()}, "places": places,
                        **coverage(state, cid)}
    aliases = {cid: canonical_course_id(cid) for cid in catalog.course_ids() if canonical_course_id(cid) in courses and cid != canonical_course_id(cid)}
    return {"user_id": user_id, "courses": courses, "aliases": aliases, "badges": items,
            "new_badges_of_last_run": [by_id[b] for b in state["last_new"] if b in by_id], "last_run_id": state["last_run_id"],
            "duck_found": SECRET_DUCK in earned, "groups": [g for g in GROUPS if any(b["group"] == g for b in items)]}


__all__ = ["BadgeError", "award_run", "rebuild", "merge_badges", "stored_badges", "view", "evaluate_run", "apply_facts", "empty_state", "badge_catalog", "duck_spot"]
