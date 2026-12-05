# Fehlersuche

Typische Probleme und was dann zu tun ist. Zurück zur [README](../README.md). Bei jedem Problem am laufenden
Band gilt zuerst: **Not-Stopp-Schlüssel ziehen**, dann suchen ([SICHERHEIT.md](SICHERHEIT.md)).

Zwei Befehle helfen fast immer:

```bash
systemctl status myrun-training                  # läuft der Dienst?
journalctl -u myrun-training -n 100 --no-pager   # die letzten 100 Logzeilen
```

Kommandozeilenbefehle auf dem installierten Pi brauchen `sudo` (die Konfiguration ist nur für root und den
Dienstnutzer lesbar) und sollten **bei angehaltenem Dienst** laufen, weil das Band nur eine Verbindung annimmt:

```bash
sudo systemctl stop myrun-training
sudo /opt/myrun_training/venv/bin/myrun-training status
sudo systemctl start myrun-training
```

## Laufband wird nicht gefunden oder verbindet nicht

Symptom: „Laufband nicht erreichbar“ (503), `scan` listet kein MyRun, Verbindungsversuche laufen ins Leere.

1. **Eine andere App ist verbunden.** Das MyRun akzeptiert nur **eine** BLE-Verbindung. Handy-App, qdomyos-zwift,
   Garmin, ein Diagnose-Skript (myrun_diagnostics, Abbruchtest) oder ein zweiter Pi können es belegen. Alles andere
   beenden, notfalls das Band aus- und wieder einschalten. Auch **der eigene Dienst** belegt das Band, wenn er
   verbunden ist – vor `scan`/`status` am Pi den Dienst anhalten.
2. **Bluetooth am Pi ist aus.** Prüfen: `sudo bluetoothctl show` (Powered: yes), `rfkill list bluetooth`.
   Einschalten: `sudo rfkill unblock bluetooth`, `sudo bluetoothctl power on`, `sudo systemctl restart bluetooth`.
3. **Band ist aus oder schläft.** Einschalten, Display muss aktiv sein; ggf. näher an den Pi.
4. **Falsche Adresse in der Konfiguration.** `sudo /opt/myrun_training/venv/bin/myrun-training scan` (Dienst
   vorher anhalten) listet Name und Adresse; die Adresse unter `[treadmill] address` in
   `/etc/myrun_training/config.toml` eintragen oder leer lassen (dann Suche nach dem Namensteil `name`, Standard
   „MyRun“). Adresse **nie ins Repository** schreiben.
5. **Zu weit weg oder abgeschirmt.** Pi nicht hinter oder unter dem Band verstecken, Abstand wenige Meter, kein Metall
   dazwischen.
6. **Neues oder getauschtes Band.** Der Dienst merkt sich die Adresse des zuerst gefundenen Bands
   (`<data_dir>/treadmill.json`). Wird es nicht mehr gefunden, sucht er automatisch per Namen und aktualisiert die
   Adresse; hilft das nicht, in der Weboberfläche **Einstellungen → Geräte → Vergessen** (oder `myrun-training treadmill forget`)
   und neu verbinden. Eine Adresse in `config.toml` hat immer Vorrang und muss dann stimmen.
7. **BlueZ hängt.** `sudo systemctl restart bluetooth`, danach den Dienst neu starten.

## START wird verweigert

Meldung „START nur im Zustand QSWaitForStart* möglich (aktuell …)“ (Rückgabewert 4 in der Kommandozeile):
Das Band ist nicht startbereit, z. B. weil es noch ausläuft, einen Fehler hat oder von einer früheren Sitzung in
einem anderen Zustand steht. Abhilfe: Warten, bis das Band steht, dann notfalls **aus- und wieder einschalten**
(Not-Stopp-Schlüssel steckt) und unter **Einstellungen → Geräte** den Status prüfen; der Zustand muss `QSWaitForStart…` lauten.
Steht dort `QSHardwareFault`, siehe nächster Abschnitt. Nach einer **Pause** wartet „Fortsetzen“ bis zu 30 s auf
den Stillstand des Bandes, bevor es START sendet; kommt das Band nicht zur Ruhe, schlägt das Fortsetzen fehl
(Meldung bzw. Alarm), dann Band physisch prüfen.

