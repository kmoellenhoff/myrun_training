# Auftrag für Codex: Startablauf behält seinen Stand, schlankeres Menü

**Branch:** `codex/navigation` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte zuerst
lesen –, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/WEB_UI.md](../WEB_UI.md), [docs/BEDIENUNG.md](../BEDIENUNG.md), [GEMINI_STARTABLAUF.md](GEMINI_STARTABLAUF.md)
(Aufbau des Startablaufs). Nur Oberfläche (`web/static/`), **keine Server-Änderung**. Umfang ca. ½–1 Tag.
Claude prüft und führt nach OK des Nutzers nach `main` zusammen.

Hintergrund (Rückmeldung des Nutzers 04.12.2026): Geht man aus dem Startablauf in die Einstellungen (z. B. über „FTP im
Profil eintragen“, „Geräte verwalten“, „Im Profil einrichten“) und zurück, beginnt der Ablauf von vorn (Nutzer,
Sportart, Training …). Außerdem sind acht gleichrangige Menüeinträge zu viel, besonders am Smartphone. Der Startablauf
soll das Hauptmenü sein.

## Sehr oft committen und pushen

Nach jedem Punkt committen und sofort `git push -u origin codex/navigation`, spätestens alle 15–20 Minuten. Jeder Commit
lauffähig, Tests grün. Abschnitt „Fortschritt“ unten bei jedem Commit pflegen (erledigt, offen, nächster Schritt,
Testergebnis, Abweichungen). Bei Push-Fehler: `git bundle create ../codex-navigation.bundle origin/main..HEAD` und im
Fortschritt vermerken. `docs/STAND.md` nicht ändern, `uv.lock` nie committen.

## Sicherheit (verbindlich)

- Keine Server-Änderung, keine neuen API-Aufrufe mit Wirkung auf Band oder Rolle. Bestehende Abläufe (Laden, Verbinden,
  Start mit Sicherheits-Häkchen, ERG-Rückfragen) bleiben unverändert.
- Die **STOP-Leiste** bleibt auf jeder Seite und in jedem Menüzustand sichtbar und bedienbar; kein Menü/Overlay darf
  sie verdecken.
- Ein wiederhergestellter Zwischenstand darf **nie** selbst etwas laden, verbinden oder starten. Er füllt nur die
  Auswahl vor; Laden/Verbinden passiert wie heute erst durch die Aktionen des Nutzers bzw. beim Betreten von Schritt 4.
  Das Sicherheits-Häkchen in Schritt 5 wird nie gemerkt.

## Punkte

1. **Startablauf merkt sich seinen Stand** (`pages/start.js`, `start-flow.js`):
   - Gemerkt pro Browser-Tab (`sessionStorage`, alle Zugriffe in `try/catch`, ohne Speicher funktioniert alles wie heute):
     Nutzer, Sportart, Trainingsart und Auswahl (Workout/freies Training, Insel/Route/Modus, Geist, Startoptionen des
     Schritts 3) und der zuletzt offene Schritt. Keine personenbezogenen Daten außer der Nutzer-ID.
   - Rückkehr auf `#/start`: Ablauf steht wieder im gemerkten Schritt mit der gemerkten Auswahl. Ist etwas inzwischen
     ungültig (Nutzer/Workout gelöscht, Sportart nicht verfügbar), auf den ersten betroffenen Schritt zurückfallen, mit
     kurzem Hinweis.
   - Schritt 4/5: Beim Zurückkehren gilt die heutige Logik (Schritt 4 lädt/verbindet beim Betreten wie bisher); ist das
     Training bereits geladen und verbunden (`snapshot` bereit, gleicher `load_id`), direkt weiter wie heute.
   - Verfällt: nach Trainingsende (Zustand fertig/abgebrochen gesehen), mit Knopf **„Neu beginnen“** (im Ablauf sichtbar,
     setzt auf Schritt 1 zurück) und wenn ein anderes Gerät/Fenster ein anderes Training geladen hat (`load_id` passt
     nicht) – dann wie heute aus dem Snapshot übernehmen.
   - Links aus dem Startablauf in die Einstellungen erhalten einen Rückweg: z. B. `#/einstellungen/nutzer?from=start`
     (bzw. vorhandene Abfrage-Syntax der App). In den Einstellungen erscheint dann oben ein deutlicher Knopf
     **„← Zurück zum Training“**, der auf `#/start` führt (Stand bleibt). Ohne `from=start` kein Knopf.
2. **Schlankeres Menü** (`app.js` `NAV`/`buildHeader`, `style.css`):
   - Immer sichtbar: **Training** (= heutiges „Start“, Route `#/start` bleibt), **Live** und **Strecke 3D** nur wenn ein
     Training geladen ist oder läuft (Zustand nicht leer/idle – an vorhandener Zustandslogik orientieren, z. B.
     `ACTIVE_STATES`/`ready`), **Historie**, und ein Menü **„⋮ Mehr“** mit **Bibliothek**, **Kalender**, **Inselkarte**,
     **Einstellungen**.
   - Während eines laufenden Trainings (aktive Zustände): in der Leiste nur **Live** und **Strecke 3D** plus „⋮ Mehr“
     (darin alles andere), damit man nicht versehentlich die Trainingsansicht verlässt.
   - Alle Routen bleiben erreichbar (`#/bibliothek`, `#/kalender`, `#/karte`, `#/einstellungen…`, `#/editor`); aktive Seite
     hinter „Mehr“ wird am Knopf „Mehr“ markiert (z. B. „⋮ Einstellungen“ oder Hervorhebung).
   - „Mehr“ als zugängliches Aufklappmenü (Knopf mit `aria-expanded`, Tastatur bedienbar, schließt bei Auswahl, Esc und
     Klick daneben). Smartphone: Leiste einzeilig; das bisherige Hamburger-Menü (`#menu`) nur behalten, wenn es dann noch
     nötig ist – sonst entfernen. STOP-Leiste nie verdeckt.
   - Kurze Weiterleitung für alte Lesezeichen ist nicht nötig (Routen bleiben gleich).
