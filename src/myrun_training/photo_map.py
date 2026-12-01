# SPDX-License-Identifier: EUPL-1.2
"""Fotokarte aus der gespeicherten Historien-Spur (ohne Netzwerk).

``track`` entspricht HistoryStore.track(include_distances=True): Punkte und ihre
absoluten Sample-Distanzen sind parallel angeordnet. Lokale Punkte sind [x, y],
GPS-Punkte [Breite, Länge]. Fehlende Positionen werden nicht erfunden.
"""
from __future__ import annotations

import bisect
import math

from .images import Canvas


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def _point(value):
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    x, y = _number(value[0]), _number(value[1])
    return (x, y) if x is not None and y is not None else None


def position_at_distance(track: dict | None, distance_m) -> list[float] | None:
    """Interpoliert eine absolute Laufdistanz auf der tatsächlich gespeicherten Spur.

    Außerhalb des aufgezeichneten Bereichs wird keine Position behauptet. Das
    Ergebnis hat dasselbe Koordinatensystem und dieselbe Achsenfolge wie points.
    """
    distance = _number(distance_m)
    if not isinstance(track, dict) or distance is None:
        return None
    points, distances = track.get("points"), track.get("distances_m")
    if not isinstance(points, list) or not isinstance(distances, list) or len(points) != len(distances):
        return None
    pairs = [(_number(d), _point(p)) for d, p in zip(distances, points)]
    if not pairs or any(d is None or p is None for d, p in pairs):
        return None
    ds = [d for d, _ in pairs]
    if any(b <= a for a, b in zip(ds, ds[1:])) or distance > ds[-1]:
        return None
    # Der erste aufgezeichnete Punkt repräsentiert auch den Start bei Distanz null.
    if distance == 0 and ds[0] >= 0:
        return list(pairs[0][1])
    if distance < ds[0]:
        return None
    i = bisect.bisect_left(ds, distance)
    if i == 0 or ds[i] == distance:
        return list(pairs[i][1])
    d0, a = pairs[i - 1]
    d1, b = pairs[i]
    t = (distance - d0) / (d1 - d0)
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]


def render_photo_map(track: dict | None, photos: list[dict]) -> bytes:
    """Zeichnet Inselumrisse, gelaufene Spur und nummerierte Fotopunkte als PNG."""
    track = track if isinstance(track, dict) else {}
    photos = [p for p in photos if isinstance(p, dict)] if isinstance(photos, list) else []
    local = track.get("coords") == "local"
    points = [_point(p) for p in track.get("points", [])] if isinstance(track.get("points"), list) else []
    # Ungültige Samples dürfen keine künstliche Verbindung über eine Lücke erzeugen.
    runs, run = [], []
    for p in points + [None]:
        if p is None:
            if run:
                runs.append(run)
                run = []
        else:
            run.append(p)
    raw_outlines = track.get("outlines")
    if not isinstance(raw_outlines, list) or not raw_outlines:
        raw_outlines = [track.get("outline", [])] if local else []
    outlines = []
    for raw in raw_outlines:
        if isinstance(raw, list):
            poly = [_point(p) for p in raw]
            if len(poly) >= 2 and all(p is not None for p in poly):
                outlines.append(poly)
    positions = [position_at_distance(track, p.get("distance_m")) for p in photos]
    all_points = [p for r in runs for p in r] + [p for r in outlines for p in r] + [tuple(p) for p in positions if p]
    # Bei GPS korrigiert die Längengrad-Skalierung die Breitenabhängigkeit.
    factor = max(0.01, abs(math.cos(math.radians(sum(p[0] for p in all_points) / len(all_points))))) if all_points and not local else 1.0
    def xy(p):
        return (p[0], p[1]) if local else (p[1] * factor, p[0])
    all_xy = [xy(p) for p in all_points]
    height = max(900, 735 + 36 * len(photos))
    c = Canvas(1280, height)
    c.text((55, 32), "Fotokarte", 42, bold=True)
    c.text((57, 91), str(track.get("name") or track.get("course") or "Gelaufene Strecke"), 23, fill="#aab4bf", maxw=1150)
    c.rect((45, 135, 1235, 665), fill="#1c667e", radius=14)
    if all_xy:
        xs, ys = zip(*all_xy)
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
        dx, dy = max(maxx - minx, 1e-8), max(maxy - miny, 1e-8)
        scale = min(1050 / dx, 400 / dy)
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        def screen(p):
            x, y = xy(p)
            return (640 + (x - cx) * scale, 400 - (y - cy) * scale)
        for poly in outlines:
            shape = [screen(p) for p in poly]
            span = math.hypot(max(p[0] for p in shape) - min(p[0] for p in shape),
                              max(p[1] for p in shape) - min(p[1] for p in shape))
            # Nur erkennbar geschlossene Umrisse als Land füllen.
            closed = (bool(track.get("outlines")) or track.get("closed") is True or
                      ("closed" not in track and math.dist(shape[0], shape[-1]) <= max(4, span * 0.05)))
            if len(shape) >= 3 and closed:
                c.poly(shape, "#82a96f")
                c.line(shape + [shape[0]], "#e8d4a0", 3)
            else:
                c.line(shape, "#e8d4a0", 3)
        for line in runs:
            shape = [screen(p) for p in line]
            if len(shape) > 1:
                c.line(shape, "#183541", 9)
                c.line(shape, "#ffce45", 5)
            else:
                c.ellipse(*shape[0], 5, "#ffce45")
        # Nummern auf einem festen Raster verteilen: auch bei sehr kurzen
        # Routen bleiben die Kreise getrennt. Verbindungslinien zuerst zeichnen,
        # damit sie weder spätere Nummern noch deren Beschriftung überdecken.
        labels = []
        for i, p in enumerate(positions):
            if p is None:
                continue
            x, y = screen(p)
            candidates = [(640 + dx * 42, 400 + dy * 42)
                          for dy in range(-5, 6) for dx in range(-13, 14)
                          if 70 <= 640 + dx * 42 <= 1210 and 160 <= 400 + dy * 42 <= 640]
            candidates.sort(key=lambda q: ((q[0] - x) ** 2 + (q[1] - y) ** 2, q[1], q[0]))
            target = next((q for q in candidates
                           if math.dist(q, (x, y)) >= 38
                           and all(math.dist(q, other[2]) >= 38 for other in labels)), None)
            if target is not None:
                labels.append((i, (x, y), target))
        for _, source, target in labels:
            c.line([source, target], "#fff4e8", 3)
        for i, _, (x, y) in labels:
            c.ellipse(x, y, 16, "#bc3540", "#ffffff", 2)
            c.text((x, y), str(i + 1), 16, bold=True, anchor="mm")
    else:
        c.text((640, 400), "Keine Positionsdaten vorhanden", 28, anchor="mm")
    c.text((56, 688), "Fotos", 26, bold=True)
    if not photos:
        c.text((56, 735), "Keine Fotos vorhanden", 20, fill="#aab4bf")
    for i, (photo, pos) in enumerate(zip(photos, positions)):
        label = " ".join(str(photo.get("label") or "Foto").split())
        if pos is None:
            label += " (ohne Position)"
        c.text((57, 730 + i * 36), f"{i + 1}. {label}", 21, maxw=1160)
    return c.png()
