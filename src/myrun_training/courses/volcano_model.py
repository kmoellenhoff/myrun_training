# SPDX-License-Identifier: EUPL-1.2
"""H16b: Gelände-Modell der Vulkaninsel (reine Rechenfunktionen, deterministisch).

Die Insel ist ein Kegel um den Krater: Küstenlinie aus `courses/islands/vulkaninsel.json` (Küstenrunde von 7,0 km), der
Kegel steigt konkav (flacher Fuß, steiler Gipfel) von der Küste zur Kraterkante (205 m) und fällt dann in die Schüssel mit
dem Lavasee (150 m) ab. Dieselbe Formel steht in `web/static/3d/volcano.js` (Darstellung); die Wege (Serpentinen) sind
maßgeblich für die Steigungen, das Gelände schmiegt sich in der Anzeige an sie an.

Alle Längen in Metern im lokalen Kurssystem (x Ost, y Nord)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .island3d import geo_to_local

SOURCE = Path(__file__).with_name("islands") / "vulkaninsel.json"
LENGTH_M = 7000.0
PATH_POINTS = 1750              # 4 m Abstand
RADII_COUNT = 72                # Küstenradius je 5 Grad

BASE_H = 1.5                    # Höhe der Küstenlinie (Wegniveau am Wasser)
RIM_R = 235.0                   # Radius der Kraterkante
RIM_H = 205.0                   # Höhe der Kraterkante über dem Meer
FLOOR_H = 150.0                 # Höhe des Kraterbodens (Lavasee)
CONE_EXP = 1.35                 # Kegelprofil u**EXP (u = 0 an der Küste, 1 an der Kante): steiler zum Gipfel


def _smoothstep(a: float, b: float, x: float) -> float:
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


@dataclass(frozen=True)
class Volcano:
    """Kegel um (cx, cy); `radii[k]` = Küstenradius beim Winkel k·5° (gegen den Uhrzeigersinn ab Ost)."""
    cx: float
    cy: float
    radii: tuple[float, ...]
    rim_r: float = RIM_R
    rim_h: float = RIM_H
    floor_h: float = FLOOR_H
    base_h: float = BASE_H
    exp: float = CONE_EXP

    def polar(self, x: float, y: float) -> tuple[float, float]:
        dx, dy = x - self.cx, y - self.cy
        return math.hypot(dx, dy), math.atan2(dy, dx) % (2 * math.pi)

    def point(self, theta: float, r: float) -> tuple[float, float]:
        return self.cx + r * math.cos(theta), self.cy + r * math.sin(theta)

    def coast_radius(self, theta: float) -> float:
        n = len(self.radii)
        f = (theta % (2 * math.pi)) / (2 * math.pi) * n
        i = int(f) % n
        t = f - int(f)
        return self.radii[i] + (self.radii[(i + 1) % n] - self.radii[i]) * t

    def cone_height(self, r: float, theta: float) -> float:
        """Höhe des Kegels (ohne Wege) im Abstand r vom Kraterzentrum beim Winkel theta."""
        if r <= self.rim_r:
            t = r / self.rim_r
            return self.floor_h + (self.rim_h - self.floor_h) * _smoothstep(0.30, 0.95, t)
        rc = self.coast_radius(theta)
        u = min(1.0, max(0.0, (rc - r) / (rc - self.rim_r)))
        return self.base_h + (self.rim_h - self.base_h) * u ** self.exp

    def height(self, x: float, y: float) -> float:
        r, theta = self.polar(x, y)
        return self.cone_height(r, theta)

    def radius_at_height(self, h: float, theta: float) -> float:
        """Umkehrung von `cone_height` auf dem Hang (r ≥ Kantenradius)."""
        rc = self.coast_radius(theta)
        u = (min(self.rim_h, max(self.base_h, h)) - self.base_h) / (self.rim_h - self.base_h)
        return rc - (u ** (1.0 / self.exp)) * (rc - self.rim_r)

    def to_dict(self) -> dict:
        return {"cx": round(self.cx, 3), "cy": round(self.cy, 3), "rim_r": self.rim_r, "rim_h": self.rim_h,
                "floor_h": self.floor_h, "base_h": self.base_h, "exp": self.exp,
                "radii": [round(r, 2) for r in self.radii]}


@lru_cache(maxsize=1)
def load_base() -> tuple[tuple[float, float], tuple[float, float], tuple[tuple[float, float], ...], Volcano]:
    """(Ursprung = Mitte der GPS-Ausdehnung, Kraterzentrum, Küstenweg in 4-m-Punkten ohne Wiederholung, Volcano)."""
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
    crater = geo_to_local(*data["crater"], *origin)
    crater = (crater[0] * scale, crater[1] * scale)
    # Küstenradius je 5 Grad: Strahl vom Kraterzentrum, weitester Schnitt mit dem Küstenpolygon
    radii = []
    for k in range(RADII_COUNT):
        ang = 2 * math.pi * k / RADII_COUNT
        dx, dy = math.cos(ang), math.sin(ang)
        best = 0.0
        for a, b in zip(path, path[1:] + path[:1]):
            ex, ey = b[0] - a[0], b[1] - a[1]
            den = dx * ey - dy * ex
            if abs(den) < 1e-12:
                continue
            ax, ay = a[0] - crater[0], a[1] - crater[1]
            t = (ax * ey - ay * ex) / den
            s = (ax * dy - ay * dx) / den
            if t > 0 and 0 <= s <= 1:
                best = max(best, t)
        radii.append(best)
    return origin, crater, tuple(path), Volcano(crater[0], crater[1], tuple(radii))
