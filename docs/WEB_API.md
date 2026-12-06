# Web-API (Phase 3a)

FastAPI-Backend mit REST (`/api`), WebSocket (`/ws`) und statischer Oberfläche (`/`, Frontend folgt in 3b).
Auftrag: [auftraege/PHASE3.md](auftraege/PHASE3.md). Engine-Details: [ENGINE.md](ENGINE.md).

> **Nur im vertrauenswürdigen Heimnetz betreiben – es gibt keinen Zugriffsschutz** (Entscheidung 28.11.2026).
> Wer die Adresse erreicht, kann das Band bedienen. Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.

## Start

```bash
myrun-training --sim serve --port 8765          # Simulator (auch: serve --sim)
myrun-training --sim --time-scale 30 serve      # Simulator im Zeitraffer
myrun-training serve --host 0.0.0.0 --port 8080 # echtes Laufband (Standard aus [web] der Konfiguration)
```

Beispiel-Workouts (Paketdaten) werden beim Start in eine leere Bibliothek kopiert.

**Verbindung (Standard `connect_on_start = false`, Entscheidung des Nutzers 03.12.2026):** Der Dienst verbindet das Band weder beim
Start noch beim Laden. Im Schritt „Gerät“ vor dem Start verbindet `POST /api/training/connect` und bereitet vor; ohne
folgenden Start wird nach `prestart_disconnect_s` (Standard 300 s) getrennt. `POST /api/training/start` verbindet bei Bedarf
als Rückfall (unter der Lebenszyklus-Sperre, Zeitlimit
`connect_timeout_s`), führt die Vorbereitung aus (FTMS-Init, Setup, Status) und sendet dann START; Verbindungsfehler →
**503**, Band nicht startbereit → **409**, jeweils ohne START, Engine bleibt `ready`, Verbindung getrennt. `POST /api/stop`
und `POST /api/training/stop` verbinden ohne Verbindung bei Bedarf (bewusste Nutzeraktion) und senden STOP. Nach
Trainingsende wird nach `idle_disconnect_s` (Standard 30 s) ohne STOP getrennt, sofern kein neues Training geladen wurde
und das Band steht. Dasselbe Trennen nach `prestart_disconnect_s` gilt für das Verbinden über **Einstellungen → Geräte** (Weiterleitung von `#/laufband`, `POST /api/treadmill/connect`). Ohne Training bricht eine Verbindung nicht automatisch wieder auf. Der Snapshot trägt `connected` und
`band_connect` (`"on_start"` | `"always"`) sowie `band_ready` (`true`, wenn das Band für das geladene Training verbunden **und** vorbereitet ist, also START ohne weiteres Verbinden möglich; ohne geladenes Training `false`); die Oberfläche zeigt ohne Training neutral „Laufband: verbindet beim Start“.
`POST /api/training/load` liefert in diesem Modus `prepare: {ready: true, …}` ohne Bandkontakt.
**Lange Pause (06.12.2026):** In der Pause trägt der Snapshot `pause: {disconnected, disconnect_in_s, finish_in_s}` (sonst fehlt das Feld) und einen
ruhigen Alarm `pause_disconnect` (Stufe `info`). Nach `pause_disconnect_s` wird ohne STOP getrennt (kein Verbindungsverlust), `POST /api/training/resume`
verbindet dann zuerst (503/409 mit Meldung, Training bleibt pausiert), nach `pause_auto_finish_s` beendet der Dienst das Training wie `/api/training/finish`.

**Zustand beim Start** (nur mit `[treadmill] connect_on_start = true`, altes Verhalten): im Hintergrund wird das Band
verbunden, initialisiert und `@STATUS#` gelesen (nie START). Läuft es, wird es nach Entscheidung des Nutzers
(29.11.2026) **nur beobachtet**, nicht gestoppt (`on_service_start_running = "observe"`, Standard): Dienst-Alarm
`service_observe` (kritisch) und `service_observe` im Snapshot (`{reason: "service_start" | "state_unknown", speed_kmh}`,
`null` sonst); die Oberfläche zeigt ein Popup mit STOP. Steht das Band, verschwindet der Alarm. `POST
/api/training/load` (und das Laden eines Kalendertrainings) liefert **409**, solange das Band so beobachtet wird.
Mit `on_service_start_running = "stop"` gilt das alte Verhalten (STOP; Alarme `restart_band_stopped`,
`restart_stop_failed`). Der Webserver wartet nicht darauf. Dienst-Alarme stehen in `alarms` jedes Snapshots (REST
und WebSocket), dazu `no_connection_on_start` (Verbindungsversuche alle 5 s weiter). Details:
[INSTALLATION.md](INSTALLATION.md). Für Tests: `serve --sim --sim-running` (Band läuft beim Start). Nur mit `--sim` gibt es zusätzlich
`POST /api/sim/disconnect {"seconds": n}` (Verbindungsabbruch von n Sekunden Simulationszeit, höchstens 120; im
echten Betrieb nicht registriert); er dient Tests und Screenshots. Ebenfalls nur mit `--sim`:
`POST /api/sim/console {"speed_kmh"?, "incline_pct"?}` bildet eine Eingabe an der Konsole des Laufbands nach (Sollwert
ändert sich, das Gerät meldet ihn über 0x2ADA/0x2ACD; nur bei laufendem Band, sonst 409). `POST /api/sim/console_belt
{"action": "start"|"stop", "speed_kmh"?, "works_after_init"?}`: Start/Stopp an der Konsole des Simulators; wie am echten Gerät
ignoriert der Simulator den Konsolenstart nach dem FTMS-Init der App (409), `works_after_init: true` erlaubt ihn für Fallback-Tests.
Mit systemd (`$NOTIFY_SOCKET`) sendet der Dienst `READY=1` und alle 10 s `WATCHDOG=1`. Ctrl+C beendet den Server sauber:
Ein laufendes Training wird mit STOP beendet und in der Historie gespeichert, danach wird getrennt (ohne
Verbindung: bis zu `reconnect_timeout_s` auf Wiederverbindung warten, dann STOP; sonst Warnung im Log).

