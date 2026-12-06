# Training-Engine (Phase 2b)

Die `TrainingEngine` (`src/myrun_training/engine/runner.py`) führt ein Workout aus. Sie läuft als
asyncio-Task unabhängig von Bedienoberflächen (CLI, später Weboberfläche). **Sie sendet nie selbst etwas
an BLE:** alle Tempo-, Steigungs-, START- und STOP-Befehle gehen über `MyRunTreadmill` und damit durch
Whitelist und SafetyGuard. Der Not-Stopp-Schlüssel bleibt die eigentliche Sicherung; ein Software-STOP
ersetzt nie den physischen Stopp.

## Zustandsautomat

| Zustand | Bedeutung | Erlaubte Bedienung |
|---|---|---|
| `idle` | nichts geladen bzw. Laufband nicht bereit | `load`, `prepare`, `stop` (sendet nur ein zusätzliches STOP) |
| `ready` | Workout und Nutzer geladen, Laufband vorbereitet – oder (Standard `connect_on_start = false`) geladen **ohne Bandkontakt**: `prepare(defer_band=True)`, `band_prepared = False`; die Web-API verbindet im Schritt „Gerät“ (`POST /api/training/connect`) bzw. als Rückfall beim Start und ruft `prepare_band()` auf | `start`, `prepare`, `load`, `stop` |
| `starting` | START gesendet, Band läuft an (Zeit zählt noch nicht) | `stop` (Abbruch, Schutz vor START/STOP-Rennen) |
| `running` | Training läuft, Trainingszeit zählt | `pause`, `skip`, `adjust_speed`, `adjust_incline`, `reset_offsets`, `set_erg`, `stop` |
| `pausing` | STOP für die Pause ist unterwegs | `stop` |
| `paused` | Band steht, Zeit angehalten | `resume`, `skip`, `finish`, `stop` (sendet STOP, bleibt `paused`) |
| `resuming` | wartet auf Stillstand (`QSWaitForStart*`), sendet START | `stop` |
| `connection_lost` | Verbindung weg, Zeit angehalten, Alarm | `stop` (ohne Verbindung nicht bestätigbar; der STOP wird nach der Wiederverbindung nachgeholt) |
| `listen_only` | „nur beobachten“: Band läuft, die Engine sendet **keine** Tempo-/Steigungsbefehle; Aufzeichnung läuft weiter, Schrittfortschritt eingefroren (Grund `reconnect_long` oder `status_stale`) | `take_control`, `pause` (= STOP, dann `paused`), `stop` |
| `finishing` | Ende läuft: STOP, Fehlerspeicher lesen, Historie speichern | – |
| `finished` / `aborted` | Ende (regulär / abgebrochen); Historie gespeichert | `load` für ein neues Training |

Bedienung im falschen Zustand wirft `EngineError` mit deutscher Meldung. Nutzer-STOP geht jederzeit.

**STOP = Pause (01.12.2026, `docs/auftraege/STOP_PAUSE_UND_ERG_GRENZE.md`):** `stop()` (REST `/api/stop`, `/api/training/stop`) sendet
sofort STOP (08 01) und führt bei aktivem Training in `paused`, nie ins Ende (`_stop_to_pause`):
`running`/`listen_only` -> `pause()` (nicht bestätigter STOP bleibt ein Abbruch `aborted`, Alarm `stop_unconfirmed`);
`pausing`/`paused` -> nur ein weiteres STOP, Zustand bleibt; `resuming` -> `paused` (`resume()` hält das Band gestoppt);
`connection_lost` -> STOP wird gemerkt (`stop_pending_sent`), Zustand bleibt, nach der Wiederverbindung `paused` (Alarm
`stop_unconfirmed` bis dahin); `starting` bleibt Abbruch (START/STOP-Rennen, `_stop_seq`). Ohne aktives Training (`idle`, `ready`):
reiner STOP. Das Ende gibt es nur über `finish()` (nur `paused`, Band steht, REST `POST /api/training/finish` mit `confirm`;
Snapshot `can_finish`): Ergebnis `aborted` („vom Nutzer beendet“) im normalen Workout, `finished` bei „Strecke ablaufen“.
Nach `finished`/`aborted` ist die Engine erst nach erneutem `load` wieder benutzbar.

## Pause = STOP/START

