# SPDX-License-Identifier: EUPL-1.2
"""Höhe aus Steigung × Strecke (das Laufband meldet keine Höhe).

Je Messpunkt gilt: Δhöhe = Δdistanz × Steigung / 100 (Steigung des späteren Punkts; negative Steigung ergibt
Abstieg). Die Höhe beginnt bei 0 (die FIT-Datei addiert `[fit] base_altitude_m`)."""

from __future__ import annotations

from collections.abc import Iterable


def relative_altitudes(points: Iterable[tuple[float | None, float | None]]) -> list[float]:
    """(Distanz in m, Steigung in %) je Punkt -> relative Höhe in m (erster Punkt 0). Fehlende Distanz zählt als
    unverändert, fehlende Steigung als 0 %; die Distanz wird nur als monoton wachsend gewertet."""
    out: list[float] = []
    alt, last = 0.0, None
    for dist, grade in points:
        if dist is not None:
            if last is not None and dist > last:
                alt += (dist - last) * (grade or 0.0) / 100.0
            last = dist if last is None else max(last, dist)
        out.append(alt)
    return out


def ascent_descent(alts: Iterable[float]) -> tuple[float, float]:
    """(Anstieg, Abstieg) in m aus einer Höhenreihe; beide >= 0."""
    up = down = 0.0
    prev = None
    for a in alts:
        if prev is not None:
            d = a - prev
            if d > 0:
                up += d
            else:
                down -= d
        prev = a
    return up, down
