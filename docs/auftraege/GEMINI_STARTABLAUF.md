# Auftrag für Google Antigravity (Gemini): Neuer Startablauf und Menü

**Branch:** `gemini/startablauf` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/PLAN_CYCLING.md](../PLAN_CYCLING.md) (Abschnitte 2 und 5 – **Schnittstellen verbindlich**),
[docs/WEB_UI.md](../WEB_UI.md), [docs/BEDIENUNG.md](../BEDIENUNG.md).

Parallel baut Codex auf `codex/rad` den Radmodus (Bluetooth, Engine). Du baust nur die Oberfläche des Startablaufs und
den kleinen Endpunkt `GET /api/sports`. Radfahren erscheint als Sportart, ist aber noch **nicht wählbar** („kommt bald“),
bis Codex es freischaltet.

## Sehr oft committen und pushen

Dein Kontingent kann mitten in der Arbeit enden. Nach **jedem** kleinen Teilschritt committen und sofort pushen
(`git push -u origin gemini/startablauf`), spätestens alle 15–20 Minuten. Jeder Commit lauffähig, Tests grün. Den
Abschnitt „Fortschritt“ unten bei jedem Commit pflegen (erledigt, offen, nächster konkreter Schritt, Testergebnis,
Abweichungen), so dass Codex oder Claude ohne deinen Verlauf übernehmen können. Wenn `git push` scheitert: nach jedem
Commit zusätzlich `git bundle create ../gemini-startablauf.bundle origin/main..HEAD` und im Fortschritt vermerken.

## Wunsch des Nutzers (03.12.2026)

Geführter Ablauf beim Öffnen der App, neue **Startseite** (`#/start`), ersetzt die Seite „Training“:

1. **Nutzer:** Auswahl; gibt es nur einen Nutzer, wird er automatisch genommen (Schritt übersprungen). Letzte Wahl
   merken (`util.store`, wie heute `myrun.user`).
2. **Sportart:** aus `GET /api/sports` (Abschnitt 5). „Laufen“ wählbar; „Radfahren“ sichtbar, solange
   `available: false` deaktiviert mit Hinweis „kommt bald“. Bei nur einer verfügbaren Sportart trotzdem anzeigen
   (vorausgewählt), damit der Ablauf gleich bleibt.
3. **Was:** „Heute geplant“ (Kalender), Workout aus der Bibliothek, **freies Training** auf einer Insel („Strecke
   ablaufen“ mit Insel-/Routenwahl, Geist) und „Sonstiges“ (Links zu Editor/Import und Kalender). Die vorhandenen
   Bausteine **wiederverwenden, nicht kopieren**: `workout-launch.js`, `course-walk-launch.js`, `course-choice-ui.js`,
   `ghost-ui.js`, `calendar-runs.js`, Logik aus `pages/training.js`.
4. **Gerät:** Laufen: gemerktes Laufband (Name/„gemerkt“ aus `GET /api/treadmill/known`) und HF-Gurt aus dem Profil.
   **Neu (Entscheidung des Nutzers 03.12.2026): In diesem Schritt wird die Verbindung hergestellt.** Beim Betreten
   des Schritts das gewählte Training laden (vorhandene Lade-Wege) und dann `POST /api/training/connect` aufrufen
   (Server auf `main`, siehe docs/WEB_API.md); Status sichtbar („verbindet …“, „bereit“, Fehler mit „Erneut versuchen“).
   „Weiter zum Start“ erst, wenn `band_ready` wahr ist. Keine eigene Verbindungslogik im Browser; der Server trennt nach
   5 min ohne Start selbst. Vor Arbeitsbeginn bzw. zwischendurch `git merge origin/main`. Rad: Platzhalter für die Rolle (die Endpunkte `/api/trainer…` aus
   Abschnitt 5 liefert später Codex; bis dahin nicht aufrufen).
5. **Start:** Training laden und starten mit den vorhandenen Bestätigungen und Abläufen (nichts davon weglassen), danach
   direkt in die **3D-Ansicht** (`#/3d`). Wo 3D auf dem Gerät nicht verfügbar ist (Regeln in `pages/scene3d.js`, z. B.
   Smartphone hochkant), stattdessen Live-Seite.

Weitere Anforderungen:

