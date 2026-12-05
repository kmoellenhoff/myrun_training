# SPDX-License-Identifier: EUPL-1.2
import pytest

from myrun_training.users import UserProfile
from myrun_training.workouts.library import WorkoutLibrary
from myrun_training.workouts.model import Repeat, Segment, Workout, WorkoutError, resolve, summary


def segment(label="S"):
    return Segment(label=label, duration_s=60, speed_mode="absolute", speed_kmh_start=12)


def user():
    return UserProfile(id="u", name="U", ref_paces_s_per_km={"10k": 300})


def test_nested_roundtrip_steps_summary_and_library(tmp_path):
    w = Workout(id="t", name="T", blocks=[segment("A"), Repeat(2, [segment("B"), Repeat(3, [segment("C")])])])
    w = Workout.from_dict(w.to_dict())
    steps = resolve(w, user())
    assert [s.label for s in steps] == ["A", "B", "C", "C", "C", "B", "C", "C", "C"]
    assert [s.index for s in steps] == list(range(1, 10))
    assert all(s.block_index == 2 for s in steps[1:])
    assert steps[7].repeat_path == [{"index": 2, "count": 2}, {"index": 2, "count": 3}]
    assert (steps[7].repeat_index, steps[7].repeat_count) == (2, 3)
    assert summary(steps)["total_est_duration_s"] == 540
    library = WorkoutLibrary(tmp_path)
    library.save(w)
    assert library.list(user())[0]["segments"] == 9


def test_limits_before_resolve_and_from_dict():
    okay = Workout(id="t", name="T", blocks=[Repeat(10, [Repeat(10, [Repeat(10, [segment()])])])])
    assert len(resolve(okay, user())) == 1000
    excessive = Workout(id="t", name="T", blocks=[Repeat(10, [Repeat(10, [Repeat(11, [segment()])])])])
    for check in (lambda: resolve(excessive, user()), lambda: Workout.from_dict(excessive.to_dict())):
        with pytest.raises(WorkoutError, match="1000"):
            check()
    deep = Workout(id="t", name="T", blocks=[Repeat(1, [Repeat(1, [Repeat(1, [Repeat(1, [segment()])])])])])
    for check in (lambda: resolve(deep, user()), lambda: Workout.from_dict(deep.to_dict())):
        with pytest.raises(WorkoutError, match="3 Ebenen"):
            check()
    assert resolve(Workout(id="t", name="T"), user()) == []


def test_nested_bike_validation():
    invalid = Workout(id="t", name="T", sport="bike", blocks=[Repeat(2, [Repeat(2, [segment()])])])
    with pytest.raises(WorkoutError, match="Radworkouts"):
        invalid.validate()
