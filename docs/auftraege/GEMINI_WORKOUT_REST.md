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

- (noch nichts)
