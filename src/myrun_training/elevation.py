# SPDX-License-Identifier: EUPL-1.2
"""Höhe aus Steigung × Strecke (das Laufband meldet keine Höhe).

Je Messpunkt gilt: Δhöhe = Δdistanz × Steigung / 100 (Steigung des späteren Punkts; negative Steigung ergibt
Abstieg). Die Höhe beginnt bei 0 (die FIT-Datei addiert `[fit] base_altitude_m`).

Ausreißerfilter (`filter_grade_outliers`): Steigungen außerhalb von -5..20 % und Sprünge um mehr als 8 %-Punkte
gegenüber dem letzten gültigen Wert innerhalb von höchstens 2 s gelten als Messfehler (z. B. 49,0 statt 4,9 durch
ein verlorenes Zeichen) und werden durch den letzten gültigen Wert ersetzt."""

from __future__ import annotations

from collections.abc import Iterable


GRADE_MIN_PCT = -5.0
GRADE_MAX_PCT = 20.0
GRADE_MAX_JUMP_PCT = 8.0        # Sprung in %-Punkten, ab dem (> Wert) ein Ausreißer vermutet wird ...
GRADE_JUMP_WINDOW_S = 2.0       # ... wenn er innerhalb dieser Zeit seit dem letzten gültigen Wert auftritt


def filter_grade_outliers(grades: Iterable[float | None], times: Iterable[float] | None = None) -> list[float | None]:
    """Ersetzt unplausible Steigungen durch den letzten gültigen Wert.

    Unplausibel: außerhalb -5..20 % oder Sprung > 8 %-Punkte gegenüber dem letzten gültigen Wert bei höchstens
    2 s Abstand (`times` in s, gleiche Länge; ohne Angabe gilt jeder Punkt als 1 s nach dem vorigen). Vor dem ersten
    gültigen Wert (oder bei fehlendem Wert) bleibt None. Ein Sprung nach > 2 s gilt als echte Änderung."""
    gs = list(grades)
    ts = [float(i) for i in range(len(gs))] if times is None else [float(t) for t in times]
    out: list[float | None] = []
    last_g: float | None = None
    last_t = 0.0
    for g, t in zip(gs, ts):
        if g is None:
            out.append(None)
            continue
        bad = not GRADE_MIN_PCT <= g <= GRADE_MAX_PCT
        if not bad and last_g is not None and t - last_t <= GRADE_JUMP_WINDOW_S and abs(g - last_g) > GRADE_MAX_JUMP_PCT:
            bad = True
        if bad:
            out.append(last_g)
        else:
            out.append(g)
            last_g, last_t = g, t
    return out


def relative_altitudes(points: Iterable[tuple[float | None, float | None]],
                       times: Iterable[float] | None = None) -> list[float]:
    """(Distanz in m, Steigung in %) je Punkt -> relative Höhe in m (erster Punkt 0). Fehlende Distanz zählt als
    unverändert, fehlende Steigung als 0 %; die Distanz wird nur als monoton wachsend gewertet. Die Steigungen
    laufen zuerst durch `filter_grade_outliers` (`times`: Zeit je Punkt in s, sonst 1 s Abstand)."""
    pts = list(points)
    grades = filter_grade_outliers((g for _, g in pts), times)
    out: list[float] = []
    alt, last = 0.0, None
    for (dist, _), grade in zip(pts, grades):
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
