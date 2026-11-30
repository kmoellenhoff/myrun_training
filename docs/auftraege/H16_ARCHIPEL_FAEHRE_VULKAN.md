# Auftrag H16: Archipel mit Fähre (H16a), dann Vulkaninsel (H16b)

Entscheidungen des Nutzers (30.11.2026):
- Reihenfolge: **zuerst Fähre und Archipel, dann Vulkaninsel**; weitere Inseln später einzeln.
- Die Überfahrt **unterbricht das Laufen nicht**: abbiegen zur Fähre, auf den Steg/das Boot laufen, nach wenigen Sekunden auf
  der anderen Insel weiterlaufen. Darstellung **Speedboot** zur Vulkaninsel; **Brücke** (auf die Brücke laufen, ausblenden,
  drüben herunterlaufen) später für Nachbarinseln.
- Überfahrt-Stück = **20 m** echte Laufstrecke (meterbasiert, ca. 7 s bei 10 km/h, ca. 24 s bei 3 km/h).
- Ohne Wahl an der Fähr-Kreuzung: **auf der Insel bleiben** (Fähre nur auf Wunsch oder über eine Archipel-Route).
- **Routen jeder Insel sind direkt wählbar** (Start direkt auf der Vulkaninsel, ohne erst hinüberzufahren).
- Neue Reihenfolge (Nutzer, „leg los mit der Vulkaninsel“): **zuerst die Vulkaninsel als eigenständige Insel mit Routen
  (H16b), dann Fähre/Archipel (H16a)**. Die Vulkaninsel bekommt dabei schon ihren Anleger (ohne Fähre).

Sicherheit unverändert: keine neuen Befehle; im Modus „Steigung aus dem Gelände“ sind Steg und Überfahrt flach (0 %).
Hommage-Leitfaden aus [3D_THEMEN.md](../3D_THEMEN.md) gilt.

## H16a – Archipel-Grundgerüst und Fähre
- **Archipel-Netz:** Inseln bleiben eigene `course3d` (eigenes Gelände, eigenes Wegenetz, eigene `geo`-Lage). Ein
  Archipel-Datensatz verbindet sie über **Übergangskanten** (`transfer`: `{from_course, from_node, to_course, to_node,
  length_m: 20, style: "speedboat"|"bridge"}`); Validator erweitern. `RouteTracker`/Positionen über Inselgrenzen hinweg:
  Kantenfolge kann Kanten verschiedener Kurse enthalten (Kurs-ID je Segment).
- **Fähranleger** auf Klaus Island am Salzmuschelkai (Hafensteg): Kreuzung „Fähre zur Vulkaninsel“ / „Weiter auf der
  Küste“ (Vorgabe: Küste), Stegkante bis zum Anleger, dann Übergangskante (20 m), Anleger auf der Vulkaninsel, Kreuzung dort
  analog (Vorgabe: auf der Insel bleiben). Rückfahrt genauso.
- **Darstellung Speedboot** (3D): Figur läuft auf das Boot, Kamera folgt, Boot rauscht mit Gischt (Zeitraffer über die
  20 m), Ausblenden kurz vor Ankunft, Einblenden am anderen Anleger. Szene wechselt dabei die Insel: **nur eine Insel im
  Speicher**, die nächste wird beim Annähern an den Anleger (z. B. 300 m vorher) vorgeladen; nach der Ankunft wird die alte
  freigegeben. Geist (H12), Sprüche (H13: „Leinen los“), Klang (H15: Glocke/Motor) passend.
- **Brücke** als zweiter Stil technisch vorbereitet (gleiche Übergangskante, andere Darstellung: Brücke in Nebel, ausblenden,
  drüben herunter) – Umsetzung mit Beispiel nur im Test/Debug, Einsatz später.
- **GPS/FIT (H10):** Inseln an eigenen geprüften Lagen auf dem Meer (vor Sardiniens Westküste, Zeitzone Europe/Rome, Abstand
  zum Land; Prüfskript `tools/check_course_location.py` erweitern). Überfahrt als gerade Linie übers Wasser; Distanz bleibt
  die gelaufene Distanz.
- **Auswahl im Training (H11c erweitern):** Strecke „Klaus-Archipel“ mit Startinsel + Route; Archipel-Routen über mehrere
  Inseln (z. B. „Inselhüpfer“: Klaus Island → Vulkaninsel → zurück). Klaus Island allein bleibt wie bisher wählbar.
- **Inselkarte/Schatzkarte (H14):** alle Inseln mit Fährlinien (2D-Übersicht des Archipels, 3D je Insel), Abdeckung je
  Insel, Abzeichen „Erste Überfahrt“, später „Alle Inseln betreten“.
- **Vulkaninsel als Rohbau** in H16a: Gelände, Küstenweg, Anleger, einfache Kulisse – genug, um Fähre und Archipel zu
  testen. Die Gestaltung folgt in H16b.

## H16b – Vulkaninsel
- Steckbrief: Lava, Rauch, Serpentinen zum Kraterrand; geeignet für Bergintervalle. Echte Höhenunterschiede für „Steigung
  aus dem Gelände“ (steile Serpentinen, Obergrenzen wie immer über den SafetyGuard).
- Wegenetz mit Routen (z. B. Kraterrunde, Lavafeldweg, Serpentinen zum Gipfel), Orte mit eigenen Namen, Wahrzeichen
  (z. B. Grog-Brauerei am Krater), Gummiente neu versteckt, eigene Abzeichen („Kraterrand erreicht“), eigene Musikstimmung
  (H15) und Wetter (Ascheregen, Glühen), Theme in `3d/theme.js`.

## Dateien und Abgrenzung
Zuerst prüfen, welche Dateien Codex gerade bearbeitet (Kalender-Pfad: Kalender-Abschnitt in `web/api.py`,
`pages/calendar.js`, Kalender-Laden in `pages/training.js`, `3d/banter.js`, `3d/sprueche.*`) – nicht anfassen.
Tabu wie immer: Engine-Befehle/Sicherheit, `ble/*`, `3d/hud.*`, `3d/engine.js`, `vendor/three/*`, Figuren-Dateien.

## Tests
Validator (Übergangskanten), RouteTracker über Inselgrenzen (Vorgabe „auf der Insel bleiben“, Wahl Fähre, Rückfahrt,
mehrere Überfahrten), Positionen/GPS über die Überfahrt (stetige Distanz, gerade Linie), Gelände-Modus 0 % auf Steg und
Überfahrt, Auswahl → API, Karten, Abzeichen; Playwright: Abbiegen zur Fähre, Überfahrt-Sequenz, Ankunft, Rückfahrt,
Speicherfreigabe (nur eine Insel geladen). Gesamtsuite grün.
