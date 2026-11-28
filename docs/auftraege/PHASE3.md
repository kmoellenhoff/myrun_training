# Auftrag Phase 3: Weboberfläche

Zwei Teile: **3a Backend** (FastAPI, REST, WebSocket, `serve`) und **3b Frontend** (statisches HTML/JS/CSS).
Sicherheitsregeln aus CLAUDE.md gelten: Jeder Befehl wird serverseitig geprüft (Engine, MyRunTreadmill,
SafetyGuard) – das UI ist nie die Sicherung. Zugriffsschutz vorerst keiner (Entscheidung 28.11.2026).

## 3a Backend – `src/myrun_training/web/`

Abhängigkeiten (pyproject.toml): `fastapi`, `uvicorn[standard]`, `python-multipart`; Tests: `httpx`.

### Aufbau
- `web/state.py` – `AppState`: Config, `SafetyGuard`, `MyRunTreadmill` (echt oder Simulator je nach
  `--sim`; Simulator mit `SimulatedMyRunDevice` + `sim_client_factory`, `time_scale`), `UserStore`,
  `WorkoutLibrary` (mit `ensure_examples`), `HistoryStore`, aktuelle `TrainingEngine` (oder None; bleibt
  nach Ende für Snapshot/Ergebnis erhalten, bis ein neues Training geladen wird).
  Eine Sperre (`asyncio.Lock`) für Trainings-Lebenszyklus-Befehle (load/start/…); **STOP nimmt diese
  Sperre nie** (darf nie warten).
- `web/app.py` – `create_app(config, sim=False, time_scale=1.0) -> FastAPI` mit Lifespan
  (Start: Stores; Ende: laufendes Training per `engine.close()` beenden → STOP, dann trennen.
  Ohne Verbindung und mit womöglich laufendem Band: höchstens `reconnect_timeout_s` auf Wiederverbindung
  warten und STOP senden, dann trennen; Warnung ins Log).
- `web/api.py` (APIRouter `/api`) – JSON, deutsche Fehlermeldungen `{"detail": "..."}`;
  `MyRunError`/`EngineError` → 409 (Zustand) bzw. 400 (Eingabe), unbekannte IDs → 404.
- Statische Dateien aus `web/static/` unter `/` (in 3a nur ein Platzhalter `index.html`).
- CLI: `myrun-training serve [--sim] [--host H] [--port P] [--time-scale X]` (Standard aus `[web]`
  der Konfiguration), startet uvicorn mit `create_app`.

### REST-Endpunkte
| Methode und Pfad | Zweck |
|---|---|
| `GET /api/info` | Version, sim, effektive Grenzen (inkl. Phase-0-Sperre, Quelle), Sicherheitshinweis-Text |
| `GET /api/users`, `POST /api/users` | Liste (Kurzform), anlegen |
| `GET/PUT/DELETE /api/users/{id}` | Profil lesen/ändern/löschen (Paces als „m:ss“ und s/km) |
| `GET /api/workouts`, `POST /api/workouts` | Liste (id, name, tags, Schätzung für `?user=`), anlegen (eigenes JSON) |
| `GET/PUT/DELETE /api/workouts/{id}` | lesen/ändern/löschen |
| `GET /api/workouts/{id}/resolved?user=ID` | aufgelöste Schritte, `summary`, `profile_points` (für Vorschau/Editor) |
| `POST /api/workouts/validate` | Workout-JSON prüfen + auflösen ohne Speichern (`?user=`), für die Editor-Vorschau |
| `POST /api/workouts/import` | ZWO-Upload (multipart, ≤ 1 MB) → gespeichertes Workout + Warnungen |
| `GET /api/workouts/{id}/export.zwo?user=ID` | ZWO-Download + Warnungen im Header `X-Warnings` (URL-kodiert) |
| `GET /api/history/{user}` | Läufe (neueste zuerst) |
| `GET /api/history/{user}/{run}` | summary.json |
| `GET /api/history/{user}/{run}/samples.csv` | Rohdaten |
| `DELETE /api/history/{user}/{run}` | Lauf löschen |
| `POST /api/treadmill/connect`, `POST /api/treadmill/disconnect` | Verbindung (disconnect nur ohne aktives Training) |
| `GET /api/treadmill` | Telemetrie, verbunden?, letzter Status, Fault |
| `GET /api/treadmill/errorlog` | Fehlerspeicher (`@RERRORLOG#`) |
| `POST /api/training/load` `{user, workout}` | Engine anlegen, `load`, verbinden falls nötig, `prepare` → Snapshot + PrepareReport |
| `POST /api/training/start` | START (Body `{"confirm": true}` Pflicht – Sicherheitsbestätigung) |
| `POST /api/training/pause`, `/resume`, `/skip` | Bedienung |
| `POST /api/training/adjust` `{speed_delta_kmh?, incline_delta_pct?}` | manuelle ± |
| `POST /api/training/stop` | Nutzer-STOP (Training beenden) |
| `POST /api/stop` | **Not-STOP immer**: aktives Training → `engine.stop()`, sonst `treadmill.stop()`; nie 409, nie Sperre; Antwort `{stop_confirmed}` |
| `GET /api/training` | aktueller Snapshot (oder `{"state": "idle"}`) |

