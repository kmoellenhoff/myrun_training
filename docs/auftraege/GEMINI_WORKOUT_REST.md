# Auftrag für Google Antigravity (Gemini): Workout-Schritte und Restdauer

**Branch:** `gemini/workout-rest` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/ENGINE.md](../ENGINE.md),
[docs/WEB_UI.md](../WEB_UI.md).

Reine Anzeige: **keine** Änderung an Befehlen ans Laufband, an Sicherheitslogik oder am Ablauf der Engine.

## Wunsch des Nutzers (03.12.2026)

Bei einem Workout in der 3D-Ansicht und auf der Live-Seite sehen:

1. **Die einzelnen Schritte:** aktueller Schritt (Name, Restdauer bzw. Rest-m, Fortschritt) und die nächsten 2–3 Schritte
   kompakt (Name, Dauer bzw. Distanz, Tempo/Pace und Steigung laut Plan).
2. **Restdauer des aktuellen Schritts** (gibt es schon: `current_step.remaining_s` / `remaining_m`).
3. **Gesamt-Restdauer des Workouts:**
   - nur Zeitschritte → Restzeit („noch 32:10“),
   - nur Distanzschritte → Rest-km („noch 4,3 km“),
   - **gemischt** → Restzeit; Distanzschritte über ihr Plantempo in Zeit umgerechnet (mit Nutzer-Referenzpace und
     Prozentangaben wie die Engine es tut, gekappt auf die wirksame Tempogrenze), Anzeige mit „ca.“ davor.
   - Wiederholungsblöcke korrekt mitzählen. „Strecke ablaufen“ (`course_walk`) zeigt das nicht (offen, ohne Ende).

## Umsetzung

- **Server:** neues Snapshot-Feld, z. B. `workout_remaining = {"s": …, "m": …, "basis": "time"|"distance"|"mixed",
  "approx": bool}` in `engine/runner.py` (`snapshot()`), berechnet aus den geplanten Schritten (`self.steps`), dem
  Fortschritt im aktuellen Schritt und den Tempozielen (vorhandene Hilfsfunktionen für Ziel-Tempo und Grenzen nutzen, nicht
  neu erfinden). Ebenso eine kompakte Liste der nächsten Schritte (`upcoming_steps`, höchstens 3), falls `next_step`
  nicht reicht. Nur lesen, keine Seiteneffekte; billig genug für jeden Snapshot (1 Hz).
- **3D-Ansicht:** Intervall-Feld in `web/static/3d/hud.js` (`createHud`, Abschnitt `interval`) um die Schrittliste und
  die Gesamt-Restdauer erweitern; kompakt, gut lesbar, auf Smartphone quer nicht zu hoch (ggf. nur nächster Schritt).
  Nur diesen Bereich von `hud.js`/`hud.css` ändern (Transparenz, Statusanzeigen und Leiste macht ein anderer Branch).
- **Live-Seite:** `web/static/pages/live.js` – Schrittliste und Gesamt-Restdauer bei der vorhandenen Schrittanzeige
  (`stepbox`).
- Zahlenformat deutsch (`util.js`: `num`, `dur`, `km`).

## Tests

- Server (pytest): Restdauer für reine Zeit-, reine Distanz- und gemischte Workouts, mit Wiederholungen, mitten im
  Schritt, nach „Überspringen“, mit gekapptem Tempo (Tempogrenze), Pause (Restzeit bleibt stehen), `course_walk` ohne Feld.
- Oberfläche: Node-Test für Formatierung bzw. Playwright-Sichtprüfung mit Simulator (Muster `tests/bots_check.mjs`),
  Screenshots `docs/img/workout_rest_*.png`.
- Alle bestehenden Tests grün.

## Doku

docs/ENGINE.md und docs/WEB_API.md (Snapshot-Feld), docs/WEB_UI.md / docs/BEDIENUNG.md (Anzeige).

## Fortschritt (vom Bearbeiter gepflegt)

