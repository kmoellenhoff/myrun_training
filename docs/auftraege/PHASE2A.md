# Auftrag Phase 2a: Workout-Modell, ZWO, Bibliothek, Nutzerprofile

Status: siehe [../STAND.md](../STAND.md). Keine BLE-Abhängigkeit. `python -m pytest -q` muss am Ende
komplett grün sein (inkl. aller bestehenden Tests). Bestehende Dateien nur ändern, wo verlangt
(config.py, cli.py, pyproject.toml).

## src/myrun_training/users.py
- `REFERENCE_KEYS = ("mile", "5k", "10k", "half", "marathon")` mit deutschen Anzeigenamen
  („1 Meile“, „5 km“, „10 km“, „Halbmarathon“, „Marathon“).
- `@dataclass UserProfile`: `id` (Slug a-z0-9_-, 1–32 Zeichen), `name`,
  `ref_paces_s_per_km: dict[str, float]` (mindestens „10k“ Pflicht), `max_speed_kmh: float|None`,
  `max_incline_pct: float|None`, `hr_max: int|None`, `garmin: GarminSettings`
  (`upload_enabled=False`, `device=""` (Gerät für Fit File Faker), `serial_number: int|None`),
  `hr_sensor: HrSensorSettings` (`address=""`, `name=""`, Phase 4). **Keine Zugangsdaten im Profil.**
- Hilfen: `parse_pace("4:30") -> 270.0` (auch „4:30 min/km“), `format_pace`, `pace_to_speed_kmh`,
  `speed_to_pace`, `UserProfile.reference_speed_kmh(key="10k")`. Validierung: Pace 2:00–15:00 min/km,
  max_speed 1–25, max_incline 0–15, hr_max 100–230.
- `UserStore(data_dir)`: `<data_dir>/users/<id>.json`, atomar schreiben (tmp + os.replace),
  `list/get/save/delete/exists`. Beliebig viele Nutzer.

## src/myrun_training/workouts/model.py
Eigenes JSON (`"format": "myrun_training.workout", "version": 1`):
- `Segment`: `label`, genau eines von `duration_s`/`distance_m` (> 0), `speed_mode` ∈
  {pace_pct, absolute, hold}; pace_pct: `pace_pct_start/end` (Prozent der Referenz**geschwindigkeit**);
  absolute: `speed_kmh_start/end`; hold: kein Sollwert (ZWO FreeRide/MaxEffort);
  `incline_pct_start/end` (Standard 0), `reference` (Standard "10k"), `messages: [{offset_s, text}]`.
- `Repeat`: `count` (1–100), `segments` (nicht verschachtelt).
- `Workout`: `id`, `name`, `description`, `author`, `tags`, `blocks`, `source`.
- `to_dict/from_dict` mit Validierung (`WorkoutError`, deutsche Meldungen mit Pfad).
  Plausibilität: pace_pct 30–200, speed 0,8–25, incline -3..15 (echte Grenzen: SafetyGuard).
- `resolve(workout, user, use_reference_keys=False) -> list[ResolvedStep]` (Repeats ausgerollt; Felder
  index, label, block_index, repeat_index/repeat_count, duration_s, distance_m, speed_start/end_kmh
  (None bei hold), incline_start/end_pct, messages, est_duration_s, est_distance_m). Standard: immer
  10-km-Referenz („zunächst wird die 10-km-Pace genutzt“), gespeicherte `reference` bleibt erhalten.
- `summary(steps)`, `profile_points(steps)` für die Profilgrafik.

## src/myrun_training/workouts/zwo.py
Siehe docs/ZWO.md (Quellen: h4l/zwift-workout-file-reference, zwiftinsider „create run workouts“,
nene.github.io/2021/01/14/zwo-sucks, Zwift-Forum zu Steigung). sportType ohne Groß/Klein, Bike ablehnen
(Option `allow_non_run`). Duration = Sekunden. SteadyState → pace_pct = Power×100; Warmup/Cooldown/Ramp →
linear PowerLow→PowerHigh; IntervalsT → Repeat mit „An“/„Aus“; FreeRide/MaxEffort → hold mit Warnung;
textevent → messages; `pace` 0..4 → mile/5k/10k/half/marathon. Unbekanntes → Warnung.
**Sicher parsen mit defusedxml**, Dateigröße ≤ 1 MB. `import_zwo(data, filename) -> (Workout, warnings)`,
`export_zwo(workout, user|None) -> (xml, warnings)` (Steigung geht verloren → Warnung; Distanz → Zeit
mit Warnung; absolute Tempi brauchen Nutzer-Referenz). Round-Trip-Test.

## src/myrun_training/workouts/library.py
`WorkoutLibrary(workouts_dir)`: `<id>.json`, list/get/save (atomar, overwrite-Option)/delete,
`import_zwo_file`, `export_zwo`, `ensure_examples(examples_dir)`. Repo-Ordner `workouts/` mit
3 Beispielen (Einlaufen, Intervalle 5×3 min, Distanz-Test 3 km) und `workouts/zwo/beispiel_intervalle.zwo`
(selbst geschrieben).

## CLI
`users list|add|show|delete`, `workouts list|show|import|export` (siehe `myrun-training -h`).

## Tests
test_users.py, test_workout_model.py, test_zwo.py (inkl. Entity-Angriff abgelehnt), test_library.py,
test_cli_workouts.py.
