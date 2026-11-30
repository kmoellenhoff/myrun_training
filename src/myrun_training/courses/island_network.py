# SPDX-License-Identifier: EUPL-1.2
"""H11: Wegenetz von Klaus Island – Küstenrunde (Standardroute, unverändert gegenüber H3d) plus Abzweige ins Inselinnere.

Alles ist deterministisch (feste Kontrollpunkte, kleine Abweichungen aus `SEED`). Die Küstenrunde wird an Knoten in
Kanten zerlegt (Pfadpunkte und Höhenprofil stammen aus dem Kurs), die Abzweige führen als geglättete Kurven landeinwärts
und münden wieder in die Küstenrunde:

- Windseildorf (Dorf am Salzmuschelkai; die Bar „Zum Laufenden Fass“ liegt kurz hinter dem Start am Hafen)
- Kap der Windlaternen (am Leuchtturm)
- Fächerpalmenhöhe (Inselgipfel; der Abstieg endet an der Affenstatue mit fünf Köpfen)
- Treibholzriff (Wrackstrand)
- H11c: Stadion am Salzmuschelkai (400-m-Bahn im Inselinneren, Zufahrt von der Küste kurz hinter dem Hafen; auf der Bahn
  eine Rundkante, danach zurück zur Küste)

Ortsnamen: docs/3D_GESTALTUNG.md bzw. 3d/theme.js (`PLACE_NAMES`)."""

from __future__ import annotations

import math
import random

from .network import polyline_length
from .track400 import interior_objects, lap_path

SEED = 42
STEP_M = 4.0                    # Punktabstand der Abzweige (Kursformat: höchstens 5 m)
PROFILE_STEP_M = 20.0
CURVE_DETAIL = 24               # Stützpunkte je Kurvenabschnitt vor dem gleichmäßigen Abtasten
MAX_BRANCH_GRADE = 0.10         # größte Steigung der Abzweige (10 %)

# Knoten der Küstenrunde: (id, Index im 4-m-Pfad, Name). Die Indizes liegen bei etwa 0, 250, 1250, … m.
COAST_NODES = (
    ("n_hafen", 0, "Salzmuschelkai"),
    ("n_stadion_ab", 25, "Weggabel Stadion"),
    ("n_dorf_ab", 62, "Weggabel Windseildorf"),
    ("n_dorf_an", 312, "Dorfausgang"),
    ("n_kap_ab", 375, "Weggabel Kap der Windlaternen"),
    ("n_kap_an", 700, "Kapausgang"),
    ("n_bucht", 875, "Segelfalterbucht"),
    ("n_gipfel_ab", 1225, "Weggabel Fächerpalmenhöhe"),
    ("n_statue", 1625, "Affenstatue"),
    ("n_riff_ab", 1925, "Weggabel Treibholzriff"),
    ("n_riff_an", 2175, "Riffausgang"),
)

# Kanten-IDs der Küstenkanten: kueste_1 … kueste_10 wie bisher; die durch die Stadion-Weggabel (H11c) geteilte erste
# Kante heißt kueste_1 (Hafen bis Weggabel) und kueste_1b (Weggabel bis Weggabel Windseildorf).
COAST_EDGE_FROM_STADIUM_NODE = "kueste_1b"

# H11c: Stadion am Salzmuschelkai. Lage relativ zur Küste an der Weggabel (Meter); die Längsachse der Bahn läuft parallel
# zur Küste, die Zielgerade und das Tor zeigen zur Küste.
STADIUM_NODE_COAST_NODE = "n_stadion_ab"
STADIUM_INLAND_M = 215.0           # Abstand des Bahnmittelpunkts von der Küste an der Weggabel (landeinwärts)
STADIUM_ALONG_M = -56.0            # Versatz des Mittelpunkts entlang der Küste (negativ: gegen die Laufrichtung)
STADIUM_CLEAR_M = 125.0            # um die Bahn (Abstand zur Mittelachse der Geraden) ohne Palmen, Felsen und Büsche
STADIUM_LAP_M = 400.0
# Zufahrt und Rückweg in lokalen Bahnkoordinaten (Mittelpunkt (0, 0), Zielgerade bei y < 0); der Küstenpunkt kommt aus der
# Lage, der Ortsknoten ist der Start/Ziel-Punkt der Bahn
STADIUM_ACCESS_CTRL = ((46.0, -165.0), (30.0, -118.0), (16.0, -84.0), (10.0, -68.0), (12.0, -55.0), (20.0, -46.0),
                       (30.0, -41.0), (38.0, -38.4))
