# Installation auf dem Raspberry Pi (und Fedora-Notebook)

Diese Anleitung richtet myrun_training als Dienst auf einem Raspberry Pi ein. Das Installationsskript erkennt
das System selbst und unterstützt auch Fedora (zum Testen auf einem Notebook, siehe unten und
[FEDORA_NOTEBOOK.md](FEDORA_NOTEBOOK.md)). Zurück zur [README](../README.md);
nach der Installation geht es mit [BEDIENUNG.md](BEDIENUNG.md) weiter.

> **Sicherheit:** Es gibt keinen Zugriffsschutz – nur im vertrauenswürdigen Heimnetz betreiben. Die frühere
> Phase-0-Sperre (3 km/h) ist entfernt (Wunsch des Nutzers, 01.12.2026); bis zum BLE-Abbruchtest (Phase 0) empfiehlt
> sich eine vorsichtige Nutzergrenze im Profil. Der
> Not-Stopp-Schlüssel bleibt die eigentliche Sicherung. Alles dazu: [SICHERHEIT.md](SICHERHEIT.md).

## Unterstützte Systeme

`install/install.sh` liest `/etc/os-release` und wählt die passende Variante:

| System | Rolle | Pakete | Python |
|---|---|---|---|
| Raspberry Pi OS Bookworm/Trixie, 64 bit (auch Debian, Ubuntu) | **Ziel** (Raspberry Pi 4 Model B oder Pi 5) | `apt` | 3.13 über `uv` (nach `/opt/myrun_training/python`) |
| Fedora 43 bis 45 (x86_64) | Notebook zum Testen | `dnf` | System-Python 3.14 (`python3.14`), `uv` aus dem Fedora-Paket |

Die Python-Version lässt sich mit `--python X.Y` übersteuern (mindestens 3.12). Getestet ist die gesamte
Testsuite mit Python 3.13, 3.14 und 3.15. Auf Fedora 45 ist `python3` bereits 3.15; das Skript nimmt trotzdem
das parallel installierbare `python3.14`. Ist es nicht installierbar, fällt es mit Hinweis auf `/usr/bin/python3`
zurück (sofern mindestens 3.12). Andere Systeme: Das Skript bricht ab; `--os debian` oder `--os fedora` erzwingt
eine Variante auf eigene Gefahr (gedacht für Tests und Trockenläufe).

## 1. Voraussetzungen

- **Raspberry Pi 4 Model B oder Pi 5** mit eingebautem Bluetooth, Netzteil, SD-Karte ab 16 GB (besser USB-SSD).
  Hinweise zum **Pi 4**: Die 3D-Ansicht rechnet das anzeigende Gerät (Tablet/Laptop), nicht der Pi – ein Pi 4 reicht.
  Unbedingt das **64-bit-System** nehmen (fertige Python-Pakete). **Offizielles 3-A-Netzteil** (Unterspannung drosselt den Pi
  und führt zu Bluetooth-Abbrüchen). Bluetooth und 2,4-GHz-WLAN teilen sich einen Funkchip: besser **LAN-Kabel oder 5-GHz-WLAN**,
  notfalls USB-Bluetooth-Stick. 2 GB RAM genügen, 4 GB sind bequemer. Einfacher Kühlkörper. Einen Monitor direkt am Pi
  für die 3D-Ansicht nicht verwenden (zu schwach), stattdessen Tablet/Laptop.
- **Raspberry Pi OS Bookworm, 64 bit** (Lite genügt), mit dem Raspberry Pi Imager aufgespielt.
  Im Imager unter „Einstellungen“ gleich Hostname (z. B. `myrun`), Benutzer, WLAN und SSH eintragen.
- Der Pi steht in Funkreichweite des Laufbands (ein bis wenige Meter, nicht hinter Metall).
- Der Pi ist mit dem Heimnetz verbunden. Besser per LAN-Kabel; im WLAN am besten 5 GHz, weil Bluetooth und
  2,4-GHz-WLAN am Pi dieselbe Antenne nutzen (siehe [FEHLERSUCHE.md](FEHLERSUCHE.md)).

## 2. Pi vorbereiten

Per SSH anmelden (`ssh <benutzer>@myrun.local`) und das System aktualisieren:

```bash
sudo apt update
sudo apt full-upgrade -y
sudo reboot
```

Den Hostnamen prüfen oder ändern (er bestimmt die Adresse `http://<hostname>.local`):

```bash
hostname
sudo hostnamectl set-hostname myrun      # nur falls gewünscht
```

`git` ist bei Raspberry Pi OS Lite nicht immer dabei: `sudo apt install -y git`.

## 3. Repository klonen und installieren

