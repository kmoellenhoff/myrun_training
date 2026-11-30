# Auftrag H11b: Route vorab wählen, Wegenetz auch bei „Weg folgt Band“, Modus „Insel steuert Steigung“

Entscheidung des Nutzers (30.11.2026). Baut auf H11 auf (Wegenetz, `courses/network.py`, `courses/island_network.py`).
Sicherheitsregeln aus [CLAUDE.md](../../CLAUDE.md) und [AGENTS.md](../../AGENTS.md) gelten unverändert.

## Überblick der Insel-Modi (alle mit Wegenetz und Routen)

| Modus (`kind`) | Steigung am Band | Optik |
|---|---|---|
| `island_fixed` „Kulisse“ (wie bisher) | aus dem Workout (+ Versatz) | feste Hügel |
| `island_follow` „Weg folgt Band“ (jetzt mit Wegenetz) | aus dem Workout (+ Versatz) bzw. von Hand | Weghöhe folgt live der echten Bandsteigung |
| `island_terrain` „Insel steuert Steigung“ (**neu**) | **aus dem Gelände** an der Position auf der gewählten Route (+ Versatz); Tempo weiter aus dem Workout | feste Hügel (gleicher Kurs wie `island_fixed`) |
| ERG aus (gibt es schon, in jedem Modus) | keine Befehle; Nutzer stellt an der Konsole ein | Insel wird nur abgelaufen |

**FIT-Höhe:** kommt **immer** aus der tatsächlichen Bandsteigung (wie bisher, `fit/export.py`), nie aus dem
Gelände/GPX. Nicht ändern; in der Doku ausdrücklich festhalten.

## Teil A: Route vorab wählen

- `island_network.build_network` liefert schon `routes` (`id`, `name`, `edges`, `length_m`).
- Laden: `POST /api/training/load` mit `course3d: {kind, loop_km?, route_id?}`. `route_id` nur bei Insel-Kinds
  (`island_fixed`, `island_follow`, `island_terrain`) erlaubt, muss eine Route des Netzes sein, sonst 400. Ohne
  `route_id` = bisheriges Verhalten (Standardweg = Küstenrunde). Gewählte `route_id` steht in `course3d_choice`
  (damit in summary/Historie).
- `RouteTracker(network, route_id=None)`: Aus der Route eine Zuordnung Knoten → bevorzugte Ausgangskante bilden; an
  jeder Kreuzung ist diese die Vorgabe (`default_edge_id` in `next_junction`), sonst wie bisher
  `network.default_out`. Abweichen per `route_choice` bleibt möglich (`deviates`/`taken` wie bisher, Abweichung =
  „anders als die gewählte Route“); spätere Kreuzungen folgen wieder der Route. Mehrere Runden: Zuordnung gilt je
  Passage erneut. Routen beginnen alle mit der ersten Kante des Standardwegs (prüfen; sonst Startkante = erste
  Routenkante).
- `GET /api/courses3d` (bzw. Generator-/Kursliste): Routen der Insel mit `id`, `name`, `length_m` ausliefern, damit
  die Oberfläche sie anbieten kann (ohne den ganzen Kurs zu laden).
- Oberfläche `pages/training.js`: bei Insel-Modi zusätzliches Auswahlfeld „Route“ (Name + Länge in km), je Nutzer
  gemerkt wie die 3D-Strecke (`myrun.course3d_route.<user>`). Kreuzungs-Popup zeigt die Routenvorgabe als
  vorausgewählt.

## Teil B: Wegenetz auch bei `island_follow`

- `klaus_island_course3d("island_follow")` bekommt dasselbe `network` (Kanten mit ihren statischen Höhenprofilen
  dürfen bleiben; der Validator muss das zulassen). Damit funktionieren Kreuzungen, Routen, GPS (H10/H11) gleich.
