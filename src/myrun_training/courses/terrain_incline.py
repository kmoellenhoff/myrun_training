# SPDX-License-Identifier: EUPL-1.2
"""H11b: Geländesteigung auf dem Wegenetz für den Modus „Insel steuert Steigung“ (reine Rechenfunktionen).

Aus dem Höhenprofil der Kanten entlang der tatsächlichen Kantenfolge (`RouteTracker`) wird die Steigung voraus
berechnet. Es sind die echten Höhenwerte (nicht die optische Überhöhung der 3D-Ansicht). Die Funktionen sind frei von
Befehlen an das Laufband; gesendet wird ausschließlich über die Engine (SafetyGuard, nur bei laufendem Band)."""

from __future__ import annotations

import math

from .network import RouteTracker
from .scene3d import height_at

TERRAIN_WINDOW_M = 40.0        # Vorausfenster: das Band braucht einige Sekunden für die Verstellung
TERRAIN_STEP_PCT = 0.5         # Stufung der Bandsteigung
STRENGTH_DEFAULT_PCT = 100.0


def route_height(tracker: RouteTracker, edges: list[tuple[str, float]], distance_m: float) -> float:
    """Höhe in m bei der Routendistanz; `edges` = Kantenfolge mit Startdistanz (aus `RouteTracker.edges_ahead`)."""
    net = tracker.net
    edge_id, start = edges[0]
    for eid, s in edges:
        if s > distance_m:
            break
        edge_id, start = eid, s
    edge = net.edges[edge_id]
    offset = max(0.0, min(distance_m - start, float(edge["length_m"])))
    return height_at(edge.get("elevation") or [], offset)


def raw_slope_pct(tracker: RouteTracker, distance_m: float, window_m: float = TERRAIN_WINDOW_M) -> float:
    """Geländesteigung in % als Höhendifferenz über das Fenster `window_m` voraus (negativ bergab)."""
    d = max(0.0, float(distance_m))
    edges = tracker.edges_ahead(d, window_m)
    for (eid, start), nxt in zip(edges, [*edges[1:], (None, math.inf)]):     # H16a: Steg und Überfahrt sind immer flach (0 %)
        if tracker.net.edges[eid].get("flat") and start < d + window_m and nxt[1] > d:
            return 0.0
    return (route_height(tracker, edges, d + window_m) - route_height(tracker, edges, d)) / window_m * 100.0


def band_incline_pct(raw_pct: float, strength_pct: float = STRENGTH_DEFAULT_PCT) -> float:
    """Bandsteigung aus der Geländesteigung: mal Stärke (0–100 %), bergab 0, auf 0,5-%-Stufen gerundet."""
    strength = max(0.0, min(100.0, float(strength_pct))) / 100.0
    value = max(0.0, raw_pct * strength)
    return math.floor(value / TERRAIN_STEP_PCT + 0.5) * TERRAIN_STEP_PCT
