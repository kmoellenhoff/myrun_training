# Gerätetest-Checkliste (Stand 03.12.2026)

Zum Abhaken am echten MyRun, am Raspberry Pi und am Tablet. Reihenfolge = Wichtigkeit. Was schon erledigt ist, einfach
abhaken. Rückmeldung am einfachsten als Liste „Punkt – ok / Problem: …“ (bei Problemen: was du getan hast, was passiert
ist, möglichst Uhrzeit; Logs mit `journalctl -u myrun-training --since "<Uhrzeit>"`). Keine Konto- oder Gerätedaten in
Rückmeldungen ins Repo schreiben.

**Immer:** Not-Stopp-Schlüssel griffbereit. Für die ersten Läufe eine vorsichtige Nutzergrenze (Profil → Tempo-Grenze)
setzen. Falls auf dem Pi noch der Simulator aktiv ist, vorher zurückstellen:
`sudo systemctl revert myrun-training && sudo systemctl restart myrun-training`.

## A. Sicherheit (zuerst)

- [ ] **Phase-0-BLE-Abbruchtest** nach [PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md) (Band leer, niedriges Tempo).
      Wichtigste Frage: Was macht das Band, wenn die Bluetooth-Verbindung mitten im Lauf abreißt, und ist es danach über
      die Konsole bedienbar?
- [ ] Software-STOP (rote Leiste unten) hält das Band an – auf Live-Seite und in der 3D-Ansicht.
- [ ] **Neu: Verbindung nur beim Training.** Ohne Training ist das Band nicht verbunden (Konsole frei). „Start“ verbindet
      (einige Sekunden) und startet; ca. 30 s nach Trainingsende trennt die App. Ohne Verbindung: STOP-Leiste drücken
      → verbindet und stoppt (Dauer notieren, bis zu ~20 s). Dienst neu starten während das Band läuft (`sudo systemctl
      restart myrun-training`): App verbindet NICHT von selbst – Band über Konsole/Schlüssel anhalten.
- [ ] Not-Stopp-Schlüssel ziehen während eines App-Trainings: Band steht, App zeigt den Zustand verständlich, lauter Alarm.
- [ ] Im Workout: das große **+** / **−** (Live und Strecke 3D) ändert das Tempo um 5 % (z. B. 10 → 10,5 km/h, gilt auch im Folgeschritt); Anzeige „Tempo +5 % · 10,5 km/h“. Tempo an der Konsole ändern bleibt ein km/h-Versatz für die restlichen Schritte („Konsole: Tempo … → Versatz +x km/h“).
- [ ] Tastatur am echten Band: `+`, `=`, Bild↑ und `-`, Bild↓ wirken je Druck genau **einmal**; Taste gedrückt halten (oder Präsenter/Schalthebel mit hängender Taste) ändert das Tempo nur um **einen** Schritt, Pfeiltasten ändern nichts, Tippen in Eingabefeldern auch nicht.
- [ ] „Strecke ablaufen“: das große + / − ändert das aktuelle Tempo um ±5 % (z. B. 10 → 10,5 km/h); die Fläche ist bei Pause, ERG aus oder stehendem Band ausgeblendet.
- [ ] Tempo über der Nutzergrenze anfordern (großes + bzw. Workout mit hohem Tempo): Band bleibt an der Grenze.
- [ ] Steigung ändern bei stehendem Band: wird nicht gesendet (erst bei laufendem Band).
- [ ] Steigungsbefehle bei **an der Konsole gestartetem** Band (Training in der App, Start an der Konsole).
- [ ] Ohne aktives App-Training nur ruhige Hinweise (kein lauter Alarm), auch bei laufendem Band.

## B. Training am Band

- [ ] **Neuer Startablauf** (Menü „Start“): Nutzer → Sportart (Radfahren noch „kommt bald“) → Training → Gerät → Start.
      Im Schritt „Gerät“ verbindet das Band (Anzeige „verbindet …“ → „Laufband bereit“), erst dann „Weiter zum Start“;
      nach START direkt 3D. Ohne Start nach 5 min trennt die App wieder (Konsole frei). „Zurück“ behält die Wahl.
- [ ] Einstellungen → Nutzer / Geräte (frühere Seiten „Nutzer“ und „Laufband“); alte Lesezeichen leiten weiter.
- [ ] „Strecke ablaufen“: Start und „Weiter“ nach Pause per App (Fernsteuer-Modus), Konsolenstart als Rückfall.
- [ ] Workout mit Zeit- und Distanzschritten: Schrittliste, „noch …“ je Schritt, „Gesamt noch ca. …“ (Live und 3D).
- [ ] „Strecke ablaufen“ mit gewählter Route: „Route: x von y km · noch z km“, nach Wenden „abseits der Route“,
      zurück auf der Route zählt es weiter.
- [ ] Gemerkte BLE-Adresse: zweiter Verbindungsaufbau schneller; **Einstellungen → Geräte** zeigt die Adresse, „Vergessen“ wirkt.
- [ ] Automatisch zur 3D-Ansicht beim Start (Profil → `auto_3d_on_start`), falls eingeschaltet.
- [ ] HF-Gurt verbindet sich neben dem Laufband; Laufband hat Vorrang (kein Abbruch der Band-Verbindung).

## C. 3D-Ansicht am Tablet bzw. Pi-Bildschirm