- Anzeige bei `follow_incline` mit Netz: die tatsächlich gelaufene Kantenfolge (Route-Distanz) bekommt die live
  aufsummierte Höhe aus der Bandsteigung (wie bisher entlang des Hauptwegs, jetzt entlang `RouteGeometry`); alle
  anderen Kanten liegen flach auf der Grundhöhe des Follow-Modus. Figur und Kamera nie unter Wasser/Weg.
  Minimal halten: vorhandene Logik in `3d/terrain.js`/`3d/scenery.js` wiederverwenden.

## Teil C: Modus „Insel steuert Steigung“ (`island_terrain`)

- Kurs: derselbe wie `island_fixed` (feste Hügel, Netz), `kind` bleibt im Kurs `island_fixed`; die Steuerungsart
  ist ein Zustand der Engine: `incline_source ∈ {"plan", "terrain"}` (Standard `plan`). `island_terrain` beim Laden
  setzt `terrain`. Nur möglich, wenn der Kurs ein Netz mit Höhenprofilen hat; sonst 400.
- **Geländesteigung** (neue reine Funktion, z. B. `courses/terrain_incline.py`, gut testbar): aus dem
  Höhenprofil der Kanten entlang der tatsächlichen Kantenfolge des `RouteTracker` an der aktuellen Distanz;
  Steigung = Höhendifferenz über ein Fenster **voraus** (z. B. 0…40 m, damit das Band rechtzeitig reagiert, die
  Bandverstellung braucht einige Sekunden) in %. Dann: × Stärke (`terrain_strength_pct` 0–100, Standard 100),
  **bergab → 0** (Band kann nicht negativ), auf **0,5-%-Stufen** runden. Echte Höhenwerte, nicht die optische
  Überhöhung der 3D-Ansicht. (Zur Einordnung: Geländesteigungen der Insel liegen bei 0 bis ca. 8,3 % am Gipfelweg.)
- **Engine** (`engine/runner.py`): Im Terrain-Modus ersetzt die Geländesteigung die Plansteigung als **Basis** der
  Steigung (`_incline_base` o. ä.), damit Versatz (±, Konsole → Versatz), `erg_preview`, Zusammenfassung
  konsistent bleiben. Tempo unverändert aus dem Workout.
  - Befehle **nur** über den bestehenden Weg `_apply_targets` → `_apply_incline` → `tm.set_incline` (SafetyGuard,
    Grenzen, nur bei laufendem Band, nur Zustand `running`, nur ERG an). Keine neuen Befehlsarten.
  - **Ratenbegrenzung:** neue Steigung höchstens alle `TERRAIN_STEP_S` (z. B. 5 s Engine-Zeit, mit `time_scale`
    wie die Rampen) und nur bei Änderung ≥ 0,5 %. Erster Wert beim Einschalten sofort.
  - Konsolen-Erkennung (`_on_console_setpoint`) rechnet den Versatz gegen die Geländebasis.
  - `snapshot`: `incline_source`, `terrain_strength_pct`, aktuelle Geländesteigung (roh und gesendet).
  - Ereignisse in Aufzeichnung/summary: Wechsel der Steigungsquelle mit Zeit (wie `erg_off_periods`, z. B.
    `incline_source_periods`).
- **Umschalten während des Laufs** (Wunsch: von „Weg folgt Band“ zurück auf das echte Gelände und umgekehrt):
  `POST /api/training/island_mode {mode: "scenery"|"follow"|"terrain", confirm: bool, terrain_strength_pct?}`.
  - Nur mit geladenem Insel-Kurs mit Netz; Zustände wie `set_erg` (ready, running, paused).
  - Ohne `confirm` bei einem Wechsel, der die Bandsteigung ändert: 409 mit Vorschau `{incline_pct}` (die Steigung,
    die gesetzt würde) – die Oberfläche zeigt „Steigung wird auf x % gesetzt“ und sendet dann mit `confirm: true`.
  - `follow` ↔ andere: Kurs der Engine wechselt zwischen `klaus_island` und `klaus_island_follow`; **der
    `RouteTracker` (Position, Wahlen) bleibt erhalten** (gleiches Netz). `GET /api/training/course3d` liefert danach
    den neuen Kurs; der Snapshot enthält die Kurs-ID, damit die 3D-Seite neu lädt.
  - Stärke allein ändern (gleicher Modus) ebenfalls über diesen Endpunkt (mit Vorschau/confirm, falls sich die
    Steigung um ≥ 0,5 % ändert).
