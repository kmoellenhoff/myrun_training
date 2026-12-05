# SPDX-License-Identifier: EUPL-1.2
"""Recorder: Samples (1 Hz), Runden je Schritt und Ereignisliste eines Trainings.

Der Recorder hält alles im Speicher; die Ablage auf der Platte übernimmt history.py."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from ..elevation import LiveAscent

# Zustände mit laufendem Band und laufender Trainingszeit (wie RECORD_STATES im FIT-Export): zählen für Höhenmeter.
ACTIVE_SAMPLE_STATES = ("running", "listen_only")
SAMPLE_COLUMNS = ("elapsed_s", "wallclock", "state", "step_index", "speed_set_kmh", "speed_meas_kmh",
                  "incline_set_pct", "incline_meas_pct", "distance_m", "hr_bpm", "connected",
                  "course_progress_m", "course_edge_id")   # nur mit gewähltem 3D-Kurs (H10) bzw. Wegenetz (H11); ältere Läufe ohne

BIKE_SAMPLE_COLUMNS = SAMPLE_COLUMNS + ("power_w", "cadence_rpm")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Lap:
    """Runde = ein aufgelöster Workout-Schritt."""
    index: int
    label: str
    start_elapsed_s: float
    start_distance_m: float
    end_elapsed_s: float | None = None
    duration_s: float | None = None
    distance_m: float | None = None
    avg_speed_kmh: float | None = None
    avg_hr_bpm: float | None = None
    max_hr_bpm: float | None = None
    result: str | None = None           # fertig / übersprungen / abgebrochen

    def to_dict(self) -> dict:
        return asdict(self)


class Recorder:
    def __init__(self, sample_interval_s: float = 1.0, *, sport: str = "run"):
        self.sport = sport
        self.sample_interval_s = sample_interval_s
        self.samples: list[dict] = []
        self.live_ascent = LiveAscent()
        self.laps: list[Lap] = []
        self.events: list[dict] = []
        self._next_sample_t = 0.0
        self._lap: Lap | None = None
        self._lap_speed_s = 0.0         # Integral Ist-Tempo * Zeit (km/h * s)
        self._lap_time_s = 0.0
        self._lap_hr_s = 0.0            # Integral HF * Zeit (bpm * s), nur Zeiten mit gültigem Wert
        self._lap_hr_time_s = 0.0
        self._lap_hr_max: float | None = None

    # ------------------------------------------------------------------ Samples
    def maybe_sample(self, engine_t: float, **values) -> bool:
        """Legt ein Sample an, wenn seit dem letzten mindestens `sample_interval_s` Trainingsablaufzeit
        (Engine-Zeit, läuft auch in Pausen weiter) vergangen sind."""
        if engine_t + 1e-9 < self._next_sample_t:
            return False
        self._next_sample_t = engine_t + self.sample_interval_s
        self.add_sample(**values)
        return True

    def add_sample(self, **values) -> None:
        row = {c: values.get(c) for c in (BIKE_SAMPLE_COLUMNS if self.sport == "bike" else SAMPLE_COLUMNS)}
        row["wallclock"] = row["wallclock"] or utc_now_iso()
        self.samples.append(row)
        if row["state"] in ACTIVE_SAMPLE_STATES:
            grade = row["incline_meas_pct"] if row["incline_meas_pct"] is not None else row["incline_set_pct"]
            self.live_ascent.add(row["distance_m"], grade, row["elapsed_s"] or 0.0)

    # ------------------------------------------------------------------ Runden
    def begin_lap(self, index: int, label: str, elapsed_s: float, distance_m: float) -> None:
        self._lap = Lap(index=index, label=label, start_elapsed_s=round(elapsed_s, 2),
                        start_distance_m=round(distance_m, 1))
        self._lap_speed_s = self._lap_time_s = 0.0
        self._lap_hr_s = self._lap_hr_time_s = 0.0
        self._lap_hr_max = None

    def accumulate(self, dt_s: float, speed_kmh: float | None, hr_bpm: float | None = None) -> None:
        if self._lap is not None and dt_s > 0:
            self._lap_speed_s += (speed_kmh or 0.0) * dt_s
            self._lap_time_s += dt_s
            if hr_bpm is not None:
                self._lap_hr_s += hr_bpm * dt_s
                self._lap_hr_time_s += dt_s
                self._lap_hr_max = hr_bpm if self._lap_hr_max is None else max(self._lap_hr_max, hr_bpm)

    def end_lap(self, result: str, elapsed_s: float, distance_m: float) -> Lap | None:
        lap, self._lap = self._lap, None
        if lap is None:
            return None
        lap.end_elapsed_s = round(elapsed_s, 2)
        lap.duration_s = round(elapsed_s - lap.start_elapsed_s, 2)
        lap.distance_m = round(max(0.0, distance_m - lap.start_distance_m), 1)
        lap.avg_speed_kmh = round(self._lap_speed_s / self._lap_time_s, 2) if self._lap_time_s > 0 else None
        if self._lap_hr_time_s > 0:
            lap.avg_hr_bpm = round(self._lap_hr_s / self._lap_hr_time_s, 1)
            lap.max_hr_bpm = round(self._lap_hr_max, 1) if self._lap_hr_max is not None else None
        lap.result = result
        self.laps.append(lap)
        return lap

    @property
    def open_lap(self) -> Lap | None:
        return self._lap

    # ------------------------------------------------------------------ Ereignisse
    def event(self, kind: str, message: str, elapsed_s: float) -> None:
        self.events.append({"wallclock": utc_now_iso(), "elapsed_s": round(elapsed_s, 1),
                            "kind": kind, "message": message})
