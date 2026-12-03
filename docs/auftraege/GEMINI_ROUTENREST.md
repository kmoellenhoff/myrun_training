# Auftrag für Google Antigravity (Gemini): Routenrest und Höhenprofil der gewählten Route

**Branch:** `gemini/routenrest` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/3D.md](../3D.md) (Abschnitte H11 Wegenetz, H11b, H16a Archipel, „Zweiseitige Wege“), [docs/ENGINE.md](../ENGINE.md).

Dies ist **Teil 2** des Auftrags [CODEX_ZWEISEITIGE_WEGE.md](CODEX_ZWEISEITIGE_WEGE.md). Teil 1 (zweiseitige Wege, Wenden)
ist fertig und in `main` gemergt, ebenso die 3D-Bedienleiste und die Workout-Restdauer. Darauf baust du auf.

Reine Anzeige: **keine** neuen Befehle ans Laufband, keine Änderung an Sicherheitslogik, Steigungsweg oder Ablauf der Engine.

## Ganz wichtig: sehr oft committen und pushen

Dein Kontingent kann mitten in der Arbeit enden. Damit nichts verloren geht und notfalls Codex nahtlos weitermachen kann:

- **Nach jedem kleinen Teilschritt committen und sofort pushen** (`git push -u origin gemini/routenrest`), mindestens alle
  15–20 Minuten Arbeit, auch bei Zwischenständen. Lieber zehn kleine Commits als ein großer.
- Jeder Commit lässt die App lauffähig und die Tests grün. Ist etwas noch nicht fertig, hinter eine kleine Abfrage legen
  (z. B. Feld nur senden, wenn berechnet) statt halbfertig einzuhängen.
- **Fortschrittsabschnitt unten bei jedem Commit mitpflegen:** erledigt, offen, nächster konkreter Schritt, Testergebnis,
  Abweichungen. So, dass jemand ohne deinen Gesprächsverlauf sofort übernehmen kann.
- **Wenn `git push` scheitert** (z. B. HTTP 403 in deiner Umgebung): nach jedem Commit zusätzlich ein Bundle schreiben,
  `git bundle create ../gemini-routenrest.bundle origin/main..HEAD`, und das im Fortschritt vermerken.

## Ziel

### A) Routenrest bei „Strecke ablaufen“

Wurde vor dem Start eine benannte Route gewählt (`RouteTracker.route_id`, Netz-Routen `network.routes[]`), zeigt

- die 3D-Ansicht im Intervall-Feld (`web/static/3d/hud.js`, Zweig `s.course_walk`, heute „offen · x km“) und
- die Live-Seite (`web/static/pages/live.js`, Bereich `walkbox` / Schrittanzeige bei `course_walk`)

„Route: 3,2 von 5,8 km · noch 2,6 km“ mit Fortschrittsbalken.

- Nach dem Ende der Route geht es wie heute offen weiter, Hinweis „Route geschafft“ (danach „offen · x km“).
- Weicht man von der Route ab oder wendet: „abseits der Route“ (kein geschätzter Rest). Kehrt man auf die Route zurück
  (wieder auf einer Kante der Route in Routenrichtung, an passender Stelle der Folge), zählt der Rest wieder.
- Ohne gewählte Route bleibt es bei „offen“.
- Archipel-Routen (H16a, `route["sequence"]`) führen Kanten der Reihe nach und dürfen Knoten mehrfach besuchen: Fortschritt
  über die Position in der Folge bestimmen, nicht nur über Kanten-IDs.
- Daten vom Server im Snapshot, z. B. `scene3d.route_progress = {"route_id", "name", "done_m", "total_m", "remaining_m",
  "state": "on"|"off"|"done"}`.

### B) Höhenprofil mit Position entlang der tatsächlichen Kantenfolge

Das Höhenprofil unten im HUD (`createElevationPanel` in `3d/hud.js`) liest heute ein festes Kursprofil
(`course.elevation.profile`) und fehlt im Wegenetz. Neu:

- Profil entlang der **tatsächlich gelaufenen** Kantenfolge (letzte ca. 1 km) plus **Vorschau der nächsten ca. 2–3 km**
  nach Wahl bzw. Vorgabe (`RouteTracker.edges_ahead`, verändert nichts), mit Positionsmarke.
- Höhen je Kante aus den Netzdaten; Gegenkanten (`~r`) haben den umgekehrten Höhenverlauf (Teil 1, `bidirectional_network`).
- Neu berechnen nur bei Änderung (Kreuzungswahl, Wenden, Kantenwechsel, Inselwechsel), **nicht** bei jedem Snapshot
  (1 Hz): Ergebnis zwischenspeichern, Schlüssel z. B. aus Segmentliste + `pending`.
- Kompakt: höchstens 200 Punkte `[[distanz_m, höhe_m], …]` in Trainingsdistanz, z. B. `scene3d.route_profile`.
- Kurse ohne Wegenetz (Rundkurse, Stadion) behalten ihr bisheriges Profil.
- Auf dem Smartphone quer nicht höher als heute; Minikarte, Kreuzungsauswahl, Geist-Feld und STOP nicht verdecken.

## Wo es im Code steht

