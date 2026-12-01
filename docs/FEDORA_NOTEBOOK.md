# Erster Test auf einem Fedora-Notebook

Diese Anleitung beschreibt, wie myrun_training auf einem Fedora-Notebook (Fedora 43 bis 45, mit Bluetooth)
ausprobiert wird, bevor der Raspberry Pi bereitsteht. Ziel bleibt der Pi ([INSTALLATION.md](INSTALLATION.md)); das
Notebook dient dem Kennenlernen und den ersten Tests am Laufband. Zurück zur [README](../README.md).

> **Sicherheit:** Es gelten die Regeln aus [SICHERHEIT.md](SICHERHEIT.md) unverändert. Die frühere Phase-0-Sperre
> (3 km/h) ist entfernt (Wunsch des Nutzers, 01.12.2026); bis zum BLE-Abbruchtest empfiehlt sich eine vorsichtige
> Nutzergrenze im Profil. Der
> Not-Stopp-Schlüssel bleibt die eigentliche Sicherung; ein Software-STOP ersetzt ihn nie. Es gibt keinen
> Zugriffsschutz in der Weboberfläche – nur im vertrauenswürdigen Heimnetz verwenden.

## Was auf dem Notebook geprüft werden kann

- Alles ohne Laufband (Tests, Simulator, Weboberfläche, Workouts): vollständig, genauso wie auf dem Pi.
- Das Verhalten des Laufbands bei Verbindungsabbruch (Phase-0-Abbruchtest): Die Ergebnisse gelten **unabhängig vom
  Rechner**, denn sie beschreiben das Laufband. Das Notebook darf dafür genutzt werden.
- **Nicht** übertragbar: der Stabilitätstest mit zwei gleichzeitigen Verbindungen (Laufband und Herzfrequenz-Gurt) und
  die Dauerhaftigkeit des Dienstes. Das gehört auf den Pi (gleiche Funkantenne für Bluetooth und WLAN, anderer
  Bluetooth-Chip, systemd-Dienst).

Getestet ist die Testsuite mit Python 3.13, 3.14 und 3.15. Fedora 45 hat `python3` = 3.15; Fedora 43/44 haben 3.14.
Die Anleitung nimmt `python3.14`, wo es das Paket gibt, sonst `python3`.

## Variante A: ohne Installation (Checkout mit eigener venv)

Kein Systemeingriff, nichts außerhalb des Ordners. Empfohlen für den ersten Versuch.

```bash
sudo dnf install -y git python3.14 bluez       # python3.14 entfällt, wenn python3 schon >= 3.12 ist
git clone https://github.com/kmoellenhoff/myrun_training
cd myrun_training
python3.14 -m venv .venv                       # oder: python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
python -m pytest -q                            # alle Tests müssen grün sein
```

Simulator starten (ohne Laufband, ohne Bluetooth):

```bash
myrun-training --sim serve --host 0.0.0.0      # nur lokal: --sim serve, dann http://localhost:8080
```

Im Browser des Notebooks `http://localhost:8080`, vom Handy `http://<notebook-ip>:8080` (die IP zeigt
`hostname -I`; Handy und Notebook im selben WLAN). Auf Fedora Workstation ist Port 8080 in der Firewall bereits
offen (die Zone `FedoraWorkstation` öffnet TCP 1025 bis 65535). Bei anderer Zone, z. B. `FedoraServer`, oder einem
Port bis 1024:

```bash
sudo firewall-cmd --permanent --add-port=8080/tcp && sudo firewall-cmd --reload
```

Ohne Konfigurationsdatei gelten die Standardwerte (globale Grenzen 20 km/h / 12 %); Daten liegen unter
`~/.local/share/myrun_training`. Mehr zur Bedienung: [BEDIENUNG.md](BEDIENUNG.md), Kommandozeile: [CLI.md](CLI.md).

## Variante B: mit Installationsskript, ohne Dienst

Wie auf dem Pi (Konfiguration unter `/etc/myrun_training`, Programm unter `/opt/myrun_training`), aber ohne
systemd-Dienst, damit nichts von selbst startet:

```bash
cd myrun_training
sudo install/install.sh --dry-run --no-service         # zeigt alle Schritte, ändert nichts
sudo install/install.sh --no-service [--with-garmin]
```

Das Skript erkennt Fedora, installiert `bluez`, `python3.14` und `uv` per `dnf`, legt die venv unter
`/opt/myrun_training/venv` an, öffnet bei Bedarf den Port in `firewalld` und setzt die SELinux-Kontexte. Start von
Hand (Ausführung als Systemnutzer `myrun`):

```bash
sudo -u myrun /opt/myrun_training/venv/bin/myrun-training --config /etc/myrun_training/config.toml --sim serve
sudo -u myrun /opt/myrun_training/venv/bin/myrun-training --config /etc/myrun_training/config.toml serve   # echtes Band
```

