# SPDX-License-Identifier: EUPL-1.2
"""Historie: abgeschlossene und abgebrochene Trainings auf der Platte.

Ablage: <data_dir>/history/<user_id>/<JJJJMMTT_HHMMSS>_<workout_id>/ mit samples.csv, summary.json,
activity.fit (FIT-Export), optional activity_garmin.fit (mit Fit File Faker umgeschrieben) sowie
overview.png und charts.png (Übersichts- und Diagrammbild). Zeitstempel
im Verzeichnisnamen: UTC. Geschrieben wird in ein temporäres Verzeichnis, das erst am Ende umbenannt wird
(atomar: entweder vollständig oder gar nicht). Nachträgliche Änderungen an summary.json (FIT-/Upload-Status)
laufen über `update_summary` (atomar, mit Sperre)."""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

from .engine.recorder import SAMPLE_COLUMNS, BIKE_SAMPLE_COLUMNS
from .errors import MyRunError
from .users import SLUG_RE

RUN_ID_RE = re.compile(r"^\d{8}_\d{6}_[a-z0-9_-]{1,32}(_\d{1,3})?$")
FIT_NAME = "activity.fit"
GARMIN_FIT_NAME = "activity_garmin.fit"
log = logging.getLogger(__name__)
IMAGE_NAMES = {"overview": "overview.png", "charts": "charts.png"}


GHOST_MIN_DISTANCE_M = 500.0        # H12: kürzere Läufe taugen nicht als Geist
GHOST_STEP_S = 5.0                  # H12: Abstand der Stützpunkte der Geist-Zeitreihe (Trainingszeit)
GHOST_KEY_FIELDS = ("kind", "id", "route_id", "workout_id", "loop_km")
GHOST_WORKOUT_KINDS = ("workout_generated", "loop_adapted")     # Strecke hängt vom Workout ab


def ghost_course_key(course3d: dict | None, workout_id: str | None, route: dict | None = None, *, sport: str = "run") -> dict | None:
    """H12: Schlüssel „derselbe Kurs“ aus der 3D-Auswahl (`course3d` im summary.json bzw. der Engine): kind, id, route_id;
    bei `workout_generated`/`loop_adapted` zusätzlich Workout-ID und loop_km (die Strecke hängt vom Workout ab).
    None ohne 3D-Kurs (dann gibt es nur den Geist mit fester Pace)."""
    if not isinstance(course3d, dict) or not course3d.get("kind") or not course3d.get("id"):
        return None
    key = {"kind": str(course3d["kind"]), "id": str(course3d["id"]), "route_id": course3d.get("route_id") or None,
           "workout_id": None, "loop_km": None}
    if key["kind"] in GHOST_WORKOUT_KINDS:
        key["workout_id"] = workout_id or None
        lk = course3d.get("loop_km")
        key["loop_km"] = round(float(lk), 3) if isinstance(lk, (int, float)) and not isinstance(lk, bool) else None
    # Alte Vorwärtsläufe behalten exakt ihren bisherigen Schlüssel. Eine Gegenkante
    # macht dagegen die gesamte tatsächliche Folge samt Wendestelle relevant.
    route = route if route is not None else course3d.get("route")
    edges = route.get("edges") if isinstance(route, dict) else None
    if isinstance(edges, list) and any(isinstance(e, dict) and str(e.get("edge_id", "")).endswith("~r") for e in edges):
        try:
            key["route_sequence"] = [
                {"edge_id": str(e["edge_id"]), "start_m": round(float(e["start_m"]), 3),
                 "edge_offset_m": round(float(e.get("edge_offset_m", 0)), 3),
                 "island": e.get("island")}
                for e in edges
            ]
        except (KeyError, TypeError, ValueError, OverflowError):
            # Beschädigte Daten dürfen nicht als normaler Vorwärtslauf gelten.
            key["route_sequence"] = None
    if sport == "bike":
        key["sport"] = "bike"
    return key


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class HistoryError(MyRunError):
    """Eintrag nicht gefunden oder nicht lesbar."""


