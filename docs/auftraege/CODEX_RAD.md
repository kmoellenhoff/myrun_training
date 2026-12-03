# Auftrag für Codex: Radfahren auf der Rolle (Bluetooth + Radmodus der Engine)

**Branch:** `codex/rad` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte zuerst
lesen, ebenso [CLAUDE.md](../../CLAUDE.md) (neue Regel „Smarttrainer“ und „Fremde Sensoren nur lesend“),
[AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md), [docs/PLAN_CYCLING.md](../PLAN_CYCLING.md) (Plan,
Entscheidungen, **Abschnitt 5 Schnittstellen – verbindlich**), [docs/ENGINE.md](../ENGINE.md), [docs/HF.md](../HF.md),
[docs/ZWO.md](../ZWO.md), [docs/GARMIN.md](../GARMIN.md).

Parallel baut Gemini auf `gemini/startablauf` den neuen Startablauf (Oberfläche). **Du änderst keine Oberfläche**
außer, wo für Tests unvermeidbar; die Rad-Oberfläche (HUD, Live, Profil, Radfigur) kommt später in einem eigenen Auftrag.
Alles Neue muss über API, Snapshot, CLI und Simulator testbar sein.

## Sehr oft committen und pushen

Nach jedem kleinen Teilschritt committen und sofort `git push -u origin codex/rad`, auch Zwischenstände. Jeder Commit
lauffähig, Tests grün. Den Abschnitt „Fortschritt“ unten bei jedem Commit pflegen (erledigt, offen, nächster konkreter
Schritt, Testergebnis, Abweichungen), so dass jemand ohne deinen Verlauf übernehmen kann.

## Sicherheit (verbindlich)

- **Laufband unverändert:** Befehle, SafetyGuard, Verbindungsverlust-Verhalten, Dienststart-Prüfung, Alarme des
  MyRun bleiben wie sie sind. Ein Radtraining sendet **nichts** an das Laufband. Bestehende Laufband-Tests unverändert grün.
- **Rolle:** nur FTMS-Steuerpunkt 0x00, 0x05, 0x11, 0x07/0x08 (CLAUDE.md). Zielleistung serverseitig auf
  min(Nutzergrenze `max_power_w`, globale Grenze in der Konfiguration) begrenzt; simulierte Steigung begrenzt (Vorschlag
  −10 … +15 %, Konfiguration); Änderungen als sanfte Rampe. ERG aus = keine Befehle an die Rolle.
- **Fremde Sensoren nur lesend:** Cycling Power (0x1818), Cycling Speed & Cadence (0x1816), HF wie bisher.
- Keine Geräteadressen, Namen oder Kontodaten im Repo; Tests und Screenshots nur mit Simulator.

## Teil R1: Bluetooth Rolle und Sensoren

1. **FTMS Indoor Bike** (Service 0x1826): Indoor Bike Data (0x2AD2) lesen (Geschwindigkeit, Trittfrequenz, Leistung,
   je nach Flags), Fitness Machine Feature (0x2ACC) und unterstützte Bereiche (Leistung 0x2AD8, Steigung 0x2AD5) lesen,
   Steuerpunkt (0x2AD9) mit Antworten auswerten, Machine Status (0x2ADA). Modul z. B. `ble/trainer.py`, Protokoll
   getrennt und mit Bytetests (Muster `ble/protocol.py`).
2. **Cycling Power** und **CSC** als optionale, nur lesende Quellen (Leistung/Trittfrequenz), falls die Rolle sie statt
   oder zusätzlich zu FTMS liefert. Zwift Hub One liefert FTMS; andere Rollen sollen genauso gehen.
3. **Simulator** (`ble/sim_trainer.py`, Muster `sim_device.py`, `sim_hr.py`): Rolle mit einstellbarer Leistung und
   Trittfrequenz (z. B. über `/api/sim/console` bzw. CLI), reagiert auf ERG/Steigung plausibel; Schalter `--sim` wie heute.
