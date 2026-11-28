# Auftrag Phase 2b: Ablaufsteuerung (TrainingEngine), Aufzeichnung, Historie

Voraussetzung: Phase 1 (BLE-Kern) und Phase 2a (Modell, Nutzer) fertig. Laufband-API:
`src/myrun_training/ble/treadmill.py` (`MyRunTreadmill`: connect, prepare, start, set_speed,
set_incline, stop, telemetry, subscribe, add_listener, believed_running, read_errorlog,
new_errorlog_entries, time_scale). Ereignisse des Laufbands: fault, connection_lost, reconnected,
reconnect_failed, limited, auto_stop, stop_failed, safety_key, status_stale, status_ok.

Sicherheitsregeln aus CLAUDE.md gelten. Alle Tempo-/Steigungsbefehle gehen über die Laufband-API
(dort SafetyGuard + Whitelist) – die Engine sendet nie selbst etwas an BLE.

## src/myrun_training/engine/runner.py – TrainingEngine
- Konstruktor: `treadmill`, `guard` (SafetyGuard), `clock=time.monotonic`, `time_scale=1.0`
  (gleicher Faktor wie Laufband/Simulator; Trainingszeit = Echtzeit × time_scale),
  `ramp_step_s=5.0`, `ramp_min_delta_kmh=0.1`, `tick_s=0.5`.
- Zustände (`EngineState`): `idle`, `ready` (Workout + Nutzer geladen, Laufband vorbereitet),
  `starting`, `running`, `pausing`, `paused`, `resuming`, `connection_lost`, `finishing`,
  `finished`, `aborted`.
- `load(workout, user)`: `resolve()` aus Phase 2a, Nutzergrenzen in den Guard (`set_user_limits`).
- `async prepare()`: verbinden falls nötig, `treadmill.prepare()`; nicht bereit (Fault, falscher
  Zustand) → Meldung, Zustand bleibt `idle`. Fehlerspeicher-Start im Ergebnis vermerken.
- `async start()`: nur aus `ready`; `treadmill.start()`; dann Schritt 1. Läuft als eigene
  asyncio-Task (`_run_loop`), unabhängig von UI-Verbindungen.
- Schrittausführung:
  - Zeit-Schritte: Fortschritt = Trainingszeit im Zustand `running` (Pausen zählen nicht).
  - Distanz-Schritte: Fortschritt = Distanz seit Schrittbeginn; Distanz = Integral von
    `speed_meas_kmh` über die Zeit (glatt), bei jedem neuen `distance_m` des Geräts auf dessen
    Zuwachs korrigiert (Gerät = Referenz).
  - Tempo: konstant → einmal setzen; Rampe → alle `ramp_step_s` bzw. bei ≥ `ramp_min_delta_kmh`
    Änderung neu setzen; hold → nichts senden.
  - Steigung: erst senden, wenn das Band läuft (`InclineNotAllowed` abfangen, im nächsten Tick neu
    versuchen); Rampe analog zum Tempo.
  - `limited`-Ereignisse (z. B. Phase-0-Sperre) als Hinweis im Snapshot anzeigen, Training läuft weiter.
  - Am Ende des letzten Schritts: `finishing` → `treadmill.stop()` (setzt Steigung zuerst auf 0)
    → `finished`.
- Bedienung (alle async, im falschen Zustand → `EngineError` mit deutscher Meldung):
  - `pause()`: Pause = **STOP (08 01)**, denn nur dieser Befehl ist belegt (kein FTMS-Pause 08 02!).
    Zustand `pausing` → `paused`, Zeit angehalten.
  - `resume()`: warten, bis das Band steht und der Zustand `QSWaitForStart*` ist (Timeout 30 s,
    Meldung), dann `treadmill.start()` und Soll-Tempo/Steigung des aktuellen Schritts neu setzen.
  - `skip()`: nächster Schritt (im letzten Schritt = Ende wie oben).
  - `adjust_speed(delta_kmh)` (±0,1 km/h je Druck) und `adjust_incline(delta_pct)` (±0,5 %):
    manueller Versatz für den **aktuellen Schritt**, wird beim Schrittwechsel zurückgesetzt;
    Werte laufen durch die Laufband-API (Grenzen).
  - `stop()`: Nutzer-STOP jederzeit → `finishing` → `treadmill.stop()` → `aborted`
    (Ergebnis „vom Nutzer beendet“).
