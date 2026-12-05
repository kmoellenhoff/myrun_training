# SPDX-License-Identifier: EUPL-1.2
"""FIT-Export: synthetische Aufzeichnung -> beide Decoder (garmin-fit-sdk, fitdecode) -> Werte prüfen."""

import pytest
from fitdata import START, synthetic_run

from myrun_training.fit.export import FitExportError, SERIAL_MAX, SERIAL_MIN, build_fit, derive_serial
from myrun_training.history import HistoryError, HistoryStore

fitdecode = pytest.importorskip("fitdecode")
sdk = pytest.importorskip("garmin_fit_sdk")


def frames(path_or_bytes):
    import io
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else path_or_bytes
    out: dict[str, list] = {}
    with fitdecode.FitReader(src) as r:
        for f in r:
            if f.frame_type == fitdecode.FIT_FRAME_DATA:
                out.setdefault(f.name, []).append({x.name: x.value for x in f.fields})
    return out


def test_valid_for_garmin_sdk_and_fitdecode():
    summary, samples = synthetic_run()
    data = build_fit(summary, samples, serial_number=1234567890, software_version="0.1.0")
    # garmin-fit-sdk: Kopf, CRC, Struktur und Dekodierung ohne Fehler
    dec = sdk.Decoder(sdk.Stream.from_byte_array(bytearray(data)))
    assert dec.is_fit() and dec.check_integrity()
    messages, errors = sdk.Decoder(sdk.Stream.from_byte_array(bytearray(data))).read()
    assert errors == []
    assert len(messages["record_mesgs"]) == 120 and len(messages["lap_mesgs"]) == 2
    assert messages["session_mesgs"][0]["sport"] == "running"
    assert messages["session_mesgs"][0]["sub_sport"] == "treadmill"
    # fitdecode: Werte zurücklesen
    f = frames(data)
    assert len(f["record"]) == 120                     # 60 + 60 mit laufendem Band, keine Records in der Pause
    fid = f["file_id"][0]
    assert fid["type"] == "activity" and fid["manufacturer"] == "development" and fid["serial_number"] == 1234567890
    assert fid["product"] == 0
    sess = f["session"][0]
    assert sess["sport"] == "running" and sess["sub_sport"] == "treadmill"
    assert sess["total_timer_time"] == pytest.approx(120, abs=1)
    assert sess["total_elapsed_time"] == pytest.approx(140, abs=2)           # inklusive 20 s Pause
    assert sess["total_distance"] == pytest.approx(summary["totals"]["distance_m"], abs=2)
    assert sess["avg_heart_rate"] == 115 and sess["max_heart_rate"] >= 130
    assert sess["start_time"] == START and sess["num_laps"] == 2
    assert [lap["lap_trigger"] for lap in f["lap"]] == ["time", "session_end"]
    assert f["lap"][0]["total_timer_time"] == 60 and f["lap"][1]["total_distance"] == pytest.approx(50, abs=1)
    act = f["activity"][0]
    assert act["num_sessions"] == 1 and act["local_timestamp"] is not None
    # Timer: zwei Abschnitte (Pause dazwischen)
    ev = [(e["event_type"], e["timestamp"]) for e in f["event"] if e["event"] == "timer"]
    assert [e[0] for e in ev] == ["start", "stop_all", "start", "stop_all"]
    gap = (ev[2][1] - ev[1][1]).total_seconds()
    assert gap == pytest.approx(20, abs=2)
    # Records: streng aufsteigende Zeit, Distanz monoton, HF, Geschwindigkeit in m/s, Steigung
    recs = f["record"]
    ts = [r["timestamp"] for r in recs]
    assert all(b > a for a, b in zip(ts, ts[1:]))
    dist = [r["distance"] for r in recs]
    assert all(b >= a for a, b in zip(dist, dist[1:]))
    assert recs[0]["heart_rate"] == 100 and recs[-1]["heart_rate"] == 130
    assert recs[10]["enhanced_speed"] == pytest.approx(2.5 / 3.6, abs=0.01)
    assert recs[-1]["enhanced_speed"] == pytest.approx(3.0 / 3.6, abs=0.01)
    assert recs[-1]["grade"] == 2.0 and recs[0]["grade"] == 0.0


def test_without_heart_rate_and_default_serial():
    summary, samples = synthetic_run(with_hr=False)
    data = build_fit(summary, samples)
    f = frames(data)
    assert "heart_rate" not in f["record"][5] or f["record"][5]["heart_rate"] is None
    assert "avg_heart_rate" not in f["session"][0] or f["session"][0]["avg_heart_rate"] is None
    s = f["file_id"][0]["serial_number"]
    assert SERIAL_MIN <= s <= SERIAL_MAX and s == derive_serial("anna")
    assert derive_serial("anna") != derive_serial("ben")