Beenden mit Strg+C. Rückgängig: `sudo install/uninstall.sh` (mit `--purge` auch Konfiguration und Daten).

## Sicherheitshinweise für das Notebook

Ein Notebook verhält sich anders als ein Pi: Es schläft, sperrt den Bildschirm und spart Funk-Energie. Bricht dabei
die Bluetooth-Verbindung ab, während das Band läuft, reagiert das Band nach seiner eigenen Logik (genau das soll der
Abbruchtest klären). Deshalb für jeden Test mit laufendem Band:

1. **Bereitschaft/Energiesparen ausschalten:** GNOME: Einstellungen → Energie → „Automatisch in Bereitschaft
   gehen“ aus (Netzbetrieb und Akku), Bildschirm-Abschaltung und **Bildschirmsperre** (Einstellungen → Datenschutz &
   Sicherheit → Bildschirmsperre) ausschalten bzw. auf „nie“ stellen.
2. **Besser zusätzlich als Wrapper**, der Bereitschaft, Leerlauf und Deckelschalter verhindert, solange der Befehl
   läuft (ausdrücklich empfohlen bei laufendem Band):

   ```bash
   systemd-inhibit --what=sleep:idle:handle-lid-switch --why="Laufbandtest" myrun-training serve
   ```

   Das gilt genauso für `myrun-training run …`, `train …` und das Abbruchtest-Skript.
3. **Deckel nicht schließen.** Notebook mit **Netzteil** betreiben (leerer Akku = Abbruch) und so nah am Band
   aufstellen, dass der Not-Stopp-Schlüssel und das Notebook gleichzeitig erreichbar sind; nichts auf das Band
   stellen, wo es herunterfallen könnte.
4. **WLAN- und Bluetooth-Energiesparen beachten:** Funk-Sparmodi können Verbindungen verzögern oder trennen.
   Bluetooth im GNOME-Panel nicht ausschalten; bei Aussetzern WLAN-Energiesparen prüfen
   (`iw dev wlan0 get power_save`, abschalten: `sudo iw dev wlan0 set power_save off`; der Gerätename kann
   abweichen). Ein VPN-Programm oder der Flugmodus (Funktastenkombination) darf nicht versehentlich Bluetooth sperren.
5. Der Not-Stopp-Schlüssel gilt wie immer; bis der Abbruchtest ausgewertet ist, eine vorsichtige Nutzergrenze setzen. Niemand steht beim Abbruchtest auf dem Band.

## Der erste echte Test am Laufband

Reihenfolge, jeweils erst weiter, wenn der Schritt sauber lief. In Variante B den Befehlen
`sudo -u myrun … --config /etc/myrun_training/config.toml` voranstellen bzw. ersetzen; in Variante A mit aktivierter
venv (`. .venv/bin/activate`).

1. **Vorbereiten:** Laufband einschalten (Zustand „bereit zum Start“, nichts auf dem Band). Alle anderen
   BLE-Verbindungen zum MyRun trennen (Handy, qdomyos-zwift, Garmin-App); das Band akzeptiert nur eine Verbindung.
   Bluetooth am Notebook einschalten (`bluetoothctl power on`, `rfkill list bluetooth`).
2. **Suchen:** `myrun-training scan` (10 Sekunden). Das MyRun erscheint mit einem Namen, der mit „MyRun“ beginnt;
   die Adresse (`AA:BB:CC:DD:EE:FF`) ist **nicht** ins Repository einzutragen, sondern höchstens in die lokale
   Konfiguration oder als Option.
3. **Nur verbinden, kein START:** `myrun-training status --address <ADRESSE>`. Zeigt Zustand, Firmware und
   Fehlerspeicher; das Band bleibt stehen.
4. **Kurzer Lauf mit leerem Band:** `systemd-inhibit --what=sleep:idle:handle-lid-switch myrun-training --address
   <ADRESSE> run --speed 2 --duration 30`. Not-Stopp-Schlüssel in Reichweite, niemand auf dem Band. Das Programm fragt
   vor dem Start nach und stoppt nach 30 Sekunden selbst.
5. **Phase-0-Abbruchtest** ([PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md)), **ohne Person auf dem Band**:
   `python tools/phase0_ble_abbruchtest.py --method client --address <ADRESSE>` (mit aktivierter venv). Die Methode
   `rfkill` braucht root und das Python der venv: `sudo .venv/bin/python tools/phase0_ble_abbruchtest.py --method rfkill …`.
   Den Test mit `systemd-inhibit` umschließen, damit das Notebook nicht selbst einen Abbruch auslöst.

Auswertung und Eintragen der Ergebnisse: [PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md) und
[STAND.md](STAND.md). Treten Probleme auf: [FEHLERSUCHE.md](FEHLERSUCHE.md) (u. a. SELinux und Firewall unter Fedora).
