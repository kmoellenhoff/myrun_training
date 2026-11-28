# SPDX-License-Identifier: EUPL-1.2
"""Synthetische Aufzeichnung (Pause, Herzfrequenz, Steigung) für die FIT-/Garmin-Tests."""

from datetime import datetime, timedelta, timezone

START = datetime(2026, 11, 28, 10, 0, 0, tzinfo=timezone.utc)


def synthetic_run(user_id="anna", run_a_s=60, pause_s=20, run_b_s=60, with_hr=True):
    """(summary, samples): Lauf A mit 2,5 km/h, Pause, Lauf B mit 3,0 km/h und 2 % Steigung, Schlusssample."""
    samples, st = [], {"el": 0.0, "dist": 0.0, "wc": START}

    def add(state, speed, hr, incline, step):
        st["wc"] += timedelta(seconds=1)
        if state == "running":
            st["el"] += 1
            st["dist"] += speed / 3.6
        samples.append({"elapsed_s": round(st["el"], 1), "wallclock": st["wc"].isoformat(timespec="seconds"),
                        "state": state, "step_index": step, "speed_set_kmh": speed, "speed_meas_kmh": speed,
                        "incline_set_pct": incline, "incline_meas_pct": incline,
                        "distance_m": round(st["dist"], 1), "hr_bpm": hr, "connected": True})

    samples.append({"elapsed_s": 0.0, "wallclock": START.isoformat(timespec="seconds"), "state": "starting",
                    "step_index": 1, "speed_meas_kmh": 0.0, "distance_m": 0.0, "connected": True})
    for i in range(run_a_s):
        add("running", 2.5, (100 + i // 3) if with_hr else None, 0.0, 1)
    for _ in range(pause_s):
        add("paused", 0.0, None, 0.0, 1)
    for _ in range(run_b_s):
        add("running", 3.0, 130 if with_hr else None, 2.0, 2)
    add("finishing", 0.0, 131 if with_hr else None, 0.0, 2)
    d_a = run_a_s * 2.5 / 3.6
    d_b = run_b_s * 3.0 / 3.6
    summary = {
        "format": "myrun_training.run", "version": 1, "user_id": user_id, "start": START.isoformat(),
        "end": st["wc"].isoformat(), "time_scale": 1.0, "outcome": "finished", "reason": "Workout beendet",
        "workout": {"id": "test", "name": "Test"},
        "steps": [{"index": 1, "duration_s": run_a_s, "distance_m": None},
                  {"index": 2, "duration_s": run_b_s, "distance_m": None}],
        "totals": {"elapsed_s": run_a_s + run_b_s, "distance_m": round(d_a + d_b, 1),
                   "avg_hr_bpm": 115.0 if with_hr else None, "max_hr_bpm": 131 if with_hr else None},
        "laps": [{"index": 1, "label": "A", "start_elapsed_s": 0.0, "end_elapsed_s": float(run_a_s),
                  "duration_s": float(run_a_s), "distance_m": round(d_a, 1), "avg_speed_kmh": 2.5,
                  "avg_hr_bpm": 110.0 if with_hr else None, "max_hr_bpm": 119.0 if with_hr else None,
                  "result": "fertig"},
                 {"index": 2, "label": "B", "start_elapsed_s": float(run_a_s),
                  "end_elapsed_s": float(run_a_s + run_b_s), "duration_s": float(run_b_s),
                  "distance_m": round(d_b, 1), "avg_speed_kmh": 3.0,
                  "avg_hr_bpm": 130.0 if with_hr else None, "max_hr_bpm": 131.0 if with_hr else None,
                  "result": "fertig"}],
    }
    return summary, samples
