# SPDX-License-Identifier: EUPL-1.2
"""Nebelinsel: Wegenetz – Küstenweg (9 km, Standardroute) mit Waldpfad und Leuchtfeuerpfad ins Inselinnere.

Alles ist deterministisch (feste Kontrollpunkte). Netz:

- Küste: Knoten Laternenkai (Start/Hafen, Anleger des Nebelboots), Weggabel Nebelwald, Waldausgang, Geisterbucht, Weggabel
  Leuchtfeuer, Feuerpfad-Ausgang; Kanten `kueste_1` … `kueste_6`
- Nebelwald (`wald_a`, `wald_b`, `wald_c`): von der Küste durch den Glühwürmchenwald über die Glühwürmchenlichtung zur Kuppe mit der
  Mooskapelle und zurück zur Küste
- Leuchtfeuerpfad (`feuer_a`, `feuer_b`): von der Küste hinauf zum Leuchtfeuer auf der Irrlichthöhe und zurück

Der Anleger (`n_anleger`, Ende des Hafenstegs) ist ein Knoten ohne Kanten: das Nebelboot (H16a, Stil `lantern`) schließt ihn an."""

from __future__ import annotations

import math
import random

from .island_network import PROFILE_STEP_M, STEP_M, _catmull, _height_at, _profile, _r, _resample, CURVE_DETAIL
from .nebel_model import COAST_NODES, HILL_H, KNOLL_H, NODE_INDEX
from .network import polyline_length

SEED = 1204
PIER_LENGTH_M = 34.0
PIER_AT_M = 30.0                # Steg am Weg bei Streckenmeter 30

NAMES = {"n_anleger": "Nebelboot-Anleger Laternenkai"}
# Abzweige: Start, Ziel, Orte [(Kontrollpunkt-Index, Knoten-ID, Name, echte Höhe m)], Kantennamen (je Teilstück), Kontrollpunkte
# [(Küstenmeter, landeinwärts m)]
BRANCHES = (
    {"key": "wald", "from": "n_wald_ab", "to": "n_wald_an",
     "places": ((2, "n_lichtung", "Glühwürmchenlichtung", 7.5), (4, "n_kapelle", "Mooskapelle", KNOLL_H)),
     "names": ("Waldpfad zur Glühwürmchenlichtung", "Pfad zur Mooskapelle", "Waldpfad zurück zur Küste"),
     "controls": [("a", -1390, 330), ("a", -1150, 280), ("a", -960, 60), ("a", -1020, -250), ("a", -760, -430), ("a", -440, -260), ("a", -230, -560), ("a", -360, -860)]},
    {"key": "feuer", "from": "n_feuer_ab", "to": "n_feuer_an",
     "places": ((3, "n_feuer", "Leuchtfeuer Irrlichthöhe", HILL_H),),
     "names": ("Pfad zum Leuchtfeuer", "Feuerpfad zur Küste"),
     "controls": [("a", 1090, -330), ("a", 900, -100), ("a", 1020, 130), ("a", 1330, 270), ("a", 1280, 470), ("a", 1040, 560)]},
)
ROUTES = (
    ("nebelkueste", "Nebelküste 9 km", ()),
    ("gluehwuermchenwald", "Glühwürmchenwald", ("wald",)),
    ("leuchtfeuerschleife", "Leuchtfeuer-Schleife", ("feuer",)),
    ("grosse_nebelrunde", "Große Nebelrunde", ("wald", "feuer")),
)
DEFAULT_ROUTE_ID = ROUTES[0][0]


def hill_centers(frame) -> dict[str, tuple[float, float]]:
    """Mittelpunkte der beiden Kuppen (Kurskoordinaten): Mooskapelle und Leuchtfeuer = die Ortsknoten der Abzweige."""
    out = {}
    for br in BRANCHES:
        for ctrl_i, nid, _name, _h in br["places"]:
            if nid in ("n_kapelle", "n_feuer"):
                ctrl = br["controls"][ctrl_i]
                out[nid] = (float(ctrl[1]), float(ctrl[2])) if ctrl[0] == "a" else frame.offset(ctrl[0], max(25.0, ctrl[1]))
    return out


