# SPDX-License-Identifier: EUPL-1.2
"""Höhe aus Steigung und Strecke, Ausreißerfilter für die Steigung."""

import pytest

from myrun_training.elevation import ascent_descent, filter_grade_outliers, relative_altitudes
from myrun_training.engine.recorder import Recorder


def test_outlier_missing_decimal_point_replaced():
    assert filter_grade_outliers([4.9, 49.0, 5.0]) == [4.9, 4.9, 5.0]
    assert filter_grade_outliers([4.9, 49.0, 50.0, 5.0], [0, 1, 2, 3]) == [4.9, 4.9, 4.9, 5.0]


def test_outlier_range_and_jump():
    assert filter_grade_outliers([2.0, 25.0, -6.0, 2.5]) == [2.0, 2.0, 2.0, 2.5]
    assert filter_grade_outliers([0.0, 9.0]) == [0.0, 0.0]             # Sprung 9 > 8 %-Punkte binnen 1 s
    assert filter_grade_outliers([0.0, 8.0]) == [0.0, 8.0]             # genau 8: erlaubt
    assert filter_grade_outliers([0.0, 9.0], [0, 5]) == [0.0, 9.0]     # nach > 2 s echte Änderung


def test_outlier_none_and_start():
    assert filter_grade_outliers([None, 49.0, 3.0, None]) == [None, None, 3.0, None]


def test_no_jump_in_altitude():
    pts = [(i * 3.0, g) for i, g in enumerate([4.9, 4.9, 49.0, 5.0, 5.0])]
    alts = relative_altitudes(pts)
    clean = relative_altitudes([(d, 4.9 if g == 49.0 else g) for d, g in pts])
    assert alts == pytest.approx(clean)
    assert max(b - a for a, b in zip(alts, alts[1:])) < 0.2
    up, down = ascent_descent(alts)
    assert up < 0.7 and down == 0


def test_relative_altitudes_basic_unchanged():
    assert relative_altitudes([(0, 5.0), (100, 5.0), (200, -2.0)]) == pytest.approx([0.0, 5.0, 3.0])
    assert relative_altitudes([(0, None), (100, None)]) == [0.0, 0.0]


def test_recorded_live_ascent_matches_each_summary_prefix():
    recorder = Recorder()
    samples = [
        ("running", 0, 0, None, 4), ("running", 1, 100, 5, 1),
        ("running", 2, 200, 49, 1), ("paused", 3, 250, 15, 1),
        ("running", 4, 300, -2, 1), ("running", 5, 290, None, None),
        ("running", 6, 400, 10, 1), ("running", 9, 500, 10, 1),
    ]
    for state, elapsed, distance, measured, target in samples:
        recorder.add_sample(state=state, elapsed_s=elapsed, distance_m=distance,
                            incline_meas_pct=measured, incline_set_pct=target)
        rows = [r for r in recorder.samples if r["state"] == "running"]
        points = [(r["distance_m"], r["incline_meas_pct"] if r["incline_meas_pct"] is not None
                   else r["incline_set_pct"]) for r in rows]
        up, _ = ascent_descent(relative_altitudes(points, [r["elapsed_s"] or 0 for r in rows]))
        assert recorder.live_ascent.ascent == pytest.approx(up)
