# Phase 0: BLE-Abbruchtest (Technogym MyRun)

## Zweck

Wir wissen nicht, was das MyRun tut, wenn die BLE-Verbindung bei laufendem Band abbricht. Der Test klärt:

1. Läuft das Band weiter oder stoppt es? Nach welcher Zeit?
2. Ist nach der Wiederverbindung wieder eine Steuerung möglich, mit oder ohne erneutes FTMS-Init?
3. Entstehen neue Einträge im Fehlerspeicher?
4. **Konsole:** Lässt sich das Band nach dem Abbruch über die Konsole bzw. die Tasten des Laufbands bedienen
   (Tempo +/−, Stopp)? Wechselt der Zustand von `QSRunningRC` in einen Konsolenzustand?
5. Nimmt das Gerät **nach der Wiederverbindung Tempobefehle ohne erneutes START** an?

Die Punkte 4 und 5 sind die Grundlage des neuen Verhaltens bei Verbindungsverlust („nur beobachten“, Steuerung über
die Konsole, „Steuerung übernehmen“; [SICHERHEIT.md](SICHERHEIT.md)). Die Software stoppt nach einer Wiederverbindung
nicht mehr von sich aus; ob das Band bei Abbruch weiterläuft, ist damit besonders wichtig zu messen.

QZ stößt nach einem BLE-Abbruch eine Wiederverbindung an. Die Reaktion des MyRun auf den Abbruch bleibt
am Gerät zu messen. [QZ-Kanäle und Verhalten bei Abbruch](QZ_KANAELE.md)

Die frühere Software-Sperre (3 km/h) ist entfernt (01.12.2026); bis zur Auswertung empfiehlt sich eine vorsichtige Nutzergrenze im Profil. Das Skript
`tools/phase0_ble_abbruchtest.py` testet **ohne Person auf dem Band**.

## Sicherheitsregeln

- **Niemand steht auf dem Band**, auch nicht „nur kurz“.
- **Not-Stopp-Schlüssel in Reichweite.** Er ist die eigentliche Sicherung. Ein Software-STOP ersetzt ihn nie.
- Gerät vollständig montiert, Abdeckungen angebracht, Bereich um und hinter dem Band frei.
- Eine zweite Person oder ein Video wird empfohlen. Eine Stoppuhr (Handy) bereithalten, falls das Skript abstürzt.
- Das Skript sendet nie einen Steigungsbefehl. Nur FTMS-Init, START, Tempo, STOP und die belegten Lese- und Setup-Befehle.
- Tempo nur **0,8 bis 2,9 km/h** (harte Grenze im Skript, Fehler schon vor der Verbindung). Grund: Die
  Läufererkennung des Geräts setzt bei 3,0 km/h ein; das Skript bleibt deshalb bewusst darunter.
- Läuft das Band nach dem Beobachtungsfenster noch und die Wiederverbindung klappt nicht: **Not-Stopp-Schlüssel ziehen.**

## Voraussetzungen

- Raspberry Pi mit Raspberry Pi OS Bookworm (BlueZ), Python ≥ 3.11.
- Virtuelle Umgebung und Abhängigkeit:

  ```bash
  python3 -m venv ~/venv-phase0
  . ~/venv-phase0/bin/activate
  pip install -r requirements-phase0.txt
  ```

- Für Methode `adapter`: Der Nutzer muss den Adapter schalten dürfen (Gruppe `bluetooth`, sonst `sudo`).
  Prüfen mit `bluetoothctl power off && bluetoothctl power on`. Für `--hci hci1` o. ä. wird `btmgmt` benutzt (meist root nötig).
- Für Methode `rfkill`: root nötig und das Programm `rfkill` (Paket `util-linux` bzw. `rfkill`) vorhanden:
  `rfkill list bluetooth`. Aufruf dann mit `sudo ~/venv-phase0/bin/python tools/phase0_ble_abbruchtest.py ...`
  (das Python der venv, damit `bleak` gefunden wird).
