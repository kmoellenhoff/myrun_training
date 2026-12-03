# Auftrag für Codex: Zweiseitige Wege (Variante B) + Routenrest und Höhenprofil

**Branch:** `codex/zweiseitige-wege` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md),
[docs/3D.md](../3D.md) (Abschnitte H11 Wegenetz, H11b, H11c, H12 Geist, H16a Archipel, C6, Mitläufer).

## Ziel (Entscheidung des Nutzers, 03.12.2026)

Alle Wege der Inseln (Klaus Island, Vulkaninsel, Lagunen-Atoll, Nebelinsel, Archipel) sind **in beide Richtungen
laufbar**: An jeder Kreuzung darf man in jede Richtung abbiegen, und man kann **jederzeit wenden** (auch mitten auf einem
Weg). Mitläufer (Bots) kommen einem dann auch entgegen. Bisher ist das Netz gerichtet (lauter Rundkurse in einer Richtung).

Reine Anzeige- und Routenlogik: **Es kommen keine neuen Befehle an das Laufband.** Die Steigung geht wie bisher nur über
den vorhandenen Weg (Gelände → `_apply_targets` → `_apply_incline` → SafetyGuard, nur bei laufendem Band). In Gegenrichtung
kehrt sich das Gefälle um (Anstieg wird Gefälle) – das muss in der Steigungsberechnung stimmen.

## Teil 1: Zweiseitiges Netz

Vorschlag für den Entwurf (begründete Abweichungen sind erlaubt, bitte im Fortschritt notieren):

1. **Gegenkanten zentral erzeugen:** Für jede Kante `e` (from → to) eine Gegenkante mit eigener, stabiler ID (z. B.
   `e~r`, to → from), Pfad umgekehrt, Höhenverlauf umgekehrt, gleicher Name. An **einer** Stelle (z. B. in
   `courses/network.py`), angewandt auf alle Netze, die an Server und Oberfläche gehen (`island_network.py`,
   `volcano_network.py`, `lagoon_network.py`, `nebel_network.py`, `archipelago.py`, `course3d.py`/Katalog). Dann sehen
   alle Verbraucher weiter einen gerichteten Graphen, nur mit beiden Richtungen – vieles funktioniert ohne weitere Änderung.
   Ausnahmen bewusst behandeln: Fähr-/Überfahrtskanten (`ferry`, Archipel-Übergänge: Gegenrichtung nur, wenn die
   Rückfahrt fachlich passt), Stege (`deck`), Stadion-Rundkante (`stadion_runde`, Zufahrt, Rückweg).
2. **An Knoten kein stilles Wenden:** Die Kreuzungsauswahl bietet die direkte Gegenkante der ankommenden Kante nicht als
   Abbiegung an (Wenden geht nur ausdrücklich, Punkt 3). Standardwahl ohne Eingabe bleibt die gewählte Route bzw.
   `default_out`.
3. **Wenden jederzeit:** Neuer Endpunkt (z. B. `POST /api/training/turn_around`) und Knopf „Umkehren“ in der
   Kreuzungsanzeige bzw. 3D-Ansicht (`web/static/3d/junctions.js`, `pages/scene3d.js`) und auf der Live-Seite. Die Route
   wechselt auf die Gegenkante an der gespiegelten Stelle (Versatz `len − offset`); die Trainingsdistanz läuft normal
   weiter. Nur in aktiven Trainingszuständen mit Wegenetz, keine Band-Befehle. Mit kurzer Sperre gegen Doppelklick.
   „Strecke ablaufen“ und Workouts mit Inselkurs gleichermaßen.
4. **Server-Routenlogik** (`courses/network.py` `RouteTracker`, `engine/runner.py`): Position, `next_junction`,
   `choose`, `edges_ahead`, `summary`, `route_distance_m`, Wechsel beim Wenden; Archipel-Inselwechsel (H16a) und
   Stadion (H11c) weiter korrekt. Steigung aus dem Gelände (`courses/terrain_incline.py`) richtungsrichtig.
5. **3D-Darstellung** (`web/static/3d/scenery.js`, `route.js`, `motion.js`, `live_network.js`, `live_terrain.js`,
   `signs.js`, `junctions.js`): Gegenkanten **teilen sich die Geometrie** der Hinkante (Wegband nur einmal zeichnen;
   das Kantenmodell der Gegenkante ist eine gespiegelte Sicht auf das Modell der Hinkante, damit „Weg folgt Band“ (H11b,
   `live_network.js` schreibt Höhen) und C6-Korridor für beide Richtungen dieselben Höhen benutzen). Kamera und Figur
   wenden weich. Wegweiser: aus beiden Ankunftsrichtungen lesbar (z. B. zweiseitiges Schild oder je Ankunftsrichtung eine
   Tafel), Zeilen je möglicher Richtung.
6. **Geist (H12):** Kursschlüssel (`history.ghost_course_key`) bleibt für alte Läufe gültig; Läufe mit Wenden/Gegenrichtung
   werden nur mit passenden Läufen verglichen (z. B. Richtung bzw. tatsächliche Kantenfolge im Schlüssel). Der Geist läuft
   die aufgezeichnete Kantenfolge, auch mit Wenden.
