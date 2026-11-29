# SPDX-License-Identifier: EUPL-1.2
"""Virtueller Kurs „Klaus Island“: Daten, Position, FIT mit GPS, GPX, Nutzerprofil, API und CLI."""

import json
import xml.etree.ElementTree as ET
from datetime import timedelta

import pytest
from fitdata import START
from fastapi.testclient import TestClient

from myrun_training.cli import main
from myrun_training.fit.export import build_fit
from myrun_training.history import HistoryStore
from myrun_training.users import UserError, UserProfile, VirtualCourseSettings
from myrun_training.virtual_course import COURSE_DIR, CourseError, haversine_m, list_courses, load_course
from myrun_training.web.app import create_app
from test_web import USER, make_config

fitdecode = pytest.importorskip("fitdecode")
sdk = pytest.importorskip("garmin_fit_sdk")


def deg(field):
    """fitdecode liefert Positionen als Semicircles (ganze Zahlen); hier in Grad umrechnen."""
    if field.name.endswith(("position_lat", "position_long")) and field.value is not None:
        return field.value * 180.0 / 2 ** 31
    return field.value


def frames(data: bytes):
    import io
    out: dict[str, list] = {}
    with fitdecode.FitReader(io.BytesIO(data)) as r:
        for f in r:
            if f.frame_type == fitdecode.FIT_FRAME_DATA:
                out.setdefault(f.name, []).append({x.name: deg(x) for x in f.fields})
    return out


def run_data(secs=1500, kmh=30.0):
    """secs Sekunden mit kmh: bei 30 km/h in 1500 s = 12,5 km (1,25 Runden)."""
    samples = []
    for i in range(secs + 1):
        samples.append({"elapsed_s": float(i), "wallclock": (START + timedelta(seconds=i)).isoformat(timespec="seconds"),
                        "state": "running" if i < secs else "finishing", "step_index": 1, "speed_set_kmh": kmh,
                        "speed_meas_kmh": kmh, "incline_set_pct": 0.0, "incline_meas_pct": 0.0,
                        "distance_m": round(i * kmh / 3.6, 1), "hr_bpm": None, "connected": True})
    summary = {"start": START.isoformat(), "time_scale": 1.0, "user_id": "anna", "steps": [{"index": 1}],
               "totals": {"elapsed_s": secs, "distance_m": secs * kmh / 3.6},
               "laps": [{"index": 1, "label": "A", "start_elapsed_s": 0.0, "end_elapsed_s": float(secs),
                         "duration_s": float(secs), "result": "fertig"}]}
    return summary, samples


# ------------------------------------------------------------------ Kursdaten
def test_course_file_is_closed_10km_island_with_enough_points():
    d = json.loads((COURSE_DIR / "klaus_island.json").read_text(encoding="utf-8"))
    pts = d["points"]
    assert len(pts) >= 200 and pts[0] == pts[-1]
    total = sum(haversine_m(a, b) for a, b in zip(pts, pts[1:]))
    assert total == pytest.approx(10_000.0, abs=1.0)
    assert d["length_m"] == pytest.approx(10_000.0, abs=1.0) and d["name"] == "Klaus Island"
    assert d["fictional"] is True and "iktiv" in d["notice"]
    c = load_course("klaus_island")
    assert c.length_m == pytest.approx(10_000.0, abs=1.0)
    assert [x.id for x in list_courses()] == ["klaus_island"]
    # Lage: westliches Mittelmeer vor Westsardinien (grobe Box; die genaue Prüfung macht tools/check_course_location.py)
    assert all(40.0 < la < 40.4 and 8.2 < lo < 8.45 for la, lo in pts)


def test_position_at_wraps_around():
    c = load_course("klaus_island")
    start = c.position_at(0)
    assert start == c.points[0]
    for d in (10_000.0, 20_000.0):
        la, lo = c.position_at(d)
        assert haversine_m((la, lo), start) < 2.0
    p125, p25 = c.position_at(12_500.0), c.position_at(2_500.0)
    assert haversine_m(p125, p25) < 1.0
    assert haversine_m(c.position_at(2_500.0), c.position_at(2_600.0)) == pytest.approx(100.0, abs=3.0)
    assert haversine_m(c.position_at(-2_500.0), c.position_at(7_500.0)) < 1.0