- Alle anderen BLE-Apps (Handy, QZ, Garmin …) vom MyRun trennen.
- Vorher den Fehlerspeicher lesen: mit `myrun_dump.py` aus myrun_diagnostics oder einfach durch den Start des Skripts
  (es liest `@RERRORLOG#` beim Start und am Ende und meldet neue Einträge).
- Gerät eingeschaltet, Zustand `QSWaitForStart*` (sonst verweigert das Skript START mit Rückgabewert 4: aus- und einschalten).

## Aufruf

```bash
python3 tools/phase0_ble_abbruchtest.py --method client --address <BLE-ADRESSE>
```

Ohne `--address` wird nach dem Namen (Standard „MyRun“, Teilstring) gesucht. Wichtige Optionen (alle mit `--help`):
`--speed` (Standard 2.0), `--pre-seconds` (Lauf vor dem Abbruch, Standard 20), `--observe` (Beobachtungsfenster,
Standard 60, max. 300), `--start-delay` (Countdown nach Enter, Standard 10), `--reconnect-timeout` (Standard 60),
`--hci`, `--output`.

Ablauf: Verbinden und Initialisieren, Fehlerspeicher und Status lesen, **Enter = START**, Countdown mit Signalton,
Band läuft `--pre-seconds` an, dann Abbruch. Im Beobachtungsfenster zählt das Skript die Sekunden seit dem Abbruch
(Piepton alle 10 s). **Sobald das Band sichtbar steht, Enter drücken** – das Skript merkt sich die Zeit.
Danach Wiederverbindung, Test der Steuerung ohne und ggf. mit Init, STOP, Nachlauf, Fehlerspeicher-Vergleich.

Die vier Abbruchmethoden:

| Methode | Was passiert | Erwartung / Simulation |
|---|---|---|
| `client` | Der Pi trennt sauber (`disconnect`) | App wird beendet |
| `adapter` | Adapter wird per `bluetoothctl power off` (bzw. `btmgmt`) abgeschaltet. Der Kernel trennt dabei selbst sauber mit Grund „Remote Device Terminated due to Power Off“ | vergleichbar mit `client`, **kein** Supervision-Timeout; dient als Gegenprobe |
| `rfkill` | `rfkill block bluetooth` (root) schaltet Bluetooth ab. Die Art der Trennung hängt von Kernel, Treiber und Adapter ab | Ein abrupter Funkabriss mit Supervision-Timeout ist möglich. Die beobachtete Stoppzeit allein belegt die Art der Trennung nicht |
| `silent` | Das Skript sendet für `--observe` Sekunden keine GATT-Befehle. Der Bluetooth-Controller hält die BLE-Verbindung aufrecht und das Skript protokolliert eingehende Gerätemeldungen | hängende Software |

Der Adapter wird danach wiederhergestellt (`rfkill unblock bluetooth`, 2 s warten, `bluetoothctl power on`, Gegenprobe) –
bei der Wiederverbindung, im Notfall-STOP und am Programmende in jedem Fall.

Die **Tempo-Probe** nach der Wiederverbindung (Tempo ohne und ggf. mit Init) wird nur gesendet, wenn der Status mit
`QSRunning` beginnt (oder der Status unbekannt ist und `MeasSpeed` > 0,2). Bei `QSStopping*` stoppt das Gerät selbst und
wird nicht übersteuert; das Skript protokolliert „Gerät stoppt selbst, keine Tempo-Probe“. STOP wird immer gesendet.

## Testmatrix

Zwischen den Läufen das Gerät zurück in `QSWaitForStart*` kommen lassen (Band steht, ca. 1 Minute warten; bei
anderem Zustand aus- und einschalten). Nach jedem Lauf das Band physisch prüfen. **Zwischen den `rfkill`-Läufen prüfen,
dass Bluetooth wieder an ist:** `rfkill list` (Soft blocked: no) und `bluetoothctl show` (Powered: yes).