`pause()` sendet **STOP (FTMS 08 01)** – nur dieser Befehl ist belegt (myrun_diagnostics). Ein FTMS-Pause
(08 02) ist nicht belegt und wird nie gesendet (die Whitelist würde ihn ablehnen). Das Band läuft nach dem
STOP aus und geht in `QSWaitForStart*`. `resume()` wartet bis zu 30 s (Trainingszeit) auf diesen Zustand und
Ist-Tempo ≈ 0, sendet dann START (das Band läuft mit ca. 1,2 km/h an) und setzt das Soll-Tempo und die
Steigung des aktuellen Schritts neu. Die Pausenzeit zählt nicht in die Trainings- und Intervallzeit: Zeit
wird nur im Zustand `running` angerechnet; `summary.json` weist `elapsed_s` (Training) und `paused_s`
(Pausen und Anlauf) getrennt aus.

## Lange Pause: trennen, später beenden (06.12.2026)

Entscheidung des Nutzers: Ein pausiertes, nie beendetes Training (STOP-Knopf, Browser zu) soll das Gerät nicht stundenlang
verbunden halten. Die Engine merkt sich den Beginn der Pause (`paused_since`, Zähler `pause_episode`; jeder Wechsel aus
`paused` setzt zurück). Die Überwachung liegt im Dienst (`web/state.py`, `_pause_watch`):

- **Trennen** nach `pause_disconnect_s` (Laufband nur mit `connect_on_start = false`; Rolle immer): nur wenn die Engine
  weiter `paused` ist und das Band nachweislich steht (`_belt_standing()`, bei veraltetem Status zuvor `refresh_status`),
  sonst neue Prüfung nach derselben Zeit. Trennen ohne STOP über `drop_band()`. **Abgrenzung zum Verbindungsverlust:** zuerst
  wird `engine.link_released = True` gesetzt; `MyRunTreadmill.disconnect()` setzt `_closing`, daher gibt es weder
  `connection_lost` noch Wiederverbindungs-/Zuhör-Logik noch Alarm; die Rad-Engine ignoriert das fehlende Gerät in `paused`.
  Der Snapshot trägt `pause` (`disconnected`, `disconnect_in_s`, `finish_in_s`) und einen ruhigen Hinweis (`kind
  pause_disconnect`, Stufe `info`).
- **Fortsetzen** (`POST /api/training/resume`): verbindet zuerst (`connect_band()` + `prepare_band()`, in der Pause erlaubt,
  Fehlerspeicher-Basis bleibt; Rolle: `trainer_service.connect()`, die Rad-Engine fordert beim Start die Steuerung neu an), dann
  das normale `resume()`. Scheitert das Verbinden: 503/409, Training bleibt pausiert, nichts gesendet. Aufgestaute Befehle gibt es nie.
- **Automatisch beenden** nach `pause_auto_finish_s`: `finish(auto=True)`, derselbe Weg wie „Training beenden“, Grund
  „automatisch nach langer Pause beendet“ (nur in Historie/Log). Ist das Gerät gewollt getrennt, wird nur gespeichert (kein
  STOP, kein Alarm `stop_unconfirmed`, `stop_confirmed = true`: das Band stand vor dem Trennen nachweislich); sonst wie
  gewohnt mit STOP. Läuft das Band, wird nicht beendet und nach `pause_recheck_s` erneut geprüft.

## Schritte, Sollwerte, Bedienung

- **Zeit-Schritte** enden nach Trainingszeit, **Distanz-Schritte** nach Distanz seit Schrittbeginn.
- **Tempo:** konstant → einmal setzen; Rampe → höchstens alle `ramp_step_s` (5 s) und erst ab
  `ramp_min_delta_kmh` (0,1 km/h) Änderung neu setzen; `hold` → nichts senden (das Plantempo des
  vorherigen Schritts, ohne Handversatz, bleibt Grundlage).
- **Steigung:** wird erst gesendet, wenn das Band läuft (Zustand `QSRunning*`, Ist-Tempo > 0,2 km/h);
  lehnt die Laufband-Schicht ab (`InclineNotAllowed`), versucht es der nächste Tick erneut. Beim Ende sendet
  `treadmill.stop()` nur STOP, die Steigung bleibt.