### WebSocket `/ws`
- Beim Verbinden sofort `{"type": "snapshot", "data": …}` (Engine-Snapshot, sonst
  `{"state": "idle", "telemetry": …, "connected": …}`), danach ca. 1/s und bei jedem Engine-Snapshot /
  Laufband-Ereignis; Laufband-Ereignisse zusätzlich als `{"type": "event", "data": {kind, message, t}}`.
- Mehrere Clients gleichzeitig; Abbruch eines Clients stört nichts; langsame Clients verlieren alte
  Nachrichten (Queue begrenzen), nie den Server blockieren.
- Vom Client keine Befehle über WS (alles REST), nur `{"type":"ping"}` → `pong`.
- Das Training läuft ohne verbundene Clients unverändert weiter.

### Tests (Simulator, Zeitraffer, `httpx`/Starlette TestClient mit Lifespan)
- REST-CRUD Nutzer/Workouts, ZWO-Import/-Export, validate, Historie.
- Training über REST: load → start (ohne confirm → 400) → Snapshot läuft → pause/resume/skip/adjust →
  stop; Phase-0-Sperre greift serverseitig (adjust auf 10 km/h → begrenzt).
- `/api/stop` während eines laufenden Trainings und ohne Training; wartet nicht auf andere Befehle.
- WebSocket: Snapshot beim Verbinden, weitere Snapshots; Client trennt → Training läuft weiter;
  zweiter Client bekommt den aktuellen Stand.
- App-Ende (Lifespan) mit laufendem Training → STOP im Sim-Write-Protokoll, Historie gespeichert.
- Pfadangriffe (`../`) in IDs → 400/404.

## 3b Frontend – `src/myrun_training/web/static/`
- Ohne Build: `index.html`, `app.js` (ES-Module, Hash-Router), `api.js`, `ws.js` (automatische
  Wiederverbindung mit Anzeige „Verbindung zum Pi …“), `style.css`; uPlot lokal unter `vendor/uplot/`
  mit Lizenzdatei (MIT). Keine Inhalte aus dem Internet laden.
- Seiten: **Live**, **Training wählen** (Nutzer + Workout + Vorschau → Laden → Sicherheitsbestätigung →
  Start), **Bibliothek** (Liste, Import ZWO, Export, Löschen), **Editor**, **Historie** (Liste je Nutzer,
  Details mit Diagramm Tempo/Steigung/HF, Runden-Tabelle, CSV-Download), **Nutzer** (anlegen/bearbeiten,
  Paces „m:ss“), **Laufband** (verbinden, Status, Fehlerspeicher).
- Live: sehr große Ziffern (Tempo km/h, Pace min/km, Steigung %, Restzeit Intervall, Distanz, HF),
  aktuelles und nächstes Intervall, Profilgrafik mit Fortschrittsmarke, **großer roter STOP-Knopf immer
  sichtbar** (auch auf anderen Seiten, ruft `/api/stop`), Pause/Fortsetzen, Überspringen, Tempo ±,
  Steigung ±; Alarmbanner (kritisch rot, blinkend) mit Warnton (Web Audio, nach erster Berührung
  freigeschaltet); dauerhafter Hinweis „Der Not-Stopp-Schlüssel ist die eigentliche Sicherung“;
  Anzeige der aktiven Grenzen (Phase-0-Sperre deutlich).
- Editor: Blöcke/Segmente anlegen, verschieben, löschen; Segment: Label, Dauer (mm:ss) **oder** Distanz (m),
  Tempo-Modus Pace-% / km/h / halten, Start/Ende (Rampe), Steigung Start/Ende; Wiederholungsblock mit
  Anzahl; Vorschau über `POST /api/workouts/validate` (Profil, Dauer, Distanz für gewählten Nutzer,
  Fehlermeldungen an der Stelle); Speichern.
- Mobil zuerst (iPhone/iPad Safari), dunkles Thema, große Bedienflächen (≥ 48 px), Hoch- und Querformat,
  keine horizontale Scrollleiste.
- Prüfung: Playwright gegen `serve --sim` (Viewport iPhone 13, iPad, Laptop), Screenshots in `docs/img/`
  (Live während eines Simulator-Trainings, Editor, Bibliothek, Historie); ein Playwright-Test als
  pytest (überspringen, wenn Playwright fehlt), der Laden → Start → STOP über die Oberfläche prüft.