- **Erledigt:**
  - **Server (`src/myrun_training/engine/runner.py`):** rein lesende Snapshot-Felder `workout_remaining` (`{"s", "m", "basis": "time"|"distance"|"mixed", "approx"}`) und `upcoming_steps` (höchstens 3 kommende Schritte, inkl. `repeat_index`/`repeat_count` bei Wiederholungsblöcken). Berechnet aus `self.steps`, aktuellem Schrittfortschritt und über `self._effective_speed(...)` auf wirksame Grenzen gekappten Plantempi (inkl. Rampen und `hold`). Im Leerlauf, nach Trainingsende und bei `course_walk` entfällt `workout_remaining` und `upcoming_steps` ist `[]`. Keine Änderung an Befehlen, Whitelist, `SafetyGuard` oder Engine-Ablauf.
  - **Formatierung (`src/myrun_training/web/static/workout-steps.js`):** reines ES-Modul (nur `util.js`, deutsches Zahlenformat, kein DOM/Netz/API) für `formatWorkoutRemaining`, `formatStepLabel`, `formatStepAmount`, `formatStepSpeed`, `formatStepIncline`, `formatUpcomingStep` und `selectUpcomingSteps`.
  - **3D-Ansicht (`src/myrun_training/web/static/3d/hud.js`, `hud.css`):** ausschließlich der `interval`-Abschnitt um Gesamt-Restdauer (`Gesamt noch …`) und kompakte Schrittliste (bis zu 3 nächste Schritte mit Name, Dauer/Distanz, Tempo/Pace, Steigung) erweitert; auf Smartphone quer (`max-height: 500px`) nur der nächste Schritt sichtbar. Transparenz, Statusanzeigen und Werkzeugleiste unberührt (Abgrenzung zu `gemini/3d-leiste`).
  - **Live-Seite (`src/myrun_training/web/static/pages/live.js`, `style.css`):** `stepbox` um Schritt-Restdauer, Gesamt-Restdauer und Liste der nächsten bis zu 3 Schritte erweitert; Unterzeile der Distanz-Kachel (`R.dists`) konsistent umgestellt; bei `course_walk` ausgeblendet.
  - **Tests & Sichtprüfung:**
    - `tests/test_workout_rest.py`: 14 Tests (Server-Tests für reine Zeit, reine Distanz, gemischt mit `pace_pct`, Wiederholungsblöcke, mitten im Schritt, `skip`, gekapptes Tempo global & Nutzer, Rampe & `hold`, `hold` als erster Schritt + gekappte Distanz-Rampe, Pause, `course_walk`, Whitelist sowie Node-Test-Wrapper und Asset-/Verdrahtungsprüfung).
    - `tests/workout_rest.test.mjs`: 7 Node-Tests für die gesamte Formatierungslogik.
    - `tests/workout_rest_check.mjs`: Playwright-Sichtprüfung mit Simulator (gemischtes Workout mit Wiederholung in 3D 1280×720, 3D Smartphone quer 844×390 und Live 1280×800; reines Distanz-Workout `noch 4,3 km`; `course_walk`-Gegenprüfung; 0 Konsolen-/Seitenfehler).
    - Screenshots (Simulator, Testdaten): `docs/img/workout_rest_3d_desktop.png`, `docs/img/workout_rest_3d_phone.png`, `docs/img/workout_rest_live.png`.
  - **Dokumentation:** `docs/ENGINE.md`, `docs/WEB_API.md`, `docs/WEB_UI.md`, `docs/BEDIENUNG.md` aktualisiert (`docs/STAND.md` auf dem Branch unverändert).
- **Abweichungen / Hinweise:**
  - Bei reinen Distanz-Workouts unter 1000 m zeigt `formatWorkoutRemaining` metergenau `noch <m> m` statt `noch 0,0 km`; ab 1000 m `noch X,X km` (z. B. `noch 4,3 km`).
  - Bei gemischten Workouts wechselt `workout_remaining.approx` auf `false`, sobald alle offenen Restschritte reine Zeitschritte sind (z. B. im abschließenden Auslaufen).
- **Testergebnisse:**
  - Vollständige `pytest`-Suite (`uv run --extra dev python -m pytest -q -x -p no:cacheprovider`, ohne `uv.lock`): **1370 passed, 31 skipped**; Nachtest inkl. zusätzlichem Randfalltest (`test_workout_rest.py`, `test_hud_static.py`, `test_web_ui.py`): **77 passed** (insgesamt 1371 Tests).
  - Node-Tests (`node --test tests/*.test.mjs`): **39/39 passed**.
  - Playwright-Sichtprüfung (`tests/workout_rest_check.mjs`): **OK**, 0 Konsolen-/Seitenfehler.
  - Unabhängiges Abschluss-Review (Code, Sicherheit, Konfliktgrenzen zu `gemini/3d-leiste`, Doku-Links, Datenschutz): **Freigabe**.
- **Offen:**
  - Nichts – bereit zur Prüfung und zum Merge durch Claude.