## Radtraining

Beim Laden eines Rad-Workouts oder einer Strecke wird `sport: "bike"` angegeben (`run` ist Standard).
Das Workout muss zur Sportart passen. Das Laden verbindet die Rolle nicht; `POST /api/training/connect`
verbindet im Schritt „Gerät“, `POST /api/training/start` verbindet bei Bedarf. Nach einem Verbindungsverlust
fordert `POST /api/training/resume` die erneute Verbindung ausdrücklich an. Die Rad-Engine steuert das
Laufband nicht. `GET /api/sports` meldet, ob die jeweilige Sportart freigeschaltet ist.

Der Rad-Snapshot enthält `sport: "bike"`, `telemetry.power_w`, `telemetry.cadence_rpm` und die
modellierte Geschwindigkeit `telemetry.speed_kmh`; `bike` enthält `mode`, `target_power_w`,
`sent_power_w`, `gear`, `gears`, `grade_pct`, `ftp_w`, `trainer_connected` und `max_power_w` sowie
`effective_mode` (`erg`/`sim`; `mode` bleibt die Nutzerwahl), `free_section` (bool: Abschnitt ohne Wattziel in einem
Workout mit Wattzielen, läuft im Steigungsmodus; dort ist `target_power_w` `null`) und `erg_offset_pct` (ganze Zahl,
−50…+50, Intensität in 5-%-Schritten; `target_power_w` enthält den Faktor). Die Zusammenfassung enthält `erg_offset_pct_final`.
`bike.max_power_w` zeigt den von der Rolle gemeldeten Leistungsbereich (Maximum, Watt); es gibt keine Nutzer-/Konfig-Leistungsgrenze mehr.
Ist der Bereich unbekannt (oder keine Rolle verbunden), ist der Wert `null`. Profilfelder
`ftp_w` und `weight_kg` sind optional; ein mitgesendetes `max_power_w` wird ignoriert (kein Fehler). Geräteverhalten, Grenzen und Physik:
[RAD.md](RAD.md). Historie, Geister und Abzeichen berücksichtigen die Sportart;
Kalender- und Schatz-Endpunkte akzeptieren `sport=run|bike`.

## Simulator-Schalter (vorübergehend, Entwicklung)

Wird nach der Entwicklungsphase entfernt (`web/devsim.py`).

| Endpunkt | Wirkung |
|---|---|
| `GET /api/dev/sim` | `{"sim": bool, "forced_by_cli": bool, "switchable": bool, "reason": str\|null, "warning": str\|null}` (`warning`: Hinweis ohne Sperre, z. B. Band beobachtet/Zustand unbekannt oder laufendes Simulator-Training) |
| `POST /api/dev/sim` `{"enabled": bool, "confirm": true}` | ohne `confirm: true` 400; 409 nur bei aktivem Training mit echter Hardware oder per `--sim` erzwungenem Simulator (Abschalten des Simulators sonst immer möglich; ein Simulator-Training beendet der Neustart) (deutsche Begründung); gleicher Zustand → 200 `{"restarting": false}`; sonst Merker `<data_dir>/dev-sim` (Rechte 600) schreiben/löschen, 202 `{"restarting": true}` und nach ca. 0,5 s geordnetes Herunterfahren über uvicorn (`should_exit`, `serve` endet mit Exit-Code 75, systemd startet neu) |

In `summary.json` steht bei Simulator-Läufen `"simulated": true` (echte Läufe: Feld fehlt).

## Fehlerformat

Fehler sind immer `{"detail": "deutsche Meldung"}`: **400** Eingabe ungültig (auch ungültige IDs),
**404** unbekannt, **409** Zustand passt nicht (z. B. Training läuft schon, kein Training geladen,
Nutzer/Workout existiert), **413** zu groß, **503** Laufband nicht erreichbar. POST/PUT mit Body brauchen
`Content-Type: application/json` (außer ZWO-Upload: multipart).

## Endpunkte

