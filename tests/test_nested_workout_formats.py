# SPDX-License-Identifier: EUPL-1.2
"""Verschachtelte Wiederholungen in FIT-Import und ZWO-Export."""

import xml.etree.ElementTree as ET

import pytest
from garmin_fit_sdk import Encoder

from myrun_training.workouts.fit import import_fit
from myrun_training.workouts.model import Message, Repeat, Segment, Workout, WorkoutError
from myrun_training.workouts.zwo import export_zwo


def make_fit(spec, indexes=None):
    encoder = Encoder()
    encoder.write_mesg({"mesg_num": 0, "type": "workout", "manufacturer": "development", "product": 0})
    encoder.write_mesg({"mesg_num": 26, "sport": "running", "num_valid_steps": len(spec), "wkt_name": "Test"})
    for i, item in enumerate(spec):
        if isinstance(item, tuple):
            first, count = item
            step = {"duration_type": "repeat_until_steps_cmplt", "duration_value": first,
                    "target_type": "open", "target_value": count}
        else:
            step = {"duration_type": "time", "duration_value": item * 1000, "target_type": "open"}
        encoder.write_mesg({"mesg_num": 27, "message_index": indexes[i] if indexes else i, **step})
    return bytes(encoder.close())


def test_fit_nested_starts_and_preceding_blocks():
    workout, _ = import_fit(make_fit([10, 20, 30, (1, 2), 40, (1, 3), 50]))
    before, outer, after = workout.blocks
    assert before.duration_s == 10 and after.duration_s == 50
    assert outer.count == 3
    inner, following = outer.segments
    assert inner.count == 2 and [s.duration_s for s in inner.segments] == [20, 30]
    assert following.duration_s == 40


def test_fit_rejects_partially_overlapping_repeats():
    with pytest.raises(WorkoutError, match="Beginn der Wiederholung"):
        import_fit(make_fit([10, 20, (0, 2), 30, (1, 2)]))


def test_zwo_nested_flattens_in_order_with_messages_and_incline_warning():
    def segment(seconds, text="", incline=0):
        return Segment(label=text or "Abschnitt", duration_s=seconds, speed_mode="pace_pct",
                       pace_pct_start=100, pace_pct_end=100, incline_pct_start=incline,
                       incline_pct_end=incline, messages=[Message(0, text)] if text else [])

    w = Workout(id="test", name="Test", blocks=[Repeat(2, [segment(10, "A"),
                 Repeat(2, [segment(20, "B", 1), segment(30, "C")])])])
    xml, warnings = export_zwo(w)
    elements = list(ET.fromstring(xml).find("workout"))
    assert [int(e.attrib["Duration"]) for e in elements] == [10, 20, 30, 20, 30] * 2
    assert [e.find("textevent").attrib["message"] for e in elements] == ["A", "B", "C", "B", "C"] * 2
    assert any("Verschachtelte" in warning for warning in warnings)
    assert any("Steigung" in warning for warning in warnings)


def test_fit_rejects_missing_step_index():
    with pytest.raises(WorkoutError, match="Schrittindizes"):
        import_fit(make_fit([10, 20, (0, 2)], indexes=[0, 2, 3]))


def test_zwo_export_limits_flat_expansion_before_unrolling():
    s = Segment(label="A", duration_s=10, speed_mode="hold")
    workout = Workout(id="test", name="Test", blocks=[Repeat(100, [s] * 11)])
    with pytest.raises(WorkoutError, match="1000"):
        export_zwo(workout)
