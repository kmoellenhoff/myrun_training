# SPDX-License-Identifier: EUPL-1.2
"""Lagunen-Atoll: Gelände-Modell (reine Rechenfunktionen, deterministisch).

Das Atoll ist ein Ring um eine türkise Lagune: Mittellinie des Ringweges aus `courses/islands/lagunen_atoll.json` (7,0 km,
gegen den Uhrzeigersinn, Start im Osten am Hafen Perlmuttkai), dazu zwei Sandbänke in der Lagune (Stelzenhain in der Mitte,
Seeschwalbenbank nahe am Ring) und ein paar Flachstellen ohne Weg. Die Darstellung (Höhenfunktion des Geländes) steht in
`web/static/3d/lagoon.js` und nutzt dieselben Zahlen aus `scenery.lagoon`.

Alle Längen in Metern im lokalen Kurssystem (x Ost, y Nord)."""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .island3d import geo_to_local

SOURCE = Path(__file__).with_name("islands") / "lagunen_atoll.json"
LENGTH_M = 7000.0
PATH_POINTS = 1750              # 4 m Abstand

BASE_H = 1.0                    # niedrigste Höhe des Ringweges (m über dem Wasser, echte Höhe)
OUT_HALF_M = 62.0               # Landstreifen des Rings: von der Mittellinie nach außen (Strand, Riffkante)
IN_HALF_M = 48.0                # ... und nach innen (Lagunenufer)
FLOOR_M = -2.2                  # Tiefe der Lagune (Sandboden), Meter relativ zum Wasserstand
SANDBAR_H = 1.15                # Höhe der begehbaren Sandbänke (echte Höhe, wie die Wege darauf)

# Knoten des Ringweges: (id, Index im 4-m-Pfad, Name). Index 0 = Hafen (Start/Ziel).
RING_NODES = (
    ("n_hafen", 0, "Perlmuttkai"),
    ("n_bank_ab", 390, "Weggabel Seeschwalbenbank"),
    ("n_bank_an", 510, "Bankausgang"),
    ("n_steg_ab", 924, "Weggabel Stegpfad"),
    ("n_delfin", 1250, "Delfinbucht"),
    ("n_steg_an", 1653, "Stegpfad-Ausgang"),
)
NODE_INDEX = {n[0]: n[1] for n in RING_NODES}
BANK_CENTER_INDEX = 450         # Mitte der Seeschwalbenbank liegt dem Ringpunkt mit diesem Index gegenüber (landeinwärts)
BANK_INLAND_M = 235.0
STELZENHAIN_RX, STELZENHAIN_RY = 150.0, 78.0
BANK_RX, BANK_RY = 122.0, 64.0
SHOAL_COUNT = 16


@dataclass(frozen=True)
class Sandbar:
    """Ellipse um (x, y) mit Halbachsen rx (entlang `rot`) und ry; `h_m` = echte Höhe der Oberfläche; `walk` = Weg darauf."""
    id: str
    name: str
    x: float
    y: float
    rx: float
    ry: float
    rot: float
    h_m: float
    walk: bool

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "x": round(self.x, 2), "y": round(self.y, 2), "rx": round(self.rx, 2),
                "ry": round(self.ry, 2), "rot": round(self.rot, 4), "h_m": self.h_m, "walk": self.walk}

    def local(self, x: float, y: float) -> tuple[float, float]:
        """Punkt im Bezugssystem der Sandbank (u entlang rot, v links davon)."""
        dx, dy = x - self.x, y - self.y
        c, s = math.cos(self.rot), math.sin(self.rot)
        return dx * c + dy * s, -dx * s + dy * c

    def world(self, u: float, v: float) -> tuple[float, float]:
        c, s = math.cos(self.rot), math.sin(self.rot)
        return self.x + u * c - v * s, self.y + u * s + v * c


@dataclass(frozen=True)
class Atoll:
    cx: float
    cy: float
    path: tuple[tuple[float, float], ...]
    sandbars: tuple[Sandbar, ...]
    shoals: tuple[Sandbar, ...]

    def node_point(self, node_id: str) -> tuple[float, float]:
        return self.path[NODE_INDEX[node_id] % len(self.path)]

    def inward(self, index: int) -> tuple[float, float]:
        """Einheitsvektor zur Lagune (linke Seite der Laufrichtung, der Ring läuft gegen den Uhrzeigersinn)."""
        a, b = self.path[(index - 1) % len(self.path)], self.path[(index + 1) % len(self.path)]
        n = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        return -(b[1] - a[1]) / n, (b[0] - a[0]) / n

    def tangent(self, index: int) -> tuple[float, float]:
        a, b = self.path[(index - 1) % len(self.path)], self.path[(index + 1) % len(self.path)]
        n = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        return (b[0] - a[0]) / n, (b[1] - a[1]) / n


