# SPDX-License-Identifier: EUPL-1.2
"""Geschlossene 400-m-Bahn entlang der Messlinie von Bahn 1."""

from __future__ import annotations

import math

from .course3d import FORMAT, VERSION

_LAP_LENGTH_M = 400.0
_STRAIGHT_LENGTH_M = 84.39
_INNER_RADIUS_M = 36.50
_LANE_ONE_MEASUREMENT_OFFSET_M = 0.30
_RUNNING_RADIUS_M = _INNER_RADIUS_M + _LANE_ONE_MEASUREMENT_OFFSET_M
_SAMPLE_SPACING_M = 1.0


def generate_track400() -> dict:
    """Liefert einen flachen 3D-Kurs für Bahn 1 gegen den Uhrzeigersinn.

    Start und Ziel liegen am Ostende der südlichen Geraden. Die Maße ergeben
    analytisch rund 400,001 m. Die Sehnen der diskretisierten Kurven sind etwas
    kürzer. Die offizielle Rundendistanz im Kursformat beträgt 400,0 m.
    """
    half_straight = _STRAIGHT_LENGTH_M / 2
    bend_segments = math.ceil(math.pi * _RUNNING_RADIUS_M / _SAMPLE_SPACING_M)
    straight_segments = math.ceil(_STRAIGHT_LENGTH_M / _SAMPLE_SPACING_M)

    # Jeder Abschnitt enthält seinen Anfang, sein Ende folgt mit dem nächsten Abschnitt.
    half_lap = []
    for i in range(bend_segments):
        angle = math.pi * i / bend_segments
        half_lap.append([
            half_straight + _RUNNING_RADIUS_M * math.sin(angle),
            -_RUNNING_RADIUS_M * math.cos(angle),
        ])
    for i in range(straight_segments):
        x = half_straight - _STRAIGHT_LENGTH_M * i / straight_segments
        half_lap.append([x, _RUNNING_RADIUS_M])
    path = half_lap + [[-x, -y] for x, y in half_lap]

    return {
        "format": FORMAT,
        "version": VERSION,
        "id": "track_400",
        "name": "400-m-Bahn",
        "kind": "track_400",
        "length_m": _LAP_LENGTH_M,
        "closed": True,
        "path": path,
        "elevation": {"mode": "static", "profile": [[0.0, 0.0], [_LAP_LENGTH_M, 0.0]]},
        "scenery": {"theme": "stadium", "seed": 0, "water_level_m": 0.0, "land": [], "objects": []},
        "markers": [{"dist_m": 0.0, "label": "Start/Ziel", "type": "finish"}],
    }
