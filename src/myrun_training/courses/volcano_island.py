# SPDX-License-Identifier: EUPL-1.2
"""H16b: Vulkaninsel als 3D-Kurs: Küstenrunde von 7 km um einen Vulkan, Serpentinen zum Kraterrand, Lavafeld, eigenes Wegenetz.

Vorbild ist `island3d.py` (Klaus Island): feste, deterministische Erzeugung (`SEED`), geschlossener Küstenweg als Pfad,
Höhenprofil der Küste, Wegenetz in `network`, Kulisse in `scenery`. Eigene Ortsnamen und Wahrzeichen (Grog-Brauerei am Krater,
Bar „Zum Laufenden Fass“ am Hafen, Gummiente neu versteckt, km-Truhen). Zwei Modi wie bei Klaus Island: `island_fixed`
(feste Hügel, Höhen aus den Kantenprofilen) und `island_follow` (gleicher Weg und gleiches Wegenetz, die Höhe folgt der
Bandsteigung). Gelände-Steigung („Insel steuert Steigung“) nutzt die Kantenprofile über den bestehenden Engine-Pfad.

Lage: GPS-Ursprung aus `courses/islands/vulkaninsel.json` (Meer vor Sardiniens Westküste, geprüft mit
`tools/check_course_location.py --island vulkaninsel`)."""

from __future__ import annotations

import math
import random

from .course3d import FORMAT, VERSION, Course3DError, validate_course3d
from .island3d import _Frame, _land, _object, _round, _segment_distance
from .volcano_model import BASE_H, FLOOR_H, LENGTH_M, RIM_H, RIM_R, Volcano, load_base
from .volcano_network import (DEFAULT_ROUTE_ID, PIER_AT_M, PIER_LENGTH_M, build_network)

ISLAND_ID = "vulkaninsel"
MODES = ("island_fixed", "island_follow")
SEED = 1612
BAR_LABEL = "Zum Laufenden Fass"
BREWERY_LABEL = "Grog-Brauerei am Krater"
_PROFILE_STEP_M = 20.0
_LAND_STEP = 10
_TREASURE_OFFSET_M = 3.5
_DUCK_DIST_M = 6420.0               # fest, unauffällig zwischen Rußbucht und Hafen, zum Wasser hin
MAP_EXAG = 2.0                      # Vorgabe der Überhöhung auf der Inselkarte (Kegel von 205 m Höhe; Klaus Island: 6×)


def _coast_profile(seed: int) -> list[list[float]]:
    """Höhenprofil der Küstenrunde: sanfte Wellen von 1,5 m bis etwa 7 m (geschlossen); am Hafen (Start) bleibt der Weg
    auf 1,5 m, damit Steg und Anleger niedrig über dem Wasser liegen."""
    rng = random.Random(seed)
    phases = tuple(rng.uniform(0, 2 * math.pi) for _ in range(3))
    count = round(LENGTH_M / _PROFILE_STEP_M)

    def waves(d: float) -> float:
        t = 2 * math.pi * d / LENGTH_M
        return 2.2 * math.sin(3 * t + phases[0]) + 1.3 * math.sin(7 * t + phases[1]) + 0.7 * math.sin(13 * t + phases[2])

    raw = [waves(i * _PROFILE_STEP_M) for i in range(count)]
    low = min(raw)
    heights = []
    for i, w in enumerate(raw):
        d = i * _PROFILE_STEP_M
        near = min(d, LENGTH_M - d)                    # Abstand zum Hafen
        t = min(1.0, near / 450.0)
        heights.append(BASE_H + (w - low) * (t * t * (3 - 2 * t)))
    profile = [[i * _PROFILE_STEP_M, round(h, 3)] for i, h in enumerate(heights)]
    profile.append([LENGTH_M, profile[0][1]])
    return profile