- **Handversatz** (`adjust_speed_pct` ±5 % (UI und CLI, wie beim Rad), `adjust_speed` ±km/h additiv (API
  `speed_delta_kmh`), `adjust_incline` ±0,5 % additiv, Quelle App/CLI/Konsole): ein **globaler Versatz bis zum
  Trainingsende**. Er bleibt über Schrittwechsel und `skip` erhalten. **Zwei getrennte Tempo-Versätze:** `_off_speed_pct`
  (−50 … +50 %, nur durch die %-Schritte) und `_off_speed` (km/h, durch den km/h-Weg und die Konsole). Soll =
  Plan (durch die Grenzen gekappt) × (1 + Prozent/100) + km/h-Versatz, z. B. +5 % → 10 → 10,5 und im Folgeschritt
  16 → 16,8. Das Ergebnis läuft durch Guard und Grenzen (Mindesttempo 0,8 km/h, Steigung ≥ 0, Nutzer-, globale
  Grenze). Wird begrenzt, wird der gerade verstellte Versatz (bei %-Schritt der Prozentwert, bei km/h-Schritt der
  km/h-Wert) aus dem tatsächlich gesendeten Wert zurückgerechnet (kein „Aufziehen“). Schritte ohne
  Soll-Tempo (halten ohne Basis) lehnen das Verstellen ab. Nach Pause/Fortsetzen und ERG an wird Plan × Faktor
  gesendet. Snapshot `manual_offsets`: `speed_pct` (1 Nachkommastelle), `speed_kmh` (km/h-Versatz), `incline_pct`. `reset_offsets("speed"|"incline"|"all")` setzt ihn zurück und sendet den Plan-Sollwert. Jede
  Änderung steht mit Quelle als Ereignis `offset` in der Historie. Bei ERG aus sind `adjust_*` gesperrt.
- **Konsole des Laufbands** (Rückmeldung 29.11.2026): Meldet das Gerät einen neuen Sollwert (Machine Status 0x2ADA
  `05`/`06` oder Treadmill Data 0x2ACD), der **nicht von uns stammt**, wird er zum Versatz: neuer km/h-Versatz =
  gemeldeter Sollwert − gekapptes Plan-Soll × Faktor (der %-Versatz bleibt; Ist = Konsolenwert), ab dann bis zum Trainingsende. Die Erkennung sitzt in
  `MyRunTreadmill._note_reported` (Ereignis `console_setpoint`); die Engine wertet es nur im Zustand `running`
  mit ERG an aus. Eigene Befehle sind ausgeschlossen: (1) während eines eigenen Tempo-/Steigungs-/START-/STOP-
  Befehls und `1,5 s` danach (Quittung, mit time_scale verkürzt) gilt jede Meldung nur als Basis; (2) es zählt nur
  eine **Änderung** gegenüber der letzten Meldung (die 1-Hz-Wiederholung in 0x2ACD und die doppelte Meldung
  über beide Wege lösen nichts aus); (3) der Wert muss um ≥ 0,05 km/h bzw. ≥ 0,1 % vom letzten bestätigten
  eigenen Sollwert abweichen; (4) nach START/STOP und neuer Verbindung gibt es keinen eigenen Sollwert zum
  Vergleichen. Die Engine kämpft den Wert nicht zurück. Liegt er über der Grenze, wird sofort auf die Grenze
  gekappt gesendet (Hinweis „über der Grenze … wird begrenzt“). Hinweis in der Oberfläche: „Konsole: Tempo
  10,40 km/h → Versatz +0,40 km/h bis Trainingsende“. Ob das MyRun im Zustand `QSRunningRC` Konsoleneingaben
  annimmt und was es meldet, ist am Gerät zu prüfen.
- **ERG-Modus** (`set_erg`, Snapshot `erg_enabled`): aus = die Engine sendet keine Tempo-/Steigungsbefehle
  mehr; der Plan läuft weiter (Schritte wechseln nach Zeit/Distanz), die Aufzeichnung läuft, Konsoleneingaben
  werden nicht zum Versatz. An (nur mit Bestätigung; Snapshot `erg_resume` zeigt vorab die Sollwerte) = aktueller
  Schritt, Plan + Versatz wird sofort gesendet. Pause/Fortsetzen, STOP, Sicherheitsreaktionen und
  Verbindungsverlust-Logik gelten unverändert; nach einer Wiederverbindung bleibt ERG aus, wenn es aus war.
  **Einzige Ausnahme bei ERG aus (01.12.2026):** Liegt das an der Konsole eingestellte Tempo (`speed_set`) über der wirksamen
  Grenze (Nutzer, global), setzt `_cap_only` es per 0x02 auf die Grenze (Hinweis, nur `running` und laufendes Band,
  höchstens alle 3 s Engine-Zeit); sonst sendet ERG aus nichts. `listen_only` sendet weiterhin nichts.
  „Steuerung übernehmen“ (`listen_only`) schaltet ERG an. Zeiträume mit ERG aus stehen als Ereignisse
  (`erg`) und in `summary.json` unter `erg_off_periods`.
