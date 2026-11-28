# SPDX-License-Identifier: EUPL-1.2
"""Stabilitätstest: Hält der Pi-Adapter Laufband und HF-Gurt gleichzeitig?

Das Laufband wird nur vorbereitet (`prepare()`: FTMS-Init und Lesebefehle) - es gibt KEIN START und
keinen Tempo-/Steigungsbefehl (0x07/0x02/0x03), das Band bleibt stehen. Alle `interval_s` Sekunden wird
`@STATUS#` abgefragt (Antwortzeit), parallel läuft der HF-Monitor. Protokolliert werden Verbindungsabbrüche
und Wiederverbindungen beider Geräte, Status-Antwortzeiten und Lücken der HF-Werte > 5 s."""

from __future__ import annotations

import asyncio
import csv
import json
import math
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .ble.heartrate import HeartRateMonitor, HrEvent, HrSample
from .ble.treadmill import MyRunTreadmill, TreadmillEvent

HR_GAP_S = 5.0
STATUS_P95_GOOD_S = 3.0
CSV_COLUMNS = ("t_s", "wallclock", "tm_connected", "status_ok", "status_ms", "hr_connected", "hr_bpm", "hr_age_s",
               "event")


def percentile(values: list[float], q: float) -> float | None:
    """q-Quantil (0..1) nach dem Nächster-Rang-Verfahren."""
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, max(0, math.ceil(q * len(v)) - 1))]


class StabilityTest:
    def __init__(self, tm: MyRunTreadmill, hr: HeartRateMonitor | None, *, minutes: float, interval_s: float = 2.0,
                 time_scale: float = 1.0, interrupted: Callable[[], bool] | None = None,
                 log: Callable[[str], None] | None = None):
        self.tm, self.hr = tm, hr
        self.minutes = float(minutes)
        self.interval_s = float(interval_s)
        self.time_scale = float(time_scale)
        self._interrupted = interrupted or (lambda: False)
        self._log = log or (lambda _m: None)
        self.rows: list[dict] = []
        self.events: list[dict] = []
        self.status_ms: list[float] = []
        self.status_failures = 0
        self.hr_times: list[float] = []         # Simulationssekunden seit Start, je gültigem Wert
        self.t0 = 0.0
        self._pending_event = ""

    # ------------------------------------------------------------------ Hilfen
    def _sim_t(self) -> float:
        return (time.monotonic() - self.t0) * self.time_scale

    def _record_event(self, device: str, kind: str, message: str) -> None:
        t = round(self._sim_t(), 1)
        self.events.append({"t_s": t, "device": device, "kind": kind, "message": message})
        self._pending_event = (self._pending_event + "; " if self._pending_event else "") + f"{device}:{kind}"
        self._log(f"[{t:7.1f} s] {device}: {kind} - {message}")

    def _on_tm_event(self, ev: TreadmillEvent) -> None:
        if ev.kind in ("connection_lost", "reconnected", "reconnect_failed", "status_stale", "status_ok",
                       "auto_stop", "stop_failed", "fault"):
            self._record_event("laufband", ev.kind, ev.message)

    def _on_hr_event(self, ev: HrEvent) -> None:
        self._record_event("hf", ev.kind, ev.message)

    def _on_hr_sample(self, _s: HrSample, _now: float) -> None:
        self.hr_times.append(self._sim_t())

    async def _poll(self) -> tuple[bool, float | None]:
        """Eine @STATUS#-Abfrage; (ok, Antwortzeit in ms)."""
        t = time.perf_counter()
        try:
            await self.tm._poll_status()        # dieselbe Abfrage wie die Statusschleife (Whitelist, Textkanal)
        except asyncio.CancelledError:
            raise
        except Exception:       # noqa: BLE001
            return False, None
        return True, (time.perf_counter() - t) * 1000.0

    # ------------------------------------------------------------------ Lauf
    async def run(self) -> dict:
        total_s = self.minutes * 60.0
        self.t0 = time.monotonic()
        self.tm.add_listener(self._on_tm_event)
        if self.hr is not None:
            self.hr.add_listener(self._on_hr_event)
            self.hr.add_sample_listener(self._on_hr_sample)
        try:
            while self._sim_t() < total_s and not self._interrupted():
                tick_start = time.monotonic()
                ok, ms = (await self._poll()) if self.tm.connected else (False, None)
                if ok and ms is not None:
                    self.status_ms.append(ms)
                else:
                    self.status_failures += 1
                hr = self.hr
                self.rows.append({
                    "t_s": round(self._sim_t(), 1), "wallclock": datetime.now().isoformat(timespec="seconds"),
                    "tm_connected": int(self.tm.connected), "status_ok": int(ok),
                    "status_ms": "" if ms is None else round(ms, 1),
                    "hr_connected": "" if hr is None else int(hr.connected),
                    "hr_bpm": "" if hr is None or hr.bpm is None else hr.bpm,
                    "hr_age_s": "" if hr is None or hr.age_s() is None else round(hr.age_s(), 1),
                    "event": self._pending_event})
                self._pending_event = ""
                rest = self.interval_s / self.time_scale - (time.monotonic() - tick_start)
                if rest > 0:
                    await asyncio.sleep(rest)
        finally:
            self.tm.remove_listener(self._on_tm_event)
            if self.hr is not None:
                self.hr.remove_listener(self._on_hr_event)
                self.hr.remove_sample_listener(self._on_hr_sample)
        return self.summary()

    # ------------------------------------------------------------------ Auswertung
    def hr_gaps(self, duration_s: float) -> list[dict]:
        """Lücken > HR_GAP_S zwischen gültigen HF-Werten (und vom letzten Wert bis zum Ende)."""
        gaps = []
        ts = self.hr_times
        for a, b in zip(ts, ts[1:]):
            if b - a > HR_GAP_S:
                gaps.append({"start_s": round(a, 1), "duration_s": round(b - a, 1)})
        if ts and duration_s - ts[-1] > HR_GAP_S:
            gaps.append({"start_s": round(ts[-1], 1), "duration_s": round(duration_s - ts[-1], 1)})
        return gaps

    def summary(self) -> dict:
        dur = round(self.rows[-1]["t_s"] if self.rows else 0.0, 1)
        ev = self.events

        def count(device: str, *kinds: str) -> int:
            return sum(1 for e in ev if e["device"] == device and e["kind"] in kinds)
        ms = self.status_ms
        mean_ms = sum(ms) / len(ms) if ms else None
        p95 = percentile(ms, 0.95)
        gaps = self.hr_gaps(dur) if self.hr is not None else []
        s = {
            "format": "myrun_training.stability", "version": 1,
            "duration_s": dur, "minutes_requested": self.minutes, "interval_s": self.interval_s,
            "hr_used": self.hr is not None,
            "status": {"polls": len(self.rows), "failures": self.status_failures,
                       "mean_ms": None if mean_ms is None else round(mean_ms, 1),
                       "p95_ms": None if p95 is None else round(p95, 1),
                       "max_ms": None if not ms else round(max(ms), 1)},
            "treadmill": {"disconnects": count("laufband", "connection_lost"),
                          "reconnects": count("laufband", "reconnected"),
                          "reconnect_failed": count("laufband", "reconnect_failed"),
                          "status_stale": count("laufband", "status_stale")},
            "hr": None if self.hr is None else {
                "disconnects": count("hf", "hr_lost"), "connects": count("hf", "hr_connected"),
                "values": len(self.hr_times), "gaps_over_5s": gaps,
                "longest_gap_s": max([g["duration_s"] for g in gaps], default=0.0)},
            "events": ev,
        }
        s["verdict"] = verdict(s)
        return s


