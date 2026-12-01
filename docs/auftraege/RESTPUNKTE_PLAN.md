# Plan: Restpunkte nacheinander abarbeiten (Stand 01.12.2026)

Gerätetests macht der Nutzer später (Checkliste unten). Alle Punkte hier sind ohne Laufband im Simulator umsetzbar.
Aufteilung so, dass Claude und Codex **parallel** arbeiten können, ohne dieselben Dateien zu ändern. Jede Zeile ist ein
eigener, abgeschlossener Schritt mit Tests, Commit und STAND.md-Eintrag.

## Claude (Szene, Wegenetz, Überfahrten, Server-Logik)

| Nr. | Inhalt | Dateien (Claude-Bereich) |
|---|---|---|
| **C1** (→ **Codex**, Nutzer 01.12.2026) ✅ erledigt | „Weg folgt Band“: kein Höhensprung am Stadioneingang (Zufahrt/Bahn/Rückweg weich an die Live-Höhe anschließen); Wegweiser, Palmen und Truhen folgen der live angehobenen Weghöhe | `3d/scenery.js`, `3d/terrain.js`, `3d/route.js`, `3d/signs.js` |
| **C2** (**erledigt** 01.12.2026, siehe [3D.md](../3D.md#c2--überfahrten-im-bild)) | Überfahrten im Bild: Kamera nah an Boot bzw. Brücke (Boot gut sichtbar, Gischt, Laterne), Kamera-Rückstand durch den Zeitraffer der Übergangskante beheben; echter Simulator-Lauf über Fähre, Brücke und Nebelboot (nicht nur eingespielte Daten) | `3d/ferry.js`, `3d/motion.js`, `3d/camera.js`, Block in `pages/scene3d.js` |
| **C3 (erledigt 01.12.2026, siehe 3D.md)** | Insel-Feinschliff: Delfine auch nah am Steg (Begegnungsstellen), Lavarisse nah am Weg kräftiger glühen, Mini-Karten zeigen Lagune als Wasser, Nebelinsel früher erreichbar (zweiter Anleger oder Route mit früher Überfahrt – Vorschlag im Bericht) | `courses/lagoon_*`, `volcano_*`, `nebel_*`, `archipelago.py`, `3d/lagoon*.js`, `volcano*.js`, `nebel*.js`, `tools/make_island_map.py` |
| **C4** (**erledigt** 01.12.2026, siehe [3D.md](../3D.md#c4--abzeichen-dauerhaft-wege-karte-spiegelt-die-läufe)) | Schatzkarte (Entscheidung des Nutzers 01.12.2026, Variante 2): beim Löschen eines Laufs die **Wege-Karte** sofort neu berechnen, **Abzeichen bleiben dauerhaft** (eigene Ablage, unabhängig vom Lauf); **beim Start der App** im Hintergrund für alle Nutzer additiv nachrechnen (nur hinzufügen, nie entfernen; während eines laufenden Trainings warten); Knopf „Neu berechnen“ aus der Inselkarte entfernen, CLI `badges rebuild` bleibt (ebenfalls additiv) | `badges.py`, Lösch-Pfad in `history.py`, `web/api.py` (Löschen), App-Start (`web/state.py`/`app`), `pages/karte.js` (Knopf entfernen), Tests, Doku |
| **C6** (**erledigt** 01.12.2026, siehe [3D.md](../3D.md#c6--gelände-folgt-dem-weg)) | „Weg folgt Band“: Gelände mit anheben (Wunsch des Nutzers nach C1): bei live angehobenen Wegen bzw. angehobenem Stadion entstehen grüne Gräben/Böschungen und ein „schwebendes“ Stadion – das Gelände neben gelaufenen Wegen und um Zufahrt/Stadion weich mitführen (Korridor mit Übergang), damit es natürlich aussieht | `3d/terrain.js`, `3d/scenery.js`, `3d/live_network.js`, `3d/ground_anchors.js` |
| **C5** | Weitere Inseln (Dschungelruinen, Nordlicht-Fjord, Hafenstadt, Pixel-Insel als Hommage) – je Insel ein eigener Schritt, nur nach Freigabe des Nutzers | wie Vulkaninsel/Atoll/Nebelinsel |

## Codex (Inhalte, Bilder, Historie, Anzeige)

| Nr. | Inhalt | Dateien (Codex-Bereich) |
|---|---|---|
| **X1** | Sprüche für Vulkaninsel, Lagunen-Atoll, Nebelinsel und Überfahrten: neue Anlässe (Kraterrand, Lavafeld, Stegpfad/Lagune, Delfinbucht, Brücke, Fähre, Nebelboot, Glühwürmchen, Geisterbucht, Leuchtfeuer) mit je 8–12 eigenen Sprüchen | `3d/banter.js`, `3d/sprueche.json/.js`, `banter-ui.js`, `tests/test_h13.py` |
| **X2** | Übersichtsbild (Garmin `overview.png`) und Historien-Übersicht mit **neu erhaltenen Abzeichen** (Symbole + Namen), Platz für Inselname/Route | Bild-Modul (Pillow), `history.py` (Übersicht), `pages/history.js` |
| **X3** | Historie: Skizze offener Strecken ohne Schlusslinie (nur geschlossene Kurse schließen), Insel-Skizzen bei Archipel-Läufen prüfen | `history.py` (Track/Skizze), `pages/history.js`, Bild-Modul |
| **X4** | Geist in großer Entfernung besser erkennbar (Figur leicht mitskalieren oder Umriss/Leuchten, Schild bleibt) | `3d/ghost.js`, `3d/ghost.css` |
| **X5** | Standardfigur setzen – **erst nach Entscheidung des Nutzers** (Vergleich: [3D_FIGUREN.md](../3D_FIGUREN.md)) | `users.py` (Standard), Doku |

Gemeinsame Dateien (`docs/STAND.md`, `docs/3D.md`): bei Konflikten beide Einträge behalten. Vor jedem Push `git pull --rebase`.

## Reihenfolge
- Claude: **G1 → C2 → C3 → C4**, danach C6, C5 nur auf Wunsch. **C1 übernimmt Codex** (nach G1, gleiche Szenendateien).
- Codex parallel: **X1 → X2 → X3 → X4**, X5 nach Entscheidung.

## Entscheidungen des Nutzers
1. **Standardfigur (X5): die ursprüngliche Klötzchenfigur (`classic`)**, die anderen bleiben wählbar – von Claude umgesetzt
   (01.12.2026); X5 entfällt für Codex. Bestehende Profile behalten ihre gespeicherte Figur.
2. **Nebelinsel früher erreichbar (C3): eigene Route mit früher Überfahrt, Start an anderer Stelle** (Start in der Nähe des
   Nebelboot-Anlegers auf Klaus Island; Routen mit eigenem Startpunkt im Netz).
3. Weitere Inseln (C5): offen.
4. **Grafik Stufe 1 (G1) vor C1** (Entscheidung 01.12.2026): Tone Mapping, Bloom, bessere Kantenglättung, Sky-/Water-Shader,
   Umgebungslicht, weiche Schatten/SSAO, Tiefeneffekt – Low-Poly-Stil bleibt; Vorher/Nachher-Vergleichsbilder.

## Checkliste Gerätetests (Nutzer, später)
1. **Phase-0-BLE-Abbruchtest** (`tools/phase0_ble_abbruchtest.py`, Ergebnis in STAND.md). Die Sperre ist auf Wunsch des Nutzers bereits entfernt (01.12.2026); bis zum Test eine vorsichtige Nutzergrenze im Profil setzen.
2. Raspberry Pi 4 Model B (statt Pi 5, Nutzer 01.12.2026): Installation (`install/install.sh`, 64-bit OS) und 60-Minuten-Stabilitätstest.
3. „Strecke ablaufen“: **Start per App** („Start“, danach „Weiter“ nach Pause; die Konsole ignoriert die Starttaste im Fernsteuer-Modus), Stop an App oder Konsole, Tempo per App (±0,5, 10/12/15 km/h) oder Konsole, Steigung aus dem Gelände. Zusätzlich prüfen: „Beim Trainingsstart automatisch zur 3D-Ansicht“ (Profil).
4. „STOP / Pause“: Pause, Fortsetzen, „Training beenden“; Tempo-Grenze bei „ERG aus“.
5. „Steigung aus dem Gelände“ auf Gipfelrunde und Vulkan-Serpentinen (zuerst Stärke 50 %).
6. Garmin/Strava mit echtem Konto: Fotos und Karte an der Aktivität, virtuelle Strecke, GPS-Pause bei Fähre/Brücke,
   Distanz bei langen verkleinerten Strecken, Höhenmeter.
7. Klang: Signale, Musik je Insel (Chillout auf Atoll/Nebelinsel), Vorlesen der Sprüche; Lautstärke gegenüber dem Alarmton.
8. Bildrate auf Tablet/Laptop/Handy: Stadion mit Fans, Nebelinsel, Inselkarte 6×.
9. Bildschirm bleibt an (iOS/Android).
