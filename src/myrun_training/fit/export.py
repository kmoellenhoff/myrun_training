# SPDX-License-Identifier: EUPL-1.2
"""FIT-Aktivität aus den Aufzeichnungsdaten eines Laufs (samples.csv + summary.json).

Bibliothek: fit-tool (BSD-3). Die Datei trägt `manufacturer = development (255)`, damit Fit File Faker sie
später auf ein Garmin-Gerät umschreiben kann (siehe garmin.py). Zeitbasis ist die Wanduhr (UTC): Der
Zeitstempel eines Samples ergibt sich aus Startzeit + Trainingszeit; Pausen (Band steht) sind Timer-Stopps
und enthalten keine Records. Dieses Modul kennt weder Netzwerk noch Zugangsdaten."""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from datetime import datetime, timezone

from ..virtual_course import Course
from ..elevation import relative_altitudes
from ..errors import MyRunError

SERIAL_MIN, SERIAL_MAX = 1_000_000_000, 4_294_967_295
# Zustände, in denen die Trainingszeit läuft und das Band läuft (Timer an, Records). `listen_only` (nur beobachten, z. B.
# nach veraltetem Status) gehört dazu: Das Band läuft weiter, die Engine zählt Trainingszeit und schreibt Samples.
# `connection_lost` nicht: dort zählt die Engine keine Trainingszeit (sie wird erst bei Weiterlaufen gutgeschrieben).
RECORD_STATES = ("running", "listen_only")
SUB_SPORTS = ("treadmill", "indoor_running", "virtual_activity")
MIN_STEP_S = 1.0                        # FIT-Zeitstempel haben Sekundenauflösung: streng aufsteigend


class FitExportError(MyRunError):
    """Die FIT-Datei konnte nicht erzeugt werden."""


def derive_serial(user_id: str) -> int:
    """Stabile Seriennummer aus der Nutzer-ID (gleiche ID, gleiche Nummer; kein Zufall, keine Personendaten)."""
    return SERIAL_MIN + zlib.crc32(("myrun_training:" + user_id).encode("utf-8")) % (SERIAL_MAX - SERIAL_MIN)