| Methode und Pfad | Zweck |
|---|---|
| `GET /api/sports` | Sportarten mit Gerät und `available` |
| `GET /api/info` | Version, `sim`, wirksame Grenzen (`speed_limit_source`), Sicherheitshinweis |
| `GET /api/sports` | Verfügbare Sportarten für den Startablauf: `[{"id": "run", "name": "Laufen", "device": "treadmill", "available": true}, {"id": "bike", "name": "Radfahren", "device": "trainer", "available": false}]` (`BIKE_AVAILABLE` in `src/myrun_training/sports.py`) |
| `GET /api/users` | Nutzerliste. Pro Profil auch `ftp_w` und `weight_kg` wie in der Einzelansicht, jeweils `null` ohne Angabe. |
| `POST /api/users` | Profil anlegen (201; 409 wenn vorhanden) |
| `auto_lap {enabled, run_km, bike_km}` im Nutzerprofil (`/api/users`, GET/POST/PUT) | Auto-Lap beim freien Training (Standard `false`, 1 km Lauf, 5 km Rad; Lauf 0,2–10, Rad 1–50, sonst 400). Fehlt das Feld im Body (PUT), bleibt der gespeicherte Wert; ältere Profile laden mit den Standardwerten |
| `GET /api/courses`, `GET /api/courses/{id}`, `GET /api/courses/{id}.gpx` | virtuelle Kurse: Kurzinfo, mit Punkten, GPX 1.1 (404 bei unbekannter Kennung). Profilschlüssel `virtual_course {enabled, course, start_offset_m}` in `/api/users` (PUT/POST, 400 bei ungültigen Werten) |
| `GET /api/users/{id}/garmin` | Garmin-Status: `linked` („hinterlegt“), `needs_relogin`, `login_at`, `upload_enabled`, `upload_images`, `device`, `device_name`, `serial_number`, `effective_serial`, `mfa_pending`, `packages` (nie Token, nie E-Mail) |
| `PUT /api/users/{id}/garmin` `{upload_enabled?, upload_images?, device?, serial_number?}` | Einstellungen am Profil (400 bei unbekanntem Gerät/ungültiger Seriennummer; 409 während des Trainings des Nutzers) → Status |
| `POST /api/users/{id}/garmin/login` `{email, password}` | Anmeldung → `{state: "ok"}` oder `{state: "needs_mfa", mfa_id}`; 400 abgelehnt, 429 Rate-Limit, 502 Garmin nicht erreichbar, 503 Pakete fehlen. Das Passwort wird nie gespeichert und nie zurückgegeben |
| `POST /api/users/{id}/garmin/mfa` `{mfa_id, code}` | MFA-Code → `{state: "ok"}` (Vorgang verfällt nach 10 min / 3 Fehlversuchen) |
| `DELETE /api/users/{id}/garmin/login` | Token löschen (Abmelden) → Status |
| `GET /api/strava/app` | Strava-App-Zugangsdaten: nur `{configured, source: "ui"\|"config"\|null}` (nie Client-ID/Secret) |
| `PUT /api/strava/app` `{client_id, client_secret}` | Zugangsdaten der Strava-API-App ablegen (`<data_dir>/secrets/.strava_app/app.json`, 600); 400 bei ungültigem Format (ohne Wert in der Meldung) → Status |
| `DELETE /api/strava/app` | Zugangsdaten löschen → Status |
| `GET /api/users/{id}/strava` | `{app, connected, needs_reconnect, scope_ok, connected_at, post_enabled}` (nie Token) |
| `PUT /api/users/{id}/strava` `{post_enabled}` | Schalter „Nach dem Lauf bei Strava nachbessern“ (409 während des Trainings des Nutzers) → Status |
| `POST /api/users/{id}/strava/connect` `{origin}` | OAuth starten → `{authorize_url, redirect_uri}`; `origin` muss zum Host-Header passen (sonst 400); 409 ohne App-Zugangsdaten |
| `GET /api/strava/callback?state&code&scope` | Ziel der Strava-Weiterleitung: tauscht den Code gegen Tokens (`<data_dir>/secrets/<nutzer>/strava/tokens.json`, 600) und leitet nach `/?strava=ok#/nutzer` um (`error=access_denied` → `strava=denied`; `#/nutzer` leitet in der Oberfläche mit erhaltenen Parametern auf `#/einstellungen/nutzer` weiter); `state` falsch/abgelaufen/wiederverwendet → **400** |
| `DELETE /api/users/{id}/strava` | Verbindung trennen (Deautorisieren best effort, Tokens löschen) → Status |
| `POST /api/history/{user}/{run}/strava` | „Bei Strava nachbessern“ im Hintergrund → **202** `{strava: {state: "pending", …}}`; 409 ohne App-Daten/Verbindung oder bei laufender Nachbearbeitung; Status später in `summary.json` (`strava {state: pending/ok/skipped/failed, activity_id, message, t}`). Siehe [STRAVA.md](STRAVA.md) |
| `GET /api/garmin/devices[?all=1]` | wählbare Geräte aus Fit File Faker: `{devices: [{id, name, product_id, category, description}], packages}`; 503 ohne Paket |
| `GET/PUT/DELETE /api/users/{id}` | Profil lesen, ändern oder löschen. Paces als `ref_paces` („m:ss“) und `ref_paces_s_per_km`. |
| `GET /api/trainer` | Status des gemerkten und ggf. verbundenen Geräts; Details in [RAD.md](RAD.md) |
| `POST /api/trainer/scan[?timeout=10]` | FTMS-, Cycling-Power- und CSC-Geräte suchen; 409 bei Training oder laufender Suche |
| `PUT /api/trainer/known` `{address, name?}`, `DELETE /api/trainer/known` | Gerät merken bzw. vergessen; 409 solange verbunden |
| `POST /api/trainer/connect`, `POST /api/trainer/disconnect` | Gemerktes Gerät passiv verbinden bzw. trennen; Trennen bei aktivem Radtraining 409 |
| `POST /api/sim/trainer/console` `{power_w?, cadence_rpm?, speed_kmh?}` | Nur mit `--sim`: simulierte Rollenmesswerte setzen; Bereiche siehe [RAD.md](RAD.md) |
| `GET /api/hr/scan[?timeout=10]` | HF-Gurte suchen (Heart Rate Service) → `[{name, address, rssi}]`; **409 bei aktivem Training** (die Suche könnte die Laufband-Verbindung stören) oder laufender Suche |
| `GET /api/hr` | HF-Status: `user`, `state` (`none`/`connecting`/`connected`/`reconnecting`), `connected`, `bpm`, `contact`, `age_s`, `error`, `scanning`, `simulated` (ohne Adresse) |
| `PUT /api/users/{id}/hr_sensor` `{address, name}` | Gurt koppeln = am Profil merken (400 bei ungültiger Adresse; 409 während des Trainings des Nutzers) |
| `DELETE /api/users/{id}/hr_sensor` | Kopplung entfernen (stoppt den Monitor, falls er diesen Gurt nutzt) |
| `POST /api/hr/connect` `{user}` | HF-Monitor für den Gurt des Nutzers starten (409 ohne gekoppelten Gurt; im Training nur, wenn er schon läuft) |
| `POST /api/hr/disconnect` | HF-Monitor stoppen |
| `GET /api/workouts[?user=ID]`, `POST /api/workouts` | Liste (mit `user`: Schätzung), anlegen (eigenes JSON) |
| `GET/PUT/DELETE /api/workouts/{id}` | lesen/ändern/löschen |
| `GET /api/workouts/{id}/resolved?user=ID` | `{workout, user, steps, summary, profile_points, limits}` |
| `POST /api/workouts/validate[?user=ID]` | prüfen + auflösen ohne Speichern; 200 mit `{"valid": false, "error": "…"}` bei Fehlern |
| `POST /api/workouts/import[?overwrite=true]` | ZWO, FIT-Workout oder MyRun-JSON (multipart, Feld `file`, ≤ 1 MB) → `{workout, warnings}` |
| `GET /api/workouts/{id}/export.zwo[?user=ID]` | ZWO-Download, Warnungen URL-kodiert (Zeilen mit `\n`) im Header `X-Warnings` |
| `GET /api/calendar/{user}?start=YYYY-MM-DD&end=YYYY-MM-DD` | Geplante Läufe aus Intervals.icu für bis zu sieben Tage → `{events: [{id, date, name, workout_id}]}`. `workout_id` ist `null` vor dem Import |
| `POST /api/calendar/{user}/{event}/import?day=YYYY-MM-DD` | Geplante FIT-Einheit als Workout speichern → **201** `{workout, warnings}`. 404 bei verschobenem/gelöschtem Termin, 409 bei bereits vorhandener Kopie, 422 ohne FIT-Datei |
| `GET /api/calendar/{user}/{event}/preview?day=YYYY-MM-DD` | Geplante FIT-Einheit auflösen → `{workout, user, steps, summary, profile_points, limits, warnings, revision}` |
| `POST /api/calendar/{user}/{event}/load?day=YYYY-MM-DD&revision=…` | FIT-Einheit direkt laden und Laufband vorbereiten → `{snapshot, prepare}`. Bei 409 wegen einer geänderten Einheit oder Vorschau erneut prüfen |
| `GET /api/history/{user}` | Läufe und Radfahrten, neueste zuerst; je Lauf `simulated` (true bei Simulator-Läufen; vorübergehend, Entwicklung). Radfahrten liefern `avg_power_w`, `max_power_w` und `avg_cadence_rpm` auf oberster Ebene. Bei älteren Radfahrten ohne diese Angaben stehen die Werte auf `null`. |
| `GET /api/history/{user}/{run}` | `summary.json`. Neue Radfahrten enthalten `avg_power_w`, `max_power_w` und `avg_cadence_rpm` unter `totals`. |
| `GET /api/history/{user}/{run}/track` | gelaufene Strecke auf dem virtuellen Kurs (`course`, `start_offset_m`, `distance_m`, `points [[lat, lon], …]`, ausgedünnt); `null` ohne Kurs |
| `GET /api/history/{user}/{run}/samples.csv` | Rohdaten |
| `GET /api/history/{user}/{run}/activity.fit` | FIT-Aktivität (404, wenn nicht erzeugt); `summary.json` zeigt `fit {state, message}` und `files {fit, garmin_fit}` |
| `GET /api/history/{user}/{run}/activity_garmin.fit` | mit Fit File Faker umgeschriebene Datei (bei jedem Abruf frisch; 503 ohne Fit File Faker) |
| `POST /api/history/{user}/{run}/fit` | `activity.fit` neu erzeugen → `{fit, files}` |
| `GET /api/history/{user}/{run}/overview` | Übersicht als JSON (`title`, `user_name`, `start_text`, `stats [{label, value, unit}]`, `zones`, `laps`, `series`, …), dieselben Texte wie im Bild |
| `GET /api/history/{user}/{run}/overview.png`, `…/charts.png` | Übersichts- bzw. Diagrammbild (PNG, inline; 404, wenn nicht erzeugt); `files {overview_png, charts_png}`, Status `images {state, message, t}` in der Zusammenfassung |
| `POST /api/history/{user}/{run}/images` | Bilder (neu) erzeugen → `{images, files}` |
| `POST /api/history/{user}/{run}/garmin_images` | Bilder erneut an die Garmin-Aktivität hängen → **202**; 409 ohne Anmeldung oder ohne bekannte Aktivität; Status in `upload.images` |
| `POST /api/history/{user}/{run}/upload` | Upload zu Garmin im Hintergrund starten → **202** `{upload: {state: "pending", …}}`; 409 ohne Anmeldung oder wenn für den Lauf schon ein Upload läuft; Status später in `summary.json` (`upload {state: pending/ok/duplicate/failed/skipped, message, t}`) |
| `DELETE /api/history/{user}/{run}` | Lauf löschen |
| `GET /api/treadmill` | verbunden?, Telemetrie, letzter Status, Fehler |
| `POST /api/treadmill/connect`, `/disconnect` | Verbindung von Hand (Trennen nur ohne aktives Training); bleibt bis zum Trennen oder Trainingsende |
| `GET /api/treadmill/known` | gemerkte BLE-Adresse: `{sim, config_address, remembered, address, name, learned_at}` (`config_address`: config.toml setzt eine Adresse, diese hat Vorrang; Platzhalter-Beispiel `AA:BB:CC:DD:EE:FF`) |
| `DELETE /api/treadmill/known` | gemerkte Adresse vergessen (löscht `<data_dir>/treadmill.json`, idempotent; Origin-Prüfung wie andere schreibende Endpunkte); 409 bei aktivem Training und im Simulator; Antwort wie GET |
| `GET /api/system/update` | Software-Update (siehe [Web-Update](INSTALLATION.md#web-update)): `{version, available, unavailable_reason (sim\|not_installed\|null), unavailable_text, request_pending, request_action, request_stuck, running, training_active, status, status_error}`. `status` ist der Inhalt von `<data_dir>/update-status.json` (nur bekannte Felder: `action`, `running`, `phase`, `result`, `message`, `error`, Zeiten, `branch`, `current_commit`, `current_subject`, `remote_commit`, `behind`, `ahead`, `commits [{sha, subject}]` (≤ 20), `commits_truncated`, `before_commit`, `after_commit`, `rolled_back`, `log` (≤ 50 Zeilen), `stale`); `null` ohne Datei, bei kaputter Datei steht der Grund in `status_error`. `request_stuck`: die Anforderung liegt seit über 90 s unbearbeitet (root-Unit reagiert nicht) |
| `POST /api/system/update/check` | „Auf Updates prüfen“: legt die Anforderungsdatei `update-request` (`check`) an → **202** mit der Antwort von GET. 409, wenn das Web-Update nicht eingerichtet ist (Markierungsdatei `/etc/myrun_training/web-update-enabled` fehlt) oder wenn schon eine Prüfung/ein Update läuft; Origin-Prüfung wie bei anderen schreibenden Endpunkten |
| `POST /api/system/update` `{"confirm": true}` | „Aktualisieren“: legt `update-request` (`update`) an → **202**. Ohne `confirm: true` 400; **409** bei aktivem Training, laufendem Band, nicht eingerichtet oder laufendem Update (im Simulator erlaubt). Der Dienst führt nichts selbst aus: Die root-Unit `myrun-update.service` prüft erneut (Training, Fast-Forward, Gesundheit nach dem Neustart, sonst Zurückrollen). Der Dienst startet dabei neu: Clients fragen `GET /api/system/update` weiter ab, bis die Antwort wieder kommt |
| `GET /api/treadmill/errorlog` | Fehlerspeicher (`@RERRORLOG#`) |
| `POST /api/training/load` `{user, workout, course3d?}` | Engine anlegen und vorbereiten (mit `connect_on_start = false` ohne Bandkontakt; die Verbindung folgt bei `start`) → `{snapshot, prepare}`. Optional `course3d: {kind, loop_km?}` wählt eine 3D-Strecke (siehe [3D-Strecken](#3d-strecken)); ungültig → 400 |
| `POST /api/training/connect` `{}` oder `{"load_id": "…"}` | Schritt „Gerät“: Band für das **geladene** Training verbinden und vorbereiten (FTMS-Init, Setup, Status; dieselbe Logik wie beim Start), danach `band_ready = true` → Snapshot. Schon verbunden und vorbereitet: sofort Erfolg. Kein Training geladen oder Zustand nicht „bereit“ → 409; abweichende `load_id` → 409; Verbindungsfehler → 503, Band nicht startbereit oder STOP während des Verbindens → 409 (jeweils getrennt, Training bleibt „bereit“, nichts gestartet). Startet danach kein Training, wird nach `prestart_disconnect_s` (Standard 300 s) ohne STOP getrennt, sofern das Band steht. Mit `connect_on_start = true` ohne Trennen |
| `POST /api/training/start` `{"confirm": true, "load_id": "…"}` | START (mit `connect_on_start = false`: verbindet vorher, Fehler 503/409 ohne START); ohne `confirm: true` → 400. Die `load_id` aus dem Snapshot ist für Kalendereinheiten Pflicht und wird, falls angegeben, auch bei Workouts aus der Bibliothek geprüft. Bei fehlender oder abweichender Pflicht-ID → 409 |
| `POST /api/training/pause`, `/resume`, `/skip` | Bedienung |
| `POST /api/training/take_control` `{"confirm": true}` | „Steuerung übernehmen“ aus dem Zustand `listen_only` (nur beobachten); ohne `confirm: true` → 400, in anderen Zuständen oder bei stehendem Band bzw. ohne frischen Status → 409. Antwort: Snapshot |
| `POST /api/training/adjust` `{speed_delta_pct?, speed_delta_kmh?, incline_delta_pct?}` oder `{"reset": "speed"\|"incline"\|"all"}` | Handversatz ± (je Befehl `speed_delta_pct` höchstens ±20, `speed_delta_kmh`/`incline_delta_pct` höchstens ±5; `speed_delta_pct` wirkt als **Prozent-Faktor** auf das Plantempo (Gesamtversatz ±50 %), `speed_delta_kmh` bleibt ein additiver km/h-Versatz; Snapshot `manual_offsets.speed_pct` und `speed_kmh`), gilt **bis zum Trainingsende** (auch über Schrittwechsel); `reset` setzt ihn zurück. Bei ERG aus → 409 |
| `PUT /api/training/bike/mode` `{"mode": "erg"|"sim"}` | Rollenmodus für geladenes Radtraining setzen → Snapshot. Standard nach dem Laden: `sim` beim freien Fahren, `erg` mit Workout. Beim Wechsel `sim`→`erg` ohne Ziel: Startziel = gemessene Leistung (5 W gerundet), sonst 100 W |
| `PUT /api/training/bike/target_power` `{"watts": n}` | Freie Zielleistung begrenzen und setzen; nicht bei leistungsgeführtem Workout → Snapshot |
| `POST /api/training/bike/gear` `{"delta": -1|1}` | Im Steigungsmodus (auch im freien Abschnitt): virtuellen Gang um eins ändern (1–24). Im ERG mit Workout-Wattzielen: Intensität um 5 % (`bike.erg_offset_pct`, −50…+50). Beim freien Fahren in ERG: Zielleistung um 5 %. → Snapshot |
| `POST /api/training/erg` `{"enabled": false}` bzw. `{"enabled": true, "confirm": true}` | ERG-Modus aus (keine Tempo-/Steigungsbefehle mehr) / an (Plan + Versatz wird sofort gesendet; ohne `confirm` → 400). Bei Radtraining bedeutet aus passive Messung nach Trennen und Wiederverbinden; an erfordert Bestätigung. Snapshot: `erg_enabled`, bei aus `erg_resume` (Sollwerte, die beim Einschalten gesendet würden), `manual_offsets` |
| `POST /api/training/stop` | Nutzer-STOP: sendet STOP, ein aktives Training geht in **Pause** (nicht ins Ende; Ausnahme: STOP während des Anlaufs `starting` bricht ab); ohne Training nur STOP |
| `POST /api/training/finish` `{"confirm": true}` | „Training beenden“ (alle Modi): nur im Zustand `paused` bei stehendem Band (Snapshot `can_finish`), sonst 409; ohne `confirm` 400. Speichert den Lauf (`aborted` im Workout, `finished` bei „Strecke ablaufen“) |
| `POST /api/stop` | **Not-STOP** („STOP / Pause“), siehe unten; Wirkung auf das Training wie `/api/training/stop` |
| `GET /api/training` | aktueller Snapshot (ohne Training `{"state": "idle", …}`) |

### Läuferfigur im Nutzerprofil

Das Nutzerprofil enthält `avatar` mit einem der Werte `runner`, `classic`, `kenney-sailor`,
`kenney-navigator` oder `kenney-scout`. Beim Anlegen und beim Lesen älterer Profil-Dateien dient
`runner` als Vorgabe. Ein PUT ohne `avatar` behält die gespeicherte Figur. Ungültige Werte ergeben
HTTP 400. Die Trainings-Snapshots in REST und WebSocket liefern die Figur des geladenen Profils
als `user.avatar`. Sie wird beim nächsten Laden des Trainings übernommen.

### Anzeige-Einstellung im Nutzerprofil

`auto_3d_on_start` (Boolean, Standard `false`; fehlend in älteren Profil-Dateien = `false`): „Beim Trainingsstart automatisch zur
3D-Ansicht“, reine Anzeige in der Weboberfläche. Ein PUT ohne das Feld behält den gespeicherten Wert, Nicht-Boolesches ergibt HTTP
400. Der Trainings-Snapshot liefert `user.auto_3d_on_start`.

`bots` (String `off` | `few` | `medium` | `many`, Standard `off`; fehlend in älteren Profil-Dateien = `off`): „Mitläufer (Bots)“ in
der 3D-Ansicht, reine Anzeige. Ein PUT `/api/users/{id}` ohne das Feld behält den gespeicherten Wert, andere Werte ergeben HTTP 400.
Der Trainings-Snapshot liefert `user.bots`.

`PUT /api/users/{id}/bots` mit Body `{"level": "few"}` ändert nur dieses Feld und ist **auch während eines laufenden Trainings**
erlaubt (steuert nichts am Band; das übrige Profil bleibt dann gesperrt, HTTP 409). Antwort `{"id": "…", "bots": "few"}`;
unbekannter Nutzer HTTP 404, ungültige Stufe HTTP 400. Ein geladenes Training übernimmt die Stufe sofort im Snapshot.

### 3D-Strecken

Reine Daten für die Seite „Strecke 3D“ ([3D.md](3D.md#h7--server-und-auswahl)); keine Befehle ans Laufband.

| Endpunkt | Wirkung |
|---|---|
| `GET /api/courses3d` | `{courses: [{id, name, kind, length_m}], generators: ["workout_generated", "loop_adapted"?]}`; `generators` nennt die beim Laden wählbaren erzeugten Streckenarten (`loop_adapted` nur, wenn der Generator vorhanden ist) |
| `GET /api/courses3d/{id}` | vollständiger `course3d` eines festen Kurses (`klaus_island`, `klaus_island_follow`, `track_400`, `beispiel_*`); unbekannte oder ungültige id → 404 |
| `GET /api/training/course3d` | Kurs zum geladenen Training; ohne Wahl → 404 „Kein 3D-Kurs gewählt“ |
| `POST /api/training/route_choice` `{node_id, edge_id}` | Wahl an der **nächsten** Kreuzung des Wegenetzes (Klaus Island fest, siehe [3D.md](3D.md#h11--wegenetz)) → `{ok, choice: {node_id, edge_id, distance_m}}`. **400** bei ungültigen Angaben (unbekannter Knoten/Kante, Kante geht nicht vom Knoten ab, Knoten ohne Auswahl); **409** ohne Training/3D-Kurs, bei Kursen ohne Wegenetz, nach Trainingsende und bei **zu später** bzw. zu früher Wahl (nicht die nächste Kreuzung; die Wahl wirkt nie rückwirkend). Reine Anzeige, kein Befehl ans Laufband |
| `POST /api/training/turn_around` | Ohne Body: auf der Gegenkante an der gespiegelten Position weiterlaufen → `{ok: true, turn: {edge_id, edge_offset_m, at_m}}` (im Archipel zusätzlich `island`). **409** ohne Wegenetz, außerhalb von `running`/`paused`, auf Überfahrten oder innerhalb der Sperre von 0,8 s. Kein Laufbandbefehl. |

`course3d.island` (optional, H16b: `klaus_island` Vorgabe | `vulkaninsel`, nur bei `island_*`; Kurse `vulkaninsel`, `vulkaninsel_follow`, Routen siehe [VULKANINSEL.md](VULKANINSEL.md)). `course3d.kind` beim Laden: `island_fixed`, `island_follow`, `track_400` (feste Kurse), `workout_generated` (aus Workout
und Nutzer erzeugt), `loop_adapted` (`loop_km` 1 bis 50 Pflicht; solange der Generator fehlt → 409 „noch nicht
verfügbar“). Der Kurs wird beim Laden einmal erzeugt und bis zum nächsten Laden gehalten. Der Snapshot enthält dann
`scene3d` (Beispiel in [3D.md](3D.md#h7--server-und-auswahl)); `summary.json` vermerkt `course3d {kind, id, loop_km}`.
Mit Wegenetz (H11) enthält `scene3d` zusätzlich `edge_id`, `edge_offset_m`, `route_distance_m` und – höchstens 200 m vor
einer Kreuzung – `next_junction {node_id, name, distance_m, options: [{edge_id, name, length_m, direction}], default_edge_id,
chosen_edge_id?}`; `summary.json` speichert unter `course3d.route` die gewählte Kantenfolge mit Startdistanz, `samples.csv` die
Spalte `course_edge_id`.

Die Netze in den Kursantworten enthalten Gegenkanten mit stabiler ID `<kante>~r` und `reverse_of` auf die
Hinkante. Nach einer Abweichung von der Vorgabe oder einer Wendung beschreibt `scene3d.route_segments` die
jüngsten gelaufenen Abschnitte der aktuellen Insel als
`[{edge_id, start_m, length_m, edge_offset_m?, island?}]`. Dieselbe Form hat die gespeicherte Folge unter
`course3d.route.edges`; `edge_offset_m` bezeichnet den Einstieg innerhalb der gerichteten Kante und ist bei null
optional. Bei einem historischen Geist kann `scene3d.ghost_route_segments` dessen gespeicherte Abschnitte zur
Darstellung enthalten. An Kreuzungen ist die direkte Gegenkante der Ankunft keine Abbiegemöglichkeit.

Zusätzlich liefert `scene3d` im Wegenetz (reine Anzeige, keine Befehle ans Laufband):

- `route_progress` (`{route_id, name, done_m, total_m, remaining_m, state: "on"|"off"|"done"}`): Fortschritt der
  gewählten Route; ohne `route_id` auf einem Inselkurs mit Wegenetz der Standardroute der Startinsel. In diesem Fall
  bleibt `route_progress.route_id` `null`; auch `course3d.route_id`, Historie und Geist-Schlüssel bleiben unverändert.
  Bei `"off"` sind `done_m` und `remaining_m` `null`.
- `route_profile` (`[[distanz_m, höhe_m], …]`): höchstens 200 Punkte in Trainingsdistanz, gecacht; nur im Wegenetz mit
  festem Höhenprofil (nicht bei `follow_incline`).

`GET /api/history/{user_id}/ghost_candidates` liefert neben `count`, `best` und `last` bei vorhandenen Einträgen `variants`: explizit
wählbare Läufe mit Gegenrichtung auf demselben Grundkurs, jeweils mit Lauf-ID und Zusammenfassung. Ein Eintrag kann
beim Laden mit `ghost: {mode: "best", run_id: "…"}` (oder `last`) gezielt gewählt werden. Ohne `run_id` bleiben
`best` und `last` auf der bisherigen Vorwärtsgruppe. Der Vergleich wird bei unpassender gelaufener Folge ausgeblendet.

### Kalendertraining

Für Vorschau und Laden ist `day` das Datum aus dem Kalendertermin. Beide Abrufe können 404 bei einem
verschobenen oder gelöschten Termin und 422 bei fehlender FIT-Datei liefern. Das Laden prüft die `revision`
der Vorschau anhand des erneut abgerufenen und aufgelösten Workouts. Vorschau und Laden arbeiten mit der
geplanten Einheit aus dem Kalender. Eine lokale Kopie entsteht durch den separaten Import-Endpunkt.

### Beispiele

```bash
B=http://127.0.0.1:8765; J='content-type: application/json'
curl $B/api/info
curl -X POST $B/api/users -H "$J" -d '{"id":"anna","name":"Anna","ref_paces":{"10k":"6:00"}}'
curl "$B/api/workouts?user=anna"
curl -X POST $B/api/training/load  -H "$J" -d '{"user":"anna","workout":"einlaufen-20min"}'
curl -X POST $B/api/training/start -H "$J" -d '{"confirm": true}'
curl $B/api/training
curl -X POST $B/api/training/adjust -H "$J" -d '{"speed_delta_pct": 5}'
curl -X POST $B/api/training/adjust -H "$J" -d '{"reset": "all"}'
curl -X POST $B/api/training/erg -H "$J" -d '{"enabled": false}'
curl -X POST $B/api/stop
curl -F file=@lauf.zwo $B/api/workouts/import
curl -o out.zwo "$B/api/workouts/einlaufen-20min/export.zwo?user=anna"
```

Das Workout-JSON bleibt Version 1: `repeat.segments` darf Segmente und weitere Wiederholungen enthalten.
Laufsegmente können mit `speed_mode: "pace_absolute"` die Werte `pace_s_per_km_start` und
`pace_s_per_km_end` in Sekunden pro Kilometer angeben. Ohne Endwert gilt der Startwert.
Der zulässige Bereich ist 144 bis 4500 Sekunden pro Kilometer. Die Auflösung rundet auf 0,1 km/h.
Es sind höchstens drei Wiederholungsebenen und 1000 aufgelöste Schritte erlaubt. In den aufgelösten `steps`
identifiziert `block_index` den ursprünglichen obersten Block (ab 1); `repeat_index` und `repeat_count`
bezeichnen die innerste Wiederholung. `repeat_path` enthält die Ebenen von außen nach innen als
`[{"index": 1, "count": 2}, {"index": 2, "count": 3}]` (Indizes ab 1); außerhalb einer Wiederholung ist die
Liste leer.


## WebSocket `/ws`

Server → Client (JSON):

```json
{"type": "snapshot", "data": {"state": "running", "step_index": 2, "telemetry": {…}, "connected": true,
                              "limits": {"max_speed_kmh": 3.0, "speed_limit_source": "global", …}, …}}
{"type": "event",    "data": {"kind": "connection_lost", "message": "…", "t": "2026-11-28T18:01:46+00:00"}}
{"type": "pong"}
```

- Zusätzliche Snapshot-Felder (Verbindungsverlust, [ENGINE.md](ENGINE.md)): `listen_reason`, `can_take_control`, `takeover`,
  `reconnect`; app-weit `service_observe`. Zustand `listen_only` = „nur beobachten“.
- `ascent_m` auf oberster Ebene des Trainings-Snapshots: bisheriger Anstieg in ganzen Metern. Er wird inkrementell
  aus den aufgezeichneten Samples im Zustand `running` berechnet, mit demselben Steigungs-Ausreißerfilter und derselben
  Rundung wie in der Endabrechnung. Gemessene Steigung hat Vorrang vor der Sollsteigung. Beim Radtraining fehlt das Feld,
  solange keine Steigung vorliegt.
- `stats` auf oberster Ebene des Trainings-Snapshots: inkrementell berechnete Live-Durchschnitte
  `{window: "segment"|"km", total: {avg_speed_kmh, avg_hr_bpm, avg_pace_s_per_km|avg_power_w}, current: {…, distance_m}}`.
  In Workouts ist `window` gleich `"segment"` (aktueller Schritt, wird bei jedem Schrittwechsel zurückgesetzt), bei
  „Strecke ablaufen“ / „Freies Fahren“ gleich `"km"` (rollierend über die letzten 1000 m Distanz bzw. über die bisherige
  Strecke unter 1000 m). Pausen und Stillstand zählen nicht; ohne HF-Gurt bleibt `avg_hr_bpm` immer `null` (nie `0`).
  Beim Radtraining ersetzt `avg_power_w` das Feld `avg_pace_s_per_km`. Reine Anzeige ohne Einfluss auf Ablauf, Grenzen
  oder gespeicherte Historie.
- Snapshot-Felder für Workout-Schritte und Gesamt-Restdauer ([ENGINE.md](ENGINE.md#snapshot-und-aufzeichnung)):
  `workout_remaining` (`{s, m, basis: "time"|"distance"|"mixed", approx}`) und `upcoming_steps` (bis zu 3
  kommende Schritte inkl. `repeat_index`/`repeat_count` bei Wiederholungen). Bei verschachtelten Wiederholungen
  enthalten `current_step`, `next_step` und `upcoming_steps` zusätzlich `repeat_path` mit den Ebenen von außen
  nach innen; `repeat_index`/`repeat_count` bezeichnen die innerste Ebene. Reine Anzeige; `workout_remaining`
  fehlt im Leerlauf, nach Trainingsende und bei „Strecke ablaufen“ (`course_walk`), `upcoming_steps` ist dort
  und am letzten Schritt leer (`[]`).
- In Rad-Snapshots enthalten `current_step`, `next_step` und `upcoming_steps` die aufgelösten Ziele
  `power_w_start` und `power_w_end` in Watt (`null` bei freien Schritten). Jede `profile`-Zeile hat die Form
  `[t0, t1, tempo0, tempo1, steigung0, steigung1, power_w_start, power_w_end]`. Lauf-Snapshots behalten die
  ersten sechs Profilwerte und die bisherigen Schrittfelder.
- Beim Verbinden sofort ein `snapshot` (Engine-Snapshot, sonst `state: "idle"` mit `telemetry`/`connected`),
  danach ca. 1/s und bei jedem Engine-Snapshot bzw. Laufband-Ereignis (zusätzlich `event`).
- `snapshot.hr` (auch ohne Training): `{bpm, connected, state, zone, hr_max}`; `zone` 1–5 aus dem Maximalpuls
  des Nutzers (<60, 60–70, 70–80, 80–90, ≥90 %), sonst `null`. `bpm` ist `null`, wenn der letzte gültige Wert
  älter als 5 s ist. Die HF steuert nichts am Laufband. Ereignisse `hr_connected`/`hr_lost` kommen als `event`.
  Details: [HF.md](HF.md).
- Client → Server: nur `{"type": "ping"}` (Antwort `pong`). Befehle gehen ausschließlich über REST.
- Mehrere Clients gleichzeitig; Queue je Client begrenzt (50), langsame Clients verlieren alte Nachrichten
  bzw. werden nach 5 s Sendeblockade getrennt. Das Training läuft ohne Clients unverändert weiter.

## Sicherheitsverhalten

- **`POST /api/stop`** nimmt nie die Lebenszyklus-Sperre, wartet auf keinen anderen Befehl und liefert nie 409:
  aktives Training → `engine.stop()` (STOP, Historie), sonst direkt `treadmill.stop()`. Antwort immer 200
  `{"stop_confirmed": bool, "message": "…"}`; bei `false` (keine Verbindung / nicht quittiert) steht dort der
  Hinweis auf Band prüfen und Not-Stopp-Schlüssel. Ein Software-STOP ersetzt nie den physischen Stopp.
- **`POST /api/stop` im Zustand „nur beobachten“** wirkt wie immer (`engine.stop()`; im Beobachtungszustand ohne
  Training `treadmill.stop()`). Ein während einer Trennung angeforderter STOP wird nach der Wiederverbindung immer
  gesendet; aufgestaute Befehle nie.
- **START** nur mit `confirm: true` (Sicherheitsbestätigung der Oberfläche) und nur im Zustand „bereit“.
  Die `load_id` bindet den Start an das vorbereitete Training und wird unter der Lebenszyklus-Sperre geprüft.
- **Grenzen serverseitig:** Tempo und Steigung laufen ausschließlich durch Engine → `MyRunTreadmill` →
  `SafetyGuard` (Minimum aus global/Nutzer; Steigung nur bei laufendem Band).
  Es gibt keinen Endpunkt, der direkt Tempo/Steigung setzt; `adjust` ist ein Versatz zum Plan-Soll (bis zum Trainingsende) und wird
  begrenzt (Hinweis im Snapshot unter `hints`).
- **IDs** (Nutzer, Workout, Lauf) werden in den Stores gegen `^[a-z0-9_-]{1,32}$` bzw. das Lauf-Format geprüft;
  Pfadangriffe (`../`) ergeben 400/404.
- **Cross-Site-Schutz:** Schreibende Anfragen mit `Origin`-Header einer anderen Herkunft (fremde Webseite im
  Browser) werden mit 403 abgelehnt, ebenso fremde WebSocket-Herkunft; `/api/stop` bleibt immer erlaubt.
  curl und Skripte ohne `Origin` sind nicht betroffen. Hinter einem Reverse-Proxy muss `Host` durchgereicht werden.
  Nur wenn die Oberfläche unter einer anderen Adresse erscheint (Reverse-Proxy, GitHub Codespaces), lassen sich
  zusätzliche Herkünfte erlauben: `[web] allowed_origins = ["https://host.example"]` oder `serve --allow-origin URL`
  (mehrfach möglich). Es zählen nur exakte Origins (`http`/`https`, ohne Pfad, höchstens 10, keine Platzhalter);
  Groß-/Kleinschreibung des Hosts und der Standardport werden normalisiert. Standard: keine. `X-Forwarded-Host`
  wird nicht ausgewertet.
- Lifespan-Ende mit laufendem Training: STOP, Historie, dann trennen (siehe Start).
- **Garmin (Phase 5):** Antworten unter `/api/garmin/…`, `/api/users/{id}/garmin…`, `…/upload`, `…/fit` und `*.fit`
  tragen `Cache-Control: no-store`. Passwort und E-Mail werden nur im Arbeitsspeicher für die Anmeldung gehalten,
  nie gespeichert, geloggt oder zurückgegeben; gespeichert wird nur das Token unter `<data_dir>/secrets/` (700/600),
  das über keine Route erreichbar ist. Der Upload läuft in einem Hintergrund-Thread ohne Bezug zu Engine und
  Laufband. Details: [GARMIN.md](GARMIN.md).