class HistoryStore:
    def __init__(self, data_dir: str | Path, fit_options: dict | None = None):
        """fit_options: Schlüssel für build_fit aus der Konfiguration (`base_altitude_m`, `sub_sport`)."""
        self.dir = Path(data_dir) / "history"
        self.fit_options = dict(fit_options or {})
        self._summary_lock = threading.Lock()
        self._treasure_lock = threading.RLock()       # H14: Schatzkarte/Abzeichen (treasure.json)
        self.last_award_error: str | None = None      # H14: Fehler der letzten Abzeichen-Auswertung (None = ok)

    # ------------------------------------------------------------------ Hilfen
    def _user_dir(self, user_id: str) -> Path:
        if not isinstance(user_id, str) or not SLUG_RE.match(user_id):
            raise HistoryError("Nutzer-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        return self.dir / user_id

    def _run_dir(self, user_id: str, run_id: str) -> Path:
        if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
            raise HistoryError(f"Ungültige Lauf-ID „{run_id}“")
        return self._user_dir(user_id) / run_id

    # ------------------------------------------------------------------ Schreiben
    def save(self, user_id: str, workout_id: str, start: datetime, summary: dict,
             samples: list[dict]) -> str:
        """Speichert einen Lauf und liefert die Lauf-ID. `summary["run_id"]` wird gesetzt."""
        udir = self._user_dir(user_id)
        if not SLUG_RE.match(workout_id):
            raise HistoryError("Ungültige Workout-ID")
        base = f"{start.astimezone(timezone.utc):%Y%m%d_%H%M%S}_{workout_id}"
        udir.mkdir(parents=True, exist_ok=True)
        run_id, n = base, 1
        while (udir / run_id).exists():
            n += 1
            run_id = f"{base}_{n}"
        summary = dict(summary, run_id=run_id)
        tmp = udir / f".{run_id}.tmp"
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir()
        try:
            with open(tmp / "samples.csv", "w", newline="", encoding="utf-8") as fh:
                columns = BIKE_SAMPLE_COLUMNS if summary.get("sport") == "bike" else SAMPLE_COLUMNS
                w = csv.DictWriter(fh, fieldnames=columns)
                w.writeheader()
                for row in samples:
                    w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in columns})
            (tmp / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.rename(tmp, udir / run_id)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        self.award_badges(user_id, run_id)
        return run_id

    def award_badges(self, user_id: str, run_id: str) -> list[str]:
        """H14: Schatzkarte und Abzeichen mit dem gespeicherten Lauf fortschreiben. Fehler werden nur protokolliert und in
        `last_award_error` vermerkt (Hinweis für die Engine); sie verhindern das Speichern nie."""
        self.last_award_error = None
        try:
            from .badges import award_run      # verzögert: reine Auswertung, nur hier nötig
            return award_run(self, user_id, run_id)
        except Exception as e:      # noqa: BLE001 - der Lauf bleibt in jedem Fall gespeichert
            log.warning("Abzeichen für %s/%s nicht ausgewertet: %s", user_id, run_id, e)
            self.last_award_error = f"{type(e).__name__}: {e}"
            return []

    # ------------------------------------------------------------------ Lesen
    def list(self, user_id: str) -> list[dict]:
        """Kurzinfos, neueste zuerst."""
        udir = self._user_dir(user_id)
        rows = []
        if not udir.is_dir():
            return rows
        for d in sorted(udir.iterdir(), reverse=True):
            if not d.is_dir() or not RUN_ID_RE.match(d.name):
                continue
            try:
                s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                rows.append({"run_id": d.name, "error": "summary.json nicht lesbar"})
                continue
            t = s.get("totals", {})
            row = {"run_id": d.name, "sport": s.get("sport") or "run", "start": s.get("start"), "workout_id": s.get("workout", {}).get("id"),
                         "workout_name": s.get("workout", {}).get("name"), "outcome": s.get("outcome"),
                         "reason": s.get("reason"), "elapsed_s": t.get("elapsed_s"),
                         "distance_m": t.get("distance_m"), "ascent_m": t.get("ascent_m"),
                         "ghost": s.get("ghost"),
                         "fit": (s.get("fit") or {}).get("state"),
                         "upload": (s.get("upload") or {}).get("state"),
                         "strava": (s.get("strava") or {}).get("state"),
                         "simulated": bool(s.get("simulated"))}     # VORÜBERGEHEND (Entwicklung) – wird entfernt
            if s.get("sport") == "bike":
                row.update({key: t.get(key) for key in ("avg_power_w", "max_power_w", "avg_cadence_rpm")})
            rows.append(row)
        return rows

    def get(self, user_id: str, run_id: str, include_samples: bool = False) -> dict:
        d = self._run_dir(user_id, run_id)
        try:
            s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HistoryError(f"Lauf „{run_id}“ nicht gefunden") from None
        except (OSError, json.JSONDecodeError) as e:
            raise HistoryError(f"Lauf „{run_id}“ nicht lesbar: {e}") from e
        if include_samples:
            with open(d / "samples.csv", newline="", encoding="utf-8") as fh:
                s["samples"] = list(csv.DictReader(fh))
        return s

    # ------------------------------------------------------------------ Geist (H12)
    def ghost_candidates(self, user_id: str, key: dict | None) -> list[dict]:
        """Frühere Läufe des Nutzers auf demselben Kurs (Schlüssel siehe `ghost_course_key`) mit mindestens 500 m,
        neueste zuerst. Je Eintrag: run_id, start, workout_name, distance_m, elapsed_s, avg_speed_kmh, pace_s_per_km."""
        return self._ghost_candidates(user_id, key, variants=False)

    def ghost_variants(self, user_id: str, key: dict | None) -> list[dict]:
        """Explizit wählbare Aufzeichnungen mit Gegenrichtung auf demselben Grundkurs."""
        return self._ghost_candidates(user_id, key, variants=True)

    def _ghost_candidates(self, user_id: str, key: dict | None, *, variants: bool) -> list[dict]:
        if key is None:
            return []
        udir = self._user_dir(user_id)
        rows: list[dict] = []
        if not udir.is_dir():
            return rows
        for d in sorted(udir.iterdir(), reverse=True):
            if not d.is_dir() or not RUN_ID_RE.match(d.name):
                continue
            try:
                s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
                candidate_key = ghost_course_key(s.get("course3d"), (s.get("workout") or {}).get("id"), sport=s.get("sport") or "run")
                if variants:
                    if not candidate_key or "route_sequence" not in candidate_key or candidate_key["route_sequence"] is None:
                        continue
                    if {k: v for k, v in candidate_key.items() if k != "route_sequence"} != {k: v for k, v in key.items() if k != "route_sequence"}:
                        continue
                elif candidate_key != key:
                    continue
                t = s.get("totals") or {}
                dist, el = float(t.get("distance_m") or 0.0), float(t.get("elapsed_s") or 0.0)
            except (OSError, ValueError, TypeError, json.JSONDecodeError, AttributeError):
                continue
            if dist < GHOST_MIN_DISTANCE_M or el <= 0 or not (d / "samples.csv").is_file():
                continue
            course = s.get("course3d") or {}
            route = course.get("route") if isinstance(course, dict) else None
            rows.append({"run_id": d.name, "sport": s.get("sport") or "run", "start": s.get("start"), "workout_name": (s.get("workout") or {}).get("name"),
                         "distance_m": round(dist, 1), "elapsed_s": round(el, 1),
                         "avg_speed_kmh": round(dist / el * 3.6, 2), "pace_s_per_km": round(el / dist * 1000.0, 1),
                         "route_segments": route.get("edges") if isinstance(route, dict) else None})
        return rows

    def ghost_pick(self, user_id: str, key: dict | None, mode: str) -> dict | None:
        """`best` (höchste Durchschnittsgeschwindigkeit) oder `last` (neuester) unter den Kandidaten; None ohne Treffer."""
        rows = self.ghost_candidates(user_id, key)
        if not rows:
            return None
        return rows[0] if mode == "last" else max(rows, key=lambda r: (r["avg_speed_kmh"], r["run_id"]))

    def ghost_series(self, user_id: str, run_id: str) -> list[tuple[float, float]]:
        """Zeitreihe (Trainingszeit ohne Pausen, Distanz ab Start) eines Laufs für den Geist: nur Zustand `running`,
        Pausen und `listen_only` zählen nicht zur Zeit, monoton, alle ~5 s ein Stützpunkt, Endpunkt immer dabei."""
        pts: list[tuple[float, float]] = []
        t = 0.0
        prev_running, prev_e, d0, last_d = False, 0.0, None, 0.0
        with open(self.samples_path(user_id, run_id), newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                running = row.get("state") == "running"
                try:
                    e, d = float(row.get("elapsed_s") or ""), float(row.get("distance_m") or "")
                except ValueError:
                    prev_running = False
                    continue
                if not (e == e and d == d):
                    prev_running = False
                    continue
                if running:
                    if d0 is None:
                        d0 = d
                    if prev_running and e > prev_e:
                        t += e - prev_e
                    last_d = max(last_d, d - d0)
                    if not pts or t - pts[-1][0] >= GHOST_STEP_S:
                        pts.append((round(t, 1), round(last_d, 1)))
                prev_running, prev_e = running, e
        if pts and (pts[-1][0] != round(t, 1) or pts[-1][1] != round(last_d, 1)):
            pts.append((round(t, 1), round(last_d, 1)))
        if pts and pts[0] != (0.0, 0.0):
            pts.insert(0, (0.0, 0.0))
        return pts

    def delete(self, user_id: str, run_id: str) -> None:
        d = self._run_dir(user_id, run_id)
        if not d.is_dir():
            raise HistoryError(f"Lauf „{run_id}“ nicht gefunden")
        shutil.rmtree(d)
        self.refresh_treasure(user_id)

    def refresh_treasure(self, user_id: str) -> None:
        """C4: Wege-Karte nach dem Löschen eines Laufs aus den vorhandenen Läufen neu berechnen. Abzeichen bleiben erhalten.
        Fehler werden nur protokolliert (das Löschen gilt in jedem Fall)."""
        try:
            from .badges import rebuild
            rebuild(self, user_id, sport="run")
            rebuild(self, user_id, sport="bike")
        except Exception as e:      # noqa: BLE001
            log.warning("Schatzkarte für %s nach dem Löschen nicht neu berechnet: %s", user_id, e)

    # ------------------------------------------------------------------ FIT und Status
    def run_dir(self, user_id: str, run_id: str) -> Path:
        """Verzeichnis eines vorhandenen Laufs (prüft ID und Existenz)."""
        d = self._run_dir(user_id, run_id)
        if not d.is_dir():
            raise HistoryError(f"Lauf „{run_id}“ nicht gefunden")
        return d

    def fit_path(self, user_id: str, run_id: str, garmin: bool = False) -> Path:
        """Pfad zu activity.fit bzw. activity_garmin.fit (Datei muss existieren)."""
        p = self.run_dir(user_id, run_id) / (GARMIN_FIT_NAME if garmin else FIT_NAME)
        if not p.is_file() or p.is_symlink():
            raise HistoryError(f"{p.name} für Lauf „{run_id}“ nicht gefunden")
        return p

    def files(self, user_id: str, run_id: str) -> dict:
        d = self.run_dir(user_id, run_id)
        return {"fit": (d / FIT_NAME).is_file(), "garmin_fit": (d / GARMIN_FIT_NAME).is_file(),
                "overview_png": (d / IMAGE_NAMES["overview"]).is_file(),
                "charts_png": (d / IMAGE_NAMES["charts"]).is_file()}

    def image_path(self, user_id: str, run_id: str, kind: str) -> Path:
        """Pfad zu overview.png bzw. charts.png (Datei muss existieren)."""
        if kind not in IMAGE_NAMES:
            raise HistoryError(f"Unbekanntes Bild „{kind}“")
        p = self.run_dir(user_id, run_id) / IMAGE_NAMES[kind]
        if not p.is_file() or p.is_symlink():
            raise HistoryError(f"{p.name} für Lauf „{run_id}“ nicht gefunden")
        return p

    def overview(self, user_id: str, run_id: str, user_name: str, hr_max: int | None = None) -> dict:
        """Übersicht (Kennwerte, Runden, Zonen, Zeitreihen) aus summary.json und samples.csv."""
        from .overview import build_overview
        summary = self.get(user_id, run_id)
        with open(self.samples_path(user_id, run_id), newline="", encoding="utf-8") as fh:
            samples = list(csv.DictReader(fh))
        return build_overview(summary, samples, user_name, hr_max)

    def make_images(self, user_id: str, run_id: str, user_name: str, hr_max: int | None = None) -> dict:
        """Erzeugt (oder ersetzt) overview.png und charts.png und vermerkt das Ergebnis in summary.json unter `images`
        ({state: ok|failed, message, t}). Fehler werden nach dem Vermerk weitergereicht; der Lauf bleibt gespeichert."""
        d = self.run_dir(user_id, run_id)
        try:
            from .images import render_charts, render_overview      # verzögert: Pillow nur hier nötig
            data = self.overview(user_id, run_id, user_name, hr_max)
            course = track = None
            try:
                track = self.track(user_id, run_id)
                if track and track.get("kind") == "course3d":
                    course = track
                elif data.get("course"):
                    from .virtual_course import load_course
                    course = load_course(data["course"]["id"])
            except Exception:       # noqa: BLE001 - ohne Kurskarte weiter
                course = track = None
            blobs = {"overview": render_overview(data, course, track), "charts": render_charts(data)}
            for kind, blob in blobs.items():
                tmp = d / f".{IMAGE_NAMES[kind]}.tmp"
                tmp.write_bytes(blob)
                os.replace(tmp, d / IMAGE_NAMES[kind])
        except Exception as e:      # noqa: BLE001 - jeder Fehler wird im Lauf vermerkt
            for name in IMAGE_NAMES.values():
                (d / f".{name}.tmp").unlink(missing_ok=True)
            msg = str(e) if isinstance(e, MyRunError) else f"{type(e).__name__}: {e}"
            try:
                self.update_summary(user_id, run_id, {"images": {"state": "failed", "message": msg, "t": now_iso()}})
            except HistoryError:
                pass
            if isinstance(e, MyRunError):
                raise
            raise HistoryError(f"Bilder nicht erzeugt: {msg}") from e
        info = {"state": "ok", "message": "", "t": now_iso()}
        self.update_summary(user_id, run_id, {"images": info})
        return info

    def update_summary(self, user_id: str, run_id: str, fields: dict) -> dict:
        """Setzt oberste Schlüssel in summary.json (atomar ersetzt) und liefert die neue Zusammenfassung."""
        d = self.run_dir(user_id, run_id)
        with self._summary_lock:
            try:
                s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise HistoryError(f"Lauf „{run_id}“ nicht lesbar: {e}") from e
            s.update(fields)
            tmp = d / ".summary.json.tmp"
            tmp.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, d / "summary.json")
        return s

    def export_fit(self, user_id: str, run_id: str, serial_number: int | None = None,
                   software_version: str = "") -> Path:
        """Erzeugt (oder ersetzt) activity.fit aus samples.csv und summary.json und vermerkt das Ergebnis in
        summary.json unter `fit` ({state: ok|failed, message, t}). Fehler werden nach dem Vermerk weitergereicht."""
        from .fit.export import FitExportError, build_fit      # verzögert: nur hier nötig
        d = self.run_dir(user_id, run_id)
        try:
            summary = self.get(user_id, run_id)
            with open(d / "samples.csv", newline="", encoding="utf-8") as fh:
                samples = list(csv.DictReader(fh))
            data = build_fit(summary, samples, serial_number=serial_number or None,
                             software_version=software_version or str(summary.get("software_version") or ""),
                             **self.fit_options, **self._course_options(summary))
            tmp = d / ".activity.fit.tmp"
            tmp.write_bytes(data)
            os.replace(tmp, d / FIT_NAME)
        except Exception as e:      # noqa: BLE001 - jeder Fehler wird im Lauf vermerkt, der Lauf bleibt gespeichert
            (d / ".activity.fit.tmp").unlink(missing_ok=True)
            msg = str(e) if isinstance(e, MyRunError) else f"{type(e).__name__}: {e}"
            try:
                self.update_summary(user_id, run_id, {"fit": {"state": "failed", "message": msg, "t": now_iso()}})
            except HistoryError:
                pass
            if isinstance(e, MyRunError):
                raise
            raise FitExportError(msg) from e
        note = ("3D-Strecke und virtueller Kurs gewählt: Die 3D-Strecke hat Vorrang (GPS aus der 3D-Position)"
                if self._course3d_geo(summary) and isinstance(summary.get("virtual_course"), dict)
                and summary["virtual_course"].get("course") else "")
        if note:
            log.info("%s (%s)", note, run_id)
        self.update_summary(user_id, run_id, {"fit": {"state": "ok", "message": note, "t": now_iso(),
                                                      "bytes": len(data)}})
        return d / FIT_NAME

    @staticmethod
    def _course3d_geo(summary: dict):
        """GeoTrack der gewählten 3D-Strecke (H10) oder None (keine Wahl bzw. nicht aufbaubar)."""
        c3 = summary.get("course3d")
        if not isinstance(c3, dict) or not c3.get("kind"):
            return None
        try:
            from .courses.geomap import geo_track_for_choice
            return geo_track_for_choice(c3, float((summary.get("totals") or {}).get("distance_m") or 0.0))
        except Exception as e:      # noqa: BLE001 - ohne 3D-GPS auf den virtuellen Kurs bzw. ohne Positionen ausweichen
            log.warning("3D-Strecke %r für GPS nicht aufbaubar: %s", c3.get("kind"), e)
            return None

    @classmethod
    def _course_options(cls, summary: dict) -> dict:
        """GPS-Quelle des Laufs für build_fit. Vorrang: 3D-Strecke (`course3d`), dann virtueller Kurs (Teil A)."""
        geo = cls._course3d_geo(summary)
        if geo is not None:
            return {"course3d": geo}
        vc = summary.get("virtual_course")
        if not isinstance(vc, dict) or not vc.get("course"):
            return {}
        from .virtual_course import load_course
        return {"course": load_course(str(vc["course"])), "course_offset_m": float(vc.get("start_offset_m") or 0.0)}

    @staticmethod
    def _decimate(dists: list[float], max_points: int) -> list[int]:
        """Indizes (aufsteigende Distanzen) im Abstand von ca. Gesamtstrecke / max_points; Ende immer dabei."""
        d0, total = dists[0], dists[-1] - dists[0]
        step = max(total / max_points, 1.0)
        keep, nxt = [], 0.0
        for i, d in enumerate(dists):
            if d - d0 >= nxt:
                keep.append(i)
                nxt = (d - d0) + step
        if keep[-1] != len(dists) - 1:
            keep.append(len(dists) - 1)
        return keep

    def track(self, user_id: str, run_id: str, max_points: int = 600, *, include_distances: bool = False) -> dict | None:
        """Gelaufene Strecke oder None, wenn der Lauf ohne Kurs aufgezeichnet wurde. Aus samples.csv (Zustand
        running), ausgedünnt.

        Virtueller Kurs: {course, start_offset_m, distance_m, points: [[lat, lon], ...]}.
        3D-Strecke (Vorrang): {kind: "course3d", coords: "local", course, name, distance_m, outline: [[x, y], ...],
        points: [[x, y], ...]} in lokalen Metern (x Ost, y Nord) der Strecke, Lage wie in der 3D-Ansicht."""
        summary = self.get(user_id, run_id)
        geo = self._course3d_geo(summary)
        opts = {} if geo is not None else self._course_options(summary)
        if geo is None and not opts:
            return None
        dists: list[float] = []
        progs: list[float | None] = []
        with open(self.samples_path(user_id, run_id), newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("state") != "running" and not (include_distances and row.get("state") == "finishing"):
                    continue
                try:
                    d = float(row.get("distance_m") or "")
                except ValueError:
                    continue
                if d == d and (not dists or d > dists[-1]):
                    dists.append(d)
                    try:
                        pr = float(row.get("course_progress_m") or "")
                    except ValueError:
                        pr = None
                    progs.append(pr if pr is not None and pr == pr else None)
        if geo is not None:
            c3 = summary["course3d"]
            routed = getattr(geo, "route", None) is not None       # Wegenetz (H11): Lage = Distanz auf der Kantenfolge
            has = any(p is not None for p in progs) and not routed
            out = {"kind": "course3d", "coords": "local", "course": geo.course_id,
                   "name": str(c3.get("name") or (summary.get("workout") or {}).get("name") or geo.course_id),
                   "start_offset_m": 0.0, "outline": geo.outline(), "closed": geo.closed, "points": []}
            if getattr(geo, "outlines", None) is not None:        # H16a: Archipel, alle Inseln der Skizze
                out["outlines"] = geo.outlines()
            if include_distances:
                out["distances_m"] = []
            if not dists:
                return out
            keep = self._decimate(dists, max_points)
            out["distance_m"] = round(dists[-1] - dists[0], 1)
            vals = [progs[i] if has and progs[i] is not None
                    else geo.progress_from_distance(dists[i] if routed else dists[i] - dists[0]) for i in keep]
            out["points"] = [[round(x, 1), round(y, 1)] for x, y in (geo.local_at(v) for v in vals)]
            if include_distances:
                out["distances_m"] = [dists[i] for i in keep]
            return out
        course, offset = opts["course"], opts["course_offset_m"]
        if not dists:
            return {"course": course.id, "start_offset_m": offset, "points": [], **({"distances_m": []} if include_distances else {})}
        d0 = dists[0]
        keep = self._decimate(dists, max_points)
        return {"course": course.id, "start_offset_m": offset, "distance_m": round(dists[-1] - d0, 1),
                "points": [[round(a, 6), round(b, 6)]
                           for a, b in (course.position_at(dists[i] - d0 + offset) for i in keep)],
                **({"distances_m": [dists[i] for i in keep]} if include_distances else {})}

    def samples_path(self, user_id: str, run_id: str) -> Path:
        """Pfad zu samples.csv (prüft ID und Existenz)."""
        p = self._run_dir(user_id, run_id) / "samples.csv"
        if not p.is_file():
            raise HistoryError(f"Lauf „{run_id}“ nicht gefunden")
        return p
