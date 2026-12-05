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
| Steigung nur bei laufendem Band | sonst abgelehnt; vor STOP auf 0 % | unten |
| START nur im Zustand QSWaitForStart* und nach Bestätigung | kein Anlaufen aus unklarem Zustand | unten |
| STOP hat Vorrang | unabhängig vom Textkanal, nie hinter anderen Befehlen | unten |
| Wettlauf START/STOP | nach angefordertem STOP kein START/Tempo/Steigung mehr | unten |
| Verbindungsverlust | kurz: weiter; lang: nur beobachten; Band steht: Pause; angeforderter STOP wird immer gesendet | unten |
| Veralteter Status | nach 15 s ohne Status nur beobachten, Popup mit STOP (kein automatischer STOP); Status binnen 15 s zurück: Steuerung wird automatisch übernommen | unten |
| Hardwarefehler, Sicherheitsschlüssel | Abbruch | unten |
| Verbindung nur beim Training | Band verbindet im Schritt „Gerät" (Rückfall: bei „Start"), trennt nach 5 min ohne Start bzw. ca. 30 s nach Trainingsende; nie automatisch (auch nicht nach Absturz) | unten |
| Dienststart (nur `connect_on_start = true`) | laufendes Band wird nur beobachtet, ruhiger Hinweis mit STOP-Knopf (kein Alarmton) | unten |
| Laute Alarme | nur bei aktivem Training in der App; sonst ruhig (Stufe Hinweis, kein Ton/Blinken) | unten |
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

## Rolle und fremde Sensoren

Die Rollen-Whitelist ist getrennt von der MyRun-Whitelist: FTMS `0x00`, `0x05`, `0x11`, `0x07`
und `0x08 02`. Die Verbindung sendet keinen Steuerbefehl; vor einem Befehl muss die Steuerung
aktiviert sein und der Treiber prüft Grenzen sowie Bestätigungen. Die Rad-Engine begrenzt die Leistung nur auf den von der Rolle gemeldeten Bereich (keine Nutzer-/globale Leistungsgrenze, Entscheidung 04.12.2026) und die Steigung durch
Konfigurations-, gegebenenfalls Nutzer- und Gerätewerte. Rampen begrenzen Änderungen auf 10 W/s
bzw. 0,5 Prozentpunkte/s. Bei ERG aus wird durch Trennen und passives Wiederverbinden die
Steuersitzung aufgegeben; danach werden keine Rollensteuerbefehle gesendet. Cycling Power, CSC und HF werden nur
gelesen. Details und Grenzen: [RAD.md](RAD.md).

## Prüfsumme der Textantworten

Jede Antwort des Textkanals hat die Form `!CMD:<Nutzdaten><ddd>[\r\n]#`. `<ddd>` ist die **Summe der Bytes der
Nutzdaten** (alles zwischen `CMD:` und den drei Ziffern, einschließlich innerer `\r\n`) **modulo 256**, dreistellig.
Beispiel: `!RJSK_EN:OK154` → `ord('O') + ord('K') = 154`. Bei `@STATUS#` sind die letzten drei Ziffern von
`Info:000018` die Prüfsumme (018); bei `@FWVER#` sind es die letzten drei Ziffern der Version (`WFW0699_BA30.35`,
Prüfsumme 167). `!CMD:ERROR` (unbekannter Befehl) hat keine Prüfsumme.

**Beleg:** Die Formel stimmt für alle 111 Antworten in den Beispiel-Logs von myrun_diagnostics (`docs/beispiel_logs/`:
STATUS, RERRORLOG, DUMPIO, FWVER, RENC, RPWM, DISABLE_PACE, SSIUNITS, RJSK_EN, LJSK_EN).

**Anlass:** Im ersten Training am echten Gerät (29.11.2026) sprang die gemessene Steigung in 8 einzelnen Sekunden auf
49,0/50,0 statt 4,9/5,0; in der Antwort fehlte der Dezimalpunkt. Dasselbe wäre beim Tempo möglich („120“ statt „12.0“).

**Verhalten** (`protocol.frame_checksum_ok`, `MyRunTreadmill._text_cmd`):

