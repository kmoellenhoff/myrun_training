# Plan: 3D-Streckenansicht (Stand 29.11.2026, noch nicht umgesetzt)

Ziel: Eine eigene Seite „Strecke 3D“ zeigt eine virtuelle Laufstrecke (Insel mit Meer, Palmen, Stegen; 400-m-Bahn;
aus dem Workout erzeugte Strecken) und bewegt die Kamera mit dem echten Tempo entlang der gelaufenen Distanz.
Werte des Trainings erscheinen als Einblendung wie bei Zwift. Entscheidungen des Nutzers vom 29.11.2026:

- **Rendern auf dem Endgerät** im Browser (WebGL über **three.js**, MIT, lokal eingebunden, kein Build-Schritt).
  Kein Rendern/Video auf dem Pi (Pi 5 ohne Hardware-Videoencoder; würde mit der BLE-Steuerung konkurrieren).
- **Geräte:** PC und Tablet standardmäßig; Smartphone nur im **Querformat** und nur nach **ausdrücklicher
  Aktivierung**. Automatische Qualitätsstufen. Die normale Live-Seite bleibt unverändert und ist die Hauptbedienung.
- **Stil:** eigene, von Piraten-/Karibik-Abenteuerspielen **inspirierte** Insel – **kein Nachbau** von Monkey Island
  (keine Namen, Figuren, Orte, Grafiken, Musik daraus). Eigene Namen, CC0-Modelle.
- **Streckenarten:** (1) feste Kulisse „Klaus Island“ (10-km-Runde, feste Hügel), (2) dieselbe Runde, deren Weg
  der **Bandsteigung live folgt**, (3) **pro Workout erzeugte Strecke** mit genau der Länge und dem Steigungsprofil
  des Workouts, (4) **x-km-Runde**, deren Steigungen vorab an das geplante Workout angepasst werden, (5) **400-m-Bahn**.
- Sicherheit: Die 3D-Seite ist reine Anzeige. Sie sendet keine Befehle außer dem immer sichtbaren STOP-Knopf
  (`POST /api/stop`). Ausfall/Ruckeln der 3D-Seite beeinflusst das Training nicht.

## Gemeinsame Schnittstellen (verbindlich für alle Häppchen)

### Kursformat `course3d` (JSON, vom Server geliefert)
```json
{
  "format": "myrun_training.course3d", "version": 1,
  "id": "klaus_island", "name": "Klaus Island", "kind": "island_fixed",
  "length_m": 10000.0, "closed": true,
  "path": [[x_m, y_m], ...],
  "elevation": {"mode": "static", "profile": [[dist_m, height_m], ...]},
  "geo": {"origin_lat": 0.0, "origin_lon": 0.0},
  "scenery": {"theme": "tropical", "seed": 42, "water_level_m": 0.0,
              "land": [[x_m, y_m], ...], "objects": [{"type": "palm", "x": 0, "y": 0, "rot": 0, "scale": 1}]},
  "markers": [{"dist_m": 1000, "label": "1 km", "type": "km"}],
  "steps": [{"index": 1, "label": "Einlaufen", "start_m": 0.0, "end_m": 833.0,
             "duration_s": 300, "distance_m": null}]
}
```
- `kind`: `island_fixed` | `island_follow` | `workout_generated` | `loop_adapted` | `track_400`.
- `path`: lokale Meterkoordinaten (x Ost, y Nord, Ursprung = Mittelpunkt), Abstand ≤ 5 m, Laufrichtung = Reihenfolge.
- `elevation.mode`: `static` (Profil gilt fest), `follow_incline` (Höhe aus der Bandsteigung live, Profil leer),
  `profile` (vorab aus dem Workout berechnet). Höhe in Metern relativ, Interpolation linear über `dist_m`.
- `scenery.land`: Umriss der Insel (für Gelände), `objects` optional (sonst erzeugt der Client aus `seed`).
- `geo` optional (Bezug zu realen Koordinaten für FIT-GPS, siehe docs/VIRTUELLER_KURS.md).
- `steps` (nur `workout_generated` und `loop_adapted`): Streckenabschnitt je Workout-Schritt (aufgelöste Schritte;
  Wiederholungen ausgerollt). `start_m`/`end_m` = Lage auf der Strecke, `duration_s` bzw. `distance_m` wie im Plan.
