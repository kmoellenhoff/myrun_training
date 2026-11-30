# Auftrag H13: Papagei-Sprüche und Laufduell

Freigabe des Nutzers (30.11.2026, „ja, H13“). Plan: [3D_THEMEN.md](../3D_THEMEN.md) (Spielideen: Papagei kommentiert
Vorsprung/Rückstand, Laufduell mit Sprüchen). Reine Anzeige – nie Befehle ans Laufband.

## Leitfaden (verbindlich)
- **Nur eigene Texte**, deutsch, freundlich-frech, familientauglich, Piratenton. **Keine Zitate oder Abwandlungen**
  bekannter Spiele/Filme (insbesondere keine Sprüche aus Piraten-Adventures der 90er, keine „Beleidigungs-Fechten“-Paare,
  keine geschützten Namen). Kein Spott über Körper, Gewicht, Alter o. Ä.; Sticheleien nur über Tempo/Geist/Durchhalten.
- Das „Duell“ wird **durch Laufen** beantwortet (Tempo halten), nicht durch Auswahl von Antworten.

## Inhalt
- Spruchsammlung `web/static/3d/sprueche.json` (erweiterbar, Format mit `version`, Kategorien → Liste von Texten, optional
  Platzhalter wie `{gap_m}`, `{km}`, `{lap}`). Kategorien mindestens: `start`, `km` (volle km), `interval_start_hard`
  (Duell-Auftakt des Geisterkapitäns), `interval_held` (Tempo gehalten), `interval_missed`, `ghost_overtaken_by_you`,
  `ghost_overtakes_you`, `ghost_gap_grows`, `ghost_gap_shrinks`, `ghost_finished`, `finish`, `pause`, `resume`, `stadium`
  (Einlauf ins Stadion), `summit` (oben am Gipfel). Je Kategorie 8–15 eigene Sprüche.
- Logik `web/static/3d/banter.js` (rein, ohne `api`/`fetch`/`WebSocket`, ohne THREE): bekommt Snapshots, erkennt Anlässe,
  wählt Sprüche (je Kategorie gemischt ohne Wiederholung, bis alle durch sind; fester Seed je Lauf), Mindestabstand
  zwischen zwei Sprüchen (Häufigkeit „selten“ 90 s / „normal“ 45 s / „oft“ 20 s; wichtige Anlässe wie Überholen dürfen
  vordrängeln). Sprecher je Anlass: **Papagei** (Lob, km, Hinweise) oder **Geisterkapitän** (Sticheleien, Duell; nur mit
  aktivem Geist H12). Ohne Geist nur Papagei-Anlässe.
  - Duell: Beginn eines Intervalls mit höherem Soll-Tempo als das vorige → Auftakt; am Intervallende: „gehalten“, wenn
    das gemessene Tempo im Mittel ≥ Soll − 0,3 km/h war (nur Zeiten im Zustand running), sonst „verpasst“.
  - Geist: Überholen in beide Richtungen (Vorzeichenwechsel von gap_m mit Hysterese 5 m), Abstand wächst/schrumpft über
    Schwellen (25/100/250 m), Geist im Ziel.
  - Ort: Stadion-Einfahrt (Kante `stadion_*` im Snapshot), Gipfel (Kante/Knoten der Fächerpalmenhöhe, höchster Punkt),
    jeweils höchstens einmal pro Passage.
  - Kein Nachholen nach Seitenneuladen (erster Snapshot setzt nur den Stand).
- Anzeige: Sprechblase in der 3D-Ansicht (oben mittig unter der Geist-Anzeige bzw. versetzt, nie über STOP/HUD-Werten;
  Papagei- bzw. Kapitänssymbol als eigenes kleines SVG; Einblenden, ~6 s, Ausblenden) über einen kleinen markierten Block
  `// ===== H13` in `pages/scene3d.js` und eigene `3d/banter.css`. Live-Seite: letzte Zeile als kleine Zeile/Kachel
  (`pages/live.js`). Barrierearm: `aria-live="polite"`.
- Einstellungen je Browser (localStorage mit try/catch): Sprüche an/aus, Häufigkeit selten/normal/oft, Geisterkapitän
  an/aus – in der Werkzeugleiste der 3D-Ansicht (kleines Menü) und auf der Live-Seite.
- Keine Sprachausgabe in H13 (Ton kommt mit H15); Hinweis in der Doku.

## Dateien
Neu: `3d/sprueche.json`, `3d/banter.js`, `3d/banter.css`, `tests/test_h13.py`. Kleine markierte Blöcke in
`pages/scene3d.js` und `pages/live.js`. Doku `docs/3D.md` (Abschnitt H13), `docs/3D_THEMEN.md`/`docs/PLAN_3D.md` (erledigt),
`docs/BEDIENUNG.md`.
Nicht anfassen (Codex, Figuren): `3d/avatar.js`, `3d/ghost.js`, `3d/motion.js`, `3d/assets*`, `users.py`, Nutzer-Seite und
den Figuren-Teil in `pages/scene3d.js`. Tabu: Engine/Sicherheit/Befehle, `fit/*`, `ble/*`, `3d/hud.*`, `3d/engine.js`,
`vendor/three/*`.

## Tests
- JSON gültig, alle Pflicht-Kategorien mit ≥ 8 Einträgen, keine Duplikate, Platzhalter bekannt, Länge ≤ 120 Zeichen;
  Liste verbotener Begriffe (geschützte Namen aus dem Leitfaden) kommt nicht vor.
- Node-Tests der Logik (Muster `tests/test_h12.py`/`test_h17.py`): Anlässe aus Snapshot-Folgen (Überholen mit Hysterese,
  Schwellen, Duell gehalten/verpasst, km, Stadion, kein Nachholen), Mindestabstand je Häufigkeit, keine Wiederholung,
  aus = nichts, ohne Geist keine Kapitänssprüche.
- Statisch: `3d/banter.js` ohne `api.`/`fetch(`/`WebSocket`; Einbindung in scene3d.js/live.js.
- Playwright: Sprechblase sichtbar (Simulator, Pace-Geist, Zeitraffer), keine Überdeckung von HUD/STOP, keine JS-/CSP-Fehler.
- Gesamtsuite grün.