- Falsche Prüfsumme → die Antwort wird **verworfen** (`CorruptReply`), nie ausgewertet. Sie zählt wie eine fehlende
  Antwort: Die Statusschleife wertet den Zyklus als Fehlschlag und liest im nächsten neu; das Alter des letzten
  gültigen Status (`status_age_s`) wächst weiter. Befehle, die einen frischen Status brauchen (`START`,
  Bandprüfung, Wiederverbindung, Vorbereitung), lesen nach einer beschädigten Antwort **einmal sofort erneut**;
  danach folgt der Fehler.
- Antworten ohne Prüfsumme (`:ERROR`) werden wie bisher angenommen.
- Der Zähler `corrupt_replies` (Telemetrie) zählt verworfene Antworten seit Dienststart; die WARN-Meldung im Log
  erscheint höchstens alle 30 s, die rohe Antwort steht im DEBUG-Log.
- **Zweite Verteidigungslinie:** `parse_status` übernimmt Tempo (`SpeedSet`, `MeasSpeed`) nur im Bereich 0–30 km/h und
  Steigung (`Gradient`, `LastADCMeasGradient`) nur im Bereich -5–20 %; sonst wird das Feld ignoriert (Log-Hinweis).
  Die Höhenberechnung (`elevation.py`, FIT und Zusammenfassung) ersetzt zusätzlich Steigungen außerhalb -5–20 % und
  Sprünge von mehr als 8 %-Punkten innerhalb von höchstens 2 s durch den letzten gültigen Wert.
- Der FTMS-Kanal (STOP, START, Tempo, Steigung) hat keine solche Prüfsumme und bleibt unverändert.

## Grenzen für Tempo und Steigung

Jeder Tempo- und Steigungsbefehl – aus Workout, manuellem ±, Kommandozeile oder API – läuft **serverseitig** durch
den `SafetyGuard` ([CLI.md](CLI.md), [WEB_API.md](WEB_API.md)). Die Weboberfläche zeigt die Grenzen nur an; sie
umgehen lässt sich nicht, indem man die Oberfläche manipuliert.

- **Wirksames Tempo-Maximum = Minimum aus** globalem `max_speed_kmh` (Standard 20), Nutzergrenze am Profil. Die frühere
  Phase-0-Sperre (3 km/h) gibt es nicht mehr.
- **Steigung:** Minimum aus globalem `max_incline_pct` (Standard 12) und Nutzergrenze.
- Zu hohe Werte werden auf die Grenze **begrenzt** und gemeldet („Tempo … auf Maximum … begrenzt (<Quelle: global oder Nutzer>)“).
  Ein Tempo unter dem Mindesttempo (Standard 0,8 km/h) oder negativ wird abgelehnt – zum Anhalten dient STOP.
- Nicht endliche Zahlen (NaN, unendlich) werden abgelehnt; die Konfiguration selbst wird beim Start auf
  Plausibilität geprüft (z. B. Tempo höchstens 25 km/h, Steigung höchstens 15 %).
- Das **Soll** auf der Live-Seite wird bereits auf die Grenze gekappt angezeigt; ein Handversatz bezieht sich auf
  das gekappte Plantempo.

### Keine pauschale Tempo-Sperre mehr (Phase-0-Sperre entfernt)

Die frühere Phase-0-Sperre (Tempo höchstens 3 km/h bis zur Auswertung des BLE-Abbruchtests) wurde auf ausdrücklichen
Wunsch des Nutzers am 01.12.2026 entfernt. Die Grenzen bleiben verbindlich und serverseitig erzwungen: globales
`max_speed_kmh` / `max_incline_pct` und die Nutzergrenzen. Ältere Konfigurationsdateien mit `phase0_lock` oder
`phase0_max_speed_kmh` werden weiter geladen; die Schlüssel werden ignoriert (einmal Hinweis im Log).

**Empfehlung bis zum Abbruchtest:** Es ist nicht bekannt, was das Band bei einem Verbindungsabbruch tut. Deshalb im
Nutzerprofil eine vorsichtige Nutzergrenze setzen und erst nach dem Test ([PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md))
schrittweise erhöhen. Die Läufererkennung des Bandes greift womöglich nur ab 3 km/h (siehe „Verbindungsverlust“ unten):
bei kleinem Tempo stoppt ein leeres Band dann nicht von selbst.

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
  **gestartet** (START). Ein bereits laufendes Band darf dagegen nach kurzer Trennung weiterlaufen (siehe
  „Verbindungsverlust“); nach einem Halt des Bandes geht es nur durch den Nutzer weiter.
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

