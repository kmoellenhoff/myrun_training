# SPDX-License-Identifier: EUPL-1.2
import pytest

from myrun_training.users import UserProfile
from myrun_training.workouts.model import Repeat, Segment, Workout
from myrun_training.workouts.zwo import ZwoError, export_zwo, import_zwo

USER = UserProfile(id="u", name="U", ref_paces_s_per_km={"10k": 300.0, "5k": 270.0})   # 12 / 13,33 km/h


def zwo(body, sport="run", extra="", head=""):
    return (f'{head}<workout_file><author>A</author><name>Test Lauf</name><description>D</description>'
            f'<sportType>{sport}</sportType><durationType>time</durationType>{extra}'
            f'<tags><tag name="x"/><tag name="y"/></tags><workout>{body}</workout></workout_file>').encode()


ALL = ('<Warmup Duration="300" PowerLow="0.6" PowerHigh="0.8" pace="1"><textevent timeoffset="10" message="Hallo"/></Warmup>'
       '<SteadyState Duration="120" Power="1.0"/>'
       '<IntervalsT Repeat="4" OnDuration="60" OffDuration="30" OnPower="1.1" OffPower="0.7" pace="2"/>'
       '<Ramp Duration="60" PowerLow="0.7" PowerHigh="0.9"/>'
       '<FreeRide Duration="90"/><MaxEffort Duration="30"/>'
       '<Cooldown Duration="200" PowerLow="0.8" PowerHigh="0.5"/>')


def test_import_all_elements():
    w, warns = import_zwo(zwo(ALL), "Mein Lauf.zwo")
    assert w.id == "mein-lauf" and w.name == "Test Lauf" and w.tags == ["x", "y"] and w.source == "zwo:Mein Lauf.zwo"
    b = w.blocks
    assert (b[0].pace_pct_start, b[0].pace_pct_end, b[0].reference) == (60, 80, "5k")
    assert b[0].messages[0].text == "Hallo" and b[0].messages[0].offset_s == 10
    assert (b[1].pace_pct_start, b[1].pace_pct_end, b[1].reference) == (100, 100, "10k")
    assert isinstance(b[2], Repeat) and b[2].count == 4
    assert [s.label for s in b[2].segments] == ["An", "Aus"]
    assert [s.pace_pct_start for s in b[2].segments] == [110, 70]
    assert (b[3].pace_pct_start, b[3].pace_pct_end) == (70, 90)
    assert b[4].speed_mode == "hold" and b[5].speed_mode == "hold"
    assert (b[6].pace_pct_start, b[6].pace_pct_end) == (80, 50)
    assert sum("kein Sollwert" in x for x in warns) == 1 or any("kein Sollwert" in x for x in warns)


@pytest.mark.parametrize("sport", ["run", "Run", "RUN"])
def test_sport_type_case(sport):
    w, _ = import_zwo(zwo('<SteadyState Duration="60" Power="1"/>', sport=sport), "a.zwo")
    assert len(w.blocks) == 1


def test_bike_power_import():
    data = zwo('<SteadyState Duration="60" Power="0.8"/>', sport="bike")
    w, warns = import_zwo(data, "a.zwo")
    assert w.sport == "bike"
    assert w.blocks[0].power_pct_start == 80
    assert w.blocks[0].speed_mode == "power_pct"
    assert not warns


def test_entity_attacks_rejected():
    lol = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">]>'
           b'<workout_file><name>&lol2;</name><workout/></workout_file>')
    with pytest.raises(ZwoError, match="abgelehnt"):
        import_zwo(lol, "x.zwo")
    xxe = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>'
           b'<workout_file><name>&e;</name><workout/></workout_file>')
    with pytest.raises(ZwoError, match="abgelehnt"):
        import_zwo(xxe, "x.zwo")


def test_size_limit_and_garbage():
    with pytest.raises(ZwoError, match="zu groß"):
        import_zwo(b"<a>" + b"x" * 1_100_000 + b"</a>", "x.zwo")
    with pytest.raises(ZwoError, match="kein gültiges XML"):
        import_zwo(b"<a>", "x.zwo")
    with pytest.raises(ZwoError, match="keine ZWO"):
        import_zwo(b"<foo/>", "x.zwo")


def test_unknown_elements_and_attributes_warn():
    w, warns = import_zwo(zwo('<SteadyState Duration="60" Power="1" cadence="90"/><Blubb Duration="5"/>',
                              extra="<foo/>"), "a.zwo")
    assert len(w.blocks) == 1
    text = "\n".join(warns)
    assert "cadence" in text and "Blubb" in text and "foo" in text


def test_power_clamped_and_pace_fallback():
    w, warns = import_zwo(zwo('<SteadyState Duration="60" Power="3" pace="9"/>'
                              '<SteadyState Duration="60" Power="0.1"/>'), "a.zwo")
    assert w.blocks[0].pace_pct_start == 200 and w.blocks[1].pace_pct_start == 30
    assert w.blocks[0].reference == "10k"
    assert any("außerhalb" in x for x in warns) and any("pace" in x for x in warns)


