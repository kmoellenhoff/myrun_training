# SPDX-License-Identifier: EUPL-1.2

import copy
import json
import math
import re
from pathlib import Path

import pytest

from myrun_training.courses.course3d import Course3DError, validate_course3d

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "src/myrun_training/courses/examples3d"


def example(kind):
    return json.loads((EXAMPLES_DIR / f"{kind}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("kind", ["island_fixed", "island_follow", "workout_generated"])
def test_examples_validate_without_modification(kind):
    course = example(kind)
    original = copy.deepcopy(course)
    assert validate_course3d(course) is None
    assert course == original


def test_adapted_loop_with_shorter_steps_and_original_plan_distance():
    course = example("workout_generated")
    course["kind"] = "loop_adapted"
    course["closed"] = True
    course["path"] = [[-2.25, -2.25], [2.25, -2.25], [2.25, 2.25], [-2.25, 2.25]]
    course["steps"][0]["label"] = ""
    course["steps"][1].update(distance_m=50, end_m=18)

    validate_course3d(course)


def test_track_accepts_shorter_polyline_and_empty_optional_lists():
    course = example("island_fixed")
    course.update(kind="track_400", length_m=400, steps=[], markers=[])
    # Eine vereinfachte Runde aus Sehnen, deren Summe kleiner als 400 m ist.
    radius = 400 / (2 * math.pi)
    course["path"] = [[radius * math.cos(i * math.tau / 80), radius * math.sin(i * math.tau / 80)]
                      for i in range(80)]
    course["elevation"]["profile"] = [[0, 0], [400, 0]]
    course["scenery"].update(land=[], objects=[], seed=0)

    validate_course3d(course)


def test_open_path_accepts_maximum_spacing():
    course = example("island_follow")
    course.update(closed=False, length_m=5, path=[[0, 0], [3, 4]])
    validate_course3d(course)


@pytest.mark.parametrize("value", [[], None, False, ""])
def test_requires_json_object(value):
    with pytest.raises(Course3DError, match="Kurs: JSON-Objekt erwartet"):
        validate_course3d(value)


@pytest.mark.parametrize("field", ["format", "version", "id", "name", "kind", "length_m", "closed",
                                  "path", "elevation", "scenery", "markers", "steps"])
def test_rejects_missing_required_fields(field):
    course = example("workout_generated")
    del course[field]
    with pytest.raises(Course3DError, match=field):
        validate_course3d(course)


@pytest.mark.parametrize(("field", "value"), [
    (("format",), "myrun_training.workout"),
    (("version",), 2),
    (("version",), True),
    (("version",), 1.0),
    (("id",), " "),
    (("name",), 0),
    (("kind",), "unsupported"),
    (("kind",), []),
    (("length_m",), 0),
    (("length_m",), -1),
    (("length_m",), True),
    (("length_m",), "18"),
    (("length_m",), float("inf")),
    (("length_m",), 10**400),
    (("closed",), 0),
    (("path",), ()),
    (("path",), []),
    (("path", 1), [1]),
    (("path", 1, 0), False),
    (("path", 1, 0), float("nan")),
    (("elevation",), []),
    (("elevation", "mode"), "unknown"),
    (("elevation", "profile"), False),
    (("elevation", "profile", 1, 1), float("inf")),
    (("geo",), None),
    (("geo",), {}),
    (("geo",), {"origin_lat": -91, "origin_lon": 0}),
    (("geo",), {"origin_lat": 0, "origin_lon": 181}),
    (("geo",), {"origin_lat": 0, "origin_lon": False}),
    (("scenery",), 0),
    (("scenery", "theme"), ""),
    (("scenery", "seed"), True),
    (("scenery", "seed"), 2.5),
    (("scenery", "water_level_m"), float("nan")),
    (("scenery", "land"), None),
    (("scenery", "land"), [[0, 0], [1, 0], [0, 0]]),
    (("scenery", "land", 1, 1), float("inf")),
    (("scenery", "objects"), False),
    (("scenery", "objects"), [{}]),
    (("scenery", "objects"), [{"type": "palm", "x": 0, "y": 0, "rot": 0, "scale": 0}]),
    (("scenery", "objects"), [{"type": "palm", "x": 0, "y": 0, "rot": float("inf"), "scale": 1}]),
    (("markers",), ""),
    (("markers", 0, "dist_m"), -1),
    (("markers", 0, "dist_m"), 19),
    (("markers", 0, "label"), None),
    (("markers", 0, "type"), " "),
    (("steps",), 0),
    (("steps",), []),
    (("steps", 0), None),
    (("steps", 0, "index"), True),
    (("steps", 1, "index"), 1),
    (("steps", 0, "label"), 0),
    (("steps", 0, "start_m"), 1),
    (("steps", 1, "start_m"), 7),
    (("steps", 1, "start_m"), 9),
    (("steps", 1, "end_m"), 8),
    (("steps", 1, "end_m"), 19),
    (("steps", 0, "duration_s"), False),
    (("steps", 0, "duration_s"), 0),
    (("steps", 1, "distance_m"), -1),
    (("steps", 1, "distance_m"), float("nan")),
])
def test_rejects_invalid_field_values(field, value):
    course = example("workout_generated")
    parent = course
    for key in field[:-1]:
        parent = parent[key]
    parent[field[-1]] = value
    where = field[0] + "".join(f"[{key}]" if isinstance(key, int) else f".{key}" for key in field[1:])

    with pytest.raises(Course3DError, match=re.escape(where)):
        validate_course3d(course)


@pytest.mark.parametrize(("closed", "path"), [
    (False, [[0, 0]]),
    (False, [[0, 0], [0, 0]]),
    (False, [[0, 0], [5.01, 0]]),
    (True, [[0, 0], [2, 0], [0, 0]]),
    (True, [[0, 0], [4, 0], [8, 0]]),
    (True, [[0, 0], [4, 0], [8, 0], [0, 0]]),
])
def test_rejects_unusable_path_geometry(closed, path):
    course = example("island_fixed")
    course.update(path=path, closed=closed)
    with pytest.raises(Course3DError, match="path"):
        validate_course3d(course)


@pytest.mark.parametrize("profile", [[], [[0, 0]], [[1, 0], [32, 0]], [[0, 0], [31, 0]],
                                    [[0, 0], [32.1, 0]], [[0, 0], [2, 0], [1, 0], [32, 0]],
                                    [[0, 0], [2, 0], [2, 1], [32, 0]]])
def test_static_profile_requires_ordered_coverage(profile):
    course = example("island_fixed")
    course["elevation"]["profile"] = profile
    with pytest.raises(Course3DError, match=r"elevation\.profile"):
        validate_course3d(course)


def test_live_elevation_requires_empty_profile():
    course = example("island_follow")
    course["elevation"]["profile"] = [[0, 0], [32, 0]]
    with pytest.raises(Course3DError, match="muss bei follow_incline leer sein"):
        validate_course3d(course)


@pytest.mark.parametrize(("duration", "distance"), [(None, None), (4, 8)])
def test_steps_require_exactly_one_plan_unit(duration, distance):
    course = example("workout_generated")
    course["steps"][0].update(duration_s=duration, distance_m=distance)
    with pytest.raises(Course3DError, match="genau eines von duration_s und distance_m"):
        validate_course3d(course)


def test_non_workout_course_cannot_have_workout_steps():
    course = example("island_fixed")
    course["steps"] = example("workout_generated")["steps"]
    with pytest.raises(Course3DError, match="steps: nur für workout_generated und loop_adapted erlaubt"):
        validate_course3d(course)