class _Grid:
    """Räumlicher Index über alle Wegpunkte (Abstand von Objekten zu allen Wegen des Netzes)."""

    def __init__(self, polylines: list[list[list[float]]], cell: float = 24.0) -> None:
        self.cell = cell
        self.cells: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for pts in polylines:
            for x, y in pts:
                self.cells.setdefault((math.floor(x / cell), math.floor(y / cell)), []).append((x, y))

    def distance(self, x: float, y: float, limit: float = 60.0) -> float:
        reach = math.ceil(limit / self.cell)
        cx, cy = math.floor(x / self.cell), math.floor(y / self.cell)
        best = limit
        for a in range(-reach, reach + 1):
            for b in range(-reach, reach + 1):
                for px, py in self.cells.get((cx + a, cy + b), ()):
                    best = min(best, math.hypot(px - x, py - y))
        return best


def _inside(poly: list[list[float]], x: float, y: float) -> bool:
    inside = False
    n = len(poly)
    for k in range(n):
        ax, ay = poly[k - 1]
        bx, by = poly[k]
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def _scatter_land(rng: random.Random, kind: str, count: int, scale: tuple[float, float], grid: _Grid, vol: Volcano,
                  land: list[list[float]], radial: tuple[float, float], min_road_m: float, weight=None,
                  avoid: list[tuple[float, float, float]] = ()) -> list[dict]:
    """Streut `count` Objekte über das Land: Radius relativ zur Küste (`radial` als Anteil des Küstenradius),
    Mindestabstand zu allen Wegen, ausgesparte Kreise `avoid` (x, y, r); `weight(h)` begrenzt die Annahme nach der Höhe."""
    items: list[dict] = []
    tries = 0
    while len(items) < count and tries < count * 400:
        tries += 1
        theta = rng.uniform(0, 2 * math.pi)
        rc = vol.coast_radius(theta)
        r = rng.uniform(radial[0], radial[1]) * rc
        x, y = vol.point(theta, r)
        rot = rng.uniform(0, 2 * math.pi)
        size = round(rng.uniform(*scale), 2)
        if weight is not None and rng.random() > weight(vol.cone_height(r, theta)):
            continue
        if not _inside(land, x, y) or grid.distance(x, y, min_road_m) < min_road_m:
            continue
        if any(math.hypot(x - ax, y - ay) < ar for ax, ay, ar in avoid):
            continue
        items.append(_object(kind, x, y, rot, size))
    return items


def _roadside(rng: random.Random, kind: str, count: int, scale: tuple[float, float], grid: _Grid, edges: list[dict],
              land: list[list[float]], lateral: tuple[float, float] = (4.6, 17.0), skip_edges: tuple[str, ...] = (),
              avoid: list[tuple[float, float, float]] = ()) -> list[dict]:
    """Objekte am Wegrand (beidseitig, in `lateral` Metern Abstand zur Mitte), nur auf Land und nicht zu nah an anderen Wegen."""
    pool = [(e, i) for e in edges if e["id"] not in skip_edges for i in range(1, len(e["path"]) - 1)]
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
        if not _inside(land, x, y) or grid.distance(x, y, 4.2) < 4.2:
            continue
        if any(math.hypot(x - cx, y - cy) < cr for cx, cy, cr in avoid):
            continue
        items.append(_object(kind, x, y, rng.uniform(0, 2 * math.pi), round(rng.uniform(*scale), 2)))
    return items


def _flows(vol: Volcano, rng: random.Random) -> list[dict]:
    """Lavaströme von der Kraterkante bergab (Mittellinie mit Breite); sie meiden die Serpentinenbereiche."""
    flows = []
    for deg in (100.0, 138.0, 196.0, 252.0):
        alpha = math.radians(deg)
        phase = rng.uniform(0, 6.28)
        pts = []
        r = RIM_R - 12.0
        while True:
            frac = (r - RIM_R) / (vol.coast_radius(alpha) * 0.74 - RIM_R)
            if frac > 1:
                break
            theta = alpha + 0.08 * math.sin(r / 41.0 + phase) + 0.05 * math.sin(r / 83.0 + 2 * phase)
            x, y = vol.point(theta, r)
            pts.append([round(x, 2), round(y, 2), round(9.0 - 5.0 * max(0.0, frac) + 1.2 * math.sin(r / 23.0), 2)])
            r += 14.0
        flows.append({"pts": pts})
    return flows


