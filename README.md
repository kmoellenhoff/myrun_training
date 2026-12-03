<img src="docs/img/app-icon-512.png" alt="App-Symbol: Insel mit Laufband" width="96" align="right">

# myrun_training

Trainingssteuerung für ein **Technogym MyRun** über einen Raspberry Pi. Der Pi verbindet sich per Bluetooth
Low Energy mit dem Laufband und stellt eine Weboberfläche bereit, die du am Handy, Tablet oder Laptop im
Heimnetz öffnest. Du wählst oder baust ein Intervall-Workout, startest es, und die Software regelt Tempo und
Steigung nach Plan, zeichnet das Training auf und kann es als FIT-Datei an Garmin Connect übergeben.

> ## Sicherheit – bitte zuerst lesen
>
> - **Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.** Er gehört an den Körper bzw. in Reichweite.
>   Ein Software-STOP ersetzt nie den physischen Stopp und kann scheitern (Funkabriss, Absturz).
> - **Keine pauschale Tempo-Sperre mehr:** Die frühere Phase-0-Sperre (höchstens 3 km/h) wurde auf Wunsch des
>   Nutzers entfernt (01.12.2026). Es gelten die globale Tempo-Grenze der Konfiguration und die Nutzergrenze
>   im Profil. Da der BLE-Abbruchtest (Phase 0) noch aussteht und nicht bekannt ist, was das Band bei einem
>   Verbindungsabbruch tut, empfiehlt sich bis dahin eine **vorsichtige Nutzergrenze** im Profil.
> - **Die Software wurde am echten Gerät noch nicht erprobt.** Alle Tests laufen mit einem Simulator. Der erste
>   Versuch sollte ohne Person auf dem Band und mit Hand am Not-Stopp-Schlüssel stattfinden.
> - **Kein Zugriffsschutz:** Wer die Adresse der Weboberfläche erreicht, kann das Band bedienen. Nur im
>   vertrauenswürdigen Heimnetz betreiben, nie ins Internet freigeben.
> - **Keine Verbindung zu Technogym oder Garmin.** Das MyRun wird über ein nicht offiziell dokumentiertes
>   Bluetooth-Protokoll gesteuert, Garmin Connect über eine inoffizielle Schnittstelle. Beides kann sich
>   ändern; du nutzt es auf eigene Verantwortung. Die Garantie des Geräts kann berührt sein.
>
> Alle Schutzmechanismen und ihre Grenzen: [docs/SICHERHEIT.md](docs/SICHERHEIT.md).

## Funktionsumfang

- **Weboberfläche** für iPhone, iPad und Laptop: geführter Startablauf (Nutzer → Sportart → Training → Gerät → Start), große Ziffern, dunkles Design, roter Knopf „STOP / Pause“ auf jeder Seite (Band hält an, Training geht in Pause).
- **Workouts:** Bibliothek mit Beispielen, Import von ZWO, FIT-Workouts und MyRun-JSON, ZWO-Export und
  Editor für Intervalle, Rampen und Steigung.