7. **Mitläufer** (`web/static/3d/bots.js`, `bots_model.js`): Streuner dürfen beide Richtungen laufen (Zufallsweg ohne
   direktes Wenden am Knoten), Folger folgen weiter deiner Kantenfolge (auch beim Wenden). Node-Tests anpassen.
8. **Alles, was Kanten-IDs nutzt**, muss Gegenkanten verstehen (am besten über eine Hilfsfunktion „Basiskante“):
   FIT-GPS-Spur (`RouteGeometry`), Historie/Summary, Inselkarte (`web/static/pages/karte.js`, `karte-model.js`,
   `3d/islandmap.js`), Schätze/Ente/Abzeichen (`badges.py`, `3d/treasure.js`), Aktivitätsfotos, Kreuzungstexte.
9. **Rückwärtskompatibel:** Läuft niemand gegen die Richtung, verhält sich alles wie heute (gleiche Routen, gleiche
   Standardwahl, alte `summary.json`/Geist-Läufe lesbar). Bestehende Tests bleiben grün; neue Tests für: Gegenkanten-
   Erzeugung (Länge, Höhen umgekehrt, Fähre/Stadion-Sonderfälle), Kreuzungsauswahl ohne stilles Wenden, Wenden mitten auf
   der Kante (Position, Distanz, Steigungsvorzeichen), Archipel-Wechsel nach Wenden, Geist-Schlüssel, FIT-GPS mit Wenden.
10. Sichtprüfung mit Playwright nach dem Muster `tests/c1_follow_check.mjs` / `tests/bots_check.mjs`: Klaus Island, gegen die
    Richtung abbiegen, mitten auf dem Weg wenden, Stadion, Archipel-Überfahrt; Screenshots nach `docs/img/zweiseitig_*.png`.

## Teil 2 (danach, auf demselben Branch): Routenrest und Höhenprofil der gewählten Route

> **03.12.2026: Teil 1 ist in `main` gemergt. Teil 2 bearbeitet Gemini auf eigenem Branch:**
> [GEMINI_ROUTENREST.md](GEMINI_ROUTENREST.md) (`gemini/routenrest`). Falls Gemini nicht fertig wird, macht Codex dort weiter.

Baut auf Teil 1 auf, weil es die tatsächliche Kantenfolge braucht.

- **Routenrest bei „Strecke ablaufen“:** Wurde eine benannte Route gewählt, zeigt die 3D-Ansicht (Intervallfeld in
  `3d/hud.js`) und die Live-Seite „Route: 3,2 von 5,8 km · noch 2,6 km“. Nach dem Ende der Route geht es wie heute offen
  weiter, Hinweis „Route geschafft“. Weicht man ab oder wendet, wird der Rest bis zur Rückkehr auf die Route nicht
  geschätzt: dann „abseits der Route“. Ohne gewählte Route bleibt es bei „offen“. Daten vom Server im Snapshot.
- **Höhenprofil mit Position** im unteren HUD (`createElevationPanel` in `3d/hud.js`) entlang der **tatsächlich**
  gelaufenen bzw. vorhergesagten Kantenfolge, auch im Wegenetz (heute fehlt es dort): gelaufener Teil plus Vorschau der
  nächsten ca. 2–3 km nach Wahl/Vorgabe, nach jeder Kreuzungswahl und nach dem Wenden neu. Daten vom Server im Snapshot
  (kompakt, z. B. höchstens 200 Punkte).
- Tests (Server: Routenrest, Profil nach Wahl/Wenden) und Doku (docs/3D.md, docs/BEDIENUNG.md).

## Doku

docs/3D.md (Abschnitt „Zweiseitige Wege“), docs/BEDIENUNG.md (Wenden, Abbiegen), docs/WEB_API.md (neuer Endpunkt,
Snapshot-Felder), docs/ENGINE.md. Relative Links prüfen.

## Fortschritt (vom Bearbeiter gepflegt)

- Ausgangspunkt: Branch von `origin/main` bei `732d751`. Der unveränderte Ausgangsstand besteht die vorgegebenen
  Tests: Python 1357 bestanden, 31 übersprungen; Node fünf Testdateien bestanden.
- Teil 1 ist implementiert. Die gezielten Prüfläufe für Wegenetz, API, Geister und Archiv (241 Tests) sowie für die
  Inselkurse (169 Tests, ein optionaler Test übersprungen) waren erfolgreich. Alle acht Node-Testdateien bestanden.
- Playwright prüfte bei 7 % im Simulator die Gegenrichtung an einer Kreuzung, das Wenden in 3D und auf Live, die
  Stadionrunde rückwärts und die Überfahrt zur Vulkaninsel nach einer Wende. [Sichtprüfung und sechs Bilder](../3D.md#zweiseitige-wege)
- Die abschließende Vollprüfung bleibt auf Wunsch des Nutzers offen. Der letzte `pytest -x`-Lauf endete bei
  814 bestandenen und 31 übersprungenen Tests am Validierungstest `test_island_course_with_network_is_valid`.
  Ein neuer Kartentest hatte dem gemeinsam genutzten Kurs eine offene Teststrecke angehängt. Dieser Test arbeitet
  jetzt auf einer tiefen Kopie des Kurses. Der Gesamtlauf wurde danach auf Wunsch des Nutzers nicht neu gestartet.
- Teil 2 wartet auf ausdrückliche Freigabe.
