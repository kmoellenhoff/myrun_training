# Auftrag H15: Musik und Signale (adaptiv, abschaltbar), Sprüche vorlesen

Freigabe des Nutzers (30.11.2026, „Leg mit H15 los“). Plan: [3D_THEMEN.md](../3D_THEMEN.md) (Signale: Kanonenschuss zum
Start, Schiffsglocke beim Intervallwechsel; adaptive Musik, abschaltbar; eigene oder CC0-Audios). Reine Ausgabe – nie
Befehle ans Laufband.

## Sicherheit (verbindlich)
- Der bestehende **Alarmton** (`web/static/sound.js`, kritische Alarme wie Verbindungsverlust) hat **immer Vorrang**: Solange
  ein kritischer Alarm aktiv ist, sind Musik, Signale und Vorlesen stumm (sofort ausblenden, laufendes Vorlesen abbrechen).
  Die Alarmlogik selbst (Auslösen, Wiederholen, Lautstärke, Vibration) bleibt **unverändert**; in `sound.js` nur lesende
  Ergänzungen (z. B. Zugriff auf den freigeschalteten `AudioContext`, Getter „Alarm aktiv“). Test sichert das ab.
- Der globale Schalter „Ton aus“ schaltet auch H15 stumm. Die Lautstärke von H15 bleibt deutlich unter dem Alarmton
  (eigener Gain-Knoten, Obergrenze).
- Nichts verdeckt die STOP-Leiste; kein Ton ersetzt sichtbare Warnungen.

## Klänge: selbst erzeugt (Web Audio), keine Dateien
Alle Klänge werden im Browser synthetisiert (keine Downloads, keine Lizenzfragen, winzige Größe):
- **Kanone** (Start, auf Wunsch auch bei Intervallwechsel im Stadion synchron zu H17b): tiefer Rumms aus gefiltertem Rauschen +
  Sinus-Abfall.
- **Schiffsglocke** beim Intervallwechsel (2 Schläge; letzter Abschnitt 3 Schläge), FM-/additive Glocke mit Nachhall.
- **Kilometer**: kurzes Glasen (ein heller Glockenschlag) bei jeder vollen 1-km-Marke.
- **Ziel**: kurze eigene Fanfare.
- **Stadion**: Jubel (gefiltertes Rauschen, an-/abschwellend) bei der La-Ola (H17c), nur wenn die 3D-Ansicht offen ist.
- Optional: kurzes Papageien-Krächzen vor einem Papagei-Spruch.
- **Adaptive Musik** (generativ, eigene Komposition): Seemannslied-Stimmung aus einfachen Stimmen (Bass, Akkordeon-artig,
  leichte Trommel), Tonart/Skala fest, Melodiebausteine zufällig mit festem Seed. **Keine bekannten Melodien nachbilden**
  (insbesondere keine Themen aus Piraten-Adventures). Stimmung folgt dem Abschnitt: ruhig (Einlaufen/Erholung), treibend
  (Tempo/Intervall, höheres Soll-Tempo → schneller, mehr Stimmen), aus bei Pause; weiche Übergänge (2–4 s). Leise
  Grundlautstärke, damit sie das Band nicht übertönt.

## Vorlesen (Sprüche aus H13)
- Über `speechSynthesis` des Browsers (deutsche Stimme, falls vorhanden; sonst still), nur wenn eingeschaltet.
- Nur Sprüche, die H13 ohnehin anzeigt; Anbindung lose (z. B. Ereignis aus `banter-ui.js`, kleine Ergänzung dort).
- Nie gleichzeitig mit Signalen (kurz warten), bei Alarm sofort abbrechen.

## Einstellungen (je Browser, localStorage mit try/catch)
Lautstärke (0–100 %), Musik an/aus (Standard **aus**), Signale an/aus (Standard **an**), Vorlesen an/aus (Standard **aus**).
Menü „Klang“ in der 3D-Werkzeugleiste und auf der Live-Seite (wie das Menü „Sprüche“), mit „Probe hören“.
Ton erst nach Nutzerinteraktion (Browserregel) – den vorhandenen Freischaltmechanismus aus `sound.js` nutzen.

## Dateien
Neu: `web/static/klang.js` (Synthese + Auslöser-Logik, reine Funktionen testbar), `web/static/klang-ui.js` (Menü,
Einstellungen), ggf. `klang.css`, `tests/test_h15.py`. Einbindung global (z. B. in `app.js`, damit Signale auf Live- und
3D-Seite gleich funktionieren; nur eine Instanz). Kleine markierte Blöcke `// ===== H15` in `pages/live.js`,
`pages/scene3d.js`, ggf. `banter-ui.js`. Lesende Ergänzungen in `sound.js`. Doku `docs/3D.md` (Abschnitt H15),
`docs/BEDIENUNG.md`, `docs/3D_THEMEN.md`/`docs/PLAN_3D.md`.
Nicht anfassen (Codex: Kalender-Pfad, Spruch „Vorsprung“): Kalender-Abschnitt in `web/api.py`, `pages/calendar.js`,
Kalender-Laden in `pages/training.js`, `3d/banter.js`, `3d/sprueche.*`. Tabu: Engine/Sicherheit/Befehle, `fit/*`, `ble/*`,
`3d/hud.*`, `3d/engine.js`, `vendor/three/*`, Figuren-Dateien.

## Tests
- Node-Tests mit Fake-AudioContext: Auslöser (Start, Intervallwechsel, km, Ziel, Pause → Musik aus), Musikstimmung je
  Abschnitt, Übergänge, **Alarm aktiv → alles stumm, Vorlesen abgebrochen**, globales „Ton aus“ → stumm, Lautstärke-
  Obergrenze, kein Nachholen nach Neuladen, Einstellungen/Standards.
- Statisch: `sound.js`-Alarmlogik unverändert (Vergleich der Alarmfunktionen bzw. gezielter Test), keine Dateien aus dem
  Internet, keine Audio-Dateien nötig.
- Playwright: Menü „Klang“, „Probe hören“ ohne Fehler (Headless ohne echte Ausgabe), keine JS-/CSP-Fehler.
- Gesamtsuite grün.
