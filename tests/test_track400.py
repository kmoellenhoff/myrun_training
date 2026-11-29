# SPDX-License-Identifier: EUPL-1.2

import json
import math

import pytest

from myrun_training.courses.course3d import validate_course3d
from myrun_training.courses.track400 import generate_track400


def test_course_format_and_metadata():
    course = generate_track400()
    validate_course3d(json.loads(json.dumps(course, allow_nan=False)))

    assert course["id"] == course["kind"] == "track_400"
    assert course["name"] == "400-m-Bahn"
    assert course["length_m"] == 400.0
    assert course["closed"] is True
    assert course["elevation"] == {"mode": "static", "profile": [[0, 0], [400, 0]]}
    assert course["scenery"]["theme"] == "stadium"
    assert course["markers"] == [{"dist_m": 0, "label": "Start/Ziel", "type": "finish"}]
    assert "steps" not in course and "geo" not in course


def test_standard_dimensions_and_counterclockwise_direction():
    path = generate_track400()["path"]
    half_straight, running_radius = 84.39 / 2, 36.50 + 0.30
    southeast = [half_straight, -running_radius]
    northeast = [half_straight, running_radius]
    northwest = [-half_straight, running_radius]
    southwest = [-half_straight, -running_radius]

    assert path[0] == southeast
    right_bend_end, upper_straight_end, left_bend_end = map(path.index, (northeast, northwest, southwest))
    assert 0 < right_bend_end < upper_straight_end < left_bend_end
    for point in path[:right_bend_end]:
        assert point[0] >= half_straight
        assert math.dist(point, [half_straight, 0]) == pytest.approx(running_radius, abs=1e-9)
    for point in path[right_bend_end:upper_straight_end]:
        assert -half_straight < point[0] <= half_straight
        assert point[1] == running_radius
    for point in path[upper_straight_end:left_bend_end]:
        assert point[0] <= -half_straight
        assert math.dist(point, [-half_straight, 0]) == pytest.approx(running_radius, abs=1e-9)
    for point in path[left_bend_end:]:
        assert -half_straight <= point[0] < half_straight
        assert point[1] == -running_radius


def test_dense_sampling_and_length_including_seam():
    path = generate_track400()["path"]
    segments = [math.dist(a, b) for a, b in zip(path, path[1:] + path[:1])]

    assert all(0 < segment <= 1.0 for segment in segments)
    assert math.fsum(segments) == pytest.approx(400, abs=0.01)


def test_calls_return_independent_data():
    course = generate_track400()
    assert course == generate_track400()
    course["path"][0][0] = 0
    assert course["path"][0] != generate_track400()["path"][0]
