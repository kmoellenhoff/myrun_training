# Kommandozeile (Phase 1)

`myrun-training` steuert das Laufband über BLE oder – mit `--sim` – einen Simulator ohne Hardware.
Plan und Architektur: [PLAN.md](PLAN.md). Der Abbruchtest zum Verhalten bei Verbindungsverlust:
[PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md).

## Sicherheit (bitte zuerst lesen)

- **Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.** Er gehört an den Körper bzw. in Reichweite.
  Ein Software-STOP ersetzt nie den physischen Stopp; nach jedem STOP das Band **physisch prüfen**.
- **Keine pauschale Tempo-Sperre mehr:** Die frühere Phase-0-Sperre (3 km/h) wurde auf Wunsch des Nutzers entfernt
  (01.12.2026). Bis zum Abbruchtest empfiehlt sich eine vorsichtige Nutzergrenze im Profil bzw. ein niedriges
  `max_speed_kmh` in der Konfiguration.
- **Grenzen werden serverseitig erzwungen** (Minimum aus globaler Konfiguration und Nutzergrenze;
  höhere Werte werden begrenzt und gemeldet) – jeder Tempo-/Steigungsbefehl läuft durch den SafetyGuard, zusätzlich vor dem
  Schreiben auf das Gerät.
- **Steigung nur bei laufendem Band** (Zustand `QSRunning*` und Ist-Tempo > 0,2 km/h). Beim STOP wird
  zuerst die Steigung auf 0 % gesetzt, dann gestoppt.
- Es werden ausschließlich belegte Befehle gesendet (FTMS-Init, `@DISABLE_PACE#`, `@SSIUNITS#`,
  `@RJSK_EN 1#`, `@LJSK_EN 1#`, FTMS 0x07/0x02/0x03/0x08 sowie die Lesebefehle `@STATUS#`, `@RERRORLOG#`,
  `@FWVER#`, `@RENC#`, `@DUMPIO#`). Alles andere wird abgelehnt (kein `@SETDATE#`).
- Meldet das Gerät `QSHardwareFault`, sind START, Tempo und Steigung gesperrt; nur STOP bleibt erlaubt.
- Erster Test am echten Gerät: mit niedrigem Tempo (z. B. Nutzergrenze oder `max_speed_kmh` niedrig setzen) und jemandem am Not-Stopp.

## Installation für die Entwicklung