Reihenfolge: T1, T3, T2, T4, T5.

| Nr. | Befehlszeile | Läufe |
|---|---|---|
| T1 | `python3 tools/phase0_ble_abbruchtest.py --method client --address <ADRESSE>` | 2× |
| T3 | `python3 tools/phase0_ble_abbruchtest.py --method silent --observe 120 --address <ADRESSE>` | 1× |
| T2 | `sudo ~/venv-phase0/bin/python tools/phase0_ble_abbruchtest.py --method rfkill --address <ADRESSE>` | 2× |
| T4 | `python3 tools/phase0_ble_abbruchtest.py --method adapter --address <ADRESSE>` | 1× (Vergleich zu `client`) |
| T5 | manuell „Stromausfall des Pi“, siehe unten | 1× |

Beim ersten Lauf lieber mit `--speed 1.5` anfangen. Läuft das Band bei T2 nach 60 s noch, ist ein Lauf mit
`--observe 180` sinnvoll.

**T5 – Stromausfall des Pi:** `--method silent --observe 120` starten. Direkt nach der Meldung „ABBRUCH“ den
**Netzstecker des Pi ziehen**, Stoppuhr starten und beobachten, wann das Band steht. Läuft es nach 120 s noch:
**Not-Stopp-Schlüssel ziehen.** Nach dem Neustart des Pi den Fehlerspeicher lesen: das Skript erneut starten und vor
START mit Strg+C beenden (es zeigt `@RERRORLOG#` im Log), oder `myrun_dump.py`. T5 ist der sicherste Nachweis eines
echten Abrisses (der Pi sendet wirklich nichts mehr, kein Kernel-Eingriff). Das Skript selbst kann dabei keinen
Abschluss mehr schreiben; Zeiten per Stoppuhr notieren, die TXT/CSV-Dateien bis zum Abriss bleiben erhalten.

Pro Testserie MyRun-Firmwareversion, Rechnerplattform, Betriebssystem, Kernelversion und Bluetooth-Adaptermodell
notieren. Seriennummern und Bluetooth-Adressen weglassen. Für jeden Lauf die Zeit bis zum sichtbaren Stillstand
per Stoppuhr oder Video erfassen (das Skript hält sie per Enter fest). Diese Zeit getrennt von Trennmeldung und
Wiederverbindung notieren. Dazu festhalten, ob das Band ruckartig oder auslaufend stoppte, ob sich Anzeigen oder
LEDs änderten und ob beim Wiederverbinden etwas auffiel.

## Tabelle zum Ausfüllen

| Methode | Lauf | Band gestoppt nach (s) | Gerät meldete … | Wiederverbindung (s) | Steuerung ohne Init | nach Init | neue Fehlerspeicher-Einträge | Bemerkung |
|---|---|---|---|---|---|---|---|---|
| client (T1) | 1 | | | | | | | |
| client (T1) | 2 | | | | | | | |
| silent 120 s (T3) | 1 | | | – | | | | |
| rfkill (T2) | 1 | | | | | | | |
| rfkill (T2) | 2 | | | | | | | |
| adapter (T4) | 1 | | | | | | | |
| Stromausfall (T5) | 1 | | | – | – | – | | |

Die meisten Werte stehen in `<basis>_summary.json` (`user_observed_stop_s`, `machine_status_events_after_break`,
`reconnect_s`, `ctrl_without_init`, `ctrl_after_init`, `new_errorlog_entries`).

## Ausgabedateien

Je Lauf entstehen `phase0_<methode>_<Zeitstempel>.txt` (Log), `.csv` (`t_rel_s, wallclock, utc, signal, value`;
Signale u. a. `state`, `meas_speed`, `enc_hz`, `enc_kmh`, `ftms_speed_kmh` (Sollwert!), `machine_status`, `ftms_cp`,
`events` mit `start/break/user_stop/reconnect/stop_*`) und `_summary.json`.

## Rückgabewerte