def test_without_laps_gets_single_lap_and_skipped_lap_is_manual():
    summary, samples = synthetic_run()
    summary["laps"] = []
    f = frames(build_fit(summary, samples))
    assert len(f["lap"]) == 1 and f["lap"][0]["lap_trigger"] == "session_end"
    summary, samples = synthetic_run()
    summary["laps"][0]["result"] = "übersprungen"
    assert frames(build_fit(summary, samples))["lap"][0]["lap_trigger"] == "manual"
    summary, samples = synthetic_run()
    summary["steps"][0] = {"index": 1, "duration_s": None, "distance_m": 100.0}
    assert frames(build_fit(summary, samples))["lap"][0]["lap_trigger"] == "distance"


def test_time_scale_scales_only_the_pause():
    """Im Zeitraffer gilt für laufende Abschnitte die Trainingszeit, für Pausen die Wanduhr mal Zeitraffer."""
    summary, samples = synthetic_run()
    summary["time_scale"] = 30.0
    f = frames(build_fit(summary, samples))
    assert f["session"][0]["total_timer_time"] == pytest.approx(120, abs=1)
    ev = [e["timestamp"] for e in f["event"] if e["event"] == "timer"]
    assert (ev[2] - ev[1]).total_seconds() == pytest.approx(20 * 30, abs=40)


def _listen_only_run(listen_s=20):
    """running 60 s -> listen_only (Trainingszeit läuft weiter) -> running 60 s; Runde 2 reicht über den Übergang."""
    summary, samples = synthetic_run(pause_s=0)
    for row in samples[61:61 + listen_s]:       # ersten listen_s Samples des zweiten Abschnitts: nur beobachten
        row["state"] = "listen_only"
    summary["laps"][1]["start_elapsed_s"] = 30.0     # Runde 1 bis 30 s, Runde 2 danach (über den Übergang hinweg)
    summary["laps"][0]["end_elapsed_s"] = 30.0
    return summary, samples


def test_listen_only_counts_like_running_no_gap_and_ordered_timer():
    summary, samples = _listen_only_run()
    f = frames(build_fit(summary, samples))
    recs = [r["timestamp"] for r in f["record"]]
    assert len(recs) >= 119 and all((b - a).total_seconds() <= 1.5 for a, b in zip(recs, recs[1:]))   # keine Lücke
    timer = [e for e in f["event"] if e["event"] == "timer"]
    assert [e["event_type"] for e in timer] == ["start", "stop_all"]       # Timer läuft durch
    assert f["session"][0]["total_timer_time"] == pytest.approx(120, abs=2)
    for lap in f["lap"]:
        assert lap["total_elapsed_time"] >= lap["total_timer_time"] - 1e-6 and lap["total_elapsed_time"] > 0


def test_pause_timer_events_ordered_stop_before_start():
    summary, samples = synthetic_run()
    ev = [(e["timestamp"], e["event_type"]) for e in frames(build_fit(summary, samples))["event"] if e["event"] == "timer"]
    assert [t for _, t in ev] == ["start", "stop_all", "start", "stop_all"]
    assert all(a[0] <= b[0] for a, b in zip(ev, ev[1:]))


def test_adjacent_segments_never_start_before_stop():
    """Gleicher Zeitstempel von STOP_ALL und folgendem START: Abschnitte werden zusammengelegt (Timer läuft durch)."""
    summary, samples = synthetic_run(pause_s=1)
    for row in samples:
        if row["state"] == "paused":
            row["elapsed_s"] = 60.0 + 1.0       # Trainingszeit läuft im „Pausen“-Sample weiter, Wanduhr nur 1 s
    f = frames(build_fit(summary, samples))
    timer = [e for e in f["event"] if e["event"] == "timer"]
    types = [e["event_type"] for e in timer]
    assert types[0] == "start" and types[-1] == "stop_all"
    for a, b in zip(timer, timer[1:]):
        assert not (a["event_type"] == "start" and b["event_type"] == "stop_all" and a is not timer[0] and a["timestamp"] == b["timestamp"])


def test_no_running_samples_raises():
    summary, samples = synthetic_run()
    for s in samples:
        s["state"] = "paused"
    with pytest.raises(FitExportError):
        build_fit(summary, samples)


def test_history_export_writes_file_and_status(tmp_path):
    hs = HistoryStore(tmp_path)
    summary, samples = synthetic_run()
    rid = hs.save("anna", "test", START, summary, samples)
    path = hs.export_fit("anna", rid, serial_number=1_500_000_000, software_version="0.1.0")
    assert path.name == "activity.fit" and path.stat().st_size > 500
    assert not list(path.parent.glob(".*.tmp"))
    s = hs.get("anna", rid)
    assert s["fit"]["state"] == "ok" and s["fit"]["bytes"] == path.stat().st_size
    assert hs.files("anna", rid) == {"fit": True, "garmin_fit": False, "overview_png": False, "charts_png": False}
    assert frames(path.read_bytes())["file_id"][0]["serial_number"] == 1_500_000_000
    assert hs.list("anna")[0]["fit"] == "ok"
    with pytest.raises(HistoryError):
        hs.fit_path("anna", rid, garmin=True)
    with pytest.raises(HistoryError):
        hs.export_fit("anna", "20200101_000000_x")


