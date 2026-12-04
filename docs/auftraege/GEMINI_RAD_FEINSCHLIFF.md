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

- **Commit 1 (erledigt – Punkt 2: Kopfzeile im Radtraining):**
  - **Punkt 1 (entfällt laut Nachtrag 04.12.2026):** Keine Server-/UI-Änderung zur Startleistung vorgenommen.
  - **Punkt 2 umgesetzt:**
    - [bike-ui-model.js](../../src/myrun_training/web/static/bike-ui-model.js): Reine Hilfsfunktionen `bikeHeaderLimits(snap)` und `formatBikeHeaderLimits(snap)` ergänzt; lesen Leistungsgrenze (`max_power_w`) und optionalen Steigungsbereich ausschließlich aus `snap.bike`, nie aus Laufband-`limits`.
    - [app.js](../../src/myrun_training/web/static/app.js): `renderLimits()` zeigt bei `ctx.snap.sport === "bike"` „Rolle: bis … W“ bzw. den Steigungsbereich aus `snap.bike` (und blendet nichts Laufbandbezogenes ein, falls beide fehlen). Leerlauf, Laufen und die „SIMULATOR“-Kennzeichnung bleiben unverändert.
    - Tests in [rad_ui.test.mjs](../../tests/rad_ui.test.mjs) und [test_rad_ui.py](../../tests/test_rad_ui.py) (`test_bike_header_limits_wiring`) ergänzt.
  - **Testergebnis:** `node --check` OK; `node --test tests/*.test.mjs` `111 pass / 0 fail`; `.venv/bin/python -m pytest -q -x -p no:cacheprovider tests/test_rad_ui.py tests/test_web_ui.py tests/test_leiste3d.py` `81 passed`.
- **Commit 2 (erledigt – Punkt 3: Smartphone quer im Radtraining):**
  - [bike-ui-model.js](../../src/myrun_training/web/static/bike-ui-model.js): Reine Funktion `isCompactBikeToolbar({ sport, width, height })` ergänzt.
  - [bike-controls-ui.js](../../src/myrun_training/web/static/bike-controls-ui.js): Watt-Tasten mit `.bike-step-large` (±10 W) und `.bike-step-small` (±5 W) ausgezeichnet.
  - [pages/scene3d.js](../../src/myrun_training/web/static/pages/scene3d.js): Klassen `.s3d-bike` und `.s3d-bike-compact`, responsives **`Mehr`**-Menü (nimmt bei kompakter Smartphone-Radleiste Kamera, Qualität, Mitläufer, Klang, Sprüche, FPS-Status und „3D aus“ auf und legt sie bei Desktop/Tablet/Laufen unverändert zurück) sowie `resize`-Nachführung ergänzt.
  - [style.css](../../src/myrun_training/web/static/style.css) & [3d/hud.css](../../src/myrun_training/web/static/3d/hud.css): einzeilige Leiste im Smartphone-Querformat (Ziel-Watt nur −10/+10), kompakte Kopfleiste auf Rad-3D-Ansicht sowie überdeckungsfreie Anordnung von HUD-Kacheln, Kreuzungswahl, Geist-Feld, Minikarte und Leiste (strikt begrenzt auf `.s3d-bike` / `.s3d-bike-compact`; Laufen und Desktop/Tablet unverändert); Kindkombinator `.s3d-tools > label` korrigiert.
  - Tests in [rad_ui.test.mjs](../../tests/rad_ui.test.mjs) (`isCompactBikeToolbar`) und [test_rad_ui.py](../../tests/test_rad_ui.py) (`test_bike_phone_landscape_toolbar_and_layout_wiring`) ergänzt.
  - **Testergebnis:** `node --check` OK; `node --test tests/*.test.mjs` `112 pass / 0 fail`; `.venv/bin/python -m pytest -q -x -p no:cacheprovider tests/test_rad_ui.py tests/test_leiste3d.py tests/test_web_ui.py` `82 passed`.
- **Commit 3 (erledigt – Playwright-Prüfungen, Screenshots & CSS-Feinschliff):**
  - [style.css](../../src/myrun_training/web/static/style.css): `white-space: normal` für `.s3d-more-panel` sowie Nav-Schriftanpassung für `740 px` (Rad-3D-Ansicht).
  - [rad_ui_check.mjs](../../tests/rad_ui_check.mjs): Kopfzeilen-Prüfungen (Leerlauf, Rad Schritt 5 / 3D ERG & Steigung / Live, Laufen), Überprüfung auf Desktop ohne „Mehr“-Menü sowie Smartphone-Querformat `844×390` und `740×360` (ERG, Steigung, ±10 W, Menü **Mehr**, Geist + Kreuzungswahl ohne Bounding-Box-Überdeckung) ergänzt.
  - Aktualisierte Simulator-Screenshots unter `docs/img/` (`rad_start_rolle.png`, `rad_start_start.png`, `rad_3d_erg.png`, `rad_3d_sim.png`, `rad_live.png`, `rad_phone_start.png`, `rad_phone_3d.png`) erzeugt und per `view_file` (inkl. `740×360` mit Geist & Kreuzungswahl) gesichtet.
  - **Testergebnis:** `node tests/rad_ui_check.mjs docs/img` OK; alle 5 Regressionsläufe (`startablauf_check.mjs`, `leiste3d_check.mjs`, `workout_rest_check.mjs`, `routenrest_check.mjs`, `devsim_check.mjs`) OK.
- **Commit 4a (erledigt – Dokumentation, Linkprüfung & unabhängige Review):**
  - [RAD.md](../RAD.md#bedienung-in-der-oberfläche) & [BEDIENUNG.md](../BEDIENUNG.md#radtraining-rolle-übersicht): Kopfzeile im Radtraining (`Rolle: bis … W` / Steigungsbereich) sowie kompaktes Smartphone-Querformat (einzeilige Werkzeugleiste mit `−10/+10 W`, Menü **Mehr**, überdeckungsfreie Kreuzungswahl) dokumentiert; `docs/STAND.md` bleibt unverändert.
  - Link- und Ankerprüfung über [RAD.md](../RAD.md), [BEDIENUNG.md](../BEDIENUNG.md) und diese Auftragsdatei: `64` Verweise geprüft, `0` defekt.
  - Unabhängige Branch-Review über `research`-Subagent (`29b94eae9405f5f7ce8f3c013117f441`): **OK** (keine funktionalen oder Sicherheits-Befunde; Leerzeile am Dateiende hier bereinigt).
- **Commit 4b (Abschluss-Verifikation):**
  - `node --test tests/*.test.mjs`: `112 pass / 0 fail`.
  - Vollständiges `uv run --extra dev python -m pytest -q -x -p no:cacheprovider`: `1606 passed, 33 skipped`.
  - Alle 6 Playwright-Prüfungen im Simulator: `tests/rad_ui_check.mjs docs/img`, `tests/startablauf_check.mjs`, `tests/leiste3d_check.mjs`, `tests/workout_rest_check.mjs`, `tests/routenrest_check.mjs`, `tests/devsim_check.mjs` jeweils `OK`.
  - Link- und Ankerprüfung (`68` Verweise, `0` defekt); Invarianten bestätigt (`docs/STAND.md` unverändert, `uv.lock` unversioniert, keine Python-Änderung unter `src/`).
  - **Status:** Auftrag vollständig umgesetzt, bereit zur Prüfung und zum Merge durch Claude.
