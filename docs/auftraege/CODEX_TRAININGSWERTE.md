# Auftrag für Codex: Trainingswerte im 3D-HUD und Live (Rest-km, Höhenmeter, Ø-Pace, Ø-HF)

**Branch:** `codex/trainingswerte` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen –, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/BEDIENUNG.md](../BEDIENUNG.md), [docs/WEB_API.md](../WEB_API.md), [GEMINI_ROUTENREST.md](GEMINI_ROUTENREST.md) und
[CODEX_ZWEISEITIGE_WEGE.md](CODEX_ZWEISEITIGE_WEGE.md) (Routenrest). Umfang ca. 1 Tag. Claude prüft und führt nach OK des
Nutzers nach `main` zusammen.

Hintergrund (Rückmeldung des Nutzers 05.12.2026, beim Lauf „Strecke ablaufen“ auf Klaus Island, Küstenrunde): Im 3D-HUD
steht „offen · 2,96 km“ statt der Rest-km der Route, und es fehlen bisherige Höhenmeter, Durchschnittspace und
Durchschnitts-HF.

## Sehr oft committen und pushen

Nach jedem Punkt committen und sofort `git push -u origin codex/trainingswerte`, spätestens alle 15–20 Minuten. Jeder
Commit lauffähig, Tests grün. Abschnitt „Fortschritt“ unten bei jedem Commit pflegen. Bei Push-Fehler:
`git bundle create ../codex-trainingswerte.bundle origin/main..HEAD` und im Fortschritt vermerken. `docs/STAND.md` nicht
ändern, `uv.lock` nie committen.

## Sicherheit (verbindlich)

- Reine Anzeige: keine neuen Befehle an Laufband oder Rolle, keine Änderung an Ablauf, Grenzen, Verbindungsverhalten,
  Geist-/Historienschlüsseln (`ghost_course_key`) oder gespeicherten Daten früherer Läufe.
- STOP-Leiste, Kreuzungswahl, Minikarte, +/−-Tasten und Geist-Feld bleiben frei (bestehende Playwright-Prüfungen).

## Punkte

1. **Routenrest auch für die Standardroute** (Fehler): `course-choice.js` `stateToChoice` lässt `route_id` weg, wenn die
   Standardroute der Insel gewählt ist (z. B. Küstenrunde auf Klaus Island). Dann liefert `RouteTracker.route_progress`
   `None`, und HUD/Live zeigen „offen“. Korrektur **serverseitig nur für die Anzeige**: Ohne `route_id` auf einem
   Inselkurs mit Wegenetz den Routenfortschritt gegen die Standardroute der Insel berechnen (Name, total, done,
   remaining, state on/off/done wie bei benannten Routen; auch Archipel-Startinsel). `route_id` in `course3d`,
   Historie und Geist-Schlüssel bleiben unverändert (sonst passen alte Läufe nicht mehr zum Geist). Prüfen, ob die
   Kreuzungs-Vorgabe ohne `route_id` bereits der Standardroute folgt, und Routenfortschritt daran ausrichten. Biegt der
   Nutzer ab, „abseits der Route“ wie bisher.
2. **Bisherige Höhenmeter live:** Snapshot-Feld (z. B. `ascent_m`, ganze Meter) aus der tatsächlichen Steigung wie in
   summary/FIT (`elevation.py`, gleiche Glättung/Ausreißerfilter wie am Trainingsende, damit live und Ende zusammenpassen);
   effizient (nicht bei jedem Snapshot alles neu berechnen). Beim Rad entsprechend aus der simulierten Steigung, falls
   vorhanden, sonst weglassen.
3. **Ø-Pace:** gesamt und
   - im Workout: im **aktuellen Segment** (Schritt),
   - sonst (Strecke ablaufen, freier Lauf): **letzter km rollierend** (über die letzten 1000 m Distanz; solange weniger
     als 1000 m gelaufen sind, über die bisherige Strecke).
   Pausen/Stillstand zählen nicht (wie die bestehende Zeit-/Distanzbuchung der Engine). Rad: statt Pace Ø-Tempo km/h
   und Ø-Leistung (gesamt und aktuelles Segment bzw. letzter km).