- Schritte als klare, große Karten (Tablet am Laufband, Bedienung mit dem Finger), „Zurück“ zu jedem vorigen Schritt,
  oben eine kleine Schrittanzeige (1 Nutzer · 2 Sportart · 3 Training · 4 Gerät · 5 Start). Getroffene Wahl bleibt beim
  Zurückgehen erhalten.
- Läuft bereits ein Training, zeigt die Startseite stattdessen „Training läuft“ mit Knöpfen „Zur 3D-Ansicht“ und „Live“.
- **Menü** (`app.js`, `NAV`/`ROUTES`): Start, Live, Strecke 3D, Historie, Kalender, Bibliothek, Inselkarte,
  Einstellungen. „Einstellungen“ mit zwei Bereichen: Nutzer (bisherige Seite `pages/users.js`) und Geräte (bisherige
  Laufband-Seite `pages/treadmill.js` samt Software-Update). Alte Links leiten weiter: `#/training` → `#/start`,
  `#/nutzer` → Einstellungen/Nutzer, `#/laufband` → Einstellungen/Geräte. Startseite ohne Hash: `#/start`, außer ein
  Training läuft (dann wie heute Live bzw. 3D).
- Die STOP-Leiste, Alarme, Banner und die automatische 3D-Umschaltung (`auto-3d.js`) funktionieren unverändert.
- **Server:** nur `src/myrun_training/sports.py` (`BIKE_AVAILABLE = False`, Liste der Sportarten) und der Endpunkt
  `GET /api/sports` in `web/api.py`, mit Test. Keine Änderung an Engine, Bluetooth oder Sicherheitslogik.
- Deutsch für alle Texte, Zahlenformat deutsch, keine persönlichen Daten.

## Tests

- Bestehende Tests anpassen, wo sich Routen/Menü ändern (z. B. `tests/test_web_ui.py`), ohne Prüfungen abzuschwächen.
- Node-Test für reine Logik (Schrittfolge, Überspringen bei einem Nutzer, Weiterleitungen), Python-Test für
  `/api/sports`.
- Playwright-Sichtprüfung mit Simulator nach Muster `tests/workout_rest_check.mjs` / `tests/leiste3d_check.mjs`:
  kompletter Ablauf mit einem und mit zwei Nutzern, Workout und freies Training, Start → 3D, Zurück-Knöpfe,
  Weiterleitungen, Rad deaktiviert; Tablet (1280×800) und Smartphone quer. Screenshots `docs/img/startablauf_*.png`.
- Alle Tests grün: `uv run --extra dev python -m pytest -q -x -p no:cacheprovider` und `node --test tests/*.test.mjs`.

## Doku

docs/WEB_UI.md, docs/BEDIENUNG.md (neuer Ablauf, Menü), docs/WEB_API.md (`/api/sports`). Relative Links prüfen,
auch in README.md und anderen Doku-Dateien, die auf „Training“ oder „Laufband“-Seite verweisen. `docs/STAND.md`
**nicht** ändern.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- **Commit 1 (erledigt):**
  - `src/myrun_training/sports.py` (`BIKE_AVAILABLE = False`, `list_sports()`) und Endpunkt `GET /api/sports` in `src/myrun_training/web/api.py` nach Schnittstelle in `docs/PLAN_CYCLING.md` Abschnitt 5 angelegt.
  - `src/myrun_training/web/static/api.js` um `api.sports()` und `api.trainingConnect(loadId)` ergänzt (ohne bestehende `gesture()`-Aufrufe oder Sicherheitslogik zu verändern).
  - Reine Startablauf- und Routing-Logik in `src/myrun_training/web/static/start-flow.js` (`START_STEPS`, `resolveRoute`, `initialStartStep`, `previousStep`, `canGoToStep`, `defaultSport`, `canContinueFromDevice`, `startTargetRoute`) umgesetzt.
  - Tests angelegt: `tests/test_sports.py` (Python) und `tests/startablauf.test.mjs` (Node, 12 Tests).
  - **Testergebnis:** `node --test tests/*.test.mjs` (87 passed), `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_sports.py tests/test_web_ui.py` (59 passed).
