# SPDX-License-Identifier: EUPL-1.2

import json
import math

import pytest

from myrun_training.courses.adapt import generate_adapted_course
from myrun_training.courses.course3d import DISTANCE_TOLERANCE_M, Course3DError, validate_course3d
from myrun_training.users import UserProfile
from myrun_training.workouts.model import Repeat, Segment, Workout


@pytest.fixture
def user():
    return UserProfile(id="test", name="Test", ref_paces_s_per_km={"10k": 400, "5k": 250})


@pytest.fixture
def workout():
    return Workout(id="runde", name="Runde", blocks=[Segment(distance_m=100, speed_mode="hold")])


def test_preserves_workout_values_and_proportions_over_whole_loop(user):
    workout = Workout(id="intervalle", name="Intervalle", blocks=[
        Segment(duration_s=40, label="Einlaufen", speed_mode="absolute", speed_kmh_start=6),
        Repeat(2, [
            Segment(distance_m=50, label="Schnell", speed_mode="hold"),
            Segment(duration_s=20, label="Erholung", pace_pct_start=80, reference="5k"),
        ]),
    ])
    course = generate_adapted_course(workout, user, loop_km=1.8)
    validate_course3d(json.loads(json.dumps(course, allow_nan=False)))

    assert course["kind"] == "loop_adapted"
    assert course["id"] == "loop_intervalle"
    assert course["name"] == "Intervalle – angepasste Runde"
    assert course["length_m"] == 1800
    assert course["closed"] is True
    assert course["markers"] == [{"dist_m": 0, "label": "Start/Ziel", "type": "finish"}]
    assert course["steps"] == [
        {"index": 1, "label": "Einlaufen", "start_m": 0, "end_m": 600, "duration_s": 40, "distance_m": None},
        {"index": 2, "label": "Schnell", "start_m": 600, "end_m": 900, "duration_s": None, "distance_m": 50},
        {"index": 3, "label": "Erholung", "start_m": 900, "end_m": 1200, "duration_s": 20, "distance_m": None},
        {"index": 4, "label": "Schnell", "start_m": 1200, "end_m": 1500, "duration_s": None, "distance_m": 50},
        {"index": 5, "label": "Erholung", "start_m": 1500, "end_m": 1800, "duration_s": 20, "distance_m": None},
    ]


def test_grade_integration_preserves_nonzero_elevation_displacement(user):
    workout = Workout(id="steigung", name="Steigung", blocks=[
        Segment(distance_m=160, speed_mode="hold", incline_pct_start=-3, incline_pct_end=6),
        Segment(duration_s=64, speed_mode="hold", incline_pct_start=-2, incline_pct_end=-2),
        Segment(distance_m=80, speed_mode="hold", incline_pct_start=3, incline_pct_end=3),
    ])
    course = generate_adapted_course(workout, user, 1)
    assert course["elevation"]["mode"] == "profile"
    profile = course["elevation"]["profile"]
    heights = dict(profile)
    assert (heights[0], heights[200], heights[400], heights[800], heights[1000]) == pytest.approx((0, -1.5, 6, -2, 4))
    assert any(distance == pytest.approx(400 / 3) and height == pytest.approx(-2) for distance, height in profile)
    assert course["scenery"]["water_level_m"] == pytest.approx(-3)


def test_rounding_keeps_final_step_and_profile_endpoint_exact(user):
    workout = Workout(id="rundung", name="Rundung", blocks=[
        Segment(distance_m=2, speed_mode="hold"),
        Segment(distance_m=5, speed_mode="hold", incline_pct_start=1, incline_pct_end=5),
    ])
    course = generate_adapted_course(workout, user, 1.0001)
    first_end, second_end = [step["end_m"] for step in course["steps"]]
    assert first_end == pytest.approx(1000.1 * 2 / 7)
    assert second_end == course["length_m"] == 1000.1
    assert course["elevation"]["profile"][-1][0] == second_end
    assert course["elevation"]["profile"][-1][1] == pytest.approx((second_end - first_end) * 0.03)


@pytest.mark.parametrize("loop_km", [0.0001, 1.2345, 42.195])
def test_closed_polyline_has_requested_length_including_seam(user, workout, loop_km):
    course = generate_adapted_course(workout, user, loop_km)
    path = course["path"]
    pairs = list(zip(path, path[1:] + path[:1]))
    segments = [math.dist(a, b) for a, b in pairs]

    assert path[0] != path[-1]
    assert all(0 < segment <= 5 + DISTANCE_TOLERANCE_M for segment in segments)
    assert math.fsum(segments) == pytest.approx(loop_km * 1000, rel=1e-12)
    assert math.fsum(ax * by - ay * bx for (ax, ay), (bx, by) in pairs) < 0
    for axis in zip(*course["scenery"]["land"]):
        assert min(axis) == pytest.approx(-max(axis), rel=1e-12)


def test_deterministic_seed_and_enclosing_land_boundary(user, workout):
    original = workout.to_dict(), user.to_dict()
    default = generate_adapted_course(workout, user, 3)
    assert default == generate_adapted_course(workout, user, 3, seed=42)

    alternate = generate_adapted_course(workout, user, 3, seed=17)
    assert alternate["path"] != default["path"] and alternate["scenery"]["land"] != default["scenery"]["land"]
    assert alternate["steps"] == default["steps"] and alternate["elevation"] == default["elevation"]
    assert (workout.to_dict(), user.to_dict()) == original

    for course in (default, alternate):
        land = course["scenery"]["land"]
        edges = list(zip(land, land[1:] + land[:1]))
        for x, y in course["path"]:
            crossings = sum((y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1)
                            for (x1, y1), (x2, y2) in edges)
            assert crossings % 2 == 1


def test_proportional_weights_do_not_overflow_when_plan_distances_are_large(user):
    workout = Workout(id="gewichte", name="Gewichte", blocks=[
        Segment(distance_m=1e308, speed_mode="hold"),
        Segment(distance_m=1e308, speed_mode="hold"),
    ])
    course = generate_adapted_course(workout, user, 1)
    assert [step["end_m"] for step in course["steps"]] == [500, 1000]


@pytest.mark.parametrize("length", [0, -1, math.inf, math.nan, True, "2", None, 1000.001, 10**400])
def test_rejects_invalid_loop_length(user, workout, length):
    with pytest.raises(Course3DError, match="loop_km"):
        generate_adapted_course(workout, user, length)


def test_rejects_boolean_seed(user, workout):
    with pytest.raises(Course3DError, match=r"scenery\.seed"):
        generate_adapted_course(workout, user, 1, seed=True)


def test_rejects_empty_workout(user):
    workout = Workout(id="leer", name="Leer", blocks=[])
    with pytest.raises(Course3DError, match="mindestens ein Workout-Schritt"):
        generate_adapted_course(workout, user, 1)