3. **Doku und Screenshots:** docs/BEDIENUNG.md (Menü, Startablauf: Stand bleibt, „Neu beginnen“, Rückweg), docs/WEB_UI.md,
   betroffene Screenshots in `docs/img/` neu erzeugen (Desktop 1280×800 und Smartphone 390×844).

## Tests

- Node-Tests für reine Logik (z. B. Sichtbarkeit der Menüeinträge je Zustand, Serialisieren/Prüfen des gemerkten Stands
  inkl. ungültiger/alter Daten), Verdrahtung in pytest (Muster `tests/test_web_ui.py`, `tests/test_rad_ui.py`).
- Playwright: `tests/startablauf_check.mjs` erweitern: Ablauf bis Schritt 3 (Laufen und Rad), Wechsel in die
  Einstellungen über einen Link aus dem Ablauf, „Zurück zum Training“ → gleicher Schritt und gleiche Auswahl; „Neu
  beginnen“; nach Trainingsende neuer Ablauf. Menü: Einträge im Leerlauf, mit geladenem Training und während des
  Trainings; „Mehr“ auf Desktop und 390×844, keine Überdeckung der STOP-Leiste.
- Bestehende Prüfungen müssen grün bleiben (sie navigieren teils über Menülinks – bei Bedarf auf Routen/„Mehr“
  anpassen, nicht abschwächen): `rad_ui_check`, `startablauf_check`, `leiste3d_check`, `workout_rest_check`,
  `routenrest_check`, `devsim_check`, `plusminus_check`.
- Läufe: `uv run --extra dev --extra garmin python -m pytest -q -p no:cacheprovider`, `node --test tests/*.test.mjs`,
  Playwright: `NODE_PATH=$(npm root -g) CHROMIUM=/opt/pw-browsers/chromium MYRUN_CLI=$PWD/.venv/bin/myrun-training node tests/<x>.mjs <tmpdir>`.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- Punkt 1 umgesetzt. Der Startablauf merkt Auswahl und Schritt je Tab. Der Rückweg aus den Einstellungen
  stellt den Entwurf wieder her. „Neu beginnen“ setzt auf Schritt 1 zurück. Der Ablauf prüft veraltete
  Auswahlen, Trainingsende und eine fremde `load_id`. Beim Wiederherstellen erfolgen nur Lesezugriffe.
  Die Sicherheitsbestätigung muss neu gesetzt werden. Node-Prüfungen und der Playwright-Startablauf
  mit altem sowie mit neuem Menü bestanden. Die gezielte Python-Prüfung mit dem vorbereiteten Menü
  meldete 84 bestandene Tests. Vier zeitabhängige Simulator-Tests bestanden im gezielten Nachlauf.
  Die Vollsuite läuft zum Zeitpunkt dieses Zwischenstands noch.
  Als Nächstes folgt das schlankere Hauptmenü.
- Punkt 2 umgesetzt. Das Hauptmenü setzt Training und Historie je nach Trainingszustand direkt in die Leiste
  oder unter „Mehr“. Live und Strecke 3D erscheinen mit geladenem Training. Die Browserprüfung bestätigt die
  Menüzustände, Tastaturbedienung und den freien STOP-Knopf am Desktop sowie am Smartphone hoch und quer.
  Die Browserprüfungen behalten ihre bisherigen Anforderungen. Für die ausblendende 3D-Leiste wecken sie
  die Bedienelemente vor einem Klick. Der Radtest synchronisiert die im Simulator angezeigte Leistung vor
  dem ERG-Wechsel mit dem erwarteten Messwert. Alle acht Playwright-Prüfungen und alle 19 Node-Testdateien
  bestanden. Die Python-Vollsuite für das Menü meldete 1671 bestanden, 2 übersprungen und 4 Zeitfehler.
  Alle zwölf betroffenen Fälle aus Baseline und Zwischenständen bestanden im gemeinsamen Nachlauf ohne
  parallelen Browser. Die serielle Python-Abnahme läuft noch. Als Nächstes folgen Doku und Screenshots.
- Punkt 3 abgeschlossen. Bedienungs- und Oberflächendoku beschreiben Menü, Rückweg und Wiederherstellung.
  Menü und Rückweg sind am Desktop (1280 × 800) und Smartphone (390 × 844) mit Testprofilen abgebildet.
  Die vorhandenen acht Bilder des Startablaufs wurden erneuert. Relative Links und PNG-Dateien sind geprüft.
- Abschlussprüfung: Serielle Python-Vollsuite mit `dev` und `garmin` bestanden (1675 grün, 2 optional
  übersprungen). Alle 19 Node-Testdateien und acht Playwright-Prüfungen im Chromium-Simulator sind grün.
  Für die lokale Python-Testumgebung wurde die zu FastAPI passende OpenTelemetry-API 1.45.0 installiert.
  Die temporären Garmin-Testdaten lagen unter dem Workspace, damit `platformdirs` das Verzeichnis akzeptiert.
  Die Quelländerungen betreffen ausschließlich die Weboberfläche. [Menü und Bilder](../WEB_UI.md#seiten)
