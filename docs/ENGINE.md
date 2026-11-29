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
| `ready` | Workout und Nutzer geladen, Laufband vorbereitet | `start`, `prepare`, `load`, `stop` |
| `starting` | START gesendet, Band läuft an (Zeit zählt noch nicht) | `stop` |
| `running` | Training läuft, Trainingszeit zählt | `pause`, `skip`, `adjust_speed`, `adjust_incline`, `stop` |
| `pausing` | STOP für die Pause ist unterwegs | `stop` |
| `paused` | Band steht, Zeit angehalten | `resume`, `skip`, `stop` |
| `resuming` | wartet auf Stillstand (`QSWaitForStart*`), sendet START | `stop` |
| `connection_lost` | Verbindung weg, Zeit angehalten, Alarm | `stop` (ohne Verbindung nicht bestätigbar; der STOP wird nach der Wiederverbindung nachgeholt) |
| `listen_only` | „nur beobachten“: Band läuft, die Engine sendet **keine** Tempo-/Steigungsbefehle; Aufzeichnung läuft weiter, Schrittfortschritt eingefroren (Grund `reconnect_long` oder `status_stale`) | `take_control`, `pause` (= STOP, dann `paused`), `stop` |
| `finishing` | Ende läuft: STOP, Fehlerspeicher lesen, Historie speichern | – |
| `finished` / `aborted` | Ende (regulär / abgebrochen); Historie gespeichert | `load` für ein neues Training |

Bedienung im falschen Zustand wirft `EngineError` mit deutscher Meldung. Nutzer-STOP geht jederzeit.
Nach `finished`/`aborted` ist die Engine erst nach erneutem `load` wieder benutzbar.

## Pause = STOP/START

`pause()` sendet **STOP (FTMS 08 01)** – nur dieser Befehl ist belegt (myrun_diagnostics). Ein FTMS-Pause
(08 02) ist nicht belegt und wird nie gesendet (die Whitelist würde ihn ablehnen). Das Band läuft nach dem
STOP aus und geht in `QSWaitForStart*`. `resume()` wartet bis zu 30 s (Trainingszeit) auf diesen Zustand und
Ist-Tempo ≈ 0, sendet dann START (das Band läuft mit ca. 1,2 km/h an) und setzt das Soll-Tempo und die
Steigung des aktuellen Schritts neu. Die Pausenzeit zählt nicht in die Trainings- und Intervallzeit: Zeit
wird nur im Zustand `running` angerechnet; `summary.json` weist `elapsed_s` (Training) und `paused_s`
(Pausen und Anlauf) getrennt aus.

## Schritte, Sollwerte, Bedienung

- **Zeit-Schritte** enden nach Trainingszeit, **Distanz-Schritte** nach Distanz seit Schrittbeginn.
- **Tempo:** konstant → einmal setzen; Rampe → höchstens alle `ramp_step_s` (5 s) und erst ab
  `ramp_min_delta_kmh` (0,1 km/h) Änderung neu setzen; `hold` → nichts senden (das zuletzt gesetzte Tempo
  bleibt Grundlage).
- **Steigung:** wird erst gesendet, wenn das Band läuft (Zustand `QSRunning*`, Ist-Tempo > 0,2 km/h);
  lehnt die Laufband-Schicht ab (`InclineNotAllowed`), versucht es der nächste Tick erneut. Beim Ende setzt
  `treadmill.stop()` die Steigung zuerst auf 0.
- **Manuelle Eingriffe** (`adjust_speed` ±0,1 km/h, `adjust_incline` ±0,5 %): Versatz nur für den aktuellen
  Schritt, läuft durch Guard und Grenzen (Phase-0-Sperre, Nutzer-, globale Grenze); beim Schrittwechsel wieder 0.
  Wird begrenzt, passt sich der Versatz an die Grenze an (kein „Aufziehen“).
- **Begrenzung** (z. B. Phase-0-Sperre 3 km/h) meldet das Laufband als Ereignis `limited`; die Engine zeigt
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
| `status_ok` | löscht nur den Alarm `status_stale`; ein Zustand `listen_only` bleibt bestehen, „Steuerung übernehmen“ wird wieder möglich (`can_take_control`) |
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

