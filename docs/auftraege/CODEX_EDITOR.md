# Auftrag für Codex: Workout-Editor ausbauen, Rad-Texte statt Lauf-Texte

**Branch:** `codex/editor` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte zuerst
lesen –, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/BEDIENUNG.md](../BEDIENUNG.md), [docs/ZWO.md](../ZWO.md), [docs/RAD.md](../RAD.md). Umfang ca. 1–1½ Tage.
Claude prüft und führt nach OK des Nutzers nach `main` zusammen.

Hintergrund (Rückmeldung des Nutzers 05.12.2026): Im Editor fehlen verschachtelte Wiederholungen, Kopieren und fertige
Bausteine, und die Pace lässt sich nur als % der Referenz-Pace oder in km/h eingeben. Außerdem steht in der Oberfläche oft
„Lauf“/„laufen“, auch wenn Radfahren gewählt ist (z. B. beim Geist).

## Sehr oft committen und pushen

Nach jedem Punkt (bei Punkt 1 auch nach Teilschritten) committen und sofort `git push -u origin codex/editor`, spätestens
alle 15–20 Minuten. Jeder Commit lauffähig, Tests grün. Abschnitt „Fortschritt“ unten bei jedem Commit pflegen (erledigt,
offen, nächster Schritt, Testergebnis, Abweichungen). Bei Push-Fehler:
`git bundle create ../codex-editor.bundle origin/main..HEAD` und im Fortschritt vermerken. `docs/STAND.md` nicht ändern,
`uv.lock` nie committen.

## Sicherheit (verbindlich)

- Keine neuen Befehle an Laufband oder Rolle. Grenzen (Tempo, Steigung) erzwingt weiter der Server; eine neue Tempo-Art
  muss durch **dieselben** Grenzen laufen wie `absolute` (Workout-Prüfung `SPEED_RANGE`, Nutzer- und globale Grenze beim
  Laden/Ablauf). Nichts darf die bestehende Begrenzung umgehen.
- Bestehende Workouts (Bibliothek, Kalender, Importe) müssen unverändert laden und gleich ablaufen. Format-Erweiterungen
  sind abwärtskompatibel; alte Dateien brauchen keine Umwandlung.
- Keine Änderung an Ablauf, Verbindungsverlust-Verhalten oder Sicherheitslogik des Bandes.

## Punkte

1. **Verschachtelte Wiederholungen** (`workouts/model.py` und alle Verbraucher):
   - Eine Wiederholung darf neben Segmenten auch Wiederholungen enthalten. Tiefe höchstens 3 Ebenen; Gesamtzahl der
     aufgelösten Schritte begrenzen (z. B. 1000) mit verständlicher Fehlermeldung.
   - Alle Verbraucher anpassen: `resolve()` (Schrittnummern/„Wiederholung i/n“ sinnvoll für verschachtelte Ebenen),
     `summary`, `library.py` (Segmentzählung), ZWO-Export (`zwo.py`: Zwift kennt keine Verschachtelung – innere
     Wiederholungen ausrollen oder flach exportieren, mit Warnung wo nötig), FIT-Import (`workouts/fit.py`: verschachtelte
     `repeat_until_steps_cmplt` wenn vorhanden), Kalender/Intervals.icu-Übernahme, Anzeigen (Live, 3D-Schrittliste,
     Restdauer) – vorher mit `grep` alle Stellen suchen, die `Repeat`/`"repeat"` auswerten.
   - Editor (`web/static/pages/editor.js`): Wiederholung innerhalb einer Wiederholung anlegen, verschieben, löschen;
     klar erkennbare Einrückung, am Smartphone (390 px) bedienbar.
2. **Kopieren und Bausteine im Editor:**
   - Jeder Abschnitt (Segment oder ganze Wiederholung) hat **„Duplizieren“** (Kopie direkt darunter).
   - **Bausteine** einfügen aus einer festen Liste (nur Oberfläche, Werte als Vorschlag, danach frei änderbar), getrennt
     nach Sportart: Laufen z. B. „Einlaufen 10 min“, „Auslaufen 10 min“, „Intervalle 5 × (3 min schnell / 2 min locker)“,
     „Pyramide 1-2-3-2-1 min“, „Steigerungsläufe 4 × 20 s“, „Bergintervalle 6 × 2 min mit Steigung“; Rad z. B.
     „Einfahren 10 min“, „Ausfahren 10 min“, „Sweet Spot 3 × 10 min“, „VO2max 5 × 3 min“, „Over-Unders“, „Kadenz-Drills“.
     Werte relativ (Laufen: % der Referenz-Pace, Rad: % FTP), damit sie für jeden Nutzer passen.
   - Eigene Bausteine speichern ist **nicht** Teil dieses Auftrags.