STADIUM_RETURN_CTRL = ((52.0, -44.0), (61.0, -60.0), (68.0, -90.0), (100.0, -128.0), (136.0, -176.0), (166.0, -203.0),
                       (190.0, -211.0))

# Abzweige: (id, Start, Ziel, Name zum Ort, Name zurück, Ortsname, Ortshöhe m, Kontrollpunkte [(Küstenmeter, landeinwärts m)],
#            Index des Ortsknotens in den Kontrollpunkten)
BRANCHES = (
    {"key": "dorf", "from": "n_dorf_ab", "to": "n_dorf_an", "place": "n_dorf", "place_name": "Windseildorf",
     "name_a": "Windseildorf", "name_b": "Dorfweg zur Küste", "height": 9.0, "place_ctrl": 3,
     "controls": [(300, 70), (400, 150), (540, 215), (750, 245), (950, 215), (1080, 130), (1170, 60)]},
    {"key": "kap", "from": "n_kap_ab", "to": "n_kap_an", "place": "n_kap", "place_name": "Kap der Windlaternen",
     "name_a": "Kap der Windlaternen", "name_b": "Kapweg zur Küste", "height": 13.0, "place_ctrl": 2,
     "controls": [(1620, 75), (1740, 100), (1864, 50), (2000, 95), (2200, 100), (2450, 115), (2680, 60)]},
    # Gipfelweg in absoluten Kurskoordinaten (x Ost, y Nord): quer durchs Inselinnere
    {"key": "gipfel", "from": "n_gipfel_ab", "to": "n_statue", "place": "n_gipfel", "place_name": "Fächerpalmenhöhe",
     "name_a": "Fächerpalmenhöhe", "name_b": "Gipfelabstieg zur Affenstatue", "height": 60.0, "place_ctrl": 2,
     "controls": [("a", -1000, -40), ("a", -800, -230), ("a", -620, -420), ("a", -640, -620), ("a", -700, -820),
                  ("a", -770, -1020), ("a", -820, -1180), ("a", -836, -1236)]},
    {"key": "riff", "from": "n_riff_ab", "to": "n_riff_an", "place": "n_riff", "place_name": "Treibholzriff",
     "name_a": "Treibholzriff", "name_b": "Riffpfad zur Küste", "height": 3.5, "place_ctrl": 3,
     "controls": [(7800, 60), (7950, 95), (8080, 85), (8200, 60), (8350, 95), (8520, 100), (8620, 50)]},
)

STADIUM_ROUTE = ("stadion", "Stadion (400-m-Bahn)")

ROUTES = (
    ("kuestenrunde", "Küstenrunde 10 km", ()),
    ("dorfrunde", "Dorfrunde", ("dorf",)),
    ("leuchtturmschleife", "Leuchtturmschleife", ("kap",)),
    ("gipfelrunde", "Gipfelrunde", ("gipfel",)),
    ("wrackstrand", "Wrackstrand-Runde", ("riff",)),
    ("grosse_inselrunde", "Große Inselrunde", ("dorf", "kap", "gipfel", "riff")),
)


def _r(value: float) -> float:
    return round(value, 3)


def _catmull(points: list[tuple[float, float]], per_segment: int = CURVE_DETAIL) -> list[tuple[float, float]]:
    """Catmull-Rom-Kurve durch die Punkte (Endpunkte werden gespiegelt)."""
    pts = [(2 * points[0][0] - points[1][0], 2 * points[0][1] - points[1][1]), *points,
           (2 * points[-1][0] - points[-2][0], 2 * points[-1][1] - points[-2][1])]
    out: list[tuple[float, float]] = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for k in range(per_segment):
            t = k / per_segment
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in range(2)))
    out.append(points[-1])
    return out


