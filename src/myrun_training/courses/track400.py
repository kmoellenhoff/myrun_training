# SPDX-License-Identifier: EUPL-1.2
"""Geschlossene 400-m-Bahn entlang der Messlinie von Bahn 1."""

from __future__ import annotations

import math

from .course3d import FORMAT, VERSION

_LAP_LENGTH_M = 400.0
_STRAIGHT_LENGTH_M = 84.39
_INNER_RADIUS_M = 36.50
_LANE_ONE_MEASUREMENT_OFFSET_M = 0.30
_RUNNING_RADIUS_M = _INNER_RADIUS_M + _LANE_ONE_MEASUREMENT_OFFSET_M
_SAMPLE_SPACING_M = 1.0


# ---- H17a: Piraten-Sportfest im Innenraum -------------------------------------------------------------------------
# Lokale Bahnkoordinaten: Mittelpunkt (0, 0), Längsachse = x, y nach Norden (Szene: z = -y). Die Zielgerade liegt bei
# y < 0, die Gegengerade bei y > 0, Kurve 1 bei x > 0, Kurve 2 bei x < 0. Derselbe Datensatz lässt sich später mit Versatz
# und Drehung an anderer Stelle einsetzen (siehe `buildStadiumInfield` in web/static/3d/stadium_props.js).
_HALF_STRAIGHT_M = _STRAIGHT_LENGTH_M / 2
LAWN_RADIUS_M = _INNER_RADIUS_M - 0.45        # Rasenrand (Innenkante der Bahn: 36,50 m, weiße Linie davor)
SIGHT_STRIP_M = 3.0                           # Streifen an der Innenkante: nichts höher als SIGHT_MAX_HEIGHT_M
SIGHT_MAX_HEIGHT_M = 1.2
TALL_HEIGHT_M = 5.0                           # ab dieser Höhe mindestens TALL_CLEARANCE_M von der Innenkante
TALL_CLEARANCE_M = 10.0
INTERIOR_OBJECT_BUDGET = 80
INTERIOR_TRIANGLE_BUDGET = 60000
# Maße je Typ im Maßstab 1: (Höhe, halbe Breite in lokal x, halbe Tiefe in lokal z) – von tests/test_h17.py gegen die
# tatsächlichen Modelle in stadium_props.js geprüft. Drehung rot: lokal +z zeigt nach (sin rot, -cos rot), lokal +x nach (cos rot, sin rot).
INTERIOR_DIMS = {
    "monkey_statue_5": (8.0, 4.0, 4.0), "map_decal": (0.05, 22.0, 14.0), "pirate_ship": (16.5, 16.6, 5.1),
    "shot_ring": (0.4, 1.5, 1.6), "cannonball_pile": (0.6, 0.6, 0.5), "cannonball": (0.35, 0.2, 0.2),
    "hammer_cage": (4.5, 3.8, 3.4), "javelin_runway": (0.2, 1.7, 13.1), "harpoon": (1.1, 0.4, 2.2),
    "barrel": (0.9, 0.45, 0.45), "cannon": (1.25, 1.1, 1.15), "chest": (1.6, 0.8, 0.6), "hammock": (7.4, 5.2, 3.1),
    "pirate_npc": (1.7, 1.4, 0.4), "water_pit": (0.35, 9.3, 5.3), "duck": (1.3, 0.55, 0.95), "plank": (0.9, 0.45, 2.4),
    "kraken": (3.6, 0.9, 2.7), "sand_pit": (0.55, 7.3, 3.9), "shovel": (1.3, 0.5, 0.1), "wheelbarrow": (1.0, 1.25, 0.35),
    "dig_flag": (1.2, 0.5, 0.1), "bottle": (0.2, 0.55, 0.1), "palm": (8.0, 2.5, 2.5),
}
# Gummiente: Plätze im Wassergraben (Versatz zur Grabenmitte), gleiche Liste wie DUCK_SPOTS in stadium_props.js
DUCK_SPOTS = ((-2.5, 1.5), (0.5, -2.0), (2.5, 2.2), (-3.0, -2.3), (4.0, -0.2))
# Wassergraben (Kurve 1)
_PIT = (57.0, 1.0)


def _rim_point(dist_m: float, inset_m: float = 4.2) -> tuple[float, float, float]:
    """Punkt am Rasenrand auf Höhe der Lauflinie bei `dist_m` (Start/Ziel bei 0) und Blickrichtung zur Bahn (rot)."""
    arc = math.pi * _RUNNING_RADIUS_M
    radius = _RUNNING_RADIUS_M - 0.3 - inset_m
    d = dist_m % _LAP_LENGTH_M
    if d <= arc:                                   # Kurve 1 (Osten), Start bei (L/2, -R)
        a = d / _RUNNING_RADIUS_M
        ux, uy = math.sin(a), -math.cos(a)
        return (_HALF_STRAIGHT_M + radius * ux, radius * uy, math.atan2(ux, -uy))
    d -= arc + _STRAIGHT_LENGTH_M                  # Kurve 2 (Westen), nach der Gegengeraden
    a = max(0.0, d) / _RUNNING_RADIUS_M
    ux, uy = -math.sin(a), math.cos(a)
    return (-_HALF_STRAIGHT_M + radius * ux, radius * uy, math.atan2(ux, -uy))