## Verbindungsverlust

**Entscheidung des Nutzers (29.11.2026):** Ein harter STOP mitten im Lauf gilt als gefährlicher als Weiterlaufen.
Ab 3 km/h stoppt das MyRun ohnehin nach einigen Sekunden, wenn niemand mehr auf dem Band läuft (Läufererkennung,
Schwelle 3,0 km/h laut myrun_diagnostics). Die Software stoppt deshalb nach einer Wiederverbindung nicht mehr von
sich aus. Vorbild teilweise qdomyos-zwift (schnelle Wiederverbindung, Setup neu, Training läuft weiter),
**ohne** dessen Nachholen aufgestauter Befehle ([QZ_KANAELE.md](QZ_KANAELE.md)).

**Wichtig:** Die Läufererkennung greift erst ab 3,0 km/h. Bei Tempo unter 3 km/h stoppt ein
leeres Band womöglich **nicht** von selbst. Der Not-Stopp-Schlüssel bleibt die eigentliche Sicherung.

Konfiguration `[treadmill] on_reconnect` (Standard `resume_if_short`) und `resume_window_s` (Standard 10, erlaubt
1 bis 30):

| Lage nach der Wiederverbindung | Reaktion |
|---|---|
| Hardwarefehler gemeldet | Abbruch (STOP) wie bisher |
| Während der Trennung wurde ein STOP angefordert | **STOP wird immer gesendet**, unabhängig von der Richtlinie; Training endet bzw. bleibt pausiert |
| Band steht (nicht mehr `QSRunning*`, Ist-Tempo ≤ 0,2 km/h) | Training **pausiert**; Fortsetzen über START (Bedienung, Bestätigung) |
| Richtlinie `stop` | altes Verhalten: Laufband-Schicht sendet STOP, Training pausiert |
| Band läuft, `resume_if_short`, Trennung ≤ `resume_window_s` | Training **läuft weiter**: Trennungsdauer zählt zur Trainingszeit, aktuelle Soll-Werte werden neu gesendet, Warnung „Verbindung nach X s wiederhergestellt – Training läuft weiter“ |
| Band läuft, sonst (länger, oder Richtlinie `listen_only`) | **nur beobachten** (`listen_only`): keine Tempo-/Steigungsbefehle, Aufzeichnung läuft weiter (ohne eigene Runde, Entscheidung des Nutzers 05.12.2026; im FIT zählt `listen_only` wie `running`), Schrittfortschritt eingefroren, Popup „Steuerung übernehmen“ / „STOP / Pause (Training pausieren)“, kritischer Alarm mit Warnton |

Dazu gilt immer:

1. Bei Verbindungsverlust gibt es einen **kritischen Alarm mit Warnton** (Zustand `connection_lost`).
2. Die Software verbindet automatisch neu (bis `reconnect_timeout_s`, Standard 30 s). Nach der Wiederverbindung:
   FTMS-Init, Setup, Status.
3. **Aufgestaute Befehle werden nie nachgeholt.** Was während der Trennung scheiterte, bleibt gescheitert; es gibt
   keine Warteschlange. Nur der aktuelle Soll-Wert wird (bei Weiterlaufen) frisch gesendet.
4. Ein während der Trennung angeforderter **STOP wird nach der Wiederverbindung immer gesendet** (Merker in der
   Laufband-Schicht, auch wenn die Engine längst beendet ist).
5. „Steuerung übernehmen“ ist nur im Zustand „nur beobachten“ möglich, verlangt ein laufendes Band mit frischem
   Status und eine Bestätigung (`POST /api/training/take_control` mit `{"confirm": true}`; Kommandozeile: `c`, dann
   `ja`). Danach setzt das Workout am eingefrorenen Punkt fort. Steht das Band, wird stattdessen pausiert.
   Läuft das Band in „nur beobachten“ aus (Konsole, Läufer abgestiegen), wird das Training pausiert.