START bleibt in der Weboberfläche außerdem gesperrt, solange das Kästchen mit der Sicherheitsbestätigung nicht
angehakt ist oder das Training nicht „bereit“ ist.

## QSHardwareFault und Fehlerspeicher

- `QSHardwareFault` bedeutet, dass das Gerät einen Fehler meldet. Die Software sperrt dann START, Tempo und Steigung;
  nur STOP geht. Ein laufendes Training wird abgebrochen.
- Den **Fehlerspeicher** zeigt **Einstellungen → Geräte → Fehlerspeicher lesen** (oder `myrun-training status`, in der Konsole
  `errorlog`). Neue Einträge seit dem Training stehen in der Historie des Laufs.
- Bedeutung der Fehlercodes und weitere Diagnose (Lesebefehle, `@DUMPIO#`, Auswertung):
  [myrun_diagnostics](https://github.com/kmoellenhoff/myrun_diagnostics). Die Software löscht den Fehlerspeicher
  nie und sendet keine Konfigurationsbefehle.
- Typische Auslöser: Sicherheitsschlüssel gezogen oder nicht richtig gesteckt, Gerät nach dem Abbruch nicht
  neu gestartet. Band aus- und einschalten, Schlüssel prüfen. Tritt der Fehler wiederholt auf, Hersteller bzw.
  Händler fragen und nicht weiter trainieren.

## Verbindungsabbrüche im Training

Die Software verbindet automatisch neu; je nach Dauer läuft das Training weiter, wird nur beobachtet („nur beobachten“) oder pausiert (siehe [SICHERHEIT.md](SICHERHEIT.md)), und sie zeigt einen Alarm
([SICHERHEIT.md](SICHERHEIT.md)); laut (Ton, Blinken) nur im aktiven Training, im Leerlauf nur ein ruhiger Hinweis
(„Laufband noch nicht verbunden – Verbindungsversuche laufen.“). Häufen sich die Abbrüche:

1. **Stabilitätstest** durchführen: `myrun-training stability --minutes 60 --hr-address ADRESSE_DES_GURTS`
   (Dienst anhalten; sendet **keinen** START, Band bleibt stehen). Ergebnis und Bewertung: [HF.md](HF.md).
2. **Funkweg verbessern:** Abstand zum Band verringern, Pi frei aufstellen (nicht hinter Metall
   oder dem Gerät).
3. **WLAN auf 5 GHz** stellen oder den Pi per **LAN-Kabel** anbinden – WLAN (2,4 GHz) und Bluetooth teilen sich beim
   Pi dieselbe Antenne. Hängt der Pi am LAN-Kabel, das eingebaute WLAN ganz abschalten (vorher prüfen, dass der Pi
   über LAN erreichbar ist: `ip -4 addr show eth0`, per SSH über diese Adresse verbinden):
   - sofort und dauerhaft (NetworkManager merkt sich das): `sudo nmcli radio wifi off`
   - oder auf Hardware-Ebene: in `/boot/firmware/config.txt` unter `[all]` die Zeile `dtoverlay=disable-wifi`
     ergänzen und neu starten. Rückgängig: Zeile entfernen bzw. `sudo nmcli radio wifi on`.
4. **USB-Bluetooth-5-Dongle** für das Laufband oder den Gurt (zweiter Adapter statt geteiltem Chip) – das hilft vor
   allem, wenn Gurt und Band gleichzeitig verbunden sind.
5. **Stromversorgung:** Ein schwaches Netzteil (Unterspannungsmeldung im Log: `dmesg | grep -i voltage`) macht den
   Pi unzuverlässig. Das offizielle Netzteil verwenden.
6. **Andere Apps** auf dem Band trennen, siehe oben.

Meldet das Band selbst „Verbindung verloren“, aber der Browser zeigt „Verbindung zum Pi unterbrochen“, liegt das
Problem im WLAN zwischen Browser und Pi, nicht am Band: Das Training läuft auf dem Pi weiter.

## Verworfene Textantworten (`corrupt_replies`)

Jede Antwort des Textkanals trägt eine Prüfsumme ([SICHERHEIT.md](SICHERHEIT.md#prüfsumme-der-textantworten)). Stimmt
sie nicht (z. B. fehlt ein Zeichen), verwirft die Software die Antwort und zählt sie in `corrupt_replies`
(Telemetrie unter **Einstellungen → Geräte**); im Log steht höchstens alle 30 s
„Antwort auf … mit falscher Prüfsumme verworfen“, die rohe Antwort im DEBUG-Log (`journalctl`, Loglevel DEBUG).

- **Einzelne verworfene Antworten** sind harmlos: der nächste Statuszyklus liest neu, Tempo und Steigung in
  Anzeige und FIT-Datei bleiben plausibel.
- **Der Zähler wächst dauernd** (mehrere je Minute) oder `status_stale` kommt dazu: Funkstörung. Pi näher ans Band,
  Abstand zu WLAN-Router/USB-3-Geräten, USB-Bluetooth-Stick an Verlängerung, andere BLE-Verbindungen beenden.

## Herzfrequenz-Gurt

- **Kein Wert / „kein Signal“:** Kontaktflächen befeuchten oder Gurt fester anlegen; der Wert verfällt nach 5 s
  ohne Daten oder bei „kein Hautkontakt“. Ein Ausfall stört das Training nie.
- **Gurt nicht in der Suche:** Andere Apps (Handy, Uhr) trennen; viele Gurte verbinden sich nur mit einem Gerät.
  Bleibt die Liste leer, den Gurt kurz abnehmen und neu anlegen.
- **Suche geht nicht:** Während eines Trainings wird nicht gesucht (Meldung „Während eines Trainings wird nicht nach
  HF-Gurten gesucht …“). Vorher koppeln. „Suche läuft schon“ (409): einen Moment warten.
- **Gurt koppelt, verbindet aber nicht im Training:** Der Pi verbindet den Gurt erst nach dem Laufband; bei
  Problemen mit zwei Verbindungen Stabilitätstest und Dongle (siehe oben).
- Der Maximalpuls fehlt: Dann gibt es keine Zonen; im Nutzerprofil eintragen.
- CLI-Test: `myrun-training hr scan`, `hr monitor --address ADR`.

## Garmin: Anmeldung und Upload

Die Anbindung nutzt eine **inoffizielle Schnittstelle**, die Garmin jederzeit ändern kann. Die FIT-Datei bleibt
immer auf dem Pi und lässt sich per „FIT herunterladen“ von Hand bei Garmin Connect hochladen
(connect.garmin.com → Importieren).

- **Abschnitt gesperrt, Hinweis „Pakete fehlen“:** Das Extra wurde nicht installiert oder Python ist älter als 3.12.
  Neu installieren mit `sudo install/install.sh --with-garmin` bzw. beim Update `sudo install/update.sh --with-garmin`.
- **Anmeldung abgelehnt:** E-Mail und Passwort prüfen, ggf. im Browser bei Garmin einloggen. Bei MFA den aktuellen
  Code eingeben (der Anmeldevorgang gilt höchstens 10 Minuten und 3 Versuche). Meldet Garmin „zu viele Anfragen“
  (Rate-Limit), später erneut versuchen und nicht mehrfach hintereinander anmelden. Hilfreich: Anmeldung am Pi
  mit `sudo /opt/myrun_training/venv/bin/myrun-training garmin login --user ID`.
- **„abgelaufen – neu anmelden nötig“:** Das Token wurde von Garmin abgelehnt. Erneut anmelden.
- **Upload „fehlgeschlagen“:** Die Meldung steht beim Lauf in der Historie. Meist hilft später „Erneut hochladen“
  (Netzwerkfehler, Garmin nicht erreichbar). Bei „neu anmelden nötig“ siehe oben.
- **„Bereits bei Garmin vorhanden“:** Kein Fehler; derselbe Lauf wurde schon hochgeladen.
- **„Übersprungen“:** Auto-Upload ohne Anmeldung oder Lauf kürzer als 30 s bzw. 20 m.
- **Lauf erscheint bei Garmin ungewöhnlich** (Gerät, Trainingseffekt): Das Gerät lässt sich am Nutzer wählen; die
  Darstellung hängt von Garmin ab und ist ungetestet ([GARMIN.md](GARMIN.md)).

## Weboberfläche nicht erreichbar

1. **Läuft der Dienst?** `systemctl status myrun-training`. Sonst Log lesen (unten).
2. **Richtige Adresse und richtiger Port?** `http://<hostname>.local:8080` – der Port steht unter `[web] port`
   (Installation mit `--port N` ändert ihn). **http**, nicht https.
3. **`.local` funktioniert nicht** (mDNS): Manche Netze, Windows-Rechner ohne Bonjour und manche Android-Geräte lösen
   `.local` nicht auf. Stattdessen die IP-Adresse des Pi nehmen (`hostname -I` am Pi oder im Router nachsehen).
4. **Gerät im gleichen Netz?** Gastnetz, VPN oder „AP-Isolation“ im Router trennen Geräte. Test vom Laptop:
   `curl http://<adresse>:8080/api/info`.
5. **Firewall:** Bei Raspberry Pi OS ist standardmäßig keine aktiv. Falls `ufw` o. ä. läuft:
   `sudo ufw allow 8080/tcp`. **Fedora (firewalld):** Die Zone `FedoraWorkstation` öffnet TCP 1025 bis 65535, die
   Zone `FedoraServer` nicht. Prüfen mit `sudo firewall-cmd --get-active-zones` und
   `sudo firewall-cmd --query-port=8080/tcp`; öffnen mit
   `sudo firewall-cmd --permanent --add-port=8080/tcp && sudo firewall-cmd --reload`. Lauscht der Dienst nur lokal? `[web] host` muss `0.0.0.0` sein (Standard).
6. **Seite lädt, aber „Verbindung zum Pi unterbrochen“:** WebSocket blockiert, etwa durch einen Proxy; Seite neu laden,
   anderen Browser testen. Läuft die Seite hinter einem Reverse-Proxy, muss `Host` durchgereicht werden.
7. **Fehlermeldung 403 beim Speichern/Starten:** Die Anfrage kam von einer anderen Herkunft (Origin) als der
   Seitenadresse. Die Seite unter genau der Adresse öffnen, mit der du sie bedienst (nicht `localhost` und IP gemischt).

## Software-Update aus der Weboberfläche

- **„Web-Update nicht eingerichtet“ / 409:** Die Markierung `/etc/myrun_training/web-update-enabled` fehlt. Einmal
  `sudo install/install.sh` erneut ausführen (ändert Konfiguration und Daten nicht). Das Update geht auch im Simulator-Modus (nur mit eingerichtetem Web-Update).
- **„Die Update-Anforderung wird nicht bearbeitet“:** `systemctl status myrun-update.path myrun-update.service`.
  Ist der Path-Unit nicht aktiv: `sudo systemctl enable --now myrun-update.path`. Liegt die Datei
  `/var/lib/myrun_training/update-request` dauerhaft, `journalctl -u myrun-update -n 50` lesen (auf Fedora mit
  SELinux ggf. `sudo ausearch -m avc -ts recent`; der Checkout in `/home` kann für systemd gesperrt sein).
- **Ergebnis „Abgebrochen“:** meist ein aktives Training, ein lokal geänderter Checkout oder ein abweichender Stand
  (kein Fast-Forward). Meldung und Log-Auszug stehen in der Oberfläche; im Checkout `git status` und
  `git log --oneline origin/main..HEAD` prüfen.
- **„git fetch fehlgeschlagen“:** kein Netz oder kein Zugriff auf `origin` für den Besitzer des Checkouts
  (`sudo -u <Besitzer> git -C <Checkout> fetch origin`).
- **„Zurückgerollt“:** Der neue Stand wurde nicht innerhalb von 60 s gesund; der alte läuft wieder. Ursache im
  Log-Auszug bzw. `journalctl -u myrun-training --since "10 min ago"`. Bei „Zurückrollen fehlgeschlagen“ von Hand
  `git reset --hard <before_commit>` (steht in `update-status.json`), `sudo install/update.sh` und
  `sudo systemctl restart myrun-training`.
- **Status ist „kaputt“ oder hängt auf „läuft“:** `/var/lib/myrun_training/update-status.json` kann gefahrlos gelöscht
  werden; ein „läuft“ ohne Lebenszeichen (> 30 min) gilt automatisch als abgebrochen.
- Abschalten: [INSTALLATION.md](INSTALLATION.md#web-update).

## Logs

```bash
journalctl -u myrun-training -f                  # live mitlesen
journalctl -u myrun-training --since "1 hour ago" --no-pager
journalctl -u myrun-training -p warning          # nur Warnungen und Fehler
journalctl -b -u bluetooth                       # Log des Bluetooth-Dienstes
```

Detailliertere Logs: Dienst testweise im Vordergrund mit `-v`/`-vv` starten (nur bei angehaltenem Dienst):
`sudo -u myrun env MYRUN_TRAINING_CONFIG=/etc/myrun_training/config.toml /opt/myrun_training/venv/bin/myrun-training -vv serve`.
Passwörter und Tokens werden nie geloggt. Logs und Konfiguration vor dem Weitergeben auf BLE-Adressen und Namen
prüfen und diese schwärzen.

## Der Dienst startet nicht

1. `systemctl status myrun-training` und `journalctl -u myrun-training -n 100`.
2. **Konfigurationsfehler:** Meldungen wie „[limits] max_speed_kmh muss …“ oder „kein gültiges TOML“. Datei
   `/etc/myrun_training/config.toml` korrigieren (Vorlage: [install/config.example.toml](../install/config.example.toml)).
3. **Rechte:** Die Datei muss für die Gruppe `myrun` lesbar sein: `ls -l /etc/myrun_training/config.toml`
   (root:myrun, 640). `/var/lib/myrun_training` gehört `myrun:myrun`.
4. **Port belegt:** „address already in use“ – anderen Port unter `[web] port` wählen oder den anderen Prozess beenden.
5. **Bluetooth:** `systemctl status bluetooth`; ohne BlueZ gibt es keine Verbindung zum Band (die Weboberfläche läuft
   trotzdem, das Band bleibt „nicht verbunden“).
6. **Watchdog-Neustarts** (`Result: watchdog` im Status): Die Ereignisschleife hat über 30 s nicht reagiert. Logzeilen
   davor lesen; nach jedem Neustart beobachtet der Dienst ein womöglich laufendes Band (ruhiger Hinweis, kein Alarmton; STOP bleibt möglich).
7. **Zugriff auf Bluetooth unter der systemd-Härtung:** Erscheinen Meldungen zu D-Bus oder „Operation not permitted“,
   dies melden – an echter Hardware ist das noch nicht erprobt ([STAND.md](STAND.md)). Zum Testen lässt sich die
   Kommandozeile als root ohne Dienst nutzen.
8. **Fedora: SELinux** kann Zugriffe blockieren (der Dienst startet nicht, Dateien nicht lesbar, D-Bus verweigert).
   Nachsehen: `sudo ausearch -m avc -ts recent` bzw. `sudo journalctl -t setroubleshoot`. Zuerst die Kontexte
   erneuern: `sudo restorecon -R /opt/myrun_training /var/lib/myrun_training /etc/myrun_training`. Die venv muss
   unter `/opt` liegen, **nicht** im Home-Verzeichnis (Python aus `$HOME` startet ein Dienst unter SELinux nicht
   zuverlässig). Zum Eingrenzen kurz `sudo setenforce 0` (nur Test, danach `sudo setenforce 1`); SELinux dauerhaft
   auszuschalten ist keine Lösung – stattdessen die `ausearch`-Meldung melden.
9. **Fedora: „Gruppe bluetooth fehlt“:** Normal. Fedora legt die Gruppe nicht an, BlueZ erlaubt den Zugriff über den
   System-D-Bus trotzdem. `install.sh` lässt die Gruppe dann weg (auch `SupplementaryGroups=bluetooth` in der Unit).
   Fehlermeldung „Failed to determine group credentials“ oder „bluetooth“ im Dienst-Log: die Zeile
   `SupplementaryGroups=bluetooth` aus `/etc/systemd/system/myrun-training.service` entfernen und
   `sudo systemctl daemon-reload && sudo systemctl restart myrun-training` (**nie während eines Trainings**) –
   oder `sudo install/update.sh`, das die Unit passend neu erzeugt.
10. **Neu installieren:** `sudo install/install.sh` ist idempotent und lässt Konfiguration und Daten unverändert.

## Weiterhelfen

Beim Melden eines Problems nützlich (ohne Adressen, Namen, Zugangsdaten): Version (`myrun-training --version`),
Ausschnitt aus `journalctl`, Zustand und Alarme aus der Weboberfläche, was zuletzt getan wurde.
