# SPDX-License-Identifier: EUPL-1.2
import pytest

from myrun_training.users import UserProfile
from myrun_training.workouts.model import (Message, Repeat, Segment, Workout, WorkoutError, profile_points,
                                           resolve, slugify, summary)


def user(**paces):
    return UserProfile(id="u", name="U", ref_paces_s_per_km={"10k": 300.0, **paces})    # 12 km/h


def seg(**kw):
    kw.setdefault("duration_s", 60)
    kw.setdefault("pace_pct_start", 100)
    return Segment(**kw)


def test_dict_roundtrip():
    w = Workout(id="t", name="T", tags=["a"], blocks=[
        seg(label="x", pace_pct_end=110, messages=[Message(5, "los")], incline_pct_start=1, incline_pct_end=2),
        Repeat(3, [seg(), Segment(duration_s=30, speed_mode="absolute", speed_kmh_start=8),
                   Segment(distance_m=500, speed_mode="hold")])])
    w.validate()
    w2 = Workout.from_dict(w.to_dict())
    assert w2.to_dict() == w.to_dict()
    assert w2.to_dict()["format"] == "myrun_training.workout" and w2.to_dict()["version"] == 1


def test_validation_messages_with_path():
    d = Workout(id="t", name="T", blocks=[seg(), Repeat(2, [seg(), seg()])]).to_dict()
    del d["blocks"][1]["segments"][1]["duration_s"]
    with pytest.raises(WorkoutError, match=r"Block 2, Segment 2: duration_s oder distance_m angeben"):
        Workout.from_dict(d)


@pytest.mark.parametrize("kw,match", [
    ({"duration_s": 10, "distance_m": 5}, "genau eines"),
    ({"duration_s": -1}, "größer als 0"),
    ({"pace_pct_start": 20}, "pace_pct_start"),
    ({"pace_pct_start": 250}, "pace_pct_start"),
    ({"incline_pct_start": 16}, "incline_pct_start"),
    ({"incline_pct_end": -4}, "incline_pct_end"),
    ({"reference": "x"}, "reference"),
    ({"speed_mode": "abs"}, "speed_mode"),
    ({"speed_mode": "absolute", "speed_kmh_start": 30}, "speed_kmh_start"),
    ({"speed_mode": "absolute", "speed_kmh_start": 0.5}, "speed_kmh_start"),
])
def test_segment_validation(kw, match):
    s = seg(**kw) if "duration_s" not in kw or "distance_m" in kw else seg(**kw)
    with pytest.raises(WorkoutError, match=match):
        s.validate()


def test_repeat_and_nesting_rules():
    with pytest.raises(WorkoutError, match="count"):
        Repeat(0, [seg()]).validate()
    with pytest.raises(WorkoutError, match="count"):
        Repeat(101, [seg()]).validate()
    d = Workout(id="t", name="T", blocks=[Repeat(2, [seg()])]).to_dict()
    d["blocks"][0]["segments"].append({"type": "repeat", "count": 2, "segments": []})
    with pytest.raises(WorkoutError, match="mindestens ein Segment"):
        Workout.from_dict(d)
    with pytest.raises(WorkoutError, match="Workout-ID"):
        Workout(id="A B", name="x", blocks=[seg()]).validate()
    with pytest.raises(WorkoutError, match="Kein Workout-Format"):
        Workout.from_dict({"blocks": []})


def test_resolve_pct_and_repeat():
    w = Workout(id="t", name="T", blocks=[seg(pace_pct_start=50, pace_pct_end=100, duration_s=600),
                                          Repeat(2, [seg(pace_pct_start=110), seg(pace_pct_start=80)])])
    steps = resolve(w, user())
    assert len(steps) == 5 and [s.index for s in steps] == [1, 2, 3, 4, 5]
    assert (steps[0].speed_start_kmh, steps[0].speed_end_kmh) == (6.0, 12.0)
    assert steps[1].speed_start_kmh == pytest.approx(13.2) and steps[1].repeat_index == 1
    assert steps[3].repeat_index == 2 and steps[3].repeat_count == 2 and steps[0].repeat_index is None
    assert steps[0].est_distance_m == pytest.approx(9 * 600 / 3.6)


