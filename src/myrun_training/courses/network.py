# SPDX-License-Identifier: EUPL-1.2
"""H11: Wegenetz eines 3D-Kurses – Modell, Routenführung je Training und Geometrie der gelaufenen Kantenfolge.

Reine Rechenlogik für die Anzeige (keine Befehle an das Laufband). Format: `course3d["network"]`
(Knoten, Kanten mit Pfad/Länge/Höhenprofil, `default_route`, `routes`), geprüft von `course3d.validate_course3d`.

Ablauf im Training: Die Position ist distanzgenau, also der Fortschritt entlang der tatsächlich gewählten Kantenfolge
(erste Kante = erste Kante der Standardroute, Startdistanz 0). An jedem Knoten mit mehreren ausgehenden Kanten
(Kreuzung) gilt eine vorab gesetzte Wahl, sonst die Standardroute (siehe `Network.default_out`). Kanten sind gerichtet
(`from` → `to`); Gegenkanten erlauben ausdrücklich gewähltes Wenden. Eine Kante darf eine Schleife sein (`from` == `to`, H11c: Stadionrunde); die
Folge der Kanten bleibt eindeutig, weil jede Passage des Knotens eine neue Wahl (oder die Vorgabe) verbraucht."""

from __future__ import annotations

import math
import copy
from bisect import bisect_right
from dataclasses import dataclass

from ..errors import MyRunError
from .scene3d import height_at

NEXT_JUNCTION_RANGE_M = 200.0       # nächste Kreuzung wird im Snapshot erst ab dieser Entfernung gemeldet
STRAIGHT_LIMIT_DEG = 20.0           # bis zu dieser Abweichung gilt „geradeaus“
HEADING_SPAN_M = 12.0               # Strecke für die Richtungsbestimmung am Knoten


class RouteChoiceError(MyRunError):
    """Ungültige oder verspätete Wahl an einer Kreuzung. `kind`: "invalid" (400) oder "conflict" (409)."""

    def __init__(self, message: str, kind: str = "invalid") -> None:
        super().__init__(message)
        self.kind = kind


