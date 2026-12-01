# SPDX-License-Identifier: EUPL-1.2
"""Nebelinsel als 3D-Kurs: Küstenweg von 9 km durch Nacht und Nebel, Glühwürmchenwald, Leuchtfeuer, Geisterbucht, eigenes Wegenetz.

Vorbild sind `volcano_island.py` (Vulkaninsel) und `lagoon_island.py` (Lagunen-Atoll): feste, deterministische Erzeugung (`SEED`),
geschlossener Küstenweg als Pfad, Höhenprofil (sanft wellig, ruhige lange Läufe), Wegenetz in `network`, Kulisse in `scenery`.
Eigene Ortsnamen und Wahrzeichen (Mooskapelle, Leuchtfeuer auf der Irrlichthöhe, Geisterschiff in der Geisterbucht, Bar „Zum
Laufenden Fass“ am Laternenkai, Gummiente neu versteckt, km-Truhen). Zwei Modi wie bei Klaus Island: `island_fixed` (feste Höhen aus
den Kantenprofilen) und `island_follow` (gleicher Weg und gleiches Wegenetz, die Höhe folgt der Bandsteigung). Die Steigung „aus
dem Gelände“ nutzt die Kantenprofile über den bestehenden Engine-Pfad.

Anbindung: Nebelboot (Stil `lantern`) vom Laternenkai zur Südküste von Klaus Island, siehe `archipelago.py`.
Lage: GPS-Ursprung aus `courses/islands/nebelinsel.json` (Meer südlich von Klaus Island, geprüft mit
`tools/check_course_location.py --island nebelinsel`)."""

from __future__ import annotations

import math
import random

from .course3d import FORMAT, VERSION, Course3DError, validate_course3d
from .island3d import _Frame, _land, _object, _round
from .nebel_model import BASE_H, HILL_H, KNOLL_H, LENGTH_M, RELIEF_M, Hill, load_base
from .nebel_network import DEFAULT_ROUTE_ID, PIER_AT_M, PIER_LENGTH_M, build_network, hill_centers
from .volcano_island import _Grid, _inside

ISLAND_ID = "nebelinsel"
MODES = ("island_fixed", "island_follow")
SEED = 1205
BAR_LABEL = "Zum Laufenden Fass"
_PROFILE_STEP_M = 20.0
_TREASURE_OFFSET_M = 3.5
_DUCK_DIST_M = 7860.0               # fest, unauffällig zum Wasser hin zwischen Feuerpfad-Ausgang und Hafen
_GHOST_DIST_M = 4700.0              # Geisterschiff vor der Geisterbucht
_GHOST_OFFSET_M = 150.0             # so weit draußen auf dem Wasser
LAMP_EVERY_M = 64.0                 # Wegleuchten alle 64 m an allen Wegen (Darstellung)


def _coast_profile(seed: int) -> list[list[float]]:
    """Höhenprofil der Küstenrunde: sanfte, lange Wellen (insgesamt etwa 6 m Unterschied, höchstens ca. 1 % Steigung, geschlossen);
    am Hafen (Start) bleibt der Weg auf Grundhöhe, damit Steg und Anleger niedrig über dem Wasser liegen."""
    rng = random.Random(seed)
    phases = tuple(rng.uniform(0, 2 * math.pi) for _ in range(3))
    count = round(LENGTH_M / _PROFILE_STEP_M)

    def waves(d: float) -> float:
        t = 2 * math.pi * d / LENGTH_M
        return 1.7 * math.sin(2 * t + phases[0]) + 0.9 * math.sin(5 * t + phases[1]) + 0.45 * math.sin(11 * t + phases[2])

    raw = [waves(i * _PROFILE_STEP_M) for i in range(count)]
    low = min(raw)
    heights = []
    for i, w in enumerate(raw):
        d = i * _PROFILE_STEP_M
        near = min(d, LENGTH_M - d)
        t = min(1.0, near / 420.0)
        heights.append(BASE_H + (w - low) * (t * t * (3 - 2 * t)))
    profile = [[i * _PROFILE_STEP_M, round(h, 3)] for i, h in enumerate(heights)]
    profile.append([LENGTH_M, profile[0][1]])
    return profile


