# SPDX-License-Identifier: EUPL-1.2
"""Validierung des JSON-Kursformats für die 3D-Streckenansicht."""

from __future__ import annotations

import math

from ..errors import MyRunError

FORMAT = "myrun_training.course3d"
VERSION = 1
WORKOUT_KINDS = ("workout_generated", "loop_adapted")
KINDS = ("island_fixed", "island_follow", *WORKOUT_KINDS, "track_400")
ELEVATION_MODES = ("static", "follow_incline", "profile")
MAX_PATH_SPACING_M = 5.0
# Rundungstoleranz für berechnete Streckenabstände und Abschnittsgrenzen.
DISTANCE_TOLERANCE_M = 1e-9
# Wegenetz (H11): Toleranzen für Koordinaten an Knoten, Kantenlängen und Höhen an Knoten (alles in Metern).
NODE_TOLERANCE_M = 0.01
EDGE_LENGTH_TOLERANCE_M = 0.1
ROUTE_LENGTH_TOLERANCE_M = 0.5
NODE_HEIGHT_TOLERANCE_M = 0.5


class Course3DError(MyRunError):
    """Ungültige Daten für einen 3D-Kurs."""


def _object(value: object, where: str) -> dict:
    if not isinstance(value, dict):
        raise Course3DError(f"{where}: JSON-Objekt erwartet")
    return value


def _array(value: object, where: str) -> list:
    if not isinstance(value, list):
        raise Course3DError(f"{where}: Liste erwartet")
    return value


def _text(value: object, where: str, *, allow_empty: bool = False) -> None:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        expected = "Text" if allow_empty else "nichtleerer Text"
        raise Course3DError(f"{where}: {expected} erwartet")


def _number(value: object, where: str) -> float:
    if type(value) in (int, float):
        try:
            number = float(value)
        except OverflowError:
            pass
        else:
            if math.isfinite(number):
                return number
    raise Course3DError(f"{where}: endliche Zahl erwartet")


def _positive(value: object, where: str) -> float:
    number = _number(value, where)
    if number <= 0:
        raise Course3DError(f"{where}: muss größer als 0 sein")
    return number


def _integer(value: object, where: str) -> int:
    if type(value) is not int:
        raise Course3DError(f"{where}: ganze Zahl erwartet")
    _number(value, where)
    return value


def _pair(value: object, where: str) -> tuple[float, float]:
    pair = _array(value, where)
    if len(pair) != 2:
        raise Course3DError(f"{where}: genau zwei Zahlen erwartet")
    return _number(pair[0], f"{where}[0]"), _number(pair[1], f"{where}[1]")


def _distance(value: object, where: str, length: float) -> float:
    distance = _number(value, where)
    if not 0 <= distance <= length:
        raise Course3DError(f"{where}: muss zwischen 0 und length_m liegen")
    return distance


def _same_distance(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=0, abs_tol=DISTANCE_TOLERANCE_M)


def _validate_path(value: object, closed: bool) -> None:
    path = [_pair(point, f"path[{i}]") for i, point in enumerate(_array(value, "path"))]
    if len(path) < 2:
        raise Course3DError("path: mindestens zwei Punkte erforderlich")
    if closed:
        if len(set(path)) < 3:
            raise Course3DError("path: eine Runde braucht mindestens drei verschiedene Punkte")
        if path[-1] != path[0]:
            path.append(path[0])
    for i, (start, end) in enumerate(zip(path, path[1:]), 1):
        spacing = math.dist(start, end)
        if not 0 < spacing <= MAX_PATH_SPACING_M + DISTANCE_TOLERANCE_M:
            raise Course3DError(f"path[{i}]: Abstand zum vorherigen Punkt muss größer als 0 und höchstens 5 m sein")