def _float(row: dict, key: str) -> float | None:
    v = row.get(key)
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _parse_dt(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        d = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


@dataclass
class _Point:
    ts: float                   # Sekunden seit Lauf-Start (Wanduhr)
    active: bool
    elapsed_s: float
    speed_ms: float | None
    distance_m: float | None
    hr: int | None
    grade: float | None
    power: int | None = None
    cadence: int | None = None
    progress_m: float | None = None      # Lage auf dem 3D-Kurs (Spalte course_progress_m), sonst None


def _timeline(samples: list[dict], time_scale: float) -> list[_Point]:
    """Zeitstempel je Sample. Läuft die Trainingszeit (elapsed_s wächst), gilt deren Zuwachs; sonst (Pause,
    Anlauf, Verbindungsverlust) die Wanduhrdifferenz mal Zeitraffer. Mindestens 1 s Abstand."""
    pts: list[_Point] = []
    prev_wc: datetime | None = None
    prev_el = 0.0
    t = 0.0
    for i, row in enumerate(samples):
        wc = _parse_dt(row.get("wallclock"))
        el = _float(row, "elapsed_s")
        el = prev_el if el is None else max(el, prev_el)
        state = str(row.get("state") or "")
        final = state == "finishing" and i == len(samples) - 1 and i > 0
        if i > 0:
            d_el = el - prev_el
            d_wc = (wc - prev_wc).total_seconds() * time_scale if wc and prev_wc else 0.0
            step = d_el if d_el > 0 else max(d_wc, 0.0)
            t += max(d_el, 0.0) if final else max(step, MIN_STEP_S)
        spd = _float(row, "speed_meas_kmh")
        if spd is None:
            spd = _float(row, "speed_set_kmh")
        hr = _float(row, "hr_bpm")
        inc = _float(row, "incline_meas_pct")
        if inc is None:
            inc = _float(row, "incline_set_pct")
        pts.append(_Point(ts=t, active=state in RECORD_STATES or (final and pts[-1].active), elapsed_s=el,
                          speed_ms=None if spd is None else max(0.0, spd) / 3.6,
                          distance_m=_float(row, "distance_m"),
                          hr=int(round(hr)) if hr is not None and 20 <= hr <= 250 else None,
                          grade=inc, progress_m=_float(row, "course_progress_m"),
                          power=int(round(v)) if (v := _float(row, "power_w")) is not None and 0 <= v <= 65534 else None,
                          cadence=int(round(v)) if (v := _float(row, "cadence_rpm")) is not None and 0 <= v <= 254 else None))
        prev_wc = wc if wc is not None else prev_wc
        prev_el = el
    return pts


def _software_version(text: str) -> float | None:
    try:
        major, minor = (int(x) for x in (text.split(".") + ["0"])[:2])
    except ValueError:
        return None
    return float(f"{major}.{minor:02d}")


def build_fit(summary: dict, samples: list[dict], *, serial_number: int | None = None,
              software_version: str = "", base_altitude_m: float = 100.0,
              sub_sport: str = "treadmill", course: Course | None = None,
              course_offset_m: float = 0.0, course3d=None) -> bytes:
    """Baut die FIT-Datei (Bytes). Wirft FitExportError, wenn keine verwertbaren Daten vorliegen.

    Höhe: aus Steigung × Strecke aufsummiert (elevation.py), Startwert `base_altitude_m`; Records tragen
    `altitude`/`enhanced_altitude`, Runden und Session `total_ascent`/`total_descent` (ganze Meter) und
    Höhen-Mittel/-Minimum/-Maximum. `sub_sport`: treadmill (Standard) | indoor_running | virtual_activity.

    Virtueller Kurs (`course`): Records, Runden und Session erhalten GPS-Positionen; Position = Punkt bei
    (Distanz + `course_offset_m`) mod Kurslänge entlang des Kurses, und `sub_sport` ist dann immer
    virtual_activity (Strava/Garmin zeigen „Virtual Run“, keine Outdoor-Bestleistungen oder Segmente).

    3D-Strecke (`course3d`, ein `courses.geomap.GeoTrack`): Die Position folgt der in der 3D-Ansicht gezeigten Lage
    (Spalte `course_progress_m`, intervall- bzw. distanzgenau); fehlt die Spalte (ältere Läufe), wird sie aus der
    Distanz berechnet. Vorrang vor `course`. Die Höhe bleibt die aus der Steigung (nicht das Kursprofil)."""
    bike = summary.get("sport") == "bike"
    if sub_sport not in SUB_SPORTS:
        raise FitExportError(f"sub_sport muss einer von {', '.join(SUB_SPORTS)} sein (gefunden {sub_sport!r})")
    if course3d is not None:
        course = None                   # 3D-Strecke hat Vorrang vor dem virtuellen Kurs (Teil A)
    if course is not None or course3d is not None:
        sub_sport = "virtual_activity"
    try:
        from fit_tool.fit_file_builder import FitFileBuilder
        from fit_tool.profile.messages.activity_message import ActivityMessage
        from fit_tool.profile.messages.device_info_message import DeviceInfoMessage
        from fit_tool.profile.messages.event_message import EventMessage
        from fit_tool.profile.messages.file_id_message import FileIdMessage
        from fit_tool.profile.messages.lap_message import LapMessage
        from fit_tool.profile.messages.record_message import RecordMessage
        from fit_tool.profile.messages.session_message import SessionMessage
        from fit_tool.profile.profile_type import (Activity, DeviceIndex, Event, EventType, FileType,
                                                   LapTrigger, Manufacturer, SessionTrigger, SourceType,
                                                   Sport, SubSport)
    except ImportError as e:
        raise FitExportError("Paket „fit-tool“ fehlt (pip install fit-tool)") from e

    if bike and course is None and course3d is None:
        sub_sport = "indoor_cycling"
    sub_sport_enum = {"indoor_cycling": SubSport.INDOOR_CYCLING, "treadmill": SubSport.TREADMILL, "indoor_running": SubSport.INDOOR_RUNNING,
                      "virtual_activity": SubSport.VIRTUAL_ACTIVITY}[sub_sport]
    sport_enum = Sport.CYCLING if bike else Sport.RUNNING
    time_scale = float(summary.get("time_scale") or 1.0)
    pts = _timeline(samples, time_scale)
    active = [p for p in pts if p.active]
    if not active:
        raise FitExportError("Keine Messwerte mit laufendem Band - keine FIT-Datei möglich")
    start_dt = _parse_dt(summary.get("start")) or _parse_dt(samples[0].get("wallclock"))
    if start_dt is None:
        raise FitExportError("Startzeit des Laufs unbekannt")
    t0_ms = start_dt.timestamp() * 1000.0

    def ms(rel_s: float) -> int:
        return int(round(t0_ms + round(rel_s) * 1000.0))

    # ---- Timer-Abschnitte (Band läuft) aus aufeinanderfolgenden aktiven Samples
    segments: list[list[_Point]] = []
    cur: list[_Point] = []
    for p in pts:
        if p.active:
            cur.append(p)
        elif cur:
            segments.append(cur)
            cur = []
    if cur:
        segments.append(cur)
    # Der Timer lief schon vor dem ersten Sample eines Abschnitts: dessen Zuwachs an Trainingszeit abziehen.
    seg_start: list[float] = []
    prev_el, prev_end_ts = 0.0, 0.0
    for seg in segments:
        st = max(seg[0].ts - max(seg[0].elapsed_s - prev_el, 0.0), prev_end_ts, 0.0)
        seg_start.append(min(st, seg[0].ts))
        prev_el, prev_end_ts = seg[-1].elapsed_s, seg[-1].ts
    # Defensiv: Beginnt ein Abschnitt (nach Sekundenrundung) nicht nach dem Ende des vorigen, läuft der Timer durch:
    # Abschnitte zusammenlegen, sonst stünde START vor STOP_ALL mit gleichem Zeitstempel (Garmin wertet den Timer dann als gestoppt).
    m_segs: list[list[_Point]] = []
    m_starts: list[float] = []
    for seg, st in zip(segments, seg_start):
        if m_segs and round(st) <= round(m_segs[-1][-1].ts):
            m_segs[-1] = m_segs[-1] + seg
        else:
            m_segs.append(seg)
            m_starts.append(st)
    segments, seg_start = m_segs, m_starts
    timer_s = sum(seg[-1].ts - st for seg, st in zip(segments, seg_start))
    first_ts, last_ts = seg_start[0], active[-1].ts

    # ---- Distanz je Record: nur aktive Samples, monoton, Anfang auf 0
    dist0 = next((p.distance_m for p in active if p.distance_m is not None), 0.0)
    last_dist = 0.0
    dist_of: dict[int, float] = {}
    for p in active:
        if p.distance_m is not None:
            last_dist = max(last_dist, p.distance_m - dist0)
        dist_of[id(p)] = last_dist
    total_dist = last_dist
    # ---- Höhe je aktivem Punkt (relativ, dann + Basis) und Anstieg/Abstieg je Punkt
    rel_alt = relative_altitudes([(dist_of[id(p)], p.grade) for p in active], [p.ts for p in active])
    alt_of = {id(p): base_altitude_m + a for p, a in zip(active, rel_alt)}
    delta_of = {id(p): (rel_alt[i] - rel_alt[i - 1]) if i else 0.0 for i, p in enumerate(active)}

    # Lage je aktivem Punkt: Strecke + Versatz (virtueller Kurs) bzw. Lage auf dem 3D-Kurs (course_progress_m)
    val_of: dict[int, float] = {}
    routed = course3d is not None and getattr(course3d, "route", None) is not None     # Wegenetz (H11): Lage = Distanz
    has_progress = course3d is not None and not routed and any(p.progress_m is not None for p in active)
    last_val: float | None = None
    for p in active:
        if course3d is None:
            val = dist_of[id(p)]
        elif has_progress:                  # gezeigte Lage; Lücken: letzte bekannte, am Anfang aus der Distanz
            last_val = p.progress_m if p.progress_m is not None else last_val
            val = last_val if last_val is not None else course3d.progress_from_distance(dist_of[id(p)])
        else:                               # Lauf ohne Spalte (bzw. mit Wegenetz): distanzgenau
            val = course3d.progress_from_distance(dist_of[id(p)] + (dist0 if routed else 0.0))
        val_of[id(p)] = val

    def pos_at(value: float) -> tuple[float, float] | None:
        if course3d is not None:
            return course3d.position_at(value)
        return None if course is None else course.position_at(value + course_offset_m)

    def val_at(ts: float) -> float:
        """Lage des letzten aktiven Samples bis zum Zeitpunkt `ts` (vor dem ersten: erste Lage)."""
        d = val_of[id(active[0])]
        for p in active:
            if p.ts > ts + 1e-9:
                break
            d = val_of[id(p)]
        return d

    def set_positions(msg, start_m: float, end_m: float) -> None:
        a, b = pos_at(start_m), pos_at(end_m)
        if a is not None and b is not None:
            msg.start_position_lat, msg.start_position_long = a
            msg.end_position_lat, msg.end_position_long = b

    def climb(points: list[_Point]) -> tuple[int, int]:
        up = sum(d for d in (delta_of[id(p)] for p in points) if d > 0)
        down = -sum(d for d in (delta_of[id(p)] for p in points) if d < 0)
        return int(round(up)), int(round(down))

    def set_altitudes(msg, points: list[_Point]) -> None:
        alts = [alt_of[id(p)] for p in points]
        if alts:
            msg.avg_altitude = msg.enhanced_avg_altitude = round(sum(alts) / len(alts), 1)
            msg.min_altitude = msg.enhanced_min_altitude = round(min(alts), 1)
            msg.max_altitude = msg.enhanced_max_altitude = round(max(alts), 1)
    total_dist_summary = (summary.get("totals") or {}).get("distance_m")
    if isinstance(total_dist_summary, (int, float)) and total_dist_summary >= 0 and total_dist <= 0:
        total_dist = float(total_dist_summary)

    serial = serial_number if serial_number else derive_serial(str(summary.get("user_id") or "anon"))
    sw = _software_version(software_version)
    offset = start_dt.astimezone().utcoffset()
    local_off_s = int(offset.total_seconds()) if offset is not None else 0

    items: list[tuple[float, int, object]] = []      # (Zeit, Reihenfolge, Nachricht)

    def add(ts: float, order: int, msg) -> None:
        items.append((ts, order, msg))

    # ---- Ereignisse: Timer an/aus
    for seg, st in zip(segments, seg_start):
        e = EventMessage()
        e.event, e.event_type, e.event_group = Event.TIMER, EventType.START, 0
        e.timestamp = ms(st)
        add(st, 0, e)
        e = EventMessage()
        e.event, e.event_type, e.event_group = Event.TIMER, EventType.STOP_ALL, 0
        e.timestamp = ms(seg[-1].ts)
        add(seg[-1].ts, 2, e)

    # ---- Überfahrten (Fähre/Brücke, H16a): am Ende der 20-m-Übergangskante virtuell pausieren (Timer stop) und sofort auf der neuen
    # Insel wieder starten (Timer start). Kein Record dazwischen, so entsteht im laufenden Timer kein GPS-Sprung zwischen den Inseln;
    # die Positionen der Überfahrt selbst führt geomap.py geradeaus ins Meer. Die Distanz bleibt die gelaufene Distanz.
    ends = course3d.transfer_ends() if course3d is not None and hasattr(course3d, "transfer_ends") else []
    for end_m in ends:
        prev_p = None
        for p in active:
            if val_of[id(p)] >= end_m - 1e-6:
                if prev_p is not None and round(p.ts) > round(prev_p.ts):
                    e = EventMessage()
                    e.event, e.event_type, e.event_group = Event.TIMER, EventType.STOP_ALL, 0
                    e.timestamp = ms(prev_p.ts)
                    add(prev_p.ts, 2, e)
                    e = EventMessage()
                    e.event, e.event_type, e.event_group = Event.TIMER, EventType.START, 0
                    e.timestamp = ms(p.ts)
                    add(p.ts, 0, e)
                break
            prev_p = p

    # ---- Records je aktives Sample
    max_speed = 0.0
    hr_values: list[int] = []
    last_rec_ts = None
    last_rec = None
    for p in active:
        if last_rec_ts is not None and round(p.ts) <= round(last_rec_ts):
            if last_rec is not None:    # Schlusssample: nur Distanz nachziehen, kein doppelter Zeitstempel
                last_rec.distance = round(max(dist_of[id(p)], last_rec.distance or 0.0), 2)
            continue
        last_rec_ts = p.ts
        r = last_rec = RecordMessage()
        r.timestamp = ms(p.ts)
        r.distance = round(dist_of[id(p)], 2)
        if p.speed_ms is not None:
            r.speed = r.enhanced_speed = round(p.speed_ms, 3)
            max_speed = max(max_speed, p.speed_ms)
        if p.hr is not None:
            r.heart_rate = p.hr
            hr_values.append(p.hr)
        if bike and p.power is not None:
            r.power = p.power
        if bike and p.cadence is not None:
            r.cadence = p.cadence
        if p.grade is not None:
            r.grade = round(max(-100.0, min(100.0, p.grade)), 2)
        r.altitude = r.enhanced_altitude = round(alt_of[id(p)], 1)
        pos = pos_at(val_of[id(p)])
        if pos is not None:
            r.position_lat, r.position_long = pos
        add(p.ts, 1, r)

    # ---- Runden: Trainingszeit (elapsed_s) auf Zeitstempel abbilden. Das Rundenende ist das erste aktive
    # Sample ab dem Wert (vor einer Pause), der nächste Rundenanfang das letzte bis zum Wert (nach der Pause).
    def end_ts(elapsed: float) -> float:
        for p in active:
            if p.elapsed_s >= elapsed - 1e-6:
                return p.ts
        return active[-1].ts

    def start_ts(elapsed: float) -> float:
        best = active[0].ts
        for p in active:
            if p.elapsed_s <= elapsed + 1e-6:
                best = p.ts
            else:
                break
        return best

    steps = {s.get("index"): s for s in (summary.get("steps") or []) if isinstance(s, dict)}
    laps_in = [lp for lp in (summary.get("laps") or []) if isinstance(lp, dict)]
    laps_out: list[LapMessage] = []
    if not laps_in:
        laps_in = [{"index": 1, "start_elapsed_s": active[0].elapsed_s, "end_elapsed_s": active[-1].elapsed_s,
                    "duration_s": timer_s, "distance_m": total_dist, "result": "fertig", "_whole": True}]
    prev_end = first_ts
    for n, lp in enumerate(laps_in):
        s_el = _float(lp, "start_elapsed_s") or 0.0
        e_el = _float(lp, "end_elapsed_s")
        e_el = active[-1].elapsed_s if e_el is None else e_el
        l_start = first_ts if s_el <= 1e-6 else max(start_ts(s_el), prev_end)
        l_end = max(end_ts(e_el), l_start)
        if n == len(laps_in) - 1:
            l_end = max(last_ts, l_end)
        lm = LapMessage()
        lm.message_index = n
        lm.timestamp = ms(l_end)
        lm.start_time = ms(l_start)
        lm.event, lm.event_type = Event.LAP, EventType.STOP
        lm.sport, lm.sub_sport = sport_enum, sub_sport_enum
        dur = _float(lp, "duration_s")
        lm.total_timer_time = round(dur if dur is not None else l_end - l_start, 3)
        lm.total_elapsed_time = round(max(l_end - l_start, lm.total_timer_time), 3)     # Wanduhrzeit ≥ Timerzeit
        if l_end - l_start < lm.total_timer_time:       # Rundenbeginn passend zur Dauer zurücksetzen (nie vor den Lauf-Anfang)
            l_start = max(first_ts, l_end - lm.total_timer_time)
            lm.start_time = ms(l_start)
        dist = _float(lp, "distance_m")
        lm.total_distance = round(dist if dist is not None else 0.0, 2)
        avg = _float(lp, "avg_speed_kmh")
        if avg is not None:
            lm.avg_speed = lm.enhanced_avg_speed = round(avg / 3.6, 3)
        hr_a, hr_m = _float(lp, "avg_hr_bpm"), _float(lp, "max_hr_bpm")
        if hr_a is not None:
            lm.avg_heart_rate = int(round(hr_a))
        if hr_m is not None:
            lm.max_heart_rate = int(round(hr_m))
        # Höchsttempo der Runde aus den Records
        in_lap = [p.speed_ms for p in active if l_start - 1e-9 <= p.ts <= l_end + 1e-9 and p.speed_ms is not None]
        if in_lap:
            lm.max_speed = lm.enhanced_max_speed = round(max(in_lap), 3)
        lap_pts = active if lp.get("_whole") else [p for p in active if s_el - 1e-6 < p.elapsed_s <= e_el + 1e-6]
        if n == 0 and not lp.get("_whole"):
            lap_pts = [p for p in active if p.elapsed_s <= e_el + 1e-6]
        lm.total_ascent, lm.total_descent = climb(lap_pts)
        set_positions(lm, val_at(l_start), val_at(l_end))
        set_altitudes(lm, lap_pts)
        step = steps.get(lp.get("index"))
        result = str(lp.get("result") or "")
        if n == len(laps_in) - 1:
            lm.lap_trigger = LapTrigger.SESSION_END
        elif result.startswith("übersprungen"):
            lm.lap_trigger = LapTrigger.MANUAL
        elif result == "Auto-Lap":
            lm.lap_trigger = LapTrigger.DISTANCE
        elif step and step.get("distance_m") and not step.get("duration_s"):
            lm.lap_trigger = LapTrigger.DISTANCE
        else:
            lm.lap_trigger = LapTrigger.TIME
        laps_out.append(lm)
        prev_end = l_end
        add(l_end, 3, lm)

    # ---- Session
    totals = summary.get("totals") or {}
    sess = SessionMessage()
    sess.message_index = 0
    sess.timestamp = ms(last_ts)
    sess.start_time = ms(first_ts)
    sess.event, sess.event_type = Event.SESSION, EventType.STOP
    sess.sport, sess.sub_sport = sport_enum, sub_sport_enum
    sess.trigger = SessionTrigger.ACTIVITY_END
    sess.first_lap_index = 0
    sess.num_laps = len(laps_out)
    sess.total_elapsed_time = round(last_ts - first_ts, 3)
    sess.total_timer_time = round(timer_s, 3)
    sess.total_distance = round(total_dist, 2)
    if timer_s > 0:
        sess.avg_speed = sess.enhanced_avg_speed = round(total_dist / timer_s, 3)
    sess.total_ascent, sess.total_descent = climb(active)
    set_altitudes(sess, active)
    set_positions(sess, val_of[id(active[0])], val_of[id(active[-1])])
    if max_speed > 0:
        sess.max_speed = sess.enhanced_max_speed = round(max_speed, 3)
    if hr_values:
        avg_hr = _float(totals, "avg_hr_bpm")
        sess.avg_heart_rate = int(round(avg_hr if avg_hr is not None else sum(hr_values) / len(hr_values)))
        sess.max_heart_rate = max(hr_values)
    add(last_ts, 4, sess)

    # ---- Activity
    act = ActivityMessage()
    act.timestamp = ms(last_ts)
    act.total_timer_time = round(timer_s, 3)
    act.num_sessions = 1
    act.type = Activity.MANUAL
    act.event, act.event_type = Event.ACTIVITY, EventType.STOP
    act.local_timestamp = int(round(ms(last_ts) / 1000.0)) + local_off_s - 631_065_600
    add(last_ts, 5, act)

    # ---- Datei: file_id, device_info, dann zeitlich sortiert
    fid = FileIdMessage()
    fid.type = FileType.ACTIVITY
    fid.manufacturer = Manufacturer.DEVELOPMENT.value
    fid.product = 0
    fid.serial_number = serial
    fid.time_created = ms(first_ts)
    dev = DeviceInfoMessage()
    dev.timestamp = ms(first_ts)
    dev.device_index = DeviceIndex.CREATOR
    dev.manufacturer = Manufacturer.DEVELOPMENT.value
    dev.product = 0
    dev.serial_number = serial
    dev.source_type = SourceType.LOCAL
    dev.product_name = "myrun_training"
    if sw is not None:
        dev.software_version = sw

    b = FitFileBuilder(auto_define=True, min_string_size=50)
    b.add(fid)
    b.add(dev)
    for _t, _o, msg in sorted(items, key=lambda x: (x[0], x[1])):
        b.add(msg)
    try:
        fit = b.build()
        return fit.to_bytes()
    except Exception as e:      # noqa: BLE001 - Bibliotheksfehler in verständliche Meldung
        raise FitExportError(f"FIT-Datei konnte nicht kodiert werden: {type(e).__name__}: {e}") from e
