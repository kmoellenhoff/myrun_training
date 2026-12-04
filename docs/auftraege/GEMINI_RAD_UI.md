# Auftrag für Google Antigravity (Gemini): Rad-Oberfläche (S2)

**Branch:** `gemini/rad-ui` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte zuerst
lesen, ebenso [CLAUDE.md](../../CLAUDE.md) (Regeln „Smarttrainer“ und „Fremde Sensoren nur lesend“), [AGENTS.md](../../AGENTS.md),
[docs/STAND.md](../STAND.md), [docs/PLAN_CYCLING.md](../PLAN_CYCLING.md) (Abschnitt 5 Schnittstellen – verbindlich),
[docs/RAD.md](../RAD.md) (Rolle, Rad-Engine, API, Simulator), [docs/WEB_UI.md](../WEB_UI.md), [docs/BEDIENUNG.md](../BEDIENUNG.md),
[docs/3D.md](../3D.md).

Ausgangslage auf `main`: Der neue Startablauf (`#/start`, `pages/start.js`, `start-flow.js`) und die Rad-Engine von Codex
(Rolle per FTMS, Simulator, `/api/trainer…`, `/api/training/bike/…`, Snapshot `sport`, `telemetry.power_w`,
`telemetry.cadence_rpm`, `telemetry.speed_kmh`, `bike {mode, target_power_w, sent_power_w, gear, gears, grade_pct, ftp_w,
trainer_connected}`) sind gemergt. Radfahren ist über API, CLI und Simulator nutzbar, in der Oberfläche aber noch
„kommt bald“ (`src/myrun_training/sports.py`, `BIKE_AVAILABLE = False`). Du baust die Oberfläche und schaltest frei.

**Nur Oberfläche.** Keine Änderung an Engine, Bluetooth, Sicherheitslogik oder Laufband-Abläufen. Fehlt dir ein Feld oder
Endpunkt, nicht selbst im Server bauen, sondern im Fortschritt notieren (Claude/Codex ergänzt). Ausnahme: `BIKE_AVAILABLE`
auf `True` am Ende und Tests.

**Nachtrag (Entscheidung des Nutzers 03.12.2026, nach Commit 5):** Die Arbeit wird aufgeteilt, damit keiner ins Limit
läuft. **Codex** baut die vier im Fortschritt notierten Server-Lücken auf eigenem Branch `codex/rad-anzeige`
([CODEX_RAD_ANZEIGE.md](CODEX_RAD_ANZEIGE.md)). **Du** machst nur Schritt 6 und 7 und liest die neuen Felder
**defensiv** (verwenden, wenn vorhanden, sonst wie heute zurückfallen): `snap.bike.max_power_w` (geltende Leistungsgrenze,
Schritt 5 und HUD), `power_w_start`/`power_w_end` in `current_step`/`next_step`/`upcoming_steps` und `profile`,
`avg_power_w`/`max_power_w`/`avg_cadence_rpm` in `GET /api/history/{user}` (Historie), `ftp_w`/`weight_kg`/`max_power_w`
in `GET /api/users`. Den Server änderst du nicht (außer `BIKE_AVAILABLE`); Claude führt beide Branches zusammen.

## Sehr oft committen und pushen

Dein Kontingent kann mitten in der Arbeit enden. Nach **jedem** kleinen Teilschritt committen und sofort pushen
(`git push -u origin gemini/rad-ui`), spätestens alle 15–20 Minuten. Jeder Commit lauffähig, Tests grün; Unfertiges hinter
eine Abfrage legen (z. B. Rad-Zweig erst sichtbar, wenn `available`), statt halbfertig einzuhängen. Den Abschnitt
„Fortschritt“ unten bei jedem Commit pflegen (erledigt, offen, nächster konkreter Schritt, Testergebnis, Abweichungen), so
dass Codex oder Claude ohne deinen Verlauf übernehmen können. Wenn `git push` scheitert: nach jedem Commit zusätzlich
`git bundle create ../gemini-rad-ui.bundle origin/main..HEAD` und im Fortschritt vermerken.

## Sicherheit (verbindlich)

