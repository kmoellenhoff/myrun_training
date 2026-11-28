# Auftrag Phase 6: Installation auf dem Pi, systemd, README, Doku für Dritte

Zielsystem: Raspberry Pi 5, Raspberry Pi OS Bookworm (64 bit), BlueZ, eingebauter Adapter.
Entscheidung: venv mit Python 3.12 über `uv` (Bookworm hat 3.11; `garminconnect`/`fit-file-faker` ≥ 3.12).

## 1. Sicherer Zustand beim Dienststart (Sicherheit, zuerst umsetzen)
- Startet der Dienst neu (Absturz, Watchdog, Stromausfall des Pi, Update), weiß der neue Prozess nicht,
  ob das Band noch läuft. Daher beim Start von `serve` im Hintergrund (blockiert den Webserver nicht):
  Laufband verbinden (Vorrang im Koordinator), FTMS-Init + Setup, `@STATUS#` lesen; läuft das Band
  (`QSRunning*` oder `MeasSpeed` > 0,2) → `stop()` und Alarm im UI „Dienst neu gestartet – Band lief und
  wurde gestoppt“. Gelingt die Verbindung nicht, weiter versuchen (wie bei Verbindungsverlust) und Alarm
  „Keine Verbindung zum Laufband nach Dienststart – Band physisch prüfen“. Abschaltbar nur per
  Konfiguration (`[treadmill] connect_on_start = true` Standard).
- Tests mit Simulator, der bereits im Zustand „läuft“ startet.

## 2. Paketierung
- Beispiel-Workouts als Paketdaten: Beispiele nach `src/myrun_training/examples/workouts/` (JSON + `zwo/`)
  verschieben, `default_examples_dir()` über `importlib.resources`; Repo-Ordner `workouts/` erhält nur
  eine README („gemeinsame Bibliothek liegt in `<data_dir>/workouts`, Beispiele im Paket“). Statische
  Web-Dateien und Beispiele müssen im Wheel landen.
- Test: Wheel bauen, in frische venv installieren (nicht editierbar), `myrun-training --sim status`,
  `--sim workouts list`, `serve --sim` liefert `/` und `/vendor/uplot/uPlot.iife.min.js`.

## 3. `install/install.sh` (Bash, idempotent, `set -euo pipefail`, mit `sudo` aufzurufen)
- Optionen: `--dry-run` (nur anzeigen), `--with-garmin` (Extra `garmin`), `--port N`, `--yes`.
- Schritte: Prüfungen (Bookworm, Architektur, root), `apt-get install -y bluez curl ca-certificates`,
  Systemnutzer `myrun` (ohne Login, Gruppe `bluetooth`), `uv` installieren (bevorzugt über eine
  Bootstrap-venv: `python3 -m venv /opt/myrun_training/bootstrap && …/pip install uv`, kein
  `curl | sh`), `uv python install 3.12`, venv `/opt/myrun_training/venv`, Paket aus dem Repo-Checkout
  installieren (`uv pip install '<repo>[garmin]'` bzw. ohne Extra), Konfiguration
  `/etc/myrun_training/config.toml` aus `install/config.example.toml` **nur wenn nicht vorhanden**
  (root:myrun 640; `data_dir = "/var/lib/myrun_training"`), Datenverzeichnis `/var/lib/myrun_training`
  (myrun:myrun 750, `secrets/` 700), systemd-Unit installieren, `daemon-reload`, `enable --now`,
  Bluetooth einschalten (`bluetoothctl power on`), Abschlussmeldung mit URL `http://<hostname>.local:<port>`
  und Sicherheitshinweisen (Phase-0-Sperre aktiv, Not-Stopp-Schlüssel, kein Zugriffsschutz → nur Heimnetz).
- `install/update.sh` (git pull im Checkout, Paket neu installieren, Dienst neu starten – nicht während
  eines Trainings: vorher `/api/training` prüfen und abbrechen, wenn aktiv), `install/uninstall.sh`
  (Dienst entfernen; Daten/Konfiguration nur mit `--purge`).
- `shellcheck` (falls verfügbar) und `bash -n`; `--dry-run` in einem Test ausführen.

## 4. `install/myrun-training.service`
- `User=myrun`, `Group=myrun`, `SupplementaryGroups=bluetooth`,
  `Environment=MYRUN_TRAINING_CONFIG=/etc/myrun_training/config.toml`,
  `ExecStart=/opt/myrun_training/venv/bin/myrun-training serve`, `Restart=on-failure`, `RestartSec=5`,
  `After=bluetooth.target network-online.target`, `Wants=bluetooth.target network-online.target`.
- Härtung: `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/myrun_training`,
  `ProtectHome=yes`, `PrivateTmp=yes`, `UMask=0077` (prüfen, dass D-Bus/BlueZ-Zugriff weiter geht).
- Watchdog: `Type=notify`, `WatchdogSec=30`; `serve` sendet `READY=1` und alle 10 s `WATCHDOG=1` über
  `$NOTIFY_SOCKET` (eigene kleine Funktion ohne Abhängigkeit, nur wenn die Variable gesetzt ist), aus
  einer Task der Ereignisschleife – hängt die Schleife, startet systemd den Dienst neu und Punkt 1 greift.
  Beim regulären Beenden (`SIGTERM`) greift der vorhandene Lifespan (STOP, Historie).

## 5. Doku für Dritte (deutsch)
- `README.md` neu: Zweck, Funktionsumfang, Screenshots (vorhandene aus `docs/img/`), Sicherheitshinweise
  (oben, deutlich), Schnellstart (Installation in 5 Schritten), Simulator ausprobieren ohne Laufband,
  Links auf die Doku, Status/Grenzen (Phase-0-Sperre, ungetestet am Gerät), Lizenz EUPL-1.2, Bezug zu
  myrun_diagnostics und qdomyos-zwift (Protokollwissen), keine Verbindung zu Technogym.
- `docs/INSTALLATION.md` (Pi vorbereiten, install.sh, Konfiguration, Update, Deinstallation, Dienst-
  Befehle `systemctl`/`journalctl`), `docs/BEDIENUNG.md` (erste Schritte: Nutzer, Gurt, Workout, Training,
  Historie, Garmin), `docs/SICHERHEIT.md` (alle Sicherheitsmechanismen an einer Stelle: Grenzen,
  Phase-0-Sperre und wie man sie nach Auswertung aufhebt, Verhalten bei Verbindungsverlust,
  Dienststart, STOP-Wettlauf, Not-Stopp-Schlüssel), `docs/FEHLERSUCHE.md` (Gerät nicht gefunden,
  andere App verbunden, QSHardwareFault, Fehlerspeicher, HF-Gurt, Garmin-Anmeldung, Logs).
- Alle relativen Links prüfen (kleines Skript/Test).