- Validierung: `src/myrun_training/courses/course3d.py` (`validate_course3d(dict)`, deutsche Fehlermeldungen).

### Live-Daten
Der vorhandene WebSocket-Snapshot reicht weitgehend (`distance_m`, `telemetry`, `current_step`, `next_step`,
`hr`, `elapsed_s`, …). Ergänzt wird (Häppchen H7): `scene3d: {course_id, altitude_rel_m, course_progress_m}`.

### Positionierung auf der Strecke (Entscheidung des Nutzers, 29.11.2026)
- **Intervallgenau (Standard für `workout_generated` und `loop_adapted`):** Position auf der Strecke =
  `steps[i].start_m + Fortschritt_i × (steps[i].end_m − steps[i].start_m)`, wobei `Fortschritt_i` der Fortschritt
  des aktuellen Schritts laut Engine ist (Zeit- oder Distanzanteil, `current_step.progress` im Snapshot). So
  beginnt ein Hügel im Bild genau dann, wenn das Band die Steigung ändert – auch wenn man schneller/langsamer als
  geplant läuft (Versatz, Konsole). Die sichtbare Geschwindigkeit weicht dann leicht von der echten ab (z. B. +1 km/h
  bei 10 km/h → Figur ~10 % langsamer); echte Distanz in der Einblendung und in der FIT-Datei bleibt unberührt.
  Pausen: Figur steht. ERG aus: Plan läuft weiter, Figur folgt dem Plan-Fortschritt. Nach dem letzten Schritt:
  Zielgerade (siehe offene Frage).
- **Distanzgenau (Standard für `island_fixed`, `island_follow`, `track_400`):** Position = gelaufene Distanz
  (bei geschlossenen Strecken modulo Länge).
- Umschaltbar in der 3D-Seite (Einstellung), Standard wie oben.

### Wegenetz und Abzweigungen (Wunsch des Nutzers, 29.11.2026)
Für die **freien** Streckenarten (`island_fixed`, `island_follow`) besteht die Insel aus einem Wegenetz statt nur
einer Runde. Workout-Strecken (`workout_generated`, `loop_adapted`) und `track_400` bleiben linear.
- Format-Erweiterung (optional in `course3d`): `"network": {"nodes": [{"id", "x", "y", "name"}],
  "edges": [{"id", "from", "to", "path": [[x, y], …], "length_m", "name", "elevation": [[dist_m, h], …]}],
  "default_route": ["edge_id", …], "routes": [{"id", "name", "edges": [...], "length_m"}]}`.
  `path`/`length_m` auf oberster Ebene beschreiben weiterhin die Standardroute (abwärtskompatibel).
- Klaus Island: Küstenrunde 10 km als Standardroute plus Abzweige (Leuchtturm, Inselgipfel, Wrackstrand, Dorf) mit
  eigenen Ortsnamen (H9); vorgeplante Routen (z. B. „Gipfelrunde“).
- Abbiegen: ~100 m vor einer Kreuzung zeigt die Einblendung die Möglichkeiten (Richtung, Ziel, Entfernung); Auswahl
  per Tippen/Klick oder Tastatur; ohne Eingabe weiter auf der aktuellen Route. Die Wahl gilt ab der Kreuzung; die
  Engine/Steuerung des Laufbands ist davon nicht betroffen (reine Anzeige).
- Der Server merkt sich den gewählten Weg je Training (Liste der Wegstücke mit Distanzen), damit die FIT-Datei die
  **tatsächlich gelaufene** Spur als GPS erhält (Abbildung der lokalen Koordinaten über `geo` auf die Meeresfläche
  aus Teil A) und die Historie sie auf der Inselskizze zeigt.

### JavaScript-Module (Dateien unter `src/myrun_training/web/static/3d/`)
- `engine.js` – `createEngine(canvas, {quality}) → {scene, camera, renderer, onFrame(cb), setQuality(q), dispose()}`
- `scenery.js` – `buildCourse(engine, course3d, assets) → {curve, heightAt(dist_m), positionAt(dist_m), dispose()}`
- `motion.js` – `createMotion({engine, course, avatar}) → {update(snapshot), tick(dt_s), setCameraMode(mode)}`
- `hud.js` – `createHud(container) → {update(snapshot), dispose()}` (reines HTML/CSS-Overlay, kein WebGL)
- `assets.js` – `loadAssets(quality) → Promise<{palm, tree, rock, pier, lighthouse, chest, runner, …}>`
- `device.js` – `detectDevice() → {kind: "desktop"|"tablet"|"phone", landscape, webgl2, suggestedQuality}`