- Die Grenzen erzwingt der Server (Leistung: Nutzer-, globale und Gerätegrenze, Rampe 10 W/s; Steigung begrenzt, 0,5 %/s).
  Die Oberfläche zeigt sie an, rechnet aber nichts davon selbst nach und sendet nichts an der API vorbei.
- **ERG:** Ausschalten sofort, Einschalten nur nach Rückfrage (`PUT /api/training/erg` mit `{"enabled": true, "confirm": true}`)
  – wie beim Laufband (vorhandenes `ergCtrl` in der 3D-Leiste wiederverwenden).
- Keine eigene Verbindungslogik im Browser (kein Web Bluetooth, keine Trenn-Timer); verbinden nur über die Server-Endpunkte.
- STOP-Leiste, Alarme, Banner und `auto-3d.js` funktionieren unverändert, beim Laufen ändert sich nichts.
- Keine Geräteadressen, Namen oder Kontodaten im Repo; Tests und Screenshots nur mit Simulator und synthetischen Nutzern.
- Hommage-Regeln wie bisher (keine geschützten Namen, Figuren, Logos, Musik).

## Teil A: Startablauf – Rad-Zweig

1. **Schritt 3 „Training“ für Rad** (heute Platzhalter „Radfahren kommt bald“ in `pages/start.js`):
   - „Heute geplant“: Kalender mit `sport=bike` (`GET /api/calendar/{user}?…&sport=bike`, Laden mit `sport`).
   - „Workout aus der Bibliothek“: nur Rad-Workouts (Feld `sport` der Workouts); Vorschau zeigt Watt bzw. % FTP.
   - **Freies Fahren** auf einer Insel (wie „Strecke ablaufen“, `POST /api/training/load_course` mit `"sport": "bike"`),
     Routenwahl und Geist wie beim Laufen (Geister sind nach Sportart getrennt, `sport=bike` bei `ghost_candidates`).
   - „Sonstiges“: ZWO-Import für Rad (`POST /api/workouts/import?sport=bike`), Links zu Bibliothek/Kalender.
   - Ohne FTP im Profil: Leistungsworkouts nicht ladbar → verständlicher Hinweis mit Link zum Profil; freies Fahren geht.
   - Vorhandene Bausteine wiederverwenden und um `sport` erweitern (`workout-launch.js`, `course-walk-launch.js`,
     `calendar-runs.js`, `course-choice-ui.js`, `ghost-ui.js`), nicht kopieren. Laufen bleibt unverändert.
2. **Schritt 4 „Gerät“ für Rad:** gemerkte Rolle aus `GET /api/trainer` (`known`); ohne gemerkte Rolle „Rolle suchen“
   (`POST /api/trainer/scan`, Liste mit Name/Signal, Auswahl → `PUT /api/trainer/known`). Dann wie beim Laufen: Training
   laden, `POST /api/training/connect`, Status „verbindet …“ / „Rolle bereit“ / Fehler mit „Erneut versuchen“; „Weiter zum
   Start“ erst bei `band_ready === true` und `bike.trainer_connected === true`. HF-Gurt wie beim Laufen anzeigen.
   Optional sichtbar: aktuelle Messwerte (Watt, Trittfrequenz) als Lebenszeichen.
3. **Schritt 5 „Start“:** Zusammenfassung mit Sportart Rad, Modus (ERG/Steigung), Ziel bzw. FTP, Leistungsgrenze. Eigener
   Bestätigungstext für das Rad (z. B. „Rad sicher in der Rolle eingespannt, Umfeld frei.“) statt des Laufband-Texts;
   Bestätigungspflicht bleibt. START → 3D (bzw. Live, wo 3D nicht verfügbar).
4. Erst wenn A–D im Simulator vollständig laufen: `BIKE_AVAILABLE = True` in `src/myrun_training/sports.py` und die Tests
   (`tests/test_sports.py`, `tests/test_bike_api_integration.py`) anpassen.

## Teil B: Einstellungen und Profil