def _scatter(rng: random.Random, kind: str, count: int, scale: tuple[float, float], grid: _Grid, land: list[list[float]],
             box: tuple[float, float, float, float], min_road_m: float, weight=None,
             avoid: list[tuple[float, float, float]] = ()) -> list[dict]:
    """Streut `count` Objekte über das Land (Rechteck `box` = x0, x1, y0, y1), Mindestabstand zu allen Wegen, ausgesparte Kreise
    `avoid` (x, y, r); `weight(x, y)` begrenzt die Annahme (0 … 1)."""
    items: list[dict] = []
    tries = 0
    while len(items) < count and tries < count * 400:
        tries += 1
        x, y = rng.uniform(box[0], box[1]), rng.uniform(box[2], box[3])
        rot = rng.uniform(0, 2 * math.pi)
        size = round(rng.uniform(*scale), 2)
        if weight is not None and rng.random() > weight(x, y):
            continue
        if not _inside(land, x, y) or grid.distance(x, y, min_road_m) < min_road_m:
            continue
        if any(math.hypot(x - ax, y - ay) < ar for ax, ay, ar in avoid):
            continue
        items.append(_object(kind, x, y, rot, size))
    return items


def _roadside(rng: random.Random, kind: str, count: int, scale: tuple[float, float], grid: _Grid, edges: list[dict],
              land: list[list[float]], lateral: tuple[float, float] = (4.8, 20.0), only: tuple[str, ...] = (),
              avoid: list[tuple[float, float, float]] = ()) -> list[dict]:
    """Objekte am Wegrand (beidseitig, in `lateral` Metern Abstand zur Mitte), nur auf Land und nicht zu nah an anderen Wegen."""
    pool = [(e, i) for e in edges if (not only or e["id"] in only) for i in range(1, len(e["path"]) - 1)]
    items: list[dict] = []
    tries = 0
    while len(items) < count and tries < count * 200:
        tries += 1
        e, i = pool[rng.randrange(len(pool))]
        (ax, ay), (bx, by) = e["path"][i - 1], e["path"][i + 1]
        n = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / n, (bx - ax) / n
        side = rng.choice((-1.0, 1.0)) * rng.uniform(*lateral)
        x, y = e["path"][i][0] + nx * side, e["path"][i][1] + ny * side
        if not _inside(land, x, y) or grid.distance(x, y, 4.6) < 4.6:
            continue
        if any(math.hypot(x - cx, y - cy) < cr for cx, cy, cr in avoid):
            continue
        items.append(_object(kind, x, y, rng.uniform(0, 2 * math.pi), round(rng.uniform(*scale), 2)))
    return items


