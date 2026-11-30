# SPDX-License-Identifier: EUPL-1.2
"""Klaus Island als 3D-Kurs: Küstenrunde aus den GPS-Punkten, feste Hügel und Kulisse."""

from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path

from ..virtual_course import EARTH_R
from .course3d import FORMAT, VERSION, Course3DError, validate_course3d
from .island_network import STADIUM_CLEAR_M, stadium_distance, stadium_scenery, stadium_site

MODES = ("island_fixed", "island_follow")
LENGTH_M = 10_000.0
SEED = 42
BAR_LABEL = "Zum Laufenden Fass"

_SOURCE = Path(__file__).with_name("klaus_island.json")
_PATH_POINTS = 2500  # 4 m Abstand
_PROFILE_STEP_M = 20.0
_BASE_HEIGHT_M = 1.5  # Weg liegt immer über dem Wasserstand 0
_SUMMIT_M = 6500.0  # Mitte des Abschnitts „Inselgipfel“
_SUMMIT_HEIGHT_M = 45.0
_SUMMIT_SIGMA_M = 600.0
_LAND_INSET_M = 10.0
_LAND_STEP = 10  # jeder 10. Wegpunkt = 40 m
_TREASURE_OFFSET_M = 3.5
_PALM_COUNT = 320
_ROCK_COUNT = 70
_MIN_OBJECT_DISTANCE_M = 3.0  # Palmen und Felsen halten Abstand zum Weg
_DUCK_DIST_M = 3730.0  # feste, unauffällige Stelle zwischen km 3 und km 4


def geo_to_local(lat: float, lon: float, origin_lat: float, origin_lon: float) -> tuple[float, float]:
    """GPS (Grad) in lokale Meter (x Ost, y Nord), equirektangulär um den Ursprung."""
    k = math.pi / 180 * EARTH_R
    return ((lon - origin_lon) * math.cos(math.radians(origin_lat)) * k, (lat - origin_lat) * k)


def local_to_geo(x: float, y: float, origin_lat: float, origin_lon: float) -> tuple[float, float]:
    """Lokale Meter zurück in GPS (lat, lon); Umkehrung von geo_to_local."""
    k = math.pi / 180 * EARTH_R
    return (origin_lat + y / k, origin_lon + x / (k * math.cos(math.radians(origin_lat))))


