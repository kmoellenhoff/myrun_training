# SPDX-License-Identifier: EUPL-1.2
"""Lagunen-Atoll: Wegenetz – Ringweg (7 km, Standardroute) mit Holzstegen über die Lagune und einer Sandbankschleife.

Alles ist deterministisch (feste Kontrollpunkte). Netz:

- Ring: Knoten Perlmuttkai (Start/Hafen, Brückenkopf), Weggabel Seeschwalbenbank, Bankausgang, Weggabel Stegpfad, Delfinbucht,
  Stegpfad-Ausgang; Kanten `ring_1` … `ring_6`
- Stegpfad über die Lagune: `steg_nord` (Weggabel Stegpfad → Stelzenhain, ca. 1,2 km Holzsteg über das Wasser) und `steg_sued`
  (Stelzenhain → Stegpfad-Ausgang); beide `deck: true` (Steg auf Pfählen, kein Wegband)
- Sandbankschleife: `bank_zu` (Steg zur Seeschwalbenbank), zwei Wege um die Sandbank (`bank_ring` am Ufer zum Ring, `bank_lagune`
  am Ufer zur Lagune) und `bank_ab` (Steg zurück zum Ring)

Der Anleger (`n_anleger`, Ende des Hafenstegs) ist ein Knoten ohne Kanten: die Brücke (H16a, Stil `bridge`) schließt ihn an."""

from __future__ import annotations

import math

from .island_network import STEP_M, _catmull, _height_at, _profile, _r, _resample
from .lagoon_model import NODE_INDEX, RING_NODES, SANDBAR_H, Atoll, Sandbar
from .network import polyline_length

PROFILE_STEP_M = 20.0
PIER_LENGTH_M = 34.0
PIER_AT_M = 30.0                # Steg am Weg bei Streckenmeter 30
LANDING_FRAC = 0.72             # Wege auf der Sandbank verlaufen auf 72 % der Halbachsen (Strand bleibt ringsum)

NAMES = {"n_sandbank": "Seeschwalbenbank", "n_sandbank_aus": "Bankausgang Ost", "n_pfahldorf": "Stelzenhain",
         "n_anleger": "Brückenkopf Perlmuttkai"}
ROUTES = (
    ("ringrunde", "Atollring 7 km", ()),
    ("stegpfad", "Stegpfad über die Lagune", ("steg",)),
    ("sandbankschleife", "Sandbankschleife", ("bank",)),
    ("grosse_lagunenrunde", "Große Lagunenrunde", ("bank", "steg")),
)
DEFAULT_ROUTE_ID = ROUTES[0][0]
DECK_EDGES = ("steg_nord", "steg_sued", "bank_zu", "bank_ab")