- **Commit 2 (erledigt):**
  - Neues 8-Punkte-Menü (`Start`, `Live`, `Strecke 3D`, `Historie`, `Kalender`, `Bibliothek`, `Inselkarte`, `Einstellungen`), Standardroute `#/start` (bzw. `#/live` bei aktivem Training) und Weiterleitungen (`#/training` → `#/start`, `#/nutzer` → `#/einstellungen/nutzer`, `#/laufband` → `#/einstellungen/geraete` inkl. Query- und `location.search`-Erhalt) in `src/myrun_training/web/static/app.js` und `index.html` eingebaut.
  - Neue Seite `src/myrun_training/web/static/pages/settings.js` mit den Reitern „Nutzer“ (`pages/users.js`) und „Geräte“ (`pages/treadmill.js` samt Update) und sauberem `destroy()`-Aufräumen angelegt.
  - `src/myrun_training/web/static/auto-3d.js` um `'start'` ergänzt; Grundgerüst `src/myrun_training/web/static/pages/start.js` angelegt.
  - `workout-launch.js` und `course-walk-launch.js` rückwärtskompatibel um `wizard`-Modus, `onStateChange`, `canProceed()`, `unavailableReason()`, `summary()` und `loadSelected()` erweitert (Kalender und `pages/training.js` unverändert).
  - Tests ergänzt/aktualisiert: `tests/test_startablauf.py` (neu), `tests/auto3d.test.mjs`, `tests/test_web_ui.py`.
  - **Testergebnis:** `node --test tests/*.test.mjs` (88 passed), `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_startablauf.py tests/test_auto3d.py tests/test_web_ui.py tests/test_app_icon.py tests/test_sports.py tests/test_h12.py` (green).
- **Commit 3 (erledigt):**
  - Vollständiger geführter 5-Schritte-Startablauf in `src/myrun_training/web/static/pages/start.js` umgesetzt:
    - Aktives Training zeigt Karte „Training läuft“ mit „Zur 3D-Ansicht“ (`#/3d`) und „Live“ (`#/live`).
    - Schrittanzeige (`1 Nutzer · 2 Sportart · 3 Training · 4 Gerät · 5 Start`) mit direktem Rücksprung zu abgeschlossenen Schritten; getroffene Wahl bleibt erhalten.
    - Schritt 1 (Nutzer): bei 1 Nutzer automatisch gewählt und übersprungen; bei >1 Nutzer große Karten + `store('myrun.user')`; bei 0 Nutzern Link zu `#/einstellungen/nutzer`.
    - Schritt 2 (Sportart): aus `GET /api/sports`, „Laufen“ vorausgewählt, „Radfahren“ sichtbar deaktiviert mit „kommt bald“, immer angezeigt.
    - Schritt 3 (Training): „Heute geplant“ (`calendar-runs.js`), „Workout aus der Bibliothek“ (`workout-launch.js`), „Freies Training / Strecke ablaufen“ (`course-walk-launch.js`), „Sonstiges“ (Editor, Bibliothek/Import, Kalender) – bestehende Bausteine wiederverwendet.
    - Schritt 4 (Gerät): zeigt gemerktes Laufband (`GET /api/treadmill/known`) und HF-Gurt aus Profil; lädt Training und ruft `POST /api/training/connect` beim Betreten auf, Status („verbindet …“, „Laufband bereit“, Fehler + „Erneut versuchen“), „Weiter zum Start“ erst bei `band_ready === true`; kein eigener Trenn-Timer im Browser; Rad nur Platzhalter ohne `/api/trainer…`.
    - Schritt 5 (Start): Zusammenfassung, unveränderte Sicherheitsbestätigung, `START` (`api.start(loadId)`), danach direkte Navigation nach `#/3d` bzw. `#/live` gemäß `startTargetRoute` / `detectDevice()`.
  - Touch-freundliche, responsive Stilregeln in `src/myrun_training/web/static/style.css` (`.settings-tabs`, `.start-steps`, `.start-cards`, `.start-card`, `.start-nav`, Querformat-Anpassung) ergänzt.
  - Interne Links in `pages/live.js`, `pages/library.js`, `pages/calendar.js` auf `#/start` und `#/einstellungen/nutzer` umgestellt; Verdrahtungs- und CSS-Tests in `tests/test_startablauf.py` ergänzt.
  - **Testergebnis:** `node --test tests/*.test.mjs` (88 passed), `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_web_ui.py tests/test_startablauf.py tests/test_auto3d.py tests/test_sports.py tests/test_h12.py` (108 passed).
