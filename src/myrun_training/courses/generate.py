# SPDX-License-Identifier: EUPL-1.2
"""Erzeugt eine offene Küstenstrecke aus den Abschnitten eines Workouts."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence

from ..users import UserProfile
from ..workouts.model import ResolvedStep, Workout, resolve
from .course3d import FORMAT, MAX_PATH_SPACING_M, VERSION, Course3DError, validate_course3d

DEFAULT_SEED = 42
# Begrenzt die Anzahl der 5-m-Stützpunkte auch bei unrealistischen Workout-Distanzen.
_MAX_COURSE_LENGTH_M = 1_000_000.0


def resolve_course_steps(workout: Workout, user: UserProfile) -> tuple[list[ResolvedStep], list[float]]:
    """Rollt Wiederholungen aus und schätzt Zeitschritte über die aufgelöste Referenzpace."""
    steps = resolve(workout, user)
    lengths = [
        step.distance_m if step.distance_m is not None else
        step.duration_s * (user.reference_speed_kmh(step.reference) / 3.6)
        for step in steps
    ]
    return steps, lengths


def _append_step_elevation(profile: list[list[float]], end_m: float, step: ResolvedStep) -> None:
    start_m, start_height = profile[-1]
    length = end_m - start_m
    first_grade = step.incline_start_pct / 100.0
    last_grade = step.incline_end_pct / 100.0
    grade_delta = last_grade - first_grade
    if grade_delta:
        count = max(8, math.ceil(length / MAX_PATH_SPACING_M))
        fractions = [i / count for i in range(1, count)]
        if first_grade * last_grade < 0:
            # Der exakte Tief- oder Hochpunkt bleibt auch bei linearer Interpolation erhalten.
            fractions.append(-first_grade / grade_delta)
            fractions.sort()
        for fraction in fractions:
            distance = start_m + length * fraction
            if profile[-1][0] < distance < end_m:
                height = start_height + length * fraction * (first_grade + grade_delta * fraction / 2)
                profile.append([distance, height])
    profile.append([end_m, start_height + length * (first_grade + last_grade) / 2])


def build_course_profile(
    resolved: Sequence[ResolvedStep], lengths_m: Sequence[float],
) -> tuple[list[dict], list[list[float]]]:
    """Baut die Kursabschnitte und das Höhenprofil für vorgegebene Abschnittslängen.

    Die Steigung ist innerhalb eines Abschnitts linear über dessen Distanz.
    Abschnittsgrenzen und Nullstellen der Steigung sind exakte Profilstützpunkte.
    """
    if not resolved or len(resolved) != len(lengths_m):
        raise Course3DError("steps: mindestens ein Workout-Schritt mit zugehöriger Länge erforderlich")

    boundaries = [0.0]
    for step, length in zip(resolved, lengths_m):
        if (isinstance(length, bool) or not isinstance(length, (int, float))
                or not 0 < length <= _MAX_COURSE_LENGTH_M):
            raise Course3DError(f"Schritt {step.index}: Streckenlänge muss größer als 0 und höchstens 1.000 km sein")
        end_m = boundaries[-1] + length
        if not boundaries[-1] < end_m <= _MAX_COURSE_LENGTH_M:
            raise Course3DError(f"Schritt {step.index}: kumulierte Streckenlänge kann nicht dargestellt werden")
        boundaries.append(end_m)

    steps = []
    profile = [[0.0, 0.0]]
    for step, start_m, end_m in zip(resolved, boundaries, boundaries[1:]):
        steps.append({
            "index": step.index,
            "label": step.label,
            "start_m": start_m,
            "end_m": end_m,
            "duration_s": step.duration_s,
            "distance_m": step.distance_m,
        })
        _append_step_elevation(profile, end_m, step)
    return steps, profile


def _coastal_geometry(length_m: float, seed: int) -> tuple[list[list[float]], list[list[float]]]:
    rng = random.Random(seed)
    start_angle = rng.uniform(0, math.tau)
    headland_phase = rng.uniform(0, math.tau)
    inlet_phase = rng.uniform(0, math.tau)

    def coast(angle: float) -> tuple[float, float]:
        radius = 1 + 0.08 * math.sin(3 * angle + headland_phase) + 0.024 * math.sin(7 * angle + inlet_phase)
        return 1.2 * radius * math.cos(angle), 0.85 * radius * math.sin(angle)

    shoreline = [tuple(1.12 * value for value in coast(i * math.tau / 128)) for i in range(128)]
    # Im Uhrzeigersinn liegt das Meer links. Die letzte Sehne bildet die Zielgerade.
    sweep = math.radians(230)
    waypoints = [coast(start_angle - sweep * i / 96) for i in range(97)]
    waypoints.append(coast(start_angle - sweep - math.radians(14)))

    scale = length_m / math.fsum(math.dist(a, b) for a, b in zip(waypoints, waypoints[1:]))
    xs, ys = zip(*shoreline)
    center_x, center_y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    land = [[(x - center_x) * scale, (y - center_y) * scale] for x, y in shoreline]
    waypoints_m = [[(x - center_x) * scale, (y - center_y) * scale] for x, y in waypoints]

    path = [waypoints_m[0]]
    for i, (start, end) in enumerate(zip(waypoints_m, waypoints_m[1:]), 1):
        count = math.ceil(math.dist(start, end) / MAX_PATH_SPACING_M)
        if i == len(waypoints_m) - 1:
            count = max(3, count)
        for j in range(1, count):
            fraction = j / count
            path.append([start[0] + (end[0] - start[0]) * fraction, start[1] + (end[1] - start[1]) * fraction])
        path.append(end)
    return path, land


def generate_workout_course(workout: Workout, user: UserProfile, *, seed: int = DEFAULT_SEED) -> dict:
    """Erzeugt einen 3D-Kurs, dessen Zielgerade mit dem letzten Workout-Schritt endet."""
    if type(seed) is not int:
        raise Course3DError("scenery.seed: ganze Zahl erwartet")
    resolved, lengths = resolve_course_steps(workout, user)
    steps, profile = build_course_profile(resolved, lengths)
    length = steps[-1]["end_m"]
    path, land = _coastal_geometry(length, seed)

    course = {
        "format": FORMAT,
        "version": VERSION,
        "id": f"workout_{workout.id}",
        "name": workout.name,
        "kind": "workout_generated",
        "length_m": length,
        "closed": False,
        "path": path,
        "elevation": {"mode": "profile", "profile": profile},
        "scenery": {"theme": "tropical", "seed": seed, "water_level_m": min(h for _, h in profile) - 1, "land": land},
        "markers": [{"dist_m": length, "label": "Ziel", "type": "finish"}],
        "steps": steps,
    }
    validate_course3d(course)
    return course