def polyline_length(points: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def base_edge_id(edge_id: str) -> str:
    """ID der ursprünglichen Kante, auch mit Inselpräfix."""
    return edge_id[:-2] if edge_id.endswith("~r") else edge_id


def bidirectional_network(data: dict) -> dict:
    """Ergänzt Gegenkanten einmalig; Fähren besitzen eigene gerichtete Betriebswege."""
    result = copy.deepcopy(data)
    edges = result["edges"]
    ids = {e["id"] for e in edges}
    for edge in list(edges):
        rid = edge["id"] + "~r"
        if edge.get("reverse_of") or (edge.get("ferry") and not edge["id"].split("/")[-1].startswith("steg_")) or edge.get("transfer") or rid in ids:
            continue
        rev = copy.deepcopy(edge)
        rev.update(id=rid, reverse_of=edge["id"], **{"from": edge["to"], "to": edge["from"]})
        rev["path"] = list(reversed(rev["path"]))
        length = float(edge["length_m"])
        rev["elevation"] = [[round(length - float(x), 6), y] for x, y in reversed(edge.get("elevation", []))]
        edges.append(rev)
        ids.add(rid)
    return result


class Network:
    """Gerichteter Graph aus `course3d["network"]` (nur lesend; geteilte Kursdaten werden nicht verändert)."""

    def __init__(self, data: dict) -> None:
        self.nodes: dict[str, dict] = {n["id"]: n for n in data["nodes"]}
        self.edges: dict[str, dict] = {e["id"]: e for e in data["edges"]}
        self.out: dict[str, list[str]] = {n: [] for n in self.nodes}
        for e in data["edges"]:
            self.out[e["from"]].append(e["id"])
        self.default_route: list[str] = list(data["default_route"])
        self.routes: list[dict] = list(data.get("routes") or [])
        self._default_at: dict[str, str] = {}
        for n in data["nodes"]:         # H11c: ausdrücklich vorgegebene Ausgangskante eines Knotens (z. B. am Stadion)
            if n.get("default_edge") in self.out.get(n["id"], ()):
                self._default_at[n["id"]] = n["default_edge"]
        for edge_id in self.default_route:
            self._default_at.setdefault(self.edges[edge_id]["from"], edge_id)

    def length(self, edge_id: str) -> float:
        return float(self.edges[edge_id]["length_m"])

    def default_out(self, node_id: str) -> str | None:
        """Kante, auf der es ohne Wahl am Knoten weitergeht: die Standardroute, sonst die geradeaus verlaufende."""
        outs = self.out.get(node_id) or []
        if not outs:
            return None
        if node_id in self._default_at:
            return self._default_at[node_id]
        if len(outs) == 1:
            return outs[0]
        return min(outs, key=lambda e: abs(self.turn_deg(self.incoming_edge(node_id), e)))

    def incoming_edge(self, node_id: str) -> str | None:
        for edge_id in reversed(self.default_route):
            if self.edges[edge_id]["to"] == node_id:
                return edge_id
        return next((e["id"] for e in self.edges.values() if e["to"] == node_id), None)

    # ---- Richtungen
    def _heading(self, edge_id: str, at_end: bool) -> float | None:
        path = self.edges[edge_id]["path"]
        pts = path[::-1] if at_end else path
        origin, acc, far = pts[0], 0.0, pts[0]
        for p in pts[1:]:
            acc += math.dist(far, p)
            far = p
            if acc >= HEADING_SPAN_M:
                break
        if far == origin:
            return None
        angle = math.atan2(far[1] - origin[1], far[0] - origin[0])
        return angle + math.pi if at_end else angle      # Laufrichtung am Ende der Kante

    def turn_deg(self, incoming: str | None, outgoing: str) -> float:
        """Abbiegewinkel in Grad (positiv = links, Kurskoordinaten mit y nach Norden); 0 ohne Eingang."""
        if incoming is None:
            return 0.0
        a, b = self._heading(incoming, True), self._heading(outgoing, False)
        if a is None or b is None:
            return 0.0
        return math.degrees(math.atan2(math.sin(b - a), math.cos(b - a)))

    def directions(self, incoming: str | None, outs: list[str]) -> dict[str, str]:
        """Richtung je ausgehender Kante: höchstens eine Kante gilt als „geradeaus“ (die mit dem kleinsten Winkel,
        sofern unter `STRAIGHT_LIMIT_DEG`); alle anderen sind „links“ bzw. „rechts“ nach dem Vorzeichen."""
        turns = {e: self.turn_deg(incoming, e) for e in outs}
        straight = min(turns, key=lambda e: abs(turns[e]))
        out = {}
        for e, turn in turns.items():
            if e == straight and abs(turn) < STRAIGHT_LIMIT_DEG:
                out[e] = "geradeaus"
            else:
                out[e] = "links" if turn > 0 else "rechts"
        for side, other in (("links", "rechts"), ("rechts", "links")):      # H16a: nie zwei gleiche Richtungen (Umkehr am Steg)
            same = [e for e in outs if out[e] == side]
            if len(same) > 1 and not any(out[e] == other for e in outs):
                out[max(same, key=lambda e: abs(turns[e]))] = other
        return out

    def outgoing(self, node_id: str, incoming: str | None) -> list[str]:
        return [e for e in self.out.get(node_id, ())
                if not (self.edges[e].get("ferry") and self.edges[e].get("reverse_of"))
                and (incoming is None or not (base_edge_id(e) == base_edge_id(incoming) and e != incoming))]

    def option_name(self, edge_id: str) -> str:
        edge = self.edges[edge_id]
        if not edge.get("reverse_of"):
            return edge["name"]
        if edge["from"] == edge["to"]:
            return edge["name"] + " (Gegenrichtung)"
        return "Richtung " + self.nodes[edge["to"]]["name"]

    def is_junction(self, node_id: str) -> bool:
        return len(self.out.get(node_id) or []) >= 2


@dataclass
class Segment:
    edge_id: str
    start_m: float
    end_m: float
    edge_offset_m: float = 0.0


class RouteTracker:
    """Führt die gewählte Kantenfolge eines Trainings. `advance(distance)` verlängert sie bis zur Distanz; Wahlen
    werden erst an der Kreuzung verbraucht. Distanzen sind monoton (die Distanz des Trainings wächst nur)."""

    def __init__(self, network: Network, route_id: str | None = None) -> None:
        self.net = network
        self.route_id = route_id
        self.route_name: str | None = None
        self._route_edges = list(network.default_route)
        self._route_cum: list[float] = []               # kumulative Startdistanzen je Routenkante (Ende = Gesamtlänge)
        default_route = next((r for r in network.routes if r.get("edges") == self._route_edges), None)
        self._progress_name = str((default_route or {}).get("name") or "Standardroute")
        self._prefer: dict[str, str] = {}               # Knoten -> bevorzugte Ausgangskante der gewählten Route
        self._seq_turns = 0
        self._seq: list[str] | None = None              # H16a: Archipel-Route (Kante für Kante, Knoten dürfen mehrfach vorkommen)
        first = network.default_route[0]
        if route_id is not None:
            route = next((r for r in network.routes if r.get("id") == route_id), None)
            if route is None or not route.get("edges"):
                raise RouteChoiceError("Unbekannte Route")
            self.route_name = str(route.get("name") or route_id)
            self._progress_name = self.route_name
            self._route_edges = list(route["edges"])
            if route.get("sequence"):
                self._seq = list(route["edges"])
            else:
                for edge_id in route["edges"]:
                    self._prefer.setdefault(network.edges[edge_id]["from"], edge_id)
            first = route["edges"][0]
        cum = [0.0]
        for eid in self._route_edges:
            cum.append(cum[-1] + network.length(eid))
        self._route_cum = cum
        self.segments: list[Segment] = [Segment(first, 0.0, network.length(first))]
        self.pending: dict[str, str] = {}               # Knoten -> gewählte Kante (für die nächste Passage)
        self.taken: list[dict] = []                     # tatsächlich verwendete Wahlen
        self.deviates = False                           # irgendwo vom Standardweg abgewichen
        self._profile_ver: int = 0
        self._profile_cache: tuple | None = None

    def default_edge(self, node_id: str, idx: int | None = None) -> str | None:
        """Vorgabe am Knoten: Kante der gewählten Route, sonst `Network.default_out` (Standardweg). `idx` ist der Index der
        Kante in der Kantenfolge (H16a: Archipel-Routen führen die Kanten der Reihe nach, auch bei mehrfach besuchten Knoten)."""
        if self._seq is not None and idx is not None and max(0, idx - self._seq_turns) < len(self._seq):
            want = self._seq[max(0, idx - self._seq_turns)]
            if want in self.net.out.get(node_id, ()):
                return want
        pref = self._prefer.get(node_id)
        if pref is not None and pref in self.net.out.get(node_id, ()):
            return pref
        return self.net.default_out(node_id)

    def resolved_default(self, node_id: str, incoming: str, idx: int) -> str | None:
        """Wählbare Vorgabe, bei Gegenrichtung möglichst rückwärts auf der Route."""
        allowed = self.net.outgoing(node_id, incoming)
        if not allowed:
            return None
        edge = self.net.edges[incoming]
        if edge.get("reverse_of"):
            original = edge["reverse_of"]
            route = self._route_edges
            for i, eid in enumerate(route):
                if eid == original:
                    predecessor = route[i - 1] + "~r" if i or not self._seq else None
                    if predecessor in allowed:
                        return predecessor
        default = self.default_edge(node_id, idx)
        if default in allowed:
            return default
        return min(allowed, key=lambda e: abs(self.net.turn_deg(incoming, e)))

    # ---- Fortschreiben
    def _append_next(self) -> None:
        last = self.segments[-1]
        node = self.net.edges[last.edge_id]["to"]
        allowed = self.net.outgoing(node, last.edge_id)
        default = self.resolved_default(node, last.edge_id, len(self.segments))
        edge_id = self.pending.pop(node, None)
        if edge_id is None or edge_id not in allowed:
            edge_id = default
        elif edge_id != default:
            self.deviates = True
            self.taken.append({"node_id": node, "edge_id": edge_id, "at_m": round(last.end_m, 1)})
        if edge_id is None:
            raise RouteChoiceError("Wegenetz endet an einem Knoten ohne weitere Kante", "conflict")
        self.segments.append(Segment(edge_id, last.end_m, last.end_m + self.net.length(edge_id)))
        self._profile_ver += 1

    def advance(self, distance_m: float) -> None:
        d = max(0.0, float(distance_m))
        guard = 0
        while d >= self.segments[-1].end_m:
            self._append_next()
            guard += 1
            if guard > 100_000:
                raise RuntimeError("Routenführung läuft nicht ab")

    def segment_at(self, distance_m: float) -> Segment:
        self.advance(distance_m)
        d = max(0.0, distance_m)
        if d >= self.segments[-1].start_m:
            return self.segments[-1]
        starts = [s.start_m for s in self.segments]
        return self.segments[max(0, bisect_right(starts, d) - 1)]

    # ---- Abfragen
    def edges_ahead(self, distance_m: float, ahead_m: float) -> list[tuple[str, float]]:
        """Kanten (ID, Startdistanz) von der Kante unter `distance_m` bis mindestens `ahead_m` voraus. Verändert nichts:
        gesetzte Wahlen (`pending`) bleiben unverbraucht, jenseits der bekannten Folge gilt die Wahl bzw. Vorgabe."""
        seg = self.segment_at(distance_m)
        i = self.segments.index(seg)
        out = [(s.edge_id, s.start_m - s.edge_offset_m) for s in self.segments[i:]]
        end = self.segments[-1].end_m
        edge_id = self.segments[-1].edge_id
        limit = max(0.0, float(distance_m)) + max(0.0, float(ahead_m))
        idx = len(self.segments)
        for _ in range(10_000):
            if end > limit:
                break
            node = self.net.edges[edge_id]["to"]
            nxt = self.pending.get(node)
            allowed = self.net.outgoing(node, edge_id)
            if nxt is None or nxt not in allowed:
                nxt = self.resolved_default(node, edge_id, idx)
            if nxt is None:
                break
            out.append((nxt, end))
            end += self.net.length(nxt)
            edge_id = nxt
            idx += 1
        return out

    def position(self, distance_m: float) -> tuple[str, float]:
        """(Kanten-ID, Versatz in m auf der Kante)."""
        seg = self.segment_at(distance_m)
        return seg.edge_id, seg.edge_offset_m + max(0.0, min(float(distance_m) - seg.start_m, seg.end_m - seg.start_m))

    def _upcoming(self, distance_m: float) -> tuple[str, str, float, int] | None:
        seg = self.segment_at(distance_m)
        edge_id, remaining = seg.edge_id, seg.end_m - max(0.0, float(distance_m))
        idx = self.segments.index(seg) + 1          # Index der Kante nach der aktuellen in der Kantenfolge
        for _ in range(len(self.net.edges) + 2):
            node = self.net.edges[edge_id]["to"]
            outs = self.net.outgoing(node, edge_id)
            if len(outs) >= 2:
                return node, edge_id, remaining, idx
            nxt = self.resolved_default(node, edge_id, idx)
            if nxt is None:
                return None
            edge_id = nxt
            remaining += self.net.length(edge_id)
            idx += 1
        return None

    def upcoming(self, distance_m: float) -> tuple[str, str, float] | None:
        """Nächste Kreuzung vor der Distanz: (Knoten, Kante, auf der man sie erreicht, Restdistanz in m) oder None."""
        up = self._upcoming(distance_m)
        return None if up is None else up[:3]

    def next_junction(self, distance_m: float, within_m: float = NEXT_JUNCTION_RANGE_M) -> dict | None:
        up4 = self._upcoming(distance_m)
        if up4 is None or up4[2] > within_m:
            return None
        node, incoming, remaining, idx = up4
        net = self.net
        outs = net.outgoing(node, incoming)
        dirs = net.directions(incoming, outs)
        options = [{"edge_id": e, "name": net.option_name(e), "length_m": round(net.length(e), 1),
                    "direction": dirs[e]} for e in outs]
        order = {"links": 0, "geradeaus": 1, "rechts": 2}
        options.sort(key=lambda o: order[o["direction"]])
        out = {"node_id": node, "name": net.nodes[node]["name"], "distance_m": round(remaining, 1),
               "options": options, "default_edge_id": self.resolved_default(node, incoming, idx)}
        if node in self.pending:
            out["chosen_edge_id"] = self.pending[node]
        return out

    def choose(self, distance_m: float, node_id: str, edge_id: str) -> dict:
        """Wahl für die nächste Kreuzung. `RouteChoiceError`: kind "invalid" (unbekannt/ungültig) oder "conflict"
        (nicht die nächste Kreuzung, z. B. schon passiert). Liefert {node_id, edge_id, distance_m}."""
        if node_id not in self.net.nodes:
            raise RouteChoiceError("Unbekannter Knoten")
        if edge_id not in self.net.edges or edge_id not in self.net.out[node_id]:
            raise RouteChoiceError("Diese Kante geht nicht von diesem Knoten ab")
        if not self.net.is_junction(node_id):
            raise RouteChoiceError("An diesem Knoten gibt es keine Auswahl")
        up = self.upcoming(distance_m)        # verlängert zuerst bis zur aktuellen Distanz: später Wahl gilt nicht rückwirkend
        if up is None or up[0] != node_id:
            raise RouteChoiceError("Die Wahl gilt nur für die nächste Kreuzung" + (
                f" ({self.net.nodes[up[0]]['name']})" if up else "") + "; diese Kreuzung wurde schon passiert oder "
                "liegt weiter voraus", "conflict")
        if edge_id not in self.net.outgoing(node_id, up[1]):
            raise RouteChoiceError("Wenden ist nur ausdrücklich möglich")
        self.pending[node_id] = edge_id
        return {"node_id": node_id, "edge_id": edge_id, "distance_m": round(up[2], 1)}

    def can_turn(self, distance_m: float) -> bool:
        seg = self.segment_at(distance_m)
        edge = self.net.edges[seg.edge_id]
        reverse = edge.get("reverse_of") or seg.edge_id + "~r"
        return reverse in self.net.edges

    def turn(self, distance_m: float) -> dict:
        d = max(0.0, float(distance_m))
        seg = self.segment_at(d)
        edge = self.net.edges[seg.edge_id]
        reverse = edge.get("reverse_of") or seg.edge_id + "~r"
        if reverse not in self.net.edges:
            raise RouteChoiceError("Wenden auf dieser Kante nicht möglich", "conflict")
        offset = self.net.length(seg.edge_id) - (seg.edge_offset_m + d - seg.start_m)
        i = self.segments.index(seg)
        self.segments = self.segments[:i + 1]
        seg.end_m = d
        self.segments.append(Segment(reverse, d, d + self.net.length(reverse) - offset, offset))
        self.pending.clear()
        self._seq_turns += 1
        self._profile_ver += 1
        self.deviates = True
        effective = self.segment_at(d)
        return {"edge_id": effective.edge_id, "edge_offset_m": effective.edge_offset_m + d - effective.start_m, "at_m": d}

    def summary(self, distance_m: float) -> dict:
        """Gewählte Kantenfolge mit Startdistanz je Kante (nur bis zur Distanz) für summary.json."""
        self.advance(distance_m)
        d = max(0.0, float(distance_m))
        segs = [s for s in self.segments if s.start_m <= d or s is self.segments[0]]
        return {"edges": [{"edge_id": s.edge_id, "start_m": round(s.start_m, 3),
                           "length_m": round(s.end_m - s.start_m, 3),
                           **({"edge_offset_m": round(s.edge_offset_m, 3)} if s.edge_offset_m else {})} for s in segs],
                "choices": list(self.taken), "deviates": self.deviates, "route_id": self.route_id}

    def route_progress(self, distance_m: float) -> dict | None:
        """Fortschritt entlang der gewählten oder der Standardroute (reine Anzeige).

        Liefert `{route_id, name, total_m, done_m, remaining_m, state}` mit `state` in `"on"`, `"off"`, `"done"`.
        Funktioniert für normale Routen und Archipel-Folgen (`sequence`), auch bei mehrfach besuchten Knoten/Kanten."""
        if not self._route_edges:
            return None
        d = max(0.0, float(distance_m))
        cur = self.segment_at(d)
        total = self._route_cum[-1]
        route = self._route_edges
        cur_idx = next(i for i, s in enumerate(self.segments) if s is cur)
        walked = self.segments[:cur_idx + 1]
        pos = 0
        on_route = False
        completed = False
        for seg in walked:
            if completed:
                continue
            is_last = seg is cur
            edge_len = self.net.length(seg.edge_id)
            if is_last:
                end_off = seg.edge_offset_m + max(0.0, min(d - seg.start_m, seg.end_m - seg.start_m))
            else:
                end_off = seg.edge_offset_m + (seg.end_m - seg.start_m)
            finished_edge = (not is_last) and (end_off >= edge_len - 1e-3)
            if pos < len(route) and seg.edge_id == route[pos]:
                on_route = True
                if finished_edge:
                    pos += 1
                    if pos >= len(route):
                        completed = True
            elif on_route and pos < len(route) and seg.edge_id == route[pos] + "~r":
                on_route = False
            elif pos > 0 and seg.edge_id == route[pos - 1] + "~r":
                on_route = False
                pos -= 1
            elif pos < len(route) and seg.edge_id == route[pos] + "~r":
                on_route = False
            else:
                ahead = next((k for k in range(pos, len(route)) if route[k] == seg.edge_id), None)
                if ahead is not None:
                    pos = ahead
                    on_route = True
                    if finished_edge:
                        pos += 1
                        if pos >= len(route):
                            completed = True
                elif self._seq is None:
                    behind = next((k for k in range(pos - 1, -1, -1) if route[k] == seg.edge_id), None)
                    if behind is not None:
                        pos = behind
                        on_route = True
                        if finished_edge:
                            pos += 1
                            if pos >= len(route):
                                completed = True
                    else:
                        on_route = False
                else:
                    on_route = False
        base = {"route_id": self.route_id, "name": self._progress_name, "total_m": round(total, 1)}
        if completed:
            return {**base, "done_m": round(total, 1), "remaining_m": 0.0, "state": "done"}
        if on_route and pos < len(route):
            cur_off = cur.edge_offset_m + max(0.0, min(d - cur.start_m, cur.end_m - cur.start_m))
            done = max(0.0, min(total, self._route_cum[pos] + cur_off))
            return {**base, "done_m": round(done, 1), "remaining_m": round(max(0.0, total - done), 1), "state": "on"}
        return {**base, "done_m": None, "remaining_m": None, "state": "off"}

    def route_profile(self, distance_m: float, back_m: float = 1000.0, ahead_m: float = 2500.0,
                      max_points: int = 200) -> list[list[float]]:
        """Höhenprofil `[[distanz_m, höhe_m], ...]` in Trainingsdistanz entlang der gelaufenen Kanten
        (`back_m` zurück) plus Vorschau (`ahead_m` voraus nach Wahl bzw. Vorgabe). Gecacht je Kante/Stand."""
        d = max(0.0, float(distance_m))
        back = max(0.0, float(back_m))
        ahead = max(0.0, float(ahead_m))
        limit_pts = max(2, int(max_points))
        cur = self.segment_at(d)
        cur_idx = next(i for i, s in enumerate(self.segments) if s is cur)
        key = (cur_idx, self._profile_ver, tuple(sorted(self.pending.items())),
               float(back_m), float(ahead_m), int(max_points))
        if self._profile_cache is not None and self._profile_cache[0] == key:
            return self._profile_cache[1]

        win_start = max(0.0, cur.start_m - back)
        win_end = cur.end_m + ahead
        spans: list[tuple[str, float, float, float]] = []

        for s in self.segments[:cur_idx + 1]:
            if s.end_m <= win_start:
                continue
            a = max(s.start_m, win_start)
            b = s.end_m
            if b > a:
                spans.append((s.edge_id, a, b, s.edge_offset_m + (a - s.start_m)))

        for s in self.segments[cur_idx + 1:]:
            if s.start_m >= win_end:
                break
            a = max(s.start_m, win_start)
            b = min(s.end_m, win_end)
            if b > a:
                spans.append((s.edge_id, a, b, s.edge_offset_m + (a - s.start_m)))

        if self.segments[-1].end_m < win_end:
            ahead_raw = self.edges_ahead(cur.start_m, (cur.end_m - cur.start_m) + ahead)
            known_count = len(self.segments) - cur_idx
            for eid, start_m in ahead_raw[known_count:]:
                if start_m >= win_end:
                    break
                b = min(win_end, start_m + self.net.length(eid))
                if b > start_m:
                    spans.append((eid, start_m, b, 0.0))

        raw: list[tuple[float, float]] = []

        def _add(t: float, h: float) -> None:
            if raw and abs(t - raw[-1][0]) < 1e-6:
                return
            raw.append((t, h))

        for eid, t_start, t_end, off_start in spans:
            elev = self.net.edges[eid].get("elevation") or []
            off_end = off_start + (t_end - t_start)
            _add(t_start, height_at(elev, off_start))
            for pt in elev:
                x = float(pt[0])
                if off_start + 1e-6 < x < off_end - 1e-6:
                    _add(t_start + (x - off_start), float(pt[1]))
            _add(t_end, height_at(elev, off_end))

        if len(raw) > limit_pts:
            last_idx = len(raw) - 1
            raw = [raw[round(i * last_idx / (limit_pts - 1))] for i in range(limit_pts)]

        pts = [[round(t, 1), round(h, 2)] for t, h in raw]
        self._profile_cache = (key, pts)
        return pts


class RouteGeometry:
    """Weg der gelaufenen Kantenfolge in lokalen Metern: `local_at(distance)` (für FIT-GPS und Historie)."""

    def __init__(self, network_data: dict, edges: list[tuple[str, float] | tuple[str, float, float]]) -> None:
        net = {e["id"]: e for e in network_data["edges"]}
        if not edges:
            raise ValueError("Leere Kantenfolge")
        self._segs: list[tuple[float, float, list, list[float]]] = []   # (Start, Länge, Punkte, kumuliert)
        for item in edges:
            edge_id, start = item[:2]
            offset = float(item[2]) if len(item) > 2 else 0.0
            edge = net[edge_id]
            pts = [(float(x), float(y)) for x, y in edge["path"]]
            cum = [0.0]
            for a, b in zip(pts, pts[1:]):
                cum.append(cum[-1] + math.dist(a, b))
            self._segs.append((float(start) - offset, float(edge["length_m"]), pts, cum))
        self._starts = [float(item[1]) for item in edges]
        self.length_m = self._segs[-1][0] + self._segs[-1][1]

    def local_at(self, distance_m: float) -> tuple[float, float]:
        d = max(0.0, float(distance_m))
        start, length, pts, cum = self._segs[max(0, bisect_right(self._starts, d) - 1)]
        f = max(0.0, min(1.0, (d - start) / length)) if length > 0 else 0.0
        along = f * cum[-1]
        i = min(max(bisect_right(cum, along) - 1, 0), len(pts) - 2)
        seg = cum[i + 1] - cum[i]
        t = (along - cum[i]) / seg if seg > 0 else 0.0
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        return x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
