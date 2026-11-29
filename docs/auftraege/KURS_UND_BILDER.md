# Auftrag: Virtueller Kurs „Klaus Island“ und Bilder für Garmin (Entscheidung des Nutzers, 29.11.2026)

## Teil A: Virtueller Kurs (Option je Nutzer, Standard aus)

Vorbild Zwift (Watopia liegt auf realen Koordinaten im Meer, Aktivitäten als „Virtual Run“).

- **Kurs „Klaus Island“:** geschlossene Runde, **genau 10,0 km** (Haversine), Form einer natürlich wirkenden
  Insel-Küstenlinie (Polygon mit ≥ 200 Punkten, z. B. aus einem Kreis mit überlagerten Sinus-/Rauschanteilen mit
  festem Seed erzeugt und auf 10,0 km skaliert). Datei `src/myrun_training/courses/klaus_island.json`
  (`name`, `description`, `points: [[lat, lon], …]`, `length_m`, Hinweis „fiktiv“). Erzeugungsskript in `tools/`.
- **Lage (verbindlich):** westliches Mittelmeer, vor der **Westküste Sardiniens innerhalb der italienischen
  Hoheitsgewässer** (Zeitzone Europe/Rome = gleiche Zeit wie Deutschland inkl. Sommerzeit). Bedingungen, offline
  zu prüfen und in der Doku festzuhalten: **alle Kurspunkte auf Wasser** (z. B. Paket `global-land-mask` nur in
  einer Prüf-venv im Scratchpad, keine Projektabhängigkeit), **Mindestabstand ~3 km zum Land**, und die
  Zeitzonen-Abfrage (`timezonefinder`, ebenfalls nur zur Prüfung) liefert für alle Punkte `Europe/Rome`. Nicht in
  der Nähe von Zwift-Welten, keine Überschneidung mit realen Inseln. Prüfung als Skript in `tools/` (mit Ausgabe
  in der Doku), nicht als Pflicht-Test (Pakete optional).
- **Nutzerprofil:** `virtual_course: {enabled: false, course: "klaus_island", start_offset_m: 0}`; Oberfläche
  (Nutzer-Seite) mit Erklärung; Konfiguration validiert.
- **FIT:** Wenn aktiv: Records mit `position_lat`/`position_long` (Semicircles), Position = Punkt bei
  (Distanz + start_offset_m) mod 10 000 m entlang des Kurses (linear interpoliert, Runden wiederholen sich);
  Lap/Session `start_position_*`/`end_position_*`; **`sub_sport = virtual_activity`** (Pflicht, damit Strava/Garmin
  „Virtual Run“/„Virtuelles Laufen“ anzeigen und Outdoor-Bestleistungen/Segmente nicht verfälscht werden – in der
  Doku begründen). Höhe weiter aus Steigung × Strecke. Ohne Option: unverändert (`treadmill`, ohne GPS).
- **GPX-Export des Kurses** (für Strava „Route importieren“): `GET /api/courses`, `GET /api/courses/{id}.gpx`,
  CLI `courses list|export ID [-o DATEI]`. GPX 1.1 mit `<trk>` (und Name/Beschreibung „fiktiver Kurs“).
- **Oberfläche:** Kursvorschau als kleine Kartenskizze (SVG/Canvas aus den Koordinaten, kein Kartendienst aus dem
  Internet); in der Historie bei aktiver Option die gelaufene Strecke auf der Inselskizze.
- **Tests:** Länge 10,0 km ± 1 m, geschlossen, Positionsberechnung (0 m, 10 km, 12,5 km → 2,5 km), FIT mit GPS mit
  garmin-fit-sdk/fitdecode zurücklesen (sub_sport, Positionen im erwarteten Bereich, Runden), GPX gültig (XML),
  Option aus → keine Positionen.
- **Doku:** `docs/VIRTUELLER_KURS.md` (Idee, Lage und Prüfergebnis, Zeitzonen-Begründung, Virtual Run, Strava-Route
  importieren, eigene Segmente, Hinweis: Höhenprofil kommt aus der Laufband-Steigung, nicht aus dem Kurs).

## Teil B: Bilder zur Garmin-Aktivität und Trainingsübersicht

- **Übersichtsbild** (`overview.png`, Hochformat ~1080×1350): Titel (Workout, Datum/Uhrzeit, Nutzername), alle
  Kennwerte (Dauer, Trainingszeit, Distanz, Ø/max. Tempo und Pace, Höhenmeter, Ø/max. HF, HF-Zonen-Anteile falls
  `hr_max`, Ergebnis/Abbruchgrund), Rundentabelle (Label, Dauer, Distanz, Ø-Pace, Ø-HF, Steigung), kleine Diagramme
  (Tempo, HF, Höhe über der Zeit), bei aktivem Kurs die Inselskizze mit Strecke. Dunkles Design wie die App,
  gut lesbar am Handy.
- **Diagrammbild** (`charts.png`, Querformat): Tempo/Pace, HF, Steigung/Höhe übereinander.
- Erzeugung serverseitig mit **Pillow** (neue Pflichtabhängigkeit, Wheels für Pi/Fedora vorhanden) und einer
  mitgelieferten freien Schrift (DejaVu Sans, Lizenzdatei beilegen) – kein matplotlib. Erzeugt beim Speichern der
  Historie (Fehler → Hinweis, Lauf bleibt gespeichert), nachträglich erzeugbar.
- **Anzeige in der App:** Am Trainingsende zeigt die Live-Seite eine **Übersicht mit allen Werten** (HTML, gleiche
  Inhalte wie das Bild) und das Bild zum Ansehen/Herunterladen/Teilen; Historie zeigt die Bilder.
- **Garmin:** Nach erfolgreichem Upload die Bilder anhängen (`garminconnect.Garmin.upload_activity_image(activity_id,
  pfad)`, Version 0.3.21: POST `/activity-service/activity/{id}/image`, JPEG/PNG). Aktivitäts-ID aus der
  Upload-Antwort (`detailedImportResult.successes[0].internalId` o. ä. – im installierten Quellcode prüfen). Bei
  Duplikat (409) keine Bilder (Hinweis). Einstellung je Nutzer `garmin.upload_images` (Standard an); manuell
  „Bilder erneut anhängen“ in der Historie. Status und Fehler wie beim FIT-Upload. Im Test gemockt.
- **Strava:** keine Bilder (öffentliche API erlaubt keinen Foto-Upload) – in der Doku erwähnen.
- **Tests:** Bilder werden erzeugt (Größe, PNG gültig, mit/ohne HF, mit/ohne Kurs, abgebrochener Lauf),
  Garmin-Ablauf gemockt (Upload → ID → zwei Bilder; Duplikat → keine Bilder; Fehler beim Bild → Upload bleibt ok).
- **Doku:** `docs/GARMIN.md`, `docs/WEB_UI.md`, `docs/BEDIENUNG.md`; Beispielbild (Simulator, „Läufer A“) in
  `docs/img/`.
