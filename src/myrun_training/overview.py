# SPDX-License-Identifier: EUPL-1.2
"""Trainingsübersicht als Datenstruktur: eine Quelle für das Übersichtsbild (Pillow) und die HTML-Übersicht.

`build_overview(summary, samples, user_name, hr_max)` liefert ein JSON-taugliches Dict mit fertig formatierten Texten
(deutsches Dezimalkomma), Rundentabelle, HF-Zonen-Anteilen und ausgedünnten Zeitreihen. Keine persönlichen Daten
außer dem Namen des Nutzerprofils. Dieses Modul kennt weder Pillow noch Netzwerk."""

from __future__ import annotations

import math
from datetime import datetime

from .elevation import ascent_descent, relative_altitudes
from .engine.runner import HR_ZONE_LIMITS

OUTCOME_TEXT = {"finished": "Beendet", "aborted": "Abgebrochen"}
ZONE_NAMES = ("Z1 Sehr leicht", "Z2 Leicht", "Z3 Moderat", "Z4 Hart", "Z5 Maximal")
MAX_POINTS = 240                    # Länge der Zeitreihen für Diagramme
LAP_COLUMNS = ("Schritt", "Zeit", "Strecke", "Ø Pace", "Ø HF", "Steigung")


def de(v: float | None, digits: int = 1) -> str:
    return "–" if v is None or not math.isfinite(v) else f"{v:.{digits}f}".replace(".", ",")


def fmt_dur(s: float | None) -> str:
    if s is None or not math.isfinite(s):
        return "–:––"
    s = max(0, int(round(s)))
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def fmt_pace(kmh: float | None) -> str:
    if kmh is None or not kmh > 0.3:
        return "–:––"
    s = int(round(3600 / kmh))
    return f"{s // 60}:{s % 60:02d}"


def fmt_km(m: float | None) -> str:
    return "–" if m is None or not math.isfinite(m) else de(m / 1000, 2)