def _area(poly: list[tuple[float, float]]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


def make_shoals(atoll: Atoll, decks: list[list[tuple[float, float]]]) -> tuple[Sandbar, ...]:
    """Flachstellen ohne Weg (helle Sandbänke dicht unter oder knapp über der Wasserfläche), fester Seed. Sie halten Abstand
    zu den Stegen, den Sandbänken und dem Ring."""
    rng = random.Random(1202)
    out: list[Sandbar] = []
    ring = atoll.path
    angles = [math.atan2(y - atoll.cy, x - atoll.cx) for x, y in ring]
    radii = [math.hypot(x - atoll.cx, y - atoll.cy) for x, y in ring]
    tries = 0
    while len(out) < SHOAL_COUNT and tries < 4000:
        tries += 1
        th = rng.uniform(-math.pi, math.pi)
        k = min(range(0, len(ring), 5), key=lambda i: abs((angles[i] - th + math.pi) % (2 * math.pi) - math.pi))
        r = rng.uniform(0.2, 0.66) * radii[k]                       # in Richtung th liegt der Ring bei radii[k]
        x, y = atoll.cx + r * math.cos(th), atoll.cy + r * math.sin(th)
        rx, ry = rng.uniform(40.0, 130.0), rng.uniform(24.0, 60.0)
        reach = max(rx, ry) + 36.0
        if any(math.hypot(x - s.x, y - s.y) < reach + max(s.rx, s.ry) for s in (*atoll.sandbars, *out)):
            continue
        if any(math.hypot(x - px, y - py) < reach for deck in decks for px, py in deck):
            continue
        out.append(Sandbar(f"flach_{len(out) + 1}", "Flachstelle", x, y, rx, ry, rng.uniform(0, math.pi),
                           rng.choice((0.35, 0.35, -0.45)), False))
    return tuple(out)


@lru_cache(maxsize=1)
def load_base() -> tuple[tuple[float, float], tuple[float, float], tuple[tuple[float, float], ...], Atoll]:
    """(Ursprung = Mitte der GPS-Ausdehnung, Mittelpunkt der Lagune, Ringweg in 4-m-Punkten ohne Wiederholung, Atoll)."""
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    points = data["points"]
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
    for i in range(PATH_POINTS):
        target = total * i / PATH_POINTS
        while cumulative[j + 1] < target:
            j += 1
        a, b = ring[j], ring[j + 1]
        f = (target - cumulative[j]) / (cumulative[j + 1] - cumulative[j])
        path.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    closed = path + [path[0]]
    scale = LENGTH_M / sum(math.dist(a, b) for a, b in zip(closed, closed[1:]))      # Sehnen kürzen minimal: auf genau 7 km strecken
    path = [(x * scale, y * scale) for x, y in path]
    if _area(path) < 0:
        raise ValueError("lagunen_atoll.json: der Ring muss gegen den Uhrzeigersinn laufen")
    cx, cy = (sum(p[0] for p in path) / len(path), sum(p[1] for p in path) / len(path))
    path_t = tuple(path)
    proto = Atoll(cx, cy, path_t, (), ())
    # Stelzenhain: Mitte der Sehne zwischen Stegpfad-Beginn und -Ausgang, Längsachse entlang der Sehne
    pa, pb = proto.node_point("n_steg_ab"), proto.node_point("n_steg_an")
    chord = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
    stelzen = Sandbar("stelzenhain", "Stelzenhain", (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2, STELZENHAIN_RX, STELZENHAIN_RY,
                      chord, SANDBAR_H, True)
    # Seeschwalbenbank: nahe am Ring, dem Ringpunkt BANK_CENTER_INDEX gegenüber, Längsachse tangential
    px, py = path[BANK_CENTER_INDEX]
    nx, ny = proto.inward(BANK_CENTER_INDEX)
    tx, ty = proto.tangent(BANK_CENTER_INDEX)
    bank = Sandbar("seeschwalbenbank", "Seeschwalbenbank", px + nx * BANK_INLAND_M, py + ny * BANK_INLAND_M, BANK_RX, BANK_RY,
                   math.atan2(ty, tx), SANDBAR_H, True)
    return origin, (cx, cy), path_t, Atoll(cx, cy, path_t, (stelzen, bank), ())