1. **Einstellungen → Geräte:** neuer Bereich „Rolle“ unter dem Laufband: Status (`GET /api/trainer`), gemerkte Rolle,
   „Suchen“, „Merken“, „Vergessen“ (`DELETE /api/trainer/known`, nur getrennt), „Verbinden“/„Trennen“ zum Ausprobieren
   (`POST /api/trainer/connect|disconnect`) mit Messwerten. Laufband-Bereich und Software-Update unverändert.
2. **Profil (Einstellungen → Nutzer):** Felder FTP (W), Gewicht (kg), Leistungsgrenze (W) (`ftp_w`, `weight_kg`,
   `max_power_w`, Server validiert; leer = nicht gesetzt), mit kurzer Erklärung (FTP für % FTP-Workouts, Gewicht für die
   Geschwindigkeit, Leistungsgrenze als Obergrenze im ERG).

## Teil C: Training – 3D und Live

1. **HUD im Radtraining** (`web/static/3d/hud.js`, `hud.css`, Snapshot `sport === "bike"`): Leistung (W), Trittfrequenz
   (U/min), Geschwindigkeit (km/h statt Pace), im ERG Ziel-Watt (`bike.target_power_w`), im Steigungsmodus Gang
   (`bike.gear` von `bike.gears`) und Steigung (`bike.grade_pct`), HF wie bisher. Intervall-/Workout-Anzeigen mit
   Watt-Zielen statt Tempo. Laufanzeigen beim Laufen unverändert.
2. **Bedienleiste im Radtraining:** Modus ERG ↔ Steigung (`PUT /api/training/bike/mode`), Gang −/+ (`POST
   /api/training/bike/gear` mit `{"delta": -1|1}`, auch Tastatur, z. B. Pfeil hoch/runter oder +/−), beim freien Fahren
   im ERG Ziel-Watt −/+ (`PUT /api/training/bike/target_power`, Schritte 5 bzw. 10 W), ERG-Knopf wie beim Laufband.
   Laufband-Bedienelemente (Tempo, Steigung, Insel-Modus-Umschaltung, sofern sie nur das Laufband betreffen) im
   Radtraining ausblenden. Große Knöpfe, Bedienung mit dem Finger am Tablet; Leiste blendet wie heute aus.
3. **Live-Seite** (`pages/live.js`): dieselben Werte und Bedienelemente für das Rad; Leistungs- statt Tempoverlauf im Diagramm.
4. **Figur auf dem Rad:** eigene, schlichte Radfahrer-Figur (Rad + Fahrer, eigene Low-Poly-Geometrie, Muster
   `3d/figures.js`/`avatar.js`), Tretbewegung nach `cadence_rpm`, Fortbewegung wie heute aus der Strecke; im Radtraining
   Mitläufer (`bots.js`) und Geist als Radfahrer. Qualitätsstufen beachten (`quality.js`), kein Ruckeln auf dem Pi.
5. **Historie, Bibliothek, Kalender:** Sportart anzeigen (Symbol/Bezeichnung), Filter „Laufen/Rad“; Lauf-Werte (Pace) nur
   bei Läufen, bei Radfahrten Ø-Leistung/Geschwindigkeit, soweit im Lauf vorhanden. Schatzkarte/Abzeichen: Umschalter
   Laufen/Rad (`?sport=bike`), Standard Laufen.

## Teil D: Aufräumen

Die alte Seite `web/static/pages/training.js` ist seit dem Startablauf nicht mehr erreichbar. Entfernen, sofern alle
Prüfungen aus Tests, die sich darauf beziehen, auf `pages/start.js` übertragen sind (Sicherheitsbestätigung, Start-Ablauf) –
Prüfungen nicht abschwächen. Wenn das nicht sauber geht: lassen und im Fortschritt begründen.

## Tests

- Node-Tests für reine Logik (Anzeigeformate Rad, Gang-/Moduslogik der Leiste, Schrittfolge mit Rad), Python-Tests für
  Verdrahtung (Muster `tests/test_startablauf.py`, `tests/test_web_ui.py`).
