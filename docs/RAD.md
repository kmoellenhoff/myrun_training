# Radtraining, Rolle und Radsensoren

Die Bluetooth-Grundlage liest Indoor-Bike-Daten einer FTMS-Rolle sowie optionale Cycling-Power- und
Cycling-Speed-and-Cadence-Dienste (CSC). Die Rad-Engine verwendet dieselben virtuellen Strecken und
einen eigenen Rollen-Lebenszyklus. Die Verbindung ist beim Aufbau passiv: Es wird kein Steuerbefehl
gesendet. Ein echter Hardwaretest steht noch aus.

## Bluetooth und Sicherheit

FTMS (Service `0x1826`) liefert über Indoor Bike Data (`0x2AD2`) je nach Geräte-Flags unter anderem
Geschwindigkeit in km/h, Trittfrequenz in U/min und Leistung in Watt. Außerdem werden, sofern vorhanden,
Fitness Machine Feature (`0x2ACC`), unterstützter Leistungsbereich (`0x2AD8`, Watt), unterstützter
Steigungsbereich (`0x2AD5`, Prozent) und Machine Status (`0x2ADA`) gelesen bzw. abonniert. Ein fehlender
Wert bleibt `null`; er ist kein Messwert null.

Für den FTMS-Steuerpunkt `0x2AD9` sind ausschließlich `0x00` (Steuerung anfordern), `0x05` (Zielleistung
in Watt), `0x11` (Simulationsparameter einschließlich Steigung in Prozent), `0x07` (Start) und `0x08 02`
(Pause) zugelassen. Der Treiber prüft Zielwerte gegen seine Grenzen und gegebenenfalls den vom Gerät
angegebenen Bereich; die Ausführung ist nur bei ausdrücklich aktivierter Steuerung und nach Bestätigung
möglich. Bei einer unklaren Transaktion, etwa nach Zeitüberschreitung, ist eine neue Verbindung nötig.
Die Geräte-API und die CLI-Befehle `scan`, `status` und `monitor` dienen der passiven Diagnose.
Im Training steuert die Rad-Engine die Rolle über die Trainingsendpunkte oder `trainer ride` und begrenzt
die Änderungen mit Rampen.

Cycling Power (`0x1818`, Messung `0x2A63`) und CSC (`0x1816`, Messung `0x2A5B`) werden nur gelesen.
Leistung und Trittfrequenz können von der verbundenen Rolle oder einem als Gerät ausgewählten Sensor
kommen. Frequenzen werden aus aufeinanderfolgenden Umdrehungszählern berechnet; der erste Wert bildet
nur die Grundlage. Die HF bleibt beim vorhandenen [HF-Gurt](HF.md). Separate gleichzeitige Verbindungen
zu weiteren CP-/CSC-Geräten sind über die Geräte-API noch nicht eingerichtet.

## Radtraining

Beim Laden wird `sport: "bike"` gewählt. `POST /api/training/connect` verbindet die gemerkte Rolle im
Schritt „Gerät“, der Start verbindet bei Bedarf; das Radtraining sendet keine Befehle an das Laufband.
Nach Verbindungsverlust geht die Engine auf `connection_lost`; `POST /api/training/resume` verbindet
ausdrücklich erneut. Die Rad-Engine ist über API, CLI, Web-Oberfläche und Simulator nutzbar
(`sports.BIKE_AVAILABLE = True` in `GET /api/sports`).

- **Standardmodus nach Trainingsart (Entscheidung 04.12.2026):** Mit Workout (% FTP oder absolute Watt, ZWO/FIT)
  startet die Rolle in **ERG**; **freies Fahren** startet im **Steigungsmodus** (Widerstand folgt der Strecke).
  Der Snapshot zeigt `bike.mode` schon im Zustand „bereit“.
- **ERG:** Zielleistung aus dem Workout in Prozent der FTP, aus absoluten Wattzielen einer
  Rad-FIT-Datei oder beim freien Fahren (nach Umschalten auf ERG)
  per `PUT /api/training/bike/target_power` (`{"watts": 150}`). Es gibt
  keine Nutzer- oder globale Leistungsgrenze (entfallen am 04.12.2026); begrenzt wird nur auf den von der Rolle
  gemeldeten Leistungsbereich (FTMS 0x2AD8), sonst nur auf ≥ 0. Das Ziel steigt oder fällt
  höchstens um 10 W pro Sekunde. Der Gerätebereich steht im Snapshot unter `bike.max_power_w` (`null`, wenn unbekannt).
