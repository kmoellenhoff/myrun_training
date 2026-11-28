# Auftrag Phase 5: FIT-Export, Fit File Faker, Garmin-Upload

Grundlagen: PLAN.md Abschnitt 4 (Recherche), CLAUDE.md (Zugangsdaten). Python ≥ 3.12 für
`fit-file-faker` und `garminconnect` (auf dem Pi über `uv`, Phase 6). Der übrige Code bleibt
3.11-kompatibel: Garmin/FFF-Importe nur in `fit/garmin.py`, verzögert, mit klarer Meldung, wenn sie fehlen.

## Verbindlich: Zugangsdaten
- **Passwort wird nie gespeichert** – weder in Profil, Konfiguration, Log, Historie noch Fehlermeldung.
  Es lebt nur im Speicher während des Anmeldevorgangs (inkl. MFA-Zwischenschritt, max. 10 min, danach
  verworfen).
- Gespeichert wird nur das Token von `garminconnect` (`garmin_tokens.json`) in
  `<data_dir>/secrets/<user_id>/garmin/` – Verzeichnisse 700, Datei 600 (nach jedem Schreiben prüfen und
  setzen; Symlinks ablehnen). `secrets/` niemals über die API auslesbar.
- UI/API zeigen nur „hinterlegt“ / „nicht hinterlegt“ (+ Zeitpunkt), nie Token-Inhalte, nie E-Mail im Log
  (E-Mail darf im Profil für die Anzeige gespeichert werden? **Nein** – nur „hinterlegt“; die E-Mail wird
  nicht gespeichert).
- Logging: Filter, der Passwort-/Token-ähnliche Felder nie ausgibt; Ausnahmetexte von Bibliotheken vor
  dem Loggen auf das Passwort prüfen und ersetzen.
- Tests prüfen: nach Anmeldung steht das Passwort in keiner Datei unter `data_dir` und in keinem Log.

## `fit/export.py` – FIT-Aktivität
- Bibliothek `fit-tool` (BSD-3). Messages: `file_id` (type activity, **manufacturer development (255)**,
  product 0, serial aus Nutzer/Zufall, time_created), `device_info` (Software-Version), `event` (timer
  start/stop, auch bei Pausen: stop_all/start), `record` je Sekunde aus `samples.csv` (timestamp,
  distance, speed/enhanced_speed in m/s, heart_rate, grade aus Steigung falls vom Profil unterstützt),
  `lap` je Runde (start_time, total_elapsed/timer_time, total_distance, avg/max speed, avg/max HR,
  lap_trigger manual/time/distance passend), `session` (sport running, sub_sport treadmill, Summen),
  `activity` (num_sessions 1, local_timestamp).
- Zeitbasis: Wanduhr (UTC) aus den Samples; Pausen als Timer-Stop/Start (total_timer_time ohne Pausen).
- Datei `activity.fit` im Historienordner des Laufs; automatisch beim Speichern der Historie erzeugen
  (Fehler → Hinweis in summary, Lauf bleibt gespeichert); zusätzlich nachträglich erzeugbar.
- Validierung in Tests: Decoder von `garmin-fit-sdk` (keine Fehler, `check_integrity`) **und**
  `fitdecode` (Werte zurücklesen: Anzahl Records, Distanz, Runden, sport/sub_sport, HF).

## `fit/garmin.py` – Fit File Faker + Upload
- FFF als Bibliothek: `fit_file_faker.fit_editor.FitEditor` mit einem im Code erzeugten Profil
  (manufacturer GARMIN, device aus `user.garmin.device`, serial_number aus `user.garmin.serial_number`;
  Liste wählbarer Geräte aus FFF auslesen, z. B. Forerunner-Modelle). FFF legt beim Import ein
  Konfigurationsverzeichnis an → vor dem Import `XDG_CONFIG_HOME`/`XDG_DATA_HOME` (nur für den Prozess)
  auf `<data_dir>/fff/` lenken oder per Unterprozess kapseln; FFF darf **keine** Zugangsdaten speichern
  (kein FFF-Profil mit Passwort).
  Ergebnis `activity_garmin.fit` neben `activity.fit`. Ist FFF nicht installiert → klare Meldung.
- Anmeldung `python-garminconnect`: `Garmin(email, password, return_on_mfa=True).login(tokenstore=…)`;
  liefert ggf. `("needs_mfa", state)` → MFA-Code im UI abfragen → `resume_login(state, code)`.
  Danach Token speichern (siehe oben). Später nur `login(tokenstore=…)` ohne Passwort; abgelaufenes
  Token → Status „neu anmelden nötig“.
- Upload: `upload_activity(path)`; HTTP 409 (Duplikat) → Hinweis „bereits vorhanden“, kein Fehler.
  Automatisch nach dem Training, wenn `user.garmin.upload_enabled` (Standard aus) und Token vorhanden;
  im Hintergrund, blockiert nie das Laufband/die Engine; Status in `summary.json`
  (`upload: {state: pending|ok|duplicate|failed|skipped, message, t}`) und im UI; manuell wiederholbar.
- Netzwerkfehler/Garmin-Änderungen sauber abfangen (inoffizielle Schnittstelle).

## Web/CLI
- API: `GET /api/history/{user}/{run}/activity.fit` (und `activity_garmin.fit`), `POST
  /api/history/{user}/{run}/fit` (neu erzeugen), `POST /api/history/{user}/{run}/upload`,
  `GET /api/users/{id}/garmin` (Status: hinterlegt?, upload_enabled, device, serial), `PUT
  /api/users/{id}/garmin` (Einstellungen), `POST /api/users/{id}/garmin/login` `{email, password}` →
  `{state: ok|needs_mfa, mfa_id}`, `POST /api/users/{id}/garmin/mfa` `{mfa_id, code}`,
  `DELETE /api/users/{id}/garmin/login` (Token löschen), `GET /api/garmin/devices` (Liste aus FFF).
  Passwortfelder nie zurückgeben; Antworten ohne Cache (`Cache-Control: no-store`).
- UI: Nutzer-Seite Abschnitt „Garmin“ (Gerät wählen, Seriennummer, Auto-Upload an/aus, Anmelden mit
  E-Mail/Passwort + ggf. MFA-Feld, danach nur „hinterlegt“ + „Abmelden“); Historie: FIT-Download,
  Upload-Status und „Erneut hochladen“; Live/Ende: Upload-Status-Hinweis.
- CLI: `fit export --user ID RUN_ID`, `garmin login --user ID` (Passwort per getpass, MFA-Abfrage),
  `garmin upload --user ID RUN_ID`, `garmin status --user ID`, `garmin logout --user ID`.

## Tests (ohne Netzwerk)
- FIT: Export aus synthetischen Samples (mit Pause, HF, Steigung) → beide Decoder, Werte prüfen.
- FFF: Umschreiben einer erzeugten Datei (falls FFF installiert; sonst skip) → manufacturer garmin.
- Garmin: `garminconnect` gemockt (Login ok, needs_mfa → resume, falsches Passwort, Duplikat 409,
  Netzwerkfehler); Dateirechte 700/600; Passwort in keiner Datei/keinem Log; Token löschen.
- API: Login-/MFA-Ablauf, Status zeigt nur „hinterlegt“, Upload-Status nach Training im Simulator
  (Upload gemockt), `secrets/` nicht erreichbar.
