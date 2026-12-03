# Auftrag für Google Antigravity (Gemini): 3D-Bedienleiste, Statusanzeigen, ERG-Knopf, Minikarte

**Branch:** `gemini/3d-leiste` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md) – bitte
zuerst lesen, ebenso [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/3D.md](../3D.md) und
[docs/WEB_UI.md](../WEB_UI.md).

Betroffen ist nur die Oberfläche der 3D-Ansicht („Strecke 3D“): `web/static/pages/scene3d.js`, `web/static/3d/hud.js`,
`web/static/3d/hud.css`, ggf. `web/static/island-mode.js`, neu z. B. `web/static/3d/minimap.js`. Bitte das Intervall-Feld
in `hud.js` (Schritt, Restdauer, „Danach“) **nicht** ändern – das macht ein anderer Branch.

## Wünsche des Nutzers (03.12.2026)

1. **Anzeigen transparenter:** Die Kacheln des HUD (Tempo, Pace, Steigung, Puls, Distanz, Zeit, Intervall, Höhenprofil)
   deutlich transparenter (etwa halbe Deckkraft), Schrift bleibt durch leichten Schatten lesbar, auch vor hellem Himmel.
2. **Untere Leiste blendet aus:** Die Werkzeugleiste unten (`.s3d-tools`: FPS, Qualität, Kamera, Klang, Sprüche,
   Mitläufer, Vollbild, Tempo) blendet sich bei Mausbewegung, Antippen der Szene, Tastendruck **ein** (weiches Fading) und
   **5 s** nach der letzten Bewegung wieder **aus**. Sie bleibt sichtbar, solange ein Menü der Leiste offen ist, der
   Mauszeiger auf ihr steht oder ein Element darin den Fokus hat. Bei **automatischen Änderungen** blendet sie sich für
   5 s ein: Qualität automatisch gesenkt (`engine.onQuality`, `engine.qualityReduced`), Mitläufer reduziert
   (`onBotsReduced`), Insel-Modus geändert, ERG geändert. Der STOP-Knopf unten (gehört nicht zur Leiste) bleibt **immer**
   sichtbar. Ausgeblendet darf die Leiste keine Klicks abfangen (`pointer-events: none`), Tastatur bleibt bedienbar.
3. **„Insel: Kulisse“** (heute eigenes Feld links unten, `startIslandSwitch` in `scene3d.js`) wandert in dieselbe Leiste
   und blendet mit ihr aus. Aufgeklappt muss der Umschalter weiterhin vollständig bedienbar sein.
4. **„Pi verbunden“ / „Band verbunden“ / „ERG an“** (Statusanzeigen in `hud.js`): nur in den ersten 10 s nach Laden bzw.
   Start eines Trainings und 5 s nach jeder Änderung sichtbar, sonst ausgeblendet, **solange alles grün ist**. Alles, was
   nicht grün ist („Pi getrennt“, „Band getrennt“, „verbindet …“), bleibt **dauerhaft** sichtbar. Bei Mausbewegung/Touch
   wie die untere Leiste kurz einblenden.
5. **ERG als Knopf in die untere Leiste:** Knopf „ERG: an“/„ERG: aus“, anklickbar. **Ausschalten** sofort
   (`api.erg(false)`). **Einschalten** nur nach Rückfrage – genau wie auf der Live-Seite (`pages/live.js`: `askErg`,
   `R.ergconfirm`, Texte zu Tempo und Steigung, die beim Einschalten gesetzt werden; gleiche Texte und gleicher Ablauf,
   am besten gemeinsame Funktion statt Kopie). Das ist sicherheitsrelevant: Beim Einschalten setzt die App Tempo/Steigung
   wieder – nie ohne Bestätigung. Am Server ändert sich nichts.
6. **Minikarte unten rechts:** runde, halbtransparente Karte über der Werkzeugleiste: Inselumriss (`course.scenery.land`),
   Wegenetz (`course.network.edges[].path`), die bisher gelaufene Route hervorgehoben (`snapshot.course3d.route.edges`
   bzw. Kanten-IDs, unbekannte IDs still überspringen), eigene Position mit Blickrichtung, Mitläufer als kleine Punkte
   (optional, über `courseView.debug()`/eine kleine Getter-Funktion). Ein- und ausschaltbar per Knopf „Karte“ in der
   Leiste, Wahl im Browser gemerkt (`util.store`). Ohne Wegenetz (Stadion, Rundkurse): Umriss bzw. Kurslinie und Position.
   Leicht für schwache Geräte: Canvas 2D, Hintergrund nur bei Kurswechsel neu zeichnen, Position mit höchstens ~10 Hz.
   Koordinaten: Kursdaten in (x, y); die 3D-Welt nutzt (x, Höhe, −y). Vorbild für Kartenzeichnung: `3d/islandmap.js`,
   `karte-model.js`.
7. Nichts davon darf Kreuzungsauswahl (`.s3d-junc`), Geist-Feld, Sprechblase oder den STOP-Knopf verdecken. Smartphone
   quer und Tablet prüfen.

## Tests und Prüfung

- Node-Tests für die reine Logik (Ein-/Ausblend-Zeitsteuerung, Regeln der Statusanzeigen, Projektion der Minikarte),
  Muster `tests/auto3d.test.mjs` + Python-Wrapper wie `tests/test_auto3d.py`.
- Playwright-Sichtprüfung mit Simulator nach Muster `tests/bots_check.mjs`: Leiste nach 5 s ausgeblendet, nach
  Mausbewegung sichtbar, ERG-Rückfrage erscheint beim Einschalten, Minikarte an/aus. Screenshots
  `docs/img/3d_leiste_*.png` (1280×720 und Smartphone quer).
- Alle bestehenden Tests grün.

## Doku

docs/3D.md und docs/WEB_UI.md (Bedienleiste, Statusanzeigen, ERG-Knopf, Minikarte), docs/BEDIENUNG.md kurz.

## Fortschritt (vom Bearbeiter gepflegt)

- (noch nichts)