def volcano_island_course3d(mode: str = "island_fixed") -> dict:
    """Liefert die Vulkaninsel als gültigen `course3d` (7 km Küstenrunde, geschlossen).

    `island_fixed`: feste Höhen (Kantenprofile des Wegenetzes `network`). `island_follow`: gleicher Weg und gleiches
    Wegenetz, die Höhe folgt live der Bandsteigung (Profil leer). Die Ausgabe ist deterministisch (fester Seed)."""
    if mode not in MODES:
        raise Course3DError(f"mode: erlaubt sind {', '.join(MODES)}")
    origin, _crater, path, vol = load_base()
    frame = _Frame(path, LENGTH_M)
    rng = random.Random(SEED)
    profile = _coast_profile(SEED)
    network, extras = build_network(list(path), profile, frame, vol)
    land = _land(frame)
    grid = _Grid([e["path"] for e in network["edges"]])

    # ---- Wahrzeichen und feste Kulisse
    objects: list[dict] = []
    x, y = frame.offset(PIER_AT_M, -6.0)
    objects.append(_object("pier", x, y, frame.heading(PIER_AT_M) + math.pi, 1.0, label="Hafensteg"))
    dx, dy = extras["dock"]
    objects.append(_object("ferry_dock", dx, dy, frame.heading(PIER_AT_M) + math.pi, 1.0, label="Fähranleger Aschenkai"))
    x, y = frame.offset(45.0, 12.0)
    objects.append(_object("bar", x, y, frame.heading(45.0) + math.pi, 1.0, label=BAR_LABEL))
    # Grog-Brauerei am Krater: außen an der Kraterkante, kurz hinter dem Knoten Kraterrand (nach 16 m auf der Kraterrunde, 28 m
    # außerhalb der Kante), Front zum Weg; von der Serpentine, von rim_kurz und von rim_voll aus zu sehen
    rim = next(e for e in network["edges"] if e["id"] == "rim_voll")["path"]
    rx, ry = rim[4]
    ox, oy = rx - vol.cx, ry - vol.cy
    on = math.hypot(ox, oy)
    bx, by = rx + ox / on * 28.0, ry + oy / on * 28.0
    objects.append(_object("brewery", bx, by, math.atan2(rx - bx, -(ry - by)), 1.0, label=BREWERY_LABEL))
    x, y = frame.offset(_DUCK_DIST_M, -3.5)
    objects.append(_object("duck", x, y, 0.8, 0.6, label="Gummiente"))
    for km in range(1, 7):
        x, y = frame.offset(km * 1000.0, _TREASURE_OFFSET_M)
        objects.append(_object("chest", x, y, frame.heading(km * 1000.0) + math.pi, 1.0, label=f"{km} km"))
    pads = [{"x": round(bx, 2), "y": round(by, 2), "r": 14.0, "blend": 24.0, "h_m": 200.0}]
    avoid = [(bx, by, 40.0), (objects[2]["x"], objects[2]["y"], 14.0), (dx, dy, 6.0)]
    # Basalt: Säulen am Wasser und am Lavafeld
    for _ in range(16):
        d = rng.uniform(120.0, LENGTH_M - 80.0)
        x, y = frame.offset(d, rng.uniform(-8.0, -2.0))
        objects.append(_object("basalt", x, y, rng.uniform(0, 6.28), round(rng.uniform(0.8, 1.7), 2)))
    lava_pts = [p for e in network["edges"] if e["id"].startswith("lava") for p in e["path"]]
    for _ in range(18):
        px, py = lava_pts[rng.randrange(len(lava_pts))]
        ang = rng.uniform(0, 6.28)
        r = rng.uniform(8.0, 26.0)
        objects.append(_object("basalt", px + r * math.cos(ang), py + r * math.sin(ang), rng.uniform(0, 6.28),
                               round(rng.uniform(0.7, 1.5), 2)))
    objects += _scatter_land(rng, "rock", 170, (0.5, 2.3), grid, vol, land, (0.2, 0.96), 5.0,
                             weight=lambda h: 0.35 + min(0.65, h / 180.0), avoid=avoid)
    edges = network["edges"]
    # Leitpfosten an den Serpentinen (rechts der Laufrichtung, alle ~36 m): Orientierung und Tempogefühl am steilen Hang
    for edge_id in ("serp_up", "abstieg"):
        pts = next(e for e in edges if e["id"] == edge_id)["path"]
        for i in range(9, len(pts) - 9, 9):
            (ax, ay), (bx, by) = pts[i - 1], pts[i + 1]
            n = math.hypot(bx - ax, by - ay) or 1.0
            objects.append(_object("post", pts[i][0] + (by - ay) / n * 2.5, pts[i][1] - (bx - ax) / n * 2.5, 0.0, 1.0))
    objects += _roadside(rng, "rock", 300, (0.5, 1.9), grid, edges, land, (4.6, 15.0), avoid=avoid)
    objects += _roadside(rng, "basalt", 26, (0.8, 1.6), grid, edges, land, (6.0, 20.0), skip_edges=("kueste_1", "kueste_6"), avoid=avoid)
    objects += _roadside(rng, "ash_bush", 150, (0.7, 1.3), grid, edges, land, (4.6, 12.0), avoid=avoid)
    objects += _scatter_land(rng, "dead_tree", 100, (0.8, 1.4), grid, vol, land, (0.5, 0.95), 5.5,
                             weight=lambda h: max(0.0, 1.0 - h / 90.0), avoid=avoid)
    objects += _scatter_land(rng, "ash_bush", 150, (0.7, 1.3), grid, vol, land, (0.4, 0.96), 4.5,
                             weight=lambda h: max(0.0, 1.0 - h / 110.0), avoid=avoid)

    volcano = {**vol.to_dict(), "lake_r": 70.0, "lake_h": FLOOR_H + 3.0,
               "smoke": {"x": round(vol.cx, 2), "y": round(vol.cy, 2), "base_h": FLOOR_H + 3.0, "height_m": 190.0},
               "flows": _flows(vol, rng), "lava_edges": ["lava_a", "lava_b"], "lava_half_width_m": 62.0, "pads": pads,
               "relief_m": RIM_H, "map_exag": MAP_EXAG}
    fixed = mode == "island_fixed"
    markers = [{"dist_m": 0.0, "label": "Start", "type": "start"}]
    markers += [{"dist_m": km * 1000.0, "label": f"{km} km", "type": "km"} for km in range(1, 7)]
    markers.append({"dist_m": LENGTH_M, "label": "Ziel", "type": "finish"})
    course = {
        "format": FORMAT,
        "version": VERSION,
        "id": ISLAND_ID if fixed else f"{ISLAND_ID}_follow",
        "name": "Vulkaninsel" if fixed else "Vulkaninsel (Steigung folgt dem Band)",
        "kind": mode,
        "length_m": LENGTH_M,
        "closed": True,
        "path": [[_round(x), _round(y)] for x, y in path],
        "elevation": {"mode": "static", "profile": profile} if fixed else {"mode": "follow_incline", "profile": []},
        "geo": {"origin_lat": origin[0], "origin_lon": origin[1]},
        "scenery": {"theme": "volcano", "seed": SEED, "water_level_m": 0.0, "land": land, "objects": objects,
                    "volcano": volcano,
                    "ferry": {"node": "n_anleger", "name": "Fähranleger Aschenkai", "x": dx, "y": dy,
                              "pier_length_m": PIER_LENGTH_M, "style": "speedboat"}},
        "markers": markers,
        "network": network,
    }
    validate_course3d(course)
    return course


__all__ = ["volcano_island_course3d", "ISLAND_ID", "MODES", "DEFAULT_ROUTE_ID", "_segment_distance"]