- **Begrenzung** (z. B. Nutzergrenze 8 km/h) meldet das Laufband als Ereignis `limited`; die Engine zeigt
  es als Hinweis im Snapshot, das Training läuft weiter.
- Lehnt das Gerät drei Tempo-/Steigungsbefehle in Folge ab, bricht die Engine mit STOP ab.

## Sicherheitsreaktionen je Ereignis

| Ereignis des Laufbands | Reaktion der Engine |
|---|---|
| `fault` (Hardwarefehler) | sofort `treadmill.stop()`, Zustand `aborted`, Alarm |
| `safety_key` | `aborted`, Alarm „Sicherheitsschlüssel gezogen“ |
| `connection_lost` | Zustand `connection_lost`, Zeit angehalten, Alarm; im Zustand `starting`: Abbruch. Das Laufband verbindet sich selbst neu |
| `reconnected` | Entscheidung nach Richtlinie `on_reconnect`, siehe „Verhalten nach Wiederverbindung“ unten. Das Ereignis trägt `disconnected_s`, `belt_running`, `state`, `fault`, `stop_pending_sent` |
| `reconnect_failed` | Alarm bleibt aktiv („Band physisch prüfen, Not-Stopp-Schlüssel“); die Wiederverbindungsversuche laufen weiter |
| `status_stale` | in `running`: Standard (`on_status_stale = "observe"`) **kein STOP**, sondern Zustand `listen_only` mit Grund `status_stale` (keine Befehle mehr, Schrittfortschritt eingefroren) und Alarm; mit `on_status_stale = "stop"` und in `resuming`: Watchdog – Zeit anhalten, `treadmill.stop()` (FTMS arbeitet unabhängig vom Textkanal), Zustand `paused`, Alarm |
| Alarmstufe im Leerlauf | `status_stale`, `connection_lost`, `reconnect_failed`, `safety_key`, `fault`, die in `idle`/`ready`/`finished`/`aborted` auftreten, erscheinen im Snapshot nur als ruhiger Hinweis (`level` `info`, sachlicher Text, kein Ton); gespeichert und aufgezeichnet bleibt die ursprüngliche Stufe. In `ACTIVE`-Zuständen (und beim Beenden) bleibt alles kritisch, auch nach einem Abbruch. Entscheidung des Nutzers, 01.12.2026 |
| `status_ok` | löscht den Alarm `status_stale`; ein Zustand `listen_only` (Grund `status_stale`) wird aufgehoben, wenn der Status höchstens `stale_auto_resume_s` (Standard 15 s, Trainingszeit seit dem Eintritt) nach dem Wechsel zurückkommt: dann läuft automatisch `take_control()` (bei Fehlschlag Warnung im Log, Zustand bleibt). Sonst bleibt `listen_only`, „Steuerung übernehmen“ wird wieder möglich (`can_take_control`). `status_stale` selbst kommt nach `status_stale_s` (Standard 15 s, mindestens 3 × `status_interval_s`). Entscheidung des Nutzers 05.12.2026 |
| `limited`, `auto_stop`, `stop_failed` | Hinweis bzw. Alarm im Snapshot |
| Ausnahme in der Engine-Schleife | `treadmill.stop()`, `aborted`, Fehler im Log und im Alarm |
| STOP nicht bestätigt (Pause, Ende) | Alarm `stop_unconfirmed`, bei der Pause Abbruch; die Historie vermerkt `stop_confirmed: false` |

Jedes Ende (`finished` und `aborted`) sendet STOP, liest – falls möglich – den Fehlerspeicher (neue Einträge
seit `prepare()` landen in der Historie) und speichert die Historie, auch nach Abbruch.

## Verhalten nach Wiederverbindung und „nur beobachten“

Entscheidung des Nutzers vom 29.11.2026 (Begründung: [SICHERHEIT.md](SICHERHEIT.md), Auftrag
[auftraege/VERBINDUNGSVERLUST.md](auftraege/VERBINDUNGSVERLUST.md)). Konfiguration `[treadmill] on_reconnect`
(`resume_if_short` Standard, `listen_only`, `stop`) und `resume_window_s` (1 bis 30, Standard 10).

Bei `reconnected` im Zustand `connection_lost` entscheidet die Engine der Reihe nach:

1. Fehler gemeldet oder Engine endet gerade: Abbruch wie bisher.
2. STOP wurde während der Trennung angefordert (`stop_pending_sent`) oder Richtlinie `stop` (altes Verhalten): `paused`.
3. Band läuft nicht (mehr): `paused` (Fortsetzen über START).
4. Band läuft, Richtlinie `resume_if_short`, `disconnected_s <= resume_window_s`, Zustand vor dem Verlust war
   `running`: **weiter `running`**. Die Trennungsdauer zählt zur Trainingszeit und zum Schrittfortschritt, die
   aktuellen Soll-Werte (Tempo inkl. Handversatz, Steigung) werden neu gesendet, Alarm
   `resumed_after_reconnect` (Warnung, verschwindet nach 15 s Trainingszeit), Eintrag in der Historie.
5. Band läuft sonst (Fenster überschritten, Richtlinie `listen_only`, Zustand vorher nicht `running`):
   **`listen_only`** mit Alarm `listen_only` (kritisch).

**Auto-Lap (freies Training):** Nur im Modus `_course_walk` (Strecke ablaufen / Freies Fahren) und bei aktivem
`user.auto_lap` schließt `_maybe_auto_lap()` (am Ende von `_account()`, gilt für Lauf und Rad, auch in `listen_only`) die offene
Runde, sobald die Distanz seit Rundenbeginn den Abstand (`run_km`/`bike_km`) erreicht, Ergebnis `Auto-Lap`, und beginnt sofort die
nächste mit demselben Schritt-Index („Runde N“). Höchstens eine Runde je Tick, nie eine Runde mit 0 m; kein Schrittwechsel, kein
`_gen`-Wechsel, keine Befehle an Band oder Rolle, ein Ereignis je Auto-Lap, kein Hinweis. Im Workout (kein `_course_walk`) greift es nie.

**`listen_only`:** keine Tempo-/Steigungsbefehle, `@STATUS#` wird weiter gelesen. Die Aufzeichnung läuft weiter
(Samples, Distanz, Trainingszeit inkl. der Trennungsdauer), der Schrittfortschritt ist eingefroren
(`_step_elapsed`; bei Distanz-Schritten wird der Startpunkt mitgeführt). Es gibt keine eigene Runde: die laufende
Runde läuft weiter (Entscheidung des Nutzers 05.12.2026, „Keine Extra-Runden“). Läuft das Band aus (`QSStopping*`/`QSWaitForStart*` oder
Ist-Tempo ≤ 0,2 km/h über drei Takte), wechselt die Engine nach `paused` mit Hinweis. Bricht die Verbindung erneut
ab, gilt wieder `connection_lost`; nach der Wiederverbindung läuft die Entscheidung erneut (Band läuft: wieder
`listen_only`).

- `take_control()` (nur aus `listen_only`, REST `POST /api/training/take_control` mit `{"confirm": true}`, CLI
  `c`): liest einen frischen Status; bei Grund `status_stale` zusätzlich erst möglich, wenn wieder ein gültiger
  Status vorliegt. Band läuft: Workout am eingefrorenen Schritt fortsetzen, Soll-Werte
  senden, Zustand `running`. Band steht: `paused` und `EngineError`. Hardwarefehler: `EngineError`.
- `stop()` aus `listen_only` sendet STOP und pausiert (`paused`, wie `pause()`); beendet wird über `finish()`.
- **Aufgestaute Befehle werden nie nachgeholt.** Ein während der Trennung angeforderter STOP wird nach der
  Wiederverbindung immer gesendet (Merker `_stop_pending` in `MyRunTreadmill`, unabhängig von der Richtlinie).
- Snapshot (zusätzlich): `state: "listen_only"`, `listen_reason` (`reconnect_long` | `status_stale`),
  `can_take_control`, `takeover` (`{speed: {kmh, pace}, incline_pct}`: Werte, die bei „Steuerung übernehmen“
  gesetzt würden), `reconnect` (`{disconnected_s, policy, window_s}`).
- Unverändert: Whitelist, SafetyGuard, `_stop_seq`-Prüfung vor dem Schreiben, Koordinator-Vorrang,
  Tempo-/Steigungsgrenzen. Der systemd-Watchdog (Neustart bei hängender Ereignisschleife) bleibt.

## Strecke ablaufen (Start per App, Tempo App oder Konsole)

Eigener Modus der Engine (`set_course_walk()`, Abschnitt „Strecke ablaufen“ in `runner.py`; Laden über
`POST /api/training/load_course`, Ende über `POST /api/training/finish`). Intern ist es ein offenes „Workout“ (ein Schritt,
Tempo `hold`, 1000 km Platzhalter-Distanz, Name „Strecke ablaufen: <Route>“) plus Kurs `island_terrain`; die Engine beendet
es nie von selbst (`_tick` überspringt Schrittende, `skip` und `adjust_speed` sind gesperrt, Tempo per App nur über `set_walk_speed`). Gewählt statt eines echten
Workouts, weil Historie, FIT, Geist und Aufzeichnung unverändert laufen und nur Start/Stop/Tempo-Logik abweicht.