- **Trainingskalender:** Geplante Läufe aus Intervals.icu anzeigen und übernehmen, auch aus Pushing Limits.
  [Einrichtung](docs/BEDIENUNG.md#trainingskalender-mit-pushing-limits)
- **Tempo als Pace-Prozent:** Du hinterlegst deine Referenz-Paces (z. B. 10 km in 6:00 min/km); Workouts
  rechnen daraus für jede Person das Tempo aus.
- **Mehrere Nutzer** mit eigenen Paces, Grenzen und Historie.
- **Training:** Pause und Fortsetzen, Schritt überspringen, Tempo und Steigung von Hand nachregeln (Versatz bis zum Trainingsende, auch
  Änderungen an der Laufband-Konsole), ERG-Modus an/aus, Höhenmeter in FIT und Historie, Bildschirm bleibt
  während des Trainings an (auch über http), Alarme mit Warnton, Training läuft auf dem Pi weiter, auch wenn der Browser schließt.
- **Virtueller Kurs** (Option je Nutzer, Standard aus): Die FIT-Datei erhält GPS-Positionen auf der fiktiven Insel
  „Klaus Island“ (10 km, Mittelmeer vor Sardinien) und gilt als „Virtual Run“. [Beschreibung](docs/VIRTUELLER_KURS.md)
- **Herzfrequenz** über einen Bluetooth-Brustgurt (Anzeige, Zonen, Aufzeichnung).
- **Historie** mit Diagramm, Runden, CSV- und **FIT-Download**.
- **Garmin Connect:** optionaler Upload der Läufe (inoffizielle Schnittstelle, nur das Anmelde-Token wird
  gespeichert, nie das Passwort).
- **Strava (Nachbearbeitung):** optional bessert der Pi Name, Beschreibung und Sportart der per Garmin zu Strava
  synchronisierten Aktivität nach (kein eigener Upload, keine Fotos). [Einrichtung](docs/STRAVA.md)
- **Sicherheitsnetz:** Tempo- und Steigungsgrenzen serverseitig, nur belegte Befehle ans Gerät, Band wird bei
  Verbindungsverlust und beim Neustart des Dienstes nur beobachtet (Popup mit STOP; Entscheidung des Nutzers,
  siehe docs/SICHERHEIT.md).
- **Simulator:** alles lässt sich ohne Laufband ausprobieren.

## Screenshots

Aufgenommen mit dem Simulator und einem Testnutzer.

| Live auf dem iPhone | Live auf dem iPad (quer) |
|---|---|
| ![Live-Seite auf dem iPhone](docs/img/live_iphone.png) | ![Live-Seite auf dem iPad im Querformat](docs/img/live_ipad_quer.png) |

| Workout-Editor auf dem iPhone | Historie am Laptop |
|---|---|
| ![Editor auf dem iPhone](docs/img/editor_iphone.png) | ![Historie am Laptop](docs/img/historie_laptop.png) |

## Schnellstart: Installation auf dem Raspberry Pi

Voraussetzung: Raspberry Pi 4 Model B oder Pi 5 mit Raspberry Pi OS Bookworm/Trixie, **64 bit**, im Heimnetz, per SSH erreichbar.
Ausführlich: [docs/INSTALLATION.md](docs/INSTALLATION.md).

1. Per SSH anmelden und das System aktualisieren: `sudo apt update && sudo apt full-upgrade -y`
2. Repository holen: `git clone https://github.com/kmoellenhoff/myrun_training && cd myrun_training`
3. Trockenlauf ansehen (ändert nichts): `sudo install/install.sh --dry-run`
4. Installieren: `sudo install/install.sh` (optional `--with-garmin` für den Garmin-Upload, `--port N`)
5. Im Browser `http://<hostname>.local:8080` öffnen, dann [docs/BEDIENUNG.md](docs/BEDIENUNG.md) lesen.

Beim ersten Mal die BLE-Adresse des Laufbands in `/etc/myrun_training/config.toml` eintragen (oder leer lassen,
dann wird nach dem Namen „MyRun“ gesucht), siehe [docs/INSTALLATION.md](docs/INSTALLATION.md).

Das Skript erkennt das System selbst (Raspberry Pi OS/Debian oder Fedora). Zum ersten Test auf einem
Fedora-Notebook (mit oder ohne Installation, `install.sh --no-service`) siehe
[docs/FEDORA_NOTEBOOK.md](docs/FEDORA_NOTEBOOK.md).

## Demo ausprobieren

Die Demo läuft ausschließlich mit dem Simulator, ohne Laufband und ohne Bluetooth. Es gelten die
Standardgrenzen der Software; ein Laufband wird nie angesprochen.

### In GitHub Codespaces (im Browser, ohne Installation)

1. Im Repository auf GitHub **Code → Codespaces → Create codespace on main** wählen.
2. Warten, bis die Einrichtung fertig ist (die Installation läuft automatisch, danach startet die Demo im Terminal).
3. Der Browser-Tab „myrun Demo (Simulator)“ öffnet sich von selbst, sonst im Reiter **Ports** den Port 8080 öffnen.

Hinweise: Zwei Demo-Nutzer („Läufer A“, „Läuferin B“) werden automatisch angelegt. Die Port-Sichtbarkeit auf
**Private** lassen (Standard), die Oberfläche hat keinen Zugriffsschutz. Die kostenlosen Codespace-Stunden sind
begrenzt; nicht benötigte Codespaces bei GitHub stoppen oder löschen. Die Daten liegen im Codespace unter
`~/.myrun-demo`, nicht im Repository. Bei Bedarf startet `bash .devcontainer/start-demo.sh` die Demo neu.

### Lokal

Auf jedem Rechner mit Python ≥ 3.11 (Linux, macOS), ohne Bluetooth und ohne Laufband:

```bash
git clone https://github.com/kmoellenhoff/myrun_training && cd myrun_training
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
myrun-training --sim serve
```

Dann `http://localhost:8080` im Browser öffnen (anderer Port: `serve --port 8765`). Der Simulator verhält sich
wie ein MyRun (Anlauf, Beschleunigung, Fehler) und simuliert auch einen Herzfrequenz-Gurt. Mit `--time-scale 20`
läuft er im Zeitraffer. Für die Tests `pip install -e '.[dev]'` und `python -m pytest -q`. Weitere Beispiele:
[docs/CLI.md](docs/CLI.md).

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Pi vorbereiten, Installation, Konfiguration, Update, Deinstallation, Dienst |
| [docs/FEDORA_NOTEBOOK.md](docs/FEDORA_NOTEBOOK.md) | Erster Test auf einem Fedora-Notebook (Simulator, Installation ohne Dienst, Test am Laufband) |
| [docs/BEDIENUNG.md](docs/BEDIENUNG.md) | Erste Schritte in der Weboberfläche, Training, Historie, Garmin |
| [docs/SICHERHEIT.md](docs/SICHERHEIT.md) | Alle Sicherheitsmechanismen und ihre Grenzen |
| [docs/FEHLERSUCHE.md](docs/FEHLERSUCHE.md) | Typische Probleme und was dann zu tun ist |
| [docs/CLI.md](docs/CLI.md) | Kommandozeile, Konfigurationsschlüssel, Simulator, Rückgabewerte |
| [docs/WEB_UI.md](docs/WEB_UI.md) | Aufbau der Weboberfläche |
| [docs/WEB_API.md](docs/WEB_API.md) | REST- und WebSocket-Schnittstelle |
| [docs/ENGINE.md](docs/ENGINE.md) | Ablauf eines Trainings, Zustände, Historie-Dateien |
| [docs/ZWO.md](docs/ZWO.md) | ZWO-Import und -Export |
| [docs/VIRTUELLER_KURS.md](docs/VIRTUELLER_KURS.md) | Virtueller Kurs „Klaus Island“: Lage, Prüfung, FIT mit GPS, GPX-Export |
| [docs/HF.md](docs/HF.md) | Herzfrequenz-Gurt, Stabilitätstest |
| [docs/GARMIN.md](docs/GARMIN.md) | FIT-Export, Garmin-Upload, Umgang mit Zugangsdaten |
| [docs/STRAVA.md](docs/STRAVA.md) | Strava-Nachbearbeitung: API-App, Callback-Domain, Verbinden, was geändert wird |
| [docs/PHASE0_BLE_ABBRUCHTEST.md](docs/PHASE0_BLE_ABBRUCHTEST.md) | Abbruchtest: Was tut das Band bei Verbindungsverlust? |
| [docs/QZ_KANAELE.md](docs/QZ_KANAELE.md) | Weitere Kommunikationswege zum MyRun (nur Recherche) |
| [docs/PLAN.md](docs/PLAN.md) | Architektur, Entscheidungen, Phasen |
| [docs/STAND.md](docs/STAND.md) | Aktueller Projektstand und offene Punkte |

## Projektstand

Alle Programmteile sind umgesetzt und mit dem Simulator getestet. Am echten Laufband, mit einem echten
Garmin-Konto und auf einem frisch installierten Pi sind sie **noch nicht** erprobt; der BLE-Abbruchtest (Phase 0)
steht aus. Details, offene Punkte und Verlauf: [docs/STAND.md](docs/STAND.md).

## Herkunft des Protokollwissens

Das Wissen über die Bluetooth-Kommunikation mit dem MyRun stammt aus eigenen Messungen im Projekt
[myrun_diagnostics](https://github.com/kmoellenhoff/myrun_diagnostics) sowie aus Beobachtungen im Quellcode von
[qdomyos-zwift](https://github.com/cagnulein/qdomyos-zwift). Übernommen wurde ausschließlich
**Protokollwissen** (welche Befehle es gibt und wie das Gerät antwortet), **kein Code**. Dieses Projekt steht
in keiner Verbindung zu Technogym oder Garmin; die Marken gehören ihren Inhabern.

## Lizenz

[EUPL-1.2](LICENSE) (European Union Public Licence).
