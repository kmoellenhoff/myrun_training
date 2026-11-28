# Auftrag Phase 4: Herzfrequenz (BLE-Brustgurt / Uhr mit HF-Broadcast)

Hardware des Nutzers: Raspberry Pi 5 (eingebauter Adapter), einfacher BLE-Brustgurt (Modell folgt).
Sicherheitsregeln aus CLAUDE.md gelten. Die HF ist **reine Anzeige/Aufzeichnung** – sie steuert nichts
am Laufband. Ein Ausfall des Gurts darf das Training nie stören.

## BLE-Koordination (wichtig für den Pi)
- BlueZ verträgt Scannen und Verbinden gleichzeitig schlecht. Neues Modul `ble/coordinator.py` mit einer
  gemeinsamen `asyncio.Lock` für **Scan- und Verbindungsaufbau-Operationen** (nicht für normale
  Lese-/Schreibvorgänge). `default_client_factory` des Laufbands und der HF-Monitor nutzen sie
  (minimale Änderung an `ble/treadmill.py`: optionaler Parameter, Standard = globale Instanz).
- Geräte nacheinander verbinden, `BLEDevice` aus dem Scan an `BleakClient` übergeben (kein zweiter Scan),
  Wiederverbindung über die gespeicherte Adresse.
- Kein HF-Scan, während ein Training aktiv ist (API → 409 mit Begründung), damit die Laufband-Verbindung
  nicht gestört wird.

## `ble/heartrate.py`
- Konstanten: Heart Rate Service 0x180D, Measurement 0x2A37.
- `parse_hr_measurement(data) -> HrSample(bpm, contact: bool|None, energy_kj|None, rr_ms: list[float])`:
  Flags Bit 0 (uint8/uint16), Bit 1–2 (Sensor-Kontakt unterstützt/erkannt), Bit 3 (Energy Expended
  uint16), Bit 4 (RR-Intervalle uint16 in 1/1024 s, mehrere). Robust gegen zu kurze Daten. bpm 0 oder
  > 250 → ungültig (None).
- `async scan_hr_devices(timeout=10) -> list[{name, address, rssi}]` (Geräte, die 0x180D anbieten).
- `HeartRateMonitor(address, name="", client_factory=None, clock=…, time_scale=1.0)`:
  `start()` (verbinden im Hintergrund, Abo 0x2A37, automatische Wiederverbindung mit Pause 5 s, nie
  aufgeben solange gestartet), `stop()`, `bpm` (None, wenn letzter gültiger Wert älter als 5 s),
  `connected`, `last_sample`, Ereignisse `hr_connected`, `hr_lost` an Listener. Fehler nur loggen.
- Simulator `ble/sim_hr.py`: `SimulatedHrDevice` (bleak-kompatibel wie `sim_device.py`), HF folgt
  einer Funktion des Tempos (z. B. 70 + 9 × km/h mit Trägheit), Fehlerinjektion (Abbruch,
  Wiederverbindung erlauben, Kontakt verloren). `--sim` startet HF-Simulator mit.

## Einbindung
- Nutzerprofil: `hr_sensor` (address, name) existiert bereits. Beim Laden eines Trainings startet der
  HF-Monitor für den Sensor des Nutzers (falls gesetzt), nach Ende/Abbruch weiterlaufen lassen ist ok
  (Anzeige), beim Nutzerwechsel umschalten.
- `TrainingEngine`: optionaler `hr_source` (Callable → bpm|None); Snapshot `hr: {bpm, connected, zone}`
  (Zone 1–5 aus `hr_max`, wenn gesetzt: <60, 60–70, 70–80, 80–90, ≥90 % von HFmax); Recorder `hr_bpm`;
  Runden: mittlere/max. HF; Summary: mittlere/max. HF. HF-Ausfall → nur Hinweis, keine Alarmreaktion.
- Web-API: `GET /api/hr/scan` (409 bei aktivem Training), `PUT /api/users/{id}/hr_sensor`
  `{address, name}` (koppeln = merken), `DELETE /api/users/{id}/hr_sensor`, `GET /api/hr` (Status),
  `POST /api/hr/connect` `{user}` / `POST /api/hr/disconnect`. HF im WebSocket-Snapshot.
- Oberfläche: Nutzer-Seite „HF-Gurt koppeln“ (Suchen → Liste → Auswählen → gespeichert; Entfernen);
  Live-Kachel HF mit Verbindungsstatus und Zone (Farbe); Historie-Diagramm mit HF-Linie.
- CLI: `hr scan`, `hr monitor --address ADR [--seconds N]` (gibt bpm je Sekunde aus).

## Stabilitätstest am Pi (Anforderung des Nutzers: „Prüfe, ob der Pi-Adapter zwei Verbindungen hält“)
- CLI `stability --minutes 60 [--hr-address ADR]`: verbindet Laufband (nur `prepare()`, **kein START**,
  Stufe 1 – Band bleibt stehen) und HF-Gurt, fragt alle 2 s `@STATUS#` ab, protokolliert HF, alle
  Verbindungsabbrüche/Wiederverbindungen beider Geräte, Status-Antwortzeiten (Mittel, 95-%-Wert,
  Maximum) und Lücken der HF-Werte > 5 s; Ausgabe CSV + Zusammenfassung (JSON + Text).
- docs/HF.md: Kopplung, Anzeige, Zonen, Stabilitätstest-Anleitung (WLAN aktiv lassen, Gurt tragen oder
  befeuchten, 60 min, Ergebnis an Claude/Codex geben), Bewertungsschema (0 Abbrüche gut; HF-Lücken;
  Status-95-%-Wert < 3 s), Empfehlung bei Problemen (USB-BT-5-Dongle, WLAN auf 5 GHz oder LAN).

## Tests
- Parser (uint8/uint16, Kontakt, Energy, mehrere RR, kaputte Daten), Monitor mit Simulator
  (Wiederverbindung, bpm verfällt nach 5 s), Koordinator (Scan wartet auf laufenden Verbindungsaufbau),
  Engine mit HF (Recorder, Runden, Summary, Zone), API (Scan 409 bei Training, Sensor koppeln/entfernen),
  `stability --sim --minutes` mit Zeitraffer.
