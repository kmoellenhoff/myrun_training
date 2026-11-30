# Auftrag H11c: Klare Streckenauswahl beim Training, Stadion als Ort auf Klaus Island

Entscheidungen des Nutzers (30.11.2026): Die bisherige Auswahl „3D-Strecke“ (mit Route und Rundenlänge) ist verwirrend.
Neue Gliederung in drei Fragen; feste Kulisse ist Standard; „Runde an Workout angepasst“ bleibt (als Option der
Workout-Strecke); „Weg folgt Band“ bleibt. Die 400-m-Bahn ist kein eigener Kurs mehr, sondern ein **Ort auf Klaus Island**
mit Route, auf die man unterwegs abbiegen kann. Reine Anzeige außer dem schon bestehenden Modus „Steigung aus dem
Gelände“ (H11b, Regeln unverändert). Startet erst nach H17a/b (Stadion-Innenraum, `3d/stadium_props.js`,
`3d/stadium_fun.js`).

## Teil A: Training laden – drei Fragen (pages/training.js)

1. **Strecke** (anklickbare Karten, Einfachauswahl; Standard **Klaus Island**):
   - **Klaus Island** → Auswahl **Route**: Küstenrunde 10 km (Standard), Dorfrunde, Leuchtturmschleife, Gipfelrunde,
     Wrackstrand-Runde, Große Inselrunde, **Stadion (400-m-Bahn)** – jeweils mit Länge.
   - **Workout-Strecke** (Hügel folgen dem Workout) → Häkchen **„als Runde von x km“** (bisher `loop_adapted`, Eingabe km
     nur dann sichtbar).
   - **Keine 3D-Strecke**.
2. **Steigung** (nur Klaus Island): **aus dem Workout** (Standard) | **aus dem Gelände der Insel** (+ Regler Stärke 0–100 %).
3. **Darstellung** (nur Klaus Island mit „Steigung aus dem Workout“): **feste Kulisse** (Standard) | **Weg folgt Band**.

Abbildung auf die bestehende API (bleibt kompatibel): Klaus Island + Workout + Kulisse = `island_fixed`; + Weg folgt Band =
`island_follow`; + Gelände = `island_terrain`; jeweils mit `route_id`. Workout-Strecke = `workout_generated`, mit Häkchen
`loop_adapted` + `loop_km`. Gemerkt je Nutzer wie bisher (alte gespeicherte Werte sinnvoll übernehmen). Geister-Auswahl
(H12) und Umschalten des Insel-Modus im Lauf (H11b) bleiben. Kurze Erklärtexte je Karte (eine Zeile).

## Teil B: Stadion auf Klaus Island

- Platz: im Inselinneren nahe **Salzmuschelkai** (Hafen, Start), flache Fläche für Bahn + Tribünen (ca. 200 × 120 m).
  Gelände dort einebnen (Höhenfunktion der Insel in `courses/island3d.py` und `3d/terrain.js`), Lage deterministisch,
  nicht im Wasser, keine Überschneidung mit Wegen/Objekten (Palmen/Felsen dort entfernen).
- Bahn mit Normmaßen wie `courses/track400.py` (Geraden 84,39 m, Radius 36,5 m, Messlinie +0,3 m), Tribünen, Bar an der
  Zielgeraden und **Innenraum aus H17** (`buildStadiumInfield` o. ä. aus `3d/stadium_props.js`, Reaktionen aus
  `3d/stadium_fun.js`) mit Versatz/Drehung einsetzen.
- **Wegenetz** (`courses/island_network.py`): neue Kreuzung an der Küste beim Hafen → Kante „Stadionzufahrt“ zum
  Stadionknoten an der Ziellinie; **Rundkante „Stadionrunde“ (400 m, Knoten → derselbe Knoten)**; Kante zurück zur Küste.
  Am Stadionknoten Kreuzung „Noch eine Runde“ / „Zurück zur Küste“. Vorgabe dort: bei Route „Stadion“ die Rundkante,
  sonst „Zurück zur Küste“ (spätere Kreuzungen folgen wieder der gewählten Route, wie H11b). `courses/network.py` und
  `RouteTracker` müssen Schleifenkanten (from == to) sicher unterstützen (Tests).
- **Route „Stadion“** (`stadion`): Start auf der Bahn an der Ziellinie, Runden; Länge der Route = 400 m.
- Steigung: auf Bahn und Zufahrt flach (Gelände-Modus ergibt 0 %).
- GPS/FIT (H10) und Historie folgen der Kantenfolge wie bisher; Geist (H12) und Kurs-Schlüssel funktionieren auch mit
  Stadionrunden.
- **Alte Läufe** mit `track_400` bleiben in der Historie lesbar (Skizze/GPS wie bisher). `kind: track_400` beim Laden
  bleibt über die API möglich (Kompatibilität), wird in der Oberfläche aber nicht mehr angeboten – oder intern auf
  Klaus Island + Route `stadion` abgebildet; Entscheidung im Bericht begründen.

## Dateien
`pages/training.js`, `courses/island3d.py`, `courses/island_network.py`, `courses/network.py`, `courses/track400.py`
(nur falls Geometrie geteilt wird), `courses/catalog.py`, `courses/geomap.py`, `web/api.py`, `3d/terrain.js`,
`3d/scenery.js`, `3d/route.js`, `3d/junctions.js`, `3d/signs.js`, Einbindung von `3d/stadium_props.js`/`stadium_fun.js`,
Tests, Doku (`docs/BEDIENUNG.md`, `docs/WEB_UI.md`, `docs/3D.md` Abschnitt H11c, `docs/PLAN_3D.md`).
Nicht anfassen, solange Codex an den Figuren arbeitet: `3d/avatar.js`, `3d/ghost.js`, `3d/motion.js`, `3d/assets*`,
`users.py`, Nutzer-Seite. Tabu wie immer: Engine-Befehle/Sicherheit, `fit/*` (außer über geomap), `ble/*`, `3d/hud.*`,
`3d/engine.js`, `vendor/three/*`.

## Tests
Auswahl → API-Abbildung (alle Kombinationen), gespeicherte Altwerte; Netz mit Schleifenkante (RouteTracker, Kreuzung,
mehrere Runden, Abbiegen rein/raus, Route `stadion`); Stadion im Inselinneren flach und trocken, keine Kollision; GPS
der Stadionrunden; Gelände-Modus im Stadion 0 %; alte `track_400`-Historie; Playwright: Auswahl-Dialog (Screenshots),
Abbiegen ins Stadion und hinaus, Stadion mit Innenraum auf der Insel. Gesamtsuite grün.
