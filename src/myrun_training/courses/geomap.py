# SPDX-License-Identifier: EUPL-1.2
"""H10: Abbildung der Lage auf einem 3D-Kurs (lokale Meter) auf reale GPS-Koordinaten für die FIT-Datei.

Alle Positionen liegen auf der Meeresfläche um Klaus Island (westliches Mittelmeer vor Sardinien, Zeitzone
Europe/Rome), siehe docs/3D.md Abschnitt H10:

- Kurse mit `geo` (Klaus Island fest/folgt Band): `island3d.local_to_geo` mit dem Ursprung des Kurses.
- Alle anderen (erzeugte Küstenstrecken, 400-m-Bahn): Der Mittelpunkt der Wegausdehnung wird auf den festen
  Ankerpunkt `ANCHOR` gelegt; reicht die Ausdehnung über die geprüfte Wasserfläche (±`GEO_HALF_M`) hinaus, wird die
  Strecke gleichmäßig verkleinert (Form bleibt, Streckenlänge im GPS wird kürzer als die gelaufene Distanz; die
  Distanz der FIT-Records bleibt davon unberührt).

Die Lage wird nach Bogenlänge auf dem Weg abgebildet (`progress_m / length_m` mal Weglänge). Das Modul kennt kein
Netzwerk und keine Zugangsdaten."""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from functools import lru_cache

from ..virtual_course import haversine_m
from .island3d import geo_to_local, local_to_geo
from .network import RouteGeometry
from .scene3d import distance_position

# Geprüfte Wasserfläche (tools/check_course_location.py --geo-box): Rechteck um den Ankerpunkt, Halbkantenlänge.
# Das Land liegt frühestens bei ~12 km (Radius) bzw. in einem Quadrat von ±10 km ist es Wasser; ±7 km lässt
# 3 km Reserve zum Land (Auflösung der Landmaske rund 1 km).
GEO_HALF_M = 7000.0
# Eigene `geo`-Angaben gelten nur, wenn der Ursprung in der geprüften Region liegt (sonst: Anker).
TRUSTED_RADIUS_M = 20_000.0


@lru_cache(maxsize=1)
def anchor() -> tuple[float, float]:
    """Ankerpunkt = Mittelpunkt von Klaus Island (Ursprung des Kurses `klaus_island`)."""
    from .island3d import _base
    return _base()[0]