- Playwright-Sichtprüfung `tests/rad_ui_check.mjs` mit Simulator (Muster `tests/startablauf_check.mjs`; Rolle im Simulator:
  `POST /api/sim/trainer/console` mit `{"power_w", "cadence_rpm"}`): Startablauf Rad mit Rollensuche und Merken, Workout
  (% FTP) und freies Fahren, Start → 3D mit Rad-HUD, ERG ↔ Steigung, Gang +/−, Ziel-Watt, ERG aus/an mit Rückfrage, STOP;
  Profilfelder; Einstellungen → Geräte → Rolle; Laufen unverändert (Kurzdurchlauf). Tablet 1280×800 und Smartphone quer.
  Screenshots `docs/img/rad_*.png`.
- Bestehende Prüfungen bleiben grün: `tests/startablauf_check.mjs`, `tests/leiste3d_check.mjs`,
  `tests/workout_rest_check.mjs`, `tests/routenrest_check.mjs`.
- Alle Tests grün: `uv run --extra dev python -m pytest -q -x -p no:cacheprovider` und `node --test tests/*.test.mjs`.

## Doku

docs/RAD.md (Bedienung in der App), docs/BEDIENUNG.md, docs/WEB_UI.md, docs/3D.md (Radfigur). Relative Links prüfen.
`docs/STAND.md` **nicht** ändern.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- **Commit 1 (erledigt):**
  - `src/myrun_training/web/static/api.js` um alle `/api/trainer*`-Endpunkte (`trainer`, `trainerScan`, `trainerSaveKnown`, `trainerForgetKnown`, `trainerConnect`, `trainerDisconnect`), `/api/training/bike/*` (`bikeMode`, `bikeTargetPower`, `bikeGear`) sowie optionalen `sport`-Parameter bei `importWorkout`, `calendar`, `previewCalendarWorkout`, `loadCalendarWorkout`, `importCalendarWorkout`, `load`, `loadCourse`, `ghostCandidates`, `treasure`, `treasureRebuild` rückwärtskompatibel erweitert.
  - Neues reines ES-Modul `src/myrun_training/web/static/bike-ui-model.js` (Rad-Formatierung, Ziel-Watt-/Gang-Logik, Tastatur-Mapping, FTP-Prüfung, CSV-Sample-Statistik, Rad-Profilpunkte).
  - `src/myrun_training/web/static/workout-steps.js` rückwärtskompatibel um `formatStepPower` und Watt-Darstellung in `formatUpcomingStep` erweitert.
  - `src/myrun_training/web/static/start-flow.js` aktualisiert: `canContinueFromDevice` prüft bei `bike` `band_ready === true && bike?.trainer_connected === true`; `initialStartStep` unterstützt `?sport=bike`.
  - Tests angelegt/aktualisiert: `tests/rad_ui.test.mjs`, `tests/test_rad_ui.py`, `tests/startablauf.test.mjs`, `tests/test_web_ui.py`.
  - **Testergebnis:** `node --test tests/*.test.mjs` (103 passed), `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_rad_ui.py tests/test_startablauf.py tests/test_web_ui.py` (67 passed).
- **Commit 2 (erledigt – Teil B: Einstellungen & Profil):**
  - Neues Panel `src/myrun_training/web/static/pages/trainer_panel.js` für Einstellungen → Geräte („Rolle (Indoor Cycling)“): Status (`GET /api/trainer`), gemerkte Rolle, Suchen (`POST /api/trainer/scan`), Merken (`PUT /api/trainer/known`), Vergessen (`DELETE /api/trainer/known`, nur getrennt), Verbinden/Trennen (`POST /api/trainer/connect|disconnect`), Messwerte (Watt, TF, km/h, Gerätebereiche) und sauberes `destroy()`.
  - `src/myrun_training/web/static/pages/treadmill.js` bindet `mountTrainerPanel` unter dem Laufband (über Software-Update) ein; Laufband und Update unverändert.
  - `src/myrun_training/web/static/pages/users.js` um Abschnitt „Radfahren (Rolle)“ mit `ftp_w` (`#user-ftp-w`), `weight_kg` (`#user-weight-kg`) und `max_power_w` (`#user-max-power-w`) samt Hilfetexten ergänzt; alle drei Felder werden bei POST/PUT immer mitgesendet (`null` wenn leer).
  - Tests in `tests/test_web_ui.py` und `tests/test_rad_ui.py` ergänzt.
  - **Testergebnis:** `node --test tests/*.test.mjs` (103 passed), `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_rad_ui.py tests/test_web_ui.py tests/test_auto3d.py tests/test_startablauf.py` (green).
