#!/usr/bin/env python3
# SPDX-License-Identifier: EUPL-1.2
"""Prüft offline die Lage eines virtuellen Kurses (Standard: klaus_island).

Nur zur Prüfung, keine Projektabhängigkeit - in einer eigenen venv installieren:

    python3 -m venv /tmp/coursecheck && /tmp/coursecheck/bin/pip install global-land-mask timezonefinder
    /tmp/coursecheck/bin/python tools/check_course_location.py [KURS_ID] [--min-km 3] [--zone Europe/Rome]
    /tmp/coursecheck/bin/python tools/check_course_location.py --island vulkaninsel [--min-gap-km 5]      # H16b
    /tmp/coursecheck/bin/python tools/check_course_location.py --island lagunen_atoll                    # Lagunen-Atoll (Brücke)
    /tmp/coursecheck/bin/python tools/check_course_location.py --island nebelinsel                      # Nebelinsel (Nebelboot)
    /tmp/coursecheck/bin/python tools/check_course_location.py --ferry [--max-bridge-km 3]               # alle Überfahrten

Prüfungen: (1) jeder Kurspunkt liegt auf Wasser, (2) im Umkreis von --min-km um jeden Kurspunkt (Ringe alle 0,5 km,
24 Richtungen) liegt kein Land, (3) Abstand der Kurspunkte zum nächsten Land (Ringsuche bis 40 km), (4) Zeitzone
aller Punkte. `--island ID` (H16b) prüft eine 3D-Insel aus dem Katalog (courses/catalog.py) mit allen Punkten ihres Wegenetzes
(Küste, Serpentinen, Kraterrand, Lavafeld, Anleger, Wahrzeichen; beim Atoll Ring, Stege, Sandbänke): Wasser, Abstand zum Land,
Abstand zu Klaus Island (`--min-gap-km`; Standard 5 km, beim Lagunen-Atoll und der Nebelinsel 1 km, weil sie per Brücke bzw. Nebelboot nah bei Klaus Island liegen) und zu
den anderen Inseln (mindestens 5 km, kein Überlappen), Zeitzone. Die Prüfung `--ferry` meldet je Überfahrt die Luftlinie der GPS-Lagen der
Anleger und prüft, dass Brücken und Nebelboot höchstens `--max-bridge-km` (Standard 3) lang sind (kleiner GPS-Sprung). Auflösung von global-land-mask: rund 1 km - deshalb sollte der Kurs deutlich mehr als --min-km vom Land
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
NEAR_ISLANDS = ("lagunen_atoll", "nebelinsel")      # Inseln, die per Brücke bzw. Nebelboot dicht an Klaus Island liegen (kleiner Mindestabstand)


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


def check_geo_box(args) -> int:
    """H10: Prüft die Wasserfläche für erzeugte 3D-Strecken (courses/geomap.py): Rechteck um den Ankerpunkt
    (±GEO_HALF_M) sowie die abgebildeten Punkte der größten Strecken (42-km-Workout, 50-km-Runde, Bahn, Insel)."""
    from myrun_training.courses.geomap import GEO_HALF_M, anchor, build_geo_track, course_from_choice
    from myrun_training.courses.island3d import local_to_geo
    a_lat, a_lon = anchor()
    half = GEO_HALF_M
    print(f"3D-Wasserfläche: Anker {a_lat:.5f}, {a_lon:.5f}, Rechteck ±{half / 1000:g} km ({2 * half / 1000:g} x {2 * half / 1000:g} km)")
    ok = True
    n = int(2 * half / 500)
    grid = [local_to_geo(-half + 2 * half * i / n, -half + 2 * half * j / n, a_lat, a_lon)
            for i in range(n + 1) for j in range(n + 1)]
    land = [p for p in grid if globe.is_land(*p)]
    print(f"1. Wasser: {len(grid) - len(land)} von {len(grid)} Gitterpunkten (alle 0,5 km) auf Wasser" + ("" if not land else " - FEHLER"))
    ok &= not land
    edge = [local_to_geo(x, y, a_lat, a_lon) for x in (-half, 0, half) for y in (-half, 0, half) if (x, y) != (0, 0)]
    near = [(p, land_distance_km(*p, limit_km=args.min_km)) for p in edge]
    near = [(p, d) for p, d in near if d is not None]
    print(f"2. Abstand zum Land >= {args.min_km:g} km an Ecken und Kantenmitten: " + ("bestanden" if not near else f"FEHLER {near[0]}"))
    ok &= not near
    tf = TimezoneFinder()
    zones = {}
    for p in grid[::5]:
        z = tf.timezone_at(lat=p[0], lng=p[1])
        zones[z] = zones.get(z, 0) + 1
    bad = {z: c for z, c in zones.items() if z != args.zone}
    print(f"3. Zeitzone im Rechteck: {zones}" + (f" - FEHLER, erwartet {args.zone}" if bad else f" - alle {args.zone}"))
    ok &= not bad
    cases = [("workout_generated", 42_000.0), ("workout_generated", 8_000.0), ("loop_adapted", 50_000.0),
             ("loop_adapted", 5_000.0), ("track_400", 400.0), ("island_fixed", 10_000.0)]
    for kind, length in cases:
        c = course_from_choice({"kind": kind, "length_m": length})
        g = build_geo_track(c)
        pts = [g.local_to_geo(x, y) for x, y in c["path"]]
        wet = sum(1 for q in pts if not globe.is_land(*q))
        inside = all(abs(g.geo_to_local(*q)[0] - g.center[0]) * g.scale <= half + 1 and
                     abs(g.geo_to_local(*q)[1] - g.center[1]) * g.scale <= half + 1 for q in pts) if not g.uses_course_geo else True
        zs = {tf.timezone_at(lat=q[0], lng=q[1]) for q in pts[::max(1, len(pts) // 60)]}
        good = wet == len(pts) and inside and zs <= {args.zone}
        print(f"4. {kind} {length / 1000:g} km: {wet}/{len(pts)} Punkte Wasser, Maßstab {g.scale:.3f}, "
              f"im Rechteck: {inside}, Zeitzonen {sorted(zs)}" + ("" if good else " - FEHLER"))
        ok &= good
    print("Ergebnis:", "bestanden" if ok else "NICHT bestanden")
    return 0 if ok else 1


def island_points(course: dict) -> list[tuple[float, float]]:
    """Alle GPS-Punkte einer 3D-Insel (Küstenweg, alle Kanten des Wegenetzes, Knoten, Objekte, Landumriss)."""
    from myrun_training.courses.geomap import build_geo_track
    g = build_geo_track(course)
    local = [tuple(p) for p in course["path"]]
    net = course.get("network") or {}
    local += [tuple(p) for e in net.get("edges", []) for p in e["path"]]
    local += [(n["x"], n["y"]) for n in net.get("nodes", [])]
    sc = course.get("scenery") or {}
    local += [(o["x"], o["y"]) for o in sc.get("objects", [])]
    local += [tuple(p) for p in sc.get("land", [])]
    return [g.local_to_geo(x, y) for x, y in local]


def check_island(args) -> int:
    """H16b: Lage einer 3D-Insel (Katalog-ID) auf dem Meer vor Sardinien, Abstand zum Land und zu Klaus Island."""
    import numpy as np
    from myrun_training.courses import catalog
    from myrun_training.virtual_course import haversine_m
    course = catalog.get_course(args.island)
    pts = island_points(course)
    print(f"Insel {course['id']}: {len(pts)} Punkte (Küste, Wegenetz, Knoten, Objekte, Umriss), Küstenrunde {course['length_m']:.0f} m")
    ok = True
    lat, lon = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    wet = int(np.count_nonzero(~globe.is_land(lat, lon)))
    print(f"1. Wasser: {wet} von {len(pts)} Punkten auf Wasser" + ("" if wet == len(pts) else " - FEHLER"))
    ok &= wet == len(pts)
    sample = pts[::max(1, len(pts) // 80)] + [(float(lat.min()), float(lon.min())), (float(lat.max()), float(lon.max())),
                                                (float(lat.min()), float(lon.max())), (float(lat.max()), float(lon.min()))]
    near = [(p, d) for p in sample for d in [land_distance_km(*p, limit_km=args.min_km)] if d is not None]
    print(f"2. Mindestabstand {args.min_km:g} km zum Land (alle {len(sample)} Stichprobenpunkte, Ringe 0,5 km): "
          + ("kein Land im Umkreis" if not near else f"FEHLER, Land bei {near[0][0]} in {near[0][1]:g} km"))
    ok &= not near
    center = (float(lat.mean()), float(lon.mean()))
    dc = land_distance_km(*center, limit_km=args.search_km)
    print(f"3. Küstenabstand Mittelpunkt {center[0]:.4f}, {center[1]:.4f}: {'> ' + format(args.search_km, 'g') if dc is None else '~' + format(dc, 'g')} km")
    if args.island != "klaus_island":
        near_isle = args.island in NEAR_ISLANDS
        gap_limit = args.min_gap_km if args.min_gap_km is not None else (1.0 if near_isle else 5.0)
        for name in [i for i in catalog.ISLANDS if i != args.island]:
            other = island_points(catalog.get_course(name))
            gap = min(haversine_m(p, q) for p in pts[::6] for q in other[::6]) / 1000
            limit = gap_limit if name == "klaus_island" else 5.0
            print(f"4. Abstand zu {name} (nächste Punkte): {gap:.1f} km (mindestens {limit:g} km, kein Überlappen)"
                  + ("" if gap >= limit else " - FEHLER"))
            ok &= gap >= limit
            print(f"   Entfernung der Mittelpunkte: {haversine_m(center, (sum(p[0] for p in other) / len(other), sum(p[1] for p in other) / len(other))) / 1000:.1f} km")
    tf = TimezoneFinder()
    zones: dict = {}
    for p in pts[::max(1, len(pts) // 120)]:
        z = tf.timezone_at(lat=p[0], lng=p[1])
        zones[z] = zones.get(z, 0) + 1
    bad = {z: n for z, n in zones.items() if z != args.zone}
    print(f"5. Zeitzone: {zones}" + (f" - FEHLER, erwartet {args.zone}" if bad else f" - alle {args.zone}"))
    ok &= not bad
    print("Ergebnis:", "bestanden" if ok else "NICHT bestanden")
    return 0 if ok else 1


def check_ferry(args) -> int:
    """H16a: Überfahrtlinien des Klaus-Archipels (gerade Linie zwischen den GPS-Lagen der Anleger) über Wasser, mit Abstand zum Land;
    Brücken (Stil `bridge`) und das Nebelboot (Stil `lantern`) höchstens `--max-bridge-km` lang (kleiner GPS-Sprung der Überfahrt)."""
    import numpy as np
    from myrun_training.courses import archipelago, catalog
    from myrun_training.courses.geomap import build_geo_track
    from myrun_training.virtual_course import haversine_m

    def node_geo(island: str, node_id: str) -> tuple[float, float]:
        course = catalog.get_course(archipelago.extended_id(catalog.ISLANDS[island]["scenery"]))
        node = next(n for n in course["network"]["nodes"] if n["id"] == node_id)
        return build_geo_track(course).local_to_geo(float(node["x"]), float(node["y"]))

    ok = True
    for t in archipelago.TRANSFERS:
        a, b = node_geo(t["from_course"], t["from_node"]), node_geo(t["to_course"], t["to_node"])
        n = max(2, int(haversine_m(a, b) / 100))
        lat = np.linspace(a[0], b[0], n)
        lon = np.linspace(a[1], b[1], n)
        wet = int(np.count_nonzero(~globe.is_land(lat, lon)))
        near = [(float(la), float(lo)) for la, lo in zip(lat[::5], lon[::5]) if land_distance_km(float(la), float(lo), limit_km=args.min_km) is not None]
        km = haversine_m(a, b) / 1000
        too_long = t["style"] in ("bridge", "lantern") and km > args.max_bridge_km
        print(f"{t['id']} ({t['style']}): {km:.1f} km, Wasser {wet} von {n} Punkten" + ("" if wet == n else " - FEHLER")
              + ("; Land im Umkreis bei " + str(near[0]) + " - FEHLER" if near else f"; kein Land im {args.min_km:g}-km-Umkreis")
              + (f"; Brücke länger als {args.max_bridge_km:g} km - FEHLER" if too_long else ""))
        ok &= wet == n and not near and not too_long
    print("Ergebnis:", "bestanden" if ok else "NICHT bestanden")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--island", help="H16b: 3D-Insel aus dem Katalog prüfen (z. B. vulkaninsel)")
    ap.add_argument("--min-gap-km", type=float, default=None, help="Mindestabstand zu Klaus Island bei --island (Standard 5, Lagunen-Atoll und Nebelinsel 1)")
    ap.add_argument("--max-bridge-km", type=float, default=3.0, help="größte Luftlinie einer Brücke bei --ferry (Standard 3)")
    ap.add_argument("--ferry", action="store_true", help="H16a: Fährlinien des Archipels (Anleger zu Anleger) auf Wasser prüfen")
    ap.add_argument("--geo-box", action="store_true", help="H10: Wasserfläche für erzeugte 3D-Strecken prüfen")
    ap.add_argument("course", nargs="?", default="klaus_island")
    ap.add_argument("--min-km", type=float, default=3.0, help="Mindestabstand zum Land (Standard 3)")
    ap.add_argument("--zone", default="Europe/Rome", help="erwartete Zeitzone (Standard Europe/Rome)")
    ap.add_argument("--search-km", type=float, default=40.0, help="Suchradius für den Küstenabstand (Standard 40)")
    args = ap.parse_args()
    if args.ferry:
        return check_ferry(args)
    if args.geo_box:
        return check_geo_box(args)
    if args.island:
        return check_island(args)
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