@dataclass
class GeoTrack:
    """Weg eines 3D-Kurses mit Abbildung auf GPS. `path`: lokale Meter (x Ost, y Nord)."""
    course_id: str
    length_m: float
    closed: bool
    path: list[tuple[float, float]]
    origin: tuple[float, float]             # GPS-Punkt, auf den (center) abgebildet wird
    center: tuple[float, float] = (0.0, 0.0)  # lokaler Punkt, der auf `origin` fällt
    scale: float = 1.0                      # lokal -> GPS (<= 1: verkleinert)
    uses_course_geo: bool = False
    route: RouteGeometry | None = None      # H11: gelaufene Kantenfolge des Wegenetzes (dann ist die Lage die Distanz)
    cum: list[float] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        pts = self.path + ([self.path[0]] if self.closed and self.path[0] != self.path[-1] else [])
        self._pts = pts
        acc, self.cum = 0.0, [0.0]
        for a, b in zip(pts, pts[1:]):
            acc += math.dist(a, b)
            self.cum.append(acc)
        if acc <= 0 or self.length_m <= 0:
            raise ValueError("Weg ohne Länge")

    # ---- Lage -> lokale Meter
    def local_at(self, progress_m: float) -> tuple[float, float]:
        if self.route is not None:          # Wegenetz: Lage = gelaufene Distanz entlang der gewählten Kantenfolge
            return self.route.local_at(progress_m)
        total = self.cum[-1]
        p = distance_position({"length_m": self.length_m, "closed": self.closed}, progress_m)
        d = p / self.length_m * total
        i = min(max(bisect_right(self.cum, d) - 1, 0), len(self._pts) - 2)
        seg = self.cum[i + 1] - self.cum[i]
        f = (d - self.cum[i]) / seg if seg > 0 else 0.0
        (x0, y0), (x1, y1) = self._pts[i], self._pts[i + 1]
        return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f

    def transfer_ends(self) -> list[float]:
        """Distanzen (gelaufene Strecke), an denen eine Überfahrt zwischen Inseln endet; sonst leer (H16a)."""
        fn = getattr(self.route, "transfer_ends", None)
        return fn() if fn else []

    def progress_from_distance(self, distance_m: float) -> float:
        """Lage aus der gelaufenen Distanz (distanzgenau; für Läufe ohne Spalte `course_progress_m`)."""
        if self.route is not None:
            return max(0.0, distance_m)
        return distance_position({"length_m": self.length_m, "closed": self.closed}, distance_m)

    # ---- lokale Meter <-> GPS
    def local_to_geo(self, x: float, y: float) -> tuple[float, float]:
        return local_to_geo((x - self.center[0]) * self.scale, (y - self.center[1]) * self.scale, *self.origin)

    def geo_to_local(self, lat: float, lon: float) -> tuple[float, float]:
        gx, gy = geo_to_local(lat, lon, *self.origin)
        return gx / self.scale + self.center[0], gy / self.scale + self.center[1]

    def position_at(self, progress_m: float) -> tuple[float, float]:
        """(lat, lon) der Lage `progress_m` auf dem Kurs."""
        return self.local_to_geo(*self.local_at(progress_m))

    def outline(self, max_points: int = 400) -> list[list[float]]:
        step = max(1, math.ceil(len(self.path) / max_points))
        pts = self.path[::step]
        if pts[-1] != self.path[-1]:
            pts = pts + [self.path[-1]]
        return [[round(x, 1), round(y, 1)] for x, y in pts]