| Wert | Bedeutung |
|---|---|
| 0 | ok |
| 1 | START abgelehnt (EOF oder Strg+C vor START) |
| 2 | Argument ungültig oder Gerät nicht gefunden |
| 3 | interner Fehler oder Abbruch ließ sich nicht auslösen (z. B. Adapter nicht schaltbar, `rfkill` ohne root); STOP wurde versucht |
| 4 | START unterdrückt (Gerät nicht in `QSWaitForStart*`) |
| 5 | Band lief nicht an oder `QSHardwareFault`; STOP gesendet, kein Abbruchtest |
| 6 | Wiederverbindung fehlgeschlagen; Notfall-STOP wurde versucht |
| 130 | Abbruch durch Strg+C nach START (STOP wird versucht) |

Bei Strg+C oder Fehlern versucht das Skript immer STOP (bei getrennter Verbindung erst Adapter wieder einschalten und
einmal wiederverbinden) und stellt bei `adapter`/`rfkill` den Adapter am Ende in jedem Fall wieder her. Trotzdem immer
„Band physisch prüfen“.

## Was Claude danach braucht

Pro Lauf die Dateien `_summary.json`, `.txt` und `.csv` sowie die ausgefüllte Tabelle und Videoeindrücke.
**Datenschutz:** Die Logs können die BLE-Adresse des Geräts enthalten (Zeile `VERBUNDEN …`/`DEVICE …`). Vor dem
Hochladen oder Einchecken die Adresse maskieren, z. B. `sed -i -E 's/([0-9A-F]{2}:){5}[0-9A-F]{2}/XX:XX:XX:XX:XX:XX/gI' phase0_*.txt phase0_*.csv`.
Keine Logs mit echten Adressen ins Repo einchecken.

## Entscheidungsvorlage (Vorschlag, die Entscheidung trifft der Nutzer)

| Ergebnis | Vorgeschlagenes Verhalten der Software |
|---|---|
| Band stoppt sofort (Sekunden) bei Abbruch | Training als **unterbrochen** markieren, Warnung im UI, **kein Auto-Neustart**; Wiederverbindung nur zum Anzeigen/Beenden |
| Band stoppt mit Verzögerung oder läuft weiter, Wiederverbindung und Steuerung gehen | Sofortige Wiederverbindung mit Ziel STOP oder (nach Nutzerbestätigung) Wiederaufnahme; Warnton im UI; Watchdog im Dienst; ggf. Tempo-Absenkung bei Verbindungsverlust |
| Steuerung nur nach erneutem Init möglich | Wiederverbindung immer mit vollständigem Init (QZ_INIT + Setup) vor jedem Befehl |
| Band läuft bei `silent` bis zum Ende des Beobachtungsfensters weiter | Bei einem Softwarehänger kann der systemd-Watchdog einen Neustart anstoßen. Sind Pi und Bluetooth einsatzfähig, kann der neu gestartete Dienst sich verbinden und STOP senden |
| Band läuft bei T5 bis zum Ende des Beobachtungsfensters weiter | Solange der Pi stromlos ist, kann er keinen STOP senden. Es gilt die physische Sicherung mit dem Not-Stopp-Schlüssel |
| Neue Fehlerspeicher-Einträge nach Abbruch | Abbruch gilt als Fehlerereignis; Hinweis an den Nutzer, Häufigkeit begrenzen |
| Band läuft nach Abbruch unbegrenzt weiter und lässt sich nicht stoppen | Nutzergrenze niedrig halten, Training nur mit Aufsicht und Schlüssel am Körper |

Diese Zuordnung ist ein Vorschlag auf Basis der Messungen; verbindlich wird sie erst durch die Entscheidung des Nutzers.
Für den Verbindungsverlust hat der Nutzer am 29.11.2026 bereits entschieden (Standard `resume_if_short`, sonst nur
beobachten, kein automatischer STOP; [SICHERHEIT.md](SICHERHEIT.md)); die Messung dient der Überprüfung dieser Entscheidung.