def test_resolve_distance_hold_absolute():
    w = Workout(id="t", name="T", blocks=[
        Segment(distance_m=1000, speed_mode="absolute", speed_kmh_start=10),
        Segment(distance_m=1000, speed_mode="hold"),
        Segment(duration_s=60, speed_mode="hold")])
    a, b, c = resolve(w, user())
    assert a.est_duration_s == pytest.approx(360) and a.est_distance_m == 1000
    assert b.speed_start_kmh is None and b.est_duration_s == pytest.approx(300)
    assert c.est_distance_m is None and c.est_duration_s == 60
    sm = summary([a, b, c])
    assert sm["total_est_duration_s"] == pytest.approx(720) and sm["max_speed_kmh"] == 10
    assert sm["total_est_distance_m"] == pytest.approx(2000)


def test_reference_keys_default_ignored_and_fallback():
    w = Workout(id="t", name="T", blocks=[seg(reference="5k"), seg(reference="marathon")])
    u = user(**{"5k": 270.0})                # 13,33 km/h
    default = resolve(w, u)
    assert all(s.speed_start_kmh == pytest.approx(12) for s in default)
    assert w.blocks[0].reference == "5k"
    refd = resolve(w, u, use_reference_keys=True)
    assert refd[0].speed_start_kmh == pytest.approx(3600 / 270)
    assert refd[1].speed_start_kmh == pytest.approx(12) and "fehlt" in refd[1].notes[0]


def test_profile_points_and_incline_summary():
    w = Workout(id="t", name="T", blocks=[seg(duration_s=60, incline_pct_start=1, incline_pct_end=3),
                                          Segment(duration_s=30, speed_mode="hold")])
    steps = resolve(w, user())
    pts = profile_points(steps)
    assert pts[0] == (0.0, 60.0, 12.0, 12.0, 1, 3) and pts[1][:4] == (60.0, 90.0, 12.0, 12.0)
    assert summary(steps)["max_incline_pct"] == 3


def test_slugify():
    assert slugify("Größe 5×3 min!") == "groesse-5-3-min"
    assert slugify("???") == "workout"


def test_absolute_pace_roundtrip_resolution_and_boundaries():
    w = Workout(id="pace", name="Pace", blocks=[Segment(duration_s=120, speed_mode="pace_absolute",
                pace_s_per_km_start=301, pace_s_per_km_end=400)])
    w = Workout.from_dict(w.to_dict())
    step = resolve(w, user())[0]
    assert (step.speed_start_kmh, step.speed_end_kmh) == (12.0, 9.0)
    assert w.to_dict()["blocks"][0]["pace_s_per_km_start"] == 301
    for pace in (144, 4500):
        Segment(duration_s=1, speed_mode="pace_absolute", pace_s_per_km_start=pace).validate()


@pytest.mark.parametrize("pace", [None, True, 0, -1, 143, 4501, float("nan"), float("inf"), 300.5, "300"])
def test_absolute_pace_rejects_bad_values(pace):
    with pytest.raises(WorkoutError, match="pace_s_per_km_start"):
        Segment(duration_s=1, speed_mode="pace_absolute", pace_s_per_km_start=pace).validate()


def test_absolute_pace_forbidden_on_bike_even_as_hidden_field():
    for seg in (Segment(duration_s=1, speed_mode="pace_absolute", pace_s_per_km_start=300),
                Segment(duration_s=1, speed_mode="hold", pace_s_per_km_start=300)):
        with pytest.raises(WorkoutError):
            Workout(id="bike", name="Bike", sport="bike", blocks=[seg]).validate()


def test_absolute_pace_range_error_shows_pace_and_speed():
    with pytest.raises(WorkoutError, match=r"2:23 min/km; 25\.1748[0-9]* km/h"):
        Segment(duration_s=1, speed_mode="pace_absolute", pace_s_per_km_start=143).validate()