4. **Ø-HF:** gesamt (vorhanden: `avg_hr_bpm` am Ende – live verfügbar machen) und aktuelles Segment bzw. letzter km
   rollierend, wie bei Punkt 3. Ohne HF-Gurt weglassen, nicht „0“.
5. **Anzeige:**
   - 3D-HUD (Laufen und Rad): kompakt, z. B. kleine zweite Kachelreihe oder eine Zeile unter Pace/Steigung/Puls:
     „Hm ↑ 42 · Ø 6:05 (km 6:11) · Ø HF 158 (km 171)“ bzw. im Workout „(Segment …)“. Am Smartphone quer (844×390,
     740×360) nichts überdecken; bei Platzmangel die zweite Reihe einklappbar oder auf die wichtigsten Werte kürzen.
   - Live-Seite: eigene Felder.
   - Rest-km aus Punkt 1 erscheinen dort, wo heute „offen · … km“ steht („noch 7,0 km“).
   - Historie/Trainingsende bleiben unverändert.

## Tests

- pytest: Routenfortschritt ohne `route_id` (Standardroute, abbiegen → abseits, Archipel), Ghost-Schlüssel unverändert,
  Höhenmeter live = Wert am Ende (Toleranz 1 m), Ø-Werte (rollierender km, Segmentwechsel, Pause zählt nicht, ohne HF).
- Node-Tests für reine Formatierung (z. B. `training-stats.js`).
- Playwright: `routenrest_check` um Standardroute erweitern (Klaus Island ohne Routenwahl → „noch … km“),
  `leiste3d_check`/`rad_ui_check`/`plusminus_check` für die neue HUD-Zeile ohne Überdeckung.
- Alle bestehenden Prüfungen grün: `navigation_check`, `editor_check`, `rad_ui_check`, `startablauf_check`,
  `leiste3d_check`, `workout_rest_check`, `routenrest_check`, `devsim_check`, `plusminus_check`.
- Läufe: `uv run --extra dev --extra garmin python -m pytest -q -p no:cacheprovider`, `node --test tests/*.test.mjs`,
  Playwright: `NODE_PATH=$(npm root -g) CHROMIUM=/opt/pw-browsers/chromium MYRUN_CLI=$PWD/.venv/bin/myrun-training node tests/<x>.mjs <tmpdir>`.
- Doku: docs/BEDIENUNG.md (HUD/Live), docs/WEB_API.md (neue Snapshot-Felder), Screenshots in `docs/img/`.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- Punkt 1: Der Anzeige-Fortschritt nutzt bei fehlender `route_id` die vorhandene Standard-Kantenfolge.
  Für alle vier Archipel-Startinseln stimmen die bisherigen Kreuzungsvorgaben mit dieser Folge überein.
  Implizite Routenkennung und damit Kurswahl, Historie und Geistervergleich bleiben kompatibel.
  115 gezielte pytest- und 148 Node-Tests bestanden. `routenrest_check` zeigt ohne Routenwahl „noch … km“ in 3D
  und Live. Als Nächstes folgen die bisherigen Höhenmeter im Snapshot.
- Punkt 2: Der Recorder zählt `ascent_m` aus denselben Messwerten wie die Endabrechnung inkrementell.
  Beim Rad erscheint der Wert, sobald Steigung vorliegt. Acht gezielte Tests bestanden, darunter der Vergleich
  mit der Endabrechnung bei Lauf und Rad sowie Fälle mit Ausreißern und Pause. Als Nächstes folgen die
  Durchschnitte für Tempo und Leistung.
- Gemini: Punkte 3 & 4 (Server) umgesetzt (`engine/stats.py` mit inkrementellem `LiveStats`, in `runner.py`
  und `bike.py` an `_account`/`_credit`/`_begin_step` angebunden, Snapshot-Feld `stats: {window, total, current}`).
  Pausen und Stillstand zählen nicht; ohne HF-Gurt bleiben `avg_hr_bpm` auf `None`; Rad liefert `avg_speed_kmh`
  und `avg_power_w` statt Pace. 80 gezielte pytest-Tests (`test_live_stats`, `test_engine`, `test_bike_engine`,
  `test_console_erg`, `test_elevation`) bestanden. Als Nächstes folgt die reine JS-Formatierung (`training-stats.js`)
  mit Node- und pytest-Tests, danach 3D-HUD und Live-Seite.
