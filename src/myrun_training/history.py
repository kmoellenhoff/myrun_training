# SPDX-License-Identifier: EUPL-1.2
"""Historie: abgeschlossene und abgebrochene Trainings auf der Platte.

Ablage: <data_dir>/history/<user_id>/<JJJJMMTT_HHMMSS>_<workout_id>/ mit samples.csv und summary.json
(später activity.fit). Zeitstempel im Verzeichnisnamen: UTC. Geschrieben wird in ein temporäres
Verzeichnis, das erst am Ende umbenannt wird (atomar: entweder vollständig oder gar nicht)."""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .engine.recorder import SAMPLE_COLUMNS
from .errors import MyRunError
from .users import SLUG_RE

RUN_ID_RE = re.compile(r"^\d{8}_\d{6}_[a-z0-9_-]{1,32}(_\d{1,3})?$")


class HistoryError(MyRunError):
    """Eintrag nicht gefunden oder nicht lesbar."""


class HistoryStore:
    def __init__(self, data_dir: str | Path):
        self.dir = Path(data_dir) / "history"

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
                w = csv.DictWriter(fh, fieldnames=SAMPLE_COLUMNS)
                w.writeheader()
                for row in samples:
                    w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in SAMPLE_COLUMNS})
            (tmp / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.rename(tmp, udir / run_id)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        return run_id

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
            rows.append({"run_id": d.name, "start": s.get("start"), "workout_id": s.get("workout", {}).get("id"),
                         "workout_name": s.get("workout", {}).get("name"), "outcome": s.get("outcome"),
                         "reason": s.get("reason"), "elapsed_s": t.get("elapsed_s"),
                         "distance_m": t.get("distance_m")})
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

    def delete(self, user_id: str, run_id: str) -> None:
        d = self._run_dir(user_id, run_id)
        if not d.is_dir():
            raise HistoryError(f"Lauf „{run_id}“ nicht gefunden")
        shutil.rmtree(d)

    def samples_path(self, user_id: str, run_id: str) -> Path:
        """Pfad zu samples.csv (prüft ID und Existenz)."""
        p = self._run_dir(user_id, run_id) / "samples.csv"
        if not p.is_file():
            raise HistoryError(f"Lauf „{run_id}“ nicht gefunden")
        return p
