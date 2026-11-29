# SPDX-License-Identifier: EUPL-1.2

import json
import math

import pytest

from myrun_training.courses.course3d import Course3DError, validate_course3d
from myrun_training.courses.island3d import geo_to_local, klaus_island_course3d, local_to_geo
from myrun_training.virtual_course import haversine_m, load_course

MODES = ("island_fixed", "island_follow")


def _closed_path(course):
    return course["path"] + [course["path"][0]]


def _inside(point, polygon):
    x, y = point
    result = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            result = not result
    return result


def _distance_to_path(point, path):
    best = math.inf
    for a, b in zip(path, path[1:] + path[:1]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy))
    return best


@pytest.mark.parametrize("mode", MODES)
def test_valid_and_serializable(mode):
    course = klaus_island_course3d(mode)
    validate_course3d(json.loads(json.dumps(course, allow_nan=False)))
    assert course["kind"] == mode and course["closed"] is True
    assert course["length_m"] == 10_000.0


def test_unknown_mode_rejected():
    with pytest.raises(Course3DError):
        klaus_island_course3d("workout_generated")


def test_modes_share_path_and_differ_in_elevation():
    fixed, follow = klaus_island_course3d("island_fixed"), klaus_island_course3d("island_follow")
    assert fixed["path"] == follow["path"]
    assert fixed["scenery"] == follow["scenery"]
    assert fixed["elevation"]["mode"] == "static" and len(fixed["elevation"]["profile"]) > 100
    assert follow["elevation"] == {"mode": "follow_incline", "profile": []}


def test_path_length_spacing_and_closure():
    course = klaus_island_course3d()
    path = _closed_path(course)
    spacings = [math.dist(a, b) for a, b in zip(path, path[1:])]
    assert sum(spacings) == pytest.approx(10_000.0, abs=1.0)
    assert 0 < max(spacings) <= 5.0
    assert course["path"][0] != course["path"][-1]  # Ringschluss implizit


def test_geo_round_trip_and_match_with_source_course():
    course = klaus_island_course3d()
    origin = course["geo"]["origin_lat"], course["geo"]["origin_lon"]
    for x, y in course["path"][::97]:
        lat, lon = local_to_geo(x, y, *origin)
        bx, by = geo_to_local(lat, lon, *origin)
        assert math.hypot(bx - x, by - y) < 0.5
    # Lokale Punkte liegen auf der GPS-Strecke aus klaus_island.json (Abstand wenige Meter).
    gps = load_course("klaus_island").points
    for x, y in course["path"][::250]:
        point = local_to_geo(x, y, *origin)
        assert min(haversine_m(point, p) for p in gps) < 25.0
    assert math.hypot(*geo_to_local(*origin, *origin)) == 0.0


def test_elevation_profile_is_realistic():
    course = klaus_island_course3d()
    profile = course["elevation"]["profile"]
    assert profile[0][0] == 0 and profile[-1][0] == 10_000.0
    assert profile[0][1] == profile[-1][1]
    grades = [abs(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(profile, profile[1:])]
    assert max(grades) <= 0.08
    climb = sum(max(0.0, b[1] - a[1]) for a, b in zip(profile, profile[1:]))
    assert 60 <= climb <= 120
    assert min(h for _, h in profile) > course["scenery"]["water_level_m"]
    summit = max(profile, key=lambda p: p[1])
    assert 5800 <= summit[0] <= 7200 and summit[1] - min(h for _, h in profile) > 30


def test_land_is_inside_path():
    course = klaus_island_course3d()
    land = course["scenery"]["land"]
    assert len(land) >= 100
    assert all(_inside(p, course["path"]) for p in land)
    assert all(_distance_to_path(p, course["path"]) >= 5.0 for p in land[::10])
    assert course["scenery"]["water_level_m"] == 0


def test_objects_keep_distance_to_path():
    course = klaus_island_course3d()
    objects = course["scenery"]["objects"]
    for item in objects:
        if item["type"] in ("palm", "rock", "duck", "chest", "bar", "lighthouse", "monkey_statue_5"):
            assert _distance_to_path((item["x"], item["y"]), course["path"]) >= 3.0, item


def test_palms_inland_and_landmarks_present():
    course = klaus_island_course3d()
    objects = course["scenery"]["objects"]
    by_type = {}
    for item in objects:
        by_type.setdefault(item["type"], []).append(item)
    assert len(by_type["palm"]) >= 200
    assert all(_inside((p["x"], p["y"]), course["path"]) for p in by_type["palm"])
    for kind in ("bar", "duck", "monkey_statue_5", "lighthouse", "pier", "wreck"):
        assert len(by_type[kind]) == 1
    assert by_type["bar"][0]["label"] == "Zum Laufenden Fass"
    assert len(by_type["chest"]) == 9
    path = course["path"]
    start = path[0]
    assert math.dist((by_type["bar"][0]["x"], by_type["bar"][0]["y"]), start) < 80
    assert math.dist((by_type["pier"][0]["x"], by_type["pier"][0]["y"]), start) < 30
    # Leuchtturm am nördlichsten Punkt (Kap), Statue am Gipfelabschnitt.
    lighthouse = by_type["lighthouse"][0]
    assert lighthouse["y"] >= max(p[1] for p in path) - 20
    summit = max(course["elevation"]["profile"], key=lambda p: p[1])[0]
    statue = by_type["monkey_statue_5"][0]
    index = min(range(len(path)), key=lambda i: math.dist(path[i], (statue["x"], statue["y"])))
    assert abs(index * 4 - summit) < 400


def test_markers():
    markers = klaus_island_course3d()["markers"]
    km = [m for m in markers if m["type"] == "km"]
    assert [m["dist_m"] for m in km] == [1000.0 * i for i in range(1, 10)]
    assert [m["label"] for m in km] == [f"{i} km" for i in range(1, 10)]
    assert markers[0]["type"] == "start" and markers[-1]["type"] == "finish"


@pytest.mark.parametrize("mode", MODES)
def test_deterministic(mode):
    assert json.dumps(klaus_island_course3d(mode)) == json.dumps(klaus_island_course3d(mode))
