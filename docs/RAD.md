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
ausdrücklich erneut. Die Rad-Engine ist über API, CLI und Simulator nutzbar; `GET /api/sports` meldet Radfahren für die Oberfläche erst
mit der Rad-Oberfläche als verfügbar (`sports.BIKE_AVAILABLE`). Die Rad-Oberfläche folgt in
einem eigenen Auftrag.

- **ERG** ist der Standard: Zielleistung aus dem Workout in Prozent der FTP, aus absoluten Wattzielen einer
  Rad-FIT-Datei oder beim freien Fahren
  per `PUT /api/training/bike/target_power` (`{"watts": 150}`). Das Minimum aus Nutzergrenze, globaler
  `[trainer] max_power_w` (Standard 400 W) und Gerätegrenze begrenzt das Ziel; es steigt oder fällt
  höchstens um 10 W pro Sekunde. Die geltende Grenze steht im Snapshot unter `bike.max_power_w`.
- **Simulation:** `PUT /api/training/bike/mode` mit `{"mode": "sim"}` setzt die Gelände-Steigung
  mit virtuellem Gang um. Es gibt 24 Gänge, Standard 12, wechselbar mit
  `POST /api/training/bike/gear` und `{"delta": 1}` oder `{"delta": -1}`. Der Faktor ist
  `2 ** ((gang - 12) / 12)`. Die gesendete Steigung wird durch Konfiguration (Standard −10 bis
  +15 %), ggf. Nutzer- und Gerätegrenzen begrenzt und ändert sich höchstens um 0,5 Prozentpunkte/s.
- **ERG aus:** `PUT /api/training/erg` mit `{"enabled": false}` deaktiviert Steuerbefehle. Eine
  bestehende Steuersitzung wird durch Trennen und passives Wiederverbinden aufgegeben; danach werden
  nur Messwerte gelesen. Zum Einschalten ist `{"enabled": true, "confirm": true}` erforderlich.

Die virtuelle Geschwindigkeit entsteht aus gemessener Leistung und der vorzeichenbehafteten
Geländesteigung mit Fahrer- und Radmasse, Luft- und Rollwiderstand sowie Trägheit, nicht aus dem
vom Gerät gemeldeten Tempo. Ohne Profilgewicht werden 75 kg angenommen; Radgewicht Standard 9 kg.
Details und Grenzen des Modells stehen in [ENGINE.md](ENGINE.md#radphysik).

Das Profil kann `ftp_w`, `weight_kg` und `max_power_w` enthalten. Radaufzeichnungen enthalten Leistung
und Trittfrequenz, soweit vorhanden. Die Historie zeigt je Radfahrt mittlere und höchste Leistung sowie
mittlere Trittfrequenz aus den gültigen Messwerten während der Fahrt. Historie, Geister und Abzeichen
berücksichtigen die Sportart;
FIT- und Upload-Details stehen in [GARMIN.md](GARMIN.md#radtraining) und [STRAVA.md](STRAVA.md#radtraining).

## Geräte-API

| Methode | Wirkung |
|---|---|
| `POST /api/trainer/scan?timeout=10` | Sucht Werbung für FTMS, Cycling Power oder CSC; Liste `{name, address, rssi, services}` nach Signalstärke. Dauer auf 3–15 s begrenzt; 409 bei Training oder laufender Suche. |
| `PUT /api/trainer/known` | Merkt `{"address": "…", "name": "…"}`; Name optional. Keine Änderung, solange verbunden (409). |
| `DELETE /api/trainer/known` | Vergisst das Gerät; nur getrennt (sonst 409). |
| `GET /api/trainer` | Status mit `connected` und `known`; nach Anlage eines Treibers zusätzlich u. a. `telemetry`, `power_sensor`, `csc_sensor`, `feature`, Gerätebereiche, `machine_status`, `control_enabled` und `error`. |
| `POST /api/trainer/connect` | Verbindet das gemerkte Gerät passiv; 400 ohne gemerktes Gerät, 503 bei Verbindungsfehler. |
| `POST /api/trainer/disconnect` | Trennt; 409 während eines aktiven Radtrainings. |

Der Dienst verbindet beim Start nicht automatisch. Ohne Trainingsstart wird eine explizit verbundene
Rolle nach `prestart_disconnect_s` (Standard 300 s), nach Trainingsende nach `idle_disconnect_s`
(Standard 30 s) getrennt, sofern kein Training aktiv ist. Die Adresse und der Name stehen lokal in
`<data_dir>/trainer.json` mit Dateirechten 600; keine echten Geräteadressen oder Namen im Repository ablegen.

## Kommandozeile und Simulator

```bash
myrun-training trainer scan
myrun-training trainer status --address ADRESSE_AUS_SCAN
myrun-training trainer monitor --address ADRESSE_AUS_SCAN --seconds 10
myrun-training --sim trainer scan
myrun-training --sim trainer monitor --seconds 10
myrun-training users add demo-rad "Simulatorprofil" --pace-10k 6:00 --ftp-w 220 --weight-kg 75 --max-power-w 200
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
