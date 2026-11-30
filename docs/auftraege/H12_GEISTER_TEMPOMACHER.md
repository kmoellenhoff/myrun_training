# Auftrag H12: Geister-Tempomacher (bester früherer Lauf oder feste Pace) + Tempo-Schrittweite 0,5 km/h

Entscheidungen des Nutzers (30.11.2026): H12 umsetzen, **zusätzlich mit Vorgabe einer festen Pace**. Schrittweite der
Tempo-Tasten **einheitlich 0,5 km/h**. Sicherheitsregeln aus [CLAUDE.md](../../CLAUDE.md)/[AGENTS.md](../../AGENTS.md)
gelten; der Geist ist **reine Anzeige** und sendet nie etwas ans Laufband. Hintergrund: [3D_THEMEN.md](../3D_THEMEN.md),
[PLAN_3D.md](../PLAN_3D.md).

## Teil A: Tempo-Schrittweite 0,5 km/h

- Live-Seite (`pages/live.js`): „Tempo −0,5 / +0,5“ statt 0,2. Kommandozeile (`cli.py`, Training und manuelle Steuerung):
  0,5 statt 0,1. Steigung bleibt bei ±0,5 %. Konstante an einer Stelle je Seite (z. B. `SPEED_STEP_KMH = 0.5`).
- Doku und Tests anpassen (grep nach „0,2“/„0.2“/„0,1“ im Zusammenhang mit Tempo-Tasten: `BEDIENUNG.md`, `WEB_UI.md`, `CLI.md`).
- Die Grenzen (SafetyGuard, Phase-0-Sperre) greifen unverändert; Tests prüfen, dass +0,5 unter der Sperre gekappt wird.

## Teil B: Geister-Tempomacher

### Auswahl beim Laden
`POST /api/training/load` nimmt `ghost: {mode, pace_s_per_km?, run_id?}`:
- `off` (Standard, ohne Feld = aus),
- `best` – bester früherer Lauf **desselben Nutzers auf demselben Kurs**,
- `last` – letzter Lauf auf demselben Kurs,
- `pace` – feste Pace, `pace_s_per_km` 150–900 (2:30–15:00 min/km), Pflicht bei `pace`.
Ungültig → 400. `best`/`last` ohne passenden Lauf → kein Fehler, Geist aus mit Hinweis („Noch kein früherer Lauf auf dieser
Strecke“). Oberfläche `pages/training.js`: Auswahl „Geister-Läufer“ (Aus / Bester Lauf / Letzter Lauf / Feste Pace + Eingabe
mm:ss), je Nutzer gemerkt (`myrun.ghost.<user>`). Feste Pace geht **auch ohne 3D-Strecke** (dann nur Abstand in Zahlen).

### „Derselbe Kurs“ (Schlüssel)
Aus `course3d_choice` im summary.json: `kind`, `id`, `route_id`; bei `workout_generated`/`loop_adapted` zusätzlich gleiche
`workout_id` und `loop_km` (Strecke hängt vom Workout ab). Ohne 3D-Kurs: kein `best`/`last` (nur `pace`). Kandidaten: Läufe mit
mindestens 500 m. **Bester** = höchste Durchschnittsgeschwindigkeit (Distanz / Trainingszeit ohne Pausen). Funktion in
`history.py` (z. B. `HistoryStore.ghost_candidates(user_id, key)` / `ghost_series(user_id, run_id)`), Zeitreihe aus den
gespeicherten Samples: (Trainingszeit ohne Pausen, Distanz) – nur Zustand `running`, monoton, ausgedünnt (z. B. alle 5 s).
Optional `GET /api/history/{user}/ghost_candidates?...` für die Oberfläche (Name/Datum/Pace des besten bzw. letzten Laufs
anzeigen). Keine personenbezogenen Daten in Logs.

### Engine (`engine/runner.py`, eigener Abschnitt „Geist (H12)“)
- Beim Laden wird die Geist-Zeitreihe übergeben (`set_ghost(...)`), nichts liest während des Laufs Dateien.
- Geist-Zeit = **eigene Trainingszeit ohne Pausen** (läuft nur im Zustand `running`; Pause, Verbindungsverlust,
  `listen_only` halten den Geist an – er „wartet“, fair für beide). Geist-Distanz: `pace` = Zeit × (1000 / pace_s_per_km);
  `best`/`last` = Distanz aus der Zeitreihe (lineare Interpolation), nach dem Ende der Reihe bleibt er am Endpunkt stehen
  („Geist im Ziel“).
