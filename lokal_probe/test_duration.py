import pytest

from lokal_probe.duration import parse_duration_s


@pytest.mark.parametrize("text, expected", [
    ("1h30m", 5400),
    ("1h 2m 3s", 3723),
    ("  45s  ", 45),
    ("2H", 7200),
    ("90m", 5400),
    ("1h   5s", 3605),
    ("0s", 0),
    ("12:05", 725),
    ("1:02:03", 3723),
    ("0:00", 0),
    ("100:00", 6000),
    ("90", 90),
    ("  7  ", 7),
])
def test_valid(text, expected):
    assert parse_duration_s(text) == expected


@pytest.mark.parametrize("text", [
    "", "   ", "h", "1 h", "30m1h", "1h1h", "-5s", "1.5h", "+3s",
    "12:5", "12:60", "1:60:00", "1:02:3", "1:2:03", "abc", "5x", "1h:30", "1h30", ":30",
])
def test_invalid(text):
    with pytest.raises(ValueError):
        parse_duration_s(text)


def test_type():
    with pytest.raises(TypeError):
        parse_duration_s(90)