def test_history_export_failure_is_recorded_and_run_stays(tmp_path):
    hs = HistoryStore(tmp_path)
    summary, samples = synthetic_run()
    for s in samples:
        s["state"] = "paused"
    rid = hs.save("anna", "test", START, summary, samples)
    with pytest.raises(FitExportError):
        hs.export_fit("anna", rid)
    s = hs.get("anna", rid)
    assert s["fit"]["state"] == "failed" and "Keine Messwerte" in s["fit"]["message"]
    assert hs.get("anna", rid, include_samples=True)["samples"]       # Lauf bleibt gespeichert
    assert not (hs.dir / "anna" / rid / "activity.fit").exists()


def climb_run(grade=5.0, secs=1000, kmh=3.6, grade2=None):
    """1000 s mit 3,6 km/h = 1000 m, erste Hälfte `grade`, zweite `grade2` (sonst gleich)."""
    from datetime import timedelta
    samples = []
    for i in range(secs + 1):
        g = grade if (grade2 is None or i < secs // 2) else grade2
        samples.append({"elapsed_s": float(i), "wallclock": (START + timedelta(seconds=i)).isoformat(timespec="seconds"),
                        "state": "running" if i < secs else "finishing", "step_index": 1, "speed_set_kmh": kmh,
                        "speed_meas_kmh": kmh, "incline_set_pct": g, "incline_meas_pct": g,
                        "distance_m": round(i * kmh / 3.6, 1), "hr_bpm": None, "connected": True})
    summary = {"start": START.isoformat(), "time_scale": 1.0, "user_id": "anna",
               "steps": [{"index": 1, "duration_s": secs}],
               "totals": {"elapsed_s": secs, "distance_m": secs * kmh / 3.6},
               "laps": [{"index": 1, "label": "A", "start_elapsed_s": 0.0, "end_elapsed_s": float(secs // 2),
                         "duration_s": secs / 2, "result": "fertig"},
                        {"index": 2, "label": "B", "start_elapsed_s": float(secs // 2), "end_elapsed_s": float(secs),
                         "duration_s": secs / 2, "result": "fertig"}]}
    return summary, samples


def test_altitude_from_grade_and_distance_both_decoders():
    summary, samples = climb_run()                       # 1000 m bei 5 % = 50 m Anstieg
    data = build_fit(summary, samples, base_altitude_m=100.0)
    messages, errors = sdk.Decoder(sdk.Stream.from_byte_array(bytearray(data))).read()
    assert errors == []
    recs = messages["record_mesgs"]
    assert recs[0]["enhanced_altitude"] == pytest.approx(100.0, abs=0.3)
    assert recs[-1]["enhanced_altitude"] == pytest.approx(150.0, abs=0.5)
    assert recs[-1]["altitude"] == pytest.approx(150.0, abs=0.5)
    sess = messages["session_mesgs"][0]
    assert sess["total_ascent"] == 50 and sess["total_descent"] == 0
    assert sess["min_altitude"] == pytest.approx(100.0, abs=0.3) and sess["max_altitude"] == pytest.approx(150.0, abs=0.5)
    assert [lp["total_ascent"] for lp in messages["lap_mesgs"]] == [25, 25]
    f = frames(data)
    assert f["session"][0]["total_ascent"] == 50 and f["record"][-1]["grade"] == 5.0
    assert [lp["total_ascent"] for lp in f["lap"]] == [25, 25]


def test_negative_grade_gives_descent_and_base_altitude_is_configurable():
    summary, samples = climb_run(grade=5.0, grade2=-2.0)    # +25 m, dann -10 m
    f = frames(build_fit(summary, samples, base_altitude_m=250.0))
    s = f["session"][0]
    assert s["total_ascent"] == 25 and s["total_descent"] == 10
    assert f["record"][0]["enhanced_altitude"] == pytest.approx(250.0, abs=0.3)
    assert f["record"][-1]["enhanced_altitude"] == pytest.approx(265.0, abs=0.5)
    assert f["lap"][1]["total_descent"] == 10 and f["lap"][1]["total_ascent"] == 0


def test_sub_sport_option():
    summary, samples = climb_run(secs=60)
    for name in ("indoor_running", "virtual_activity", "treadmill"):
        f = frames(build_fit(summary, samples, sub_sport=name))
        assert f["session"][0]["sub_sport"] == name and f["lap"][0]["sub_sport"] == name
    with pytest.raises(FitExportError):
        build_fit(summary, samples, sub_sport="rowing")


def test_history_store_passes_fit_options_and_lists_ascent(tmp_path):
    hs = HistoryStore(tmp_path, fit_options={"base_altitude_m": 300.0, "sub_sport": "indoor_running"})
    summary, samples = climb_run(secs=100)
    summary["totals"]["ascent_m"] = 5
    rid = hs.save("anna", "test", START, summary, samples)
    path = hs.export_fit("anna", rid)
    f = frames(path.read_bytes())
    assert f["session"][0]["sub_sport"] == "indoor_running"
    assert f["record"][0]["enhanced_altitude"] == pytest.approx(300.0, abs=0.3)
    assert hs.list("anna")[0]["ascent_m"] == 5
