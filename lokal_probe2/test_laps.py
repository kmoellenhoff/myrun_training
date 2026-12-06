import pytest

from lokal_probe2.laps import lap_summary


def lap(d, t, hr=None):
    return {"distance_m": d, "duration_s": t, "avg_hr": hr}


def test_empty():
    assert lap_summary([]) == {"count": 0, "distance_km": 0.0, "duration_s": 0, "pace": None, "avg_hr": None}


def test_single_lap():
    assert lap_summary([lap(1000, 300, 140)]) == {
        "count": 1, "distance_km": 1.0, "duration_s": 300, "pace": "5:00", "avg_hr": 140}


def test_totals_and_rounding():
    r = lap_summary([lap(1234.5, 400.4, None), lap(765.5, 200.2, None)])
    assert r["count"] == 2
    assert r["distance_km"] == 2.0
    assert r["duration_s"] == 601          # 600,6 -> 601
    assert r["pace"] == "5:00"             # 600,6 s / 2,0 km = 300,3 s/km
    assert r["avg_hr"] is None


def test_duration_half_up():
    assert lap_summary([lap(1000, 100.5)])["duration_s"] == 101
    assert lap_summary([lap(1000, 102.5)])["duration_s"] == 103


def test_distance_km_two_decimals():
    assert lap_summary([lap(1004.9, 300)])["distance_km"] == 1.0
    assert lap_summary([lap(1005, 300)])["distance_km"] == 1.01
    assert lap_summary([lap(12345.6, 3600)])["distance_km"] == 12.35


def test_pace_carry_minute():
    assert lap_summary([lap(1000, 359.6)])["pace"] == "6:00"
    assert lap_summary([lap(1000, 359.4)])["pace"] == "5:59"
    assert lap_summary([lap(1000, 245)])["pace"] == "4:05"
    assert lap_summary([lap(500, 600)])["pace"] == "20:00"


def test_pace_none_without_distance():
    assert lap_summary([lap(0, 120, 100)])["pace"] is None


def test_avg_hr_weighted_by_duration():
    r = lap_summary([lap(1000, 300, 150), lap(1000, 100, 110)])
    assert r["avg_hr"] == 140              # (150*300 + 110*100) / 400


def test_avg_hr_ignores_missing():
    r = lap_summary([lap(1000, 300, 150), lap(1000, 300, None)])
    assert r["avg_hr"] == 150


def test_avg_hr_half_up():
    assert lap_summary([lap(1000, 100, 140), lap(1000, 100, 141)])["avg_hr"] == 141     # 140,5 -> 141


def test_input_not_modified():
    laps = [lap(1000, 300, 140)]
    lap_summary(laps)
    assert laps == [lap(1000, 300, 140)]


@pytest.mark.parametrize("bad", [
    [{"distance_m": 1000, "duration_s": 300}],
    [lap(-1, 300)],
    [lap(1000, 0)],
    [lap(1000, -5)],
    [lap(1000, 300, -1)],
    [lap(1000, 300, 140.5)],
    [lap("1000", 300)],
    [lap(1000, 300, True)],
    ["keine Runde"],
])
def test_invalid_lap(bad):
    with pytest.raises(ValueError):
        lap_summary(bad)


@pytest.mark.parametrize("bad", [None, "abc", (lap(1000, 300),), {"distance_m": 1000}])
def test_not_a_list(bad):
    with pytest.raises(TypeError):
        lap_summary(bad)