6. Gelingt die Wiederverbindung nicht, meldet sie einmal `reconnect_failed` (kritischer Alarm: **Band physisch
   prüfen, Not-Stopp-Schlüssel ziehen**) und **versucht im Hintergrund alle 5 s weiter**. Solange keine Verbindung
   besteht, kann die Software nichts am Band ändern.
7. Wird der Dienst oder die Kommandozeile beendet, während das Band laufen könnte und keine Verbindung besteht, wartet
   sie auf die Wiederverbindung, um STOP zu senden (Kommandozeile: ein zweites Strg+C beendet trotzdem, Rückgabewert 6,
   dann Not-Stopp-Schlüssel ziehen; Dienst: bis zu `reconnect_timeout_s`, danach Warnung im Log).

Das tatsächliche Verhalten des Bandes beim Abbruch ist noch nicht gemessen; die Beobachtungspunkte stehen in
[PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md).
Details: [CLI.md](CLI.md) (Abschnitt „Verhalten bei Verbindungsverlust“), [ENGINE.md](ENGINE.md).

## Veralteter Status und Fehlerzustände

- **Veralteter Status:** Kommen bei bestehender Verbindung keine gültigen `@STATUS#`-Antworten mehr
  (Alter über `[treadmill] status_stale_s`, Standard 15 s, mindestens 3 × `status_interval_s`; Entscheidung des Nutzers 05.12.2026), meldet die Software `status_stale` (kritischer Alarm).
  Nach Entscheidung des Nutzers (29.11.2026) wird im laufenden Training **nicht mehr automatisch gestoppt**:
  Standard `[treadmill] on_status_stale = "observe"` schaltet in „nur beobachten“ (`listen_only`, Grund
  `status_stale`): keine Tempo-/Steigungsbefehle mehr, Schrittfortschritt eingefroren, Aufzeichnung soweit Daten
  da sind. Das Popup sagt „Das Laufband antwortet nicht auf Statusabfragen – es wird nicht mehr gesteuert.“ mit
  „Steuerung übernehmen“ (erst möglich, wenn wieder ein frischer Status vorliegt; `status_ok` hebt den Zustand
  **nicht** auf, sondern aktiviert nur den Knopf) und „STOP / Pause (Training pausieren)“ (der FTMS-Kanal arbeitet unabhängig
  vom Textkanal). **Automatisch fortsetzen (Entscheidung des Nutzers 05.12.2026):** Kommt der Status höchstens
  `[treadmill] stale_auto_resume_s` (Standard 15 s, Trainingszeit, gemessen ab dem Wechsel in „nur beobachten“)
  nach dem Alarm zurück, führt die Engine genau die Logik von „Steuerung übernehmen“ aus (frischer Status, Band läuft,
  kein Hardwarefehler; steht das Band, wird pausiert); schlägt sie fehl, bleibt es bei „nur beobachten“ mit Knopf. Danach
  wie bisher nur per Knopf; `stale_auto_resume_s = 0` schaltet es ab. `on_status_stale = "stop"` stellt das alte Verhalten her (Watchdog-STOP, Zustand pausiert).
  Beim Fortsetzen (`resuming`) bleibt es beim Watchdog-STOP.
- **Hardwarefehler** (`QSHardwareFault`) und **gezogener Sicherheitsschlüssel:** sofort STOP, Training wird
  abgebrochen, Alarm. Neue Einträge im Fehlerspeicher stehen danach in der Historie.
- **Abgelehnte Befehle:** Lehnt das Gerät drei Tempo-/Steigungsbefehle in Folge ab, bricht die Engine mit STOP ab.
- **STOP nicht bestätigt:** Alarm „Band physisch prüfen“; bei der Pause Abbruch.
- **Unerwartete Ausnahme** in der Trainingsschleife: STOP, Abbruch, Fehler im Log.

Tabelle aller Reaktionen: [ENGINE.md](ENGINE.md).

## Verbindung nur beim Training

