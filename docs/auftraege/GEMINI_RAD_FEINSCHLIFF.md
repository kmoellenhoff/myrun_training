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

- Keine neuen Befehle an Rolle oder Laufband. Grenzen und Rampen (10 W/s, 0,5 %/s) erzwingt weiter der Server.
- Laufen bleibt unverändert (Oberfläche, Snapshot, Abläufe).
- Keine Server-Änderungen in diesem Auftrag.

## Punkte

> **Änderung 04.12.2026:** Die Nutzer- und globale Leistungsgrenze entfällt (Entscheidung des Nutzers). Begrenzt wird nur
> noch auf den von der Rolle gemeldeten Leistungsbereich; `bike.max_power_w` im Snapshot ist dieser Gerätewert oder
> `null`. Die Umsetzung kommt über den Branch `claude/ohne-leistungsgrenze` nach `main`. Falls du schon begonnen hast:
> `git fetch origin && git merge origin/main`, sobald das auf `main` ist (steht in docs/STAND.md).

1. ~~Zielleistung zu Beginn~~ **entfällt** (Entscheidung des Nutzers 04.12.2026): Freies Fahren startet im
   Steigungsmodus (Widerstand nach Strecke), Workouts in ERG (Widerstand nach Workout). Das setzt Claude auf
   `claude/ohne-leistungsgrenze` um; hier nichts tun.
2. **Kopfzeile im Radtraining:** `renderLimits()` in `web/static/app.js` zeigt heute immer „Grenzen: Tempo max. … ·
   Steigung …“ (Laufband). Bei `ctx.snap.sport === "bike"` stattdessen „Rolle: bis … W“ (aus `snap.bike.max_power_w`,
   nur wenn nicht `null`) und den Steigungsbereich, falls im Snapshot vorhanden; ist beides unbekannt, nichts zum
   Laufband anzeigen. Ohne Training bzw. beim Laufen unverändert. „SIMULATOR“-Kennzeichnung bleibt.
3. **Smartphone quer im Radtraining** (844×390 und 740×360): Werkzeugleiste möglichst einzeilig (z. B. Ziel-Watt nur
   −10/+10, kurze Beschriftungen, seltene Knöpfe wie „Kamera“, Qualität, „3D aus“ in ein „Mehr“-Menü), Kreuzungswahl
   kompakter bzw. so platziert, dass sie die HUD-Kacheln (Leistung, Trittfrequenz, Tempo) nicht verdeckt. STOP-Leiste,
   Minikarte und Geist-Feld bleiben frei. Desktop/Tablet und Laufen unverändert (bestehende Playwright-Prüfungen).

## Tests und Doku

- Node-Tests für reine Logik (Kopfzeilen-Text), Verdrahtung in `tests/test_rad_ui.py`.
- `tests/rad_ui_check.mjs` erweitern: Kopfzeile im Radtraining, Smartphone quer ohne
  Überdeckung (Bounding-Boxen der Kacheln vs. Kreuzungswahl/Leiste prüfen). Screenshots `docs/img/rad_*.png` aktualisieren.
- Bestehende Prüfungen grün: `startablauf_check`, `leiste3d_check`, `workout_rest_check`, `routenrest_check`,
  `devsim_check`. Alle Tests: `uv run --extra dev python -m pytest -q -x -p no:cacheprovider`, `node --test tests/*.test.mjs`.
- Doku: docs/RAD.md, docs/BEDIENUNG.md, `docs/STAND.md` nicht ändern,
  `uv.lock` nie committen.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- (noch nichts)