def nebel_island_course3d(mode: str = "island_fixed") -> dict:
    """Liefert die Nebelinsel als gültigen `course3d` (9 km Küstenweg, geschlossen).

    `island_fixed`: feste Höhen (Kantenprofile des Wegenetzes `network`). `island_follow`: gleicher Weg und gleiches Wegenetz, die
    Höhe folgt live der Bandsteigung (Profil leer). Die Ausgabe ist deterministisch (fester Seed)."""
    if mode not in MODES:
        raise Course3DError(f"mode: erlaubt sind {', '.join(MODES)}")
    origin, _center, path, nebel = load_base()
    frame = _Frame(path, LENGTH_M)
    rng = random.Random(SEED)
    profile = _coast_profile(SEED)
    network, extras = build_network(list(path), profile, frame)
    land = _land(frame)
    edges = network["edges"]
    grid = _Grid([e["path"] for e in edges])
    dx, dy = extras["dock"]
    centers = hill_centers(frame)
    nodes = {n["id"]: n for n in network["nodes"]}
    xs, ys = [p[0] for p in land], [p[1] for p in land]
    box = (min(xs), max(xs), min(ys), max(ys))

    # ---- Wahrzeichen und feste Kulisse
    objects: list[dict] = []
    x, y = frame.offset(PIER_AT_M, -6.0)
    objects.append(_object("pier", x, y, frame.heading(PIER_AT_M) + math.pi, 1.0, label="Hafensteg"))
    bx, by = frame.offset(45.0, 12.0)
    objects.append(_object("bar", bx, by, frame.heading(45.0) + math.pi, 1.0, label=BAR_LABEL))
    x, y = frame.offset(_DUCK_DIST_M, -3.5)
    objects.append(_object("duck", x, y, 0.8, 0.6, label="Gummiente"))
    for km in range(1, 9):
        x, y = frame.offset(km * 1000.0, _TREASURE_OFFSET_M)
        objects.append(_object("chest", x, y, frame.heading(km * 1000.0) + math.pi, 1.0, label=f"{km} km"))
    # Mooskapelle: verlassen, auf der Kuppe im Wald, wenige Meter neben dem Pfad (Front zum Pfad)
    kx, ky = nodes["n_kapelle"]["x"], nodes["n_kapelle"]["y"]
    kpath = next(e for e in edges if e["id"] == "wald_c")["path"]
    cx_, cy_ = kpath[min(3, len(kpath) - 1)]
    tx_, ty_ = cx_ - kx, cy_ - ky
    tn = math.hypot(tx_, ty_) or 1.0
    ox, oy = -ty_ / tn, tx_ / tn                      # links des Pfads
    chx, chy = kx + ox * 16.0, ky + oy * 16.0
    objects.append(_object("chapel", chx, chy, math.atan2(kx - chx, -(ky - chy)), 1.0, label="Mooskapelle"))
    # Leuchtfeuer auf der Irrlichthöhe: Ruine mit Feuerkorb, wenige Meter neben dem Pfad
    fx, fy = nodes["n_feuer"]["x"], nodes["n_feuer"]["y"]
    fpath = next(e for e in edges if e["id"] == "feuer_b")["path"]
    ex_, ey_ = fpath[min(3, len(fpath) - 1)]
    ux, uy = ex_ - fx, ey_ - fy
    un = math.hypot(ux, uy) or 1.0
    px_, py_ = -uy / un, ux / un
    lhx, lhy = fx + px_ * 17.0, fy + py_ * 17.0
    objects.append(_object("beacon", lhx, lhy, math.atan2(fx - lhx, -(fy - lhy)), 1.0, label="Leuchtfeuer"))
    # Geisterschiff in der Geisterbucht (auf dem Wasser, Bug zur Küste)
    gx, gy = frame.offset(_GHOST_DIST_M, -_GHOST_OFFSET_M)
    objects.append(_object("ghost_ship", gx, gy, 0.6, 1.0, label="Geisterschiff"))
    avoid = [(bx, by, 16.0), (dx, dy, 8.0), (chx, chy, 24.0), (lhx, lhy, 26.0), (kx, ky, 10.0), (fx, fy, 10.0)]

    # Wald: dichter um den Waldpfad (Nebelwald) und die Kuppen, dünn sonst; Nadelbäume, helle Birken, Farne, Felsen
    wald = [p for e in edges if e["id"].startswith("wald") for p in e["path"]][::3]

    def forest(x: float, y: float) -> float:
        d = min(math.hypot(x - px, y - py) for px, py in wald)
        return 0.22 + 0.78 * max(0.0, 1.0 - d / 260.0)

    objects += _scatter(rng, "fir", 640, (0.85, 1.5), grid, land, box, 5.0, weight=forest, avoid=avoid)
    objects += _scatter(rng, "birch", 240, (0.9, 1.4), grid, land, box, 5.0, weight=forest, avoid=avoid)
    objects += _scatter(rng, "fern", 360, (0.7, 1.4), grid, land, box, 4.2, weight=lambda x, y: 0.4 + 0.6 * forest(x, y), avoid=avoid)
    objects += _scatter(rng, "rock", 90, (0.6, 2.0), grid, land, box, 4.5, weight=lambda x, y: 0.4, avoid=avoid)
    objects += _roadside(rng, "fir", 520, (0.85, 1.4), grid, edges, land, (5.4, 22.0), avoid=avoid)
    objects += _roadside(rng, "birch", 160, (0.9, 1.3), grid, edges, land, (5.0, 16.0), only=tuple(e["id"] for e in edges if e["id"].startswith(("wald", "feuer"))), avoid=avoid)
    objects += _roadside(rng, "fern", 320, (0.7, 1.3), grid, edges, land, (4.4, 14.0), avoid=avoid)
    objects += _roadside(rng, "rock", 110, (0.5, 1.8), grid, edges, land, (4.8, 18.0), avoid=avoid)
    # Küstenschilf und Treibholz am Strand (seewärts des Wegs)
    objects += _roadside(rng, "rock", 30, (0.5, 1.4), grid, edges, land, (4.8, 9.0), only=("kueste_3", "kueste_4"), avoid=avoid)

    hills = [Hill("kapelle", centers["n_kapelle"][0], centers["n_kapelle"][1], 170.0, KNOLL_H),
             Hill("feuer", centers["n_feuer"][0], centers["n_feuer"][1], 190.0, HILL_H),
             Hill("dueneW", *frame.offset(2900.0, 330.0), 260.0, 6.0),
             Hill("dueneO", *frame.offset(5300.0, 360.0), 280.0, 7.0),
             Hill("dueneN", *frame.offset(8300.0, 300.0), 240.0, 5.0)]
    nebel_scn = {"cx": round(nebel.cx, 2), "cy": round(nebel.cy, 2), "hills": [h.to_dict() for h in hills],
                 "base_real_m": 3.5, "forest_edges": ["wald_a", "wald_b", "wald_c"], "lamp_every_m": LAMP_EVERY_M,
                 "beacon": {"x": round(fx, 2), "y": round(fy, 2), "node": "n_feuer"},
                 "chapel": {"x": round(chx, 2), "y": round(chy, 2), "node": "n_kapelle"},
                 "ghost": {"x": round(gx, 2), "y": round(gy, 2), "bay": "n_geisterbucht"},
                 "clearing": {"x": nodes["n_lichtung"]["x"], "y": nodes["n_lichtung"]["y"], "node": "n_lichtung"},
                 "relief_m": RELIEF_M}
    fixed = mode == "island_fixed"
    markers = [{"dist_m": 0.0, "label": "Start", "type": "start"}]
    markers += [{"dist_m": km * 1000.0, "label": f"{km} km", "type": "km"} for km in range(1, 9)]
    markers.append({"dist_m": LENGTH_M, "label": "Ziel", "type": "finish"})
    course = {
        "format": FORMAT,
        "version": VERSION,
        "id": ISLAND_ID if fixed else f"{ISLAND_ID}_follow",
        "name": "Nebelinsel" if fixed else "Nebelinsel (Steigung folgt dem Band)",
        "kind": mode,
        "length_m": LENGTH_M,
        "closed": True,
        "path": [[_round(x), _round(y)] for x, y in path],
        "elevation": {"mode": "static", "profile": profile} if fixed else {"mode": "follow_incline", "profile": []},
        "geo": {"origin_lat": origin[0], "origin_lon": origin[1]},
        "scenery": {"theme": "nebel", "seed": SEED, "water_level_m": 0.0, "land": land, "objects": objects, "nebel": nebel_scn,
                    "relief_m": RELIEF_M,
                    "ferry": {"node": "n_anleger", "name": "Nebelboot-Anleger Laternenkai", "x": dx, "y": dy,
                              "pier_length_m": PIER_LENGTH_M, "style": "lantern"}},
        "markers": markers,
        "network": network,
    }
    validate_course3d(course)
    return course


__all__ = ["nebel_island_course3d", "ISLAND_ID", "MODES", "DEFAULT_ROUTE_ID"]