**`listen_only`:** keine Tempo-/Steigungsbefehle, `@STATUS#` wird weiter gelesen. Die Aufzeichnung läuft weiter
(Samples, Distanz, Trainingszeit inkl. der Trennungsdauer), der Schrittfortschritt ist eingefroren
(`_step_elapsed`; bei Distanz-Schritten wird der Startpunkt mitgeführt). Eine eigene Runde „Konsole“ nimmt die Daten
auf; die Runde des Schritts wird mit Ergebnis „unterbrochen“ geschlossen und bei „Steuerung übernehmen“ (oder
Pause) als neue Runde desselben Schritts fortgesetzt. Läuft das Band aus (`QSStopping*`/`QSWaitForStart*` oder
Ist-Tempo ≤ 0,2 km/h über drei Takte), wechselt die Engine nach `paused` mit Hinweis. Bricht die Verbindung erneut
ab, gilt wieder `connection_lost`; nach der Wiederverbindung läuft die Entscheidung erneut (Band läuft: wieder
`listen_only`).

- `take_control()` (nur aus `listen_only`, REST `POST /api/training/take_control` mit `{"confirm": true}`, CLI
  `c`): liest einen frischen Status; bei Grund `status_stale` zusätzlich erst möglich, wenn wieder ein gültiger
  Status vorliegt. Band läuft: Runde „Konsole“ schließen, Workout am eingefrorenen Schritt fortsetzen, Soll-Werte
  senden, Zustand `running`. Band steht: `paused` und `EngineError`. Hardwarefehler: `EngineError`.
- `stop()` aus `listen_only` beendet wie gewohnt (STOP, Historie). `pause()` ist STOP, danach `paused`.
- **Aufgestaute Befehle werden nie nachgeholt.** Ein während der Trennung angeforderter STOP wird nach der
  Wiederverbindung immer gesendet (Merker `_stop_pending` in `MyRunTreadmill`, unabhängig von der Richtlinie).
- Snapshot (zusätzlich): `state: "listen_only"`, `listen_reason` (`reconnect_long` | `status_stale`),
  `can_take_control`, `takeover` (`{speed: {kmh, pace}, incline_pct}`: Werte, die bei „Steuerung übernehmen“
  gesetzt würden), `reconnect` (`{disconnected_s, policy, window_s}`).
- Unverändert: Whitelist, SafetyGuard, `_stop_seq`-Prüfung vor dem Schreiben, Koordinator-Vorrang,
  Phase-0-Sperre. Der systemd-Watchdog (Neustart bei hängender Ereignisschleife) bleibt.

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

## Historie

Ablage unter `<data_dir>/history/<nutzer-id>/<JJJJMMTT_HHMMSS>_<workout-id>/` (Zeit in UTC; bei gleicher
Sekunde Suffix `_2`, …):

- `samples.csv` – Spalten `elapsed_s, wallclock, state, step_index, speed_set_kmh, speed_meas_kmh,
  incline_set_pct, incline_meas_pct, distance_m, hr_bpm, connected`.
- `summary.json` – Workout-Kopie, aufgelöste Schritte, Nutzer-ID (kein Name), Start/Ende, Ergebnis
  `finished`/`aborted` mit Grund, Summen (Trainingszeit, Pausen, Distanz), Runden, Ereignisse, Alarme,
  `errorlog_at_start`/`errorlog_new`, Firmware, Software-Version, Phase-0-Sperre aktiv, Grenzen,
  `stop_confirmed`, Zeitraffer (`time_scale`).
- `activity.fit` (Phase 5) – FIT-Aktivität, nach dem Speichern von `samples.csv`/`summary.json` erzeugt; Fehler
  stehen in `summary.json` unter `fit`, der Lauf bleibt gespeichert. `summary.json` bekommt nachträglich `fit`
  und ggf. `upload` (Status des Garmin-Uploads); optional `activity_garmin.fit`. Die Engine ruft nach dem
  Speichern den Haken `on_saved(user, run_id)` auf (Garmin-Upload im Hintergrund, nie blockierend).
  Details: [GARMIN.md](GARMIN.md).

Geschrieben wird in ein temporäres Verzeichnis, das erst am Ende umbenannt wird (atomar). Zugriff:
`HistoryStore` (`list`, `get`, `delete`; Lauf-IDs werden gegen Pfadangriffe geprüft), CLI `history`.
Die Historie enthält Trainingsdaten und gehört nie ins Repo.
