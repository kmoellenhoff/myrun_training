# SPDX-License-Identifier: EUPL-1.2
"""Verteilt die Abschnitte eines Workouts auf eine Küstenrunde fester Länge."""

from __future__ import annotations

import math
import random
import sys

from ..users import UserProfile
from ..workouts.model import Workout
from .course3d import FORMAT, MAX_PATH_SPACING_M, VERSION, Course3DError, validate_course3d
from .generate import DEFAULT_SEED, _MAX_COURSE_LENGTH_M, build_course_profile, resolve_course_steps


def _scaled_lengths(estimated_m: list[float], length_m: float) -> list[float]:
    if not estimated_m:
        raise Course3DError("steps: mindestens ein Workout-Schritt erforderlich")
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or not 0 < value <= sys.float_info.max for value in estimated_m):
        raise Course3DError("steps: Schrittlängen müssen endlich und größer als 0 sein")

    # Relative Gewichte verhindern einen Überlauf beim Summieren großer Planwerte.
    largest = max(estimated_m)
    weights = [value / largest for value in estimated_m]
    total = math.fsum(weights)
    lengths = []
    allocated = 0.0
    for weight in weights[:-1]:
        length = length_m * (weight / total)
        lengths.append(length)
        allocated += length

    remainder = length_m - allocated
    if allocated + remainder > length_m:
        remainder = math.nextafter(remainder, 0.0)
    lengths.append(remainder)
    return lengths


def _loop_geometry(length_m: float, seed: int) -> tuple[list[list[float]], list[list[float]]]:
    rng = random.Random(seed)
    start_angle, headland_phase, inlet_phase = (rng.uniform(0, math.tau) for _ in range(3))
    guides = []
    for i in range(128):
        angle = start_angle - i * math.tau / 128
        radius = 1 + 0.09 * math.sin(3 * angle + headland_phase) + 0.035 * math.sin(5 * angle + inlet_phase)
        guides.append((1.2 * radius * math.cos(angle), 0.9 * radius * math.sin(angle)))

    # Die Küste liegt weiter außen als der Weg und hat dieselbe Grundform.
    shoreline = [(1.12 * x, 1.12 * y) for x, y in reversed(guides)]
    xs, ys = zip(*shoreline)
    center_x, center_y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    perimeter = math.fsum(math.dist(a, b) for a, b in zip(guides, guides[1:] + guides[:1]))
    scale = length_m / perimeter
    land = [[(x - center_x) * scale, (y - center_y) * scale] for x, y in shoreline]
    guides_m = [[(x - center_x) * scale, (y - center_y) * scale] for x, y in guides]

    path = []
    for start, end in zip(guides_m, guides_m[1:] + guides_m[:1]):
        count = max(1, math.ceil(math.dist(start, end) / MAX_PATH_SPACING_M))
        path.append(start)
        for j in range(1, count):
            fraction = j / count
            path.append([start[0] + (end[0] - start[0]) * fraction, start[1] + (end[1] - start[1]) * fraction])
    return path, land


def generate_adapted_course(workout: Workout, user: UserProfile, loop_km: float, *, seed: int = DEFAULT_SEED) -> dict:
    """Erzeugt eine Runde mit proportional verteilten Schritten und geplanten Steigungen.

    Der horizontale Pfad schließt sich. Anfangs- und Endhöhe können sich durch
    die geplanten Steigungen unterscheiden.
    """
    if (isinstance(loop_km, bool) or not isinstance(loop_km, (int, float))
            or not 0 < loop_km <= _MAX_COURSE_LENGTH_M / 1000):
        raise Course3DError("loop_km: Rundendistanz muss größer als 0 und höchstens 1.000 km sein")
    if type(seed) is not int:
        raise Course3DError("scenery.seed: ganze Zahl erwartet")
    length_m = loop_km * 1000.0
    resolved, estimated = resolve_course_steps(workout, user)
    steps, profile = build_course_profile(resolved, _scaled_lengths(estimated, length_m))

    # Korrigiert eine mögliche Rundungsabweichung am letzten Endpunkt.
    steps[-1]["end_m"] = length_m
    last_dist, last_height = profile[-1]
    profile[-1] = [length_m, last_height + (length_m - last_dist) * resolved[-1].incline_end_pct / 100]
    path, land = _loop_geometry(length_m, seed)

    course = {
        "format": FORMAT,
        "version": VERSION,
        "id": f"loop_{workout.id}",
        "name": f"{workout.name} – angepasste Runde",
        "kind": "loop_adapted",
        "length_m": length_m,
        "closed": True,
        "path": path,
        "elevation": {"mode": "profile", "profile": profile},
        "scenery": {"theme": "tropical", "seed": seed, "water_level_m": min(h for _, h in profile) - 1, "land": land},
        "markers": [{"dist_m": 0.0, "label": "Start/Ziel", "type": "finish"}],
        "steps": steps,
    }
    validate_course3d(course)
    return course