def verdict(s: dict) -> list[str]:
    """Bewertung nach docs/HF.md: 0 Abbrüche gut; HF-Lücken; Status-95-%-Wert < 3 s."""
    out = []
    tm = s["treadmill"]
    n_tm = tm["disconnects"] + tm["reconnect_failed"]
    out.append(f"Laufband-Abbrüche: {tm['disconnects']} - " + ("gut" if n_tm == 0 else "PROBLEM"))
    p95 = s["status"]["p95_ms"]
    if p95 is None:
        out.append("Status-Antwortzeit: keine Messwerte - PROBLEM")
    else:
        out.append(f"Status-95-%-Wert: {p95 / 1000:.2f} s - " + ("gut" if p95 < STATUS_P95_GOOD_S * 1000 else "PROBLEM (>= 3 s)"))
    if s["status"]["failures"]:
        out.append(f"Fehlgeschlagene Status-Abfragen: {s['status']['failures']} - beobachten")
    hr = s["hr"]
    if hr is None:
        out.append("HF-Gurt: nicht getestet (keine Adresse angegeben)")
    else:
        out.append(f"HF-Abbrüche: {hr['disconnects']} - " + ("gut" if hr["disconnects"] == 0 else "PROBLEM"))
        g = len(hr["gaps_over_5s"])
        out.append(f"HF-Lücken > 5 s: {g}" + (f" (längste {hr['longest_gap_s']:.0f} s)" if g else "") +
                   (" - gut" if g == 0 else " - PROBLEM"))
        if hr["values"] == 0:
            out.append("HF: kein einziger Wert empfangen - PROBLEM (Gurt getragen/befeuchtet?)")
    return out


def summary_text(s: dict) -> str:
    st, tm = s["status"], s["treadmill"]
    lines = [f"Stabilitätstest: {s['duration_s'] / 60:.1f} min ({s['duration_s']:.0f} s), Abfrage alle {s['interval_s']:g} s",
             f"Status-Abfragen: {st['polls']}, fehlgeschlagen {st['failures']}; Antwortzeit Mittel "
             f"{_ms(st['mean_ms'])}, 95-%-Wert {_ms(st['p95_ms'])}, Maximum {_ms(st['max_ms'])}",
             f"Laufband: {tm['disconnects']} Abbruch/Abbrüche, {tm['reconnects']} Wiederverbindung(en), "
             f"{tm['status_stale']}x Status veraltet"]
    if s["hr"] is not None:
        h = s["hr"]
        lines.append(f"HF-Gurt: {h['values']} Werte, {h['disconnects']} Abbruch/Abbrüche, "
                     f"{len(h['gaps_over_5s'])} Lücke(n) > 5 s")
    lines.append("Bewertung:")
    lines += [f"  - {v}" for v in s["verdict"]]
    return "\n".join(lines)


def _ms(v) -> str:
    return "–" if v is None else f"{v:.0f} ms"


def write_results(s: dict, rows: list[dict], out_dir: Path, stamp: str | None = None) -> tuple[Path, Path, Path]:
    """Schreibt CSV, JSON und Textzusammenfassung; liefert die drei Pfade."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    base = out_dir / f"stability_{stamp}"
    csv_p, json_p, txt_p = (base.with_suffix(x) for x in (".csv", ".json", ".txt"))
    with open(csv_p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    json_p.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    txt_p.write_text(summary_text(s) + "\n", encoding="utf-8")
    return csv_p, json_p, txt_p
