import math

import pytest

from myrun_training.engine.cycling_physics import gear_factor, slew, step_speed


def test_power_grade_and_inertia():
    flat = step_speed(5, 200, 1, 90, 0)
    assert 5 < flat < step_speed(5, 200, 10, 90, 0)
    assert step_speed(5, 200, 1, 90, 8) < flat
    assert step_speed(5, 200, 1, 90, -8) > flat
    assert step_speed(5, 200, 0, 90, 0) == 5
    assert step_speed(5, 200, 1, 120, 0) < flat


def test_coast_stop_and_bounded_descent():
    assert step_speed(4, 0, 120, 90, 0) == 0
    assert step_speed(0, 0, 30, 90, 0) == 0
    assert 0 < step_speed(0, 0, 30, 90, -10) <= 35
    assert step_speed(30, 2500, 3600, 30, -30) <= 35


def test_large_step_agrees_with_incremental_integration():
    speed = 0
    for _ in range(120):
        speed = step_speed(speed, 200, 1, 90, 2)
    assert step_speed(0, 200, 120, 90, 2) == pytest.approx(speed)
    assert 2 < speed < 15


@pytest.mark.parametrize("args", [(float('nan'), 0, 1, 90, 0), (0, -1, 1, 90, 0),
    (0, 0, -1, 90, 0), (0, 0, 1, 0, 0), (0, 0, 1, 90, math.inf),
    (36, 0, 1, 90, 0), (0, 0, 3601, 90, 0)])
def test_reject_invalid_physics(args):
    with pytest.raises(ValueError):
        step_speed(*args)


def test_gears():
    factors = [gear_factor(i) for i in range(1, 25)]
    assert factors == sorted(set(factors))
    assert gear_factor() == 1
    assert factors[0] < 1 < factors[-1]
    for value in (0, 25, 1.5, True):
        with pytest.raises(ValueError):
            gear_factor(value)


def test_slew_both_directions_and_limits():
    assert slew(1, 5, 2, 1) == 3
    assert slew(5, 1, 2, 1) == 3
    assert slew(-1, 1, 10, 1) == 1
    assert slew(1, -1, 10, 1) == -1
    assert slew(1, 5, 0, 1) == 1
    for args in [(0, 1, -1, 1), (0, 1, 1, -1), (math.nan, 1, 1, 1)]:
        with pytest.raises(ValueError):
            slew(*args)


def test_total_mass_accepts_full_profile_and_bike_range():
    assert step_speed(10, 100, 1, 21, 0) >= 0
    assert step_speed(10, 100, 1, 400, 0) >= 0
    with pytest.raises(ValueError):
        step_speed(10, 100, 1, 401, 0)