- Snapshot-Feld `ghost`: `{mode, label, distance_m, gap_m (positiv = du bist vorn), gap_s (Zeitabstand: wann der Geist
  an deiner jetzigen Distanz war bzw. sein wird), finished}`. Bei 3D-Kurs zusätzlich in `scene3d`: `ghost_progress_m`
  (Lage auf dem Kurs wie die eigene Figur: distanzgenau; bei intervallgenauer Positionierung Geist-Distanz über die
  Workout-Schritte zuordnen oder – einfacher und ausreichend – distanzgenau, im Bericht begründen) und bei Wegenetz
  `ghost_route_distance_m` (der Geist folgt **deiner** Kantenfolge, `RouteTracker.edges_ahead` verändert nichts).
- summary.json: `ghost: {mode, label, final_gap_m, final_gap_s, source_run_id?}`; Historie zeigt „Geist: 120 m voraus“ o. ä.
- Keine Wirkung auf Befehle, Offsets, ERG, Reconnect-Regeln.

### 3D-Anzeige
- Eigene Datei `3d/ghost.js` (+ ggf. `3d/ghost.css`): durchscheinende Figur (gleiches Modell wie die Läuferfigur aus
  `3d/avatar.js`, Material transparent ~0,35, leicht bläulich/geisterhaft, kein Schatten), Bewegung wie die eigene Figur
  (weich interpoliert, gleiche Positionsberechnung; bei Netz über `route.js`). Kleines eigenes Schild über dem Geist:
  „Geist · +12 m“. In der Ego-Ansicht bleibt der Geist sichtbar (nur die eigene Figur ist ausgeblendet).
- Abstandsanzeige als **eigenes** kleines Element (nicht in `3d/hud.js`, das ist Codex' Datei): z. B. oben mittig
  „Geist: 12 m hinter dir · 3 s“ in Grün (vorn) / Orange (hinten).
- Einbindung in `3d/view.js`/`3d/motion.js` (Claude-Dateien) und ein kleiner markierter Block `// H12` in `pages/scene3d.js`.
- Live-Seite: Kachel/Zeile „Geist“ mit Abstand in m und s.

## Dateien
Erlaubt: `engine/runner.py`, `history.py`, `web/api.py`, `cli.py` (nur Schrittweite), `3d/ghost.js` (+css, neu),
`3d/avatar.js`, `3d/view.js`, `3d/motion.js`, `3d/route.js`, markierte Blöcke in `pages/scene3d.js`, `pages/live.js`,
`pages/training.js`, `api.js`, `style.css`, Tests, Doku.
**Tabu (Codex H8/H4):** `3d/engine.js`, `3d/quality.js`, `3d/assets*`, `3d/props.js`, `3d/hud.js`, `3d/hud.css`,
`vendor/three/*`, Qualitäts-UI in `pages/scene3d.js`. Außerdem `fit/*`, `ble/*`, Sicherheitslogik, Verbindungsverlust-Regeln.

## Tests
- Schrittweite: Web und CLI 0,5; Kappung unter der Phase-0-Sperre.
- Kurs-Schlüssel, Kandidatenwahl (best/last, < 500 m ignoriert, anderer Kurs/Route/Workout ignoriert), Zeitreihe aus Samples
  (Pausen herausgerechnet).
- Engine mit Simulator: Pace-Geist (z. B. 6:00 min/km → nach 60 s Laufzeit 166,7 m), Pause hält den Geist an, gap_m/gap_s
  Vorzeichen, Geist im Ziel, Geist aus → kein Feld bzw. `null`; kein einziger zusätzlicher Laufband-Befehl durch den Geist.
- API: Validierung `ghost`, `best` ohne Lauf → Hinweis statt Fehler; summary enthält `ghost`.
- Statische Frontend-Tests: `3d/ghost.js` ohne `api.`/`fetch(`/`WebSocket`, Einbindung in view.js.
- Gesamtsuite grün (aktuell 827 passed + übersprungene Garmin-Tests ohne Extra).

## Doku
`docs/3D.md` (Abschnitt H12), `docs/BEDIENUNG.md` (Geist wählen, Schrittweite), `docs/WEB_UI.md`, `docs/CLI.md`,
`docs/PLAN_3D.md`/`docs/3D_THEMEN.md` (H12 erledigt). `docs/STAND.md` nicht ändern (macht der Hauptagent).