**Entscheidung des Nutzers (03.12.2026), streng:** Das Laufband verbindet sich **nur für ein Training**: im Schritt „Gerät“ vor
dem Start (`POST /api/training/connect`, nicht beim Laden), als Rückfall beim Druck auf „Start“ (`POST /api/training/start`), und wird
nach 5 min ohne Start bzw. ca. 30 s nach Trainingsende wieder getrennt. Auch nach einem Absturz
oder Watchdog-Neustart des Dienstes verbindet er sich **nicht** von selbst (`[treadmill] connect_on_start = false`, Standard;
`true` stellt das alte Verhalten her, siehe nächster Abschnitt).

- **Schritt „Gerät“:** `POST /api/training/connect` verbindet für das geladene Training (nur im Zustand „bereit“) und führt
  dieselbe Vorbereitung und dieselben Fehlerwege aus wie der Start (gemeinsame Funktion `ensure_band_ready`): 503/409, bei Misserfolg
  sauber getrennt, STOP während des Verbindens bricht ab. Es wird **kein START** gesendet. Startet danach kein Training, trennt
  der Dienst nach `prestart_disconnect_s` (Standard 300 s, 30 bis 1800) **ohne STOP**, aber nur, wenn keine Engine aktiv ist und
  das Band laut Status steht; läuft es (z. B. Konsole), bleibt die Verbindung und wird nach weiteren `prestart_disconnect_s` erneut
  geprüft. Ein Start hebt die Frist auf; ein anderes geladenes Training lässt sie weiterlaufen. Dasselbe gilt für das
  Verbinden von Hand unter **Einstellungen → Geräte** (Weiterleitung von `#/laufband`).
- **Start (Rückfall):** Ist das Band schon verbunden und vorbereitet, wird es nicht erneut verbunden. Sonst (Schritt „Gerät“
  übersprungen oder Verbindung inzwischen abgerissen) unter der Lebenszyklus-Sperre verbinden (Zeitlimit `connect_timeout_s`), FTMS-Init, Setup und Status lesen (nur
  belegte Befehle, wie früher beim Laden), dann die bestehenden Prüfungen und START (nur im Zustand `QSWaitForStart*`, nach
  Bestätigung). Misslingt das Verbinden oder ist das Band nicht startbereit: 503 bzw. 409 mit deutscher Meldung, **kein
  START**, die Verbindung wird sauber getrennt, das Training bleibt „bereit“. Löst jemand während des Verbindens STOP aus,
  wird nicht gestartet (Zähler `_stop_seq`).
- **Während des Trainings** ändert sich nichts: Verbindungsverlust, Wiederverbindung, `resume_if_short`, „nur beobachten“ und
  alle Alarme gelten wie oben beschrieben.
- **Ende:** Nach Trainingsende (fertig, abgebrochen, beendet und gespeichert) trennt der Dienst nach `idle_disconnect_s`
  (Standard 30 s) **ohne STOP**, aber nur, wenn inzwischen kein neues Training geladen/gestartet wurde, keine Engine aktiv ist
  und das Band laut Status steht. Läuft es noch (z. B. Bedienung an der Konsole) oder ist der Zustand unbekannt, bleibt die
  Verbindung und wird nach weiteren `idle_disconnect_s` erneut geprüft.
- **Ohne Training** verbindet nichts automatisch: Statusabfrage, Telemetrie und der Bereich **Einstellungen → Geräte** verbinden nie von selbst;
  bricht eine von Hand hergestellte Verbindung ab, wird sie nicht wiederhergestellt. „Nicht verbunden“ ist der Normalzustand
  und wird neutral angezeigt („Laufband: verbindet beim Start“, kein roter Alarm, kein Ton); im aktiven Training bleibt „Band
  getrennt“ rot/sichtbar.
- **STOP ohne Verbindung:** Ein vom Nutzer gedrückter STOP (`/api/stop`, `/api/training/stop`) verbindet bei Bedarf und sendet
  STOP (bewusste Nutzeraktion, kein automatisches Verbinden); danach wird wie oben getrennt. Gelingt das Verbinden nicht,
  erscheint „STOP NICHT bestätigt“ mit dem Hinweis auf den Not-Stopp-Schlüssel.
