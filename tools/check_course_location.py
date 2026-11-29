#!/usr/bin/env python3
# SPDX-License-Identifier: EUPL-1.2
"""Prüft offline die Lage eines virtuellen Kurses (Standard: klaus_island).

Nur zur Prüfung, keine Projektabhängigkeit - in einer eigenen venv installieren:

    python3 -m venv /tmp/coursecheck && /tmp/coursecheck/bin/pip install global-land-mask timezonefinder
    /tmp/coursecheck/bin/python tools/check_course_location.py [KURS_ID] [--min-km 3] [--zone Europe/Rome]

Prüfungen: (1) jeder Kurspunkt liegt auf Wasser, (2) im Umkreis von --min-km um jeden Kurspunkt (Ringe alle 0,5 km,
24 Richtungen) liegt kein Land, (3) Abstand der Kurspunkte zum nächsten Land (Ringsuche bis 40 km), (4) Zeitzone
aller Punkte. Auflösung von global-land-mask: rund 1 km - deshalb sollte der Kurs deutlich mehr als --min-km vom Land
entfernt liegen. Exit-Code 0 = alles bestanden, 1 = Verstoß, 2 = Pakete fehlen."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

try:
    from global_land_mask import globe
    from timezonefinder import TimezoneFinder
except ImportError as e:
    print(f"Pakete fehlen ({e.name}). Installation nur für die Prüfung, in einer eigenen venv:\n"
          "  python3 -m venv /tmp/coursecheck && /tmp/coursecheck/bin/pip install global-land-mask timezonefinder\n"
          "  /tmp/coursecheck/bin/python tools/check_course_location.py", file=sys.stderr)
    sys.exit(2)

from myrun_training.virtual_course import EARTH_R, CourseError, load_course      # noqa: E402

BEARINGS = 24


def offset(lat: float, lon: float, dist_m: float, bearing_deg: float) -> tuple[float, float]:
    b, d = math.radians(bearing_deg), dist_m / EARTH_R
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 540) % 360 - 180


def land_distance_km(lat: float, lon: float, limit_km: float, step_km: float = 0.5) -> float | None:
    """Kleinster Ring-Radius, auf dem Land liegt (None: bis limit_km kein Land)."""
    r = step_km
    while r <= limit_km + 1e-9:
        for i in range(BEARINGS):
            la, lo = offset(lat, lon, r * 1000, i * 360 / BEARINGS)
            if globe.is_land(la, lo):
                return r
        r += step_km
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("course", nargs="?", default="klaus_island")
    ap.add_argument("--min-km", type=float, default=3.0, help="Mindestabstand zum Land (Standard 3)")
    ap.add_argument("--zone", default="Europe/Rome", help="erwartete Zeitzone (Standard Europe/Rome)")
    ap.add_argument("--search-km", type=float, default=40.0, help="Suchradius für den Küstenabstand (Standard 40)")
    args = ap.parse_args()
    try:
        course = load_course(args.course)
    except CourseError as e:
        print(e, file=sys.stderr)
        return 1
    pts = course.points
    print(f"Kurs {course.id}: {len(pts)} Punkte, Länge {course.length_m:.1f} m")
    ok = True

    on_land = [p for p in pts if globe.is_land(*p)]
    print(f"1. Wasser: {len(pts) - len(on_land)} von {len(pts)} Punkten auf Wasser" + ("" if not on_land else " - FEHLER"))
    ok &= not on_land

    near = []
    for p in pts:
        d = land_distance_km(*p, limit_km=args.min_km)
        if d is not None:
            near.append((p, d))
    print(f"2. Mindestabstand {args.min_km:g} km: " + ("kein Land im Umkreis aller Punkte" if not near else
          f"FEHLER, Land bei {len(near)} Punkten, z. B. {near[0][0]} in {near[0][1]:g} km"))
    ok &= not near

    dists = [land_distance_km(*p, limit_km=args.search_km) for p in pts[::6] + [pts[0]]]
    known = [d for d in dists if d is not None]
    lat_c = sum(p[0] for p in pts) / len(pts)
    lon_c = sum(p[1] for p in pts) / len(pts)
    dc = land_distance_km(lat_c, lon_c, args.search_km)
    print(f"3. Küstenabstand (Ringe 0,5 km, {BEARINGS} Richtungen): Mittelpunkt {lat_c:.4f}, {lon_c:.4f}: "
          f"{'> ' + format(args.search_km, 'g') if dc is None else '~' + format(dc, 'g')} km; "
          f"näheste Kurspunkte (jeder 6.): ~{min(known) if known else '> ' + format(args.search_km, 'g')} km")

    tf = TimezoneFinder()
    zones = {}
    for p in pts:
        zones.setdefault(tf.timezone_at(lat=p[0], lng=p[1]), 0)
        zones[tf.timezone_at(lat=p[0], lng=p[1])] += 1
    bad = {z: n for z, n in zones.items() if z != args.zone}
    print(f"4. Zeitzone: {zones}" + (f" - FEHLER, erwartet {args.zone}" if bad else f" - alle {args.zone}"))
    ok &= not bad

    print("Ergebnis:", "bestanden" if ok else "NICHT bestanden")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