- Wechselt man beim freien Fahren von Steigung nach ERG und es gibt noch kein Ziel (0 W), ist das Startziel die
  gemessene Leistung (auf 5 W gerundet), ohne Messwert 100 W; es gilt die 10-W/s-Rampe.
- **Simulation (Standard beim freien Fahren):** `PUT /api/training/bike/mode` mit `{"mode": "sim"}` setzt die Gelände-Steigung
  mit virtuellem Gang um. Es gibt 24 Gänge, Standard 12, wechselbar mit
  `POST /api/training/bike/gear` und `{"delta": 1}` oder `{"delta": -1}`. Der Faktor ist
  `2 ** ((gang - 12) / 12)`. Die gesendete Steigung wird durch Konfiguration (Standard −10 bis
  +15 %), ggf. Nutzer- und Gerätegrenzen begrenzt und ändert sich höchstens um 0,5 Prozentpunkte/s.
- **Freie Abschnitte in Workouts (Entscheidung 04.12.2026):** Hat ein Rad-Workout Wattziele, ein Schritt aber keins
  (z. B. ZWO `<FreeRide>`, im Import `speed_mode: hold`), läuft die Rolle in diesem Abschnitt automatisch im
  Steigungsmodus (Geländesteigung × Gang wie beim freien Fahren) und danach automatisch wieder in ERG. `bike.mode`
  bleibt die Nutzerwahl; `bike.effective_mode` (`erg`/`sim`) ist der wirksame Modus, `bike.free_section` zeigt den
  freien Abschnitt, `bike.target_power_w` ist dort `null`. Übergänge sind sanft: ERG → Steigung startet die
  Steigungsrampe bei 0 % (0,5 %/s), Steigung → ERG startet die Leistungsrampe bei der gemessenen Leistung (10 W/s).
  Die Oberfläche zeigt „Freier Abschnitt – Widerstand nach Strecke“ mit Gang und Steigung.
- **Schalten im ERG = Intensität (Entscheidung 04.12.2026):** Im wirksamen ERG-Modus eines Workouts mit Wattzielen
  verstellt `POST /api/training/bike/gear` (großes + / −, Tasten +/=/−/Bild↑/Bild↓) nicht den Gang, sondern die **Intensität** in
  Schritten von 5 % (−50 % bis +50 %, `bike.erg_offset_pct`). Die Sollleistung wird mit dem Faktor `1 + 0,05 × Schritte`
  multipliziert, für den aktuellen und alle restlichen Schritte, bis man wieder schaltet; bei einem neuen Workout 0.
  Danach gelten Gerätebereich und die 10-W/s-Rampe. Im Steigungsmodus (auch im freien Abschnitt) bleibt es der Gang;
  Gang und Intensität sind getrennte Zustände. Beim freien Fahren in ERG ändert Schalten die Zielleistung um 5 %
  (auf 5 W gerundet, mindestens 5 W). Die früheren Knöpfe −10/−5/+5/+10 W entfallen. Neue Befehle an die Rolle gibt es nicht.
- **ERG aus:** `PUT /api/training/erg` mit `{"enabled": false}` deaktiviert Steuerbefehle. Eine
  bestehende Steuersitzung wird durch Trennen und passives Wiederverbinden aufgegeben; danach werden
  nur Messwerte gelesen. Zum Einschalten ist `{"enabled": true, "confirm": true}` erforderlich.