Python ≥ 3.11 (getestet mit 3.13).

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
python -m pytest -q          # alle Tests laufen mit dem Simulator, Dauer ca. 12 s
myrun-training --help
```

## Konfiguration

TOML-Datei außerhalb des Repos. Suchreihenfolge: `--config`, `$MYRUN_TRAINING_CONFIG`,
`/etc/myrun_training/config.toml`, `~/.config/myrun_training/config.toml`; ohne Datei gelten die
Standardwerte. Vorlage: [install/config.example.toml](../install/config.example.toml) (alle Schlüssel,
ohne echte Adresse). Unbekannte Schlüssel erzeugen eine Warnung, ungültige Werte einen Fehler
(Rückgabewert 2).

Wichtige Schlüssel: `[treadmill] address` (BLE-Adresse, leer = Suche nach Namensteil `name`),
`byte_delay` (Standard 0,04 s), `[limits]` (`max_speed_kmh`, `max_incline_pct`, …).
Die BLE-Adresse des eigenen Geräts gehört in die lokale Konfiguration, nie ins Repo.

## Globale Optionen

| Option | Bedeutung |
|---|---|
| `--config DATEI` | Konfigurationsdatei |
| `--sim` | Simulator statt BLE (kein Adapter, kein Laufband nötig) |
| `--address ADRESSE` | BLE-Adresse (überschreibt die Konfiguration) |
| `--time-scale F` | Zeitraffer des Simulators (Standard aus `[simulator] time_scale`) |
| `--byte-delay S` | Pause zwischen Textkanal-Bytes (Simulator: Standard 0) |
| `-v`, `-vv` | ausführlichere Logs |

Globale Optionen stehen **vor** dem Unterbefehl.

## Unterbefehle

```bash
myrun-training scan                         # BLE-Geräte 10 s suchen (Name, Adresse, RSSI)
myrun-training treadmill info|forget            # gemerkte BLE-Adresse des Laufbands anzeigen / löschen (ohne Verbindung)
myrun-training status                       # verbinden, Firmware, Fehlerspeicher, Zustand; kein START
myrun-training serve [--host H] [--port P] [--sim-running]   # Weboberfläche/API (siehe WEB_API.md; kein Zugriffsschutz)
myrun-training console                      # interaktive Steuerung
myrun-training run --speed 2.5 --incline 1 --duration 600
myrun-training train --user anna --workout intervalle-5x3min     # Workout ausführen (Phase 2b)
myrun-training history list --user anna                          # abgeschlossene/abgebrochene Trainings
myrun-training history show --user anna 20261128_174255_kurz
myrun-training courses list                                      # virtuelle Kurse (siehe VIRTUELLER_KURS.md)
myrun-training courses export klaus_island [-o klaus_island.gpx] # Kurs als GPX 1.1 (Standardausgabe ohne -o)
myrun-training hr scan                                           # HF-Gurte suchen (Phase 4, siehe HF.md)
myrun-training hr monitor --address ADR [--seconds N]            # bpm je Sekunde ausgeben
myrun-training stability --minutes 60 [--hr-address ADR]         # Stabilitätstest, KEIN START des Bandes
myrun-training fit export --user anna [--garmin] 20261128_174255_kurz   # activity.fit (Phase 5, siehe GARMIN.md)
myrun-training garmin login --user anna [--email ADR]            # Anmeldung (Passwort per getpass, MFA-Abfrage)
myrun-training garmin upload --user anna 20261128_174255_kurz    # Lauf zu Garmin Connect hochladen
myrun-training garmin status --user anna                         # hinterlegt? Auto-Upload, Gerät, Pakete
myrun-training garmin logout --user anna                         # Token löschen
myrun-training garmin devices [--all]                            # wählbare Geräte (Fit File Faker)
```

### `console`

Nach dem Verbinden erscheinen Sicherheitshinweis und aktive Grenzen. Befehle:

| Eingabe | Wirkung |
|---|---|
| `start` | Band starten (Bestätigung mit `ja`); Anlauf mit ca. 1,2 km/h |
| `speed 2.5` | Tempo setzen (begrenzt und gemeldet, wenn über der Grenze) |
| `incline 1.5` | Steigung setzen (nur bei laufendem Band) |
| `+` / `-` | Tempo ±0,5 km/h |
| `stop` | STOP (Steigung zuerst auf 0 %) |
| `status` | Telemetrie: Zustand, Soll-/Ist-Tempo, Steigung, Distanz |
| `errorlog` | Fehlerspeicher lesen, neue Einträge seit dem Start markieren |
| Enter (leere Zeile) oder `s` | **STOP sofort** |
| `quit`, EOF, Strg+C | beenden: STOP, falls das Band laufen könnte, dann trennen |

Ereignisse (Verbindungsverlust, Hardwarefehler) werden sofort ausgegeben.

### `run`

Sicherheitshinweis, Bestätigung mit `ja` (Überspringen nur für Skripte/Tests: `--yes`), START, nach dem
Anlauf Tempo und Steigung, danach jede Sekunde eine Zeile mit Zustand, Soll/Ist-Tempo, Steigung und
Distanz. Nach `--duration` Sekunden oder bei Strg+C: STOP und Trennen. Ohne `--duration` läuft der Befehl
bis Strg+C. Tempo und Steigung werden vor dem Verbinden geprüft; Unzulässiges wird nicht gesendet.

### `train`

`myrun-training [--sim] train --user ID --workout ID [--yes]` führt ein Workout aus der Bibliothek für einen
Nutzer aus (Nutzer und Workouts: `users`, `workouts`). Ablauf: Workout für den Nutzer auflösen, verbinden,
Laufband vorbereiten, Zusammenfassung (Schritte, Dauer, höchstes Tempo; Hinweis, wenn Tempi durch die Grenzen
begrenzt werden), Sicherheitshinweis, Bestätigung mit `ja` (`--yes` nur für
Skripte/Tests), START. Danach jede Sekunde eine Statuszeile: Trainingszeit, Zustand, Schritt n/m mit Label,
Rest (Zeit bzw. Meter), Soll-Tempo (mit Pace), Ist-Tempo, Steigung, Distanz und aktive Alarme. Hinweise
(z. B. „Tempo auf Maximum begrenzt“) und Alarme werden zusätzlich als eigene Zeile ausgegeben.

Eingaben (Zeile + Enter):

| Eingabe | Wirkung |
|---|---|
| `p` | Pause (= STOP) bzw. Fortsetzen (wartet auf Stillstand, dann START, Sollwerte neu) |
| `n` | nächster Schritt (im letzten Schritt: Ende) |
| `+` / `-` | Tempo-Versatz ±0,5 km/h, **bis zum Trainingsende** (auch über Schrittwechsel) |
| `u` / `d` | Steigungs-Versatz ±0,5 %, bis zum Trainingsende |
| `r` | Versatz zurücksetzen (Tempo und Steigung) |
| `e` | ERG-Modus aus (sofort) bzw. an (Rückfrage, `ja` bestätigt; setzt Plan + Versatz). Aus: keine Tempo-/Steigungsbefehle, Steuerung über die Konsole, Aufzeichnung läuft weiter |
| `c` | Steuerung übernehmen (nur im Zustand „nur beobachten“; Rückfrage, `ja` bestätigt) |
| `h` | Hilfe |
| `s`, `stop` oder leere Zeile | **STOP** und Training beenden |

Strg+C und Ausnahmen führen ebenfalls zu STOP. Ende der Eingabe (EOF): an einem Terminal ebenfalls STOP;
läuft der Befehl ohne Terminal (Skript, Pipe, `< /dev/null`), bedeutet EOF nur „keine weiteren Eingaben“, das
Training läuft weiter (Strg+C/SIGINT stoppt). Jede Fehler- und Abbruchlage (Hardwarefehler, Sicherheitsschlüssel,
Verbindungsverlust, veralteter Status, Ausnahme) führt zu STOP und zur gespeicherten Historie. Nach einem
Verbindungsverlust gilt `on_reconnect` (siehe unten): kurze Trennung bei laufendem Band – das Training läuft weiter;
länger – „nur beobachten“ (`c` = Steuerung übernehmen); Band steht – pausiert, Fortsetzen mit `p`.
Zustände und Reaktionen im Detail: [ENGINE.md](ENGINE.md).

Rückgabewerte zusätzlich zur Tabelle unten: 0 auch bei vom Nutzer beendetem Training (`s`); 5 bei einem
abgebrochenen Training (Fehler, Sicherheitsschlüssel, abgelehnte Befehle); 6, wenn der STOP nicht bestätigt
wurde oder die Wiederverbindung scheiterte; 130 bei Strg+C bzw. EOF am Terminal.

### `hr` und `stability` (Phase 4)

`hr scan` listet Geräte mit Heart Rate Service (0x180D). `hr monitor --address ADR [--seconds N]` zeigt je
Sekunde den Wert, Sensorkontakt und Verbindungsereignisse (ohne `--seconds` bis Strg+C; mit `--sim` ist die
Adresse optional). `stability` verbindet Laufband (nur `prepare()`, kein START, keine Tempo-/Steigungsbefehle)
und HF-Gurt, fragt alle `--interval` Sekunden (Standard 2) `@STATUS#` ab und schreibt CSV, JSON und Text nach
`--output-dir` (Standard `<data_dir>/stability/`). Anleitung und Bewertung: [HF.md](HF.md).
`train` verbindet automatisch den am Nutzer hinterlegten Gurt und zeigt `HF …` in der Statuszeile.

