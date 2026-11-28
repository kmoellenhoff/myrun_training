# Sicherheit

Alle Schutzmechanismen von myrun_training an einer Stelle, mit Verweisen auf die Detaildokumente, und – genauso
wichtig – ihre **Grenzen**. Zurück zur [README](../README.md).

> ## Der Not-Stopp-Schlüssel ist die eigentliche Sicherung
>
> Er gehört an den Körper bzw. in sichere Reichweite, bei jedem Training, ohne Ausnahme. **Ein Software-STOP
> ersetzt nie den physischen Stopp.** Nach jedem STOP das Band physisch prüfen.

## Was die Software nicht garantieren kann

- **Ein Software-STOP kann scheitern.** Er braucht eine funktionierende Bluetooth-Verbindung, einen laufenden Pi und
  ein Gerät, das den Befehl annimmt. Funkabriss, Absturz, leerer Akku des Handys sind nicht ausgeschlossen. Ob das
  Band bei einem Verbindungsabbruch von selbst stoppt, ist **unbekannt** – genau das soll der
  [Phase-0-Abbruchtest](PHASE0_BLE_ABBRUCHTEST.md) klären und ist bisher **nicht ausgewertet**.
- **Am echten Gerät nicht erprobt.** Alle Mechanismen sind nur mit dem Simulator getestet. Das echte Verhalten
  (Zeiten, Fehlermeldungen, Wiederverbindung, BlueZ-Zugriff unter der systemd-Härtung) kann abweichen.
- **Das Gerät meldet nur Sollwerte in 0x2ACD** (Treadmill Data). Das Ist-Tempo kommt aus der Textabfrage
  `@STATUS#` (`MeasSpeed`), die bis zu 1–2 s braucht. Die Software sieht das echte Bandtempo also verzögert und
  kann einen Sturz oder eine Person auf dem Band nicht erkennen.
- **Kein Zugriffsschutz.** Wer die Weboberfläche erreicht, kann das Band bedienen (Entscheidung vom
  28.11.2026, [PLAN.md](PLAN.md) Abschnitt 7). Nur im vertrauenswürdigen Heimnetz betreiben, nie ins Internet
  freigeben (kein Portforwarding, kein Cloud-Tunnel).
