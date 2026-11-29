# SPDX-License-Identifier: EUPL-1.2
"""Position und Höhe auf einem 3D-Kurs für das Snapshot-Feld `scene3d` (reine Rechenfunktionen, nur Anzeige)."""

from __future__ import annotations

from bisect import bisect_right

INTERVAL_KINDS = ("workout_generated", "loop_adapted")


def positioning_for(kind: str) -> str:
    return "interval" if kind in INTERVAL_KINDS else "distance"


def height_at(profile: list, dist_m: float) -> float:
    """Höhe aus dem Profil `[[dist_m, height_m], ...]`, linear interpoliert, außerhalb auf Rand begrenzt."""
    if not profile:
        return 0.0
    xs = [p[0] for p in profile]
    if dist_m <= xs[0]:
        return float(profile[0][1])
    if dist_m >= xs[-1]:
        return float(profile[-1][1])
    i = bisect_right(xs, dist_m)
    (x0, y0), (x1, y1) = profile[i - 1], profile[i]
    if x1 == x0:
        return float(y1)
    return float(y0 + (y1 - y0) * (dist_m - x0) / (x1 - x0))


def distance_position(course: dict, distance_m: float) -> float:
    length = float(course["length_m"])
    d = max(0.0, distance_m)
    if course.get("closed") and length > 0:
        return d % length
    return min(d, length)


def interval_position(course: dict, step_idx: int, progress: float, *, finished: bool) -> float:
    """Lage im aktuellen Schritt; Fortschritt wird auf 0..1 begrenzt. Fertig: Ende der Strecke."""
    length = float(course["length_m"])
    if finished:
        return length
    steps = course.get("steps") or []
    if not steps:
        return 0.0
    st = steps[min(max(step_idx, 0), len(steps) - 1)]
    p = min(1.0, max(0.0, progress))
    return float(st["start_m"]) + p * (float(st["end_m"]) - float(st["start_m"]))


def scene_state(course: dict, *, positioning: str, progress_m: float, follow_altitude_m: float | None) -> dict:
    elev = course.get("elevation") or {}
    if elev.get("mode") == "follow_incline":
        alt = follow_altitude_m if follow_altitude_m is not None else 0.0
    else:
        alt = height_at(elev.get("profile") or [], progress_m)
    return {"course_id": course["id"], "kind": course["kind"], "positioning": positioning,
            "course_progress_m": round(progress_m, 1), "altitude_rel_m": round(alt, 1),
            "length_m": float(course["length_m"]), "closed": bool(course.get("closed"))}