### `fit` und `garmin` (Phase 5)

Details, Sicherheit und Ablauf: [GARMIN.md](GARMIN.md). **`train` erzeugt am Ende automatisch `activity.fit`** im
Historienordner (Meldung „FIT-Datei: …“). Ist am Nutzer `garmin.upload_enabled` gesetzt (Weboberfläche) und ein
Token vorhanden, lädt `train` danach im Hintergrund hoch und wartet bis zu 3 Minuten auf das Ergebnis
(„Garmin-Upload: hochgeladen / bereits vorhanden / fehlgeschlagen / übersprungen“); das Band ist da längst gestoppt.

| Aufruf | Wirkung |
|---|---|
| `fit export --user ID [--garmin] LAUF_ID` | `activity.fit` aus der Historie (neu) erzeugen; mit `--garmin` zusätzlich `activity_garmin.fit` (Fit File Faker, Gerät/Seriennummer aus dem Profil) |
| `garmin login --user ID [--email ADR]` | fragt E-Mail (falls nicht angegeben) und Passwort (`getpass`, ohne Echo, nie als Argument), danach bei Bedarf den MFA-Code; gespeichert wird nur das Token (`<data_dir>/secrets/ID/garmin/`, 700/600) |
| `garmin upload --user ID LAUF_ID` | Lauf hochladen und auf das Ergebnis warten (0 bei hochgeladen/bereits vorhanden, 3 bei Fehler, 2 bei fehlender Anmeldung/ungültiger Lauf) |
| `garmin status --user ID` | „hinterlegt“/„nicht hinterlegt“, Auto-Upload, Gerät, Seriennummer, Pakete |
| `garmin logout --user ID` | Token löschen |
| `garmin devices [--all]` | Geräteliste aus Fit File Faker (Produktnummer, Name, Kategorie) |

