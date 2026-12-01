# SPDX-License-Identifier: EUPL-1.2
"""Nebelinsel: Gelände-Modell (reine Rechenfunktionen, deterministisch).

Küstenlinie aus `courses/islands/nebelinsel.json` (Küstenweg von 9,0 km, gegen den Uhrzeigersinn, Start im Norden am Hafen
Laternenkai). Das Innere ist sanft welliges Land mit einem Hügelrücken im Osten (Leuchtfeuer) und einer Kuppe im Westen
(Mooskapelle); die Höhen der Hügel liegen auf den Kanten des Wegenetzes (`nebel_network.py`), das Gelände schmiegt sich in der
Anzeige (`web/static/3d/nebel.js`) an sie an. Dieselben Zahlen stehen in `scenery.nebel`.

Alle Längen in Metern im lokalen Kurssystem (x Ost, y Nord)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .island3d import geo_to_local

SOURCE = Path(__file__).with_name("islands") / "nebelinsel.json"
LENGTH_M = 9000.0
PATH_POINTS = 2250              # 4 m Abstand

BASE_H = 1.2                    # niedrigste Höhe des Küstenwegs (m über dem Wasser, echte Höhe)
KNOLL_H = 17.0                  # Mooskapelle auf der Kuppe im Wald
HILL_H = 20.0                   # Leuchtfeuer auf der Irrlichthöhe
RELIEF_M = 48.0                 # für die Überhöhung der Anzeige (terrain.js): größter Höhenunterschied der Insel als Maß

# Knoten des Küstenwegs: (id, Index im 4-m-Pfad, Name). Index 0 = Hafen (Start/Ziel).
COAST_NODES = (
    ("n_hafen", 0, "Laternenkai"),
    ("n_wald_ab", 450, "Weggabel Nebelwald"),
    ("n_wald_an", 1000, "Waldausgang"),
    ("n_geisterbucht", 1175, "Geisterbucht"),
    ("n_feuer_ab", 1485, "Weggabel Leuchtfeuer"),
    ("n_feuer_an", 1890, "Feuerpfad-Ausgang"),
)
NODE_INDEX = {n[0]: n[1] for n in COAST_NODES}


@dataclass(frozen=True)
class Hill:
    """Sanfte Kuppe: Gauß-Hügel um (x, y) mit Streuung `sig` und Gipfelhöhe `h_m` (echte Höhe)."""
    id: str
    x: float
    y: float
    sig: float
    h_m: float

    def to_dict(self) -> dict:
        return {"id": self.id, "x": round(self.x, 2), "y": round(self.y, 2), "sig": self.sig, "h_m": self.h_m}


@dataclass(frozen=True)
class Nebel:
    cx: float
    cy: float
    path: tuple[tuple[float, float], ...]

    def node_point(self, node_id: str) -> tuple[float, float]:
        return self.path[NODE_INDEX[node_id] % len(self.path)]


def _area(poly: list[tuple[float, float]]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


@lru_cache(maxsize=1)
def load_base() -> tuple[tuple[float, float], tuple[float, float], tuple[tuple[float, float], ...], Nebel]:
    """(Ursprung = Mitte der GPS-Ausdehnung, Mittelpunkt der Insel, Küstenweg in 4-m-Punkten ohne Wiederholung, Nebel)."""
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
    scale = LENGTH_M / sum(math.dist(a, b) for a, b in zip(closed, closed[1:]))      # Sehnen kürzen minimal: auf genau 9 km strecken
    path = [(x * scale, y * scale) for x, y in path]
    if _area(path) < 0:
        raise ValueError("nebelinsel.json: der Küstenweg muss gegen den Uhrzeigersinn laufen")
    cx, cy = (sum(p[0] for p in path) / len(path), sum(p[1] for p in path) / len(path))
    path_t = tuple(path)
    return origin, (cx, cy), path_t, Nebel(cx, cy, path_t)
