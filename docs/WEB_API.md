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

Beispiel-Workouts werden beim Start in eine leere Bibliothek kopiert. Ctrl+C beendet den Server sauber:
Ein laufendes Training wird mit STOP beendet und in der Historie gespeichert, danach wird getrennt (ohne
Verbindung: bis zu `reconnect_timeout_s` auf Wiederverbindung warten, dann STOP; sonst Warnung im Log).

## Fehlerformat

Fehler sind immer `{"detail": "deutsche Meldung"}`: **400** Eingabe ungültig (auch ungültige IDs),
**404** unbekannt, **409** Zustand passt nicht (z. B. Training läuft schon, kein Training geladen,
Nutzer/Workout existiert), **413** zu groß, **503** Laufband nicht erreichbar. POST/PUT mit Body brauchen
`Content-Type: application/json` (außer ZWO-Upload: multipart).

## Endpunkte

| Methode und Pfad | Zweck |
|---|---|
| `GET /api/info` | Version, `sim`, wirksame Grenzen (`phase0_locked`, `speed_limit_source`), Sicherheitshinweis |
| `GET /api/users`, `POST /api/users` | Liste, anlegen (201; 409 wenn vorhanden) |
| `GET/PUT/DELETE /api/users/{id}` | Profil lesen/ändern/löschen; Paces als `ref_paces` („m:ss“) und `ref_paces_s_per_km` |
| `GET /api/workouts[?user=ID]`, `POST /api/workouts` | Liste (mit `user`: Schätzung), anlegen (eigenes JSON) |
| `GET/PUT/DELETE /api/workouts/{id}` | lesen/ändern/löschen |
| `GET /api/workouts/{id}/resolved?user=ID` | `steps`, `summary`, `profile_points` |
| `POST /api/workouts/validate[?user=ID]` | prüfen + auflösen ohne Speichern; 200 mit `{"valid": false, "error": "…"}` bei Fehlern |
| `POST /api/workouts/import[?overwrite=true]` | ZWO-Upload (multipart, Feld `file`, ≤ 1 MB) → `{workout, warnings}` |
| `GET /api/workouts/{id}/export.zwo[?user=ID]` | ZWO-Download, Warnungen URL-kodiert (Zeilen mit `\n`) im Header `X-Warnings` |
| `GET /api/history/{user}` | Läufe, neueste zuerst |
| `GET /api/history/{user}/{run}` | `summary.json` |
| `GET /api/history/{user}/{run}/samples.csv` | Rohdaten |
| `DELETE /api/history/{user}/{run}` | Lauf löschen |
| `GET /api/treadmill` | verbunden?, Telemetrie, letzter Status, Fehler |
| `POST /api/treadmill/connect`, `/disconnect` | Verbindung (Trennen nur ohne aktives Training) |
| `GET /api/treadmill/errorlog` | Fehlerspeicher (`@RERRORLOG#`) |
| `POST /api/training/load` `{user, workout}` | Engine anlegen, verbinden, vorbereiten → `{snapshot, prepare}` |
| `POST /api/training/start` `{"confirm": true}` | START; ohne `confirm: true` → 400 |
| `POST /api/training/pause`, `/resume`, `/skip` | Bedienung |
| `POST /api/training/adjust` `{speed_delta_kmh?, incline_delta_pct?}` | manuell ± (je Befehl höchstens ±5) |
| `POST /api/training/stop` | Training beenden (Nutzer-STOP) |
| `POST /api/stop` | **Not-STOP**, siehe unten |
| `GET /api/training` | aktueller Snapshot (ohne Training `{"state": "idle", …}`) |

### Beispiele

```bash
B=http://127.0.0.1:8765; J='content-type: application/json'
curl $B/api/info
curl -X POST $B/api/users -H "$J" -d '{"id":"anna","name":"Anna","ref_paces":{"10k":"6:00"}}'
curl "$B/api/workouts?user=anna"
curl -X POST $B/api/training/load  -H "$J" -d '{"user":"anna","workout":"einlaufen-20min"}'
curl -X POST $B/api/training/start -H "$J" -d '{"confirm": true}'
curl $B/api/training
curl -X POST $B/api/training/adjust -H "$J" -d '{"speed_delta_kmh": 0.2}'
curl -X POST $B/api/stop
curl -F file=@lauf.zwo $B/api/workouts/import
curl -o out.zwo "$B/api/workouts/einlaufen-20min/export.zwo?user=anna"
```

## WebSocket `/ws`

Server → Client (JSON):

```json
{"type": "snapshot", "data": {"state": "running", "step_index": 2, "telemetry": {…}, "connected": true,
                              "limits": {"max_speed_kmh": 3.0, "phase0_locked": true, …}, …}}
{"type": "event",    "data": {"kind": "connection_lost", "message": "…", "t": "2026-11-28T18:01:46+00:00"}}
{"type": "pong"}
```

- Beim Verbinden sofort ein `snapshot` (Engine-Snapshot, sonst `state: "idle"` mit `telemetry`/`connected`),
  danach ca. 1/s und bei jedem Engine-Snapshot bzw. Laufband-Ereignis (zusätzlich `event`).
- Client → Server: nur `{"type": "ping"}` (Antwort `pong`). Befehle gehen ausschließlich über REST.
- Mehrere Clients gleichzeitig; Queue je Client begrenzt (50), langsame Clients verlieren alte Nachrichten
  bzw. werden nach 5 s Sendeblockade getrennt. Das Training läuft ohne Clients unverändert weiter.

## Sicherheitsverhalten

- **`POST /api/stop`** nimmt nie die Lebenszyklus-Sperre, wartet auf keinen anderen Befehl und liefert nie 409:
  aktives Training → `engine.stop()` (STOP, Historie), sonst direkt `treadmill.stop()`. Antwort immer 200
  `{"stop_confirmed": bool, "message": "…"}`; bei `false` (keine Verbindung / nicht quittiert) steht dort der
  Hinweis auf Band prüfen und Not-Stopp-Schlüssel. Ein Software-STOP ersetzt nie den physischen Stopp.
- **START** nur mit `{"confirm": true}` (Sicherheitsbestätigung der Oberfläche) und nur im Zustand „bereit“.
- **Grenzen serverseitig:** Tempo und Steigung laufen ausschließlich durch Engine → `MyRunTreadmill` →
  `SafetyGuard` (Minimum aus global/Nutzer/Phase-0-Sperre 3 km/h; Steigung nur bei laufendem Band).
  Es gibt keinen Endpunkt, der direkt Tempo/Steigung setzt; `adjust` ist ein Versatz zum Schritt-Soll und wird
  begrenzt (Hinweis im Snapshot unter `hints`).
- **IDs** (Nutzer, Workout, Lauf) werden in den Stores gegen `^[a-z0-9_-]{1,32}$` bzw. das Lauf-Format geprüft;
  Pfadangriffe (`../`) ergeben 400/404.
- **Cross-Site-Schutz:** Schreibende Anfragen mit `Origin`-Header einer anderen Herkunft (fremde Webseite im
  Browser) werden mit 403 abgelehnt, ebenso fremde WebSocket-Herkunft; `/api/stop` bleibt immer erlaubt.
  curl und Skripte ohne `Origin` sind nicht betroffen. Hinter einem Reverse-Proxy muss `Host` durchgereicht werden.
- Lifespan-Ende mit laufendem Training: STOP, Historie, dann trennen (siehe Start).
- Keine Zugangsdaten in dieser Phase.
