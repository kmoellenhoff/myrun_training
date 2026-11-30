# Auftrag: Inselkarte 3D – starke Überhöhung, feines Gelände, Wasserrand (nach H11c)

Entscheidung des Nutzers (30.11.2026): **In der Übersicht (Inselkarte) stark überhöht, beim Laufen gedeckelt.**

- Inselkarte (`3d/islandmap.js`, `pages/karte.js`): Überhöhung standardmäßig **6×**, Regler „Überhöhung 1×–10×“ (je
  Browser gemerkt). Nur Gelände und Wege werden höher; Objekte (Palmen, Gebäude, Statue) behalten ihre Proportionen und
  stehen auf dem angehobenen Gelände; Beschriftungen folgen der neuen Höhe.
- Dafür in `3d/terrain.js`/`3d/scenery.js` eine Option für `buildCourse`/`createPathModel` (z. B. `maxDisplayRange`),
  die den Deckel `MAX_DISPLAY_RANGE_M` (90 m) für die Karte aufhebt; **ohne Option bleibt das Verhalten beim Laufen
  unverändert** (Deckel bleibt, Test sichert das ab).
- Feines Gelände über die ganze Insel für die Karte (Option, z. B. `fineEverywhere`), damit Hügel nicht kantig wirken;
  Leistungsbudget der Karte prüfen (Qualitätsstufe beachten).
- Schönheitsfehler: quadratisch begrenzte Wasserfläche (Rand sichtbar) und beiger Geländeblock westlich der Insel
  (Ansicht aus Nordosten) beheben.
- Tests (Option wirkt nur mit Angabe; Laufansicht unverändert), Screenshots `docs/img/karte_web_3d_*` und
  `klaus_island_karte_3d*.png` neu erzeugen (`tools/island_map_3d/render.mjs`), Doku `docs/KLAUS_ISLAND_KARTE.md`.