- [ ] Untere Leiste blendet nach 5 s aus, bei Berührung/Maus wieder ein; STOP bleibt immer sichtbar.
- [ ] „Pi verbunden“ / „Band verbunden“ / „ERG an“ nur kurz nach Start bzw. Änderung; Rotes bleibt stehen.
- [ ] ERG-Knopf in der Leiste: Ausschalten sofort, Einschalten nur nach Rückfrage.
- [ ] Minikarte unten rechts: Position, Blickrichtung, gelaufene Route; Knopf „Karte“ schaltet sie ab (bleibt gemerkt).
- [ ] „Umkehren“ in der Leiste: Figur wendet, Steigung im Geländemodus kehrt sich um (Anstieg wird Gefälle).
- [ ] An Kreuzungen in beide Richtungen abbiegen; kein stilles Zurück auf den gerade verlassenen Weg.
- [ ] Höhenprofil unten links folgt der tatsächlich gewählten Route und aktualisiert sich nach Kreuzungswahl/Wenden.
- [ ] Mitläufer auf „Viele“: flüssig? Bei Ruckeln stellt die App auf „Wenige“ und zeigt einen kurzen Hinweis.
      Bitte FPS-Anzeige notieren (Qualität „auto“).
- [ ] Bildschirm bleibt im Training an (Wake Lock), Ton/Warnton funktioniert.

## D. Pi, Installation, Update

- [ ] **Simulator-Schalter** (Einstellungen → Geräte, ganz unten): vorher ggf. alten Override entfernen
      (`sudo systemctl revert myrun-training && sudo systemctl restart myrun-training`). Umschalten → Seite ist nach
      einigen Sekunden wieder da, Kopf zeigt „SIMULATOR“ bzw. nicht mehr; zurück auf echtes Laufband ebenso. Umschalten auf den Simulator geht auch bei ausgeschaltetem Laufband (Zustand unbekannt → nur Hinweis). Ein Lauf im
      Simulator wird nicht automatisch zu Garmin hochgeladen (Historie: „simuliert“), manuell geht es.
- [ ] `sudo install/install.sh` einmal erneut (für Web-Update); Dienst startet, BlueZ-Zugriff klappt.
- [ ] **Einstellungen → Geräte** → „Software-Update“: prüfen, aktualisieren mit Rückfrage, Neustart; im Training gesperrt.
- [ ] Rückfall: Nach einem fehlerhaften Update rollt der Pi nach 60 s automatisch zurück (nur testen, wenn du magst).

## E. Konten (eigene Zugangsdaten, nur lokal)

- [ ] Garmin: Upload eines Laufs, Fotos werden angehängt („Bilder erneut anhängen“ in der Historie).
- [ ] Strava: Verbinden im Profil, nach dem Garmin-Upload werden Name/Beschreibung gesetzt.
- [ ] FIT mit Fähre/Brücke (Archipel, Lagune): in Garmin keine Positionssprünge über das Meer.

## F. Radfahren (Rolle, nach Merge der Rad-Oberfläche)

- [ ] Profil: FTP, Gewicht eintragen (keine Leistungsgrenze; die App respektiert nur den von der Rolle gemeldeten Bereich).
- [ ] Einstellungen → Geräte → Rolle: suchen, merken; Messwerte (Watt, Trittfrequenz) erscheinen beim Treten.
- [ ] Startablauf Radfahren → Freies Fahren → Gerät: „Rolle bereit“ → Start → 3D mit Radfigur; das freie Fahren startet im Steigungsmodus (Widerstand ändert sich mit der Steigung der Strecke).
- [ ] ERG (freies Fahren): das große + / − ändert die Zielleistung um ±5 %, spürbar, Widerstand steigt sanft (höchstens 10 W/s), der von der Rolle gemeldete Gerätebereich wird respektiert. ERG aus, STOP und Aufhören zu treten wirken wie beschrieben.
- [ ] Steigungsmodus: Widerstand folgt dem Gelände, das große + / − (Gang hoch/runter, auch Tasten +/−/Bild↑/Bild↓) erschwert/erleichtert spürbar; gehaltene Taste schaltet nur einen Gang.
- [ ] ERG aus: Rolle frei (kein Widerstand von der App), ERG an nur nach Rückfrage.
- [ ] Workout in % FTP (z. B. ZWO-Import): Zielwerte stimmen, Schrittwechsel sanft.
- [ ] Workout mit FreeRide-Abschnitt: Beim Wechsel in den freien Abschnitt geht die Rolle sanft in den Steigungsmodus (Hinweis „Freier Abschnitt – Widerstand nach Strecke“) und danach sanft zurück in ERG (Leistung steigt ab der aktuellen Leistung, höchstens 10 W/s).
- [ ] Schalten im ERG (großes + / −, Tasten +/−): Anzeige „Intensität ±x %“, Wattziel ändert sich in 5-%-Schritten (höchstens 10 W/s Rampe) und gilt für den Rest des Workouts; im Steigungsmodus ändert Schalten weiter den Gang.
- [ ] STOP und Training beenden; Fahrt in der Historie (Ø-Leistung, Trittfrequenz); Garmin/Strava als Radfahrt.
- [ ] Laufband bleibt während des Radtrainings unberührt (Konsole frei, keine Verbindung).