- **Inoffizielle Schnittstellen.** Die Befehle ans MyRun stammen aus eigenen Messungen und Beobachtungen
  ([myrun_diagnostics](https://github.com/kmoellenhoff/myrun_diagnostics)), nicht von Technogym. Die
  Garmin-Anbindung ist ebenso inoffiziell.
- **Die Software ersetzt keine Aufsicht.** Nicht unbeaufsichtigt laufen lassen, Kinder und Haustiere fernhalten,
  den Bereich um das Band frei halten.

## Mechanismen im Überblick

| Mechanismus | Wirkung | Mehr |
|---|---|---|
| Befehls-Whitelist | nur belegte Befehle gehen ans Gerät | unten |
| Grenzen serverseitig | Tempo/Steigung werden immer begrenzt | unten |
| Phase-0-Sperre | Tempo höchstens 3 km/h | unten |
| Steigung nur bei laufendem Band | sonst abgelehnt; vor STOP auf 0 % | unten |
| START nur im Zustand QSWaitForStart* und nach Bestätigung | kein Anlaufen aus unklarem Zustand | unten |
| STOP hat Vorrang | unabhängig vom Textkanal, nie hinter anderen Befehlen | unten |
| Wettlauf START/STOP | nach angefordertem STOP kein START/Tempo/Steigung mehr | unten |
| Verbindungsverlust | Pause, nach Wiederverbindung STOP, nie Weiterlaufen | unten |
| Veralteter Status | Watchdog sendet STOP | unten |
| Hardwarefehler, Sicherheitsschlüssel | Abbruch | unten |
| Dienststart | laufendes Band wird gestoppt | unten |
| systemd-Watchdog | hängender Dienst wird neu gestartet | unten |
| BLE-Koordinator | Laufband hat Vorrang vor Herzfrequenz-Gurt | unten |
| Origin-Prüfung | fremde Webseiten können nichts auslösen | unten |
| Garmin-Zugangsdaten | nur Token, Rechte 600 | unten |

## Befehle ans Gerät (Whitelist)

Die Software sendet ausschließlich in myrun_diagnostics belegte Befehle:

- Schreibend: FTMS-Init, `@DISABLE_PACE#`, `@SSIUNITS#`, `@RJSK_EN 1#`, `@LJSK_EN 1#` sowie FTMS-Opcodes `0x07`
  (START), `0x02` (Tempo), `0x03` (Steigung), `0x08` (STOP).
- Lesend: `@STATUS#`, `@RERRORLOG#`, `@DUMPIO#`, `@RENC#`, `@FWVER#` und weitere belegte Lesebefehle.
- Alles andere wird **vor dem Senden abgelehnt**, auch `@SETDATE#`. Ein FTMS-Pause (`0x08 02`) ist nicht belegt und
  wird nie gesendet; „Pause“ ist ein STOP mit späterem neuem START ([ENGINE.md](ENGINE.md)).

Die Prüfung steckt in `ble/protocol.py` (`check_text_command`, `check_ftms_payload`) und gilt für Oberfläche,
Kommandozeile und Training gleichermaßen. Es gibt keinen API-Endpunkt, der einen beliebigen Befehl durchreicht.

## Grenzen für Tempo und Steigung

Jeder Tempo- und Steigungsbefehl – aus Workout, manuellem ±, Kommandozeile oder API – läuft **serverseitig** durch
den `SafetyGuard` ([CLI.md](CLI.md), [WEB_API.md](WEB_API.md)). Die Weboberfläche zeigt die Grenzen nur an; sie
umgehen lässt sich nicht, indem man die Oberfläche manipuliert.

- **Wirksames Tempo-Maximum = Minimum aus** globalem `max_speed_kmh` (Standard 20), Nutzergrenze am Profil und,
  solange `phase0_lock = true`, `phase0_max_speed_kmh` (Standard 3,0).
- **Steigung:** Minimum aus globalem `max_incline_pct` (Standard 12) und Nutzergrenze.
- Zu hohe Werte werden auf die Grenze **begrenzt** und gemeldet („Tempo … auf Maximum … begrenzt (Phase-0-Sperre)“).
  Ein Tempo unter dem Mindesttempo (Standard 0,8 km/h) oder negativ wird abgelehnt – zum Anhalten dient STOP.
- Nicht endliche Zahlen (NaN, unendlich) werden abgelehnt; die Konfiguration selbst wird beim Start auf
  Plausibilität geprüft (z. B. Tempo höchstens 25 km/h, Steigung höchstens 15 %).
- Das **Soll** auf der Live-Seite wird bereits auf die Grenze gekappt angezeigt; ein Handversatz bezieht sich auf
  das gekappte Plantempo.

### Phase-0-Sperre

Bis der BLE-Abbruchtest ausgewertet ist, gilt `phase0_lock = true`: Tempo **höchstens 3 km/h**, egal was Workout,
Nutzerprofil oder Konfiguration sonst erlauben. Aufheben nur nach bewusster Auswertung, in
`/etc/myrun_training/config.toml` (`[limits] phase0_lock = false`, Neustart des Dienstes außerhalb eines Trainings;
Anleitung: [INSTALLATION.md](INSTALLATION.md)). Gleichzeitig ist dann das Verhalten bei Verbindungsverlust
endgültig festzulegen (siehe unten und PLAN.md Abschnitt 7).

## Steigung nur bei laufendem Band

- Steigungsänderungen sind nur im Zustand `QSRunning*` mit Ist-Tempo > 0,2 km/h erlaubt; sonst lehnt die
  Laufband-Schicht ab (die Engine versucht es im nächsten Takt erneut).
- **Vor jedem STOP wird die Steigung zuerst auf 0 % gesetzt**, dann gestoppt (wie im Fast-Monitor aus
  myrun_diagnostics). Dieser Schritt darf einen STOP nie aufhalten: Scheitert er, wird trotzdem gestoppt.

## START

- START ist nur im Gerätezustand `QSWaitForStart*` erlaubt; sonst Fehler (Rückgabewert 4 in der Kommandozeile).
  Das Band läuft danach mit ca. 1,2 km/h an, erst dann werden Tempo und Steigung gesetzt.
- START braucht eine **ausdrückliche Bestätigung**: Weboberfläche – Kästchen „Band frei, niemand steht darauf,
  Not-Stopp-Schlüssel befestigt“ (`POST /api/training/start` ohne `{"confirm": true}` ergibt 400); Kommandozeile –
  Eingabe `ja` (`--yes` nur für Skripte und Tests).
- Nach einem **Dienststart, einer Wiederverbindung oder einem Verbindungsverlust** wird nie automatisch
  gestartet. Das Training läuft nach einem Abbruch nie von selbst weiter, Fortsetzen nur durch den Nutzer.
- Meldet das Gerät `QSHardwareFault`, sind START, Tempo und Steigung gesperrt; nur STOP bleibt erlaubt.

## STOP hat Vorrang

- Der rote STOP-Knopf sitzt auf jeder Seite, ohne Rückfrage und nie gesperrt (`POST /api/stop`). Er nimmt keine
  Sperre, wartet auf keinen anderen Befehl und liefert nie 409. Die Antwort sagt, ob der STOP **bestätigt** wurde;
  falls nicht, erscheint rot „STOP NICHT bestätigt“ mit dem Hinweis auf den Not-Stopp-Schlüssel.
- **Zwei getrennte Kanäle:** Der FTMS-Steuerkanal (START/Tempo/Steigung/STOP) ist von der Textabfrage
  (`@STATUS#`, Antwort 1–2 s) getrennt gesperrt. Ein STOP wartet nie hinter einer laufenden Statusabfrage; er
  funktioniert auch, wenn der Textkanal hängt.
- **Wettlauf START/STOP:** Jeder STOP erhöht einen Zähler (`_stop_seq`), noch bevor irgendetwas anderes geschieht.
  Befehle, die vor dem STOP begonnen wurden (START, Tempo, Steigung), prüfen den Zähler unmittelbar vor dem
  Schreiben und verwerfen sich, wenn inzwischen ein STOP angefordert wurde. So kann ein spät eintreffendes START
  das Band nicht nach einem STOP wieder anlaufen lassen.
- Jedes Training endet mit STOP (auch bei Fehlern, Strg+C, Ausnahmen), liest wenn möglich den Fehlerspeicher
  und speichert die Historie. Ob der STOP bestätigt wurde, steht in `summary.json` (`stop_confirmed`).

## Verbindungsverlust (vorläufige Regel)

Das echte Verhalten des Bandes ist unbekannt; bis zur Auswertung des Phase-0-Tests gilt:

1. Bei Verbindungsverlust pausiert das Training (Zeit angehalten), **kritischer Alarm mit Warnton**.
2. Die Software verbindet automatisch neu (bis `reconnect_timeout_s`, Standard 30 s). Nach der Wiederverbindung:
   FTMS-Init, Setup, Status. **Läuft das Band, sendet sie STOP** (Ereignis `auto_stop`). Es gibt **kein
   automatisches Weiterlaufen**; Zustand danach „pausiert“, Fortsetzen nur durch den Nutzer.
3. Gelingt die Wiederverbindung nicht, meldet sie einmal `reconnect_failed` (kritischer Alarm: **Band physisch
   prüfen, Not-Stopp-Schlüssel ziehen**) und **versucht im Hintergrund alle 5 s weiter**. Solange keine Verbindung
   besteht, kann die Software nichts am Band ändern.
4. Wird der Dienst oder die Kommandozeile beendet, während das Band laufen könnte und keine Verbindung besteht, wartet
   sie auf die Wiederverbindung, um STOP zu senden (Kommandozeile: ein zweites Strg+C beendet trotzdem, Rückgabewert 6,
   dann Not-Stopp-Schlüssel ziehen; Dienst: bis zu `reconnect_timeout_s`, danach Warnung im Log).

Details: [CLI.md](CLI.md) (Abschnitt „Verhalten bei Verbindungsverlust“), [ENGINE.md](ENGINE.md).

## Veralteter Status und Fehlerzustände

- **Veralteter Status (Watchdog):** Kommen bei bestehender Verbindung keine gültigen `@STATUS#`-Antworten mehr
  (Alter über 3 × `status_interval_s`, mindestens 6 s), meldet die Software `status_stale` (kritischer Alarm), hält
  die Trainingszeit an, **sendet STOP** (der FTMS-Kanal arbeitet unabhängig vom Textkanal) und pausiert.
  Kommen wieder Antworten, verschwindet nur der Alarm; das Training bleibt pausiert.
- **Hardwarefehler** (`QSHardwareFault`) und **gezogener Sicherheitsschlüssel:** sofort STOP, Training wird
  abgebrochen, Alarm. Neue Einträge im Fehlerspeicher stehen danach in der Historie.
- **Abgelehnte Befehle:** Lehnt das Gerät drei Tempo-/Steigungsbefehle in Folge ab, bricht die Engine mit STOP ab.
- **STOP nicht bestätigt:** Alarm „Band physisch prüfen“; bei der Pause Abbruch.
- **Unerwartete Ausnahme** in der Trainingsschleife: STOP, Abbruch, Fehler im Log.

Tabelle aller Reaktionen: [ENGINE.md](ENGINE.md).

## Dienststart und systemd-Watchdog

- **Sicherer Zustand beim Dienststart:** Startet der Dienst neu (Absturz, Watchdog, Stromausfall, Update), weiß er
  nicht, ob das Band noch läuft. Im Hintergrund verbindet er (mit Vorrang), liest den Status und sendet bei
  laufendem Band STOP – nie START. Alarme: `restart_band_stopped` (Warnung), `restart_stop_failed` (kritisch),
  `no_connection_on_start` (kritisch, Versuche laufen weiter). Abschaltbar nur per
  `[treadmill] connect_on_start = false`. Tabelle: [INSTALLATION.md](INSTALLATION.md).
- **systemd-Watchdog:** Die Unit läuft als `Type=notify` mit `WatchdogSec=30`; der Dienst meldet alle 10 s
  `WATCHDOG=1` aus der Ereignisschleife. Hängt sie, startet systemd den Dienst neu, und der Dienststart-Schutz greift.
  Das dauert bis zu 30 s plus Neustart; in dieser Zeit ist **kein** Software-STOP möglich.
- **Reguläres Beenden** (`systemctl stop`, SIGTERM, Strg+C bei `serve`): Ein laufendes Training wird mit STOP beendet
  und gespeichert.

## Weitere Schutzmaßnahmen

- **BLE-Koordinator:** Scan und Verbindungsaufbau von Laufband und Herzfrequenz-Gurt laufen nacheinander. Das Laufband
  hat **Vorrang** und verdrängt HF-Vorgänge; die Wiederverbindung des Bandes (und damit ein STOP) wartet nie auf einen
  HF-Versuch. Während eines Trainings sucht der Pi nicht nach Gurten ([HF.md](HF.md)). Ein HF-Ausfall steuert nichts
  am Band.
- **Origin-Prüfung:** Schreibende Anfragen mit `Origin` einer anderen Herkunft (z. B. eine fremde Webseite im
  Browser) werden mit 403 abgelehnt, ebenso fremde WebSocket-Herkunft; `/api/stop` bleibt immer erlaubt. Das
  schützt vor Angriffen über den Browser, **nicht** vor anderen Geräten im Netz ([WEB_API.md](WEB_API.md)).
- **Eingaben:** IDs werden gegen Pfadangriffe geprüft; Texte aus Dateien und Eingaben werden in der Oberfläche nie als
  HTML eingefügt; ZWO-Dateien werden mit `defusedxml` gelesen ([WEB_UI.md](WEB_UI.md), [ZWO.md](ZWO.md)).
- **Garmin-Zugangsdaten:** Das Passwort wird **nie gespeichert** und nicht geloggt, die E-Mail ebenfalls nicht.
  Gespeichert wird nur das Token unter `<data_dir>/secrets/<nutzer>/garmin/` (Verzeichnisse 700, Dateien 600,
  Symlinks abgelehnt, über keine Route lesbar). Das Token gibt Zugriff auf das Garmin-Konto: Pi und Datenverzeichnis
  wie das Konto selbst schützen ([GARMIN.md](GARMIN.md)).
- **Datenschutz im Repo:** Konfiguration, Daten, Historie und Token liegen außerhalb des Repositories.
- **Hintergrund-Upload:** Der Garmin-Upload läuft erst nach dem Training in einem eigenen Thread, ohne Bezug zu
  Engine und Laufband.

## Checkliste vor jedem Training

1. Not-Stopp-Schlüssel steckt, Schnur am Körper.
2. Band frei, nichts und niemand darauf, Bereich dahinter frei.
3. Weboberfläche zeigt „bereit“ und die erwarteten Grenzen; keine Alarme aktiv.
4. Erst aufs Band steigen, wenn es läuft und das Tempo erreicht hat.
5. Bei Alarm „Verbindung“ oder „STOP NICHT bestätigt“: **Not-Stopp-Schlüssel ziehen**, nicht auf Software warten.
