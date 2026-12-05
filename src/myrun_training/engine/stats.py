# SPDX-License-Identifier: EUPL-1.2
"""Inkrementelle Live-Durchschnittswerte für TrainingEngine und BikeTrainingEngine.

Berechnet Gesamt-Durchschnitte, Segment-Durchschnitte (Workout) sowie den rollierenden
Durchschnitt über die letzten 1000 m (freies Training / Strecke ablaufen) in O(1) amortisiert.
Pausen und Stillstand zählen nicht in die Durchschnitte; ohne HF-Gurt bleiben HF-Werte None.
"""

from __future__ import annotations

from collections import deque
import math

ROLLING_WINDOW_M = 1000.0
MIN_PACE_SPEED_KMH = 0.3
MIN_MOVING_SPEED_KMH = 0.3
MAX_WINDOW_SLICES = 10000


def _valid_hr(hr_bpm: float | int | None) -> float | None:
    if hr_bpm is None or isinstance(hr_bpm, bool):
        return None
    v = float(hr_bpm)
    return v if math.isfinite(v) and v > 0.0 else None


def _valid_power(power_w: float | int | None) -> float | None:
    if power_w is None or isinstance(power_w, bool):
        return None
    v = float(power_w)
    return v if math.isfinite(v) and v >= 0.0 else None


class _Bucket:
    """Inkrementeller Summenspeicher für Zeit, Distanz, HF und (beim Rad) Leistung."""

    __slots__ = ("dt", "dd", "hr_sum", "hr_time", "power_sum", "power_time")

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.dt = 0.0
        self.dd = 0.0
        self.hr_sum = 0.0
        self.hr_time = 0.0
        self.power_sum = 0.0
        self.power_time = 0.0

    def add(self, dt: float, dd: float, hr: float | None, power: float | None) -> None:
        self.dt += dt
        self.dd += dd
        if hr is not None:
            self.hr_sum += hr * dt
            self.hr_time += dt
        if power is not None:
            self.power_sum += power * dt
            self.power_time += dt

    def summary(self, *, sport: str, include_distance: bool = False) -> dict:
        avg_speed_kmh: float | None = None
        avg_pace_s_per_km: float | None = None
        if self.dt > 0.0 and self.dd > 0.0:
            speed = self.dd / self.dt * 3.6
            avg_speed_kmh = round(speed, 2)
            if sport != "bike" and speed > MIN_PACE_SPEED_KMH:
                avg_pace_s_per_km = round(self.dt / self.dd * 1000.0, 1)
        avg_hr_bpm = round(self.hr_sum / self.hr_time, 1) if self.hr_time > 0.0 else None
        out: dict[str, float | None] = {
            "avg_speed_kmh": avg_speed_kmh,
            "avg_hr_bpm": avg_hr_bpm,
        }
        if sport == "bike":
            out["avg_power_w"] = round(self.power_sum / self.power_time, 1) if self.power_time > 0.0 else None
        else:
            out["avg_pace_s_per_km"] = avg_pace_s_per_km
        if include_distance:
            out["distance_m"] = round(self.dd, 1)
        return out


class LiveStats:
    """Inkrementelle Live-Statistik (gesamt, aktuelles Segment, letzter km rollierend)."""

    def __init__(self, *, sport: str = "run", window_m: float = ROLLING_WINDOW_M) -> None:
        self.sport = sport
        self.window_m = float(window_m)
        self._total = _Bucket()
        self._segment = _Bucket()
        self._win = _Bucket()
        # Jeder Eintrag: [dt, dd, hr_sum, hr_time, power_sum, power_time]
        self._slices: deque[list[float]] = deque()

    def reset_segment(self) -> None:
        self._segment.reset()

    def add(self, dt: float, dd: float, *, speed_kmh: float = 0.0,
            hr_bpm: float | int | None = None, power_w: float | int | None = None,
            in_segment: bool = True) -> None:
        """Verrechnet einen laufenden Zeitschritt. Stillstand (kein Weg, Tempo ~ 0) zählt nicht."""
        if not math.isfinite(dt) or dt <= 0.0:
            return
        dd = max(0.0, float(dd)) if math.isfinite(dd) else 0.0
        speed = float(speed_kmh) if math.isfinite(speed_kmh) else 0.0
        if dd <= 0.0 and speed <= MIN_MOVING_SPEED_KMH:
            return
        hr = _valid_hr(hr_bpm)
        pwr = _valid_power(power_w) if self.sport == "bike" else None

        self._total.add(dt, dd, hr, pwr)
        if in_segment:
            self._segment.add(dt, dd, hr, pwr)

        hr_s = (hr * dt) if hr is not None else 0.0
        hr_t = dt if hr is not None else 0.0
        pw_s = (pwr * dt) if pwr is not None else 0.0
        pw_t = dt if pwr is not None else 0.0

        # Zeitschritte ohne Distanzzuwachs (z. B. kurz vor dem nächsten Geräte-Distanz-Tick)
        # werden an das jüngste Fenster-Segment angehängt, um die Queue kompakt zu halten.
        if dd == 0.0 and self._slices:
            tail = self._slices[-1]
            tail[0] += dt
            tail[2] += hr_s
            tail[3] += hr_t
            tail[4] += pw_s
            tail[5] += pw_t
        else:
            self._slices.append([dt, dd, hr_s, hr_t, pw_s, pw_t])
        self._win.add(dt, dd, hr, pwr)
        self._trim_window()

    def _trim_window(self) -> None:
        """Schneidet das rollierende Fenster exakt auf `window_m` (Standard 1000 m) zu."""
        while self._win.dd > self.window_m and self._slices:
            head = self._slices[0]
            excess = self._win.dd - self.window_m
            if head[1] <= excess:
                self._slices.popleft()
                self._sub_win(head[0], head[1], head[2], head[3], head[4], head[5])
            else:
                frac = excess / head[1]
                keep = 1.0 - frac
                self._sub_win(head[0] * frac, excess, head[2] * frac, head[3] * frac,
                              head[4] * frac, head[5] * frac)
                head[0] *= keep
                head[1] = max(0.0, head[1] - excess)
                head[2] *= keep
                head[3] *= keep
                head[4] *= keep
                head[5] *= keep
                break
        if not self._slices:
            self._win.reset()
        elif len(self._slices) > MAX_WINDOW_SLICES:
            first = self._slices.popleft()
            nxt = self._slices[0]
            for i in range(6):
                nxt[i] += first[i]

    def _sub_win(self, dt: float, dd: float, hr_s: float, hr_t: float, pw_s: float, pw_t: float) -> None:
        self._win.dt = max(0.0, self._win.dt - dt)
        self._win.dd = max(0.0, self._win.dd - dd)
        self._win.hr_sum = max(0.0, self._win.hr_sum - hr_s)
        self._win.hr_time = max(0.0, self._win.hr_time - hr_t)
        self._win.power_sum = max(0.0, self._win.power_sum - pw_s)
        self._win.power_time = max(0.0, self._win.power_time - pw_t)

    def snapshot(self, *, window: str) -> dict:
        """Liefert das Snapshot-Objekt `{window, total, current}` für HUD und Live-Seite."""
        win_mode = "segment" if window == "segment" else "km"
        cur_bucket = self._segment if win_mode == "segment" else self._win
        return {
            "window": win_mode,
            "total": self._total.summary(sport=self.sport),
            "current": cur_bucket.summary(sport=self.sport, include_distance=True),
        }