- `src/myrun_training/courses/network.py`: `RouteTracker` (`segments`, `route_id`, `_route_edges`, `_seq`, `deviates`,
  `edges_ahead`, `summary`, `turn`), `bidirectional_network`, `base_edge_id`.
- `src/myrun_training/engine/runner.py`: `_scene3d()` (Fehler dort nur loggen, nie das Training stören – Muster mit
  `try/except` wie vorhanden), `self._route`, `self._arch`, `self._distance`.
- `web/static/3d/hud.js` (Intervall-Feld, `createElevationPanel`), `web/static/pages/live.js`, `web/static/util.js`
  (`num`, `km`, `dur`). Reine Formatierung gern in ein eigenes Modul (Muster `web/static/workout-steps.js`).

## Tests

- Server (pytest, Muster `tests/test_zweiseitig_*.py`, `tests/test_workout_rest.py`): Routenrest auf der Route, nach
  Abweichen („off“), nach Rückkehr, nach Wenden, nach Routenende („done“), Archipel-Route mit Überfahrt, ohne Route kein
  Feld; Profil nach Kreuzungswahl und nach Wenden (Vorzeichen der Steigung umgekehrt), höchstens 200 Punkte, Cache greift.
- Node-Test für die Formatierung; Playwright-Sichtprüfung mit Simulator (Muster `tests/workout_rest_check.mjs`,
  `tests/leiste3d_check.mjs`): Desktop 1280×720 und Smartphone quer, Screenshots `docs/img/routenrest_*.png`.
- Alle bestehenden Tests grün: `uv run --extra dev python -m pytest -q -x -p no:cacheprovider` und
  `node --test tests/*.test.mjs`.

## Doku

docs/3D.md (Abschnitt „Zweiseitige Wege“ bzw. neuer Unterabschnitt), docs/BEDIENUNG.md, docs/WEB_API.md (Snapshot-Felder),
docs/ENGINE.md. Relative Links prüfen. `docs/STAND.md` **nicht** ändern.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- **Erledigt:**
  - Reine Frontend-Formatierungs- und Höhenprofillogik in `src/myrun_training/web/static/route-progress.js` (`formatRouteProgress`, `resolveElevationData`, `interpolateAltitude`; nur `util.js`, kein DOM/Netz/API) samt Node-Tests in `tests/routenrest.test.mjs`.
  - Server Teil A: `RouteTracker.route_progress(distance_m)` (inkl. `route_name`, `_route_cum`, Zustände `"on"`/`"off"`/`"done"`, Abweichen, Rückkehr, Wenden, Stadion-Schleife und Archipel-Sequenzen mit mehrfach besuchten Knoten/Kanten) in `src/myrun_training/courses/network.py` + Unit-Tests in `tests/test_routenrest.py`.
  - Oberfläche 3D-Ansicht (`src/myrun_training/web/static/3d/hud.js`, `3d/hud.css`, `pages/scene3d.js`): Routenrest + Fortschrittsbalken im `course_walk`-Zweig des Intervall-Felds; `createElevationPanel` nutzt `scene.route_profile` mit gleitender `[start, end]`-Skalierung und `route_distance_m`-Marker (Fallback auf `course.elevation.profile` für Kurse ohne Netz); kompakte `.s3d-hud-bottom`-Positionierung frei von Minikarte, Kreuzungsauswahl, Werkzeugleiste, Geist und STOP.
  - Oberfläche Live-Seite (`src/myrun_training/web/static/pages/live.js`): Routenrest + Fortschrittsbalken bei `course_walk` mit benannter Route in `stepbox` und `Restdistanz`-Kachel (`on`/`done`/`off`, ohne Route unverändert `offen`).
  - Server Teil B & Engine-Anbindung: `RouteTracker.route_profile(distance_m, back_m=1000, ahead_m=2500, max_points=200)` mit kantenstabilem Cache in `courses/network.py` + Einbindung von `scene3d.route_progress` und `scene3d.route_profile` (nicht bei `follow_incline`) im `try/except`-Block von `TrainingEngine._scene3d()` (`engine/runner.py`) + erweiterte Server-/Engine-/Node-Wrapper-Tests in `tests/test_routenrest.py`.
- **In Arbeit / Offen:**
  - Nächster konkreter Schritt: Playwright-Sichtprüfung (`tests/routenrest_check.mjs`) + Screenshots (`docs/img/routenrest_3d_desktop.png`, `docs/img/routenrest_3d_phone.png`, `docs/img/routenrest_live.png`), anschließend Doku-Commit (`docs/3D.md`, `docs/WEB_API.md`, `docs/ENGINE.md`, `docs/BEDIENUNG.md` – bereits lokal vorbereitet, warten auf Screenshots für 100 % gültige Links).
  - Danach: vollständige Testsuite (`pytest` + `node --test`) und Abschluss-Review.
- **Testergebnisse:**
  - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_routenrest.py tests/test_zweiseitig_core.py tests/test_zweiseitig_engine_api.py tests/test_course_walk.py tests/test_scene3d.py`: **116 passed**.
  - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_hud_static.py tests/test_web_ui.py tests/test_leiste3d.py`: **71 passed**.
  - `node --test tests/*.test.mjs`: **73 passed**.
- **Abweichungen:**
  - Keine.




