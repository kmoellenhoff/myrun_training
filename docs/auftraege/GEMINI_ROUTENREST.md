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

- **STATUS: NOTFALL-STOPP wegen erreichtem 5h-Nutzungslimit (`resource_exhausted` beim Start des Playwright-Subagenten).** Der gesamte produktive Code (Server Teil A + B, Engine-Anbindung, Frontend-Formatierung, 3D-HUD + Höhenprofil, Live-Seite) sowie Unit-/Integrationstests und die Doku sind fertig, getestet und auf `origin/gemini/routenrest` gepusht.
- **Erledigt:**
  - `src/myrun_training/web/static/route-progress.js` + `tests/routenrest.test.mjs`: reine Formatierungs- und Höhenprofillogik (`formatRouteProgress`, `resolveElevationData`, `interpolateAltitude`; nur `util.js`, 8 neue Node-Tests).
  - `src/myrun_training/courses/network.py`:
    - Teil A: `RouteTracker.route_progress(distance_m)` (`route_name`, `_route_cum`, Zustände `"on"`/`"off"`/`"done"`, Abweichen, Rückkehr, Wenden inkl. Knotengrenzen, Stadion-Schleife, Archipel-`sequence` mit mehrfach besuchten Knoten/Kanten).
    - Teil B: `RouteTracker.route_profile(distance_m, back_m=1000, ahead_m=2500, max_points=200)` mit kantenstabilem Cache (`_profile_ver`, `_profile_cache`, Schlüssel aus `cur_idx`, `_profile_ver`, `pending`, Fensterparametern; kein Neuberechnen bei 1 Hz).
  - `src/myrun_training/engine/runner.py` (`_scene3d()`): `scene3d.route_progress` (wenn Route gewählt) und `scene3d.route_profile` (nicht bei `follow_incline`) im bestehenden `try/except`-Block. Reine Anzeige, keine Befehle ans Laufband.
  - `src/myrun_training/web/static/3d/hud.js`, `3d/hud.css`, `pages/scene3d.js`: Routenrest + Fortschrittsbalken im `course_walk`-Zweig; `createElevationPanel` nutzt `scene.route_profile` mit `[start, end]`-Skalierung und `route_distance_m`-Marker (Fallback auf `course.elevation.profile`); `scene3d.js` reicht `loadedCourse` an `hud.update` weiter; kompakte `.s3d-hud-bottom`-Positionierung.
  - `src/myrun_training/web/static/pages/live.js`: Routenrest + Fortschrittsbalken bei `course_walk` mit Route in `stepbox` und `Restdistanz`-Kachel (`on`/`done`/`off`, ohne Route `offen`).
  - `tests/test_routenrest.py`: Server-Unit-Tests (Teil A + B inkl. Cache, Wenden, Kreuzungswahl, 200-Punkte-Grenze, Archipel), Engine-Snapshot-Tests (`course_walk` mit/ohne Route, `island_follow`, Nicht-Netz-Kurse, Whitelist), Node-Test-Wrapper und `/route-progress.js`-Asset-Test.
  - Doku aktualisiert: `docs/3D.md` (neuer Unterabschnitt `### Routenrest und Höhenprofil`), `docs/WEB_API.md`, `docs/ENGINE.md`, `docs/BEDIENUNG.md`. **Achtung:** Die drei Screenshot-Links in `docs/3D.md` (`img/routenrest_3d_desktop.png`, `img/routenrest_3d_phone.png`, `img/routenrest_live.png`) verweisen auf die noch ausstehenden Simulator-Screenshots (alle übrigen 184 relativen Links geprüft und gültig). `docs/STAND.md` unberührt.
- **Offen / Nächster konkreter Schritt (nahtlos übernehmbar für Codex):**
  1. `tests/routenrest_check.mjs` nach Muster `tests/workout_rest_check.mjs` / `tests/leiste3d_check.mjs` erstellen und gegen Simulator + Playwright ausführen:
     - `course_walk` mit benannter Route (z. B. `gipfelrunde` oder `dorfrunde` auf `klaus_island`) → Screenshots `docs/img/routenrest_3d_desktop.png` (1280×720), `docs/img/routenrest_3d_phone.png` (844×390 quer, prüfen dass `.s3d-hud-profile` kompakt bleibt und nichts verdeckt: Minikarte, Kreuzungsauswahl, Geist, STOP) und `docs/img/routenrest_live.png` (1280×800).
     - Im selben Skript prüfen: Wenden (`/api/training/turn_around`) → `abseits der Route` + aktualisiertes Höhenprofil; Gegenprüfung `load_course` ohne `route_id` → kein `route_progress`, Anzeige `offen`, Höhenprofil bleibt sichtbar.
     - Screenshots visuell prüfen und ggf. CSS-Feinschliff an `.s3d-hud-bottom` / `.val.mmss` falls auf 844×390 oder schmaler Live-Ansicht etwas knapp sitzt.
  2. Vollständige Testsuite ausführen (`uv run --extra dev python -m pytest -q -x -p no:cacheprovider`, `rm -f uv.lock`, `node --test tests/*.test.mjs`).
  3. Abschluss-Review gegen `GEMINI_ROUTENREST.md`, Sicherheitsregeln und relative Markdown-Links (inkl. der 3 neuen PNGs), dann diesen Abschnitt finalisieren, committen und auf `gemini/routenrest` pushen.
- **Testergebnisse (vor Notfall-Commit):**
  - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_routenrest.py tests/test_zweiseitig_core.py tests/test_zweiseitig_engine_api.py tests/test_course_walk.py tests/test_scene3d.py`: **116 passed**.
  - `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_hud_static.py tests/test_web_ui.py tests/test_leiste3d.py`: **71 passed**.
  - `node --test tests/*.test.mjs`: **73 passed**.
  - Vollständige `pytest`-Suite steht noch aus (siehe Punkt 2 oben).
- **Abweichungen:**
  - Keine am Code; vorzeitiger Abbruch nur wegen 5h-Kontingent vor Playwright-Sichtprüfung und Vollsuite.





