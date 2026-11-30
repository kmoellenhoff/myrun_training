# SPDX-License-Identifier: EUPL-1.2
"""H10: GPS für 3D-Strecken – Abbildung lokale Meter <-> GPS, Wasserfläche, Spalte course_progress_m, FIT, Historie."""

import csv
import io
import math

import pytest
from fitdata import START, synthetic_run
from test_engine import DONE, USER, ERig, S, seg, workout

from myrun_training.courses import catalog
from myrun_training.courses.generate import generate_workout_course
from myrun_training.courses.geomap import (GEO_HALF_M, TRUSTED_RADIUS_M, anchor, build_geo_track, course_from_choice,
                                           geo_track_for_choice)
from myrun_training.courses.island3d import geo_to_local
from myrun_training.engine.recorder import SAMPLE_COLUMNS, Recorder
from myrun_training.fit.export import build_fit
from myrun_training.history import HistoryStore
from myrun_training.virtual_course import haversine_m, load_course

fitdecode = pytest.importorskip("fitdecode")
sdk = pytest.importorskip("garmin_fit_sdk")

KINDS = [("island_fixed", 10_000.0), ("island_follow", 10_000.0), ("track_400", 400.0),
         ("workout_generated", 42_000.0), ("workout_generated", 3_000.0),
         ("loop_adapted", 50_000.0), ("loop_adapted", 5_000.0)]


def choice(kind, length):
    return {"kind": kind, "length_m": length, "seed": 42,
            "id": {"island_fixed": "klaus_island", "island_follow": "klaus_island_follow",
                   "track_400": "track_400"}.get(kind, kind)}


def frames(data: bytes):
    out: dict[str, list] = {}
    with fitdecode.FitReader(io.BytesIO(data)) as r:
        for f in r:
            if f.frame_type == fitdecode.FIT_FRAME_DATA:
                row = {}
                for x in f.fields:
                    v = x.value
                    if x.name.endswith(("position_lat", "position_long")) and v is not None:
                        v = v * 180.0 / 2 ** 31
                    row[x.name] = v
                out.setdefault(f.name, []).append(row)
    return out


def pos(r):
    return r["position_lat"], r["position_long"]


# ------------------------------------------------------------------ Abbildung lokale Meter <-> GPS
@pytest.mark.parametrize("kind,length", KINDS)
def test_local_geo_roundtrip_under_half_meter(kind, length):
    g = geo_track_for_choice(choice(kind, length))
    for frac in (0.0, 0.1, 0.37, 0.5, 0.83, 0.999):
        x, y = g.local_at(length * frac)
        back = g.geo_to_local(*g.local_to_geo(x, y))
        assert math.dist(back, (x, y)) < 0.5


def test_klaus_island_uses_course_geo_and_matches_local_to_geo():
    course = catalog.get_course("klaus_island")
    g = build_geo_track(course)
    assert g.uses_course_geo and g.scale == 1.0
    x, y = course["path"][100]
    lat, lon = g.local_to_geo(x, y)
    o = (course["geo"]["origin_lat"], course["geo"]["origin_lon"])
    assert geo_to_local(lat, lon, *o) == pytest.approx((x, y), abs=0.01)
    # Anker = Mittelpunkt von Klaus Island, Weg liegt auf der Kursdatei (Teil A) bis auf wenige Meter
    ring = load_course("klaus_island")
    assert haversine_m(anchor(), (course["geo"]["origin_lat"], course["geo"]["origin_lon"])) < 0.01
    assert haversine_m(g.position_at(0.0), ring.points[0]) < 5.0


def test_position_follows_arc_length_and_closes():
    g = geo_track_for_choice(choice("track_400", 400.0))
    assert haversine_m(g.position_at(0.0), g.position_at(400.0)) < 0.01       # geschlossen
    assert haversine_m(g.position_at(10.0), g.position_at(410.0)) < 0.01
    assert 9.0 < haversine_m(g.position_at(0.0), g.position_at(10.0)) < 10.1   # 10 m Weg ~ 10 m Luftlinie
    o = geo_track_for_choice(choice("workout_generated", 3000.0))
    assert haversine_m(o.position_at(3000.0), o.position_at(99_999.0)) < 0.01  # offen: Ende bleibt am Ziel
    assert haversine_m(o.position_at(0.0), o.position_at(3000.0)) > 100