```bash
git clone https://github.com/kmoellenhoff/myrun_training
cd myrun_training
sudo install/install.sh --dry-run            # zeigt alle Schritte, ändert nichts (auch ohne root)
sudo install/install.sh                      # eigentliche Installation
```

Der Checkout muss für `update.sh` später erhalten bleiben (Ordner nicht löschen oder verschieben).

### Optionen von `install.sh`

| Option | Wirkung |
|---|---|
| `--dry-run` | zeigt nur, was getan würde (Befehle mit `+`); ändert nichts, kein root nötig |
| `--with-garmin` | installiert zusätzlich das Extra `garmin` (Fit File Faker, garminconnect) für den Garmin-Upload; dafür wird ein C-Compiler gebraucht (`bitstruct` gibt es nur als Quellpaket), das Skript installiert ihn mit |
| `--no-service` | richtet **keinen** systemd-Dienst ein (Notebook zum Testen: Start von Hand) |
| `--no-web-update` | richtet das [Update aus der Weboberfläche](#web-update) **nicht** ein (und schaltet ein vorhandenes ab) |
| `--python X.Y` | Python-Version, mindestens 3.12 (Standard: 3.13 auf Debian/Pi OS, 3.14 auf Fedora) |
| `--os debian\|fedora` | Systemerkennung übersteuern (Tests, Trockenläufe) |
| `--port N` | Port der Weboberfläche, **nur für eine neue Konfiguration** (Standard 8080) |
| `--yes` | keine Rückfragen (auch nicht bei nicht getesteter Version/Plattform) |
| `-h`, `--help` | Hilfe |

Das Skript ist idempotent: Mehrfaches Ausführen ist unbedenklich, eine vorhandene Konfiguration bleibt
unverändert. Es führt kein `curl | sh` aus.

### Was das Skript tut

1. **Prüfungen:** Systemerkennung (Familie, Version, Architektur werden ausgegeben), root. Bei nicht getesteter
   Version fragt es nach (außer mit `--yes`); bei nicht unterstütztem System bricht es ab.
2. **Systempakete:** Debian/Pi OS: `bluez`, `curl`, `ca-certificates`, `python3-venv` über `apt-get`
   (mit `--with-garmin` zusätzlich `gcc`, `libc6-dev`). Fedora: `bluez`, `python3.14`, `uv` über `dnf`
   (mit `--with-garmin` zusätzlich `gcc`, `python3.14-devel`, `redhat-rpm-config`).
3. **Systemnutzer `myrun`** ohne Login. Er kommt in die Gruppe `bluetooth`, **wenn es sie gibt**. Fedora legt
   sie nicht an; BlueZ erlaubt den Zugriff über den System-D-Bus dort (und unter Debian) auch ohne Gruppe.
4. **Python-Umgebung:** Debian/Pi OS: Bootstrap-venv (`/opt/myrun_training/bootstrap`) mit `uv`, damit
   Python 3.13 nach `/opt/myrun_training/python` laden und die Laufzeit-venv `/opt/myrun_training/venv` anlegen.
   Fedora: kein Bootstrap nötig; `uv venv --python /usr/bin/python3.14 /opt/myrun_training/venv` mit dem
   System-Python (keine Downloads).
5. **Paket:** wird aus dem Checkout nicht editierbar in die venv installiert (mit `--with-garmin` inklusive
   Extra).
6. **Konfiguration und Daten:** `/etc/myrun_training/config.toml` aus `install/config.example.toml`, **nur wenn
   sie fehlt** (Besitzer root, Gruppe myrun, Rechte 640; `data_dir = "/var/lib/myrun_training"`). Datenverzeichnis
   `/var/lib/myrun_training` (myrun:myrun, 750) mit `secrets/` (700).
7. **Bluetooth:** `systemctl enable --now bluetooth`, `rfkill unblock bluetooth`, `bluetoothctl power on`.
8. **Firewall und SELinux:** Läuft `firewalld` und ist der Port der Weboberfläche nicht offen, wird er
   geöffnet (`firewall-cmd --permanent --add-port=<port>/tcp`, `--reload`) und in
   `/var/lib/myrun_training/firewall-ports` vermerkt, damit `uninstall.sh` nur diesen Port wieder schließt. Ist
   SELinux aktiv, setzt `restorecon -R` die Kontexte von `/opt/myrun_training`, `/var/lib/myrun_training` und
   `/etc/myrun_training`.
9. **Dienst** (entfällt mit `--no-service`): Unit nach `/etc/systemd/system/myrun-training.service`
   (ohne Gruppe `bluetooth` wird die Zeile `SupplementaryGroups=bluetooth` weggelassen, sonst startet der Dienst
   nicht; die Datei im Repo bleibt Vorlage), `daemon-reload`, `enable --now`. Dazu kommen die beiden Units für das
   [Web-Update](#web-update) (`myrun-update.path`, `myrun-update.service`) und die Markierungsdatei
   `/etc/myrun_training/web-update-enabled` (entfällt mit `--no-web-update`).

Am Ende nennt das Skript die Adresse, z. B. `http://myrun.local:8080`. Läuft der Dienst bei einem erneuten
Aufruf schon, startet `install.sh` ihn nicht neu (das macht `update.sh`, das ein laufendes Training prüft).

### Fedora

Auf Fedora (Notebook zum Testen) genügt:

```bash
sudo dnf install -y git
git clone https://github.com/kmoellenhoff/myrun_training && cd myrun_training
sudo install/install.sh --dry-run --no-service        # zeigt alle Schritte
sudo install/install.sh --no-service                  # ohne Dienst, Start von Hand
```

Mit `--no-service` startet nichts von selbst; das Skript nennt am Ende den Startbefehl
(`sudo -u myrun /opt/myrun_training/venv/bin/myrun-training --config /etc/myrun_training/config.toml serve`,
bzw. `… --config … --sim serve` für den Simulator). Ohne `--no-service` läuft myrun_training wie auf dem Pi als
Dienst. Den kompletten Ablauf für den ersten Test (auch ohne Installation) beschreibt
[FEDORA_NOTEBOOK.md](FEDORA_NOTEBOOK.md).

**Firewall:** Die Zone `FedoraWorkstation` öffnet TCP 1025 bis 65535 schon; der Standardport 8080 ist dort offen.
Bei einem Port bis 1024 oder einer anderen Zone (z. B. `FedoraServer`) öffnet das Skript den Port selbst.
Prüfen: `sudo firewall-cmd --list-all`.
**SELinux** bleibt aktiv; das Skript ruft `restorecon` auf. Kein Python aus dem Home-Verzeichnis verwenden (die
venv liegt bewusst unter `/opt`). Bei Verdacht auf SELinux-Sperren: [FEHLERSUCHE.md](FEHLERSUCHE.md).

## 4. Konfiguration

Datei: `/etc/myrun_training/config.toml` (Vorlage mit allen Schlüsseln: [install/config.example.toml](../install/config.example.toml)).
Ändern mit `sudo nano /etc/myrun_training/config.toml`, danach `sudo systemctl restart myrun-training`
(**nie während eines Trainings**). Ungültige Werte verhindern den Dienststart (Meldung im Log), unbekannte
Schlüssel erzeugen nur eine Warnung.

Die Datei gehört nur auf den Pi, **nie in ein Repository** (sie enthält die Adresse deines Geräts).

### `[treadmill]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `address` | `""` | BLE-Adresse des Laufbands. Leer = Suche nach dem Namensteil `name`. Mit Adresse verbindet der Dienst schneller und eindeutiger. Eine hier gesetzte Adresse hat immer Vorrang; dann wird nichts gemerkt (siehe [Adresse merken](#adresse-merken)). |
| `name` | `"MyRun"` | Namensteil für die Suche (Groß-/Kleinschreibung egal). |
| `byte_delay` | `0.04` | Pause in Sekunden zwischen den Einzelbytes des Textkanals (laut Protokoll ca. 0,04). Nur ändern, wenn du weißt, was du tust. |
| `status_interval_s` | `2.0` | Abstand der `@STATUS#`-Abfrage in Sekunden (0,5 bis 60). Bestimmt auch den Watchdog für veralteten Status. |
| `connect_timeout_s` | `20` | Zeitlimit für den ersten Verbindungsaufbau. |
| `reconnect_timeout_s` | `30` | Wie lange nach einem Verbindungsverlust wiederverbunden wird, bevor ein Alarm erscheint. Danach wird weiter versucht. |
| `connect_on_start` | `false` | **Standard (Entscheidung des Nutzers, 03.12.2026):** Das Band wird nur beim Druck auf „Start“ eines Trainings verbunden und ca. `idle_disconnect_s` nach Trainingsende getrennt; der Dienst verbindet nie von selbst, auch nicht nach einem Absturz oder Watchdog-Neustart. `true` = altes Verhalten: beim Dienststart verbinden, Zustand lesen (siehe unten), immer verbunden bleiben. |
| `prestart_disconnect_s` | `300` | Wartezeit (30 bis 1800 s), nach der ohne Trainingsstart wieder getrennt wird, wenn im Schritt „Gerät“ (`POST /api/training/connect`) oder unter **Einstellungen → Geräte** (Weiterleitung von `#/laufband`) verbunden wurde (nur bei `connect_on_start = false`). Getrennt wird ohne STOP nur, wenn keine Engine aktiv ist und das Band steht; sonst Prüfung nach derselben Zeit erneut. |
| `idle_disconnect_s` | `30` | Wartezeit (5 bis 600 s) nach Trainingsende bis zum Trennen (nur bei `connect_on_start = false`). Getrennt wird nur, wenn kein neues Training geladen/gestartet wurde und das Band steht (kein STOP beim Trennen); läuft es noch, bleibt die Verbindung und wird später erneut geprüft. |
| `pause_disconnect_s` | `600` | **Lange Pause trennt (Entscheidung des Nutzers, 06.12.2026; Laufband und Rolle).** Nach so vielen Sekunden Pause (60 bis 3600, `0` = aus) wird die Verbindung ohne STOP getrennt, damit ein vergessenes Training (STOP gedrückt, Browser zu) das Gerät nicht stundenlang blockiert. Beim Laufband nur mit `connect_on_start = false`, und nur wenn das Band nachweislich steht (sonst Prüfung nach derselben Zeit erneut). Das ist **kein Verbindungsverlust** (kein Alarm, keine Wiederverbindung); „Fortsetzen“ verbindet neu. |
| `pause_auto_finish_s` | `1800` | **Sehr lange Pause beendet.** Nach so vielen Sekunden Pause (300 bis 14400, `0` = aus; wirkt immer, auch mit `connect_on_start = true`) wird das Training wie „Training beenden“ beendet und gespeichert (Grund „automatisch nach langer Pause beendet“). Läuft das Band (z. B. an der Konsole), wird nicht beendet und später erneut geprüft. Muss größer als `pause_disconnect_s` sein, wenn beide aktiv sind. |
| `on_reconnect` | `"resume_if_short"` | Verhalten nach Verbindungsverlust: `resume_if_short` (kurze Trennung: Training läuft weiter, länger: nur beobachten), `listen_only` (immer nur beobachten), `stop` (altes Verhalten, STOP). Steht das Band, wird immer pausiert. Details: [SICHERHEIT.md](SICHERHEIT.md). |
| `resume_window_s` | `10` | Bis zu dieser Trennungsdauer (1 bis 30 s) läuft das Training bei `resume_if_short` weiter. |
| `on_service_start_running` | `"observe"` | Band läuft beim Dienststart (oder Zustand unlesbar): `observe` (nur beobachten, Alarm und Popup mit STOP) oder `stop` (altes Verhalten). |
| `on_status_stale` | `"observe"` | Band antwortet im Training nicht mehr auf Statusabfragen: `observe` (nur beobachten, Popup mit STOP) oder `stop` (Watchdog-STOP, altes Verhalten). |
| `status_stale_s` | `15.0` | Sekunden ohne gültigen Status bis `status_stale` (6 bis 60); mindestens 3 × `status_interval_s`. Entscheidung des Nutzers 05.12.2026. |
| `stale_auto_resume_s` | `15.0` | Kommt der Status höchstens so viele Sekunden (0 bis 60) nach dem Wechsel in „nur beobachten“ zurück, übernimmt die Engine die Steuerung automatisch (wie „Steuerung übernehmen“, alle Prüfungen bleiben). `0` = aus. |

### `[limits]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `max_speed_kmh` | `20.0` | globale Obergrenze Tempo (höchstens 25) |
| `max_incline_pct` | `12.0` | globale Obergrenze Steigung (höchstens 15) |
| `min_speed_kmh` | `0.8` | kleinstes gesendetes Tempo (Anlauf des Geräts ca. 0,8 km/h); zum Anhalten dient STOP |
| `min_incline_pct` | `0.0` | kleinste Steigung |

Die wirksame Grenze ist das Minimum aus globaler Grenze und Nutzergrenze (am Profil). Die frühere Phase-0-Sperre
gibt es nicht mehr; ältere Konfigurationsdateien mit `phase0_lock` / `phase0_max_speed_kmh` werden weiter geladen,
die Schlüssel ignoriert (einmal Hinweis im Log).

### `[paths]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `data_dir` | `~/.local/share/myrun_training` | Datenverzeichnis (Nutzer, Workouts, Historie, Garmin-Token). Das Installationsskript setzt `/var/lib/myrun_training`. |
| `workouts_dir` | `""` | Workout-Bibliothek; leer = `<data_dir>/workouts` |

Beim ersten Start werden Beispiel-Workouts in eine leere Bibliothek kopiert.

### `[web]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `host` | `"0.0.0.0"` | Adresse, auf der der Server lauscht (`0.0.0.0` = alle Netzwerkschnittstellen) |
| `port` | `8080` | Port der Weboberfläche |
| `allowed_origins` | `[]` | Zusätzlich erlaubte Herkünfte für schreibende Browser-Anfragen, exakt `"https://host[:port]"` (höchstens 10, keine Platzhalter). Nur nötig hinter einem Reverse-Proxy oder in GitHub Codespaces; auch per `serve --allow-origin URL` |

### `[fit]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `base_altitude_m` | `100` | Startwert der aus Steigung × Strecke berechneten Höhe in der FIT-Datei (0 bis 5000 m) |
| `sub_sport` | `"treadmill"` | Sportart in der FIT-Datei: `"treadmill"`, `"indoor_running"` oder `"virtual_activity"` (siehe [GARMIN.md](GARMIN.md)) |

### `[strava]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `client_id`, `client_secret` | leer | Optional: Zugangsdaten der Strava-API-App (sonst Eingabe in der Oberfläche, die Vorrang hat). Nur in einer Datei außerhalb des Repos, siehe [STRAVA.md](STRAVA.md) |

### `[simulator]`

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `time_scale` | `1.0` | Zeitraffer des Simulators (nur mit `--sim`, am echten Gerät ohne Wirkung) |

### BLE-Adresse des Laufbands finden

Das Laufband einschalten (Zustand „bereit zum Start“), alle anderen Apps (Handy, qdomyos-zwift, Garmin) vom
Band trennen und den Dienst kurz anhalten, damit er nicht selbst verbunden ist:

```bash
sudo systemctl stop myrun-training
sudo /opt/myrun_training/venv/bin/myrun-training scan
sudo systemctl start myrun-training
```

`scan` sucht 10 Sekunden und listet Name, Adresse und Signalstärke (RSSI). Das MyRun erscheint mit einem Namen,
der mit „MyRun“ beginnt. Die Adresse (Format `AA:BB:CC:DD:EE:FF`) trägst du unter `[treadmill] address` ein.
Mit `sudo` aufrufen, weil die Konfigurationsdatei nur für root und den Dienstnutzer lesbar ist.

Danach in der Weboberfläche unter **Einstellungen → Geräte → Verbinden** prüfen, dass die Verbindung klappt. Der erste Test
am Gerät ist ein reiner Statusabruf ohne START: `sudo /opt/myrun_training/venv/bin/myrun-training status`
(Dienst vorher anhalten).

### Adresse merken

Du musst die Adresse nicht eintragen: Lässt du `[treadmill] address` leer, sucht der Dienst das Band per Namen
(`name`) und **merkt sich die gefundene Adresse** in `<data_dir>/treadmill.json` (Standard
`/var/lib/myrun_training/treadmill.json`, Rechte 600; der Dienst darf `/etc` nicht schreiben, deshalb nicht in
`config.toml`). Die Datei enthält die Adresse deines Geräts und gehört nie in ein Repository.

Reihenfolge beim Verbinden: **Adresse aus `config.toml`** (Vorrang, es wird nichts gemerkt) → **gemerkte Adresse**
(Suche höchstens 8 s bzw. die Hälfte von `connect_timeout_s`) → **Suche nach dem Namen** (restliche Zeit; die
Gesamtdauer bleibt etwa `connect_timeout_s`). Wird das Band per Namen unter einer anderen Adresse gefunden, wird
die gemerkte Adresse aktualisiert. Eine unlesbare Datei wird mit Warnung im Log ignoriert. Der Simulator merkt
nichts. Das Verhalten bei Verbindungsverlust im Training ist davon nicht betroffen.

Anzeigen und löschen: Weboberfläche **Einstellungen → Geräte → Vergessen** (nur ohne aktives Training) oder
`myrun-training treadmill info` / `treadmill forget`. Bei einem neuen Band (oder wenn die Suche hängt) einmal
„Vergessen“, dann wird neu gesucht und die neue Adresse gemerkt.

### Vorsichtig beginnen (Empfehlung bis zum Abbruchtest)

Es gibt keine pauschale Tempo-Sperre mehr (entfernt auf Wunsch des Nutzers, 01.12.2026). Solange der Abbruchtest am
Gerät noch nicht durchgeführt und ausgewertet ist ([PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md)), ist nicht
bekannt, was das Band bei einem Verbindungsabbruch tut. Empfehlung: im Nutzerprofil eine vorsichtige Nutzergrenze
setzen (Weboberfläche, **Einstellungen → Nutzer**) oder `max_speed_kmh` in `[limits]` niedrig wählen und schrittweise erhöhen:

```bash
sudo nano /etc/myrun_training/config.toml     # unter [limits]: max_speed_kmh = 8.0
sudo systemctl restart myrun-training         # nie während eines Trainings
```

Die Grenzen werden serverseitig erzwungen. Die wirksame Tempo-Grenze zeigt die Weboberfläche im Seitenkopf.

## 5. Dienst bedienen

```bash
systemctl status myrun-training            # Zustand
journalctl -u myrun-training -f            # Log live (Strg+C beendet die Anzeige)
journalctl -u myrun-training --since "1 hour ago"
sudo systemctl restart myrun-training      # nie während eines Trainings
sudo systemctl stop myrun-training         # beendet den Dienst (sendet STOP, speichert das Training)
sudo systemctl start myrun-training
sudo systemctl disable myrun-training      # nicht mehr beim Booten starten
```

Die Unit ([install/myrun-training.service](../install/myrun-training.service)) läuft als Nutzer `myrun` mit
Härtung (`NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, `UMask=0077`; schreiben darf
sie nur nach `/var/lib/myrun_training`). Sie ist `Type=notify` mit `WatchdogSec=30`: Hängt der Dienst, startet
systemd ihn neu. Beim Start beobachtet der Dienst ein womöglich noch laufendes Band und zeigt dazu einen Alarm
mit STOP-Knopf (Einzelheiten und Alarmarten: [SICHERHEIT.md](SICHERHEIT.md)).

### Verbindung nur beim Training (Standard)

Mit dem Standard `connect_on_start = false` verbindet der Dienst das Laufband **nicht** beim Dienststart und nicht beim
Laden eines Trainings, sondern im Schritt „Gerät“ vor dem Start (`POST /api/training/connect`; startet danach nichts, wird nach
`prestart_disconnect_s` getrennt) bzw. als Rückfall beim Druck auf „Start“ (`POST /api/training/start`): unter der Lebenszyklus-Sperre
verbinden (Zeitlimit `connect_timeout_s`), FTMS-Init/Setup und Status lesen (wie früher beim Laden), dann START.
Schlägt das fehl, gibt es 503 mit verständlicher Meldung, das Training bleibt „bereit“, die Verbindung wird getrennt und
es wurde nichts gestartet. Nach Trainingsende (fertig, abgebrochen, beendet) trennt der Dienst nach `idle_disconnect_s`.
Ohne Training ist „nicht verbunden“ der Normalzustand (neutrale Anzeige „Laufband: verbindet beim Start“, kein Alarm).
Ein von Hand unter **Einstellungen → Geräte** hergestelltes Verbinden wird ohne Training nach `prestart_disconnect_s` getrennt; bricht
es ohne Training ab, wird nicht automatisch wiederverbunden. Ein gedrückter STOP verbindet bei Bedarf (bewusste
Nutzeraktion). **Lange Pause (06.12.2026):** Geht ein Training in die Pause (z. B. STOP-Knopf) und wird nicht beendet, trennt der Dienst
nach `pause_disconnect_s` (600 s) ohne STOP und nur bei stehendem Band; die Oberfläche zeigt ruhig „Laufband getrennt (lange Pause).
„Fortsetzen“ verbindet neu.“ (vorher „trennt in X min“). **Fortsetzen** verbindet dann zuerst (wie beim Start: Init, Status), danach
läuft das normale Fortsetzen; scheitert das Verbinden, bleibt das Training pausiert. STOP verbindet bei Bedarf wie immer. Nach
`pause_auto_finish_s` (1800 s) wird das Training automatisch beendet und gespeichert (ohne dafür zu verbinden); danach greift das
normale Trennen nach Trainingsende. Die Zeiten zählen ab Beginn der Pause; jeder Wechsel heraus (Fortsetzen) setzt sie zurück.
**Folge:** Nach einem Absturz mitten im Training verbindet sich der Dienst nicht von selbst; das Band über
die Konsole bzw. den Not-Stopp-Schlüssel anhalten oder die STOP-Leiste der App drücken ([SICHERHEIT.md](SICHERHEIT.md)).

### Sicherer Zustand beim Dienststart (`connect_on_start = true`)

Nur mit `connect_on_start = true` (altes Verhalten): Nach einem Absturz, Watchdog-Neustart, Stromausfall oder Update weiß der neue Prozess nicht, ob das Band noch
läuft. Deshalb verbindet der Dienst im Hintergrund (der Webserver wartet nicht darauf), liest den Status und
sendet nie START. Läuft das Band, wird es nach Entscheidung des Nutzers (29.11.2026) **nicht automatisch
gestoppt**, sondern nur beobachtet (`on_service_start_running = "observe"`, Standard). Das Ergebnis erscheint als
Alarm in der Oberfläche; das Popup bietet „Band stoppen (STOP)“ und „Weiter beobachten“:

| Alarm (`kind`) | Bedeutung |
|---|---|
| `service_observe` (kritisch) | „Dienst neu gestartet – das Band läuft (Ist X km/h) und wird nur beobachtet. Bedienung über die Konsole des Laufbands.“ Endet, sobald das Band steht; ein Training laden geht erst dann (409). Auch „Zustand des Bandes unbekannt – Band physisch prüfen“, wenn der Status nach der Verbindung nicht lesbar ist (kein vorsorglicher STOP mehr) |
| `restart_band_stopped` (Warnung), `restart_stop_failed` (kritisch) | nur mit `on_service_start_running = "stop"` (altes Verhalten): Band wurde gestoppt bzw. STOP nicht bestätigt – **Not-Stopp-Schlüssel ziehen** |
| `no_connection_on_start` (kritisch) | keine Verbindung nach Dienststart; Versuche laufen alle 5 s weiter, der Alarm endet nach Erfolg. Band physisch prüfen |

Der systemd-Watchdog bleibt: Hängt die Ereignisschleife, startet systemd den Dienst neu, danach gilt der neue
Dienststart. Test ohne Laufband: `myrun-training serve --sim --sim-running` (das simulierte Band läuft beim Start; mit
`connect_on_start = true` wird es beobachtet, sonst erst beim Start oder durch STOP verbunden).

## 6. Update

```bash
cd ~/myrun_training
sudo install/update.sh [--dry-run] [--with-garmin]
```

Das Skript erkennt das System wie `install.sh`. Wurde ohne Dienst installiert (`--no-service`), aktualisiert es nur
den Quellcode und das Paket; ein laufendes Programm ist dann von Hand neu zu starten.

`update.sh` bricht ab, wenn laut `/api/training` ein Training aktiv ist. Sonst holt es per `git pull --ff-only`
den neuen Stand (mit den Rechten des Checkout-Besitzers), installiert das Paket neu (das Extra `garmin` bleibt,
wenn es schon installiert ist), erneuert bei Änderung die systemd-Unit und startet den Dienst neu. Dabei wird ein
noch laufendes Band gestoppt. Konfiguration und Daten bleiben unverändert; neue Konfigurationsschlüssel stehen in
`install/config.example.toml` und haben Standardwerte. Das Update geht auch aus der Weboberfläche: siehe
[Web-Update](#web-update).

### Web-Update

In der Weboberfläche (**Einstellungen → Geräte**, Bereich **Software-Update**) lässt sich der Stand prüfen und die Software
aktualisieren, ohne SSH. Der Webdienst bekommt dafür **keine zusätzlichen Rechte** und keine sudoers-Regel:

1. Der Dienst (Nutzer `myrun`, `ProtectSystem=strict`) legt nur die Datei `/var/lib/myrun_training/update-request`
   an, Inhalt `check` oder `update`. Er ruft nichts auf; es gibt keine Parameter und keine URL aus dem Web.
2. `myrun-update.path` (systemd) beobachtet diese Datei und startet `myrun-update.service` (**root**, `Type=oneshot`),
   das `install/web-update.sh` aus dem Checkout ausführt. Das Skript liest die Anforderung, löscht sie sofort und
   akzeptiert nur die Wörter `check` und `update`. Eine gleichzeitige zweite Ausführung wird per `flock`
   (`/run/myrun-update.lock`, auch gegen ein von Hand gestartetes `update.sh`) ausgesperrt.
3. **Prüfen (`check`):** `git fetch origin` im Checkout (mit den Rechten des Checkout-Besitzers), danach Stand,
   Abstand zum Upstream und die Titel der neuen Commits (höchstens 20). Am Programm ändert sich nichts. Auch während
   eines Trainings erlaubt.
4. **Aktualisieren (`update`):** wie `update.sh`, aber strenger: nur bei **keinem aktiven Training** (Prüfung gegen
   `/api/training`, vor dem Neustart noch einmal), nur als **Fast-Forward** des Upstream (muss auf `origin` liegen);
   lokale Änderungen oder ein abweichender Stand brechen mit einer Meldung ab. Danach wird das Paket neu installiert
   (das Extra `garmin` bleibt), geänderte systemd-Units werden erneuert und der Dienst neu gestartet. Ein noch laufendes Band
   wird dabei gestoppt (Alarm in der Oberfläche), wie bei jedem Neustart.
5. **Zurückrollen:** Ist der Dienst nach dem Neustart nicht innerhalb von 60 s gesund (`systemctl is-active` **und**
   Antwort von `GET /api/info` auf dem lokalen Port) oder scheitert die Installation, setzt das Skript den Checkout mit
   `git reset --hard <alter Commit>` zurück (nur in diesem Checkout), installiert den alten Stand neu und startet den
   Dienst erneut. Der Status lautet dann „zurückgerollt“ mit Log-Auszug. Schlägt auch das fehl (`rollback_failed`),
   ist Eingreifen nötig: `journalctl -u myrun-update -u myrun-training`.
6. **Status:** `/var/lib/myrun_training/update-status.json` (Rechte 644, vom Skript atomar geschrieben): Aktion, Phase,
   Ergebnis (`ok`, `up_to_date`, `updates_available`, `rolled_back`, `rollback_failed`, `aborted`, `error`), Commits
   vorher/nachher, neue Commits, Zeiten und die letzten 50 Logzeilen. Zugangsdaten in URLs werden im Log maskiert
   (`https://***@host`). Die Oberfläche zeigt das an und verbindet sich nach dem Neustart selbst wieder.

**Einrichten:** `sudo install/install.sh` einmal erneut ausführen (ändert Konfiguration und Daten nicht; das laufende
Programm startet dabei nicht neu). Danach existieren `/etc/systemd/system/myrun-update.{path,service}` (der Pfad des
Checkouts ist darin eingetragen – der Checkout darf nicht verschoben werden; sonst `install.sh` erneut) und die
Markierungsdatei `/etc/myrun_training/web-update-enabled`. Ohne diese Markierung (und im Simulator) lehnt die API
mit 409 ab und die Oberfläche zeigt den Hinweis „sudo install/install.sh erneut ausführen“.
`update.sh` (von Hand) erneuert die Units bei Änderungen ebenfalls, sofern sie installiert sind.

**Abschalten:**

```bash
sudo systemctl disable --now myrun-update.path
sudo rm /etc/myrun_training/web-update-enabled      # dann zeigt die Oberfläche „nicht eingerichtet“
```

Dauerhaft ohne Web-Update installieren: `sudo install/install.sh --no-web-update`. `uninstall.sh` entfernt die Units
und Dateien ebenfalls.

**Hinweise:** Das Skript läuft als root aus dem Checkout; wer den Checkout beschreiben kann, kann damit root-Code
ausführen lassen – genau wie bei `sudo install/update.sh`. Der Checkout gehört deshalb einem vertrauenswürdigen Nutzer
und `origin` einem vertrauenswürdigen Repo. Auf Fedora mit SELinux (enforcing) kann der Start einer Unit aus dem
Home-Verzeichnis verweigert werden; dann zeigt `journalctl -u myrun-update` einen Fehler beim Start, und der Checkout
liegt besser außerhalb von `/home` (oder `update.sh` von Hand verwenden).

## 7. Deinstallation

```bash
sudo install/uninstall.sh [--dry-run] [--purge] [--yes]
```

Ohne `--purge` werden Dienst und Programmdateien (`/opt/myrun_training`) entfernt, **Konfiguration und Daten
bleiben**. Mit `--purge` werden zusätzlich `/etc/myrun_training`, `/var/lib/myrun_training` (Nutzerprofile,
Workouts, Historie, Garmin-Token) und der Systemnutzer gelöscht – unwiderruflich, mit Rückfrage. Vorher ggf.
Historie und eigene Workouts sichern (Ordner `/var/lib/myrun_training`). Eine von `install.sh` geöffnete
firewalld-Freigabe wird dabei wieder geschlossen (andere Freigaben bleiben unberührt).

## 8. Datensicherung

Alles Persönliche liegt in `/var/lib/myrun_training`: `users/`, `workouts/`, `history/` und `secrets/`
(Garmin-Token, Rechte 700/600). Sicherung z. B. mit `sudo tar czf myrun-backup.tar.gz /var/lib/myrun_training`;
die Datei enthält das Token und ist entsprechend zu schützen.

## 9. Installation prüfen

- `systemctl status myrun-training` zeigt „active (running)“.
- `curl -s http://127.0.0.1:8080/api/info` liefert JSON mit Version und Grenzen (Port ggf. anpassen).
- Die Weboberfläche öffnet sich unter `http://<hostname>.local:<port>`; im Kopf stehen die aktiven Grenzen.
- Bei Problemen: [FEHLERSUCHE.md](FEHLERSUCHE.md).

## Für Entwickler: Paketdaten und Wheel prüfen

Beispiel-Workouts (`src/myrun_training/examples/workouts/`) und die Weboberfläche (`web/static/`) sind
Paketdaten und liegen im Wheel. Prüfung ohne Pi:

```bash
pip wheel . --no-deps -w /tmp/wheel && python3 -m venv /tmp/v && /tmp/v/bin/pip install /tmp/wheel/*.whl
/tmp/v/bin/myrun-training --sim status
/tmp/v/bin/myrun-training --sim workouts list
/tmp/v/bin/myrun-training serve --sim        # GET / und /vendor/uplot/uPlot.iife.min.js
```
