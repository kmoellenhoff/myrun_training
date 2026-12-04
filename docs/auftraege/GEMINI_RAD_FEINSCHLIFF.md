# Auftrag für Google Antigravity (Gemini): Rad-Feinschliff (Folgeauftrag zur Rad-Oberfläche)

**Branch:** `gemini/rad-feinschliff` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen, ebenso [CLAUDE.md](../../CLAUDE.md) (Regeln „Smarttrainer“), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/RAD.md](../RAD.md), [GEMINI_RAD_UI.md](GEMINI_RAD_UI.md) (dein vorheriger Auftrag, gemergt). Kleiner Auftrag (ca. ½ Tag).
Falls Gemini nicht verfügbar ist, übernimmt Codex denselben Auftrag auf demselben Branch.

## Sehr oft committen und pushen

Nach jedem Punkt committen und sofort pushen (`git push -u origin gemini/rad-feinschliff`), spätestens alle 15–20 Minuten.
Jeder Commit lauffähig, Tests grün. Abschnitt „Fortschritt“ unten bei jedem Commit pflegen. Bei Push-Fehler:
`git bundle create ../gemini-rad-feinschliff.bundle origin/main..HEAD` und im Fortschritt vermerken.

## Sicherheit (verbindlich)

- Keine neuen Befehle an Rolle oder Laufband. Grenzen und Rampen (10 W/s, 0,5 %/s) erzwingt weiter der Server; der
  Startwert in Punkt 1 läuft durch dieselbe Begrenzung (`BikeTrainingEngine._bounds()`, nur Gerätebereich) und dieselbe Rampe.
- Laufen bleibt unverändert (Oberfläche, Snapshot, Abläufe).
- **Ausnahme Server (nur Punkt 1):** Du darfst in `engine/bike.py` und den Lade-Endpunkten (`web/api.py`) genau das hier
  beschriebene optionale Feld ergänzen, mit Tests. Sonst keine Server-Änderung.

## Punkte

> **Änderung 04.12.2026:** Die Nutzer- und globale Leistungsgrenze entfällt (Entscheidung des Nutzers). Begrenzt wird nur
> noch auf den von der Rolle gemeldeten Leistungsbereich; `bike.max_power_w` im Snapshot ist dieser Gerätewert oder
> `null`. Die Umsetzung kommt über den Branch `claude/ohne-leistungsgrenze` nach `main`. Falls du schon begonnen hast:
> `git fetch origin && git merge origin/main`, sobald das auf `main` ist (steht in docs/STAND.md).

1. **Zielleistung zu Beginn beim freien Fahren (ERG):** Heute startet freies Fahren mit Ziel 0 W.
   - Server: Beim Laden eines freien Radtrainings (`POST /api/training/load_course` mit `"sport": "bike"`) optional
     `"target_power_w"` (Zahl ≥ 0; 400 bei ungültig). Ohne Angabe: 50 % der FTP auf 5 W gerundet, ohne FTP 100 W.
     Begrenzt wie `set_target_power` (nur der Gerätebereich der Rolle, sobald bekannt). Snapshot `bike.target_power_w`
     zeigt den Wert schon im Zustand „bereit“. Workouts (% FTP) unverändert.
   - Oberfläche: Im Startablauf (freies Fahren, Schritt 3 oder 5) Feld „Zielleistung zu Beginn (W)“, vorbelegt mit dem
     Standardwert; wird beim Laden mitgeschickt. Während der Fahrt wie bisher −/+.
   - Tests: Standard mit/ohne FTP, eigene Angabe, Begrenzung auf den Gerätebereich, ungültige Werte, Rampe ab Start
     (erster gesendeter Wert steigt sanft), Lauf-Laden unverändert.
2. **Kopfzeile im Radtraining:** `renderLimits()` in `web/static/app.js` zeigt heute immer „Grenzen: Tempo max. … ·
   Steigung …“ (Laufband). Bei `ctx.snap.sport === "bike"` stattdessen „Rolle: bis … W“ (aus `snap.bike.max_power_w`,
   nur wenn nicht `null`) und den Steigungsbereich, falls im Snapshot vorhanden; ist beides unbekannt, nichts zum
   Laufband anzeigen. Ohne Training bzw. beim Laufen unverändert. „SIMULATOR“-Kennzeichnung bleibt.
3. **Smartphone quer im Radtraining** (844×390 und 740×360): Werkzeugleiste möglichst einzeilig (z. B. Ziel-Watt nur
   −10/+10, kurze Beschriftungen, seltene Knöpfe wie „Kamera“, Qualität, „3D aus“ in ein „Mehr“-Menü), Kreuzungswahl
   kompakter bzw. so platziert, dass sie die HUD-Kacheln (Leistung, Trittfrequenz, Tempo) nicht verdeckt. STOP-Leiste,
   Minikarte und Geist-Feld bleiben frei. Desktop/Tablet und Laufen unverändert (bestehende Playwright-Prüfungen).

## Tests und Doku

- pytest für Punkt 1 (Muster `tests/test_bike_api_integration.py`, `tests/test_bike_engine.py`), Node-Tests für reine Logik
  (Standardwert, Kopfzeilen-Text), Verdrahtung in `tests/test_rad_ui.py`.
- `tests/rad_ui_check.mjs` erweitern: Zielleistung zu Beginn im Startablauf, Kopfzeile im Radtraining, Smartphone quer ohne
  Überdeckung (Bounding-Boxen der Kacheln vs. Kreuzungswahl/Leiste prüfen). Screenshots `docs/img/rad_*.png` aktualisieren.
- Bestehende Prüfungen grün: `startablauf_check`, `leiste3d_check`, `workout_rest_check`, `routenrest_check`,
  `devsim_check`. Alle Tests: `uv run --extra dev python -m pytest -q -x -p no:cacheprovider`, `node --test tests/*.test.mjs`.
- Doku: docs/RAD.md, docs/BEDIENUNG.md, docs/WEB_API.md (Feld `target_power_w`). `docs/STAND.md` nicht ändern,
  `uv.lock` nie committen.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- (noch nichts)