- **Folge nach einem Absturz mitten im Training:** Der neu gestartete Dienst weiß nichts vom laufenden Band und verbindet
  nicht. Das Band über die **Konsole** oder den **Not-Stopp-Schlüssel** anhalten oder die **STOP-Leiste der App** drücken
  (verbindet und sendet STOP). Die Läufererkennung des Bandes (ab 3 km/h) ersetzt das nicht. Wer das alte Verhalten
  (Dienststart verbindet, beobachtet ein laufendes Band) braucht, setzt `connect_on_start = true`.

## Dienststart und systemd-Watchdog

- **Beim Dienststart mit `connect_on_start = true`** (altes Verhalten; Standard ist seit 03.12.2026 `false`, siehe oben; nach Absturz, Watchdog, Stromausfall, Update) weiß der neue Prozess
  nicht, ob das Band noch läuft. Im Hintergrund verbindet er (mit Vorrang), liest den Status – nie START. Läuft das Band, wird es nach
  Entscheidung des Nutzers (29.11.2026) **nicht mehr automatisch gestoppt** (Standard
  `[treadmill] on_service_start_running = "observe"`), sondern **nur beobachtet**: ruhiger Hinweis (Stufe `info`)
  `service_observe` („Band läuft (Ist X km/h) (Bedienung an der Konsole) – die App beobachtet nur.“), Popup mit „Band stoppen (STOP)“ und „Weiter beobachten“ (schließt nur das Popup). Steht
  das Band, verschwindet der Alarm. Ein Training laden geht erst, wenn das Band steht (409). Ist der Zustand nicht
  lesbar (Status nach Verbindung nicht abrufbar), gibt es **keinen vorsorglichen STOP** mehr, sondern den
  ruhigen Hinweis „Zustand des Bandes noch unbekannt (keine Verbindung). Vor dem Training Band prüfen.“ (ohne
  Popup); die Versuche laufen weiter. `on_service_start_running = "stop"` stellt das alte Verhalten her (STOP;
  Meldungen `restart_band_stopped`, `restart_stop_failed`, ebenfalls ruhig). `no_connection_on_start` („Laufband noch
  nicht verbunden – Verbindungsversuche laufen.“, ruhig, Versuche laufen weiter) bleibt.

  **Laute Alarme nur im aktiven Training (Entscheidung des Nutzers, 01.12.2026, ergänzt am selben Tag):** Ton,
  Blinken und rotes Alarm-Banner gibt es nur, wenn in der App ein Training aktiv gestartet wurde (Zustände
  `starting`, `running`, `pausing`, `paused`, `resuming`, `connection_lost`, `listen_only`, Beenden) und dabei Kontakt
  zum Band verloren geht bzw. Alarme in diesem Training auftreten (Verbindungsverlust, `status_stale`,
  `listen_only`, `stop_unconfirmed`, `fault`, …; unverändert). Ohne aktives Training sind `no_connection_on_start`,
  `service_observe` (beide Gründe), `restart_band_stopped`, `restart_stop_failed` sowie `status_stale`,
  `connection_lost`, `reconnect_failed`, `safety_key` (Schlüssel gezogen) und `fault` (Hardwarefehler) der Engine im Leerlauf (`idle`/`ready`/`finished`/`aborted`) nur ruhig
  (Stufe `info`, kein Ton, kein Blinken), auch wenn das Band nachweislich läuft: Jemand kann direkt an der Konsole
  trainieren. STOP (Leiste, Popup) bleibt immer verfügbar. Startet ein Training, gelten sofort wieder die lauten
  Regeln. Nur Darstellung: Befehle, SafetyGuard, Wiederverbindung, `on_service_start_running` und STOP sind unverändert. Die Dienst-Alarme des Dienststarts entstehen nur mit
  `[treadmill] connect_on_start = true`; die Darstellungsregel gilt immer. Tabelle: [INSTALLATION.md](INSTALLATION.md).
- **systemd-Watchdog:** Die Unit läuft als `Type=notify` mit `WatchdogSec=30`; der Dienst meldet alle 10 s
  `WATCHDOG=1` aus der Ereignisschleife. Hängt sie, startet systemd den Dienst neu, und der neue Dienststart greift (mit `connect_on_start = true`: beobachten; sonst verbindet er nicht von selbst).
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