def build_network(path: list[tuple[float, float]], profile: list[list[float]], frame) -> tuple[dict, dict]:
    """Wegenetz zum Küstenweg `path` (4-m-Punkte, ohne Wiederholung des Starts), Höhenprofil `profile` und `frame`
    (island3d._Frame). Liefert (network, extras); extras: Anleger, Pfade der Abzweige."""
    rng = random.Random(SEED)
    closed_path = list(path) + [path[0]]
    cum = [0.0]
    for a, b in zip(closed_path, closed_path[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    ids = [n[0] for n in COAST_NODES]
    index = dict(NODE_INDEX)
    node_h = {nid: _height_at(profile, cum[index[nid]]) for nid in ids}
    point = {nid: (_r(closed_path[idx][0]), _r(closed_path[idx][1])) for nid, idx, _ in COAST_NODES}
    nodes = [{"id": nid, "x": point[nid][0], "y": point[nid][1], "name": name} for nid, _, name in COAST_NODES]
    edges: list[dict] = []
    default_ids: list[str] = []
    for k, nid in enumerate(ids):
        nxt = ids[(k + 1) % len(ids)]
        i0, i1 = index[nid], index[nxt] if k + 1 < len(ids) else len(path)
        pts = [(_r(x), _r(y)) for x, y in closed_path[i0:i1 + 1]]
        length = _r(polyline_length(pts))
        d0 = cum[i0]
        dist = sorted({round(min(length, i * PROFILE_STEP_M), 3) for i in range(int(length // PROFILE_STEP_M) + 1)} | {length})
        elev = [[d, round(_height_at(profile, d0 + d * (cum[i1] - cum[i0]) / length), 3)] for d in dist]
        edge_id = f"kueste_{k + 1}"
        edges.append({"id": edge_id, "from": nid, "to": nxt, "name": "Nebelküste", "length_m": length,
                      "path": [list(p) for p in pts], "elevation": elev})
        default_ids.append(edge_id)

    branch_edges: dict[str, list[str]] = {}
    for br in BRANCHES:
        controls = []
        for ctrl in br["controls"]:
            if ctrl[0] == "a":                 # absolute Kurskoordinaten (quer durchs Inselinnere)
                x, y = ctrl[1] + rng.uniform(-4.0, 4.0), ctrl[2] + rng.uniform(-4.0, 4.0)
            else:                              # (Küstenmeter, landeinwärts m)
                x, y = frame.offset(ctrl[0] + rng.uniform(-4.0, 4.0), max(25.0, ctrl[1] + rng.uniform(-5.0, 5.0)))
            controls.append((_r(x), _r(y)))
        start, end = point[br["from"]], point[br["to"]]
        full = [start, *controls, end]
        dense = _catmull(full)                  # eine Kurve durch alle Punkte, an den Ortsknoten geteilt (kein Knick)
        cuts = [0] + [(ci + 1) * CURVE_DETAIL for ci, *_ in br["places"]] + [len(dense) - 1]
        stops = [(br["from"], start, node_h[br["from"]])]
        for ci, nid, name, h in br["places"]:
            p = full[ci + 1]
            nodes.append({"id": nid, "x": p[0], "y": p[1], "name": name})
            stops.append((nid, p, h))
        stops.append((br["to"], end, node_h[br["to"]]))
        for part in range(len(stops) - 1):
            (nid_from, p_from, h_from), (nid_to, p_to, h_to) = stops[part], stops[part + 1]
            curve = dense[cuts[part]:cuts[part + 1] + 1]
            pts = [(_r(x), _r(y)) for x, y in _resample(curve)]
            pts[0], pts[-1] = p_from, p_to
            length = _r(polyline_length(pts))
            edge_id = f"{br['key']}_{'abc'[part]}"
            edges.append({"id": edge_id, "from": nid_from, "to": nid_to, "name": br["names"][part], "length_m": length,
                          "path": [list(p) for p in pts], "elevation": _profile(length, h_from, h_to)})
            branch_edges.setdefault(br["key"], []).append(edge_id)

    # ---- Anleger: Knoten am Ende des Hafenstegs, ohne Kanten (das Nebelboot H16a verbindet ihn später)
    px, py, nx, ny = frame.at(PIER_AT_M)
    dock = (_r(px - nx * (PIER_LENGTH_M + 2.0)), _r(py - ny * (PIER_LENGTH_M + 2.0)))
    nodes.append({"id": "n_anleger", "x": dock[0], "y": dock[1], "name": NAMES["n_anleger"]})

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
        routes.append({"id": rid, "name": name, "edges": seq, "length_m": _r(sum(by_id[e]["length_m"] for e in seq))})
    network = {"nodes": nodes, "edges": edges, "default_route": default_ids, "routes": routes}
    return network, {"dock": dock, "branch_edges": branch_edges}