- **Commit 4 (erledigt):**
  - Playwright-Sichtprüfung `tests/startablauf_check.mjs` mit lokalem Simulator (`--sim`, synthetische Nutzer `Testläufer A` und `Testläufer B`) erstellt und erfolgreich ausgeführt (`OK`, Exit-Code 0, keine `pageerror` / JS-`console.error`).
  - Geprüft: 8-Punkte-Menü, 1-Nutzer-Überspringen, 2-Nutzer-Auswahl, „Radfahren“ deaktiviert („kommt bald“), Workout-Ablauf und Freies Training (Strecke ablaufen) bis `band_ready` in Schritt 4 und `START` → direkt `#/3d`, Zurück-Knopf mit Erhalt der Wahl, „Training läuft“-Karte auf `#/start` und automatische Live-Startseite bei laufendem Training, Weiterleitungen (`#/training?modus=strecke`, `/?strava=ok#/nutzer`, `#/laufband`), Einstellungen-Reiter sowie Tablet (1280×800) und Smartphone quer (844×390) ohne horizontales Überlaufen.
  - 8 Screenshots unter `docs/img/startablauf_*.png` erzeugt und visuell geprüft (`tablet_nutzer`, `tablet_sportart`, `tablet_training`, `tablet_geraet`, `tablet_start`, `tablet_einstellungen`, `phone_sportart`, `phone_training`).
- **Commit 5 (erledigt):**
  - Dokumentation aktualisiert: `docs/WEB_API.md` (`GET /api/sports`, Verweise auf Einstellungen/Geräte und Strava-Weiterleitung), `docs/WEB_UI.md` (8-Punkte-Menü, 5-Schritte-Startablauf, Einstellungen, Weiterleitungen, `auto-3d.js`, Strecke ablaufen), `docs/BEDIENUNG.md` (neuer Ablauf & Menü), `README.md` sowie betroffene `docs/*.md` (`3D.md`, `FEHLERSUCHE.md`, `GARMIN.md`, `GERAETETEST.md`, `HF.md`, `INSTALLATION.md`, `SICHERHEIT.md`, `STRAVA.md`, `VIRTUELLER_KURS.md`). `docs/STAND.md` blieb unverändert.
  - Relative Markdown-Links geprüft: 311 relative Links in den 13 geänderten Doku-Dateien (davon 114 in `README.md`, `docs/WEB_UI.md`, `docs/BEDIENUNG.md`, `docs/WEB_API.md`), 0 fehlend.
  - **Vollständiger Testlauf:**
    - `node --test tests/*.test.mjs`: **88 passed, 0 failed**.
    - `uv run --extra dev python -m pytest -q -x -p no:cacheprovider`: **1479 passed, 31 skipped, 0 failed** (`uv.lock` danach entfernt).
    - Playwright (`tests/startablauf_check.mjs`): **OK** (Exit-Code 0, 8 Screenshots visuell geprüft).
- **Commit 6 (erledigt – Abschlussstand):**
  - Unabhängige Prüfung durchgeführt: alle Schnittstellen (`GET /api/sports`, `POST /api/training/connect`), Sicherheits- und Datenschutzregeln, Wiederverwendung bestehender Module, Weiterleitungen, 8-Punkte-Menü, Linkprüfung und Tests ohne Beanstandung.
  - Befund aus der Prüfung behoben: `config_address` wird in `formatKnownTreadmill()` (`src/myrun_training/web/static/pages/start.js`) nun vor `remembered` geprüft (Vorrang der `config.toml`-Adresse); die 8 Screenshots `docs/img/startablauf_*.png` in `docs/WEB_UI.md` verlinkt; `uv.lock` entfernt.
  - **Abschließendes Testergebnis:**
    - `node --test tests/*.test.mjs`: **88 passed, 0 failed**.
    - `uv run --extra dev python -m pytest -q -x -p no:cacheprovider`: **1479 passed, 31 skipped, 0 failed** (gezielt nach dem 2-Zeilen-Fix erneut geprüft: `69 passed`).
    - Playwright (`tests/startablauf_check.mjs`): **OK** (Exit-Code 0).
- **Offen:** nichts – Auftrag vollständig umgesetzt, bereit für Prüfung und Merge durch Claude.
- **Nächster konkreter Schritt:** Prüfung und Merge von `gemini/startablauf` durch Claude.
- **Abweichungen:** keine.

