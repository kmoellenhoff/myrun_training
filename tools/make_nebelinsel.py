#!/usr/bin/env python3
# SPDX-License-Identifier: EUPL-1.2
"""Erzeugt die Küstenlinie der fiktiven „Nebelinsel“ (src/myrun_training/courses/islands/nebelinsel.json).

Form: längliche, leicht unregelmäßige Insel (Ellipse mit sanften Sinusanteilen, einer Landzunge im Osten und einer Bucht im
Süden, fester Seed). Die Mittellinie des Küstenwegs ist auf genau 9,0 km skaliert, der Start (Hafen Laternenkai) liegt an der
Nordseite und schaut zu Klaus Island: Die Nebelinsel liegt auf dem Meer südlich von Klaus Island (Zeitzone Europe/Rome), der
Anleger am Laternenkai rund 2,3 km vom Anleger an der Südküste von Klaus Island (Wrackstrand) entfernt. Geprüft mit
`tools/check_course_location.py --island nebelinsel`. Nur Standardbibliothek. Aufruf:

    python tools/make_nebelinsel.py [--lat 40.1553 --lon 8.3385] [-o DATEI]

Die Datei liegt bewusst nicht unter `courses/*.json` (das sind die virtuellen GPS-Kurse der Nutzer), sondern unter
`courses/islands/`."""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

EARTH_R = 6_371_008.8           # wie myrun_training.virtual_course
N_POINTS = 300                  # Eckpunkte ohne den Schlusspunkt
TARGET_M = 9_000.0
SEED = 20261203
START_ANGLE = 1.62              # Start (Hafen) an der Nordseite; der Küstenweg läuft gegen den Uhrzeigersinn
ASPECT = (1.30, 1.0)            # Ellipse: Halbachsen-Verhältnis (Ost-West länger als Nord-Süd)
DEFAULT_LAT, DEFAULT_LON = 40.1553, 8.3385
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "src/myrun_training/courses/islands/nebelinsel.json"


def haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(x))


def length(points: list[list[float]]) -> float:
    return sum(haversine(tuple(a), tuple(b)) for a, b in zip(points, points[1:]))


def _bump(th: float, center: float, width: float, amp: float) -> float:
    d = (th - center + math.pi) % (2 * math.pi) - math.pi
    return amp * math.exp(-0.5 * (d / width) ** 2)


def shape(seed: int = SEED) -> list[tuple[float, float]]:
    """Einheitsform (x, y) um den Mittelpunkt: Ellipse mal (1 + Σ a_k·sin(kθ + φ_k)) mit einer Landzunge (Osten, Winkel 0,2) und einer
    Bucht (Süden, Winkel 4,75, die „Geisterbucht“); sanfte Buchten, keine Spitzen."""
    rnd = random.Random(seed)
    comps = [(k, rnd.uniform(0.012, 0.03) / math.sqrt(k / 2), rnd.uniform(0, 2 * math.pi)) for k in range(2, 9)]
    out = []
    for i in range(N_POINTS):
        th = START_ANGLE + 2 * math.pi * i / N_POINTS
        r = 1.0 + sum(a * math.sin(k * th + ph) for k, a, ph in comps)
        r += _bump(th, 0.20, 0.20, 0.17) - _bump(th, 4.75, 0.19, 0.19)
        out.append((ASPECT[0] * r * math.cos(th), ASPECT[1] * r * math.sin(th)))
    return out


def build(lat0: float, lon0: float, scale_m: float) -> list[list[float]]:
    coslat = math.cos(math.radians(lat0))
    pts = [[round(lat0 + math.degrees(y * scale_m / EARTH_R), 7),
            round(lon0 + math.degrees(x * scale_m / EARTH_R / coslat), 7)] for x, y in shape()]
    pts.append(list(pts[0]))
    return pts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lat", type=float, default=DEFAULT_LAT, help=f"Mittelpunkt Breite (Standard {DEFAULT_LAT})")
    ap.add_argument("--lon", type=float, default=DEFAULT_LON, help=f"Mittelpunkt Länge (Standard {DEFAULT_LON})")
    ap.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    lo, hi = 100.0, 6000.0
    for _ in range(80):             # Bisektion auf die Skala (Länge wächst monoton mit ihr)
        mid = (lo + hi) / 2
        if length(build(args.lat, args.lon, mid)) < TARGET_M:
            lo = mid
        else:
            hi = mid
    pts = build(args.lat, args.lon, (lo + hi) / 2)
    total = length(pts)
    data = {
        "id": "nebelinsel",
        "name": "Nebelinsel",
        "description": "Fiktive Insel im westlichen Mittelmeer vor der Westküste Sardiniens (italienische Hoheitsgewässer, "
                       "Zeitzone Europe/Rome), rund 2 km südlich von Klaus Island. Küstenweg von 9,0 km durch Nacht und Nebel "
                       "mit Glühwürmchenwald, Leuchtfeuer und Geisterbucht; mit Klaus Island durch das Nebelboot verbunden.",
        "fictional": True,
        "notice": "Fiktiv: Die Insel gibt es nicht. Die Koordinaten liegen auf offenem Wasser.",
        "length_m": round(total, 3),
        "center": [args.lat, args.lon],
        "points": pts,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(pts)} Punkte, {total:.3f} m -> {args.output}")


if __name__ == "__main__":
    main()