def _validate_elevation(value: object, length: float) -> None:
    elevation = _object(value, "elevation")
    mode = elevation.get("mode")
    if mode not in ELEVATION_MODES:
        raise Course3DError(f"elevation.mode: erlaubt sind {', '.join(ELEVATION_MODES)}")
    profile = _array(elevation.get("profile"), "elevation.profile")
    if mode == "follow_incline":
        if profile:
            raise Course3DError("elevation.profile: muss bei follow_incline leer sein")
        return
    if len(profile) < 2:
        raise Course3DError("elevation.profile: mindestens zwei Punkte erforderlich")

    previous = -1.0
    for i, point in enumerate(profile):
        where = f"elevation.profile[{i}]"
        distance, _ = _pair(point, where)
        if not 0 <= distance <= length:
            raise Course3DError(f"{where}[0]: muss zwischen 0 und length_m liegen")
        if i == 0 and distance != 0:
            raise Course3DError(f"{where}[0]: das Profil muss bei 0 beginnen")
        if distance <= previous:
            raise Course3DError(f"{where}[0]: die Profildistanzen müssen streng aufsteigen")
        previous = distance
    if not _same_distance(previous, length):
        raise Course3DError("elevation.profile: muss bei length_m enden")


def _validate_geo(value: object) -> None:
    geo = _object(value, "geo")
    for field, limit in (("origin_lat", 90), ("origin_lon", 180)):
        where = f"geo.{field}"
        if not -limit <= _number(geo.get(field), where) <= limit:
            raise Course3DError(f"{where}: muss zwischen {-limit} und {limit} liegen")


def _validate_scenery(value: object) -> None:
    scenery = _object(value, "scenery")
    _text(scenery.get("theme"), "scenery.theme")
    _integer(scenery.get("seed"), "scenery.seed")
    _number(scenery.get("water_level_m"), "scenery.water_level_m")
    land = [_pair(point, f"scenery.land[{i}]")
            for i, point in enumerate(_array(scenery.get("land"), "scenery.land"))]
    if land and len(set(land)) < 3:
        raise Course3DError("scenery.land: ein Umriss braucht mindestens drei verschiedene Punkte")
    if "objects" in scenery:
        for i, raw_object in enumerate(_array(scenery["objects"], "scenery.objects")):
            where = f"scenery.objects[{i}]"
            item = _object(raw_object, where)
            _text(item.get("type"), f"{where}.type")
            for field in ("x", "y", "rot"):
                _number(item.get(field), f"{where}.{field}")
            _positive(item.get("scale"), f"{where}.scale")


def _validate_markers(value: object, length: float) -> None:
    for i, raw_marker in enumerate(_array(value, "markers")):
        where = f"markers[{i}]"
        marker = _object(raw_marker, where)
        _distance(marker.get("dist_m"), f"{where}.dist_m", length)
        _text(marker.get("label"), f"{where}.label")
        _text(marker.get("type"), f"{where}.type")


def _validate_steps(value: object, length: float, kind: str) -> None:
    steps = _array(value, "steps")
    if kind not in WORKOUT_KINDS:
        if steps:
            raise Course3DError("steps: nur für workout_generated und loop_adapted erlaubt")
        return
    if not steps:
        raise Course3DError("steps: mindestens ein Workout-Schritt erforderlich")

    previous_end = 0.0
    for i, raw_step in enumerate(steps):
        where = f"steps[{i}]"
        step = _object(raw_step, where)
        if _integer(step.get("index"), f"{where}.index") != i + 1:
            raise Course3DError(f"{where}.index: erwartet wird {i + 1}")
        _text(step.get("label"), f"{where}.label", allow_empty=True)
        start = _distance(step.get("start_m"), f"{where}.start_m", length)
        end = _distance(step.get("end_m"), f"{where}.end_m", length)
        if not _same_distance(start, previous_end):
            raise Course3DError(f"{where}.start_m: muss am Ende des vorherigen Schritts bzw. bei 0 liegen")
        if end <= start or end <= previous_end:
            raise Course3DError(f"{where}.end_m: muss nach dem Schrittbeginn und dem vorherigen Ende liegen")
        duration, distance = step.get("duration_s"), step.get("distance_m")
        if (duration is None) == (distance is None):
            raise Course3DError(f"{where}: genau eines von duration_s und distance_m angeben")
        if duration is not None:
            _positive(duration, f"{where}.duration_s")
        else:
            _positive(distance, f"{where}.distance_m")
        previous_end = end