3. **Absolute Pace als eigene Tempo-Art** (Entscheidung des Nutzers 05.12.2026):
   - Neue Tempo-Art `pace_absolute` mit `pace_s_per_km_start`/`pace_s_per_km_end` (Rampe wie bei km/h). Im Editor
     „Pace (min/km)“, Eingabe `m:ss`, wird so gespeichert und beim Öffnen genau so angezeigt.
   - Beim Auflösen wird daraus km/h, gerundet auf 0,1 km/h wie beim Band; Prüfung gegen `SPEED_RANGE` (Fehlermeldung in
     Pace und km/h). Nur für Laufen.
   - ZWO-Export/-Import, Vorschau, Zusammenfassung, `docs/BEDIENUNG.md`-Formatbeschreibung anpassen.
4. **Rad-Texte statt Lauf-Texte** (nur Oberfläche, `web/static/`):
   - Überall, wo die Sportart bekannt ist (Startablauf, Kalender, Geist, Live, 3D, Historie, Beenden-Rückfrage, Sprüche-
     Hinweis, Bots-Hinweis …), bei Rad die passenden Wörter: z. B. „Beste Fahrt“/„Letzte Fahrt“ statt „Bester Lauf“/
     „Letzter Lauf“, „Geplante Einheiten“ bzw. „Fahrten“ statt „Läufe“, „Weiterfahren“ statt „Weiter laufen“, „Die Fahrt
     wird gespeichert“, „Kein Training geplant“. Neutral formulieren, wo die Sportart nicht bekannt ist.
   - Vorgehen: `grep` nach `Lauf|lauf|Läuf|Läufer` in `web/static` (ohne `vendor/`), jede Fundstelle einordnen. Bewusst
     unverändert lassen: „Laufband“, Namen (Bots, Orte wie „Zum Laufenden Fass“), Funktionen, die es nur beim Laufen gibt
     („Strecke ablaufen“, Referenz-Paces), und die Lauf-Texte beim Laufen selbst.
   - Eine kleine reine Hilfsfunktion (z. B. `sportWords(sport)`) statt verstreuter Bedingungen.

## Tests

- pytest: verschachtelte Wiederholungen (Prüfung, Tiefe/Grenze, `resolve`, Summen, ZWO-Export ausgerollt, FIT-Import),
  `pace_absolute` (Umrechnung, Rundung, Grenzen, Abwärtskompatibilität alter Workouts), Verdrahtung der Oberfläche
  (Muster `tests/test_web_ui.py`, `tests/test_rad_ui.py`).
- Node-Tests für reine Logik (Pace-Eingabe, Bausteine, Duplizieren/Verschachteln im Editor-Modell, `sportWords`).
- Playwright: neue Prüfung `tests/editor_check.mjs` (Workout mit Wiederholung in Wiederholung, Baustein, Duplizieren,
  Pace-Eingabe anlegen, speichern, wieder öffnen, laden; Desktop und 390×844). Rad-Texte in `rad_ui_check` prüfen
  (keine Lauf-Wörter in Geist-Auswahl, Startablauf, Live und Beenden-Rückfrage bei Rad).
- Bestehende Prüfungen müssen grün bleiben: `navigation_check`, `rad_ui_check`, `startablauf_check`, `leiste3d_check`,
  `workout_rest_check`, `routenrest_check`, `devsim_check`, `plusminus_check`.
- Läufe: `uv run --extra dev --extra garmin python -m pytest -q -p no:cacheprovider`, `node --test tests/*.test.mjs`,
  Playwright: `NODE_PATH=$(npm root -g) CHROMIUM=/opt/pw-browsers/chromium MYRUN_CLI=$PWD/.venv/bin/myrun-training node tests/<x>.mjs <tmpdir>`.
- Doku: docs/BEDIENUNG.md (Editor, Format), docs/ZWO.md (Export verschachtelter Wiederholungen), docs/WEB_API.md falls
  betroffen; Screenshots des Editors in `docs/img/` (Desktop 1280×800, Smartphone 390×844).

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- Punkt 1a: Das Trainingsmodell erlaubt drei Wiederholungsebenen und höchstens 1.000 aufgelöste Schritte.
  Bibliothek und Zusammenfassung zählen verschachtelte Segmente. Der ZWO-Export rollt sie mit Warnung aus,
  der FIT-Import prüft geschachtelte Schrittbereiche. Der Intervals.icu-Kalender nutzt denselben FIT-Import.
  Gezielte Prüfung: 76 pytest- und 137 Node-Tests grün. Als Nächstes folgen Editor und Schrittanzeige.
