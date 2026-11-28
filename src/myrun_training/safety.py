# SPDX-License-Identifier: EUPL-1.2
"""SafetyGuard: Tempo-/Steigungsgrenzen, Phase-0-Sperre, Steigungsregel.

Jeder Tempo- oder Steigungsbefehl an das Laufband läuft durch diese Prüfung (serverseitig)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .config import LimitsConfig
from .errors import InclineNotAllowed, LimitViolation


@dataclass(frozen=True)
class EffectiveLimits:
    max_speed_kmh: float
    min_speed_kmh: float
    max_incline_pct: float
    min_incline_pct: float
    phase0_locked: bool = False
    speed_limit_source: str = "global"      # welche Grenze das Tempo-Maximum bestimmt


@dataclass(frozen=True)
class GuardResult:
    value: float
    clamped: bool = False
    reason: str | None = None


def effective_limits(limits: LimitsConfig, user_max_speed: float | None = None,
                     user_max_incline: float | None = None) -> EffectiveLimits:
    """Minimum aus globaler Grenze, Nutzergrenze und (bei phase0_lock) Phase-0-Grenze."""
    candidates = [(limits.max_speed_kmh, "global")]
    if user_max_speed is not None:
        candidates.append((float(user_max_speed), "Nutzer"))
    if limits.phase0_lock:
        candidates.append((limits.phase0_max_speed_kmh, "Phase-0-Sperre"))
    max_speed, source = min(candidates, key=lambda c: c[0])
    max_incline = limits.max_incline_pct
    if user_max_incline is not None:
        max_incline = min(max_incline, float(user_max_incline))
    return EffectiveLimits(
        max_speed_kmh=max_speed,
        min_speed_kmh=limits.min_speed_kmh,
        max_incline_pct=max_incline,
        min_incline_pct=limits.min_incline_pct,
        phase0_locked=limits.phase0_lock,
        speed_limit_source=source,
    )


def de(value: float, digits: int = 1) -> str:
    """Zahl mit deutschem Dezimalkomma (für Meldungen)."""
    return f"{value:.{digits}f}".replace(".", ",")


class SafetyGuard:
    def __init__(self, limits: LimitsConfig, user_max_speed: float | None = None,
                 user_max_incline: float | None = None):
        self._cfg = limits
        self.set_user_limits(user_max_speed, user_max_incline)

    def set_user_limits(self, user_max_speed: float | None = None,
                        user_max_incline: float | None = None) -> None:
        """Wechsel des Nutzers (None = keine Nutzergrenze)."""
        self.user_max_speed = user_max_speed
        self.user_max_incline = user_max_incline
        self.limits = effective_limits(self._cfg, user_max_speed, user_max_incline)

    @staticmethod
    def _finite(value, what: str) -> float:
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise LimitViolation(f"{what} ist keine Zahl: {value!r}") from None
        if not math.isfinite(v):
            raise LimitViolation(f"{what} ist keine endliche Zahl: {value!r}")
        return v

    def check_speed(self, kmh: float) -> GuardResult:
        v = self._finite(kmh, "Tempo")
        if v < 0:
            raise LimitViolation(f"Negatives Tempo ({de(v, 2)} km/h) ist nicht zulässig")
        lim = self.limits
        v = round(v, 2)
        if v < lim.min_speed_kmh:
            raise LimitViolation(
                f"Tempo {de(v, 2)} km/h liegt unter dem Mindesttempo {de(lim.min_speed_kmh)} km/h "
                "(zum Anhalten STOP verwenden)")
        if v > lim.max_speed_kmh:
            return GuardResult(
                round(lim.max_speed_kmh, 2), True,
                f"Tempo {de(v, 2)} km/h auf Maximum {de(lim.max_speed_kmh, 1)} km/h begrenzt "
                f"({lim.speed_limit_source})")
        return GuardResult(v)

    def check_incline(self, pct: float, belt_running: bool) -> GuardResult:
        v = self._finite(pct, "Steigung")
        if not belt_running:
            raise InclineNotAllowed("Steigungsänderung nur bei laufendem Band")
        lim = self.limits
        v = round(v, 1)
        if v > lim.max_incline_pct:
            return GuardResult(round(lim.max_incline_pct, 1), True,
                               f"Steigung {de(v)} % auf Maximum {de(lim.max_incline_pct)} % begrenzt")
        if v < lim.min_incline_pct:
            return GuardResult(round(lim.min_incline_pct, 1), True,
                               f"Steigung {de(v)} % auf Minimum {de(lim.min_incline_pct)} % begrenzt")
        return GuardResult(v)
