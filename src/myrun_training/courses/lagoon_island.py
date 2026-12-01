# SPDX-License-Identifier: EUPL-1.2
"""Lagunen-Atoll als 3D-Kurs: Ringweg von 7 km um eine türkise Lagune, Holzstege über das Wasser, Sandbänke, Delfine, eigenes Wegenetz.

Vorbild ist `volcano_island.py` (Vulkaninsel): feste, deterministische Erzeugung (`SEED`), geschlossener Ringweg als Pfad,
Höhenprofil (fast flach: Erholungsläufe), Wegenetz in `network`, Kulisse in `scenery`. Eigene Ortsnamen und Wahrzeichen
(Pfahlhütten im Stelzenhain, Bar „Zum Laufenden Fass“ am Perlmuttkai, Gummiente neu versteckt, km-Truhen). Zwei Modi wie bei
Klaus Island: `island_fixed` (feste Höhen aus den Kantenprofilen) und `island_follow` (gleicher Weg und gleiches Wegenetz, die Höhe
folgt der Bandsteigung). Die Steigung „aus dem Gelände“ nutzt die Kantenprofile über den bestehenden Engine-Pfad (hier fast 0 %).

Anbindung: Brücke (Stil `bridge`) vom Perlmuttkai zu Klaus Island, siehe `archipelago.py`.
Lage: GPS-Ursprung aus `courses/islands/lagunen_atoll.json` (Meer westlich von Klaus Island, geprüft mit
`tools/check_course_location.py --island lagunen_atoll`)."""

from __future__ import annotations

import math
import random

from .course3d import FORMAT, VERSION, Course3DError, validate_course3d
from .island3d import _Frame, _object, _round
from .lagoon_model import (BASE_H, FLOOR_M, IN_HALF_M, LENGTH_M, OUT_HALF_M, SANDBAR_H, load_base, make_shoals)
from .lagoon_network import DEFAULT_ROUTE_ID, DECK_EDGES, PIER_AT_M, PIER_LENGTH_M, build_network
from .volcano_island import _Grid

ISLAND_ID = "lagunen_atoll"
MODES = ("island_fixed", "island_follow")
SEED = 1203
BAR_LABEL = "Zum Laufenden Fass"
_PROFILE_STEP_M = 20.0
_LAND_STEP = 10
_TREASURE_OFFSET_M = 3.5
_DUCK_DIST_M = 5870.0               # fest, unauffällig an der Lagunenseite des Rings (zwischen Delfinbucht und Stegpfad-Ausgang)
_PODS = 4                           # Delfingruppen


def _ring_profile(seed: int) -> list[list[float]]:
    """Höhenprofil des Rings: nur sanfte Dünenwellen (höchstens ca. 0,6 m Unterschied auf 7 km); am Hafen (Start) bleibt der Weg
    auf Grundhöhe, damit Steg und Brückenkopf niedrig über dem Wasser liegen. Geschlossen."""
    rng = random.Random(seed)
    phases = tuple(rng.uniform(0, 2 * math.pi) for _ in range(3))
    count = round(LENGTH_M / _PROFILE_STEP_M)

    def waves(d: float) -> float:
        t = 2 * math.pi * d / LENGTH_M
        return 0.20 * math.sin(4 * t + phases[0]) + 0.13 * math.sin(9 * t + phases[1]) + 0.06 * math.sin(17 * t + phases[2])

    raw = [waves(i * _PROFILE_STEP_M) for i in range(count)]
    low = min(raw)
    heights = []
    for i, w in enumerate(raw):
        d = i * _PROFILE_STEP_M
        near = min(d, LENGTH_M - d)
        t = min(1.0, near / 380.0)
        heights.append(BASE_H + (w - low) * (t * t * (3 - 2 * t)))
    profile = [[i * _PROFILE_STEP_M, round(h, 3)] for i, h in enumerate(heights)]
    profile.append([LENGTH_M, profile[0][1]])
    return profile


def _ring_land(frame: _Frame) -> list[list[float]]:
    """Außenumriss des Atolls (Riffkante des Landstreifens), gegen den Uhrzeigersinn."""
    pts = []
    for i in range(0, len(frame.path), _LAND_STEP):
        x, y = frame.offset(i * frame.step, -OUT_HALF_M)
        pts.append([_round(x), _round(y)])
    return pts


def _ring_scatter(rng: random.Random, frame: _Frame, kind: str, count: int, lateral: tuple[float, float],
                  scale: tuple[float, float], grid: _Grid, min_road: float, avoid: list[tuple[float, float, float]],
                  d_from: float = 0.0) -> list[dict]:
    """Streut Objekte entlang des Rings (lateral > 0: zur Lagune, < 0: nach außen) mit Mindestabstand zu allen Wegen."""
    items: list[dict] = []
    tries = 0
    while len(items) < count and tries < count * 300:
        tries += 1
        d = rng.uniform(d_from, frame.length)
        x, y = frame.offset(d, rng.uniform(*lateral))
        if grid.distance(x, y, min_road) < min_road:
            continue
        if any(math.hypot(x - ax, y - ay) < ar for ax, ay, ar in avoid):
            continue
        items.append(_object(kind, x, y, rng.uniform(0, 2 * math.pi), round(rng.uniform(*scale), 2)))
    return items


