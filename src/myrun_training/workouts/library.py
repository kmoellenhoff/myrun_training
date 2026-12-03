# SPDX-License-Identifier: EUPL-1.2
"""Workout-Bibliothek: JSON-Dateien <id>.json in einem Verzeichnis."""

from __future__ import annotations

import json
import os
from importlib import resources
from pathlib import Path

from ..users import SLUG_RE, UserProfile
from .fit import import_fit
from .model import Repeat, Workout, WorkoutError, resolve, summary
from .zwo import MAX_BYTES, ZwoError, export_zwo, import_zwo


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Ungültige JSON-Zahl: {value}")


def parse_workout(data: bytes, filename: str, *, allow_non_run: bool = False) -> tuple[Workout, list[str]]:
    if len(data) > MAX_BYTES:
        raise WorkoutError(f"Workout-Datei zu groß (höchstens {MAX_BYTES} Bytes)")
    suffix = Path(filename).suffix.lower()
    if suffix == ".fit":
        return import_fit(data, filename)
    if suffix == ".json":
        try:
            payload = json.loads(data, parse_constant=_reject_json_constant)
        except (ValueError, RecursionError):
            raise WorkoutError("Workout-Datei enthält kein gültiges JSON.") from None
        return Workout.from_dict(payload), []
    return import_zwo(data, filename, allow_non_run=allow_non_run)


def default_examples_dir() -> Path:
    """Beispiel-Workouts als Paketdaten (`myrun_training/examples/workouts`), auch im installierten Wheel."""
    return Path(str(resources.files("myrun_training") / "examples" / "workouts"))


class WorkoutLibrary:
    def __init__(self, workouts_dir: str | Path):
        self.dir = Path(workouts_dir)

    def _path(self, workout_id: str) -> Path:
        if not isinstance(workout_id, str) or not SLUG_RE.match(workout_id):
            raise WorkoutError("Workout-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        return self.dir / f"{workout_id}.json"

    def exists(self, workout_id: str) -> bool:
        return self._path(workout_id).is_file()

    def get(self, workout_id: str) -> Workout:
        path = self._path(workout_id)
        if not path.is_file():
            raise WorkoutError(f"Workout „{workout_id}“ nicht gefunden")
        try:
            return Workout.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError) as e:
            raise WorkoutError(f"Workout-Datei {path.name} nicht lesbar: {e}") from e

    def save(self, workout: Workout, overwrite: bool = False) -> None:
        workout.validate()
        path = self._path(workout.id)
        if path.exists() and not overwrite:
            raise WorkoutError(f"Workout „{workout.id}“ existiert bereits (überschreiben nur ausdrücklich)")
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(workout.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def delete(self, workout_id: str) -> None:
        path = self._path(workout_id)
        if not path.is_file():
            raise WorkoutError(f"Workout „{workout_id}“ nicht gefunden")
        path.unlink()

    def list(self, user: UserProfile | None = None) -> list[dict]:
        """Übersicht; mit Nutzer inkl. geschätzter Dauer/Distanz (Referenz 100 % = seine 10-km-Pace)."""
        out = []
        if not self.dir.is_dir():
            return out
        for p in sorted(self.dir.glob("*.json")):
            if not SLUG_RE.match(p.stem):
                continue
            try:
                w = self.get(p.stem)
            except WorkoutError as e:
                out.append({"id": p.stem, "name": p.stem, "tags": [], "error": str(e)})
                continue
            entry = {"id": w.id, "name": w.name, "tags": list(w.tags), "sport": w.sport,
                     "blocks": len(w.blocks),
                     "segments": sum(len(b.segments) * b.count if isinstance(b, Repeat) else 1 for b in w.blocks),
                     "est_duration_s": None, "est_distance_m": None}
            if user is not None:
                try:
                    s = summary(resolve(w, user))
                    entry["est_duration_s"], entry["est_distance_m"] = s["total_est_duration_s"], s["total_est_distance_m"]
                except WorkoutError as e:
                    entry["error"] = str(e)
            out.append(entry)
        return out

    def import_zwo_file(self, source: str | Path | bytes, filename: str | None = None, overwrite: bool = False,
                        allow_non_run: bool = False) -> tuple[Workout, list[str]]:
        if isinstance(source, (bytes, bytearray)):
            data, fname = bytes(source), filename or ""
        else:
            path = Path(source)
            fname = filename or path.name
            try:
                if path.stat().st_size > MAX_BYTES:
                    raise ZwoError(f"ZWO-Datei zu groß (höchstens {MAX_BYTES} Bytes)")
                data = path.read_bytes()
            except OSError as e:
                raise ZwoError(f"Datei nicht lesbar: {e}") from e
        w, warns = import_zwo(data, fname, allow_non_run=allow_non_run)
        self.save(w, overwrite=overwrite)
        return w, warns

    def import_file(self, source: str | Path, overwrite: bool = False,
                    allow_non_run: bool = False) -> tuple[Workout, list[str]]:
        path = Path(source)
        try:
            with path.open("rb") as file:
                data = file.read(MAX_BYTES + 1)
        except OSError as e:
            raise WorkoutError(f"Datei nicht lesbar: {e}") from e
        workout, warnings = parse_workout(data, path.name, allow_non_run=allow_non_run)
        self.save(workout, overwrite=overwrite)
        return workout, warnings

    def export_zwo(self, workout_id: str, user: UserProfile | None = None) -> tuple[str, list[str]]:
        return export_zwo(self.get(workout_id), user)

    def ensure_examples(self, examples_dir: str | Path) -> int:
        """Kopiert Beispiel-Workouts (*.json) in eine leere Bibliothek; liefert die Anzahl."""
        src = Path(examples_dir)
        if not src.is_dir() or (self.dir.is_dir() and any(self.dir.glob("*.json"))):
            return 0
        n = 0
        for p in sorted(src.glob("*.json")):
            try:
                w = Workout.from_dict(json.loads(p.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError, WorkoutError):
                continue
            self.save(w)
            n += 1
        return n