- Punkt 1b: Im Editor lassen sich innere Wiederholungen anlegen, verschieben und entfernen.
  Live und 3D zeigen bei verschachtelten Intervallen die Folge der Wiederholungsnummern. Die Rad-Vorschau
  erkennt FTP-Ziele auch in inneren Wiederholungen. Gezielte Prüfung: 88 pytest- und 141 Node-Tests grün.
  Im Simulator auf 1280 × 800 und 390 × 844 angelegt, verschoben, gespeichert, geöffnet und geladen.
  Als Nächstes folgen Duplizieren und Bausteine.
- Punkt 2: Duplizieren kopiert auch verschachtelte Wiederholungen vollständig. Für Laufen und Radfahren stehen je
  sechs bearbeitbare Bausteine bereit. Die Sportwahl wird beim Anlegen festgelegt. Für Rad-Workouts stehen relative
  FTP-Ziele, Watt-Ziele und „halten“ mit Leistungsvorschau zur Verfügung. 99 gezielte pytest- und 143 Node-Tests
  grün. Playwright hat Kopien sowie Lauf- und Rad-Bausteine geprüft. Als Nächstes folgt absolute Pace.
- Punkt 3: Laufworkouts speichern absolute Pace als Start- und optionalen Endwert in ganzen Sekunden pro Kilometer.
  Die Vorschau und Ausführung verwenden die nach Prüfung gegen den bestehenden Tempobereich gerundeten km/h.
  ZWO hält die Pace im MyRun-Rückimport exakt fest und gibt anderen Programmen relative `Power` mit Warnung mit.
  52 gezielte Modell- und ZWO-Tests grün. Playwright hat die Pace-Rampe auf Desktop und Smartphone angelegt,
  gespeichert, geöffnet und im Simulator geladen. Beide Screenshots liegen in `docs/img/`. Als Nächstes folgen
  Rad-Bezeichnungen und die abschließenden Prüfungen.
- Punkt 4: Start, Geist-Auswahl, Live, 3D und Historie verwenden für Radfahrten passende Begriffe. Auch Hinweise
  und Sprüche in der Fahrt, Mitfahrer, die Schatzkarte und die Beenden-Rückfrage sind angepasst. Ansichten ohne
  bekannte Sportart können neutral formulieren. Die Sportart „Laufen“, Laufband- und Sicherheitshinweise, reine
  Laufoptionen, Eigennamen von Bots und Orten sowie technische Bezeichner behalten ihre Bedeutung.
  Gezielte pytest-Prüfung der Web-Oberfläche und Rad-Playwright mit Lauf-Gegenprobe bestanden.
- Abschlussprüfung: Beim Sportwechsel aktualisiert sich die Spruchanzeige und räumt den letzten Spruch der
  vorigen Sportart ab. Die absolute Pace wird durch dieselben wirksamen Nutzer- und globalen Tempogrenzen geführt
  wie absolute km/h. Im Engine-Diff steht ausschließlich das Anzeigefeld `repeat_path` in `_step_brief`.
  Vollständiger pytest-Lauf: 1710 bestanden, 2 übersprungen. Für die Spruchanzeige und Rad-Oberfläche
  nach dem letzten Frontend-Feinschliff: 14 gezielte pytest-Prüfungen und 148 Node-Tests bestanden.
  Playwright im Simulator: `editor_check` (1280 × 800 und 390 × 844), `rad_ui_check`, `navigation_check`,
  `startablauf_check`, `leiste3d_check`, `workout_rest_check`, `routenrest_check`, `devsim_check` und
  `plusminus_check`. Der Editor-Check bedient Speichern und Wiederöffnen im Browser und lädt über die
  Trainings-API im Simulator. Die lokale Testumgebung verwendete `opentelemetry-api==1.45.0` wegen
  einer Inkompatibilität zwischen FastAPI und dem neueren OpenTelemetry. Das Paket bleibt eine lokale
  Testeinstellung. Im Basislauf auf `e73c279` hatten `test_training_flow` und `test_manual_upload_endpoint`
  Simulator-Zeitüberschreitungen. Beide bestanden isoliert auf der Basis sowie im vollständigen Branch-Lauf.
  Die Abnahme des Branches steht an.