@lru_cache(maxsize=1)
def _base() -> tuple[tuple[float, float], tuple[tuple[float, float], ...]]:
    """Ursprung (Mittelpunkt der Ausdehnung) und Weg in lokalen Metern, 4 m Abstand, ohne Wiederholung."""
    points = json.loads(_SOURCE.read_text(encoding="utf-8"))["points"]
    lats, lons = [p[0] for p in points], [p[1] for p in points]
    origin = ((min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2)
    ring = [geo_to_local(lat, lon, *origin) for lat, lon in points]
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    cumulative = [0.0]
    for a, b in zip(ring, ring[1:]):
        cumulative.append(cumulative[-1] + math.dist(a, b))
    total = cumulative[-1]
    path, j = [], 0
    for i in range(_PATH_POINTS):
        target = total * i / _PATH_POINTS
        while cumulative[j + 1] < target:
            j += 1
        a, b = ring[j], ring[j + 1]
        f = (target - cumulative[j]) / (cumulative[j + 1] - cumulative[j])
        path.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    # Die Sehnen kürzen Kurven minimal ab; gleichmäßig auf genau 10 km strecken (Faktor ~1,0000x).
    closed = path + [path[0]]
    length = sum(math.dist(a, b) for a, b in zip(closed, closed[1:]))
    scale = LENGTH_M / length
    return origin, tuple((x * scale, y * scale) for x, y in path)


def _height(distance_m: float, phases: tuple[float, float, float]) -> float:
    """Glatte, periodische Höhenfunktion: Küstenwellen plus Anstieg zum Inselgipfel."""
    t = 2 * math.pi * distance_m / LENGTH_M
    waves = (1.8 * math.sin(5 * t + phases[0]) + 1.2 * math.sin(11 * t + phases[1])
             + 0.8 * math.sin(19 * t + phases[2]))
    delta = (distance_m - _SUMMIT_M + LENGTH_M / 2) % LENGTH_M - LENGTH_M / 2
    summit = _SUMMIT_HEIGHT_M * math.exp(-0.5 * (delta / _SUMMIT_SIGMA_M) ** 2)
    return waves + summit


def _profile(seed: int) -> list[list[float]]:
    rng = random.Random(seed)
    phases = tuple(rng.uniform(0, 2 * math.pi) for _ in range(3))
    count = round(LENGTH_M / _PROFILE_STEP_M)
    heights = [_height(i * _PROFILE_STEP_M, phases) for i in range(count)]
    offset = _BASE_HEIGHT_M - min(heights)
    profile = [[i * _PROFILE_STEP_M, round(h + offset, 3)] for i, h in enumerate(heights)]
    profile.append([LENGTH_M, profile[0][1]])  # geschlossene Runde
    return profile


def _round(value: float) -> float:
    return round(value, 3)


class _Frame:
    """Lage auf dem Weg: Punkt, Tangente und Seitenrichtung (landeinwärts)."""

    def __init__(self, path: tuple[tuple[float, float], ...], length: float = LENGTH_M) -> None:
        self.path = path
        self.length = length            # H16b: auch für die Vulkaninsel (7 km) nutzbar
        self.step = length / len(path)
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(path, path[1:] + path[:1]))
        self.inland = 1.0 if area > 0 else -1.0  # Links der Laufrichtung ist bei Gegenuhrzeigersinn innen

    def at(self, distance_m: float) -> tuple[float, float, float, float]:
        n = len(self.path)
        f = (distance_m % self.length) / self.step
        i = int(f) % n
        a, b = self.path[i], self.path[(i + 1) % n]
        frac = f - int(f)
        x, y = a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac
        tx, ty = b[0] - a[0], b[1] - a[1]
        norm = math.hypot(tx, ty)
        tx, ty = tx / norm, ty / norm
        return x, y, -ty * self.inland, tx * self.inland  # Normalen-Vektor zeigt landeinwärts

    def offset(self, distance_m: float, lateral_m: float) -> tuple[float, float]:
        """Punkt seitlich vom Weg; positiv landeinwärts, negativ zum Wasser."""
        x, y, nx, ny = self.at(distance_m)
        return x + nx * lateral_m, y + ny * lateral_m

    def heading(self, distance_m: float) -> float:
        x, y, nx, ny = self.at(distance_m)
        return math.atan2(ny, nx) % (2 * math.pi)