- **Tempo per App (`set_walk_speed`, `POST /api/training/set_speed`):** `{"speed_kmh": 10|12|15}` (Schnellwahl) oder
  `{"delta_kmh": 0.5|-0.5}` oder `{"delta_pct": 5|-5}` (|x| ≤ 20; gegen `telemetry.speed_set_kmh`, sonst zuletzt
  gesendet; Prozent: neues Tempo = aktuelles × (1 ± x/100), auf 0,1 km/h kaufmännisch gerundet, mindestens 0,1 km/h
  Änderung in die gewünschte Richtung, z. B. 10 → 10,5 und 3,0 → 3,2; genau eines der drei Felder). Nur in diesem Modus, nur Zustand
  `running`, Band läuft, ERG an, sonst `EngineError` (HTTP 409) und kein Befehl; andere Werte 400/409. Gesendet wird ausschließlich
  `tm.set_speed` (0x02, SafetyGuard): über der wirksamen Grenze (Nutzer, global) wird gekappt mit Hinweis. Kein START,
  keine neue Befehlsart, kein Versatz; Konsolen-Tempo wird weiter übernommen (letzter Wert gilt), die Kappung im Tick bleibt.
- **Start per App (Nachtrag 01.12.2026):** Nach dem FTMS-Init ignoriert die Konsole die Starttaste (Gerätetest). Darum ist `start()`
  hier erlaubt und nutzt denselben Pfad wie Workouts (0x07 über `tm.start`/SafetyGuard, `starting` -> `running`); danach kein
  Tempo-Befehl (Starttempo des Geräts, Hinweis „Tempo per App oder Konsole einstellen“). `resume()` ebenfalls wie bei Workouts
  (warten bis Band steht, START), **ohne** Wiederherstellen des letzten Tempos. Läuft das Band schon (Start an der Konsole) oder
  meldet der START-Vorabtest `QSRunning*`, sendet `start()` kein 0x07 (der Beobachter `_cw_loop` beginnt); Start im Zustand
  `starting`/`running` ist ein No-op. Der Konsolen-Rückfall (`_cw_begin`/`_cw_follow`) bleibt.
- **Befehle der App:** START nur über `start()`/`resume()`, sonst Tempo nur wie vorstehend. Ausnahme: liegt das Konsolen-Tempo (`speed_set`) über der wirksamen
  Grenze (Nutzer, global, `_cap_speed`, höchstens alle 3 s; auch bei ERG aus), wird per 0x02 auf die Grenze gesetzt. Steigung nur über
  `_apply_targets` -> `set_incline` (SafetyGuard, nur bei laufendem Band). STOP (08 01): STOP-/Pause-Knopf, nach
  Verbindungsverlust und beim Ende.
- **Zustände:** `ready` (Hinweis „mit „Start“ das Band starten“) -> `starting` -> `running`; erkennt die Engine ein von der Konsole
  gestartetes Band, geht `ready` direkt nach `running` <-> `paused`, wenn der Gerätezustand nicht mehr `QSRunning*` ist bzw. das Ist-Tempo 3 Takte <= 0,2 km/h
  bleibt (ohne Befehl). Zurück nach `running` per `resume()` oder, wenn das Band an der Konsole wieder anläuft, nachdem es einmal stand (oder nach 10 Takten
  Weiterlauf trotz STOP).
- **STOP-Knopf:** `stop()` sendet STOP und pausiert, beendet nie (in diesem Modus ist auch ein nicht bestätigter STOP kein Abbruch: Alarm, Pause). Snapshot: bei offenem Workout `current_step.open = true`, `remaining_m`/`distance_m` leer (kein Platzhalter „noch 999967 m“); bei gewählter Netz-Route liefert `scene3d.route_progress` den Routenfortschritt (reine Anzeige).
- **Ende:** nur `finish()` (nur `paused`, Band steht, `confirm` in der API), Ergebnis `finished`, `summary.json` mit
  `course_walk: true`.
- Abgelehnte Steigungsbefehle brechen nicht ab (dreimal in Folge: keine weiteren Steigungsbefehle, Hinweis).
- Verbindungsverlust-Logik unverändert (`on_reconnect`, `listen_only`, STOP nach Wiederverbindung).
- Simulator: `POST /api/sim/console_belt` (`{"action": "start"|"stop", "speed_kmh"?, "works_after_init"?}`, nur `--sim`). Wie am Gerät ignoriert
  er den Konsolenstart nach dem FTMS-Init (`console_start_after_init=False`); `True` erlaubt ihn für Fallback-Tests.