- **Offen:**
  - Teil A: Startablauf Rad-Zweig (Schritte 3, 4, 5 inkl. Rollensuche/Merken, FTP-Hinweis, ZWO-Import Rad, eigener Bestätigungstext) + `sport`-Erweiterung in `calendar-runs.js`, `ghost-ui.js`, `workout-launch.js`, `course-walk-launch.js`.
  - Teil C.1–C.3: 3D-HUD Rad, Rad-Bedienleiste (ERG ↔ Steigung, Gang −/+ inkl. Tastatur, Ziel-Watt −/+), ERG-Bestätigung Rad, Live-Seite Rad inkl. Leistungsdiagramm.
  - Teil C.4: 3D-Radfahrer-Figur (`3d/cyclist.js`) für Avatar, Mitläufer und Geist mit Tretbewegung nach `cadence_rpm`.
  - Teil C.5 & Teil D: Historie, Bibliothek, Kalender, Schatzkarte/Abzeichen mit Sportart-Filter/-Umschalter; Entfernen von `pages/training.js` (Tests auf `pages/start.js` übertragen).
  - Freischaltung `BIKE_AVAILABLE = True`, Playwright-Sichtprüfung (`tests/rad_ui_check.mjs`, `docs/img/rad_*.png`), bestehende Playwright-Prüfungen, Doku (`RAD.md`, `BEDIENUNG.md`, `WEB_UI.md`, `3D.md`) und vollständiger Testlauf.
- **Nächster konkreter Schritt:** Commit 3 – Teil A (Startablauf Rad-Zweig in `pages/start.js` und `sport`-Unterstützung in `calendar-runs.js`, `ghost-ui.js`, `workout-launch.js`, `course-walk-launch.js`).
- **Beobachtete fehlende Server-Felder (laut Auftrag nur notiert, nicht selbst im Server geändert):**
  - Effektive Leistungsgrenze (`min(user.max_power_w, config.trainer.max_power_w, device.max_power_w)`) fehlt derzeit in `snap.bike`, `snap.limits` und `GET /api/info` (Oberfläche zeigt verfügbare Nutzer-/Gerätegrenze und Hinweis auf die serverseitige Begrenzung).
  - `current_step`, `next_step`, `upcoming_steps` (`_step_brief` in `engine/runner.py`) und `snap.profile` (`profile_points` in `workouts/model.py`) enthalten bei Rad-Workouts noch keine `power_w_start`/`power_w_end`-Felder (`workout-steps.js` unterstützt sie bereits, sobald der Server sie liefert; Vorschau/Live greifen ergänzend auf `resolved.steps` zurück).
  - `GET /api/history/{user}`, `summary.json` und `GET /api/history/{user}/{run}/overview` enthalten noch keine Watt-/Trittfrequenz-Aggregate (`avg_power_w`, `max_power_w`, `avg_cadence_rpm`; Detailseite liest sie bis dahin direkt aus `samples.csv`, falls vorhanden).
  - `GET /api/users` liefert kein `ftp_w`/`weight_kg`/`max_power_w` (Startablauf lädt daher `GET /api/users/{id}`).
- **Abweichungen:** keine.
- **Commit 3 (erledigt – Teil A: Startablauf Rad-Zweig):** `chart.js` (`powerProfileChart`, `bikeRunChart`), `calendar-runs.js`/`ghost-ui.js`/`workout-launch.js`/`course-walk-launch.js` sport-fähig (Watt-/%-FTP-Vorschau, „Freies Fahren“, eigener Geist-Merker `.bike`), `pages/start.js`: Schritt 3 (Heute geplant, Bibliothek nur Rad, FTP-Warnung mit Link, Freies Fahren, ZWO-Import), Schritt 4 (Rolle suchen/merken/verbinden, „Weiter“ nur bei `band_ready` und `bike.trainer_connected`), Schritt 5 (Rad-Zusammenfassung, Rad-Bestätigungstext). `BIKE_AVAILABLE` bleibt `False` bis Commit 7.
  - **Testergebnis:** `node --test tests/*.test.mjs` grün, pytest (web_ui, rad_ui, startablauf, h12, hud_static) 115 passed.
  - **Nächster Schritt:** Commit 4 – `bike-controls-ui.js`, `erg-ui.js` (Rad-Bestätigung), 3D-HUD, `scene3d.js`, `live.js`. Hinweis: Effektive Leistungsgrenze fehlt im Snapshot (siehe oben), Schritt 5 zeigt nur die Profilgrenze + Hinweis.