Jedes Häppchen arbeitet in **eigenen Dateien**; gemeinsame Dateien (`app.js`, `index.html`, `api.py`) ändert nur das
dafür benannte Häppchen. Fehlt ein Modul eines anderen Häppchens, mit einem kleinen Platzhalter (Stub) arbeiten.

Ideen für Hommagen, Spielelemente und weitere Inseln: [3D_THEMEN.md](3D_THEMEN.md) – vom Nutzer am 29.11.2026 festgelegt:
Bar „Zum Laufenden Fass“ an **jeder** Strecke (auch 400-m-Bahn), Gummiente als verstecktes Objekt, Affenstatue mit fünf
Köpfen, keine Voodoo-Hütte; Häppchen H12–H15 (Spielideen) vor H16 (weitere Inseln, ganz zuletzt).

## Konzeptbilder (Prototyp, 29.11.2026)

Gerendert mit three.js 0.170.0 (prozedurale Low-Poly-Szene, HUD als HTML-Overlay) – Zielbild für H1–H9:

| Klaus Island (feste Kulisse) | Strecke pro Workout (intervallgenau) | 400-m-Bahn |
|---|---|---|
| ![Insel](img/konzept3d_insel.png) | ![Workout](img/konzept3d_workout.png) | ![Stadion](img/konzept3d_stadion.png) |

Erkenntnisse aus dem Prototyp (für die Umsetzung verbindlich zu beachten):
- **Licht:** Gegenlicht der tiefen Sonne macht die Figur dunkel → Zusatzlicht von hinten + kräftiges Hemisphärenlicht.
- **Wasserstand:** Weg und Gelände am Weg nie unter `water_level_m` (Mindesthöhe), sonst versinkt der Weg.
- **Weg-Band:** Dreiecksreihenfolge prüfen (Normalen nach oben), Weg leicht über dem Gelände und mit Polygon-Offset;
  Gelände im Nahbereich des Wegs seitlich flach (kein Z-Fighting, keine Kanten).
- **Überhöhung:** Echte 5 % wirken im Bild kaum → konfigurierbarer Überhöhungsfaktor nur für die Darstellung
  (z. B. 3–4×); Höhenprofil und Werte bleiben echt.
- **Beschriftungen** (Tore, km-Schilder) als Textur auf unbeleuchtetem Material, groß genug und rechtzeitig vor der
  Figur. **HUD-Zonen** oben links, oben rechts und unten bleiben frei von wichtigen Szenenelementen.
- **Leistung:** Palmen/Objekte gemergt oder instanziert (eine Palme aus ~20 Einzelteilen ist für Tablets zu viel),
  Schatten nur im Bereich um die Figur, Bahnlinien ≥ 0,05 m breit.
- Rendern im Headless-Chromium (Swiftshader) funktioniert für Screenshots/Tests (`window.__ready` nach zwei Frames).

## Häppchen (unabhängig voneinander umsetzbar, Reihenfolge frei)