- Snapshot `user.auto_3d_on_start` (Profilfeld, nur Anzeige in der Weboberfläche).
- Snapshot `user.bots` (Profilfeld `off|few|medium|many`, Mitläufer in der 3D-Ansicht, nur Anzeige).

## Distanzmessung

Distanz = Integral des Ist-Tempos (`MeasSpeed` aus `@STATUS#`) über die Trainingszeit; bei jedem neuen
`Distance`-Wert des Geräts (Meter, ganzzahlig) wird auf dessen Zuwachs korrigiert, das Gerät ist die
Referenz. Sinkt der Gerätewert (START setzt ihn zurück), beginnt die Zuwachsrechnung neu. Die Anzeige
(`distance_m`) wächst nur monoton.

## Snapshot und Aufzeichnung

`snapshot()` liefert ein JSON-fähiges Dict (Zustand, Nutzer, Workout, Schritt n/m, aktueller und nächster
Schritt mit Soll-Tempo/Pace, Rest, Fortschritt, Meldungen, Zeit, Distanz, Telemetrie, `hr` (bis Phase 4
`None`), Alarme, Hinweise, Profil, manuelle Versätze). `subscribe()` liefert eine Queue mit Snapshots
(ca. 1/s und bei Zustandswechsel). Der `Recorder` legt jede Sekunde (Engine-Zeit, auch in Pausen) ein Sample
an, führt Runden je Schritt (`Lap`) und eine Ereignisliste.

- **`workout_remaining`** (`{"s": float|null, "m": float|null, "basis": "time"|"distance"|"mixed", "approx": bool}`):
  rein lesend aus `self.steps`, dem aktuellen Fortschritt und den auf wirksame Grenzen gekappten Tempozielen
  berechnet (einschließlich Wiederholungsblöcken, Rampen und `hold`). Reine Zeitschritte liefern
  `basis: "time"` (`s`, `approx: false`), reine Distanzschritte `basis: "distance"` (`m`, `approx: false`),
  gemischte Workouts `basis: "mixed"` (`s`, `approx: true`, solange noch ein Distanzschritt offen ist). Das Feld
  fehlt im Leerlauf, nach Trainingsende und bei „Strecke ablaufen“ (`course_walk`).
- **`upcoming_steps`**: bis zu 3 kommende Schritte (inkl. `repeat_index`/`repeat_count` bei Wiederholungsblöcken);
  leer (`[]`) am letzten Schritt, ohne aktives Training und bei `course_walk`. Beide Felder dienen ausschließlich
  der Anzeige und ändern weder Befehle ans Laufband noch die Sicherheitslogik.
- Rad-Snapshots liefern die aufgelösten Wattziele `power_w_start` und `power_w_end` in `current_step`,
  `next_step` und `upcoming_steps`. Im `profile` folgen sie in jeder Zeile als siebter und achter Wert auf
  Zeit, Tempo und Steigung. Freie Abschnitte liefern `null` für beide Ziele. Laufprofile behalten sechs Werte.

### Wegenetz und Wenden

`RouteTracker` verwaltet die tatsächlichen gerichteten Kantenabschnitte mit Trainingsdistanz und Einstiegsversatz.
Gegenkanten (`~r`, `reverse_of`) kehren Geometrie und Höhenverlauf um. Die direkte Gegenkante wird bei einer
Kreuzungswahl ausgeschlossen. `turn_around()` ist im Zustand `running` oder `paused` auf einem geeigneten
Netzabschnitt möglich: Der Tracker beendet den aktuellen Abschnitt und beginnt die Gegenkante am gespiegelten
Versatz. Während einer Fähr- oder Brückenüberfahrt ist Wenden gesperrt; auf Stegen ist es möglich. Eine Sperre von
0,8 s verhindert wiederholtes Wenden durch Doppelklick. Die Trainingsdistanz bleibt monoton und der Vorgang sendet
keinen Bandbefehl. Die Gelände-Steigung benutzt das gerichtete Höhenprofil und weiterhin den vorhandenen Weg über
`_apply_targets`, `_apply_incline` und SafetyGuard.

