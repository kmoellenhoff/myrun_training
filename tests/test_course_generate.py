# SPDX-License-Identifier: EUPL-1.2

import json
import math

import pytest

from myrun_training.courses.course3d import Course3DError, validate_course3d
from myrun_training.courses.generate import build_course_profile, generate_workout_course, resolve_course_steps
from myrun_training.users import UserProfile
from myrun_training.workouts.model import Repeat, Segment, Workout


@pytest.fixture
def user():
    return UserProfile(id="test", name="Test", ref_paces_s_per_km={"10k": 400, "5k": 200})


def test_mixed_workout_uses_reference_pace_and_resolves_repeats(user):
    workout = Workout(id="intervalle", name="Intervalle", blocks=[
        Segment(label="Einlaufen", duration_s=40, speed_mode="absolute", speed_kmh_start=6),
        Repeat(2, [
            Segment(label="Schnell", duration_s=20, pace_pct_start=150, reference="5k"),
            Segment(label="Erholung", distance_m=75.5, speed_mode="hold"),
        ]),
        Segment(duration_s=20, speed_mode="hold"),
    ])
    course = generate_workout_course(workout, user)
    validate_course3d(json.loads(json.dumps(course, allow_nan=False)))

    assert course["id"] == "workout_intervalle"
    assert course["name"] == "Intervalle"
    assert course["kind"] == "workout_generated"
    assert course["length_m"] == 401
    assert course["closed"] is False
    assert course["steps"] == [
        {"index": 1, "label": "Einlaufen", "start_m": 0, "end_m": 100, "duration_s": 40, "distance_m": None},
        {"index": 2, "label": "Schnell", "start_m": 100, "end_m": 150, "duration_s": 20, "distance_m": None},
        {"index": 3, "label": "Erholung", "start_m": 150, "end_m": 225.5, "duration_s": None, "distance_m": 75.5},
        {"index": 4, "label": "Schnell", "start_m": 225.5, "end_m": 275.5, "duration_s": 20, "distance_m": None},
        {"index": 5, "label": "Erholung", "start_m": 275.5, "end_m": 351, "duration_s": None, "distance_m": 75.5},
        {"index": 6, "label": "", "start_m": 351, "end_m": 401, "duration_s": 20, "distance_m": None},
    ]
    assert course["markers"] == [{"dist_m": 401, "label": "Ziel", "type": "finish"}]


def test_integrates_constant_grades_and_linear_grade_ramps(user):
    workout = Workout(id="huegel", name="Hügel", blocks=[
        Segment(distance_m=100, speed_mode="hold", incline_pct_start=0, incline_pct_end=10),
        Segment(distance_m=100, speed_mode="hold", incline_pct_start=-2, incline_pct_end=-2),
        Segment(distance_m=50, speed_mode="hold", incline_pct_start=4, incline_pct_end=4),
    ])

    course = generate_workout_course(workout, user)
    assert course["elevation"]["mode"] == "profile"
    profile = course["elevation"]["profile"]
    heights = dict(profile)
    assert (heights[0], heights[50], heights[100], heights[200], heights[250]) == pytest.approx((0, 1.25, 5, 3, 5))
    assert all(b[0] - a[0] <= 5 + 1e-9 for a, b in zip(profile, profile[1:]) if b[0] <= 100)


def test_water_level_uses_interior_minimum_of_grade_ramp(user):
    workout = Workout(id="senke", name="Senke", blocks=[
        Segment(distance_m=80, speed_mode="hold", incline_pct_start=-3, incline_pct_end=6),
    ])

    course = generate_workout_course(workout, user)
    low_distance, low_height = min(course["elevation"]["profile"], key=lambda point: point[1])
    assert (low_distance, low_height) == pytest.approx((80 / 3, -0.4))
    assert course["scenery"]["water_level_m"] == pytest.approx(-1.4)


def test_profile_can_be_built_from_supplied_lengths(user):
    workout = Workout(id="distanzen", name="Distanzen", blocks=[
        Segment(distance_m=100, speed_mode="hold", incline_pct_start=5, incline_pct_end=5),
        Segment(duration_s=40, speed_mode="hold", incline_pct_start=-3, incline_pct_end=-3),
    ])
    resolved, estimated = resolve_course_steps(workout, user)
    assert estimated == [100, 100]

    steps, profile = build_course_profile(resolved, [50, 75])
    assert steps[0]["distance_m"] == 100 and steps[1]["duration_s"] == 40
    assert [step["end_m"] for step in steps] == [50, 125]
    assert [dist for dist, _ in profile] == [0, 50, 125]
    assert [height for _, height in profile] == pytest.approx([0, 2.5, 0.25])


@pytest.mark.parametrize("length", [0.1, 3100.7, 42_195], ids=["short", "ordinary", "marathon"])
def test_path_length_sampling_center_and_straight_finish(user, length):
    workout = Workout(id="kueste", name="Küste", blocks=[Segment(distance_m=length, speed_mode="hold")])
    course = generate_workout_course(workout, user)
    path = course["path"]
    land = course["scenery"]["land"]
    segments = [math.dist(a, b) for a, b in zip(path, path[1:])]

    assert all(0 < segment <= 5 + 1e-9 for segment in segments)
    assert course["length_m"] == length
    assert math.fsum(segments) == pytest.approx(length, rel=1e-12)
    assert path[0] != path[-1]
    for axis in zip(*land):
        assert min(axis) == pytest.approx(-max(axis), rel=1e-12)

    # Die letzten drei Abschnitte liegen auf derselben Geraden und führen weiter zum Ziel.
    assert math.dist(path[-4], path[-1]) == pytest.approx(math.fsum(segments[-3:]), rel=1e-12)
    assert any(math.dist(path[0], point) + math.dist(point, path[-4]) > math.dist(path[0], path[-4]) * 1.1
               for point in path[:-4])


@pytest.mark.parametrize("seed", [42, 123, -12])
def test_route_stays_inside_island_outline(user, seed):
    workout = Workout(id="insel", name="Insel", blocks=[Segment(distance_m=3000, speed_mode="hold")])
    course = generate_workout_course(workout, user, seed=seed)
    land = course["scenery"]["land"]
    edges = list(zip(land, land[1:] + land[:1]))
    for x, y in course["path"]:
        crossings = sum((y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1)
                        for (x1, y1), (x2, y2) in edges)
        assert crossings % 2 == 1


def test_generation_is_deterministic_and_leaves_inputs_unchanged(user):
    workout = Workout(id="insel", name="Insel", blocks=[Segment(distance_m=100, speed_mode="hold")])
    original_workout, original_user = workout.to_dict(), user.to_dict()

    default = generate_workout_course(workout, user)
    alternate = generate_workout_course(workout, user, seed=18)
    assert default == generate_workout_course(workout, user, seed=42)
    assert alternate["path"] != default["path"] and alternate["scenery"]["land"] != default["scenery"]["land"]
    assert alternate["steps"] == default["steps"] and alternate["elevation"] == default["elevation"]
    assert workout.to_dict() == original_workout and user.to_dict() == original_user


@pytest.mark.parametrize("blocks", [
    [],
    [Segment(distance_m=1e150, speed_mode="hold")],
    [Segment(duration_s=1e308, speed_mode="hold")],
    [Repeat(2, [Segment(distance_m=600_000, speed_mode="hold")])],
])
def test_unrepresentable_course_lengths_raise_course_error(user, blocks):
    workout = Workout(id="distanz", name="Distanz", blocks=blocks)
    with pytest.raises(Course3DError):
        generate_workout_course(workout, user)
