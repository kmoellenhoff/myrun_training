# Auftrag H14: Schatzkarte, Abzeichen, goldene Truhe

Freigabe des Nutzers (30.11.2026). Plan: [3D_THEMEN.md](../3D_THEMEN.md) (Schatztruhen, Schatzkarte, Easter Egg
Gummiente, Abzeichen). Reine Anzeige/Auswertung – keine Befehle ans Laufband. Persönliche Daten bleiben lokal im
`data_dir` des Nutzers (nicht ins Repo, keine Weitergabe).

## Server
- Neues Modul `badges.py` (o. ä.): Auswertung eines gespeicherten Laufs (summary.json + Samples, Kantenfolge
  `course3d.route` aus H11/H11c, Geist-Ergebnis H12, Runden) → Fortschritt je Nutzer in `<data_dir>/…/<user>/treasure.json`
  (atomar schreiben). Aufruf beim Speichern der Historie (Fehler dürfen das Speichern nie verhindern – Hinweis wie bei den
  Bildern) und als **Neuberechnung aus allen bisherigen Läufen** (idempotent; CLI `badges rebuild --user` und
  `POST /api/users/{id}/treasure/rebuild`).
- **Schatzkarte:** je 3D-Kurs mit Wegenetz die gelaufenen Kanten (Anzahl Passagen, erstes Datum), Abdeckung in % der
  Netzlänge. Alte Kantenfolgen über die vorhandene Altlauf-Logik (`geomap._legacy_edges`) normalisieren.
- **Abzeichen** (eigene deutsche Namen, kurze Beschreibung, Datum, Lauf-ID; einmal je Nutzer, Zähler wo sinnvoll):
  - Inselrunden: erste vollständige Küstenrunde; jede der Routen einmal vollständig gelaufen; „Alle Wege“ (100 % Netz).
  - Orte: Gipfel (Fächerpalmenhöhe), Leuchtturm-Kap, Windseildorf, Treibholzriff, Stadion betreten, 10 Stadionrunden in
    einem Lauf.
  - **Gummiente gefunden:** Lage der Ente als (Kante, Versatz) beim Kursbau bestimmen (nächster Wegpunkt); gefunden, wenn
    der Lauf diese Stelle passiert hat (± 15 m). Die Ente bleibt sonst geheim (nicht in der Karte, nicht in API-Antworten
    vor dem Finden).
  - Distanz: 1 km, 5 km, 10 km, Halbmarathon (in einem Lauf).
  - Geist: „Geist geschlagen“ (Bester/Letzter Lauf, Endabstand > 0), „Pace-Geist bezwungen“.
  - Duell: alle schnelleren Intervalle eines Laufs gehalten (gleiche Regel wie H13: Mittel ≥ Soll − 0,3 km/h, nur
    `running`), aus den Samples/Runden serverseitig berechnet.
  - **Goldene Truhe:** persönliche Bestleistung auf demselben Kurs (Kurs-Schlüssel aus H12, höchste Durchschnitts-
    geschwindigkeit, mindestens zweiter Lauf auf diesem Kurs).
- API: `GET /api/users/{id}/treasure` → `{courses: {<course_id>: {edges: {edge_id: {count, first}}, coverage_pct}},
  badges: [...], new_badges_of_last_run: [...]}`; summary.json des Laufs bekommt `badges_earned` (neu in diesem Lauf).

## Oberfläche
- Seite **Inselkarte**: Umschalter „Meine Schatzkarte“ (Nutzerwahl wie auf anderen Seiten): gelaufene Wege farbig
  (je nach Häufigkeit kräftiger), ungelaufene als „Nebel“/gestrichelt, Abdeckung in %, Truhen-Symbole an erreichten Orten.
  Gilt für 2D und 3D-Ansicht. Die Ente erscheint erst nach dem Finden.
- **Abzeichen-Übersicht** (auf der Inselkarte-Seite und in der Historie je Lauf „neu erhalten“): eigene schlichte
  SVG-Symbole (Truhe, Ente, Gipfel, Leuchtturm, Stadion, Geist, Lorbeer …), keine fremden Grafiken.
- Trainingsende (Live-Seite und Übersichtsbild/Historie): „Neue Abzeichen“ mit Symbolen.
- 3D während des Laufs: kleine Einblendung, wenn die Ente passiert wird („Gummiente gefunden!“) – nur Anzeige, die
  verbindliche Auswertung macht der Server am Ende. Goldene Truhe: am Ziel/Truhe-Effekt, wenn der Lauf als Bestleistung
  gewertet wird (nach dem Speichern).

## Dateien
Neu: `badges.py` (Server), `3d/treasure.js` (nur Anzeige-Logik, ohne `api`/`fetch`/`WebSocket`), ggf. `treasure-ui.js`
(außerhalb von `3d/`), Tests `tests/test_h14.py`. Ändern: `history.py` (Aufruf nach dem Speichern), `web/api.py`
(Abschnitt Schatzkarte), `cli.py` (Unterbefehl), `pages/karte.js`/`karte-model.js`/`karte.css`, `pages/history.js`,
`pages/live.js` (Trainingsende, markierter Block), `pages/scene3d.js` (kleiner markierter Block `// ===== H14`),
`images.py` o. ä. nur falls das Übersichtsbild „Neue Abzeichen“ zeigen soll (optional), Doku.
**Nicht anfassen (Codex: Kalender-Pfad + Spruch Vorsprung):** Kalender-Abschnitt in `web/api.py`, `pages/calendar.js`,
Kalender-Laden in `pages/training.js`, `3d/banter.js`, `3d/sprueche.*`. Tabu wie immer: Engine-Befehle/Sicherheit,
`fit/*`, `ble/*`, `3d/hud.*`, `3d/engine.js`, `vendor/three/*`, Figuren-Dateien (`3d/avatar.js`, `3d/ghost.js`).

## Tests
Auswertung je Abzeichen (inkl. Altläufe, Neuberechnung idempotent, Fehler beim Speichern stört nicht), Abdeckung,
Ente geheim bis gefunden, goldene Truhe (erster Lauf nie, Bestleistung ja), API, statische Frontend-Tests, Playwright
(Schatzkarte 2D/3D, Abzeichen-Übersicht, Trainingsende). Gesamtsuite grün.
