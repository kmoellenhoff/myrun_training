# 3D-Themen: Hommagen, Spielideen, weitere Inseln (Planung, 29.11.2026 – nicht umgesetzt)

Ergänzt [PLAN_3D.md](PLAN_3D.md), insbesondere H9 (Gestaltung). Keine Rechtsberatung; im Zweifel weglassen.

## Leitfaden „Hommage ja, Nachbau nein“ (Wunsch des Nutzers: Anspielungen an Monkey Island, soweit rechtlich möglich)

Geschützt bleiben auf absehbare Zeit: Urheberrecht an Grafik, Musik, Texten, Figuren und konkreter Gestaltung
(bei Firmenwerken in den USA 95 Jahre ab Veröffentlichung), Marken (unbegrenzt bei Nutzung). Abgelaufen ist (soweit
bekannt) das Patent auf das dynamische Musiksystem iMUSE – das **Prinzip** adaptiver Musik ist frei.

| Stufe | Beispiele | Regel |
|---|---|---|
| Frei | Piraten, Karibikinsel, Grog (Getränk), Schatzkarte, Papagei, Geisterschiff, Kanone, Pixel-Look der frühen 90er | eigene Gestaltung |
| Hommage (vom Nutzer gewählt, 29.11.2026) | versteckte **Gummiente**, **Affenstatue mit fünf Köpfen**, „Laufduell mit Sprüchen“, Bar **„Zum Laufenden Fass“** | nur eigene Modelle/Texte, keine Nachbildung bekannter Designs, keine ähnlich klingenden Namen |
| Tabu | „Monkey Island“, Guybrush, LeChuck, Elaine, Stan, Murray, Melee Island, Scumm Bar, Originalzitate/-sprüche, Logos, Musik, Figurendesigns | nie verwenden, auch nicht leicht abgewandelt |

## Spielideen rund ums Laufen (alles eigene Inhalte)

- **Geister-Pirat als Tempomacher:** bester früherer Lauf derselben Strecke als durchscheinende Figur
  (Daten aus der Historie); Papagei kommentiert Vorsprung/Rückstand mit eigenen Sprüchen.
- **Laufduell mit Sprüchen:** Geisterkapitän stichelt im Intervall; Antwort = schneller laufen; eigene Spruchsammlung
  (Datei, erweiterbar), keine Zitate.
- **Grog-Stand:** Trinkerinnerung in festem Abstand (einstellbar).
- **Schatztruhen:** km-Marken; goldene Truhe bei persönlicher Bestleistung; **Schatzkarte** füllt sich mit
  gelaufenen Wegen (Wegenetz H11).
- **Signale:** Kanonenschuss zum Start, Schiffsglocke beim Intervallwechsel.
- **Adaptive Musik:** Stimmung folgt dem Intervall (ruhig/treibend), nahtlose Übergänge; eigene oder CC0-Musik,
  abschaltbar.
- **Easter Egg Gummiente:** versteckt am Wegrand (wechselnde Stelle je Strecke), beim Vorbeilaufen „gefunden“ → Abzeichen.
- **Affenstatue mit fünf Köpfen:** eigenes Low-Poly-Modell als Wahrzeichen (z. B. am Inselgipfel/Dschungelrand);
  kein Bezug zu einem bekannten Design.
- **Bar „Zum Laufenden Fass“ an jeder Strecke:** feste Kulisse an allen Streckenarten – auf der Insel am Hafen/Steg, bei
  Workout-Strecken am Start/Ziel, an der 400-m-Bahn als Kiosk/Tribünenbar an der Zielgeraden. Dort auch der Grog-Stand
  (Trinkerinnerung).

## Weitere Inseln („Klaus-Archipel“) – Priorität: ganz zuletzt (Entscheidung des Nutzers)

| Insel | Stimmung | Geeignet für |
|---|---|---|
| Vulkaninsel | Lava, Rauch, Serpentinen | Bergintervalle |
| Nebelinsel | Nacht, Nebel, Glühwürmchen, Geisterschiff | lange ruhige Läufe |
| Dschungelruinen | Tempeltreppen, Ranken, Wasserfälle | Steigungspyramiden |
| Nordlicht-Fjord | Schnee, Polarlichter, Holzbrücken | Dauerläufe im Winter |
| Hafenstadt | Kopfsteinpflaster, Laternen, Markt | flache Tempoläufe |
| Pixel-Insel | eigene 8-Bit-Pixelgrafik im Stil der frühen 90er | Hommage-Insel |
| Lagunen-Atoll | Stege übers Wasser, Delfine | Erholungsläufe |

Inselwechsel per **Fähre/Steg** in langen Läufen. Jede Insel = eigener `course3d` (mit Wegenetz H11) + Theme (H9);
GPS-Lage je Insel wie Klaus Island prüfen (Wasser, Zeitzone des Nutzers).

## Häppchen (Reihenfolge laut Nutzer: H12–H15 vor H16; H16 ganz zuletzt)
| Nr. | Inhalt | Eigene Dateien |
|---|---|---|
| H12 | Geister-Tempomacher (bester früherer Lauf derselben Strecke, aus der Historie) | `3d/ghost.js`, Server: `GET /api/history/{user}/best_on_course/{course}` |
| H13 | Sprüche: Papagei-Kommentare und Laufduell (eigene Textsammlung `3d/sprueche.json`, Auslöser nach Vorsprung/Rückstand/Intervall) | `3d/banter.js`, `3d/sprueche.json` |
| H14 | Schatzkarte, Schatztruhen, Abzeichen (Bestleistung, Gummiente gefunden, Strecken komplett) | `3d/treasure.js`, Server: Abzeichen je Nutzer in `<data_dir>` |
| H15 | Adaptive Musik und Signale (Kanone, Schiffsglocke), abschaltbar, eigene/CC0-Audios | `3d/audio.js`, `3d/assets/audio/` |
| H16 | Weitere Inseln (je Insel eigenes Häppchen: Gelände, Theme, Wegenetz, GPS-Lage) | `courses/<insel>*.json`, `3d/themes/<insel>.js` |
Wahrzeichen (Bar „Zum Laufenden Fass“ an jeder Strecke, Gummiente, Affenstatue mit fünf Köpfen) gehören zu H4 (Modelle)
und H5 (Platzierung).