4. **Gerät merken und suchen:** Endpunkte laut PLAN_CYCLING Abschnitt 5 (`/api/trainer…`), `<data_dir>/trainer.json`
   (600), Muster `known_device.py`. Suche nach FTMS-Indoor-Bike/CP/CSC-Diensten.
5. **Koordinator** (`ble/coordinator.py`): Das Laufband behält Vorrang für seine Vorgänge. Aber: Ein Radtraining muss auch
   bei **ausgeschaltetem Laufband** funktionieren (heute blockiert `priority_offline` alle Nicht-Vorrang-Geräte). Lösung
   z. B.: Während eines Radtrainings blockiert ein getrenntes Laufband die Rolle nicht; Laufband-Versuche dürfen die Rolle
   nicht dauerhaft verdrängen. **Wie das Laufband (Entscheidung des Nutzers 03.12.2026, auf `main` umgesetzt):** Die
   Rolle verbindet sich im **Schritt „Gerät“** des Startablaufs über `POST /api/training/connect` (für Radtrainings an der
   dafür vorgesehenen Stelle ergänzen), „Start“ verbindet als Rückfall bei Bedarf; Trennen nach `prestart_disconnect_s`
   ohne Start bzw. `idle_disconnect_s` nach dem Ende; kein automatisches Verbinden beim Dienststart. Den Ablauf des
   Laufbands (`web/api.py` `training_connect`/`training_start`, `web/state.py`) als Vorbild nehmen; `git merge origin/main`
   vor Teil R1.
6. Tests: Protokoll-Bytes, Simulator, Verbindungsaufbau und -verlust der Rolle, Koordinator mit Laufband aus/an.

## Teil R2: Radmodus der Engine

1. **Architektur:** Sportart `sport` ("run" Standard, "bike") beim Laden (Schnittstellen Abschnitt 5). Empfehlung: eine
   kleine Geräte-Schnittstelle (Laufband-Adapter ruft exakt die heutigen Wege auf; Rollen-Adapter für Rad), damit Kurs,
   Wegenetz, Routenrest, Höhenprofil, Geist, Mitläufer, Fotos, Historie für beide Sportarten weiterlaufen. Begründete
   Abweichungen erlaubt, im Fortschritt notieren. `runner.py` nicht unnötig umbauen.
2. **Physikmodell** (eigenes Modul, rein, gut testbar): Geschwindigkeit aus Leistung mit Masse (Fahrer `weight_kg` +
   Rad, Standard 9 kg), Rollwiderstand, Luftwiderstand (CdA, Luftdichte), Steigung aus dem Gelände der Insel
   (`courses/terrain_incline.py`, richtungsrichtig wie beim Laufen) und Trägheit (Beschleunigung aus Kraftbilanz, kein
   Springen). Bergab begrenzt, Stillstand bei 0 W möglich. Werte und Formeln in docs/ENGINE.md.
3. **Modi:**
   - **ERG** (Standard): Zielleistung aus Workout-Schritt (% FTP) oder freier Wahl (`target_power`), an die Rolle per 0x05.
   - **Steigungsmodus** (`mode = "sim"`): Steigung aus dem Gelände per 0x11 an die Rolle, mit **virtuellen Gängen**
     (`gear`, z. B. 1–24 mit Faktor-Tabelle, Standardgang in der Mitte), die den an die Rolle gesendeten Widerstand
     skalieren, damit steile Stellen mit Einzelritzel fahrbar bleiben. Gang +/− per API.
   - **ERG aus:** keine Befehle, nur Messwerte.
4. **Workouts Rad:** Schritte mit Leistungsziel in % FTP (Workout-Modell erweitern, rückwärtskompatibel; Laufworkouts
   unverändert). ZWO-Import für `sportType` `bike`: `Power` = Anteil der FTP (Zwift-Standard), Laufimport unverändert.
   Bibliothek/Kalender liefern die Sportart je Workout mit. Editor für Rad-Workouts nicht nötig (später).