def _segment_distance(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _distance_to_path(p: tuple[float, float], path: tuple[tuple[float, float], ...]) -> float:
    return min(_segment_distance(p, a, b) for a, b in zip(path, path[1:] + path[:1]))


def _object(kind: str, x: float, y: float, rot: float, scale: float, **extra: object) -> dict:
    return {"type": kind, "x": _round(x), "y": _round(y), "rot": _round(rot), "scale": scale, **extra}


def _land(frame: _Frame) -> list[list[float]]:
    points = []
    for i in range(0, len(frame.path), _LAND_STEP):
        x, y = frame.offset(i * frame.step, _LAND_INSET_M)
        points.append([_round(x), _round(y)])
    return points


def _scatter(frame: _Frame, rng: random.Random, kind: str, count: int, lateral: tuple[float, float],
             scale: tuple[float, float], site: dict | None = None) -> list[dict]:
    """Streut Objekte seitlich des Wegs; zu nah am Weg (oder im Stadionbereich, H11c) liegende Kandidaten werden verworfen."""
    items: list[dict] = []
    while len(items) < count:
        distance = rng.uniform(0, frame.length)
        x, y = frame.offset(distance, rng.uniform(*lateral))
        rot = rng.uniform(0, 2 * math.pi)
        size = round(rng.uniform(*scale), 2)
        if site is not None and stadium_distance(site, (x, y)) < STADIUM_CLEAR_M:
            continue
        if _distance_to_path((x, y), frame.path) >= _MIN_OBJECT_DISTANCE_M:
            items.append(_object(kind, x, y, rot, size))
    return items


def _landmarks(frame: _Frame) -> list[dict]:
    # Leuchtturm auf dem nördlichsten Punkt (Kap), etwas landeinwärts.
    cape = max(range(len(frame.path)), key=lambda i: frame.path[i][1]) * frame.step
    x, y = frame.offset(cape, 12.0)
    items = [_object("lighthouse", x, y, 0.0, 1.5, label="Leuchtturm")]
    # Hafen: Steg ins Wasser und Bar „Zum Laufenden Fass“ nahe Start/Ziel.
    x, y = frame.offset(0.0, -6.0)
    items.append(_object("pier", x, y, frame.heading(0.0) + math.pi, 1.0, label="Hafensteg"))
    x, y = frame.offset(45.0, 12.0)
    items.append(_object("bar", x, y, frame.heading(45.0) + math.pi, 1.0, label=BAR_LABEL))
    # Affenstatue mit fünf Köpfen am Inselgipfel.
    x, y = frame.offset(_SUMMIT_M, 10.0)
    items.append(_object("monkey_statue_5", x, y, frame.heading(_SUMMIT_M) + math.pi, 1.2,
                         label="Affenstatue"))
    # Gummiente: fest, am Wegrand zum Wasser, nicht an einer Marke.
    x, y = frame.offset(_DUCK_DIST_M, -4.0)
    items.append(_object("duck", x, y, 0.8, 0.6, label="Gummiente"))
    # Wrack im flachen Wasser vor dem Wrackriff.
    x, y = frame.offset(8200.0, -16.0)
    items.append(_object("wreck", x, y, frame.heading(8200.0), 1.3, label="Wrackriff"))
    # Schatztruhe an jedem Kilometer, am Wegrand landeinwärts.
    for km in range(1, 10):
        x, y = frame.offset(km * 1000.0, _TREASURE_OFFSET_M)
        items.append(_object("chest", x, y, frame.heading(km * 1000.0) + math.pi, 1.0, label=f"{km} km"))
    return items


def klaus_island_course3d(mode: str = "island_fixed") -> dict:
    """Liefert Klaus Island als gültigen `course3d` (10 km, geschlossen).

    `island_fixed`: feste Hügel als statisches Höhenprofil, dazu das Wegenetz `network` (courses/island_network.py).
    `island_follow`: gleicher Weg und gleiches Wegenetz, Höhe folgt live der Bandsteigung (Profil leer).
    Die Ausgabe ist deterministisch (fester Seed).
    """
    if mode not in MODES:
        raise Course3DError(f"mode: erlaubt sind {', '.join(MODES)}")
    origin, path = _base()
    frame = _Frame(path)
    rng = random.Random(SEED)
    objects = _landmarks(frame)
    site = stadium_site(frame)      # H11c: Stadion am Salzmuschelkai (Palmen und Felsen halten Abstand)
    objects += _scatter(frame, rng, "palm", _PALM_COUNT, (4.0, 28.0), (0.8, 1.3), site)
    objects += _scatter(frame, rng, "rock", _ROCK_COUNT, (-12.0, 20.0), (0.5, 1.6), site)
    fixed = mode == "island_fixed"
    markers = [{"dist_m": 0.0, "label": "Start", "type": "start"}]
    markers += [{"dist_m": km * 1000.0, "label": f"{km} km", "type": "km"} for km in range(1, 10)]
    markers.append({"dist_m": LENGTH_M, "label": "Ziel", "type": "finish"})
    course = {
        "format": FORMAT,
        "version": VERSION,
        "id": "klaus_island" if fixed else "klaus_island_follow",
        "name": "Klaus Island" if fixed else "Klaus Island (Steigung folgt dem Band)",
        "kind": mode,
        "length_m": LENGTH_M,
        "closed": True,
        "path": [[_round(x), _round(y)] for x, y in path],
        "elevation": {"mode": "static", "profile": _profile(SEED)} if fixed
        else {"mode": "follow_incline", "profile": []},
        "geo": {"origin_lat": origin[0], "origin_lon": origin[1]},
        "scenery": {"theme": "tropical", "seed": SEED, "water_level_m": 0.0,
                    "land": _land(frame), "objects": objects,
                    "stadium": stadium_scenery(site)},
        "markers": markers,
    }
    # Wegenetz (H11/H11b) auch bei `island_follow`: die statischen Kantenprofile sind dieselben (Gelände für den Modus
    # „Insel steuert Steigung“); die Anzeige ersetzt sie bei `follow_incline` live durch die Bandsteigung
    from .island_network import build_network
    course["network"] = build_network(list(path), _profile(SEED), frame)
    validate_course3d(course)
    return course
