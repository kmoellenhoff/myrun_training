# Installation auf dem Raspberry Pi (technische Kurzfassung)

Auftrag: [auftraege/PHASE6.md](auftraege/PHASE6.md). Diese Fassung wird später zur Anleitung für Dritte ausgebaut.
Zielsystem: Raspberry Pi 5, Raspberry Pi OS Bookworm (64 bit), BlueZ, eingebauter Bluetooth-Adapter.

> **Sicherheit:** Kein Zugriffsschutz – nur im vertrauenswürdigen Heimnetz betreiben. Solange der BLE-Abbruchtest
> (Phase 0) nicht ausgewertet ist, gilt `phase0_lock = true` (Tempo höchstens 3 km/h). Der Not-Stopp-Schlüssel
> bleibt die eigentliche Sicherung.

## Installation

```bash
git clone https://github.com/kmoellenhoff/myrun_training
cd myrun_training
sudo install/install.sh --dry-run            # zeigt alle Schritte, ändert nichts (auch ohne root)
sudo install/install.sh [--with-garmin] [--port N] [--yes]
```

`install.sh` ist idempotent und kennt keinen `curl | sh`-Schritt. Es führt aus:

1. Prüfungen (Bookworm, aarch64, root); bei abweichender Plattform Rückfrage (`--yes` überspringt sie).
2. `apt-get install -y bluez curl ca-certificates python3-venv`.
3. Systemnutzer `myrun` (ohne Login, Gruppe `bluetooth`).
4. `uv` aus einer Bootstrap-venv (`/opt/myrun_training/bootstrap`), `uv python install 3.12`
   (nach `/opt/myrun_training/python`), venv `/opt/myrun_training/venv` mit Python 3.12.
5. Paket aus dem Checkout installieren (nicht editierbar; mit `--with-garmin` inkl. Extra `garmin`).
6. `/etc/myrun_training/config.toml` aus `install/config.example.toml` **nur, wenn sie fehlt** (root:myrun 640,
   `data_dir = "/var/lib/myrun_training"`, `--port` wirkt nur hier); Daten `/var/lib/myrun_training`
   (myrun:myrun 750, `secrets/` 700).
7. systemd-Unit nach `/etc/systemd/system/`, `daemon-reload`, `enable --now`; Bluetooth einschalten
   (`bluetoothctl power on`).

Die Weboberfläche ist danach unter `http://<hostname>.local:<port>` erreichbar (Standard 8080).

## Dienst

```bash
systemctl status myrun-training            # Zustand
journalctl -u myrun-training -f            # Log
sudo systemctl restart myrun-training      # nie während eines Trainings
```

Die Unit ([../install/myrun-training.service](../install/myrun-training.service)) läuft als `myrun` mit `Type=notify`
und `WatchdogSec=30`: `serve` meldet `READY=1` und sendet alle 10 s `WATCHDOG=1` aus einer Task der
Ereignisschleife (`src/myrun_training/sdnotify.py`, nur wenn `$NOTIFY_SOCKET` gesetzt ist). Hängt die Schleife,
startet systemd den Dienst neu. Beim regulären Beenden (`SIGTERM`) sendet der Lifespan STOP und speichert das
Training. Härtung: `NoNewPrivileges`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/myrun_training`,
`ProtectHome`, `PrivateTmp`, `UMask=0077`.

### Sicherer Zustand beim Dienststart

Beim Start (Absturz, Watchdog, Stromausfall, Update) weiß der Dienst nicht, ob das Band noch läuft. Deshalb
verbindet `serve` im Hintergrund (blockiert den Webserver nicht; Vorrang im BLE-Koordinator), sendet FTMS-Init
und Setup, liest `@STATUS#` und sendet bei laufendem Band (`QSRunning*` oder Ist-Tempo > 0,2 km/h) STOP – nie
START. Alarme erscheinen im Snapshot (`alarms`) und damit in der Oberfläche:

| Alarm (`kind`) | Bedeutung |
|---|---|
| `restart_band_stopped` (Warnung) | „Dienst neu gestartet – Band lief und wurde gestoppt“ |
| `restart_stop_failed` (kritisch) | Band lief, STOP nicht bestätigt – Not-Stopp-Schlüssel ziehen |
| `no_connection_on_start` (kritisch) | keine Verbindung nach Dienststart; Versuche laufen alle 5 s weiter, der Alarm endet nach Erfolg |

Abschaltbar nur per Konfiguration: `[treadmill] connect_on_start = false` (Standard `true`).
Test ohne Laufband: `myrun-training serve --sim --sim-running` (simuliertes Band läuft beim Start).

## Update und Deinstallation

```bash
sudo install/update.sh [--dry-run]          # bricht ab, wenn laut /api/training ein Training aktiv ist
sudo install/uninstall.sh [--purge] [--yes] # ohne --purge bleiben Konfiguration und Daten erhalten
```

`update.sh`: `git pull --ff-only` im Checkout (als dessen Besitzer), Paket neu installieren (Extra `garmin` bleibt,
wenn schon vorhanden), Unit bei Änderung erneuern, Dienst neu starten.

## Paketdaten und Prüfung des Wheels

Beispiel-Workouts (`src/myrun_training/examples/workouts/`) und die Weboberfläche (`web/static/`) sind Paketdaten
und liegen im Wheel. Prüfung ohne Pi:

```bash
pip wheel . --no-deps -w /tmp/wheel && python3 -m venv /tmp/v && /tmp/v/bin/pip install /tmp/wheel/*.whl
/tmp/v/bin/myrun-training --sim status
/tmp/v/bin/myrun-training --sim workouts list
/tmp/v/bin/myrun-training serve --sim        # GET / und /vendor/uplot/uPlot.iife.min.js
```
