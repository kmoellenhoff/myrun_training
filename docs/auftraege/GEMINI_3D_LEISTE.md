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

- **Erledigt (Schritt 1 – reine Logik & gemeinsamer ERG-Baustein):**
  - `web/static/3d/toolbar_model.js`: Zeitsteuerung der 3D-Werkzeugleiste (5 s Ausblenden, Hover/Fokus/Menü-Halten, Aktivitäts- und Auto-Änderungs-Auslöser) und Sichtbarkeitsregeln der Statusanzeigen (10 s Start-/Ladefenster, 5 s nach Änderung/Aktivität, nicht-grüne Zustände dauerhaft sichtbar); 11 Node-Tests in `tests/leiste3d_logic.test.mjs`.
  - `web/static/3d/minimap_model.js` und `web/static/3d/minimap.js`: Kreisprojektion, Koordinatentransformation 3D `(x, Höhe, −y)` → Karte `(x, y)`, Blickrichtung, gelaufene Kanten (unbekannte IDs still ignoriert), Fallback ohne Wegenetz, Canvas-2D-Komponente mit zwischengespeichertem Hintergrund und 10-Hz-Drosselung; 9 Node-Tests in `tests/minimap.test.mjs`.
  - `web/static/erg-ui.js` und Umstellung von `web/static/pages/live.js`: gemeinsamer ERG-Knopf mit sofortigem Ausschalten (`api.erg(false)`) und verbindlicher Rückfrage beim Einschalten (identische Texte).
  - Testergebnisse Schritt 1: `node --test tests/*.test.mjs` 52/52 grün; gezielte pytest (`test_web_ui`, `test_hud_static`, `test_console_erg`, `test_h11b`) 123/123 grün.
- **Erledigt (Schritt 2 – Einbindung in die 3D-Ansicht):**
  - `web/static/3d/hud.css` und `web/static/3d/hud.js`: HUD-Kacheln transparenter (`rgba(11, 16, 24, .44)`) mit Lesbarkeitsschatten; Statusanzeigen (`Pi verbunden`, `Band verbunden`, `ERG an`) mit Zeitsteuerung über `createStatusVisibility` und `revealStatus()`; Intervall-Feld unverändert.
  - `web/static/3d/bots.js`, `web/static/3d/motion.js`, `web/static/3d/view.js`: leichtgewichtige `mapState()`/`mapPositions()`-Getter und `yaw` in `debug()`.
  - `web/static/style.css` und `web/static/pages/scene3d.js`: ausblendende Werkzeugleiste (`.s3d-tools.is-hidden`, 5 s, Hover/Fokus/Menü-Halten, Auto-Einblendung bei Qualitäts-/Bot-Reduktion, Insel-Modus- oder ERG-Wechsel), Insel-Umschalter in die Leiste verschoben, ERG-Knopf mit Rückfrage über `erg-ui.js`, Minikarte unten rechts mit Knopf „Karte“ (`util.store`).
  - `tests/test_leiste3d.py`: Python-Wrapper für Node-Logiktests + statische Verdrahtungs- und Sicherheitsprüfungen.
  - Testergebnisse Schritt 2: `node --test tests/*.test.mjs` 52/52 grün; gezielte pytest (`test_leiste3d`, `test_hud_static`, `test_web_ui`, `test_h11b`, `test_bots_ui`, `test_console_erg`, `test_auto3d`) 137/137 grün.
- **Erledigt (Schritt 3 – Playwright-Sichtprüfung, Feinschliff & Doku):**
  - Feinschliff aus Browserprüfung: Fokus-Halten auf `:focus-visible`/`select`/`input` begrenzt (damit Mausklick/Touch auf Knöpfe das 5-s-Ausblenden nicht blockiert), kompakte Werkzeugleiste unter 1200 px + dynamische Höhe `--tools-h` für Tablet (1024×768), schmalere ERG-Rückfrage (`340px`, überdeckt Kreuzungsauswahl nicht), Smartphone-Querformat (`max-height: 430px`) mit rechtem HUD neben der Minikarte.
  - `tests/leiste3d_check.mjs`: vollständige Playwright-Sichtprüfung mit Simulator (1280×720, 1024×768, 844×390 quer) grün ohne Browser- oder CSP-Fehler.
  - Screenshots abgelegt: `docs/img/3d_leiste_desktop.png`, `docs/img/3d_leiste_ausgeblendet.png`, `docs/img/3d_leiste_erg_rueckfrage.png`, `docs/img/3d_leiste_smartphone_quer.png`.
  - Doku aktualisiert und alle relativen Links geprüft: `docs/3D.md`, `docs/WEB_UI.md`, `docs/BEDIENUNG.md` (`docs/STAND.md` unberührt).
- **Erledigt (Schritt 4 – Unabhängige Prüfung, Nachbesserungen & Volltests):**
  - Unabhängiger prüfender Subagent fand 1 hohen und 2 mittlere Befunde (plus 2 kleine Hinweise), alle vollständig behoben:
    - Smartphone-Querformat (`844×390`) & schmale Tablets (`≤ 960 px`): Werkzeugleiste auf eine Zeile verdichtet (`10,5 px`, 32 px Höhe), `--tools-h` für alle Höhen aktiv, kompakte Kreuzungsauswahl mittig zwischen linkem/rechtem HUD unterhalb des Geist-Felds; überlappungsfrei gegen Leiste, Minikarte, HUD, Geist und STOP im Screenshot `docs/img/3d_leiste_smartphone_quer.png` und in verschärften Playwright-Assertions bestätigt.
    - `web/static/erg-ui.js`: Bestätigungsdialog baut DOM nur bei Zustandsänderung neu auf (erhält Tastaturfokus und Klicks über 1-Hz-Snapshots), sperrt den Bestätigen-Knopf konsistent wie den Hauptknopf, unterstützt `Escape`-Abbruch und `disposed`-Guard.
    - `web/static/3d/minimap_model.js`: `course_id`-Abgleich bei asynchronem Kurswechsel ergänzt (+ Unit-Test in `tests/minimap.test.mjs`).
    - `uv.lock` gelöscht und nicht getrackt; 199/199 relative Doku-Links gültig; `docs/STAND.md`, Backend-Code und Intervall-Feld in `3d/hud.js` unberührt.
  - **Abschließende Testergebnisse:**
    - `node --test tests/*.test.mjs`: **52/52 grün**
    - Vollständige `pytest`-Suite (`-q -x -p no:cacheprovider`): **1365 bestanden, 31 übersprungen (optionale Extras), 0 fehlgeschlagen**
    - Gezielte `pytest`-Suite nach Nachbesserungen (`test_leiste3d`, `test_hud_static`, `test_web_ui`, `test_console_erg`, `test_h11b`, `test_bots_ui`, `test_auto3d`): **137/137 grün**
    - Playwright-Sichtprüfung (`tests/leiste3d_check.mjs`): **OK** (Desktop 1280×720, Tablet 1024×768, Smartphone quer 844×390, 0 Browser-/HTTP-/CSP-Fehler)
- **Abweichungen / Offen:**
  - Keine inhaltlichen Abweichungen vom Auftrag; alle Punkte 1–7, Tests, Screenshots und Doku vollständig auf Branch `gemini/3d-leiste` umgesetzt.
  - **Push-Hinweis:** `git push -u origin gemini/3d-leiste` schlug in dieser VM mit HTTP 403 (`Permission to kmoellenhoff/myrun_training.git denied`) fehl, weil das Repository nicht als Projektressource mit Schreibrechten verbunden ist. Der Branch `gemini/3d-leiste` liegt lokal vollständig committet und sauber zum Pushen bereit.
