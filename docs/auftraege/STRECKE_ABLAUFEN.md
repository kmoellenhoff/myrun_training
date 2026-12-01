# Auftrag: Modus „Strecke ablaufen“ (Entscheidungen des Nutzers, 01.12.2026)

Wunsch: Start und Stop am Laufband (Konsole), **Tempo über die Konsole**, **Steigung kommt von der Karte**.
Entscheidungen: Vorschlag aus [NAECHSTE_WUENSCHE_0112.md](NAECHSTE_WUENSCHE_0112.md) Abschnitt 3 angenommen; Stop an der
Konsole = **Pause**; **kein automatisches Trainingsende** – beendet wird nur **mit Bestätigung** nach einer Pause.

## Sicherheit (verbindlich, CLAUDE.md/AGENTS.md)
- Nur belegte Befehle. In diesem Modus sendet die App **keinen START (0x07)** und **keine Tempo-Befehle** – mit genau einer
  Ausnahme: liegt das an der Konsole eingestellte Tempo über der wirksamen Grenze (Nutzergrenze, global, **Phase-0-Sperre**),
  setzt die App das Tempo per 0x02 auf die Grenze zurück (wie heute bei ERG an), mit Hinweis.
- Steigung nur über den bestehenden Gelände-Pfad (H11b: `_apply_targets` → `_apply_incline` → `tm.set_incline`, SafetyGuard,
  nur bei laufendem Band, Ratenbegrenzung, bergab 0 %). „ERG aus“ heißt hier: auch keine Steigungsbefehle.
- STOP (Software, global) funktioniert immer und sendet STOP (08 01) wie bisher; danach Pause, nicht Ende. Der
  Not-Stopp-Schlüssel bleibt die eigentliche Sicherung.
- Verbindungsverlust-Regeln (AGENTS.md) **nicht ändern**. Falls es dort ein automatisches Beenden bei Stillstand gibt: nicht
  ändern, sondern im Bericht genau benennen (der Nutzer entscheidet gesondert).
- SafetyGuard, Befehls-Whitelist, BLE-Schicht unverändert.

## Ablauf
1. **Laden:** Trainingsseite, neue Wahl „Strecke ablaufen“ (statt Workout): Insel + Route (gemeinsame Streckenauswahl,
   Steigung fest „aus dem Gelände“, Stärke-Regler, Darstellung Kulisse/Weg folgt Band nicht nötig – Kulisse), optional Geist
   (Pace/bester/letzter Lauf auf derselben Route). Intern ein offenes „Workout“ (ein Schritt ohne Dauer/Distanzende, ohne
   Tempo-Vorgabe) oder sauberer eigener Engine-Modus – Lösung begründen; Name in der Historie z. B. „Strecke ablaufen:
   Gipfelrunde“.
2. **Bereit:** Verbinden/Vorbereiten wie bisher (FTMS-Init etc.). Anzeige: „Band an der Konsole starten“.
3. **Start an der Konsole:** Erkennt die App ein laufendes Band (Telemetrie, Schwelle wie `_belt_running_now`), beginnt das
   Training (Zustand running) ohne eigenen START; Aufzeichnung, Position auf der Route, Steigung aus dem Gelände.
4. **Stop an der Konsole** (Band steht): Zustand Pause (ohne eigenen Befehl). Weiter nur durch erneuten Start an der Konsole.
5. **Ende:** Nur über „Training beenden“ mit Rückfrage, angeboten in der Pause (bei laufendem Band erst STOP/Pause).
   Kein Zeitlimit, kein automatisches Ende, auch nicht am Routenende (Runden laufen weiter).
6. Konsolen-Steigung: wird wie bisher zum Versatz gegen die Geländesteigung.

## Simulator und Tests
- Simulator (nur `--sim`): Start/Stop und Tempo „an der Konsole“ auslösbar (falls nicht vorhanden: Sim-Endpunkte ergänzen).
- Tests: kein START/kein Tempo-Befehl außer Kappung; Kappung bei Phase-0-Sperre; Steigung nur bei laufendem Band und aus dem
  Gelände; Start/Pause/Weiter über die Konsole; STOP-Knopf → Pause; Ende nur mit Bestätigung; kein automatisches Ende
  (auch nach langem Stillstand); ERG aus → keine Befehle; Verbindungsverlust-Verhalten unverändert; Historie/FIT.
- Playwright: Laden, „Band an der Konsole starten“, Lauf, Pause, Ende mit Rückfrage.