def _interior_objects() -> list[dict]:
    """Deterministische Objekte des Piraten-Sportfests (fester Plan, keine Zufallszahlen)."""
    objs: list[dict] = []

    def add(kind: str, x: float, y: float, rot: float = 0.0, scale: float = 1.0, **extra) -> None:
        objs.append({"type": kind, "x": round(x, 2), "y": round(y, 2), "rot": round(rot, 3), "scale": scale, **extra})

    # Mitte: Statue mit Schatzkarte
    add("map_decal", 0.0, 0.0)
    add("monkey_statue_5", 0.0, 0.0, 0.0, 2.5)
    # Gegengerade: gestrandetes Schiff, Palmen mit Hängematte
    add("pirate_ship", -3.0, 19.5, 0.05)
    add("hammock", 26.0, 19.0, 0.1, 1.3)
    add("pirate_npc", 26.0, 19.0, 0.1, 1.3)
    add("palm", -39.0, 17.5, 0.0, 1.0)
    add("palm", -33.0, 22.5, 1.2, 1.0)
    # Zielgerade: Wurfanlage der Piraten
    add("shot_ring", -34.0, -22.0, math.pi)
    for x, y in ((-38.4, -20.4), (-29.8, -23.4), (-35.4, -27.6)):
        add("cannonball_pile", x, y)
    for x, y in ((-33.0, -14.5), (-30.2, -12.8), (-36.4, -11.9), (-34.1, -9.0), (-31.0, -17.5)):
        add("cannonball", x, y)
    add("hammer_cage", -18.0, -19.5, math.pi)
    add("javelin_runway", 2.0, -27.5, math.pi / 2)
    for x, y, r in ((19.0, -24.4, 1.62), (21.3, -27.8, 1.5), (23.6, -25.5, 1.68), (22.2, -30.0, 1.55)):
        add("harpoon", x, y, r)
    for y in (-24.2, -27.4, -30.4):
        add("barrel", 28.6, y, -math.pi / 2, 1.3)
    # Start/Ziel: zwei Kanonen
    add("cannon", 36.2, -30.0, math.pi + 0.3)
    add("cannon", 48.6, -28.2, math.pi - 0.3)
    # Kurve 1: Wassergraben mit Ente, Brett und Kraken
    add("water_pit", _PIT[0], _PIT[1])
    add("duck", _PIT[0] + DUCK_SPOTS[0][0], _PIT[1] + DUCK_SPOTS[0][1], 0.5, 3.0)
    add("plank", _PIT[0] - 9.6, _PIT[1], math.pi / 2)
    add("kraken", _PIT[0] + 5.4, _PIT[1] - 0.6, 0.0)
    add("bottle", 62.8, -7.4, 0.5, 2.2)
    # Kurve 2: Sandgrube als Ausgrabung
    add("sand_pit", -58.0, -3.0)
    add("chest", -59.5, -1.8, 0.8, 1.0, buried=True)
    add("shovel", -54.5, -4.8, 0.6)
    add("shovel", -62.2, -1.0, 2.4)
    add("wheelbarrow", -50.0, 1.8, 1.2)
    for x, y in ((-65.4, -6.6), (-65.4, 0.6), (-58.0, 0.9), (-58.0, -6.9), (-51.2, -6.6), (-51.2, 0.6)):
        add("dig_flag", x, y, 0.4 * x % 3)
    # Rasenrand: Truhen an jeder 100-m-Marke (0, 100, 200, 300)
    for marker in (0, 100, 200, 300):
        x, y, rot = _rim_point(float(marker))
        add("chest", x, y, rot)
    return objs


def lap_path() -> list[list[float]]:
    """Messlinie von Bahn 1 in lokalen Bahnkoordinaten (Mittelpunkt (0, 0), Längsachse x): Start/Ziel am Ostende der
    südlichen Geraden, gegen den Uhrzeigersinn, Punktabstand ca. 1 m, ohne Wiederholung des Starts. Geteilt mit dem
    Stadion auf Klaus Island (H11c, courses/island_network.py)."""
    half_straight = _STRAIGHT_LENGTH_M / 2
    bend_segments = math.ceil(math.pi * _RUNNING_RADIUS_M / _SAMPLE_SPACING_M)
    straight_segments = math.ceil(_STRAIGHT_LENGTH_M / _SAMPLE_SPACING_M)

    # Jeder Abschnitt enthält seinen Anfang, sein Ende folgt mit dem nächsten Abschnitt.
    half_lap = []
    for i in range(bend_segments):
        angle = math.pi * i / bend_segments
        half_lap.append([
            half_straight + _RUNNING_RADIUS_M * math.sin(angle),
            -_RUNNING_RADIUS_M * math.cos(angle),
        ])
    for i in range(straight_segments):
        x = half_straight - _STRAIGHT_LENGTH_M * i / straight_segments
        half_lap.append([x, _RUNNING_RADIUS_M])
    return half_lap + [[-x, -y] for x, y in half_lap]


def interior_objects() -> list[dict]:
    """Objekte des Piraten-Sportfests in lokalen Bahnkoordinaten (öffentliche Fassung von `_interior_objects`)."""
    return _interior_objects()


def generate_track400() -> dict:
    """Liefert einen flachen 3D-Kurs für Bahn 1 gegen den Uhrzeigersinn.

    Start und Ziel liegen am Ostende der südlichen Geraden. Die Maße ergeben
    analytisch rund 400,001 m. Die Sehnen der diskretisierten Kurven sind etwas
    kürzer. Die offizielle Rundendistanz im Kursformat beträgt 400,0 m.
    """
    path = lap_path()

    return {
        "format": FORMAT,
        "version": VERSION,
        "id": "track_400",
        "name": "400-m-Bahn",
        "kind": "track_400",
        "length_m": _LAP_LENGTH_M,
        "closed": True,
        "path": path,
        "elevation": {"mode": "static", "profile": [[0.0, 0.0], [_LAP_LENGTH_M, 0.0]]},
        "scenery": {"theme": "stadium", "seed": 0, "water_level_m": 0.0, "land": [], "objects": _interior_objects()},
        "markers": [{"dist_m": 0.0, "label": "Start/Ziel", "type": "finish"}],
    }