def build_geo_track(course: dict) -> GeoTrack:
    """GeoTrack aus einem 3D-Kurs (Dict nach Kursformat)."""
    path = [(float(x), float(y)) for x, y in course["path"]]
    geo = course.get("geo")
    if isinstance(geo, dict):
        origin = (float(geo.get("origin_lat", 0.0)), float(geo.get("origin_lon", 0.0)))
        if haversine_m(origin, anchor()) <= TRUSTED_RADIUS_M:
            return GeoTrack(course["id"], float(course["length_m"]), bool(course.get("closed")), path,
                            origin=origin, uses_course_geo=True)
    xs, ys = [p[0] for p in path], [p[1] for p in path]
    center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    half = max((max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2, 1e-9)
    return GeoTrack(course["id"], float(course["length_m"]), bool(course.get("closed")), path,
                    origin=anchor(), center=center, scale=min(1.0, GEO_HALF_M / half))


def course_from_choice(choice: dict, total_distance_m: float = 0.0) -> dict:
    """Baut den Kurs zur gespeicherten Auswahl (`summary["course3d"]`) neu auf.

    Feste Kurse kommen aus dem Katalog. Erzeugte Strecken sind reine Funktionen von (Länge, Seed); ältere
    Zusammenfassungen ohne `length_m` bzw. `seed` nutzen den Standard-Seed und (workout_generated) die gelaufene
    Distanz als Länge. Es wird nur der Weg (`path`) rekonstruiert, nicht Höhenprofil oder Kulisse."""
    from . import catalog
    from .adapt import _loop_geometry
    from .generate import DEFAULT_SEED, _coastal_geometry
    kind = str(choice.get("kind"))
    seed = choice.get("seed") if type(choice.get("seed")) is int else DEFAULT_SEED
    if kind in ("island_fixed", "island_follow", "island_terrain", "track_400"):
        cid = str(choice.get("id") or {"island_fixed": "klaus_island", "island_follow": "klaus_island_follow",
                                        "island_terrain": "klaus_island", "track_400": "track_400"}[kind])
        return catalog.get_course(cid)
    length = choice.get("length_m")
    if kind == "loop_adapted" and not isinstance(length, (int, float)) and choice.get("loop_km"):
        length = float(choice["loop_km"]) * 1000.0
    if not isinstance(length, (int, float)) or isinstance(length, bool) or length <= 0:
        length = max(float(total_distance_m), 1.0)
    length = float(length)
    if kind == "workout_generated":
        path, _land = _coastal_geometry(length, seed)
        closed = False
    elif kind == "loop_adapted":
        path, _land = _loop_geometry(length, seed)
        closed = True
    else:
        raise ValueError(f"Unbekannte Strecke {kind!r}")
    return {"id": str(choice.get("id") or kind), "kind": kind, "length_m": length, "closed": closed,
            "path": path}


class ArchipelagoRoute:
    """H16a: Weg einer Kantenfolge über mehrere Inseln. `local_at(distance)` liefert lokale Meter im Bezugssystem des GeoTrack der
    Startinsel (x Ost, y Nord um dessen GPS-Ursprung); die Überfahrt ist die gerade Linie zwischen den GPS-Lagen der Anleger, die
    Distanz bleibt die gelaufene Distanz."""

    def __init__(self, edges: list[dict], origin: tuple[float, float]) -> None:
        from . import archipelago as A
        from . import catalog
        self.origin = origin
        self.length_m = 0.0
        self._segs: list[tuple] = []        # (Start, Länge, Insel|None, RouteGeometry|None, (geoA, geoB)|None)
        self._courses: dict[str, tuple[dict, GeoTrack]] = {}
        self._transfer_ends: list[float] = []      # Distanzen, an denen eine Überfahrt endet (virtuelle Pause)

        def island(name: str):
            if name not in self._courses:
                c = catalog.get_course(A.extended_id(catalog.ISLANDS[name]["scenery"]))
                self._courses[name] = (c, build_geo_track(c))
            return self._courses[name]

        def node_geo(name: str, node_id: str) -> tuple[float, float]:
            c, t = island(name)
            n = next(n for n in c["network"]["nodes"] if n["id"] == node_id)
            return t.local_to_geo(float(n["x"]), float(n["y"]))

        for e in edges:
            start, length = float(e["start_m"]), float(e["length_m"])
            tid = e.get("edge_id")
            if e.get("island") is None and tid in A.TRANSFER_BY_ID:
                t = A.TRANSFER_BY_ID[tid]
                # GPS während der Überfahrt: vom Abfahrtsanleger (bzw. Brückenanfang) einfach geradeaus weiter ins Meer (Richtung der letzten
                # Stegkante, `length` m); der Sprung zur Zielinsel entfällt, der FIT-Export pausiert am Ende der Kante (fit/export.py)
                a_geo = node_geo(t["from_course"], t["from_node"])
                c_from, tr_from = island(t["from_course"])
                steg = next(x for x in c_from["network"]["edges"] if x["id"] == "steg_ab" + t["from_site"])
                j_geo = tr_from.local_to_geo(float(steg["path"][-2][0]), float(steg["path"][-2][1]))
                jx, jy = geo_to_local(*j_geo, *a_geo)          # lokale Meter um den Anleger (x Ost, y Nord); der Anleger liegt im Ursprung
                n = math.hypot(jx, jy) or 1.0
                end_geo = local_to_geo(-jx / n * length, -jy / n * length, *a_geo)
                self._segs.append((start, length, None, None, (a_geo, end_geo)))
                self._transfer_ends.append(start + length)
            else:
                c, _t = island(e["island"])
                rg = RouteGeometry(c["network"], [(str(tid), 0.0, float(e.get("edge_offset_m", 0.0)))])
                self._segs.append((start, length, e["island"], rg, None))
            self.length_m = max(self.length_m, start + length)
        self._starts = [s[0] for s in self._segs]

    def transfer_ends(self) -> list[float]:
        return list(self._transfer_ends)

    def island_outlines(self) -> list[list[list[float]]]:
        out = []
        for name, (c, t) in self._courses.items():
            pts = c["path"][::max(1, len(c["path"]) // 200)]
            out.append([[round(x, 1), round(y, 1)] for x, y in
                        (geo_to_local(*t.local_to_geo(float(px), float(py)), *self.origin) for px, py in pts)])
        return out

    def geo_at(self, distance_m: float) -> tuple[float, float]:
        d = max(0.0, float(distance_m))
        start, length, name, rg, geo = self._segs[max(0, bisect_right(self._starts, d) - 1)]
        if geo is not None:
            f = max(0.0, min(1.0, (d - start) / length)) if length > 0 else 0.0
            return (geo[0][0] + (geo[1][0] - geo[0][0]) * f, geo[0][1] + (geo[1][1] - geo[0][1]) * f)
        x, y = rg.local_at(max(0.0, d - start))
        return self._courses[name][1].local_to_geo(x, y)

    def local_at(self, distance_m: float) -> tuple[float, float]:
        return geo_to_local(*self.geo_at(distance_m), *self.origin)


def _legacy_edges(network: dict, edges: list[tuple[str, float] | tuple[str, float, float]]) -> list[tuple[str, float] | tuple[str, float, float]]:
    """H11c: Läufe aus der Zeit vor der Weggabel Stadion kennen die erste Küstenkante nur ungeteilt (`kueste_1`, 248 m).
    Die Kante hat jetzt nur noch 100 m (bis zur Weggabel), die Fortsetzung heißt `kueste_1b`: fehlt sie in der gespeicherten
    Folge, wird sie hinter `kueste_1` ergänzt (gleicher Weg, keine Sprünge in GPS und Historie)."""
    by_id = {e["id"]: e for e in network["edges"]}
    out: list[tuple[str, float] | tuple[str, float, float]] = []
    for i, item in enumerate(edges):
        edge_id, start = item[:2]
        out.append(item)
        nxt = edges[i + 1][0] if i + 1 < len(edges) else None
        if (edge_id == "kueste_1" and "kueste_1b" in by_id and nxt in by_id
                and edges[i + 1][1] - start > float(by_id["kueste_1"]["length_m"]) + 0.1
                and by_id[nxt]["from"] == by_id["kueste_1b"]["to"]):      # die nächste Kante beginnt erst hinter der Lücke
            out.append(("kueste_1b", start + float(by_id["kueste_1"]["length_m"])))
    return out


def geo_track_for_choice(choice: dict, total_distance_m: float = 0.0) -> GeoTrack:
    course = course_from_choice(choice, total_distance_m)
    track = build_geo_track(course)
    route = choice.get("route")
    if (isinstance(route, dict) and route.get("edges") and course.get("archipelago")
            and any(isinstance(e, dict) and "island" in e for e in route["edges"])):      # H16a: Archipel (mehrere Inseln)
        track.route = ArchipelagoRoute([e for e in route["edges"] if isinstance(e, dict)], track.origin)
        track.outlines = lambda: track.route.island_outlines()
        return track
    if (isinstance(route, dict) and route.get("edges") and course.get("network")
            and (route.get("deviates") or route.get("route_id") or choice.get("route_id"))):
        # H11/H11b: gewählte Kantenfolge statt der Standardrunde (ohne Abweichung und ohne vorab gewählte Route bleibt es
        # bei der Runde: Läufe wie bisher; `deviates` gilt gegenüber der gewählten Route)
        stored = [(str(e["edge_id"]), float(e["start_m"]), float(e.get("edge_offset_m", 0.0))) for e in route["edges"]]
        track.route = RouteGeometry(course["network"], _legacy_edges(course["network"], stored))
    return track
