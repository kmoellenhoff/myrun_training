# Nächste Wünsche des Nutzers (30.11./01.12.2026) – Reihenfolge: Lagunen-Atoll (+ GPS-Regel), Nebelinsel, „Strecke ablaufen“, Fotos

## 1. Lagunen-Atoll und Nebelinsel (wie H16b, je eigene direkt wählbare Insel, an das Archipel/die Fähre angebunden)
- **Lagunen-Atoll:** Stege übers Wasser, flache Sandbänke, türkise Lagune, Delfine; geeignet für Erholungsläufe.
  Verbindung als **Brücke** (zweiter Übergangsstil aus H16a: auf die Brücke laufen, ausblenden, drüben herunter).
- **Nebelinsel:** Nacht, Nebel, Glühwürmchen, Geisterschiff (Bezug H12/H17c); ruhige lange Läufe.
- **Hintergrundmusik beider Inseln: entspannte Chillout-/Elektro-Musik** (eigene generative Klangbausteine in `klang.js`,
  weiche Pads, ruhiger Beat, keine bekannten Stücke nachbilden); Stimmung je Insel.
- Je Insel: Routen, Orte, Wahrzeichen, Gummiente, Abzeichen, GPS-Lage geprüft, Karten.

## 2. Automatische Fotos für die Aktivität
- Fotos (Screenshots der 3D-Szene) automatisch **bei Start, im Ziel und beim Vorbeilaufen an wichtigen Elementen**
  (Wahrzeichen, Orte, Stadion, Krater, Fähre …), dazu ein **3D-Übersichtsbild der Insel vor dem Start** und nach dem Ziel
  eine **Karte mit Stecknadeln** (Route, Fotopunkte). Ablage beim Lauf in der Historie, Anhang an die Garmin-Aktivität wie
  die bisherigen Bilder (`upload_activity_image`), Anzahl begrenzt, abschaltbar je Nutzer.
- Technisch: Aufnahme im Browser der 3D-Ansicht (Canvas → Bild) und Upload an den Server (neuer Endpunkt, Größenbegrenzung);
  Karte mit Stecknadeln serverseitig mit Pillow (wie Übersichtsbild). Nur wenn die 3D-Ansicht offen ist.

## 3. Modus „Strecke ablaufen“ (Frage des Nutzers, noch zu bestätigen)
Wunsch: Start und Stop am Laufband, **Tempo über die Konsole**, **Steigung kommt von der Karte**.
Vorschlag:
- Neuer Trainingsmodus ohne Workout: Insel + Route wählen, „Bereit“. Startet das Band an der Konsole, beginnt die Aufzeichnung
  automatisch; Stop an der Konsole = Pause, nach längerem Stillstand (z. B. 60 s) Lauf beenden und speichern.
- Tempo: die App sendet **keine** Tempo-Befehle – außer zur Begrenzung, falls an der Konsole mehr als die Grenze eingestellt
  wird (wie heute bei ERG an: zurück auf das Maximum; Phase-0-Sperre gilt).
- Steigung: aus dem Gelände der gewählten Route (Pfad aus H11b, SafetyGuard, nur bei laufendem Band, bergab 0 %).
- Offen/zu prüfen am Gerät: nimmt der MyRun FTMS-Steigungsbefehle an, wenn das Band an der Konsole gestartet wurde?
- **Entscheidung des Nutzers (01.12.2026):** Vorschlag angenommen. Stop an der Konsole = **Pause**; es gibt **kein
  automatisches Trainingsende** – beendet wird nur **mit Bestätigung** nach einer Pause (Knopf „Training beenden“ +
  Rückfrage). Das soll grundsätzlich so sein (auch in anderen Modi kein automatisches Ende bei Stillstand).

## 4. GPS bei Überfahrten (Entscheidung des Nutzers, 01.12.2026)
Während der 20-m-Übergangskante (Fähre, Brücke) GPS geradeaus weiter ins Meer schreiben (als gäbe es kein Boot), dann ein
virtuelles „Pause“ (FIT timer stop) und auf der neuen Insel am Anleger wieder „Start“ (timer start). Distanz bleibt die
gelaufene. Wird mit dem Lagunen-Atoll umgesetzt (gilt für Fähre und Brücke).