def _resample(points: list[tuple[float, float]], step: float = STEP_M) -> list[tuple[float, float]]:
    """Gleichmäßig (Abstand ≤ step) entlang der Polylinie neu abtasten; Anfang und Ende bleiben exakt."""
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    count = max(2, math.ceil(cum[-1] / step))
    out, j = [points[0]], 0
    for i in range(1, count):
        target = cum[-1] * i / count
        while cum[j + 1] < target:
            j += 1
        f = (target - cum[j]) / (cum[j + 1] - cum[j])
        a, b = points[j], points[j + 1]
        out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    out.append(points[-1])
    return out


def _eased(h0: float, h1: float, f: float) -> float:
    """Höhe zwischen zwei Knoten: 60 % linear, 40 % weich (größte Steigung 1,2 × mittlere Steigung)."""
    s = f * f * (3 - 2 * f)
    return h0 + (h1 - h0) * (0.6 * f + 0.4 * s)


def _profile(length: float, h0: float, h1: float) -> list[list[float]]:
    """Höhenprofil [[dist, h], …] alle 20 m von h0 nach h1 (weicher Verlauf, siehe `_eased`)."""
    dists = [round(i * PROFILE_STEP_M, 3) for i in range(int(length // PROFILE_STEP_M) + 1) if i * PROFILE_STEP_M < length - 1e-6]
    dists.append(round(length, 3))
    return [[d, round(_eased(h0, h1, d / length), 3)] for d in dists]


def _height_at(profile: list[list[float]], dist: float) -> float:
    if dist <= profile[0][0]:
        return float(profile[0][1])
    if dist >= profile[-1][0]:
        return float(profile[-1][1])
    lo, hi = 0, len(profile) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if profile[mid][0] <= dist:
            lo = mid
        else:
            hi = mid
    (x0, y0), (x1, y1) = profile[lo], profile[hi]
    return y0 + (y1 - y0) * (dist - x0) / (x1 - x0)


def stadium_site(frame) -> dict:
    """H11c: Lage des Stadions (deterministisch aus der Küste an der Weggabel): Mittelpunkt (x, y), Drehwinkel `rot`
    (Radiant, Längsachse der Bahn in Kurskoordinaten), Einheitsvektoren der Küste (`t`, entlang) und landeinwärts (`n`)."""
    index = {n[0]: n[1] for n in COAST_NODES}[STADIUM_NODE_COAST_NODE]
    x, y, nx, ny = frame.at(index * frame.step)
    t = (ny * frame.inland, -nx * frame.inland)       # Laufrichtung der Küste (Normale zeigt landeinwärts)
    cx = x + nx * STADIUM_INLAND_M + t[0] * STADIUM_ALONG_M
    cy = y + ny * STADIUM_INLAND_M + t[1] * STADIUM_ALONG_M
    return {"x": _r(cx), "y": _r(cy), "rot": round(math.atan2(t[1], t[0]), 6), "t": t, "n": (nx, ny)}


def stadium_to_world(site: dict, local: tuple[float, float]) -> tuple[float, float]:
    rot = site["rot"]
    c, s = math.cos(rot), math.sin(rot)
    return (site["x"] + local[0] * c - local[1] * s, site["y"] + local[0] * s + local[1] * c)


def stadium_to_local(site: dict, point: tuple[float, float]) -> tuple[float, float]:
    rot = site["rot"]
    c, s = math.cos(rot), math.sin(rot)
    dx, dy = point[0] - site["x"], point[1] - site["y"]
    return (dx * c + dy * s, -dx * s + dy * c)


def stadium_distance(site: dict, point: tuple[float, float]) -> float:
    """Abstand eines Punkts (Kurskoordinaten) zur Mittelachse der Bahn (Strecke zwischen den Kurvenmittelpunkten)."""
    lx, ly = stadium_to_local(site, point)
    half = 84.39 / 2
    return math.hypot(max(abs(lx) - half, 0.0), ly)


def stadium_scenery(site: dict) -> dict:
    """Eintrag `scenery.stadium` des Kurses: Lage, Innenraum-Objekte in lokalen Bahnkoordinaten und Kennungen."""
    return {"x": site["x"], "y": site["y"], "rot": site["rot"], "name": "Stadion am Salzmuschelkai",
            "lap_m": STADIUM_LAP_M, "loop_edge": "stadion_runde", "edges": ["stadion_zufahrt", "stadion_runde", "stadion_zurueck"],
            "clear_m": STADIUM_CLEAR_M, "objects": interior_objects()}


def _stadium_edges(site: dict, node_pts: dict, node_h: dict) -> tuple[list[dict], list[dict]]:
    """Knoten und Kanten des Stadions (H11c): Zufahrt, Rundkante, Rückweg. Alles flach auf der Höhe der Weggabel
    (der Rückweg fällt sanft zur Küste ab)."""
    lap = [stadium_to_world(site, (p[0], p[1])) for p in lap_path()]
    start = (_r(lap[0][0]), _r(lap[0][1]))
    h_node = round(node_h[STADIUM_NODE_COAST_NODE], 3)
    nodes = [{"id": "n_stadion", "x": start[0], "y": start[1], "name": "Stadion am Salzmuschelkai"}]
    coast_a = node_pts[STADIUM_NODE_COAST_NODE]
    coast_b = node_pts["n_dorf_ab"]
    edges: list[dict] = []

    def road(name: str, edge_id: str, nid_from: str, nid_to: str, p_from, p_to, ctrl_local, h0: float, h1: float) -> dict:
        full = [p_from, *[stadium_to_world(site, c) for c in ctrl_local], p_to]
        pts = [(_r(x), _r(y)) for x, y in _resample(_catmull(full))]
        pts[0], pts[-1] = p_from, p_to
        length = _r(polyline_length(pts))
        elevation = [[0.0, h0], [length, h1]] if h0 == h1 else _profile(length, h0, h1)
        return {"id": edge_id, "from": nid_from, "to": nid_to, "name": name, "length_m": length,
                "path": [list(p) for p in pts], "elevation": elevation}

    access = road("Stadionzufahrt", "stadion_zufahrt", STADIUM_NODE_COAST_NODE, "n_stadion", coast_a, start,
                  STADIUM_ACCESS_CTRL, h_node, h_node)
    loop_pts = [(_r(x), _r(y)) for x, y in lap] + [start]
    loop_pts[0] = start
    loop = {"id": "stadion_runde", "from": "n_stadion", "to": "n_stadion", "name": "Noch eine Runde",
            "length_m": STADIUM_LAP_M, "path": [list(p) for p in loop_pts],
            "elevation": [[0.0, h_node], [STADIUM_LAP_M, h_node]]}
    back = road("Zurück zur Küste", "stadion_zurueck", "n_stadion", "n_dorf_ab", start, coast_b, STADIUM_RETURN_CTRL,
                h_node, node_h["n_dorf_ab"])
    edges += [access, loop, back]
    return nodes, edges


def build_network(path: list[tuple[float, float]], profile: list[list[float]], frame) -> dict:
    """Wegenetz zur Küstenrunde `path` (4-m-Punkte, ohne Wiederholung des Starts), Höhenprofil `profile` und
    `frame` (island3d._Frame, für Punkte seitlich der Küste)."""
    rng = random.Random(SEED + 1)
    closed_path = list(path) + [path[0]]
    cum = [0.0]
    for a, b in zip(closed_path, closed_path[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    ids = [n[0] for n in COAST_NODES]
    index = {n[0]: n[1] for n in COAST_NODES}
    node_h = {nid: _height_at(profile, cum[index[nid]]) for nid in ids}
    nodes = [{"id": nid, "x": _r(closed_path[idx][0]), "y": _r(closed_path[idx][1]), "name": name}
             for nid, idx, name in COAST_NODES]
    point = {nid: (_r(closed_path[idx][0]), _r(closed_path[idx][1])) for nid, idx, _ in COAST_NODES}
    edges: list[dict] = []
    default_ids: list[str] = []
    coast_edge: dict[tuple[str, str], str] = {}
    for k, nid in enumerate(ids):
        nxt = ids[(k + 1) % len(ids)]
        i0, i1 = index[nid], index[nxt] if k + 1 < len(ids) else len(path)
        pts = [(_r(x), _r(y)) for x, y in closed_path[i0:i1 + 1]]
        length = _r(polyline_length(pts))
        d0 = cum[i0]
        dist = sorted({round(min(length, i * PROFILE_STEP_M), 3) for i in range(int(length // PROFILE_STEP_M) + 1)}
                      | {length})
        elev = [[d, round(_height_at(profile, d0 + d * (cum[i1] - cum[i0]) / length), 3)] for d in dist]
        edge_id = COAST_EDGE_FROM_STADIUM_NODE if nid == STADIUM_NODE_COAST_NODE else f"kueste_{k if k >= 2 else 1}"
        edges.append({"id": edge_id, "from": nid, "to": nxt, "name": "Küstenweg", "length_m": length,
                      "path": [list(p) for p in pts], "elevation": elev})
        default_ids.append(edge_id)
        coast_edge[(nid, nxt)] = edge_id

    branch_edges: dict[str, list[str]] = {}
    for br in BRANCHES:
        controls = []
        for ctrl in br["controls"]:
            jitter = rng.uniform(-5.0, 5.0)
            if ctrl[0] == "a":
                x, y = ctrl[1] + jitter, ctrl[2] + rng.uniform(-5.0, 5.0)
            else:
                x, y = frame.offset(ctrl[0], max(25.0, ctrl[1] + jitter))
            controls.append((_r(x), _r(y)))
        start, end = point[br["from"]], point[br["to"]]
        full = [start, *controls, end]
        place_i = br["place_ctrl"] + 1
        place_pt = full[place_i]
        nodes.append({"id": br["place"], "x": place_pt[0], "y": place_pt[1], "name": br["place_name"]})
        dense = _catmull(full)                  # eine Kurve durch alle Punkte, am Ortsknoten geteilt (kein Knick)
        cut = place_i * CURVE_DETAIL
        halves = (("a", br["from"], br["place"], dense[:cut + 1], br["name_a"], start, place_pt),
                  ("b", br["place"], br["to"], dense[cut:], br["name_b"], place_pt, end))
        for suffix, nid_from, nid_to, curve, name, p_from, p_to in halves:
            pts = [(_r(x), _r(y)) for x, y in _resample(curve)]
            pts[0], pts[-1] = p_from, p_to
            length = _r(polyline_length(pts))
            h_from = node_h[br["from"]] if suffix == "a" else br["height"]
            h_to = br["height"] if suffix == "a" else node_h[br["to"]]
            edge_id = f"{br['key']}_{suffix}"
            edges.append({"id": edge_id, "from": nid_from, "to": nid_to, "name": name, "length_m": length,
                          "path": [list(p) for p in pts], "elevation": _profile(length, h_from, h_to)})
            branch_edges.setdefault(br["key"], []).append(edge_id)

    # H11c: Stadion (Knoten an der Ziellinie, Zufahrt, Rundkante, Rückweg); Vorgabe am Stadionknoten: zurück zur Küste
    site = stadium_site(frame)
    stadium_nodes, stadium_edges = _stadium_edges(site, point, node_h)
    nodes += stadium_nodes
    nodes[-1]["default_edge"] = "stadion_zurueck"
    edges += stadium_edges

    by_id = {e["id"]: e for e in edges}
    routes = []
    for rid, name, keys in ROUTES:
        chosen = {b["from"]: b for b in BRANCHES if b["key"] in keys}
        seq: list[str] = []
        skip_until: str | None = None
        for edge_id in default_ids:
            e = by_id[edge_id]
            if skip_until is not None:
                if e["from"] != skip_until:
                    continue
                skip_until = None
            if e["from"] in chosen:                     # Abzweig ersetzt die Küstenkanten bis zum Rückkehrknoten
                seq += branch_edges[chosen[e["from"]]["key"]]
                skip_until = chosen[e["from"]]["to"]
                continue
            seq.append(edge_id)
        routes.append({"id": rid, "name": name, "edges": seq,
                       "length_m": _r(sum(by_id[e]["length_m"] for e in seq))})
    loop = by_id["stadion_runde"]
    routes.append({"id": STADIUM_ROUTE[0], "name": STADIUM_ROUTE[1], "edges": ["stadion_runde"],
                   "length_m": _r(loop["length_m"])})
    return {"nodes": nodes, "edges": edges, "default_route": default_ids, "routes": routes}