def test_foreign_geo_is_ignored():
    c = dict(catalog.get_course("track_400"), geo={"origin_lat": 0.0, "origin_lon": 0.0})
    g = build_geo_track(c)
    assert not g.uses_course_geo
    assert haversine_m(g.position_at(0.0), anchor()) < 200
    near = dict(c, geo={"origin_lat": anchor()[0], "origin_lon": anchor()[1]})
    assert build_geo_track(near).uses_course_geo
    assert TRUSTED_RADIUS_M < 25_000


# ------------------------------------------------------------------ Wasserfläche (Grenzen aus tools/check_course_location.py --geo-box)
def water_box():
    """Rechteck aus der Prüfung: ±GEO_HALF_M um den Anker, als lat/lon-Grenzen."""
    from myrun_training.courses.island3d import local_to_geo
    lo = local_to_geo(-GEO_HALF_M, -GEO_HALF_M, *anchor())
    hi = local_to_geo(GEO_HALF_M, GEO_HALF_M, *anchor())
    return lo[0] - 1e-6, hi[0] + 1e-6, lo[1] - 1e-6, hi[1] + 1e-6


@pytest.mark.parametrize("kind,length", KINDS)
def test_all_points_inside_checked_water_box(kind, length):
    course = course_from_choice(choice(kind, length))
    g = build_geo_track(course)
    la0, la1, lo0, lo1 = water_box()
    for x, y in course["path"]:
        lat, lon = g.local_to_geo(x, y)
        assert la0 <= lat <= la1 and lo0 <= lon <= lo1, (kind, length, lat, lon)
    for frac in range(0, 101, 5):
        lat, lon = g.position_at(length * frac / 100)
        assert la0 <= lat <= la1 and lo0 <= lon <= lo1


def test_box_values_from_check_are_documented_constants():
    la0, la1, lo0, lo1 = water_box()
    # 14 km x 14 km um 40,1999 N / 8,3295 O (Prüfergebnis: alles Wasser, >= 3 km vom Land, Europe/Rome)
    assert la1 - la0 == pytest.approx(14_000 / 111_195, rel=0.01) and 40.1 < la0 < la1 < 40.3
    assert 8.2 < lo0 < lo1 < 8.45


def test_choice_without_length_falls_back():
    c = course_from_choice({"kind": "loop_adapted", "loop_km": 4.0})
    assert c["length_m"] == 4000.0 and c["closed"]
    c = course_from_choice({"kind": "workout_generated"}, total_distance_m=2500.0)
    assert c["length_m"] == 2500.0 and not c["closed"]
    with pytest.raises(ValueError):
        course_from_choice({"kind": "wolke"})