- Sicherheitsreaktionen:
  - `fault` → sofort `treadmill.stop()`, Zustand `aborted`, Alarm.
  - `safety_key` → `aborted`, Alarm („Sicherheitsschlüssel gezogen“).
  - `connection_lost` → Zustand `connection_lost`, Zeit angehalten, Alarm. Das Laufband verbindet
    sich selbst neu und stoppt ein laufendes Band (vorläufige Regel). Nach `reconnected` → `paused`
    (Nutzer kann fortsetzen); **kein automatisches Weiterlaufen**.
  - `reconnect_failed` → Alarm bleibt sichtbar („Band physisch prüfen, Not-Stopp-Schlüssel“).
  - `status_stale` im Zustand `running` → Watchdog: `treadmill.stop()` versuchen (FTMS ist
    unabhängig vom Textkanal), Zustand `paused`, Alarm. `status_ok` löscht nur den Alarm.
  - Ausnahme in `_run_loop` → `treadmill.stop()` versuchen, `aborted`, Fehler protokollieren.
- `snapshot() -> dict` (JSON-fähig, für UI/WebSocket): state, user {id,name}, workout {id,name},
  step_index, step_count, current_step (label, Ziel-Tempo km/h + Pace, Steigung, Rest s bzw. m,
  Fortschritt 0..1, messages), next_step (kurz), elapsed_s, remaining_est_s, distance_m,
  telemetry (aus Laufband), hr (None bis Phase 4), alarms (Liste {kind, message, t, active}),
  hints, profile (profile_points), manual_offsets. `subscribe()` → Queue mit Snapshots (≈ 1/s und
  bei Zustandswechsel), `unsubscribe()`.

## src/myrun_training/engine/recorder.py
- Jede Sekunde Trainingszeit (bzw. jeder Tick, ausgedünnt auf 1 Hz) ein Sample: elapsed_s, wallclock
  (ISO, UTC), state, step_index, speed_set_kmh, speed_meas_kmh, incline_set_pct, incline_meas_pct,
  distance_m, hr_bpm (None), connected.
- Runden je Schritt (`Lap`): index, label, start/end elapsed, Dauer, Distanz, mittleres Tempo,
  mittlere/max. HF (später), Ergebnis (fertig/übersprungen/abgebrochen).
- Ereignisliste (Zustandswechsel, Alarme, manuelle Eingriffe) mit Zeit.

## src/myrun_training/history.py
- Ablage: `<data_dir>/history/<user_id>/<JJJJMMTT_HHMMSS>_<workout_id>/` mit `samples.csv`,
  `summary.json` (Workout-Kopie, Nutzer-id, Start/Ende, Ergebnis finished/aborted + Grund, Summen,
  Runden, Ereignisse, neue Fehlerspeicher-Einträge, Software-Version, Phase-0-Sperre aktiv?),
  später `activity.fit` (Phase 5). Atomar schreiben.
- Die Engine speichert beim Übergang nach `finished`/`aborted` automatisch (auch nach Abbruch).
- `HistoryStore`: `list(user_id)` (neueste zuerst, Kurzinfos), `get(user_id, run_id)`,
  `delete(user_id, run_id)`.

## CLI
- `train --user ID --workout ID [--sim] [--yes]`: lädt, bereitet vor, Sicherheitshinweis +
  Bestätigung, startet, jede Sekunde eine Statuszeile (Schritt n/m, Label, Rest, Soll/Ist, Pace,
  Steigung, Distanz, Alarme). Eingaben (Zeile + Enter): `p` Pause/Fortsetzen, `n` nächster Schritt,
  `+`/`-` Tempo, `u`/`d` Steigung, `s` oder leere Zeile = STOP. Strg+C/EOF/Ausnahme → STOP.
- `history list --user ID`, `history show --user ID RUN_ID`.

## Tests (Simulator, Zeitraffer z. B. 50, byte_delay 0, kurze Workouts von wenigen Sekunden)
- vollständiger Ablauf (konstant, Rampe, Repeat, Distanz-Schritt) → finished, Runden korrekt,
  Historie gespeichert; Phase-0-Sperre begrenzt und meldet `limited`;
- Steigung erst nach Anlauf gesendet; Ende: Steigung 0 vor STOP (Reihenfolge der Sim-Writes);
- pause/resume (STOP, Warten auf QSWaitForStart*, START, Tempo neu); skip; adjust ± mit Rücksetzen
  beim Schrittwechsel und Begrenzung;
- fault → aborted + STOP; safety_key; connection_lost → reconnected → paused, kein Auto-Weiterlauf;
  status_stale (Sim `inject_text_silence`) → STOP + paused;
- Nutzer-STOP → aborted, Historie mit Grund;
- kein Payload außerhalb der Whitelist (Sim-Write-Protokoll).
- CLI `train --sim --yes` mit kurzem Workout → Rückgabewert 0.
