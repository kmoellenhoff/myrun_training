# Auftrag: Rückmeldungen nach dem ersten Training (Nutzer, 29.11.2026)

## 1. FIT: Höhenmeter
- Beobachtung: In Garmin Connect erscheint keine Höhenkurve. Ursache: Records tragen nur `grade`, keine Höhe;
  Session/Lap ohne `total_ascent`.
- Umsetzung (`fit/export.py`): Höhe aus Steigung × Strecke aufsummieren (je Sample:
  Δhöhe = Δdistanz × Steigung/100; Steigung bevorzugt gemessen `incline_meas_pct`, sonst Soll; negative
  Steigung ergibt Abstieg). Startwert konfigurierbar (`[fit] base_altitude_m = 100`, damit nie negativ).
  Records: `altitude` und `enhanced_altitude`; Lap und Session: `total_ascent`, `total_descent`
  (ganze Meter), optional `max_altitude`/`min_altitude`/`avg_altitude`; `grade` bleibt.
- Summary (`history`) und Historie-Ansicht: Höhenmeter anzeigen.
- Tests: synthetischer Lauf (z. B. 1000 m bei 5 % → 50 m Anstieg) mit garmin-fit-sdk und fitdecode zurücklesen.
- Hinweis an den Nutzer (nicht im Code lösbar): Ob Garmin Connect bei `sub_sport = treadmill` eine Höhenkurve
  anzeigt, ist offen. Falls nicht: Option `[fit] sub_sport = "treadmill" | "indoor_running" | "virtual_activity"`
  vorsehen (Standard `treadmill`), damit der Nutzer vergleichen kann.

## 2. Handversatz gilt bis zum Trainingsende
- Tempo ± und Steigung ± (Oberfläche, CLI, API) sind ein **globaler Versatz für den Rest des Trainings**, nicht
  mehr nur bis zum nächsten Schritt: kein Zurücksetzen beim Schrittwechsel (auch nicht bei skip).
- Wirkung: Soll = Plan (durch Grenzen gekappt, wie bisher) + Versatz; Ergebnis durch den SafetyGuard
  (Mindesttempo 0,8 km/h, Steigung ≥ 0, Maxima). Bei `hold`-Schritten Versatz wie bisher auf das gehaltene Tempo.
- Knopf/Befehl „Versatz zurücksetzen“ (Tempo und Steigung getrennt oder gemeinsam) – API
  `POST /api/training/adjust` mit `{"reset": "speed"|"incline"|"all"}`, CLI `r`.
- Anzeige: „Versatz Tempo +0,4 km/h · Steigung +1,0 % (bis Trainingsende)“.
- Historie/Ereignisse: jede Änderung des Versatzes mit Quelle (App/CLI/Konsole).

## 3. Änderungen an der Laufband-Konsole werden zum Versatz
- Das MyRun meldet geänderte Sollwerte über Machine Status 0x2ADA (`05 LL HH` Tempo 0,01 km/h,
  `06 LL HH` Steigung 0,1 %) bzw. Treadmill Data 0x2ACD (Sollwert). Wird ein **neuer Sollwert gemeldet, der nicht
  von uns stammt**, gilt er als Konsoleneingabe: neuer Versatz = gemeldeter Sollwert − aktuelles Plan-Soll
  (gekappt). Ab dann für den Rest des Trainings (wie Punkt 2).
- Erkennung „nicht von uns“: Abweichung vom zuletzt von uns gesendeten Sollwert ≥ 0,05 km/h bzw. ≥ 0,1 %, und
  kein eigener Tempo-/Steigungsbefehl ist unterwegs oder liegt weniger als 1,5 s zurück (Quittung/Notification
  des eigenen Befehls darf nicht als Konsole gelten). Nur im Zustand `running` mit ERG an.
- Wert der Konsole wird nicht „zurückgekämpft“: die Engine übernimmt ihn als Versatz und sendet beim nächsten
  Sollwertwechsel Plan + Versatz.
- Liegt der Konsolenwert über unserer Grenze, wird beim nächsten eigenen Befehl auf die Grenze gekappt
  (SafetyGuard); Hinweis anzeigen.
- Ereignis/Hinweis in der Oberfläche: „Konsole: Tempo 10,4 km/h → Versatz +0,4 km/h bis Trainingsende“.
- Simulator: Methode `console_set_speed(kmh)` / `console_set_incline(pct)`, die Sollwert ändert und 0x2ADA/0x2ACD
  meldet wie das Gerät (für Tests und die Sim-Weboberfläche; ggf. Sim-Endpunkt `POST /api/sim/console`).
- Offen am Gerät: Ob die Konsole im Zustand `QSRunningRC` überhaupt Eingaben annimmt und welche Meldungen sie
  erzeugt – die Erkennung soll mit beiden Quellen (0x2ADA und 0x2ACD) funktionieren und robust gegen fehlende
  Meldungen sein.

## 4. ERG-Modus an/aus
- Schalter „ERG-Modus“ in der Live-Bedienung (Standard an). **Aus**: die Engine sendet keine Tempo-/Steigungsbefehle
  mehr; das Training wird weiter **aufgezeichnet**, der Workout-Plan läuft weiter (Schritte wechseln nach Zeit/Distanz,
  Anzeige Soll laut Plan und Ist), Steuerung über die Konsole. **Wieder an**: aktueller Schritt, Plan + Versatz
  wird gesendet (Hinweis vorher anzeigen: „Tempo wird auf X km/h gesetzt“).
- Während ERG aus: Konsolenänderungen werden nicht als Versatz übernommen (nur aufgezeichnet).
- Pause/Fortsetzen, STOP, Sicherheitsreaktionen und Verbindungsverlust-Logik unverändert gültig. Nach einer
  Wiederverbindung bleibt ERG aus, wenn es vorher aus war (kein Weiterlaufen-Sollwert senden).
- Abgrenzung `listen_only` (Verbindungsverlust/status_stale/Dienststart): bleibt wie bisher (Schritte eingefroren,
  „Steuerung übernehmen“). „Steuerung übernehmen“ schaltet ERG an.
- API `POST /api/training/erg {"enabled": bool}` (an mit `{"confirm": true}`), Snapshot `erg_enabled`; CLI `e`.
- Historie: Zeiträume ERG aus als Ereignisse; FIT unverändert (Laps bleiben je Schritt).

## Tests
- Versatz bleibt über Schrittwechsel/skip erhalten, Grenzen greifen, Zurücksetzen.
- Konsolenänderung im Simulator → Versatz; eigene Befehle/Quittungen erzeugen keinen falschen Versatz (auch bei
  Rampen mit häufigen Befehlen); Konsole während ERG aus → kein Versatz.
- ERG aus → keine 0x02/0x03 im Sim-Write-Protokoll, Schritte laufen weiter, Aufzeichnung läuft; ERG an → Sollwert
  gesendet; nach Wiederverbindung bleibt ERG aus.
- FIT-Höhe wie oben.