# ------------------------------------------------------------------ Aufzeichnung
def test_recorder_column_and_old_csv_readable(tmp_path):
    assert SAMPLE_COLUMNS[-2:] == ("course_progress_m", "course_edge_id")        # H10, H11
    rec = Recorder()
    rec.add_sample(elapsed_s=1.0, state="running", course_progress_m=12.5)
    rec.add_sample(elapsed_s=2.0, state="running")
    hs = HistoryStore(tmp_path)
    summary, _ = synthetic_run()
    rid = hs.save("anna", "t", START, summary, rec.samples)
    rows = list(csv.DictReader(open(hs.samples_path("anna", rid), encoding="utf-8")))
    assert rows[0]["course_progress_m"] == "12.5" and rows[1]["course_progress_m"] == ""
    # alte CSV ohne Spalte: weiterhin lesbar, Export ohne Positionen
    summary, samples = synthetic_run()
    old_cols = SAMPLE_COLUMNS[:-2]
    d = hs.run_dir("anna", rid)
    with open(d / "samples.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=old_cols)
        w.writeheader()
        for row in samples:
            w.writerow({k: row.get(k, "") for k in old_cols})
    assert "course_progress_m" not in hs.get("anna", rid, include_samples=True)["samples"][0]
    assert frames(hs.export_fit("anna", rid).read_bytes())["session"][0]["sub_sport"] == "treadmill"


async def test_engine_records_progress_and_fit_follows(tmp_path):
    r = ERig(tmp_path)
    try:
        wk = workout(seg("A", dur=3, v0=4.0), seg("B", dist=6, v0=6.0), seg("C", dur=3, v0=4.0))
        r.engine.load(wk, USER)
        assert r.engine._course_progress_m() is None                 # ohne Kurs keine Lage
        course = generate_workout_course(wk, USER)
        r.engine.set_course3d(course, {"kind": "workout_generated", "id": course["id"], "loop_km": None})
        await r.rig.tm.connect()
        assert (await r.engine.prepare()).ready
        await r.engine.start()
        await r.until(*DONE, timeout=20)
        assert r.engine.state == S.finished
        sm = r.history_summary()
        assert sm["course3d"]["kind"] == "workout_generated" and sm["course3d"]["length_m"] == course["length_m"]
        progress = [float(x["course_progress_m"]) for x in sm["samples"] if x["course_progress_m"] != ""]
        assert progress and progress == sorted(progress)           # open: monoton
        assert progress[-1] == pytest.approx(course["length_m"], abs=0.1)
        fit = r.history.export_fit("anna", r.engine.run_id).read_bytes()
        f = frames(fit)
        g = geo_track_for_choice(sm["course3d"])
        assert f["session"][0]["sub_sport"] == "virtual_activity"
        assert haversine_m(pos(f["record"][-1]), g.position_at(course["length_m"])) < 1.0
        assert all(p["position_lat"] is not None for p in f["record"])
    finally:
        await r.close()


# ------------------------------------------------------------------ FIT
def progress_run():
    """Synthetischer Lauf mit Pause; Lage = 3 x Distanz + 100 (weicht bewusst von der Distanz ab), in der Pause konstant."""
    summary, samples = synthetic_run()
    last = 100.0
    for s in samples:
        if s["state"] == "running":
            last = 100.0 + 3.0 * float(s["distance_m"])
        s["course_progress_m"] = round(last, 1)
    return summary, samples


def test_records_follow_course_progress_not_distance_and_stand_still_in_pause():
    g = geo_track_for_choice(choice("island_fixed", 10_000.0))
    summary, samples = progress_run()
    data = build_fit(summary, samples, course3d=g)
    msgs, errors = sdk.Decoder(sdk.Stream.from_byte_array(bytearray(data))).read()
    assert errors == []
    assert msgs["session_mesgs"][0]["sub_sport"] == "virtual_activity"
    f = frames(data)
    recs = f["record"]
    assert all(r.get("position_lat") is not None for r in recs)
    d0 = next(float(x["distance_m"]) for x in samples if x["state"] == "running")      # Records zählen ab 0
    for r in recs:
        expected = g.position_at(100.0 + 3.0 * (r["distance"] + d0))
        assert haversine_m(pos(r), expected) < 1.0
    # Position der Pause: letzter Record vor und erster nach der Pause haben dieselbe Lage vor dem Sprung
    # (Lage wächst nur, wenn das Band läuft): kein Sprung größer als die Strecke dazwischen
    for a, b in zip(recs, recs[1:]):
        assert haversine_m(pos(a), pos(b)) <= 3.0 * (b["distance"] - a["distance"]) + 1.5
    s, laps = f["session"][0], f["lap"]
    assert haversine_m((s["start_position_lat"], s["start_position_long"]), g.position_at(100.0 + 3.0 * d0)) < 1.0
    assert haversine_m((s["end_position_lat"], s["end_position_long"]), pos(recs[-1])) < 1.0
    assert len(laps) == 2
    assert haversine_m((laps[0]["end_position_lat"], laps[0]["end_position_long"]),
                       (laps[1]["start_position_lat"], laps[1]["start_position_long"])) < 1.0
    # Höhe weiter aus der Steigung (Lauf B mit 2 %), nicht aus einem Kursprofil
    assert s["total_ascent"] >= 1


def test_interval_position_holds_during_stationary_progress():
    """Intervallgenau: Die Lage kann stehen, während die Distanz wächst; die Position springt nicht."""
    g = geo_track_for_choice(choice("workout_generated", 3_000.0))
    summary, samples = synthetic_run(run_a_s=30, pause_s=5, run_b_s=30)
    for s in samples:
        s["course_progress_m"] = 500.0                                # Lage fest
    f = frames(build_fit(summary, samples, course3d=g))
    assert len({pos(r) for r in f["record"]}) == 1
    assert haversine_m(pos(f["record"][0]), g.position_at(500.0)) < 0.5


def test_old_run_without_column_uses_distance():
    g = geo_track_for_choice(choice("track_400", 400.0))
    summary, samples = synthetic_run()                                # keine Spalte
    f = frames(build_fit(summary, samples, course3d=g))
    for r in f["record"]:
        assert haversine_m(pos(r), g.position_at(r["distance"])) < 1.0
    assert f["session"][0]["sub_sport"] == "virtual_activity"


def test_course3d_wins_over_virtual_course_in_build_fit():
    g = geo_track_for_choice(choice("track_400", 400.0))
    summary, samples = synthetic_run()
    f = frames(build_fit(summary, samples, course=load_course("klaus_island"), course3d=g))
    assert haversine_m(pos(f["record"][5]), g.position_at(f["record"][5]["distance"])) < 1.0
    assert haversine_m(pos(f["record"][5]), anchor()) < 300            # nicht 10-km-Ring


def test_history_export_priority_note_and_track(tmp_path):
    hs = HistoryStore(tmp_path)
    summary, samples = progress_run()
    summary["virtual_course"] = {"course": "klaus_island", "start_offset_m": 500.0}
    summary["course3d"] = {"kind": "island_fixed", "id": "klaus_island", "loop_km": None, "length_m": 10_000.0,
                           "closed": True, "seed": 42, "name": "Klaus Island"}
    rid = hs.save("anna", "t", START, summary, samples)
    f = frames(hs.export_fit("anna", rid).read_bytes())
    g = geo_track_for_choice(summary["course3d"])
    r = f["record"][10]
    d0 = next(float(x["distance_m"]) for x in samples if x["state"] == "running")
    assert haversine_m(pos(r), g.position_at(100.0 + 3.0 * (r["distance"] + d0))) < 1.0
    info = hs.get("anna", rid)["fit"]
    assert info["state"] == "ok" and "Vorrang" in info["message"]
    tr = hs.track("anna", rid)
    assert tr["kind"] == "course3d" and tr["coords"] == "local" and tr["course"] == "klaus_island"
    assert len(tr["outline"]) >= 3 and 2 < len(tr["points"]) <= 601
    x, y = g.local_at(100.0 + 3.0 * d0)
    assert tr["points"][0] == pytest.approx([x, y], abs=0.1)
    # nur virtueller Kurs: wie bisher (GPS-Koordinaten)
    summary2, samples2 = progress_run()
    summary2["virtual_course"] = {"course": "klaus_island", "start_offset_m": 500.0}
    rid2 = hs.save("anna", "t2", START, summary2, samples2)
    assert "kind" not in hs.track("anna", rid2) and hs.get("anna", rid2).get("fit") is None
    assert hs.export_fit("anna", rid2) and hs.get("anna", rid2)["fit"]["message"] == ""


def test_old_course3d_summary_without_geometry_keys(tmp_path):
    hs = HistoryStore(tmp_path)
    summary, samples = synthetic_run()
    summary["course3d"] = {"kind": "workout_generated", "id": "workout_test", "loop_km": None}   # H7-Stand
    rid = hs.save("anna", "t", START, summary, samples)
    f = frames(hs.export_fit("anna", rid).read_bytes())
    assert f["session"][0]["sub_sport"] == "virtual_activity" and f["record"][0]["position_lat"] is not None
    assert hs.track("anna", rid)["points"]
