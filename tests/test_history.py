# SPDX-License-Identifier: EUPL-1.2
from datetime import datetime, timezone

import pytest

from myrun_training.engine.recorder import Recorder
from myrun_training.history import HistoryError, HistoryStore


def _summary():
    return {"workout": {"id": "w", "name": "W"}, "outcome": "finished", "reason": "ok", "start": "2026-01-01T10:00:00+00:00",
            "totals": {"elapsed_s": 60.0, "distance_m": 200.0}}


def test_save_list_get_delete(tmp_path):
    hs = HistoryStore(tmp_path)
    start = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    samples = [{"elapsed_s": 1.0, "wallclock": "x", "state": "running", "speed_meas_kmh": 5.0}]
    rid = hs.save("anna", "w", start, _summary(), samples)
    assert rid == "20260101_100000_w"
    rid2 = hs.save("anna", "w", start, _summary(), samples)
    assert rid2 == "20260101_100000_w_2"
    rid3 = hs.save("anna", "w", datetime(2026, 2, 1, tzinfo=timezone.utc), _summary(), [])
    assert [r["run_id"] for r in hs.list("anna")] == [rid3, rid2, rid]          # neueste zuerst
    got = hs.get("anna", rid, include_samples=True)
    assert got["run_id"] == rid and got["samples"][0]["speed_meas_kmh"] == "5.0"
    assert not list((tmp_path / "history" / "anna").glob(".*.tmp"))               # atomar, nichts übrig
    hs.delete("anna", rid)
    with pytest.raises(HistoryError):
        hs.get("anna", rid)
    assert hs.list("nobody") == []


def test_invalid_ids_rejected(tmp_path):
    hs = HistoryStore(tmp_path)
    for bad in ("../x", "a/b", "..", "20260101_100000_w/../../x"):
        with pytest.raises(HistoryError):
            hs.get("anna", bad)
    with pytest.raises(HistoryError):
        hs.list("../etc")


def test_recorder_laps_and_samples():
    r = Recorder()
    r.begin_lap(1, "a", 0.0, 0.0)
    r.accumulate(10, 6.0)
    r.accumulate(10, 8.0)
    lap = r.end_lap("fertig", 20.0, 40.0)
    assert lap.avg_speed_kmh == 7.0 and lap.duration_s == 20.0 and lap.distance_m == 40.0
    assert r.maybe_sample(0.0, elapsed_s=0) and not r.maybe_sample(0.5, elapsed_s=0) and r.maybe_sample(1.0, elapsed_s=1)
    assert len(r.samples) == 2 and r.samples[0]["hr_bpm"] is None