| Nr. | Inhalt | Eigene Dateien | Abhängig von |
|---|---|---|---|
| H0 | Kursformat-Validator + Beispielkurse als JSON | `courses/course3d.py`, `courses/examples3d/*.json`, `tests/test_course3d.py` | – |
| H1 | three.js einbinden, Seite „Strecke 3D“ (leere Szene: Himmel, Meer, Boden, FPS), Geräteprüfung/Aktivierung/Querformat-Hinweis, Qualitätsstufen | `vendor/three/*`, `3d/engine.js`, `3d/device.js`, `pages/scene3d.js`, Eintrag in `app.js`/`index.html` | – |
| H2 | Einblendung (HUD) wie Zwift: Tempo, Pace, Steigung, HF+Zone, Distanz, Zeit, Intervall + Restzeit, nächstes Intervall, Mini-Höhenprofil, Verbindungsstatus, STOP-Knopf (kompakt wie in der App seit 29.11.2026: ~44 px hoch, nicht größer als in den Konzeptbildern); testbar ohne 3D | `3d/hud.js`, `3d/hud.css`, `tests/test_hud_static.py` | – |
| H3a | Generator 400-m-Bahn (Normmaße: Geraden 84,39 m, Radius 36,5 m, Bahn 1) als `course3d` | `courses/track400.py`, Tests | H0-Format (Dokument genügt) |
| H3b | Generator „pro Workout“: Länge = geschätzte Workout-Distanz (Zeitschritte über Referenztempo des Nutzers), Höhenprofil = Steigungsprofil × Strecke, `steps` mit Abschnitten je Schritt, Form = prozedurale Insel-/Küstenstrecke (Seed), Zielgerade am Ende | `courses/generate.py`, Tests | H0-Format |
| H3c | Generator „x-km-Runde angepasst“: Runde fester Länge, Steigungsabschnitte des Workouts entlang der Runde verteilt, `steps` mit Abschnitten je Schritt | `courses/adapt.py`, Tests | H0-Format |
| H3d | Klaus Island als `course3d`: aus `courses/klaus_island.json` (Teil A) lokale Koordinaten, feste Hügel (`island_fixed`) bzw. `island_follow` | `courses/island3d.py`, Tests | Teil A, H0-Format |
| H4 | Modelle: CC0-Low-Poly (z. B. Kenney „Nature Kit“, Quaternius) auswählen, Lizenzen prüfen und ablegen, glTF optimieren, Größenbudget (< 3 MB gesamt), Palme, Baum, Fels, Steg, Leuchtturm, Wrack, Truhe (km-Marke), Läuferfigur mit Laufanimation; Wahrzeichen: Bar „Zum Laufenden Fass“, Gummiente, Affenstatue mit fünf Köpfen (eigene Modelle) | `3d/assets/*`, `3d/assets.js`, `docs/3D_ASSETS.md` | – |
| H5 | Szenenaufbau: Gelände aus `scenery.land`, Wasser, Weg als Band entlang `path` mit Höhenprofil, Vegetation instanziert (nicht auf dem Weg), Marker, Stadion für `track_400` | `3d/scenery.js`, `3d/terrain.js` | H0-Format; H1/H4 per Stub |
| H6 | Bewegung: Positionierung intervallgenau bzw. distanzgenau (siehe oben), weiche Interpolation zwischen WebSocket-Werten, Runden, Kamera (Verfolger, Ego), Läuferfigur, Modus `follow_incline` (Höhe live aus Steigung) | `3d/motion.js`, `3d/camera.js`, `3d/avatar.js` | H0-Format; H1/H5 per Stub |
| H7 | Server: `GET /api/courses3d`, `GET /api/courses3d/{id}`, `GET /api/training/course3d` (Kurs zum geladenen Training, Art wählbar beim Laden), Snapshot-Feld `scene3d`; Auswahl der Streckenart im Training-Dialog (nur Daten, keine 3D) | `web/api.py` (Abschnitt), `web/state.py`, `engine/runner.py` (Snapshot), Tests | H0; H3x per Stub |
| H8 | Leistung und Geräte: Qualitätsstufen (Schatten, Sichtweite, Dichte der Vegetation, Pixelverhältnis), automatische Absenkung bei < 30 fps, Akkuhinweis; Playwright-Screenshots mit WebGL (Software-Rendering) in `docs/img/` | `3d/quality.js`, Prüfskripte | H1 |
| H9 | Gestaltung „Insel-Abenteuer“: Farbpalette, Himmel/Sonnenuntergang, Nebel, eigene Ortsnamen (Bucht, Leuchtturmkap, Wrackriff, …), km-Schatztruhen; Leitfaden „inspiriert, kein Nachbau“ | `docs/3D_GESTALTUNG.md`, Paletten-/Namensdatei `3d/theme.js` | – |
| H10 | FIT-GPS für 3D-Strecken: erzeugte Strecken (H3b/c) über `geo` auf die Meeresfläche von Teil A abbilden, Virtual Run | `fit/export.py` (Abschnitt) | Teil A, H3x |
| H11 | Wegenetz und Abzweigungen: Format-Erweiterung `network` (Validator), Wegenetz für Klaus Island (Abzweige, Routen, Namen), Auswahl an Kreuzungen in der Einblendung, Server speichert gewählte Wegstücke je Training (`POST /api/training/route_choice`), FIT-GPS und Historie folgen dem gewählten Weg | `courses/network.py`, `courses/klaus_island_network.json`, `3d/junctions.js`, Abschnitt in `web/api.py` | H0, Teil A; H2/H6 per Stub |
| H11b (erledigt) | Route vorab wählen (`course3d.route_id`, Routenvorgabe an jeder Kreuzung), Wegenetz auch bei „Weg folgt Band“ (Weghöhe live entlang der gelaufenen Kantenfolge), Modus „Insel steuert Steigung“ (`island_terrain`: Geländesteigung voraus → Bandsteigung über den bestehenden Engine-Pfad, Stärke 0–100 %, Ratenbegrenzung), Umschalten während des Trainings (`POST /api/training/island_mode`, Vorschau/Bestätigung); FIT-Höhe bleibt immer die echte Bandsteigung | `courses/network.py`, `courses/terrain_incline.py`, `courses/island3d.py`, `engine/runner.py`, `web/api.py`, `island-mode.js`, `pages/training.js`/`live.js`, Block H11b in `pages/scene3d.js`, `3d/terrain.js`/`scenery.js`/`route.js` | H11 |
| H11c (erledigt) | Klare Streckenauswahl beim Training (Strecke / Steigung / Darstellung, `course-choice.js`), Stadion als Ort auf Klaus Island (Knoten „Weggabel Stadion“, Zufahrt, Schleifenkante `stadion_runde`, Rückweg, Route `stadion`, eingeebnete Fläche, H17-Innenraum mit Rundenzählung nach der Stadionrunde); `track_400` bleibt nur als API-/Historienkompatibilität | `courses/island_network.py`, `island3d.py`, `network.py`, `course3d.py`, `geomap.py`, `track400.py`, `pages/training.js`, `course-choice.js`, `3d/scenery.js`/`terrain.js`/`route.js`/`props.js`/`stadium_fun.js` | H11b, H17 |
| H17c (erledigt) | Piraten-Fans auf den Tribünen mit La-Ola-Welle bei jedem vollen Kilometer, Papagei auf dem Flutlichtmast, Geisterschiff auf dem Meer (Insel und `track_400`) | `3d/stadium_props.js`, `3d/stadium_fun.js`, Blöcke `// ===== H17c` in `3d/scenery.js`, eine Zeile in `3d/props.js` | H17, H11c |
| H12 (erledigt) | Geister-Tempomacher: bester/letzter früherer Lauf auf demselben Kurs oder feste Pace (`ghost` beim Laden), reine Anzeige; Engine-Feld `ghost`, `scene3d.ghost_progress_m`/`ghost_route_distance_m`, Zusammenfassung `ghost`; zugleich Tempo-Schrittweite 0,5 km/h | `engine/runner.py`, `history.py`, `web/api.py`, `3d/ghost.js`/`ghost.css`, `ghost-ui.js`, `3d/avatar.js`/`view.js`/`motion.js`/`route.js`, Block H12 in `pages/scene3d.js`, `pages/training.js`/`live.js`/`history.js` | H11b |
| H13 (erledigt) | Sprüche: Papagei-Kommentare und Laufduell mit dem Geisterkapitän (eigene Spruchsammlung `3d/sprueche.json`, Anlässe aus Snapshot: Start, km, Intervall-Auftakt/gehalten/verpasst, Überholen, Abstand, Ziel, Stadion, Gipfel); Sprechblase in der 3D-Ansicht, Zeile auf der Live-Seite, Einstellungen je Browser; reine Anzeige, ohne Sprachausgabe | `3d/banter.js`, `3d/sprueche.json`/`.js`, `3d/banter.css`, `banter-ui.js`, Blöcke H13 in `pages/scene3d.js`/`live.js` | H12 |
| H14 (erledigt, siehe [3D.md](3D.md#h14--schatzkarte-abzeichen-goldene-truhe)) | Schatzkarte (gelaufene Wege, Abdeckung, Truhen an Orten), Abzeichen je Nutzer (`badges.py`, `treasure.json`), Gummiente (geheim bis zum Fund), goldene Truhe bei Bestleistung; reine Auswertung/Anzeige | `badges.py`, `3d/treasure.js`, `treasure-ui.js`/`.css`, Blöcke H14 in `pages/scene3d.js`/`live.js`, `pages/karte.js`, `pages/history.js` | H11, H12, H13 |
| H15 (erledigt, siehe [3D.md](3D.md#h15--klang-signale-adaptive-musik-sprüche-vorlesen)) | Klang: Signale (Kanone, Schiffsglocke, Glasen, Fanfare, Jubel), adaptive generative Seemannsmusik, Sprüche vorlesen; selbst synthetisiert, abschaltbar, Alarmton hat Vorrang; reine Ausgabe | `klang.js`, `klang-ui.js`, `klang.css`, Blöcke H15 in `pages/scene3d.js`/`live.js`, Getter in `sound.js` | H13, H17 |
| Nebelinsel (erledigt, siehe [3D.md](3D.md#nebelinsel), [NEBELINSEL.md](NEBELINSEL.md)) | Vierte Insel bei Nacht und Nebel: Glühwürmchenwald, Leuchtfeuer, Mooskapelle, Geisterschiff; Nebelboot (Stil `lantern`) zu Klaus Island, Chillout-Stimmung „Nebel“ | `courses/nebel_*.py`, `archipelago.py`, `3d/nebel*.js`, `3d/ferry.js`, `klang.js` | H16a, Lagunen-Atoll |
| Lagunen-Atoll (erledigt, siehe [3D.md](3D.md#lagunen-atoll), [LAGUNEN_ATOLL.md](LAGUNEN_ATOLL.md)) | Dritte Insel mit Stegen, Sandbänken, Delfinen, Brücke zu Klaus Island (zweiter Übergangsstil), Chillout-Musik | `courses/lagoon_*.py`, `archipelago.py`, `3d/lagoon*.js`, `3d/deck.js`, `3d/ferry.js`, `klang.js` | H16a, H16b |
| H16b (erledigt, siehe [3D.md](3D.md#h16b--vulkaninsel)) | Vulkaninsel als eigenständige, direkt wählbare Insel (Serpentinen, Krater, Lavafeld, 5 Routen, Anleger ohne Fähre, Theme, Brauerei, Abzeichen, Musik); `course3d.island` | `courses/volcano_*.py`, `courses/islands/`, `catalog.py`, `web/api.py`, `badges.py`, `course-choice.js`, `pages/training.js`/`karte.js`, `3d/volcano*.js`, `3d/theme.js`, Blöcke H16b in `3d/scenery.js`, `klang.js` | H11b, H11c, H14, H15 |
| H16a (erledigt, siehe [3D.md](3D.md#h16a--archipel-und-fähre)) | Archipel und Fähre: erweiterte Inselkurse `<id>_archipel` mit Fähr-Kreuzung, Steg, 20-m-Übergangskante, Speedboot-Sequenz, Archipel-Tracker/-Routen („Inselhüpfer“), GPS als gerade Linie, Abzeichen „Erste Überfahrt“, Archipel-Übersicht; `course3d.archipelago` | `courses/archipelago.py`, `catalog.py`, `network.py`, `geomap.py`, `badges.py`, `engine/runner.py` (nur Anzeige), `web/api.py`, `3d/ferry.js`, `3d/archipelago_map.js`, Blöcke H16a in `3d/scenery.js`/`pages/scene3d.js`, `course-choice.js`, `pages/training.js`/`karte.js` | H11, H11b, H14, H16b |

**Gut parallel (für Codex geeignet):** H0, H2, H3a, H3b, H3c, H4, H9 – je eigene Dateien, keine gemeinsamen
Änderungen. **Danach:** H1, H5, H6, H7, H8, H3d, H10. Jedes Häppchen: Tests grün, Doku-Abschnitt in
`docs/3D.md` (Abschnitt je Häppchen), Eintrag in `docs/STAND.md`, Commit.

## Offene Fragen an den Nutzer (vor H3b/H3c)
- Zeitbasierte Workouts: Streckenlänge wird mit dem Referenztempo geschätzt. Läuft man schneller/langsamer
  (Versatz, Konsole), endet die Strecke früher/später. Vorschlag: am Ende in eine Zielschleife übergehen bzw. die
  letzten Meter als Zielgerade verlängern.
- ~~Hügel passt bei zeitlichem Versatz nicht zur Bandsteigung~~ – gelöst durch intervallgenaue Positionierung
  (Entscheidung 29.11.2026, siehe oben).
