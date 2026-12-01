# SPDX-License-Identifier: EUPL-1.2
import math

import pytest

from myrun_training.config import LimitsConfig
from myrun_training.errors import InclineNotAllowed, LimitViolation
from myrun_training.safety import SafetyGuard, effective_limits


def guard(low=True, **kw):
    """low: niedrige globale Grenze 3,0 km/h (statt 20 km/h)."""
    return SafetyGuard(LimitsConfig(max_speed_kmh=3.0 if low else 20.0), **kw)


def test_lowest_limit_wins():
    g = guard(True, user_max_speed=15)               # globale 3,0 niedriger als Nutzer 15
    assert g.limits.max_speed_kmh == 3.0 and g.limits.speed_limit_source == "global"
    r = g.check_speed(10)
    assert r.clamped and r.value == 3.0 and "global" in r.reason.lower()
    assert guard(True).check_speed(3.0).clamped is False
    g = guard(False, user_max_speed=8)               # Nutzergrenze 8 niedriger als global 20
    r = g.check_speed(10)
    assert r.clamped and r.value == 8.0 and g.limits.speed_limit_source == "Nutzer"


def test_global_and_user_limits():
    assert guard(False).limits.max_speed_kmh == 20.0
    g = guard(False, user_max_speed=12.5)
    r = g.check_speed(18)
    assert r.clamped and r.value == 12.5 and "Nutzer" in r.reason
    assert g.check_speed(12.5).clamped is False
    assert guard(False).check_speed(25).value == 20.0


def test_set_user_limits_switches_user():
    g = guard(False, user_max_speed=10)
    assert g.check_speed(15).value == 10
    g.set_user_limits(14, 5)
    assert g.check_speed(15).value == 14 and g.check_incline(8, True).value == 5.0
    g.set_user_limits()
    assert g.check_speed(15).value == 15


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), -1.0, -0.01, "x", None])
def test_speed_invalid(bad):
    with pytest.raises(LimitViolation):
        guard().check_speed(bad)


def test_speed_below_minimum_and_zero():
    for v in (0, 0.0, 0.5, 0.79):
        with pytest.raises(LimitViolation):
            guard().check_speed(v)
    assert guard().check_speed(0.8).value == 0.8


def test_speed_rounding():
    assert guard().check_speed(2.456).value == 2.46
    assert guard().check_speed(2.004).value == 2.0


def test_incline_requires_running_belt():
    g = guard()
    for v in (0, 0.0, 2.0, 5):
        with pytest.raises(InclineNotAllowed) as ei:
            g.check_incline(v, belt_running=False)
        assert "nur bei laufendem Band" in str(ei.value)


def test_incline_clamp_and_rounding():
    g = guard()
    assert g.check_incline(2.04, True).value == 2.0
    assert g.check_incline(2.06, True).value == 2.1
    r = g.check_incline(30, True)
    assert r.clamped and r.value == 12.0 and "begrenzt" in r.reason
    r = g.check_incline(-3, True)
    assert r.clamped and r.value == 0.0
    assert g.check_incline(0, True).clamped is False


def test_incline_invalid():
    with pytest.raises(LimitViolation):
        guard().check_incline(math.nan, True)
    with pytest.raises(LimitViolation):
        guard().check_incline(math.inf, True)


def test_user_incline_limit():
    assert guard(user_max_incline=4).check_incline(8, True).value == 4.0


def test_effective_limits_source():
    e = effective_limits(LimitsConfig(), None, None)
    assert e.max_speed_kmh == 20.0 and e.speed_limit_source == "global"
    e = effective_limits(LimitsConfig(), 9, 6)
    assert e.max_speed_kmh == 9 and e.max_incline_pct == 6 and e.speed_limit_source == "Nutzer"
