# Auftrag H17: Piraten-Sportfest im Innenraum der 400-m-Bahn

Freigabe des Nutzers (30.11.2026): Plan aus [3D_THEMEN.md](../3D_THEMEN.md#innenraum-der-400-m-bahn-piraten-sportfest-planung-30112026-wunsch-des-nutzers--noch-nicht-umsetzen)
umsetzen, mit der Änderung **Affenaugen leuchten bei jeder vollen 1-km-Marke** (nicht je Runde). Reine Anzeige – keine
Befehle ans Laufband, keine Änderung an Engine/Sicherheit. Leitfaden „Hommage ja, Nachbau nein“ verbindlich (eigene
Low-Poly-Modelle, keine geschützten Namen/Designs/Zitate; Totenkopfflagge, Kanonen, Schiffe, Papagei sind frei).

Reihenfolge in drei Häppchen, je eigener Commit (der Hauptagent committet nach Prüfung):

## H17a – statische Kulisse

Innenraum = Rechteck zwischen den Geraden (84,39 m) plus zwei Halbkreise (Innenradius 36,5 m), siehe
`courses/track400.py`. Platzierung **deterministisch** in `track400.py` als `scenery.objects` (fester Seed; Validator
`courses/course3d.py` ggf. um die neuen Typen erweitern). Zonen:

| Zone | Inhalt (Typ-Vorschläge) |
|---|---|
| Mitte | `monkey_statue_5` (vorhanden, groß skaliert ~2,5×) auf fünfeckigem Sockel; **Schatzkarte auf dem Rasen** (`map_decal`: Canvas-Textur flach auf dem Rasen, gestrichelter Weg, großes X am Sockel, Kompassrose) |
| Innenraum Gegengerade | **gestrandetes Piratenschiff** (`pirate_ship`: Rumpf schräg im Rasen, Mast, Großsegel mit Canvas-Textur für die Rundenzahl, Totenkopfflagge eigener Gestaltung) |
| Innenraum Zielgerade | **Wurfanlage:** `shot_ring` mit Kanonenkugeln, `hammer_cage` mit Anker, `javelin_runway` mit Harpunen, `barrel` als Zielscheibe |
| Halbkreis Kurve 1 | **Wassergraben** (`water_pit`) mit großer **Gummiente** (`duck`, ~3×), `plank` als Sprungbrett, `kraken` (2–3 Tentakel) |
| Halbkreis Kurve 2 | **Sandgrube** (`sand_pit`) als Ausgrabung: halb vergrabene `chest`, `shovel` ×2, `wheelbarrow` mit Gold, Grabungsfähnchen |
| Rasenrand | `chest` an jeder 100-m-Marke (4 je Runde), 2–4 Palmen, davon zwei mit `hammock` + schlafendem Piraten (`pirate_npc`, eigene Gestaltung: Kopftuch, Ringelshirt, Stiefel), `bottle` (Flaschenpost) |
| Start/Ziel | zwei `cannon` am Rasenrand neben der Ziellinie (die Bar „Zum Laufenden Fass“ steht schon an der Zielgeraden) |

Regeln:
- **Sicht und Bahn frei:** in einem Streifen von 3 m innerhalb der Innenkante nichts höher als 1,2 m; hohe Objekte
  (Schiff, Statue, Käfig) mindestens 10 m von der Innenkante. Nichts auf der Bahn. Test in Python prüft das anhand
  einer Höhentabelle je Typ.
- **Leistung:** gemeinsame Materialien, Instancing für Wiederholungen (Truhen, Kugeln, Fähnchen), Budget ≤ 80 Objekte
  und < 60 000 Dreiecke für den Innenraum. Qualitätsstufe „niedrig“: nur Statue, Schiff, Truhen, Karte (Stufen siehe
  `3d/quality.js`, nur lesen).
- Neue Modelle in **eigener Datei** `3d/stadium_props.js` (prozedural, Stil wie `props.js`: flache Farben, Low-Poly);
  vorhandene Bausteine aus `props.js`/GLB-Assets (Truhe, Boot, Palme, Fass) über die bestehende Schnittstelle
  `createProps(...).make/instanced` wiederverwenden. Einbindung im Stadion-Zweig von `3d/scenery.js` als markierter
  Block `// ===== H17`.

## H17b – Reaktionen auf den Lauf (eigene Datei `3d/stadium_fun.js`, nur Snapshot-Daten, kein `api`/`fetch`)

- **Affenaugen bei jeder vollen 1-km-Marke:** wenn `distance_m` eine volle 1000-m-Marke überschreitet (unabhängig von
  der Lage in der Runde), leuchten die Augen **aller fünf Köpfe** ~6 s (Emissive + kleines Glühen), dann aus. Keine
  Zählung je Runde. Die Köpfe drehen sich langsam zur Läuferfigur. Nach Seiten-Neuladen kein nachträgliches Aufleuchten
  für schon passierte Marken.
- **Truhen öffnen sich** beim Vorbeilaufen (Deckel auf, Goldglanz) und schließen wieder, wenn die Figur > 150 m weg ist
  (nächste Runde erneut).
- **Segel zeigt die Runde:** „Runde N“ mit N = floor(distance/400) + 1.
- **Kanonen:** Rauchwolke/Konfetti beim Start und bei jedem Intervallwechsel (Schrittindex im Snapshot).
- **Gummiente** wechselt jede Runde die Stelle im Wassergraben (deterministisch aus der Rundenzahl).
- **Hängematten-Pirat** wacht auf und winkt, wenn das Soll-Tempo des aktuellen Schritts höher ist als das des vorigen;
  schläft nach ~20 s wieder ein.
- Animationen nur in den Stufen „mittel“/„hoch“ und nur, wenn die Figur nah genug ist (< 150 m) bzw. für die Statue
  immer (zentral sichtbar). Die reine Logik (km-Überschreitung, Runde, Entenstelle, Aufwachen) als kleine reine
  Funktionen exportieren, damit sie testbar sind (z. B. Node-Test oder Python-Spiegel; vorhandene Testmuster prüfen).

## H17c – Publikum und Ferne

- **Piraten-Fans** auf den Tribünen (instanziert, sehr einfache Figuren mit Flaggen), **La-Ola-Welle** bei jedem vollen
  Kilometer (gleiche Auslösung wie die Affenaugen).
- **Papagei** auf einem Flutlichtmast (Kopfnicken, gelegentliches Flattern).
- **Geisterschiff** in der Ferne auf dem Meer hinter den Tribünen (durchscheinend, langsam treibend, nur bei
  „mittel“/„hoch“).

## Dateien

Erlaubt: `courses/track400.py`, `courses/course3d.py` (nur Objekttypen), neue `3d/stadium_props.js`, neue
`3d/stadium_fun.js`, markierte Blöcke `// ===== H17` in `3d/scenery.js` und `3d/view.js` (nur Weitergabe des Snapshots an
`stadium_fun`), Tests, Doku (`docs/3D.md` Abschnitt H17, `docs/3D_THEMEN.md`/`docs/PLAN_3D.md` als erledigt, Screenshots
`docs/img/3d_h17_*.png`).

**Nicht anfassen (Codex arbeitet an auswählbaren Figuren):** `3d/avatar.js`, `3d/ghost.js`, `3d/motion.js`,
`3d/assets*`, `users.py`, Nutzer-Seite, Figuren-Teil von `pages/scene3d.js` und `view.js` (außer dem kleinen H17-Block).
Ebenfalls tabu: `3d/engine.js`, `3d/quality.js` (nur lesen), `3d/hud.*`, `vendor/three/*`, Engine, `fit/*`, `ble/*`.

## Tests und Prüfung

- Python: Objekte deterministisch, alle im Innenraum, Freistreifen-/Höhenregel, Objektbudget, Validator akzeptiert sie;
  Klaus Island und andere Kurse unverändert.
- Statisch: neue JS-Dateien ohne `api.`/`fetch(`/`WebSocket`, Einbindung in scenery.js/view.js, Typen vorhanden.
- Logik-Tests der reinen Funktionen aus `stadium_fun.js` (km-Überschreitung inkl. 2,5 Runden = 1 km, Runde, Ente).
- Playwright (Simulator, `kind: track_400`, Chromium/SwiftShader): Übersicht von oben/schräg, Verfolgerkamera, Moment
  „Affenaugen leuchten“ (Zeitraffer bis 1 km), keine JS-/CSP-Fehler. FPS „hoch“ vorher/nachher im Bericht.
- Gesamtsuite grün (aktuell 868 passed).