Nach einer Abweichung oder Wendung hält `scene3d.route_segments` die jüngsten Abschnitte für die Wiedergabe.
Diese und `course3d.route.edges` halten Kanten-ID, Startdistanz, Länge und bei Bedarf den
Kantenversatz; im Archipel kommt die Inselzuordnung hinzu. Ein historischer Geist erhält seine Zeitreihe und
Kantenfolge beim Laden. Bei nicht passender eigener Folge wird der Vergleich ausgeblendet; ein Pace-Geist folgt der
aktuellen Route. Die Historie unterscheidet Gegenrichtung und Wendestellen im Kursschlüssel, während bisherige
Vorwärts-Schlüssel unverändert bleiben.

Im Snapshot ergänzt `_scene3d()` zudem `scene3d.route_progress` (nur bei gewählter Route) sowie `scene3d.route_profile`
(gecachtes Höhenprofil im Wegenetz mit festem Profil, nicht bei `follow_incline`). Beide Felder sind reine Anzeige;
Fehler im `try/except` werden nur geloggt und stören nie das Training. Einzelheiten und API:
[3D.md](3D.md#routenrest-und-höhenprofil), [3D.md](3D.md#zweiseitige-wege), [WEB_API.md](WEB_API.md#3d-strecken).

## Historie

Ablage unter `<data_dir>/history/<nutzer-id>/<JJJJMMTT_HHMMSS>_<workout-id>/` (Zeit in UTC; bei gleicher
Sekunde Suffix `_2`, …):

- `samples.csv` – Spalten `elapsed_s, wallclock, state, step_index, speed_set_kmh, speed_meas_kmh,
  incline_set_pct, incline_meas_pct, distance_m, hr_bpm, connected`.
- `summary.json` – Workout-Kopie, aufgelöste Schritte, Nutzer-ID (kein Name), Start/Ende, Ergebnis
  `finished`/`aborted` mit Grund, Summen (Trainingszeit, Pausen, Distanz), Runden, Ereignisse, Alarme,
  `errorlog_at_start`/`errorlog_new`, Firmware, Software-Version, Grenzen,
  `stop_confirmed`, Zeitraffer (`time_scale`).
- `activity.fit` (Phase 5) – FIT-Aktivität, nach dem Speichern von `samples.csv`/`summary.json` erzeugt; Fehler
  stehen in `summary.json` unter `fit`, der Lauf bleibt gespeichert. `summary.json` bekommt nachträglich `fit`
  und ggf. `upload` (Status des Garmin-Uploads); optional `activity_garmin.fit`. Die Engine ruft nach dem
  Speichern den Haken `on_saved(user, run_id)` auf (Garmin-Upload im Hintergrund, nie blockierend).
  Details: [GARMIN.md](GARMIN.md).

Rad-Zusammenfassungen speichern unter `totals` die durchschnittliche und höchste Leistung in Watt sowie die
durchschnittliche Trittfrequenz in U/min. Die Auswertung nutzt gültige, nichtnegative Messwerte aus den
Aufzeichnungen im Zustand `running`. Null ist ein gültiger Messwert. Fehlen gültige Werte für eine Kennzahl,
steht dort `null`.

Geschrieben wird in ein temporäres Verzeichnis, das erst am Ende umbenannt wird (atomar). Zugriff:
`HistoryStore` (`list`, `get`, `delete`; Lauf-IDs werden gegen Pfadangriffe geprüft), CLI `history`.
Die Historie enthält Trainingsdaten und gehört nie ins Repo.

## Radphysik

Die Rad-Engine verwendet gemessene Leistung und die vorzeichenbehaftete Rohsteigung der Route.
Die Gesamtmasse ist Profilgewicht (ohne Angabe 75 kg) plus konfiguriertes Radgewicht (Standard 9 kg).
Mit `theta = atan(steigung / 100)` wirken Antriebskraft `P / max(v, 1 m/s)`, Hangkraft
`m * g * sin(theta)`, Rollwiderstand `m * g * 0,004 * cos(theta)` und Luftwiderstand
`0,5 * 1,225 * 0,32 * v²`. Aus der Kraftbilanz folgt die Beschleunigung; die Integration in
Teilschritten von höchstens 0,1 s bildet Trägheit ab. Tempo wird auf 0 bis 35 m/s begrenzt;
die Modell-Eingaben auf 0–2500 W, −30 bis +30 % und 20–400 kg. Die virtuelle Geschwindigkeit
treibt Strecke und Anzeige. Sie ist eine Modellschätzung, kein gemessener Rollenwert.

Die Rad-Engine hat einen eigenen Rollen-Lebenszyklus und sendet keine Laufbandbefehle. ERG-
und Simulationsmodus, Rampen, passive Betriebsart und Wiederverbindung stehen in [RAD.md](RAD.md).