def test_distance_duration_type():
    data = zwo('<SteadyState Duration="1000" Power="1"/>').replace(b"durationType>time", b"durationType>distance")
    w, warns = import_zwo(data, "d.zwo")
    assert w.blocks[0].distance_m == 1000 and w.blocks[0].duration_s is None
    assert any("Meter" in x for x in warns)


def test_export_mapping():
    w, _ = import_zwo(zwo(ALL), "a.zwo")
    xml, warns = export_zwo(w, USER)
    assert "<sportType>run</sportType>" in xml and "<durationType>time</durationType>" in xml
    assert '<Warmup Duration="300" PowerLow="0.6" PowerHigh="0.8" pace="1">' in xml
    assert '<textevent timeoffset="10" message="Hallo" />' in xml or 'message="Hallo"' in xml
    assert '<SteadyState Duration="120" Power="1" pace="2" />' in xml
    assert '<IntervalsT Repeat="4" OnDuration="60" OffDuration="30" OnPower="1.1" OffPower="0.7" pace="2" />' in xml
    assert '<Ramp Duration="60" PowerLow="0.7" PowerHigh="0.9"' in xml
    assert xml.count("<FreeRide") == 2
    assert '<Cooldown Duration="200" PowerLow="0.8" PowerHigh="0.5"' in xml
    assert any("FreeRide" in x for x in warns)


def test_roundtrip():
    w1, _ = import_zwo(zwo(ALL), "a.zwo")
    xml, _ = export_zwo(w1, None)
    w2, _ = import_zwo(xml.encode(), "a.zwo")
    d1, d2 = w1.to_dict(), w2.to_dict()
    for d in (d1, d2):
        for blk in d["blocks"]:
            for s in blk.get("segments", [blk]):
                s["label"] = ""
    assert d1["blocks"] == d2["blocks"]
    assert w2.name == w1.name and w2.tags == w1.tags


def test_incline_warning():
    w = Workout(id="t", name="T", blocks=[Segment(duration_s=60, pace_pct_start=100, incline_pct_start=2,
                                                  incline_pct_end=2)])
    _, warns = export_zwo(w, None)
    assert any("keine Steigung" in x and "geht verloren" in x for x in warns)
    w.blocks[0].incline_pct_start = w.blocks[0].incline_pct_end = 0
    assert not any("Steigung" in x for x in export_zwo(w, None)[1])


def test_export_distance_to_time_and_absolute():
    w = Workout(id="t", name="T", blocks=[
        Segment(distance_m=1000, speed_mode="absolute", speed_kmh_start=12),
        Segment(duration_s=60, speed_mode="absolute", speed_kmh_start=6)])
    xml, warns = export_zwo(w, USER)
    assert 'Duration="300" Power="1"' in xml and 'Duration="60" Power="0.5"' in xml
    assert "Distanz in Zeit umgerechnet" in warns
    with pytest.raises(ZwoError, match="Nutzer"):
        export_zwo(w, None)


def test_export_repeat_unrolled_when_not_two_constant():
    w = Workout(id="t", name="T", blocks=[Repeat(2, [
        Segment(duration_s=60, pace_pct_start=100), Segment(duration_s=60, pace_pct_start=70, pace_pct_end=90),
        Segment(duration_s=30, pace_pct_start=80)])])
    xml, _ = export_zwo(w, None)
    assert "IntervalsT" not in xml and xml.count("<SteadyState") == 4 and xml.count("<Ramp") == 2


def test_absolute_pace_zwo_roundtrip_and_external_power():
    seg = Segment(duration_s=60, speed_mode="pace_absolute", pace_s_per_km_start=300, pace_s_per_km_end=400)
    w = Workout(id="pace", name="Pace", blocks=[seg])
    xml, warns = export_zwo(w, USER)
    assert 'PowerLow="1"' in xml and 'PowerHigh="0.75"' in xml
    assert any("relative Power" in x for x in warns)
    imported, _ = import_zwo(xml)
    assert imported.blocks[0].speed_mode == "pace_absolute"
    assert (imported.blocks[0].pace_s_per_km_start, imported.blocks[0].pace_s_per_km_end) == (300, 400)
    with pytest.raises(ZwoError, match="Nutzer"):
        export_zwo(w)


@pytest.mark.parametrize("start,end", [("143", "300"), ("0", "300"), ("nan", "300"), ("300.5", "300")])
def test_invalid_myrun_pace_metadata_cannot_bypass_validation(start, end):
    body = (f'<SteadyState Duration="60" Power="1" myrun_pace_s_per_km_start="{start}" '
            f'myrun_pace_s_per_km_end="{end}"/>')
    with pytest.raises(ZwoError):
        import_zwo(zwo(body))


def test_nested_absolute_pace_zwo_roundtrip():
    p = Segment(duration_s=60, speed_mode="pace_absolute", pace_s_per_km_start=300)
    w = Workout(id="pace", name="Pace", blocks=[Repeat(2, [Repeat(2, [p])])])
    xml, _ = export_zwo(w, USER)
    imported, _ = import_zwo(xml)
    assert len(imported.blocks) == 4
    assert all(s.speed_mode == "pace_absolute" and s.pace_s_per_km_start == 300 for s in imported.blocks)