5. **Profil:** `ftp_w`, `weight_kg`, `max_power_w` (Schnittstellen Abschnitt 5), Validierung, API wie andere Profilfelder.
6. **Aufzeichnung und Export:** Recorder mit Leistung und Trittfrequenz; FIT mit Sportart Radfahren (indoor/virtuell),
   Leistung, Trittfrequenz, HF, Insel-GPS (wie beim Laufen inkl. Fähre/Brücke); Garmin-Upload und Strava
   (`VirtualRide`); Historie mit Sportart, Geist und Abzeichen getrennt nach Sportart (Laufgeister nicht für Rad).
7. **Freischalten:** `BIKE_AVAILABLE` in `sports.py` (legt Gemini an; falls noch nicht auf `main`, selbst anlegen wie in
   Abschnitt 5 beschrieben) auf `True`, sobald Radtraining im Simulator vollständig läuft.
8. Tests: Physik (Grenzwerte, Steigung, Trägheit), ERG-Begrenzung (Nutzergrenze, globale Grenze, Rampe), Steigungsmodus
   mit Gängen, Workout % FTP, ZWO bike, Snapshot-Felder, FIT zurücklesen (Sportart, Leistung, Trittfrequenz), Laufband
   bekommt im Radtraining keinen Befehl, Radtraining bei ausgeschaltetem Laufband, alle bestehenden Tests grün.

## Doku

docs/ENGINE.md, docs/WEB_API.md, docs/HF.md (bzw. neue docs/RAD.md für Rolle, Physik, Gänge), docs/ZWO.md,
docs/GARMIN.md/STRAVA.md (Sportart), docs/SICHERHEIT.md (Regeln für die Rolle). Relative Links prüfen.
`docs/STAND.md` **nicht** ändern.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- Ausgangspunkt: `codex/rad` basiert auf `origin/main` bei `d91f00d`. Die unveränderte Python-Vollsuite meldete
  1468 bestandene und 31 übersprungene Tests. Alle zwölf Node-Testdateien bestanden.
- R1.1: `ble/trainer_protocol.py` kodiert ausschließlich die freigegebenen FTMS-Steuerpunkte und dekodiert
  Indoor-Bike-Daten, Merkmale, Bereiche, Quittungen sowie Statusdaten. `ble/cycling_sensors.py` verarbeitet
  Cycling Power und CSC ausschließlich lesend. Elf gezielte Byte- und Sensortests bestanden. Nächster Schritt:
  Rolle und Simulator über den Bluetooth-Koordinator anbinden und Verbindungsfehler prüfen.
- R1.2: `ble/trainer.py` verbindet passiv und begrenzt Steuerbefehle auf bestätigte, freigegebene FTMS-Transaktionen.
  Nach Linkverlust oder einer unklaren Quittung ist eine neue ausdrückliche Verbindung erforderlich. Die Rolle kann
  auch bei ausgeschaltetem Laufband verbinden. Der Vorrang endet nach der Suche beziehungsweise dem Aufbau.
  Treiber, Simulator und Koordinator bestanden zwölf gezielte Tests, darunter Timeout, verspätete Quittung,
  Sensorverbindung und Abbruch. Nächster Schritt: Geräte-API und CLI mit Zeitlimits als R1 abschließen.
- R1.3 abgeschlossen: Geräte-API und CLI können die Rolle suchen, merken, passiv verbinden und Messwerte
  ausgeben. Die Adresse bleibt lokal in `trainer.json` (600). Rollenverbindungen werden nur ausdrücklich
  gestartet und nach der Vorstart- beziehungsweise Leerlauffrist getrennt. Der REST-Simulator lieferte nach
  Scan, Geräteauswahl und passiver Verbindung 175 W bei 85 rpm. `trainer scan` und `trainer status` im Simulator
  erfolgreich. Gezielter Geräte-/HF-/Laufband-Lauf: 117 bestanden. Python-Vollsuite: 1497 bestanden,
  31 optionale Tests übersprungen (Garmin, Geografie, ShellCheck). Zwölf Node-Testdateien bestanden.
  [Rollen-Dokumentation](../RAD.md)