def _wiggle(a: tuple[float, float], b: tuple[float, float], amp: float, waves: float = 1.0, phase: float = 0.0,
            count: int = 80) -> list[tuple[float, float]]:
    """Kurve von a nach b mit seitlicher Schwingung (an den Enden null): sanfte Biegungen eines Holzstegs."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / n, dx / n
    pts = []
    for i in range(count + 1):
        t = i / count
        off = amp * math.sin(math.pi * t) * math.sin(2 * math.pi * waves * t + phase)
        pts.append((a[0] + dx * t + nx * off, a[1] + dy * t + ny * off))
    return pts


def _edge(edge_id: str, nid_from: str, nid_to: str, name: str, pts: list[tuple[float, float]], h0: float, h1: float,
          deck: bool = False) -> dict:
    pts = [(_r(x), _r(y)) for x, y in pts]
    length = _r(polyline_length(pts))
    e = {"id": edge_id, "from": nid_from, "to": nid_to, "name": name, "length_m": length,
         "path": [list(p) for p in pts], "elevation": [[0.0, round(h0, 3)], [length, round(h0, 3)]] if abs(h0 - h1) < 1e-9
         else _profile(length, h0, h1)}
    if deck:
        e["deck"] = True
    return e


def _ellipse_arc(bar: Sandbar, side: float, count: int = 48) -> list[tuple[float, float]]:
    """Weg am Rand der Sandbank von der Westspitze (Winkel π) zur Ostspitze (0) über die Seite `side` (+1: links der Längsachse =
    Lagunenseite, −1: rechts = Ringseite), in Weltkoordinaten."""
    pts = []
    for i in range(count + 1):
        phi = math.pi + math.pi * i / count if side < 0 else math.pi - math.pi * i / count
        pts.append(bar.world(LANDING_FRAC * bar.rx * math.cos(phi), LANDING_FRAC * bar.ry * math.sin(phi)))
    return pts


def build_network(path: list[tuple[float, float]], profile: list[list[float]], frame, atoll: Atoll) -> tuple[dict, dict]:
    """Wegenetz zum Ringweg `path` (4-m-Punkte, ohne Wiederholung des Starts), Höhenprofil `profile` und `frame`
    (island3d._Frame). Liefert (network, extras); extras: Anleger, Stege (Polylinien), Sandbank-Landungen."""
    closed_path = list(path) + [path[0]]
    cum = [0.0]
    for a, b in zip(closed_path, closed_path[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    ids = [n[0] for n in RING_NODES]
    index = dict(NODE_INDEX)
    node_h = {nid: _height_at(profile, cum[index[nid]]) for nid in ids}
    point = {nid: (_r(closed_path[idx][0]), _r(closed_path[idx][1])) for nid, idx, _ in RING_NODES}
    nodes = [{"id": nid, "x": point[nid][0], "y": point[nid][1], "name": name} for nid, _, name in RING_NODES]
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
        edge_id = f"ring_{k + 1}"
        edges.append({"id": edge_id, "from": nid, "to": nxt, "name": "Atollring", "length_m": length,
                      "path": [list(p) for p in pts], "elevation": elev})
        default_ids.append(edge_id)

    stelzen, bank = atoll.sandbars
    # ---- Stegpfad über die Lagune: Steg von der Weggabel zur Sandbank Stelzenhain (Mitte) und weiter zum Stegpfad-Ausgang
    mid = (_r(stelzen.x), _r(stelzen.y))
    nodes.append({"id": "n_pfahldorf", "x": mid[0], "y": mid[1], "name": NAMES["n_pfahldorf"]})
    nord = _resample(_wiggle(point["n_steg_ab"], mid, 22.0, 1.0, 0.4), STEP_M)
    sued = _resample(_wiggle(mid, point["n_steg_an"], 20.0, 1.0, 2.2), STEP_M)
    for pts, (p0, p1) in ((nord, (point["n_steg_ab"], mid)), (sued, (mid, point["n_steg_an"]))):
        pts[0], pts[-1] = p0, p1
    edges.append(_edge("steg_nord", "n_steg_ab", "n_pfahldorf", "Stegpfad über die Lagune", nord, node_h["n_steg_ab"], SANDBAR_H, True))
    edges.append(_edge("steg_sued", "n_pfahldorf", "n_steg_an", "Stegpfad zurück zum Ring", sued, SANDBAR_H, node_h["n_steg_an"], True))

    # ---- Sandbankschleife: Steg zur Seeschwalbenbank, zwei Uferwege, Steg zurück zum Ring
    a_pt = bank.world(-LANDING_FRAC * bank.rx, 0.0)
    b_pt = bank.world(LANDING_FRAC * bank.rx, 0.0)
    a_pt, b_pt = (_r(a_pt[0]), _r(a_pt[1])), (_r(b_pt[0]), _r(b_pt[1]))
    nodes.append({"id": "n_sandbank", "x": a_pt[0], "y": a_pt[1], "name": NAMES["n_sandbank"], "default_edge": "bank_ring"})
    nodes.append({"id": "n_sandbank_aus", "x": b_pt[0], "y": b_pt[1], "name": NAMES["n_sandbank_aus"]})
    zu = _resample(_wiggle(point["n_bank_ab"], a_pt, 9.0, 1.0, 0.8), STEP_M)
    ab = _resample(_wiggle(b_pt, point["n_bank_an"], 9.0, 1.0, 2.6), STEP_M)
    zu[0], zu[-1], ab[0], ab[-1] = point["n_bank_ab"], a_pt, b_pt, point["n_bank_an"]
    edges.append(_edge("bank_zu", "n_bank_ab", "n_sandbank", "Steg zur Seeschwalbenbank", zu, node_h["n_bank_ab"], SANDBAR_H, True))
    for edge_id, name, side in (("bank_ring", "Sandbank, Ufer zum Ring", -1.0), ("bank_lagune", "Sandbank, Ufer zur Lagune", 1.0)):
        arc = _resample(_ellipse_arc(bank, side), STEP_M)
        arc[0], arc[-1] = a_pt, b_pt
        edges.append(_edge(edge_id, "n_sandbank", "n_sandbank_aus", name, arc, SANDBAR_H, SANDBAR_H))
    edges.append(_edge("bank_ab", "n_sandbank_aus", "n_bank_an", "Steg zurück zum Ring", ab, SANDBAR_H, node_h["n_bank_an"], True))

    # ---- Anleger: Knoten am Ende des Hafenstegs, ohne Kanten (die Brücke H16a verbindet ihn später)
    px, py, nx, ny = frame.at(PIER_AT_M)
    dock = (_r(px - nx * (PIER_LENGTH_M + 2.0)), _r(py - ny * (PIER_LENGTH_M + 2.0)))
    nodes.append({"id": "n_anleger", "x": dock[0], "y": dock[1], "name": NAMES["n_anleger"]})

    by_id = {e["id"]: e for e in edges}
    branches = {
        "bank": ("n_bank_ab", "n_bank_an", ["bank_zu", "bank_ring", "bank_ab"]),
        "steg": ("n_steg_ab", "n_steg_an", ["steg_nord", "steg_sued"]),
    }
    routes = []
    for rid, name, keys in ROUTES:
        chosen = {branches[k][0]: branches[k] for k in keys}
        seq: list[str] = []
        skip_until: str | None = None
        for edge_id in default_ids:
            e = by_id[edge_id]
            if skip_until is not None:
                if e["from"] != skip_until:
                    continue
                skip_until = None
            if e["from"] in chosen:
                _, to, branch_edges = chosen[e["from"]]
                seq += branch_edges
                skip_until = to
                continue
            seq.append(edge_id)
        routes.append({"id": rid, "name": name, "edges": seq, "length_m": _r(sum(by_id[e]["length_m"] for e in seq))})
    network = {"nodes": nodes, "edges": edges, "default_route": default_ids, "routes": routes}
    extras = {"dock": dock, "mid": mid, "bank_a": a_pt, "bank_b": b_pt,
              "decks": {e["id"]: [tuple(p) for p in e["path"]] for e in edges if e.get("deck")}}
    return network, extras