`fit-file-faker` und `garminconnect` brauchen Python ≥ 3.12 (`pip install 'myrun_training[garmin]'`).

### `history`

| Aufruf | Wirkung |
|---|---|
| `history list --user ID` | Trainings des Nutzers, neueste zuerst (Lauf-ID, Start in Ortszeit, Workout, Ergebnis, Dauer, Distanz) |
| `history show --user ID LAUF_ID` | Zusammenfassung: Ergebnis und Grund, Trainingszeit, Pausen, Distanz, Runden je Schritt, Alarme, neue Fehlerspeicher-Einträge |

Ablage der Dateien: [ENGINE.md](ENGINE.md), Abschnitt „Historie“.

### `badges`

| Aufruf | Wirkung |
|---|---|
| `badges list --user ID` | Abdeckung des Wegenetzes je Kurs und alle Abzeichen (erhaltene mit Datum, Lauf und Anzahl; die Gummiente erst nach dem Fund) |
| `badges rebuild --user ID` | Wege-Karte aus allen gespeicherten Läufen neu berechnen; Abzeichen werden nur hinzugefügt, nie entfernt (C4, idempotent), danach wie `list` |

Reine Auswertung der Historie (H14, [3D.md](3D.md#h14--schatzkarte-abzeichen-goldene-truhe)); keine Befehle ans Laufband.

### Rückgabewerte

| Wert | Bedeutung |
|---|---|
| 0 | ok |
| 1 | nicht bestätigt (kein START) |
| 2 | Argument-, Konfigurations- oder Verbindungsproblem |
| 3 | interner oder BLE-Fehler |
| 4 | START nicht erlaubt (Gerät nicht in `QSWaitForStart*`) |
| 5 | Hardwarefehler gemeldet oder Befehl abgelehnt |
| 6 | STOP nicht bestätigt bzw. Verbindung nicht wiederhergestellt – Band physisch prüfen |
| 130 | Abbruch durch Strg+C (nach vorherigem STOP) |

## Simulator

`--sim` ersetzt nur den bleak-Client durch ein simuliertes MyRun (`SimulatedMyRunDevice`); der gesamte
Code darüber läuft unverändert. Das Gerät antwortet im echten Format auf `@STATUS#`, `@RERRORLOG#`,
`@FWVER#`, `@RENC#`, `@DUMPIO#` und die Setup-Befehle, quittiert FTMS-Befehle (`80 <op> <ergebnis>`),
sendet 0x2ACD/0x2ADA-Notifications und kennt den Zustandsautomaten `QSWaitForStartRC` → `QSRunningRC` →
`QSStoppingRC`. START lässt das Band mit 1,2 km/h anlaufen, Beschleunigung ca. 1 km/h je Sekunde, Steigung
ca. 0,5 %/s. Einstellbare Fehler (in Tests): Verbindungsabbruch (`inject_disconnect`, `allow_reconnect`),
Hardwarefehler (`inject_hardware_fault`), abgelehnter STOP (`reject_next_stop`). `--sim` startet außerdem
einen simulierten HF-Gurt (`SimulatedHrDevice`, Adresse `SIM-HR-00-01`), dessen HF dem Tempo folgt
(70 + 9 × km/h mit Trägheit).

```bash
myrun-training --sim status
myrun-training --sim run --speed 2.5 --duration 5 --yes
myrun-training --sim --time-scale 20 console
```

## Verhalten bei Verbindungsverlust

Entscheidung des Nutzers vom 29.11.2026 (siehe [PLAN.md](PLAN.md), Abschnitt 7 und [SICHERHEIT.md](SICHERHEIT.md)):
Ein harter STOP mitten im Lauf gilt als gefährlicher als Weiterlaufen. `[treadmill] on_reconnect` =
`resume_if_short` (Standard) | `listen_only` | `stop` (altes Verhalten), `resume_window_s` = 1 bis 30 (Standard 10).

1. Ereignis `connection_lost`, automatische Wiederverbindung bis `reconnect_timeout_s` (Standard 30 s).
2. Nach der Wiederverbindung: FTMS-Init, Setup, Status; Ereignis `reconnected` mit `disconnected_s`, `belt_running`,
   `state`, `fault`, `stop_pending_sent`. **Kein automatischer STOP** mehr (außer bei `on_reconnect = "stop"`: dann
   bei laufendem Band STOP, Ereignis `auto_stop`). Ein **während der Trennung angeforderter STOP wird immer
   gesendet**; aufgestaute Befehle werden nie nachgeholt. Das Training reagiert wie in [ENGINE.md](ENGINE.md) beschrieben.
3. Gelingt die Wiederverbindung nicht innerhalb von `reconnect_timeout_s`, meldet die Software einmal
   `reconnect_failed` (**ALARM** in der Konsole). Solange keine Verbindung besteht, kann sie nichts am
   Band ändern: **Not-Stopp-Schlüssel ziehen** bzw. das Band physisch stoppen. Die Software **versucht im
   Hintergrund weiter** (alle 5 s), bis `disconnect()` bzw. Programmende. Gelingt es später, läuft derselbe
   Ablauf wie in Punkt 2 (Init, Status, `reconnected`; bei `on_reconnect = "stop"` und laufendem Band `auto_stop` und STOP).
   `run` wartet in dem Fall auch nach Ablauf der Dauer auf die Wiederverbindung (Strg+C beendet).

### Beenden ohne Verbindung

Wird `run`, `console` oder `train` beendet (Dauer erreicht, Strg+C, Ende des Trainings), während keine
Verbindung besteht und das Band noch laufen könnte, trennt die Software **nicht** sofort: Sie meldet „Keine
Verbindung – warte auf Wiederverbindung, um STOP zu senden“ und lässt die Wiederverbindungsversuche weiterlaufen.
Der angeforderte STOP wird nach der Wiederverbindung von der Laufband-Schicht immer gesendet, die CLI sendet bei
Bedarf noch einmal STOP und trennt erst dann. Ein **weiteres Strg+C** beendet trotzdem (Rückgabewert 6, **dann
Not-Stopp-Schlüssel ziehen**).

### Veralteter Status (`status_stale`)

Bei bestehender Verbindung, aber ausbleibenden oder unbrauchbaren `@STATUS#`-Antworten (z. B. hängender
Textkanal) meldet die Software `status_stale` (ALARM), sobald der letzte gültige Status älter als
`status_stale_s` (Standard 15 s) bzw. 3 × `status_interval_s` ist (das Größere gilt); einmal je Episode. Kommen wieder gültige Antworten, folgt
`status_ok`. Das Alter steht als `status_age_s` in der Telemetrie (`None`, solange noch nie ein Status
vorlag). STOP bleibt möglich, weil der FTMS-Kanal unabhängig vom Textkanal arbeitet. Das Ereignis ist die
Grundlage für die Reaktion der Training-Engine (Standard `on_status_stale = "observe"`: „nur beobachten“ statt
STOP, [ENGINE.md](ENGINE.md)); die CLI gibt es nur aus.

Was das Band bei einem Abbruch selbst tut, klärt der [Phase-0-Test](PHASE0_BLE_ABBRUCHTEST.md).