## Dateien
`engine/runner.py` (eigener markierter Abschnitt), `web/api.py` (Laden), `ble/sim*` nur für Simulator-Konsole,
`course-choice-ui.js`/`pages/training.js`/`workout-launch.js`, `pages/live.js`, Doku (`docs/BEDIENUNG.md`, `docs/ENGINE.md`,
`docs/WEB_UI.md`). Kein Eingriff in Treadmill-Sicherheitslogik/Whitelist, `fit/*` nur falls für den Namen nötig.
Am echten Gerät offen: Nimmt der MyRun FTMS-Steigungsbefehle an, wenn das Band an der Konsole gestartet wurde?

## Nachtrag (Nutzer, 01.12.2026)
- **Gerätetest:** Der MyRun nimmt Steigungsbefehle an (offener Punkt erledigt).
- **Tempo auch über die App:** In „Strecke ablaufen“ das Tempo zusätzlich über die App einstellbar – Tasten −0,5/+0,5 km/h
  (wie der Versatz in Workouts) und **Schnellwahl 10, 12, 15 km/h**, jeweils mit **Pace in min/km** beschriftet
  (10 km/h = 6:00, 12 km/h = 5:00, 15 km/h = 4:00). Befehle 0x02 nur über den SafetyGuard (Grenzen, Phase-0-Sperre: Schnellwahl
  über der Grenze wird gekappt bzw. deaktiviert mit Hinweis), nur bei laufendem Band im Zustand running, nur mit ERG an.
  Konsolen-Änderungen werden weiter übernommen (App und Konsole gleichberechtigt; letzter Wert gilt).
- **Pace überall neben dem Tempo:** bei aktueller und bei Durchschnittsgeschwindigkeit zusätzlich die Pace anzeigen
  (Live-Seite, 3D-Einblendung, Trainingsende/Übersicht, wo Tempo-Werte stehen).

## Nachtrag „Start per App“ (Nutzer, 01.12.2026, nach dem Gerätetest)
- **Grund:** Nach dem FTMS-Init (die App meldet sich als Fernsteuerung an, Gerät im Zustand `QSWaitForStartRC`) ignoriert die
  MyRun-Konsole die Starttaste, das Band läuft nicht an. Die Festlegung „kein START der App“ oben gilt daher nicht mehr.
- **Start:** `start()` ist im Modus erlaubt und nutzt denselben Pfad wie Workouts (`tm.start` → 0x07 über SafetyGuard, Zustand
  `starting` → Band läuft → `running`; Fehler- und STOP-Rennen wie bisher). Danach **kein Tempo-Befehl** (Band läuft mit dem
  Starttempo des Geräts); Tempo per App (±0,5, Schnellwahl 10/12/15 km/h über `set_walk_speed`) oder Konsole; Steigung weiter aus
  dem Gelände; Kappung über der Grenze bleibt.
- **Pause:** STOP-Knopf (App) oder Stop an der Konsole. **Weiter per App:** `resume()` wie bei Workouts (warten, bis das Band steht,
  START, Band läuft → `running`), danach **kein Wiederherstellen des letzten Tempos** (Sicherheit: kein ungewolltes Hochfahren),
  Hinweis „Tempo per App oder Konsole einstellen“.
- **Rückfall:** Erkennt die Engine in „bereit“ bzw. Pause ein laufendes Band (Start an der Konsole, falls ein Gerät es zulässt),
  beginnt/setzt sie fort wie bisher (`_cw_begin`/`_cw_follow`). Kein Doppelstart: Ist das Band beim Klick auf „Start“ schon an
  (oder meldet der START-Vorabtest `QSRunning*`), sendet die App kein zweites 0x07; ein zweiter „Start“ im Zustand `starting`/`running`
  ist ein stiller No-op.
- **Ende** unverändert nur über „Training beenden“ mit Rückfrage in der Pause. Befehle weiter nur START 0x07, Tempo 0x02,
  Steigung 0x03, STOP 0x08; SafetyGuard, Whitelist, BLE-Schicht und Verbindungsverlust-Verhalten unverändert.
- **Oberfläche:** bereit → „Start“ (mit Sicherheitshäkchen, Trainings- und Live-Seite), Pause → „Weiter“ + „Training beenden“.
- **Simulator:** nach dem FTMS-Init ignoriert `console_start` den Start (Rückgabe `False`); `console_start_after_init=True`
  (Attribut/Parameter, in der API `works_after_init`) erlaubt ihn für Fallback-Tests.