Die virtuelle Geschwindigkeit entsteht aus gemessener Leistung und der vorzeichenbehafteten
Geländesteigung mit Fahrer- und Radmasse, Luft- und Rollwiderstand sowie Trägheit, nicht aus dem
vom Gerät gemeldeten Tempo. Ohne Profilgewicht werden 75 kg angenommen; Radgewicht Standard 9 kg.
Details und Grenzen des Modells stehen in [ENGINE.md](ENGINE.md#radphysik).

Das Profil kann `ftp_w` und `weight_kg` enthalten (ein altes Feld `max_power_w` wird still ignoriert und beim nächsten Speichern entfernt; ebenso `[trainer] max_power_w` in der Konfiguration, mit Warnung). Radaufzeichnungen enthalten Leistung
und Trittfrequenz, soweit vorhanden. Die Historie zeigt je Radfahrt mittlere und höchste Leistung sowie
mittlere Trittfrequenz aus den gültigen Messwerten während der Fahrt. Historie, Geister und Abzeichen
berücksichtigen die Sportart;
FIT- und Upload-Details stehen in [GARMIN.md](GARMIN.md#radtraining) und [STRAVA.md](STRAVA.md#radtraining).

## Bedienung in der Oberfläche

Alle Radfunktionen der Weboberfläche nutzen ausschließlich die bestehenden Server-Endpunkte; Grenzen,
Rampen und Gerätebefehle liegen weiterhin vollständig beim Server.

- **Nutzerprofil (`#/einstellungen/nutzer`):** Der Abschnitt „Radfahren (Rolle)“ pflegt **FTP (W)** für
  Workouts in `% FTP`, **Gewicht (kg)** für die virtuelle Geschwindigkeit (Standard 75 kg). [Profilfelder im Screenshot](img/rad_profil.png)
- **Rolle einrichten (`#/einstellungen/geraete`):** Die Karte „Rolle (Indoor Cycling)“ (`pages/trainer_panel.js`)
  bietet **Rolle suchen**, **Merken**, **Verbinden**, **Trennen** und **Vergessen**, zeigt Live-Messwerte
  (Leistung, Trittfrequenz, Geschwindigkeit) sowie die von der Rolle gemeldeten Leistungs- und
  Steigungsbereiche. [Rolleneinstellungen im Screenshot](img/rad_einstellungen_rolle.png)
- **Geführter Startablauf (`#/start`):**
  1. **Sportart (Schritt 2):** Auswahl zwischen **Laufen** (Laufband) und **Radfahren** (Rolle)
     ([Desktop](img/rad_start_sportart.png), [Smartphone quer](img/rad_phone_start.png)).
  2. **Training (Schritt 3):** Zur Wahl stehen **Heute geplant** (Kalender mit Nutzer-FTP), **Workout aus der
     Bibliothek** (Leistungsprofil in Watt, Schritte mit Watt und `% FTP`, 3D-Streckenwahl; [Screenshot](img/rad_start_training.png)),
     **Freies Training** („Freies Fahren – ohne Workout, ohne FTP“ samt Insel-/Routenwahl und optionalem
     Rad-Geist) und **Sonstiges** (ZWO-Import direkt, FIT-Import über die Bibliothek, Kalender). Fehlt im Profil die FTP, zeigt
     ein Warnhinweis bei `% FTP`-Workouts den Direktlink zum Profil und sperrt den Weiter-Knopf für dieses
     Workout; Freies Fahren und Workouts mit festen Wattwerten bleiben nutzbar.
  3. **Gerät (Schritt 4):** Lädt das Training und verbindet die gemerkte Rolle automatisch (oder erlaubt
     „Rolle suchen“ und „Merken und verbinden“ direkt im Ablauf), pollt vor Trainingsstart Live-Leistung und
     -Trittfrequenz über `GET /api/trainer` und gibt **„Weiter zum Start“** erst bei verbundener bereiter
     Rolle frei ([Screenshot](img/rad_start_rolle.png)).
  4. **Start (Schritt 5):** Zusammenfassung mit Modus (`ERG`/`Steigung`), Zielleistung, FTP und
     Gerätebereich der Rolle („Rolle: bis … W“, falls bekannt) sowie Sicherheits-Häkchen „Rad sicher in der Rolle eingespannt, Umfeld frei.“ vor **START**
     ([Screenshot](img/rad_start_start.png)).
- **3D- und Live-Ansicht (`#/3d`, `#/live`):** Im Radtraining zeigt die **Kopfzeile** (`renderLimits()` in `app.js`)
  statt der Laufband-Grenzen die geltende Rollengrenze **„Rolle: bis … W“** (aus `snap.bike.max_power_w`, sofern
  vorhanden) sowie optional den Steigungsbereich, falls im Snapshot geliefert; fehlen beide Angaben, erscheint kein
  Laufbandhinweis. Im Leerlauf und beim Laufen bleibt die Kopfzeile unverändert; die `SIMULATOR`-Kennzeichnung bleibt
  immer erhalten. Das HUD zeigt groß **Leistung (W)** (mit Plan-Soll und wirksamer Grenze), **Trittfrequenz (U/min)**,
  virtuelle **Geschwindigkeit (km/h)** und im Steigungsmodus **Gang · Steigung** (im ERG mit Workout „Soll … W (+10 %)“, wenn die Intensität ≠ 0 ist). Die prozedurale Radfahrerfigur
  (`3d/cyclist.js`) tritt im Takt der Trittfrequenz ([3D.md](3D.md#radfahrerfigur-und-rad-ansicht)). Über die
  Bedienleiste (`bike-controls-ui.js`) lässt sich zwischen **ERG** und **Steigung** umschalten. Gang, Intensität und Zielleistung
  stellt das **große halbtransparente + / −** ein (`plus-minus-ui.js`, Logik in `plus-minus-model.js`, dieselbe Komponente wie beim Laufen;
  siehe [BEDIENUNG.md](BEDIENUNG.md#großes--und--laufen-und-rad)): im Steigungsmodus (auch im FreeRide-Abschnitt) **Gang ±1**
  (Beschriftung „Gang“, Anzeige „Gang 13/24 · +3,5 %“), im ERG mit Workout **Intensität ±5 %** („Intensität +10 %“), beim freien Fahren
  in ERG die **Zielleistung ±5 %** („160 W“). Es ist nur sichtbar, solange es wirkt (Training läuft, ERG an, Verbindung). Tasten:
  `+`, `=`, Bild↑ / `-`, Bild↓ (auch Bluetooth-Präsenter oder Schalthebel-Brücken, die Bild↑/Bild↓ senden); die Pfeiltasten bleiben der
  Kreuzungswahl vorbehalten, eine gehaltene Taste löst nur **einen** Schritt aus (Wiederholung wird ignoriert), und während einer laufenden
  Anfrage werden weitere Drücke verworfen. In **Strecke 3D** sitzt es als Spalte am rechten Rand (+ oben, Anzeige, − unten; die Minikarte
  rückt links daneben), in **Live** als Reihe unter den großen Ziffern. Im **Smartphone-Querformat** (`844×390`, `740×360`) bleibt die
  3D-Werkzeugleiste kompakt einzeilig, das +/− steht dort als Reihe (Flächen 64 px) in der Lücke zwischen den HUD-Kacheln unter dem
  Geist-Feld; seltenere Bedienelemente (**Kamera**, **Qualität**,
  **Mitläufer**, **Klang**, **Sprüche**, FPS-Status und **3D aus**) wandern ins Menü **Mehr**, und die kompakte
  Kreuzungswahl lässt HUD-Kacheln, Geist-Feld, Minikarte und STOP-Leiste frei. **ERG: aus** beendet Steuerbefehle
  sofort; beim Wiedereinschalten folgt die Sicherheits-Rückfrage. Screenshots: [3D ERG](img/rad_3d_erg.png) ·
  [3D Steigung](img/rad_3d_sim.png) · [3D Tablet](img/rad_3d_tablet.png) · [Live](img/rad_live.png) ·
  [Live Smartphone hochkant](img/rad_phone_live.png) · [Smartphone quer 3D](img/rad_phone_3d.png).
- **Bibliothek, Kalender, Historie und Inselkarte:** **Bibliothek** (`#/bibliothek`) filtert nach Sportart
  (`Alle` / `Laufen` / `Rad`) und erlaubt beim ZWO-/FIT-/JSON-Import die Sportartwahl; **Kalender**
  (`#/kalender`) schaltet zwischen Laufen und Radfahren (samt Profil-FTP) um; **Historie** (`#/historie`)
  zeigt Sportart-Filter, Rad-Badge sowie `Ø Leistung`, `Max. Leistung` und `Ø Trittfrequenz` (ohne Lauf-Pace);
  **Inselkarte** (`#/karte`) trennt Schatzkarte und Abzeichen per Sportartwahl (Standard Laufen, `?sport=bike`
  für Rad).


## Geräte-API

| Methode | Wirkung |
|---|---|
| `POST /api/trainer/scan?timeout=10` | Sucht Werbung für FTMS, Cycling Power oder CSC; Liste `{name, address, rssi, services}` nach Signalstärke. Dauer auf 3–15 s begrenzt; 409 bei Training oder laufender Suche. |
| `PUT /api/trainer/known` | Merkt `{"address": "…", "name": "…"}`; Name optional. Keine Änderung, solange verbunden (409). |
| `DELETE /api/trainer/known` | Vergisst das Gerät; nur getrennt (sonst 409). |
| `GET /api/trainer` | Status mit `connected` und `known`; nach Anlage eines Treibers zusätzlich u. a. `telemetry`, `power_sensor`, `csc_sensor`, `feature`, Gerätebereiche, `machine_status`, `control_enabled` und `error`. |
| `POST /api/trainer/connect` | Verbindet das gemerkte Gerät passiv; 400 ohne gemerktes Gerät (im Simulator nie: dann die simulierte Rolle), 503 bei Verbindungsfehler. |
| `POST /api/trainer/disconnect` | Trennt; 409 während eines aktiven Radtrainings. |

Der Dienst verbindet beim Start nicht automatisch. Ohne Trainingsstart wird eine explizit verbundene
Rolle nach `prestart_disconnect_s` (Standard 300 s), nach Trainingsende nach `idle_disconnect_s`
(Standard 30 s) getrennt, sofern kein Training aktiv ist. **Lange Pause (06.12.2026):** In der Pause (STOP-Knopf, Browser zu) wird die
Rolle nach `pause_disconnect_s` (Standard 600 s, 0 = aus) ohne weiteren Befehl getrennt (ruhiger Hinweis, kein
Verbindungsverlust, die Rad-Engine bleibt `paused`). „Fortsetzen“ verbindet neu (scheitert das, bleibt das Training pausiert),
die Rad-Engine fordert die Steuerung erneut an (nur FTMS 0x00, danach 0x07/0x08 und die Rampen 0x05/0x11 wie beim Start; in der Pause
gehen keine Leistungs- und Steigungsbefehle raus). Nach `pause_auto_finish_s` (Standard 1800 s) wird das Training wie „Training
beenden“ automatisch beendet und gespeichert („automatisch nach langer Pause beendet“). Die Adresse und der Name stehen lokal in
`<data_dir>/trainer.json` mit Dateirechten 600; keine echten Geräteadressen oder Namen im Repository ablegen.
Im Simulator (Simulator-Schalter oder `--sim`) gilt eine eigene Datei `<data_dir>/trainer-sim.json`; ohne gemerktes Gerät
wird dort automatisch die simulierte Rolle verwendet (kein Suchen/Merken nötig). Die gemerkte echte Rolle bleibt
beim Umschalten unberührt.

## Kommandozeile und Simulator

```bash
myrun-training trainer scan
myrun-training trainer status --address ADRESSE_AUS_SCAN
myrun-training trainer monitor --address ADRESSE_AUS_SCAN --seconds 10
myrun-training --sim trainer scan
myrun-training --sim trainer monitor --seconds 10
myrun-training users add demo-rad "Simulatorprofil" --pace-10k 6:00 --ftp-w 220 --weight-kg 75
myrun-training --sim trainer ride --user demo-rad --free --mode erg --watts 120 --seconds 20 --yes
myrun-training --sim serve --port 8765
```

`status` verbindet kurz und zeigt eine Messung; `monitor` zeigt fortlaufend Messungen, ohne `--seconds`
bis Strg+C. Beide lesen nur und verwenden die angegebene Adresse statt der Web-Gerätemerkung. Im Simulator
ist `--address` optional. Mit laufendem `--sim serve` setzt `POST /api/sim/trainer/console` optional
`power_w` (0–3000), `cadence_rpm` (0–300) und `speed_kmh` (0–150), zum Beispiel
`{"power_w": 150, "cadence_rpm": 85, "speed_kmh": 25}`. Der Endpunkt existiert nur im Simulator.
`trainer ride --workout ID` lädt ein Radworkout aus der Bibliothek. Der CLI-Befehl führt eine zeitlich
begrenzte Fahrt aus. Eine Inselroute wählst du beim Laden über die Trainings-API.