def _bar_scatter(rng: random.Random, bar, kind: str, count: int, scale: tuple[float, float], grid: _Grid,
                 min_road: float, frac: float = 0.84) -> list[dict]:
    """Streut Objekte innerhalb einer Sandbank (Anteil `frac` der Halbachsen) mit Abstand zu den Wegen."""
    items: list[dict] = []
    tries = 0
    while len(items) < count and tries < count * 300:
        tries += 1
        a, r = rng.uniform(0, 2 * math.pi), math.sqrt(rng.uniform(0.0, 1.0)) * frac
        x, y = bar.world(r * bar.rx * math.cos(a), r * bar.ry * math.sin(a))
        if grid.distance(x, y, min_road) < min_road:
            continue
        items.append(_object(kind, x, y, rng.uniform(0, 2 * math.pi), round(rng.uniform(*scale), 2)))
    return items


def _along(pts: list, f: float) -> tuple[float, float, float, float]:
    """Punkt bei Anteil f der Polylinie: (x, y, Tangente x, Tangente y)."""
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    target = cum[-1] * f
    j = max(0, min(len(pts) - 2, next((k for k in range(len(cum) - 1) if cum[k + 1] >= target), len(pts) - 2)))
    t = (target - cum[j]) / ((cum[j + 1] - cum[j]) or 1.0)
    (ax, ay), (bx, by) = pts[j], pts[j + 1]
    n = math.hypot(bx - ax, by - ay) or 1.0
    return ax + (bx - ax) * t, ay + (by - ay) * t, (bx - ax) / n, (by - ay) / n