- R2.1: Optionale Profilfelder für FTP, Gewicht und Leistungsgrenze sowie ein eigener Abschnitt `[trainer]`
  für globale Leistung, Steigung und Radgewicht sind validiert. Bestehende Profile bleiben lesbar.
  82 gezielte Profil-, Konfigurations- und Geräte-API-Tests bestanden. Nächster Schritt: Physik, FTP-Workouts
  und Radaufzeichnung ergänzen. Die Freischaltung folgt nach der Prüfung des vollständigen Simulator-Trainings.
- R2.2: Reines Physikmodell mit Trägheit, Luft- und Rollwiderstand, richtungsabhängiger Steigung, 24 virtuellen
  Gängen und Rampenfunktion. Der Treiber liefert je Messgröße nur frische FTMS-/CP-/CSC-Werte und prüft
  bekannte Gerätefähigkeiten vor Zielbefehlen. 31 gezielte Physik-, Treiber- und Sensortests bestanden.
  Nächster Schritt: Leistungsworkouts und sportartspezifische Aufzeichnung anbinden.
- R2.3: Das Workout-Modell und ZWO verarbeiten `bike` mit Leistungszielen in Prozent der hinterlegten FTP.
  Leistungsworkouts benötigen vor dem Laden eine gültige FTP. Bibliothek und Kalender können Lauf und Rad
  unterscheiden. Der Import von Rad-Workouts ist für ZWO umgesetzt. 36 gezielte Modell- und ZWO-Tests
  bestanden. Nächster Schritt: Aufzeichnung, Rad-Engine und Lade-Endpunkte verbinden.
- R2.4: Historie und Rad-FIT enthalten Sportart, Watt und Trittfrequenz. FIT nutzt bei Inselkursen die
  vorhandene GPS-Spur. Geister, Abzeichen und Kartenfortschritt sind nach Sportart getrennt; die Strava-Zuordnung
  kennt `VirtualRide`. FIT wurde mit `fitdecode` geprüft, alte Lauf-FIT-Daten blieben bytegleich.
  98 gezielte Aufzeichnungs-, Historien-, FIT- und Strava-Tests bestanden. Nächster Schritt: Rad-Engine und API
  im Simulator gemeinsam prüfen.
- R2.5: Eine eigene Rad-Engine nutzt Kurs und Aufzeichnung der bestehenden Engine mit einem reinen
  Anzeigeadapter. Sie hält keine Laufbandverbindung und steuert die Rolle getrennt. Das hält die Änderungen
  am Laufbandpfad auf die Abweisung von Rad-Workouts vor dem Gerätezugriff beschränkt. Der Startablauf aus
  `d91f00d` dient als Basis. Laden, Verbinden, Starten und die Moduswechsel sind über die API verfügbar.
  Rad-FIT-Workouts aus dem Kalender unterstützen auch absolute Wattziele. Mit `trainer ride` lässt sich ein
  Workout oder eine freie Fahrt per CLI ausführen. Inselrouten werden über die Trainings-API ausgewählt.
- Simulator-Abnahme: Die Leistungsgrenze von 220 W griff bei einem Workout mit 120 % FTP. Die Fahrt lieferte
  85 U/min und Insel-GPS in einem als Radfahrt dekodierten FIT. Geprüft wurden auch der Start ohne vorheriges
  Verbinden, Steigungsmodus mit Gangwechsel und passives Weiterfahren nach „ERG aus“. Das Laufband blieb
  getrennt. Radfahren ist in `/api/sports` freigeschaltet. Die Rad-Oberfläche und die Prüfung an realer Hardware
  sind Folgeaufgaben. [Bedienung und Schnittstellen](../RAD.md)
- R2 abgeschlossen: `f425a2f` ist nach dem erneuten Simulatorlauf geprüft. Die Python-Vollsuite meldet
  1553 bestandene Tests und 31 übersprungene optionale Tests (Garmin, Geografie, ShellCheck).
  Alle zwölf Node-Testdateien bestanden. Die Nachtests bestätigen den bestehenden Garmin-CLI-Bericht
  und die bisherige Auflösung von Laufworkouts. Offene Folgearbeit: Rad-Oberfläche und Hardware-Abnahme.
