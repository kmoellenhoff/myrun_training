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


class GradeOutlierFilter:
    """Zustandsbehaftete Variante des auch für FIT verwendeten Steigungsfilters."""

    def __init__(self) -> None:
        self.last_grade: float | None = None
        self.last_time = 0.0

    def add(self, grade: float | None, time: float) -> float | None:
        if grade is None:
            return None
        bad = not GRADE_MIN_PCT <= grade <= GRADE_MAX_PCT
        if (not bad and self.last_grade is not None and time - self.last_time <= GRADE_JUMP_WINDOW_S
                and abs(grade - self.last_grade) > GRADE_MAX_JUMP_PCT):
            bad = True
        if bad:
            return self.last_grade
        self.last_grade, self.last_time = grade, time
        return grade


class LiveAscent:
    """Inkrementelle Höhenmeter mit derselben Semantik wie relative_altitudes/ascent_descent."""

    def __init__(self) -> None:
        self._filter = GradeOutlierFilter()
        self._last_distance: float | None = None
        self.ascent = 0.0
        self.has_grade = False

    def add(self, distance: float | None, grade: float | None, time: float) -> None:
        self.has_grade |= grade is not None
        filtered = self._filter.add(grade, time)
        if distance is not None:
            if self._last_distance is not None and distance > self._last_distance:
                self.ascent += max(0.0, (distance - self._last_distance) * (filtered or 0.0) / 100.0)
            self._last_distance = distance if self._last_distance is None else max(self._last_distance, distance)


def filter_grade_outliers(grades: Iterable[float | None], times: Iterable[float] | None = None) -> list[float | None]:
    """Ersetzt unplausible Steigungen durch den letzten gültigen Wert.

    Unplausibel: außerhalb -5..20 % oder Sprung > 8 %-Punkte gegenüber dem letzten gültigen Wert bei höchstens
    2 s Abstand (`times` in s, gleiche Länge; ohne Angabe gilt jeder Punkt als 1 s nach dem vorigen). Vor dem ersten
    gültigen Wert (oder bei fehlendem Wert) bleibt None. Ein Sprung nach > 2 s gilt als echte Änderung."""
    gs = list(grades)
    ts = [float(i) for i in range(len(gs))] if times is None else [float(t) for t in times]
    filt = GradeOutlierFilter()
    return [filt.add(g, t) for g, t in zip(gs, ts)]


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