- **Commit 4 (erledigt – Teil C.1–C.3):** neu `bike-controls-ui.js` (ERG ↔ Steigung, Gang −/+ inkl. Tasten ↑/↓/+/−, Ziel-Watt −10/−5/+5/+10 im freien Fahren), `erg-ui.js` mit Rad-Bestätigung (Laufen-Text unverändert), `3d/hud.js`/`hud.css` (Leistung, Trittfrequenz, Tempo, Soll-Watt, Gang · Steigung, Rolle-Badge), `pages/scene3d.js` (Rad-Leiste, Tempo-/Insel-Bedienung bei Rad ausgeblendet, Abzeichen mit `sport`), `pages/live.js` (Rad-Werte, Rad-Bedienung, Leistungs-/Trittfrequenz-Diagramm aus im Browser gesammelten Punkten, da `snap.profile` keine Watt enthält), `style.css` (`.bike-ctrl`).
  - **Testergebnis:** pytest (web_ui, rad_ui, hud_static, leiste3d, startablauf, h12, h14) 172 passed; `node --test` 103 pass.
  - **Nächster Schritt:** Commit 5 – Radfigur (`3d/cyclist.js`, avatar/motion/view/bots/ghost).
- **Commit 5 (erledigt – Teil C.4):** neu `3d/cyclist.js` (Low-Poly-Rad + Fahrer, Beine per Zwei-Gelenk-Berechnung, Pedalphase aus `cadence_rpm`, Rückfall aus dem Tempo für Mitfahrer/Geist), `3d/avatar.js` (`setSport`, `setSpeed(kmh, running, cadenceRpm)`), `3d/motion.js` (liest `speed_kmh`/`cadence_rpm`), `3d/ghost.js`/`3d/bots.js` (Radfahrer bei `sport === 'bike'`), `tests/cyclist.test.mjs`. Läufer-Pfad unverändert. Außerdem `pages/library.js`: Sport-Badge, Filter, Import-Sportart, „Fahren“-Link.
  - **Testergebnis:** pytest (web_ui, rad_ui, hud_static, bots_ui, h12, auto3d) 121 passed; `node --test` 108 pass.
  - **Nächster Schritt:** Commit 6 – Historie, Kalender, Inselkarte/Abzeichen, `pages/training.js` entfernen.
- **Commit 6 (erledigt – Teil C.5, Teil D & defensive Serverfelder):**
  - `origin/main` (`3f29203`, inkl. Nachtrag und Simulator-Schalter) konfliktfrei in `gemini/rad-ui` gemergt (`docs/STAND.md` bleibt unverändert wie `origin/main`).
  - Defensive Auswertung der 4 Codex-Felder (`codex/rad-anzeige`, greifen automatisch, sobald gemergt, fallen sonst wie bisher zurück): `bikeProfileFromSnapshot` & `effectiveBikeMaxPower` (`bike-ui-model.js`), `workout-steps.js`, `bike-controls-ui.js`, `pages/start.js` (`snapKeyOf`, `loadUserData`, `bikeSummaryRows`, `ready=1`), `3d/hud.js` (`max_power_w`, `power_w_start`, „Freies Fahren“), `pages/live.js` (`max_power_w`, `powerProfileChart` mit Fallback auf Live-Leistungsdiagramm, „Freies Fahren“).
  - Teil C.5 abgeschlossen: `pages/history.js` (Sportart-Filter & -Badge, Pace bei Rad ausgeblendet, Ø/Max-Leistung & Ø-Trittfrequenz defensiv aus API/`totals` oder `samples.csv`), `pages/calendar.js` (Sportart-Wahl `run`/`bike`, Nutzer-FTP laden), `pages/karte.js` (`#karte-sport` und `?sport=bike`, Standard Laufen), `style.css` (`.sport-tag`, kompakte `.bike-ctrl` am Smartphone quer).
  - Teil D abgeschlossen: veraltete `pages/training.js` gelöscht, Prüfungen in `tests/test_web_ui.py` und `tests/test_h12.py` auf `pages/start.js` umgestellt, Verdrahtungs- und Startablauf-Checks in `tests/test_rad_ui.py` sowie Logiktests in `tests/rad_ui.test.mjs` ergänzt.
  - **Testergebnis:** `node --test tests/*.test.mjs` 110 pass / 0 fail; `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_web_ui.py tests/test_rad_ui.py tests/test_startablauf.py tests/test_h12.py tests/test_h14.py tests/test_hud_static.py tests/test_leiste3d.py` 176 passed.