def _polyline_length(points: list[tuple[float, float]]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def _validate_edge_path(value: object, where: str, start: tuple[float, float], end: tuple[float, float]) -> float:
    path = [_pair(point, f"{where}.path[{i}]") for i, point in enumerate(_array(value, f"{where}.path"))]
    if len(path) < 2:
        raise Course3DError(f"{where}.path: mindestens zwei Punkte erforderlich")
    for i, (a, b) in enumerate(zip(path, path[1:]), 1):
        spacing = math.dist(a, b)
        if not 0 < spacing <= MAX_PATH_SPACING_M + DISTANCE_TOLERANCE_M:
            raise Course3DError(f"{where}.path[{i}]: Abstand zum vorherigen Punkt muss größer als 0 und höchstens 5 m sein")
    if math.dist(path[0], start) > NODE_TOLERANCE_M:
        raise Course3DError(f"{where}.path: muss am Startknoten beginnen")
    if math.dist(path[-1], end) > NODE_TOLERANCE_M:
        raise Course3DError(f"{where}.path: muss am Zielknoten enden")
    return _polyline_length(path)


def _validate_edge_elevation(value: object, where: str, length: float) -> tuple[float, float]:
    profile = _array(value, f"{where}.elevation")
    if len(profile) < 2:
        raise Course3DError(f"{where}.elevation: mindestens zwei Punkte erforderlich")
    previous = -1.0
    points = []
    for i, point in enumerate(profile):
        distance, height = _pair(point, f"{where}.elevation[{i}]")
        if i == 0 and distance != 0:
            raise Course3DError(f"{where}.elevation[0][0]: das Profil muss bei 0 beginnen")
        if distance <= previous:
            raise Course3DError(f"{where}.elevation[{i}][0]: die Profildistanzen müssen streng aufsteigen")
        previous = distance
        points.append(height)
    if not math.isclose(previous, length, rel_tol=0, abs_tol=1e-6):
        raise Course3DError(f"{where}.elevation: muss bei length_m enden")
    return points[0], points[-1]


def _validate_chain(edge_ids: object, where: str, edges: dict[str, dict], closed: bool) -> float:
    """Prüft eine Folge zusammenhängender Kanten (bei geschlossenen Kursen geschlossen); liefert die Gesamtlänge."""
    ids = _array(edge_ids, where)
    if not ids:
        raise Course3DError(f"{where}: mindestens eine Kante erforderlich")
    total = 0.0
    for i, edge_id in enumerate(ids):
        if not isinstance(edge_id, str) or edge_id not in edges:
            raise Course3DError(f"{where}[{i}]: unbekannte Kante")
        if i and edges[ids[i - 1]]["to"] != edges[edge_id]["from"]:
            raise Course3DError(f"{where}[{i}]: Kante schließt nicht an die vorherige an")
        total += float(edges[edge_id]["length_m"])
    if closed and edges[ids[-1]]["to"] != edges[ids[0]]["from"]:
        raise Course3DError(f"{where}: die Folge muss geschlossen sein")
    return total


def _validate_network(value: object, course: dict, length: float, closed: bool) -> None:
    """Wegenetz (H11): Knoten, Kanten mit Geometrie und Höhenprofil, Standardroute und vorgeplante Routen."""
    network = _object(value, "network")
    nodes: dict[str, tuple[float, float]] = {}
    for i, raw in enumerate(_array(network.get("nodes"), "network.nodes")):
        where = f"network.nodes[{i}]"
        node = _object(raw, where)
        _text(node.get("id"), f"{where}.id")
        _text(node.get("name"), f"{where}.name")
        if node["id"] in nodes:
            raise Course3DError(f"{where}.id: doppelte Knoten-ID")
        nodes[node["id"]] = (_number(node.get("x"), f"{where}.x"), _number(node.get("y"), f"{where}.y"))
    if len(nodes) < 2:
        raise Course3DError("network.nodes: mindestens zwei Knoten erforderlich")

    edges: dict[str, dict] = {}
    node_heights: dict[str, list[float]] = {}
    for i, raw in enumerate(_array(network.get("edges"), "network.edges")):
        where = f"network.edges[{i}]"
        edge = _object(raw, where)
        _text(edge.get("id"), f"{where}.id")
        _text(edge.get("name"), f"{where}.name")
        if edge["id"] in edges:
            raise Course3DError(f"{where}.id: doppelte Kanten-ID")
        for field in ("from", "to"):
            if edge.get(field) not in nodes:
                raise Course3DError(f"{where}.{field}: unbekannter Knoten")
        edge_length = _positive(edge.get("length_m"), f"{where}.length_m")
        real = _validate_edge_path(edge.get("path"), where, nodes[edge["from"]], nodes[edge["to"]])
        scale = 1.0       # H16a: Überfahrtstücke der Fähre zeigen den Weg im Zeitraffer (Pfad = `display_scale` × gelaufene Länge)
        if "display_scale" in edge:
            scale = _positive(edge["display_scale"], f"{where}.display_scale")
        if abs(real - edge_length * scale) > EDGE_LENGTH_TOLERANCE_M * max(1.0, scale):
            raise Course3DError(f"{where}.length_m: weicht von der Länge des Pfads ({real:.2f} m) ab")
        h0, h1 = _validate_edge_elevation(edge.get("elevation"), where, edge_length)
        node_heights.setdefault(edge["from"], []).append(h0)
        node_heights.setdefault(edge["to"], []).append(h1)
        edges[edge["id"]] = edge
    if not edges:
        raise Course3DError("network.edges: mindestens eine Kante erforderlich")
    for i, raw in enumerate(network["nodes"]):          # H11c: Vorgabe-Kante eines Knotens muss von ihm ausgehen
        if "default_edge" in raw and (raw["default_edge"] not in edges or edges[raw["default_edge"]]["from"] != raw["id"]):
            raise Course3DError(f"network.nodes[{i}].default_edge: muss eine Kante sein, die vom Knoten ausgeht")
    for node_id, heights in node_heights.items():
        if max(heights) - min(heights) > NODE_HEIGHT_TOLERANCE_M:
            raise Course3DError(f"network: Höhe am Knoten {node_id} passt nicht zu den angrenzenden Kanten")

    route_length = _validate_chain(network.get("default_route"), "network.default_route", edges, closed)
    if abs(route_length - length) > ROUTE_LENGTH_TOLERANCE_M:
        raise Course3DError("network.default_route: die Länge muss length_m entsprechen")
    first = edges[network["default_route"][0]]
    path = course["path"]
    if math.dist(nodes[first["from"]], (float(path[0][0]), float(path[0][1]))) > NODE_TOLERANCE_M:
        raise Course3DError("network.default_route: muss am Anfang von path beginnen")

    seen: set[str] = set()
    for i, raw in enumerate(_array(network.get("routes", []), "network.routes")):
        where = f"network.routes[{i}]"
        route = _object(raw, where)
        _text(route.get("id"), f"{where}.id")
        _text(route.get("name"), f"{where}.name")
        if route["id"] in seen:
            raise Course3DError(f"{where}.id: doppelte Routen-ID")
        seen.add(route["id"])
        total = _validate_chain(route.get("edges"), f"{where}.edges", edges, closed)
        if abs(total - _positive(route.get("length_m"), f"{where}.length_m")) > EDGE_LENGTH_TOLERANCE_M:
            raise Course3DError(f"{where}.length_m: entspricht nicht der Summe der Kantenlängen")


def validate_course3d(course: dict) -> None:
    """Prüft ein dekodiertes Kurs-JSON ohne Änderungen und meldet Fehler als Course3DError.

    Geschlossene Pfade können den Startpunkt am Ende wiederholen. Die horizontale
    Polylinienlänge wird nicht mit der deklarierten Kurslänge gleichgesetzt.
    """
    course = _object(course, "Kurs")
    if course.get("format") != FORMAT:
        raise Course3DError(f"format: erwartet wird {FORMAT}")
    if _integer(course.get("version"), "version") != VERSION:
        raise Course3DError(f"version: nur Version {VERSION} wird unterstützt")
    _text(course.get("id"), "id")
    _text(course.get("name"), "name")
    kind = course.get("kind")
    if kind not in KINDS:
        raise Course3DError(f"kind: erlaubt sind {', '.join(KINDS)}")
    length = _positive(course.get("length_m"), "length_m")
    closed = course.get("closed")
    if not isinstance(closed, bool):
        raise Course3DError("closed: boolescher Wert erwartet")
    _validate_path(course.get("path"), closed)
    _validate_elevation(course.get("elevation"), length)
    if "geo" in course:
        _validate_geo(course["geo"])
    _validate_scenery(course.get("scenery"))
    _validate_markers(course.get("markers"), length)
    _validate_steps(course.get("steps", []), length, kind)
    if "network" in course:
        if kind not in ("island_fixed", "island_follow"):
            raise Course3DError("network: nur für island_fixed und island_follow erlaubt")
        _validate_network(course["network"], course, length, closed)