def test_unknown_course_and_bad_id():
    with pytest.raises(CourseError, match="nicht gefunden"):
        load_course("nirgendwo")
    with pytest.raises(CourseError):
        load_course("../users")


def test_gpx_is_valid_xml_with_track():
    c = load_course("klaus_island")
    root = ET.fromstring(c.to_gpx())
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    assert root.tag == "{http://www.topografix.com/GPX/1/1}gpx" and root.get("version") == "1.1"
    assert len(root.findall(".//g:trk/g:trkseg/g:trkpt", ns)) == len(c.points)
    assert root.find("g:trk/g:name", ns).text == "Klaus Island"
    assert "iktiv" in root.find("g:trk/g:desc", ns).text


# ------------------------------------------------------------------ FIT
def test_fit_with_course_has_positions_virtual_activity_and_laps():
    c = load_course("klaus_island")
    summary, samples = run_data()
    data = build_fit(summary, samples, course=c, course_offset_m=0.0)
    messages, errors = sdk.Decoder(sdk.Stream.from_byte_array(bytearray(data))).read()
    assert errors == []
    assert messages["session_mesgs"][0]["sub_sport"] == "virtual_activity"
    f = frames(data)
    assert f["session"][0]["sub_sport"] == "virtual_activity" and f["lap"][0]["sub_sport"] == "virtual_activity"
    recs = f["record"]
    assert all(r.get("position_lat") is not None and r.get("position_long") is not None for r in recs)
    assert all(40.0 < r["position_lat"] < 40.4 and 8.2 < r["position_long"] < 8.45 for r in recs)
    # Distanz 0 -> Kursanfang; Distanz 10 km -> wieder am Anfang (Runde 2); 12,5 km -> bei 2,5 km
    pos = lambda r: (r["position_lat"], r["position_long"])
    by_dist = {round(r["distance"]): r for r in recs}
    assert haversine_m(pos(recs[0]), c.points[0]) < 2.0
    r10 = min(recs, key=lambda r: abs(r["distance"] - 10_000.0))
    assert haversine_m(pos(r10), c.position_at(r10["distance"])) < 3.0
    assert haversine_m(pos(recs[-1]), c.position_at(2_500.0)) < 3.0
    assert by_dist
    s, lap = f["session"][0], f["lap"][0]
    assert (s["start_position_lat"], s["start_position_long"]) == pytest.approx(c.points[0], abs=1e-5)
    assert haversine_m((s["end_position_lat"], s["end_position_long"]), c.position_at(2_500.0)) < 3.0
    assert haversine_m((lap["end_position_lat"], lap["end_position_long"]), c.position_at(2_500.0)) < 3.0
    assert lap["start_position_lat"] == pytest.approx(c.points[0][0], abs=1e-5)


def test_start_offset_shifts_the_route():
    c = load_course("klaus_island")
    summary, samples = run_data(secs=100)
    f = frames(build_fit(summary, samples, course=c, course_offset_m=2_500.0))
    r0 = f["record"][0]
    assert haversine_m((r0["position_lat"], r0["position_long"]), c.position_at(2_500.0)) < 2.0


def test_course_overrides_sub_sport_option():
    c = load_course("klaus_island")
    summary, samples = run_data(secs=60)
    f = frames(build_fit(summary, samples, sub_sport="indoor_running", course=c))
    assert f["session"][0]["sub_sport"] == "virtual_activity"


def test_without_course_no_positions_and_treadmill():
    summary, samples = run_data(secs=60)
    f = frames(build_fit(summary, samples))
    assert f["session"][0]["sub_sport"] == "treadmill"
    assert all(r.get("position_lat") is None for r in f["record"])
    assert f["session"][0].get("start_position_lat") is None and f["lap"][0].get("end_position_lat") is None