def lagoon_island_course3d(mode: str = "island_fixed") -> dict:
    """Liefert das Lagunen-Atoll als gültigen `course3d` (7 km Ringweg, geschlossen).

    `island_fixed`: feste Höhen (Kantenprofile des Wegenetzes `network`). `island_follow`: gleicher Weg und gleiches Wegenetz, die
    Höhe folgt live der Bandsteigung (Profil leer). Die Ausgabe ist deterministisch (fester Seed)."""
    if mode not in MODES:
        raise Course3DError(f"mode: erlaubt sind {', '.join(MODES)}")
    origin, _center, path, atoll = load_base()
    frame = _Frame(path, LENGTH_M)
    rng = random.Random(SEED)
    profile = _ring_profile(SEED)
    network, extras = build_network(list(path), profile, frame, atoll)
    edges = network["edges"]
    shoals = make_shoals(atoll, [pts for pts in extras["decks"].values()])
    grid = _Grid([e["path"] for e in edges])
    stelzen, bank = atoll.sandbars
    dx, dy = extras["dock"]

    # ---- Wahrzeichen und feste Kulisse
    objects: list[dict] = []
    x, y = frame.offset(PIER_AT_M, -6.0)
    objects.append(_object("pier", x, y, frame.heading(PIER_AT_M) + math.pi, 1.0, label="Hafensteg"))
    objects.append(_object("bridge_head", dx, dy, frame.heading(PIER_AT_M) + math.pi, 1.0, label="Brückenkopf Perlmuttkai"))
    bx, by = frame.offset(45.0, 12.0)
    objects.append(_object("bar", bx, by, frame.heading(45.0) + math.pi, 1.0, label=BAR_LABEL))
    x, y = frame.offset(_DUCK_DIST_M, 6.0)
    objects.append(_object("duck", x, y, 0.8, 0.6, label="Gummiente"))
    for km in range(1, 7):
        x, y = frame.offset(km * 1000.0, _TREASURE_OFFSET_M)
        objects.append(_object("chest", x, y, frame.heading(km * 1000.0) + math.pi, 1.0, label=f"{km} km"))
    # Pfahlhütten im Stelzenhain: auf der Sandbank links und rechts des Stegs, einige auf Pfählen im Wasser
    for u, v, over_water in ((-100, 40, 0), (-52, -43, 0), (6, 44, 0), (62, -40, 0), (110, 36, 0),
                             (-72, 98, 1), (22, -104, 1), (118, -92, 1), (-130, -80, 1)):
        hx, hy = stelzen.world(float(u), float(v))
        face = stelzen.rot + (-math.pi / 2 if v > 0 else math.pi / 2)          # Front zum Steg
        objects.append(_object("stilt_hut", hx, hy, face, round(rng.uniform(0.9, 1.15), 2),
                               label="Pfahlhütte" if not over_water else "Pfahlhütte im Wasser"))
    jx, jy = frame.offset(PIER_AT_M, 0.0)
    avoid = [(bx, by, 16.0), (dx, dy, 8.0)]
    avoid += [(jx + (dx - jx) * k / 12, jy + (dy - jy) * k / 12, 6.0) for k in range(13)]          # Weg zum Brückenkopf (die Brücke H16a setzt den Steg dorthin)
    objects += _ring_scatter(rng, frame, "palm", 420, (-(OUT_HALF_M - 16.0), -5.0), (0.85, 1.4), grid, 4.2, avoid)         # Außenstrand
    objects += _ring_scatter(rng, frame, "palm", 360, (5.0, IN_HALF_M - 12.0), (0.85, 1.4), grid, 4.2, avoid)             # Lagunenufer
    objects += _ring_scatter(rng, frame, "bush", 170, (-(OUT_HALF_M - 10.0), IN_HALF_M - 10.0), (0.7, 1.4), grid, 3.6, avoid)
    objects += _ring_scatter(rng, frame, "rock", 28, (-(OUT_HALF_M + 4.0), -8.0), (0.5, 1.4), grid, 3.2, avoid)
    objects += _bar_scatter(rng, stelzen, "palm", 26, (0.9, 1.3), grid, 6.0)
    objects += _bar_scatter(rng, stelzen, "bush", 16, (0.7, 1.2), grid, 4.5)
    objects += _bar_scatter(rng, bank, "palm", 9, (0.9, 1.3), grid, 5.5)
    objects += _bar_scatter(rng, bank, "bush", 8, (0.7, 1.1), grid, 4.0)

    # Delfine: kleine Gruppen in der Lagune (Mittelpunkt, Zahl, Kreisradius der Schwimmbahn, Takt), nahe an den Stegen
    ix, iy = atoll.inward(1250)
    rx_, ry_ = path[1250]
    nx_, ny_, tx_, ty_ = _along(extras["decks"]["steg_nord"], 0.33)
    sx_, sy_, ux_, uy_ = _along(extras["decks"]["steg_sued"], 0.62)
    pods = [
        (rx_ + ix * 150.0, ry_ + iy * 150.0, 3, 30.0),
        (nx_ - ty_ * 75.0, ny_ + tx_ * 75.0, 3, 34.0),
        (*bank.world(0.0, 125.0), 2, 26.0),
        (sx_ + uy_ * 80.0, sy_ - ux_ * 80.0, 3, 32.0),
    ]
    # C3: Begegnungsstellen dicht am Stegpfad (20 m neben dem Steg, kleine Schwimmbahn, in Sichtweite der Laufroute): am Stegbeginn
    # beim Ring, in der Lagunenmitte und auf dem südlichen Steg; die Stellen liegen nach Prüfung auf freiem Wasser (keine Sandbank)
    for deck, frac, side, n, r in (("steg_nord", 0.12, -1.0, 3, 9.0), ("steg_nord", 0.62, -1.0, 3, 10.0), ("steg_sued", 0.60, 1.0, 2, 9.0)):
        ex_, ey_, etx, ety = _along(extras["decks"][deck], frac)
        pods.append((ex_ - ety * 20.0 * side, ey_ + etx * 20.0 * side, n, r))
    dolphins = [{"x": round(px, 2), "y": round(py, 2), "n": n, "r": r, "phase": round(rng.uniform(0, 6.28), 3)}
                for px, py, n, r in pods]

    lagoon = {"cx": round(atoll.cx, 2), "cy": round(atoll.cy, 2), "floor_m": FLOOR_M, "out_half_m": OUT_HALF_M,
              "in_half_m": IN_HALF_M, "sandbar_h": SANDBAR_H,
              "sandbars": [s.to_dict() for s in atoll.sandbars], "shoals": [s.to_dict() for s in shoals],
              "dolphins": dolphins, "deck_edges": list(DECK_EDGES)}
    fixed = mode == "island_fixed"
    markers = [{"dist_m": 0.0, "label": "Start", "type": "start"}]
    markers += [{"dist_m": km * 1000.0, "label": f"{km} km", "type": "km"} for km in range(1, 7)]
    markers.append({"dist_m": LENGTH_M, "label": "Ziel", "type": "finish"})
    course = {
        "format": FORMAT,
        "version": VERSION,
        "id": ISLAND_ID if fixed else f"{ISLAND_ID}_follow",
        "name": "Lagunen-Atoll" if fixed else "Lagunen-Atoll (Steigung folgt dem Band)",
        "kind": mode,
        "length_m": LENGTH_M,
        "closed": True,
        "path": [[_round(x), _round(y)] for x, y in path],
        "elevation": {"mode": "static", "profile": profile} if fixed else {"mode": "follow_incline", "profile": []},
        "geo": {"origin_lat": origin[0], "origin_lon": origin[1]},
        "scenery": {"theme": "lagoon", "seed": SEED, "water_level_m": 0.0, "land": _ring_land(frame), "objects": objects,
                    "lagoon": lagoon,
                    "ferry": {"node": "n_anleger", "name": "Brückenkopf Perlmuttkai", "x": dx, "y": dy,
                              "pier_length_m": PIER_LENGTH_M, "style": "bridge"}},
        "markers": markers,
        "network": network,
    }
    validate_course3d(course)
    return course


__all__ = ["lagoon_island_course3d", "ISLAND_ID", "MODES", "DEFAULT_ROUTE_ID"]