- Gemini: Reines Formatierungsmodul `web/static/training-stats.js` mit `tests/training_stats.test.mjs` und
  `tests/test_training_stats.py` erstellt (Laufen/Rad, `km`/`Segment`, mit/ohne HF, mit/ohne Höhenmeter,
  HUD voll & kompakt sowie Live-Kacheln). 155 Node-Tests und 9 gezielte pytest-Tests bestanden. Als Nächstes
  folgt Punkt 5: Einbindung im 3D-HUD (`3d/hud.js`, `3d/hud.css`) und auf der Live-Seite (`pages/live.js`, `style.css`).
- Gemini: Punkt 5 umgesetzt — kompakte Statistikzeile `.s3d-hud-stats` im 3D-HUD (`3d/hud.js`, `3d/hud.css`,
  am Smartphone quer einzeilig gekürzt) sowie eigene Stat-Kacheln (`Höhenmeter ↑ m`, `Ø Pace`/`Ø Tempo`,
  `Ø Leistung W` beim Rad, `Ø HF bpm` nur mit HF-Daten) auf der Live-Seite (`pages/live.js`, `style.css`).
  155 Node-Tests und 94 gezielte pytest-Tests bestanden. Als Nächstes folgen die Playwright-Erweiterungen
  (`leiste3d_check`, `rad_ui_check`, `plusminus_check`), alle 9 Playwright-Prüfungen mit Simulator,
  Screenshots in `docs/img/` sowie Doku (`BEDIENUNG.md`, `WEB_API.md`).
- Gemini: `leiste3d_check`, `plusminus_check` und `rad_ui_check` um Prüfungen der Statistikzeile (3D-HUD)
  und Live-Stat-Kacheln erweitert; auf `740×360` ohne Vollbild tritt `.s3d-hud-stats` beim Laufen bei
  offener Kreuzungswahl zurück (`3d/hud.css`), damit die Kreuzungswahl komplett frei bleibt.
  `leiste3d_check`, `plusminus_check`, `rad_ui_check` und `routenrest_check` bestanden; 8 Screenshots in
  `docs/img/` aktualisiert und visuell geprüft; `docs/BEDIENUNG.md` und `docs/WEB_API.md` ergänzt (Links/Anker
  geprüft). Als Nächstes laufen die restlichen 5 Playwright-Prüfungen, das unabhängige Review und der
  vollständige Testlauf (`uv run --extra dev --extra garmin python -m pytest -q -p no:cacheprovider`,
  `node --test tests/*.test.mjs`).
- Gemini: Abschluss (Punkte 3, 4 und 5 vollständig erledigt, bereit zur Prüfung durch Claude).
  Unabhängiges Branch-Review ohne Sicherheits- oder Logikbefunde; zwei kleine Verbesserungen übernommen:
  Übergangszustände `pausing`/`resuming`/`finishing` in `training-stats.js` gegen kurzes Ausblenden ergänzt
  und Sichtbarkeit von `.s3d-hud-stats` in `rad_ui_check.mjs` explizit abgesichert.
  Abschluss-Tests grün: alle 114 pytest-Dateien (`uv run --extra dev --extra garmin`, in zwei Hälften wegen
  10-Minuten-Befehlslimit der VM: 929 passed, 2 skipped + 800 passed = **1729 passed, 2 skipped, 0 failed**),
  `node --test tests/*.test.mjs` (**156 passed, 0 failed**), alle 9 Playwright-Prüfungen (`navigation_check`,
  `editor_check`, `rad_ui_check`, `startablauf_check`, `leiste3d_check`, `workout_rest_check`,
  `routenrest_check`, `devsim_check`, `plusminus_check`) bestanden. `docs/STAND.md` unverändert, kein `uv.lock`.
