# Aufträge Phase 3 bis 6 (Gerüst, vor Beginn jeweils verfeinern)

## Phase 3: Weboberfläche
- `src/myrun_training/web/app.py`: FastAPI + uvicorn (Abhängigkeiten in pyproject.toml). Ein Prozess:
  Laufband (`MyRunTreadmill`, echt oder Simulator laut Konfiguration), `TrainingEngine`, Stores.
  Startbefehl `myrun-training serve [--sim]`.
- REST (JSON, deutsche Fehlermeldungen): Nutzer CRUD; Workouts CRUD, ZWO-Import (Upload) und
  -Export (Download); Historie (Liste, Details, CSV/FIT-Download); Laufband: verbinden, Status,
  Fehlerspeicher; Training: laden, vorbereiten, start, pause, resume, skip, adjust, stop.
  Alle Befehle serverseitig geprüft (Engine/SafetyGuard), nie nur im UI.
- WebSocket `/ws`: beim Verbinden vollständiger Snapshot, danach ca. 1/s und bei Ereignissen.
  Browser darf jederzeit weg sein – Training läuft weiter.
- Statisches Frontend `web/static/` ohne Build (vanilla JS-Module, uPlot lokal in `vendor/` mit
  Lizenzdatei): Seiten Live, Bibliothek, Editor, Historie, Nutzer, Laufband/Diagnose.
  - Live: große Ziffern (Tempo, Pace, Steigung, Restzeit, Distanz, HF), aktuelles/nächstes
    Intervall, Profilgrafik mit Fortschritt, großer roter STOP-Knopf (immer sichtbar), Pause,
    Überspringen, Tempo ±, Steigung ±, Alarmbanner mit Warnton (Web Audio nach erster Berührung),
    Hinweis „Der Not-Stopp-Schlüssel ist die eigentliche Sicherung“, Anzeige Phase-0-Sperre.
  - Editor: Segmente (Dauer oder Distanz, Tempo als Pace-% oder km/h, Rampe, Steigung, Wiederholung),
    Vorschau mit Profil und geschätzter Dauer/Distanz für den gewählten Nutzer.
  - Mobil zuerst (iPhone/iPad Safari), dunkles Thema, Hoch- und Querformat.
- Zugriffsschutz: vorerst keiner (Entscheidung 28.11.2026), Hinweis in der Doku.
- Tests: FastAPI TestClient (REST, WebSocket mit Simulator), Playwright-Screenshots (iPhone, iPad,
  Laptop) in `docs/img/`.

## Phase 4: Herzfrequenz
- `ble/heartrate.py`: Heart Rate Service 0x180D, Measurement 0x2A37 (Flags: uint8/uint16, RR optional),
  Scan nach Geräten mit 0x180D, Kopplung im UI, Adresse pro Nutzer (`hr_sensor`) merken,
  automatische Wiederverbindung. Nacheinander verbinden (nicht gleichzeitig scannen und verbinden),
  `BLEDevice` statt Adresse übergeben.
- HF in Snapshot, Recorder, Historie, (Phase 5) FIT. Optional HF-Zonen aus `hr_max`.
- Simulator für HF. Anleitung für einen Stabilitätstest am Pi 5 (Laufband + Gurt, WLAN aktiv,
  ≥ 60 min) mit Protokoll von Verbindungsabbrüchen.

## Phase 5: FIT-Export, Fit File Faker, Garmin-Upload
- FIT schreiben mit `fit-tool`: file_id (type activity, manufacturer **development** (255), damit
  Fit File Faker die Datei umschreibt), device_info, event (timer start/stop), record je Sekunde
  (timestamp, speed/enhanced_speed, distance, heart_rate, Steigung als grade falls sinnvoll), lap je
  Intervall, session (sport running, sub_sport treadmill, Summen), activity.
- Validierung in Tests mit dem Decoder von `garmin-fit-sdk` und `fitdecode`.
- Fit File Faker (MIT, PyPI `fit-file-faker`, ≥ Python 3.12) als Bibliothek: `FitEditor` mit einem
  im Code erzeugten Profil je Nutzer (Gerät, Seriennummer aus dem Nutzerprofil). Achtung: FFF legt
  beim Import ein Konfigurationsverzeichnis an – über XDG-Variablen in ein eigenes Verzeichnis lenken.
- Upload mit `python-garminconnect` direkt: Anmeldung zweistufig im UI (`return_on_mfa=True`,
  `resume_login`), **nur Token speichern** (`garmin_tokens.json` in `<data_dir>/secrets/<nutzer>/`,
  Verzeichnis 700, Datei 600), Passwort nie speichern und nie loggen; UI zeigt „hinterlegt“.
  Automatischer Upload nach dem Training (pro Nutzer abschaltbar), Status und Fehler im UI,
  HTTP 409 (Duplikat) als Hinweis. FIT bleibt immer lokal erhalten.

## Phase 6: Installation und Doku
- `install/install.sh`: Pakete (bluez, python3-venv, uv), Nutzer/Gruppen (bluetooth), venv mit
  Python 3.12 über `uv`, Konfiguration nach `/etc/myrun_training/config.toml` (nur wenn nicht
  vorhanden), Datenverzeichnis, systemd-Dienst `install/myrun-training.service` (Restart=on-failure,
  ggf. WatchdogSec), Hinweise zu Firewall/Heimnetz.
- README mit Screenshots, Doku für Dritte (Installation, Bedienung, Sicherheit, Fehlersuche).
