# Rolle und Radsensoren (R1)

Die Bluetooth-Grundlage liest Indoor-Bike-Daten einer FTMS-Rolle sowie optionale Cycling-Power- und
Cycling-Speed-and-Cadence-Dienste (CSC). R1 stellt Geräteauswahl, Diagnose und einen Simulator bereit;
der Radmodus der Trainings-Engine ist noch nicht fertig. Die Verbindung ist beim Aufbau passiv: Es wird
kein Steuerbefehl gesendet. Ein echter Hardwaretest steht noch aus.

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
R1 bietet weder einen REST-Endpunkt noch einen CLI-Befehl zur Rollensteuerung an. Die Steuerung im
Radtraining einschließlich Rampen und Nutzergrenzen gehört zu R2.

Cycling Power (`0x1818`, Messung `0x2A63`) und CSC (`0x1816`, Messung `0x2A5B`) werden nur gelesen.
Leistung und Trittfrequenz können von der verbundenen Rolle oder einem als Gerät ausgewählten Sensor
kommen. Frequenzen werden aus aufeinanderfolgenden Umdrehungszählern berechnet; der erste Wert bildet
nur die Grundlage. Die HF bleibt beim vorhandenen [HF-Gurt](HF.md). Separate gleichzeitige Verbindungen
zu weiteren CP-/CSC-Geräten sind über die R1-Geräte-API noch nicht eingerichtet.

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
myrun-training --sim serve --port 8765
```

`status` verbindet kurz und zeigt eine Messung; `monitor` zeigt fortlaufend Messungen, ohne `--seconds`
bis Strg+C. Beide lesen nur und verwenden die angegebene Adresse statt der Web-Gerätemerkung. Im Simulator
ist `--address` optional. Mit laufendem `--sim serve` setzt `POST /api/sim/trainer/console` optional
`power_w` (0–3000), `cadence_rpm` (0–300) und `speed_kmh` (0–150), zum Beispiel
`{"power_w": 150, "cadence_rpm": 85, "speed_kmh": 25}`. Der Endpunkt existiert nur im Simulator.