- **Commit 7a (erledigt – Radfahren freigeschaltet & Schritt-4-Polling):**
  - `src/myrun_training/sports.py`: `BIKE_AVAILABLE = True` gesetzt; `tests/test_sports.py`, `tests/test_bike_api_integration.py` und `tests/startablauf_check.mjs` auf die freigeschaltete Sportart Radfahren angepasst.
  - `src/myrun_training/web/static/pages/start.js`: 1,5-s-Polling auf `api.trainer()` in Schritt 4 (Rad) ergänzt, damit Leistung und Trittfrequenz bereits vor Trainingsstart sichtbar sind (`BikeTrainingEngine` pusht erst ab Start per WebSocket).
  - **Testergebnis:** volle Suite `uv run --extra dev python -m pytest -q -x -p no:cacheprovider` (1592 passed, 33 skipped); nach dem `pages/start.js`-Fix `node --check`, `node --test tests/*.test.mjs` (110 pass / 0 fail) und `.venv/bin/python -m pytest -q -x -p no:cacheprovider tests/test_web_ui.py tests/test_rad_ui.py tests/test_startablauf.py tests/test_sports.py tests/test_bike_api_integration.py` (82 passed).
- **Commit 7b (erledigt – Playwright-Prüfung, 11 Screenshots, Layout-Korrekturen & Regressionen):**
  - `tests/rad_ui_check.mjs`: vollständige Ende-zu-Ende-Sichtprüfung im Simulator (Profilfelder FTP/Gewicht/Leistungsgrenze, Einstellungen → Geräte → Rolle, FTP-Hinweis & Freies Fahren ohne FTP, 5-Schritte-Startablauf inkl. `% FTP`-Workout und Rollensuche, 3D-Ansicht mit Rad-HUD & Radfahrerfigur, ERG ↔ Steigung inkl. Gang +/− und Tastatur `ArrowDown`, ERG-Aus/An mit Rad-Rückfrage, Live-Seite, Historie-Filter/Badge/Detail ohne Lauf-Pace, Inselkarte `?sport=bike`, Smartphone quer 844×390 inkl. Ziel-Watt +10/−5, Laufen-Kurzdurchlauf unverändert).
  - Bei der Screenshot-Sichtung und Laufzeitprüfung gefundene UI-Mängel direkt behoben: wörtliches `null` durch DOM-`append` in `pages/start.js` beseitigt; Umbruch `Trittfrequenz` in `3d/hud.css` korrigiert; `.s3d-junc` in `3d/junctions.css` über `var(--tools-h, 64px)` frei über der Werkzeugleiste positioniert; `.s3d-tools` durch Ausblenden der doppelten `.bike-ctrl-state` und des Qualitäts-Labels bei aktiver Rad-Leiste (`style.css`) bei 1280 px einzeilig gehalten; DOM-Button-Neuanlage bei jedem Telemetry-/Rampen-Tick in `bike-controls-ui.js` verhindert.
  - Alle 11 Screenshots (`docs/img/rad_profil.png`, `rad_einstellungen_rolle.png`, `rad_start_sportart.png`, `rad_start_training.png`, `rad_start_rolle.png`, `rad_start_start.png`, `rad_3d_erg.png`, `rad_3d_sim.png`, `rad_live.png`, `rad_phone_start.png`, `rad_phone_3d.png`) erzeugt und per `view_file` gesichtet.
  - **Testergebnis:** `tests/rad_ui_check.mjs docs/img` (OK); alle 4 bestehenden Playwright-Regressionsläufe in `/tmp/pw_reg` (`startablauf_check.mjs`, `leiste3d_check.mjs`, `workout_rest_check.mjs`, `routenrest_check.mjs`) OK; `node --test tests/*.test.mjs` 110 pass / 0 fail; `.venv/bin/python -m pytest -q -x -p no:cacheprovider tests/test_web_ui.py tests/test_rad_ui.py tests/test_startablauf.py tests/test_hud_static.py tests/test_leiste3d.py` 91 passed.