def test_history_uses_course_from_summary_and_builds_track(tmp_path):
    hs = HistoryStore(tmp_path, fit_options={"sub_sport": "treadmill"})
    summary, samples = run_data(secs=300)
    summary["virtual_course"] = {"course": "klaus_island", "start_offset_m": 500.0}
    rid = hs.save("anna", "test", START, summary, samples)
    f = frames(hs.export_fit("anna", rid).read_bytes())
    assert f["session"][0]["sub_sport"] == "virtual_activity" and f["record"][0]["position_lat"] is not None
    tr = hs.track("anna", rid)
    c = load_course("klaus_island")
    assert tr["course"] == "klaus_island" and 2 < len(tr["points"]) <= 601
    assert tr["points"][0] == pytest.approx(list(c.position_at(500.0)), abs=1e-5)
    # Lauf ohne Kurs: kein Track, keine Positionen
    summary2, samples2 = run_data(secs=300)
    rid2 = hs.save("anna", "test2", START, summary2, samples2)
    assert hs.track("anna", rid2) is None
    assert frames(hs.export_fit("anna", rid2).read_bytes())["session"][0]["sub_sport"] == "treadmill"


# ------------------------------------------------------------------ Nutzerprofil
def test_profile_defaults_and_roundtrip():
    p = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0})
    assert p.virtual_course == VirtualCourseSettings(False, "klaus_island", 0.0)
    assert p.to_dict()["virtual_course"] == {"enabled": False, "course": "klaus_island", "start_offset_m": 0.0}
    d = p.to_dict()
    d["virtual_course"] = {"enabled": True, "course": "klaus_island", "start_offset_m": 1234.5}
    q = UserProfile.from_dict(d)
    assert q.virtual_course.enabled and q.virtual_course.start_offset_m == 1234.5
    old = p.to_dict()
    del old["virtual_course"]                       # ältere Profile ohne den Schlüssel
    assert UserProfile.from_dict(old).virtual_course.enabled is False


@pytest.mark.parametrize("vc", [{"enabled": "ja"}, {"course": "gibtsnicht"}, {"start_offset_m": -1},
                                {"start_offset_m": "5"}, {"start_offset_m": float("nan")}, {"start_offset_m": 1e9}])
def test_profile_validation(vc):
    d = UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}).to_dict()
    d["virtual_course"] = {**d["virtual_course"], **vc}
    with pytest.raises(UserError):
        UserProfile.from_dict(d)


# ------------------------------------------------------------------ API und CLI
@pytest.fixture
def client(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=30.0)
    with TestClient(app) as c:
        yield c


def test_api_courses_and_user_option(client):
    lst = client.get("/api/courses").json()
    assert lst[0]["id"] == "klaus_island" and lst[0]["length_m"] == pytest.approx(10_000, abs=1)
    d = client.get("/api/courses/klaus_island").json()
    assert len(d["points"]) >= 200 and "iktiv" in d["notice"]
    r = client.get("/api/courses/klaus_island.gpx")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/gpx+xml")
    assert ET.fromstring(r.text).tag.endswith("gpx")
    assert client.get("/api/courses/nope").status_code == 404
    assert client.get("/api/courses/nope.gpx").status_code == 404
    assert client.post("/api/users", json=USER).status_code == 201
    assert client.get("/api/users/anna").json()["virtual_course"]["enabled"] is False
    body = {**USER, "virtual_course": {"enabled": True, "course": "klaus_island", "start_offset_m": 100}}
    assert client.put("/api/users/anna", json=body).status_code == 200
    assert client.get("/api/users/anna").json()["virtual_course"] == {"enabled": True, "course": "klaus_island",
                                                                      "start_offset_m": 100.0}
    bad = {**USER, "virtual_course": {"enabled": True, "course": "x"}}
    assert client.put("/api/users/anna", json=bad).status_code == 400


def test_cli_courses(tmp_path, capsys):
    c = tmp_path / "config.toml"
    c.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    cfg = ["--config", str(c)]
    assert main(cfg + ["courses", "list"]) == 0
    assert "klaus_island: Klaus Island, 10.00 km" in capsys.readouterr().out
    out = tmp_path / "k.gpx"
    assert main(cfg + ["courses", "export", "klaus_island", "-o", str(out)]) == 0
    capsys.readouterr()
    assert ET.fromstring(out.read_text(encoding="utf-8")).tag.endswith("gpx")
    assert main(cfg + ["courses", "export", "klaus_island"]) == 0
    assert capsys.readouterr().out.startswith("<?xml")
    assert main(cfg + ["courses", "export", "nope"]) == 2
