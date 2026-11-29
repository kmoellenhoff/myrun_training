#!/usr/bin/env python3
# SPDX-License-Identifier: EUPL-1.2
"""Erzeugt den fiktiven Kurs „Klaus Island“ (src/myrun_training/courses/klaus_island.json).

Form: Kreis mit überlagerten Sinusanteilen (Küstenlinie einer Insel), fester Seed, auf genau 10,0 km
(Haversine-Länge des geschlossenen Polygons) skaliert. Nur Standardbibliothek. Aufruf:

    python tools/make_klaus_island.py [--lat 40.20 --lon 8.33] [-o DATEI]

Lage und Prüfung: docs/VIRTUELLER_KURS.md, tools/check_course_location.py."""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

EARTH_R = 6_371_008.8           # mittlerer Erdradius in m; dieselbe Konstante wie in myrun_training.virtual_course
N_POINTS = 240                  # Eckpunkte ohne den Schlusspunkt
TARGET_M = 10_000.0
SEED = 20261129
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "src/myrun_training/courses/klaus_island.json"


def haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(x))


def length(points: list[list[float]]) -> float:
    return sum(haversine(tuple(a), tuple(b)) for a, b in zip(points, points[1:]))


def shape(seed: int = SEED) -> list[tuple[float, float]]:
    """Einheitsform (x, y) um den Ursprung: r(θ) = 1 + Σ a_k·sin(kθ + φ_k), ohne Selbstüberschneidung."""
    rnd = random.Random(seed)
    comps = [(k, rnd.uniform(0.04, 0.16) / math.sqrt(k), rnd.uniform(0, 2 * math.pi)) for k in range(2, 12)]
    out = []
    for i in range(N_POINTS):
        th = 2 * math.pi * i / N_POINTS
        r = 1.0 + sum(a * math.sin(k * th + ph) for k, a, ph in comps)
        r = max(r, 0.35)
        out.append((r * math.cos(th), r * math.sin(th)))
    return out


def build(lat0: float, lon0: float, scale_m: float) -> list[list[float]]:
    coslat = math.cos(math.radians(lat0))
    pts = [[round(lat0 + math.degrees(y * scale_m / EARTH_R), 7),
            round(lon0 + math.degrees(x * scale_m / EARTH_R / coslat), 7)] for x, y in shape()]
    pts.append(list(pts[0]))
    return pts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lat", type=float, default=40.20, help="Mittelpunkt Breite (Standard 40.20)")
    ap.add_argument("--lon", type=float, default=8.33, help="Mittelpunkt Länge (Standard 8.33)")
    ap.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    lo, hi = 100.0, 5000.0
    for _ in range(80):             # Bisektion auf die Skala (Länge wächst monoton mit ihr)
        mid = (lo + hi) / 2
        if length(build(args.lat, args.lon, mid)) < TARGET_M:
            lo = mid
        else:
            hi = mid
    pts = build(args.lat, args.lon, (lo + hi) / 2)
    total = length(pts)
    data = {
        "id": "klaus_island",
        "name": "Klaus Island",
        "description": "Fiktive Insel im westlichen Mittelmeer vor der Westküste Sardiniens (italienische "
                       "Hoheitsgewässer, Zeitzone Europe/Rome). Rundkurs von genau 10,0 km entlang der Küstenlinie.",
        "fictional": True,
        "notice": "Fiktiv: Die Insel gibt es nicht. Die Koordinaten liegen auf offenem Wasser.",
        "length_m": round(total, 3),
        "points": pts,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(pts)} Punkte, {total:.3f} m -> {args.output}")


if __name__ == "__main__":
    main()