- **Commit 7c (erledigt – Dokumentation, Review-Fixes, aufgefrischte Screenshots & gezielte Tests):**
  - Dokumentation aktualisiert (`docs/RAD.md`, `docs/BEDIENUNG.md`, `docs/WEB_UI.md`, `docs/3D.md`; `docs/STAND.md` unverändert); Link- und Ankerprüfung über alle 4 Dokumente (`247` Links OK, `0` defekt).
  - Unabhängige Branch-Review über `research`-Subagent (`502596556fe9a805103bffdc2230d782`) und Behebung aller UI-/Doku-Befunde:
    - `pages/live.js`: Island-Mode-Karte im Radtraining ausgeblendet (`island.update(bike ? null : s)`), `Strecke ablaufen`-Präfix bei `Freies Fahren` entfernt, `{ bike }` an `formatUpcomingStep` übergeben.
    - `3d/hud.js` & `workout-steps.js`: `Strecke ablaufen`-Präfix im Rad-`course_walk`-HUD entfernt; `0,0 %` Steigung im kommenden Rad-Workout-Schritt ausgeblendet.
    - `course-choice-ui.js`, `workout-launch.js`, `course-walk-launch.js`: `getSport`/`refreshSport` verdrahtet, Lauf-Steigungs-/Ansicht-Fragen und Kraft-Zeile im Rad-Modus verborgen (inkl. `island_terrain` für `walk`), Kalender-/Bibliothek-Starttexte für Rad (`Rolle …`) angepasst.
    - `pages/start.js`: `launch.refreshSport?.()` bei Sportart-Wechsel, Nachrendern der Schritt-5-Zusammenfassung bei spät eintreffendem `api.user(uid)`, RSSI-Signalstärke (`dBm`) in der Rollensuche angezeigt.
    - `docs/RAD.md` & `docs/WEB_UI.md`: Schritt 3 „Sonstiges“ präzisiert (direkter `.zwo`-Import vs. `.fit` über Bibliothek).
    - `tests/rad_ui.test.mjs` & `tests/test_rad_ui.py`: Tests für `formatUpcomingStep(..., { bike: true })` und Review-Fixes ergänzt.
  - **Testergebnis:** `node --test tests/*.test.mjs` `110 pass / 0 fail`; gezielter `pytest`-Lauf (`test_web_ui.py`, `test_rad_ui.py`, `test_startablauf.py`, `test_hud_static.py`, `test_leiste3d.py`, `test_h11c.py`, `test_h12.py`, `test_h14.py`) `197 passed`; Playwright `tests/rad_ui_check.mjs docs/img` (OK, aktualisierte Screenshots per `view_file` gesichtet), `tests/startablauf_check.mjs` (OK), `tests/leiste3d_check.mjs` (OK).
  - **Abschluss-Verifikation (nach Commit 7c):** `node --test tests/*.test.mjs` (`110 pass / 0 fail`), vollständiges `uv run --extra dev python -m pytest -q -x -p no:cacheprovider` (`1593 passed, 33 skipped`); defensive Auswertung der Codex-Anzeigefelder (`codex/rad-anzeige`) aktiv; `docs/STAND.md` unverändert und `uv.lock` unversioniert.
  - **Status:** Auftrag vollständig umgesetzt, bereit zur Prüfung und zum Merge durch Claude.