def _f(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def fmt_start(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d.%m.%Y, %H:%M Uhr")
    except ValueError:
        return str(iso)


def _thin(rows: list, n: int = MAX_POINTS) -> list:
    if len(rows) <= n:
        return rows
    step = (len(rows) - 1) / (n - 1)
    return [rows[round(i * step)] for i in range(n)]


def _run_context(summary: dict) -> tuple[list[dict], dict | None]:
    """Nur im Lauf erhaltene Abzeichen und belegte Kurs-/Routennamen."""
    ids = summary.get("badges_earned")
    badges = []
    if isinstance(ids, list) and ids:
        from .badges import badge_catalog
        catalog = {b["id"]: b for b in badge_catalog()}
        seen = set()
        for i in ids:
            if isinstance(i, str) and i in catalog and i not in seen:
                badges.append(catalog[i])
                seen.add(i)
    c = summary.get("course3d")
    if not isinstance(c, dict):
        return badges, None
    name = c.get("name") if isinstance(c.get("name"), str) else None
    rid = c.get("route_id")
    route_name = None
    try:
        from .courses import archipelago, catalog
        from .errors import MyRunError
        cid = c.get("id")
        course = catalog.get_course(cid) if isinstance(cid, str) else None
        if course:
            name = name or course.get("name")
            routes = (course.get("network") or {}).get("routes") or []
            if rid is None and routes:
                rid = routes[0].get("id")
            route_name = next((r.get("name") for r in routes if r.get("id") == rid), None)
            if not route_name and c.get("archipelago") and isinstance(rid, str):
                options = archipelago.route_options(catalog.get_course)
                route_name = next((r.get("name") for o in options for r in o.get("archipelago_routes", [])
                                   if r.get("id") == rid), None)
    except (MyRunError, KeyError, TypeError, ValueError, OSError):
        pass
    return badges, {"name": name, "route_name": route_name} if name or route_name else None


def build_overview(summary: dict, samples: list[dict], user_name: str, hr_max: int | None = None) -> dict:
    """Übersicht eines gespeicherten Laufs. `samples`: Zeilen aus samples.csv (Strings) oder Zahlen."""
    totals = summary.get("totals") or {}
    workout = summary.get("workout") or {}
    rows = [r for r in samples if r.get("state") == "running"]
    times = [_f(r.get("elapsed_s")) or 0.0 for r in rows]
    speed = [_f(r.get("speed_meas_kmh")) if _f(r.get("speed_meas_kmh")) is not None else _f(r.get("speed_set_kmh"))
             for r in rows]
    incline = [_f(r.get("incline_meas_pct")) if _f(r.get("incline_meas_pct")) is not None
               else _f(r.get("incline_set_pct")) for r in rows]
    hr = [_f(r.get("hr_bpm")) for r in rows]
    dist = [_f(r.get("distance_m")) for r in rows]
    alt = relative_altitudes(list(zip(dist, incline)), times) if rows else []
    up_m, down_m = ascent_descent(alt)
    if totals.get("ascent_m") is not None:
        up_m, down_m = float(totals["ascent_m"]), float(totals.get("descent_m") or 0)

    valid_speed = [v for v in speed if v is not None]
    max_speed = max(valid_speed) if valid_speed else None
    avg_kmh = totals.get("avg_speed_kmh")
    max_hr = totals.get("max_hr_bpm")
    avg_hr = totals.get("avg_hr_bpm")
    has_hr = any(v is not None and v > 0 for v in hr)

    stats = [
        {"key": "total", "label": "Dauer", "value": fmt_dur(totals.get("total_s") or totals.get("elapsed_s"))},
        {"key": "elapsed", "label": "Trainingszeit", "value": fmt_dur(totals.get("elapsed_s"))},
        {"key": "distance", "label": "Distanz", "value": fmt_km(totals.get("distance_m")), "unit": "km"},
        {"key": "avg_speed", "label": "Ø Tempo", "value": de(avg_kmh), "unit": "km/h"},
        {"key": "avg_pace", "label": "Ø Pace", "value": fmt_pace(avg_kmh), "unit": "min/km"},
        {"key": "max_speed", "label": "Max. Tempo", "value": de(max_speed), "unit": "km/h"},
        {"key": "max_pace", "label": "Schnellste Pace", "value": fmt_pace(max_speed), "unit": "min/km"},
        {"key": "ascent", "label": "Höhenmeter ↑", "value": str(int(round(up_m))), "unit": "m"},
        {"key": "descent", "label": "Höhenmeter ↓", "value": str(int(round(down_m))), "unit": "m"},
    ]
    if avg_hr is not None or max_hr is not None:
        stats += [{"key": "avg_hr", "label": "Ø HF", "value": de(avg_hr, 0), "unit": "bpm"},
                  {"key": "max_hr", "label": "Max. HF", "value": de(max_hr, 0), "unit": "bpm"}]

    zones = []
    if hr_max and has_hr:
        secs = [0.0] * 5
        prev_t = None
        for t, v in zip(times, hr):
            dt = 1.0 if prev_t is None else max(0.0, min(t - prev_t, 5.0))
            prev_t = t
            if v is None or v <= 0:
                continue
            frac = v / hr_max
            z = next((i for i, u in enumerate(HR_ZONE_LIMITS) if frac < u), 4)
            secs[z] += dt
        tot = sum(secs)
        if tot > 0:
            zones = [{"zone": i + 1, "name": ZONE_NAMES[i], "seconds": round(s, 1), "percent": round(100 * s / tot, 1),
                      "text": f"{100 * s / tot:.0f} %".replace(".", ",") + f" ({fmt_dur(s)})"}
                     for i, s in enumerate(secs)]

    laps = []
    for lap in summary.get("laps") or []:
        t0, t1 = _f(lap.get("start_elapsed_s")), _f(lap.get("end_elapsed_s"))
        inc = [v for t, v in zip(times, incline) if v is not None and t0 is not None and t >= t0
               and (t1 is None or t <= t1)]
        lap_hr = lap.get("avg_hr_bpm")
        laps.append({"index": lap.get("index"), "label": lap.get("label") or f"Schritt {lap.get('index')}",
                     "duration": fmt_dur(lap.get("duration_s")),
                     "distance": f"{round(lap['distance_m'])} m" if lap.get("distance_m") is not None else "–",
                     "pace": fmt_pace(lap.get("avg_speed_kmh")),
                     "hr": de(lap_hr, 0) if lap_hr is not None else "–",
                     "incline": de(sum(inc) / len(inc)) + " %" if inc else "–",
                     "result": lap.get("result") or ""})

    pts = _thin(list(range(len(rows))))
    series = {
        "t_s": [round(times[i], 1) for i in pts],
        "speed_kmh": [None if speed[i] is None else round(speed[i], 2) for i in pts],
        "pace_s_per_km": [round(3600 / speed[i]) if speed[i] and speed[i] > 0.3 else None for i in pts],
        "hr_bpm": [None if not hr[i] or hr[i] <= 0 else round(hr[i]) for i in pts],
        "incline_pct": [None if incline[i] is None else round(incline[i], 1) for i in pts],
        "altitude_m": [round(alt[i], 1) for i in pts],
    }
    badges, course3d = _run_context(summary)
    outcome = summary.get("outcome")
    vc = summary.get("virtual_course")
    return {
        "title": workout.get("name") or workout.get("id") or "Training",
        "user_name": user_name,
        "start_text": fmt_start(summary.get("start")),
        "outcome": outcome, "outcome_text": OUTCOME_TEXT.get(outcome, str(outcome or "")),
        "reason": summary.get("reason") or "",
        "stats": stats, "zones": zones, "has_hr": has_hr, "hr_max": hr_max,
        "lap_columns": list(LAP_COLUMNS), "laps": laps,
        "series": series,
        "lap_marks_s": [round(m, 1) for m in (_f(lap.get("start_elapsed_s")) for lap in (summary.get("laps") or [])[1:])
                        if m is not None],
        "badges_earned": badges, "course3d": course3d,
        "course": {"id": vc["course"]} if isinstance(vc, dict) and vc.get("course") else None,
    }