- Oberfläche: in `pages/training.js` (Live-Bereich, neben ERG) Umschalter „Insel-Modus“ (Kulisse / Weg folgt Band /
  Gelände) mit Bestätigungsdialog und Regler „Gelände-Steigung 0–100 %“; beim Laden ebenfalls Regler (bei
  `island_terrain`), je Nutzer gemerkt. In `pages/scene3d.js` nur ein **kleiner markierter Block** (Kommentar
  `// H11b`): Knopf/Menü für denselben Umschalter mit Dialog und das Neuladen der Szene bei Kurswechsel.
  Bei ERG aus: Umschalter bleibt bedienbar, sendet aber nichts (Hinweis „ERG aus – keine Steigungsbefehle“).

## Dateien

Erlaubt: `courses/network.py`, `courses/island_network.py`, `courses/island3d.py`, `courses/course3d.py` (nur falls
der Validator es braucht), neue `courses/terrain_incline.py`, `engine/runner.py`, `web/api.py`, `web/state.py` (falls
nötig), `pages/training.js`, markierter Block in `pages/scene3d.js`, `3d/terrain.js`, `3d/scenery.js`,
`3d/route.js`, `3d/junctions.js`, `3d/view.js`, Tests, Doku (`docs/3D.md`, `docs/PLAN_3D.md`, `docs/BEDIENUNG.md`,
`docs/WEB_UI.md`, `docs/VIRTUELLER_KURS.md`).

**Tabu (Codex arbeitet an H8/H4):** `3d/engine.js`, `3d/quality.js`, `3d/assets*`, `3d/props.js`, `3d/hud.js`,
`3d/hud.css`, `vendor/three/*`, Qualitäts-UI in `pages/scene3d.js`. Ebenfalls nicht anfassen: `fit/*`,
`history.py`, `ble/*`, Sicherheitslogik im Treadmill-Modul, Verbindungsverlust-Regeln (AGENTS.md).

## Tests (pytest, Simulator)

- RouteTracker mit `route_id`: Vorgabe an jeder Kreuzung = Routenkante; Länge einer Runde = Routenlänge;
  Abweichung + Rückkehr zur Routenvorgabe an der nächsten Kreuzung; mehrere Runden; unbekannte Route → Fehler.
- Geländesteigung: Werte gegen Profil, Vorausfenster, bergab 0, Stärke 0/50/100 %, 0,5-%-Stufen.
- Engine mit Simulator: Terrain-Modus sendet Steigungen entsprechend Gelände (Gipfelweg der Gipfelrunde > 4 %);
  nicht bei stehendem Band, nicht bei ERG aus, nicht in pause/listen_only/connection_lost; Ratenbegrenzung;
  Versatz addiert; Konsolenänderung → Versatz gegen Geländebasis; Grenzen (max. Steigung des Nutzers) greifen.
- Umschalten: Vorschau ohne confirm (409), mit confirm wirksam, RouteTracker-Position bleibt, Kurs-ID wechselt;
  Phase-0-Sperre unverändert wirksam (nur Tempo betroffen, Test bestätigt Kappung).
- API: `route_id` ungültig/bei Nicht-Insel → 400; `island_terrain` geladen → `incline_source = terrain`.
- `island_follow` hat Netz; Kreuzungswahl funktioniert dort.
- Statische Frontend-Tests wie bisher (keine `api.`/`fetch(`/`WebSocket` in `3d/*`).
- Gesamte Suite grün (aktuell ~820).

## Doku

`docs/3D.md` (Abschnitt H11b), `docs/BEDIENUNG.md` (Route wählen, Insel-Modi, Umschalten, ERG aus),
`docs/PLAN_3D.md` (H11b als erledigt eintragen), Hinweis FIT-Höhe immer aus der Bandsteigung in
`docs/VIRTUELLER_KURS.md`.
