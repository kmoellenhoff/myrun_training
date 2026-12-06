# Auftrag: Verhalten bei Verbindungsverlust (Entscheidung des Nutzers, 29.11.2026)

Begründung des Nutzers: Ein harter STOP mitten im Lauf ist gefährlicher als Weiterlaufen. Ab 3 km/h stoppt
das MyRun ohnehin nach einigen Sekunden, wenn niemand mehr auf dem Band läuft (Läufererkennung, Schwelle
3,0 km/h laut myrun_diagnostics). Vorbild teilweise qdomyos-zwift (schnelle Wiederverbindung, Setup neu,
Training läuft weiter) – **ohne** dessen Nachholen aufgestauter Befehle. Siehe docs/QZ_KANAELE.md.

> **Abgrenzung (06.12.2026):** Das gewollte Trennen in einer langen Pause (`pause_disconnect_s`) ist **kein** Verbindungsverlust:
> kein `connection_lost`, keine Wiederverbindung, kein „nur beobachten“, kein Alarm (siehe [ENGINE.md](../ENGINE.md#lange-pause-trennen-später-beenden-06122026)).

## Konfiguration
- `[treadmill] on_reconnect = "resume_if_short"` (Standard) | `"listen_only"` | `"stop"` (altes Verhalten).
- `[treadmill] resume_window_s = 10` (1–30 s erlaubt).
- In `install/config.example.toml` mit Erklärung; Validierung mit deutscher Fehlermeldung.

## Laufband-Schicht (`ble/treadmill.py`)
- Nach erfolgreicher Wiederverbindung (Init, Setup, `@STATUS#`) **kein automatischer STOP mehr**, außer:
  - `on_reconnect = "stop"` (altes Verhalten), **oder**
  - während der Trennung wurde ein STOP angefordert, der nicht bestätigt werden konnte (`stop()` ohne
    Verbindung, `_stop_seq` geändert) → nach der Wiederverbindung **immer** STOP senden (Merker
    `_stop_pending`), unabhängig von der Richtlinie.
- Ereignis `reconnected` trägt Daten: `disconnected_s` (Dauer der Trennung), `belt_running` (QSRunning* oder
  MeasSpeed > 0,2), `state`, `fault`, `stop_pending_sent`. (`TreadmillEvent` um ein optionales `data`-Feld
  erweitern; bestehende Nutzer nicht brechen.)
- Keine Warteschlange: Befehle, die während der Trennung scheitern, bleiben gescheitert (wie bisher).
- Whitelist, SafetyGuard, `_stop_seq`, Koordinator-Vorrang unverändert.

## Engine (`engine/runner.py`)
- Neuer Zustand `listen_only` („nur beobachten“). In ACTIVE aufnehmen.
- Bei `reconnected` im Zustand `connection_lost`:
  1. Fehler gemeldet oder Engine endet gerade → wie bisher (Abbruch/Ende).
  2. Band läuft nicht (mehr) → `paused` (wie bisher; Fortsetzen über START).
  3. Band läuft, Richtlinie `resume_if_short`, `disconnected_s ≤ resume_window_s`, kein STOP angefordert →
     **weiter `running`**: Zeitabrechnung fortsetzen (Trennungsdauer zählt zur Trainingszeit, das Band lief ja),
     aktuelle Soll-Werte (Tempo inkl. Handversatz, Steigung) neu senden, Hinweis/Alarm `resumed_after_reconnect`
     (Stufe warning: „Verbindung nach X s wiederhergestellt – Training läuft weiter“), Ereignis in der Historie.
  4. Band läuft, sonst (Fenster überschritten oder Richtlinie `listen_only`) → `listen_only`: **keine
     Tempo-/Steigungsbefehle**, Status weiter lesen, Aufzeichnung läuft weiter (Samples, Distanz, Zeit als
     Trainingszeit), Schrittfortschritt des Workouts **eingefroren**, keine eigene Runde (Entscheidung des Nutzers 05.12.2026; frühere Fassung: Runde „Konsole“); Alarm
     `listen_only` (critical): „Verbindung war X s unterbrochen. Das Band läuft weiter und wird nur beobachtet –
     Steuerung über die Konsole des Laufbands. „Steuerung übernehmen“ oder STOP.“
  5. Richtlinie `stop` → altes Verhalten (Laufband-Schicht stoppt, Engine `paused`).
- `take_control()` (nur aus `listen_only`): Band muss laufen (frischer Status);
  Workout am eingefrorenen Schritt fortsetzen (Restzeit/-distanz wie beim Einfrieren), Soll-Werte senden,
  Zustand `running`, Alarm löschen, Ereignis. Steht das Band → `paused` mit Meldung.
- `stop()` aus `listen_only` → Ende wie gewohnt (STOP, Historie). `pause()` aus `listen_only` = STOP → `paused`.
- Läuft das Band während `listen_only` aus (Läufer abgestiegen, QSStopping*/QSWaitForStart*, MeasSpeed 0) →
  `paused` mit Hinweis.
- Verbindung bricht in `listen_only` erneut ab → `connection_lost` wie gewohnt.
- **Ergänzung (Nutzer, 29.11.2026): ebenfalls beobachten statt STOP**
  - Dienststart (`web/state.py`): Band läuft → kein STOP, Beobachtungszustand ohne Training, Alarm + Popup
    („Band stoppen (STOP)“ / „Weiter beobachten“); Status nicht lesbar → Alarm „Zustand unbekannt“ + Popup, kein
    automatischer STOP; Training laden → 409, solange das Band im Beobachtungszustand läuft.
    `[treadmill] on_service_start_running = "observe"` (Standard) | `"stop"`.
  - `status_stale` im Training → `listen_only` (Grund `status_stale`), keine Sollwerte mehr, Popup; „Steuerung
    übernehmen“ erst nach frischem Status (`status_ok` aktiviert nur den Knopf), STOP jederzeit (FTMS).
    `[treadmill] on_status_stale = "observe"` (Standard) | `"stop"`.
  - Snapshot/Popup unterscheidet die Gründe `reconnect_long`, `status_stale`, `service_start`.
- Snapshot: Zustand `listen_only`, `reconnect: {disconnected_s, policy, window_s}`, Zieltempo/-steigung, die
  bei „Steuerung übernehmen“ gesetzt würden.

## Web und CLI
- API: `POST /api/training/take_control` mit `{"confirm": true}` (Pflicht; ohne → 400). `/api/stop` unverändert.
- Oberfläche: im Zustand `listen_only` ein **Popup/Dialog** (modal, aber STOP-Leiste bleibt bedienbar) mit
  Text, gemessenem Ist-Tempo, Zieltempo/-steigung, Knöpfen **„Steuerung übernehmen“** (setzt Tempo X km/h
  und Steigung Y %) und **„Training beenden (STOP)“**; Warnton wie bei kritischen Alarmen. Live-Ansicht zeigt
  „nur beobachten“ deutlich. Hinweis bei `resumed_after_reconnect` als Banner (warning, kurzer Ton).
- CLI `train`: Ausgabe der Ereignisse; Befehl `c` = Steuerung übernehmen (mit Bestätigung „ja“).
- Doku: docs/ENGINE.md (Zustand, Tabelle), docs/SICHERHEIT.md (Begründung des Nutzers, Läufererkennung erst ab
  3,0 km/h – unter der Phase-0-Sperre stoppt ein leeres Band womöglich NICHT von selbst), docs/WEB_API.md,
  docs/WEB_UI.md, docs/BEDIENUNG.md, docs/CLI.md, install/config.example.toml.
- docs/PHASE0_BLE_ABBRUCHTEST.md: neue Beobachtungspunkte: Lässt sich das Band nach dem Abbruch über die
  Konsole/Tasten bedienen (Tempo ±, Stopp)? Wechselt der Zustand von `QSRunningRC` in einen Konsolenzustand?
  Nach der Wiederverbindung: Nimmt das Gerät Tempobefehle ohne erneuten START an?

## Tests (Simulator)
- resume_if_short: Abbruch 3 s → `running`, Sollwerte erneut gesendet, kein STOP, Alarm warning, Zeit zählt.
- Abbruch 15 s → `listen_only`; während `listen_only` **keine** 0x02/0x03/0x07 im Sim-Write-Protokoll;
  Samples laufen weiter; `take_control` → Sollwerte gesendet, Schritt setzt am eingefrorenen Punkt fort.
- listen_only → Band läuft aus → `paused`.
- STOP während der Trennung angefordert (engine.stop() und /api/stop) → nach Wiederverbindung STOP gesendet,
  kein Weiterlaufen; Engine `aborted`.
- Richtlinie `stop` → altes Verhalten (bestehende Tests darauf umstellen bzw. parametrisieren).
- Richtlinie `listen_only` → auch kurze Abbrüche → `listen_only`.
- Band stoppte während der Trennung selbst → `paused`.
- Fault während/nach Wiederverbindung → Abbruch.
- API take_control ohne confirm → 400; in falschem Zustand → 409.
- Whitelist-Prüfung aller Sim-Writes.
