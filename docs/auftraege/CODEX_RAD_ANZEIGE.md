# Auftrag für Codex: Anzeigefelder für die Rad-Oberfläche (kleiner Server-Auftrag)

**Branch:** `codex/rad-anzeige` (vom aktuellen `main`). Gemeinsame Regeln: [BRANCHES_0312.md](BRANCHES_0312.md), ebenso
[CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md), [docs/STAND.md](../STAND.md), [docs/RAD.md](../RAD.md),
[docs/PLAN_CYCLING.md](../PLAN_CYCLING.md) Abschnitt 5, [docs/ENGINE.md](../ENGINE.md), [docs/WEB_API.md](../WEB_API.md).

Parallel baut Gemini auf `gemini/rad-ui` die Rad-Oberfläche fertig ([GEMINI_RAD_UI.md](GEMINI_RAD_UI.md)) und liest die
Felder unten defensiv. **Du änderst keine Oberfläche** (`web/static/`), Gemini keinen Server. Claude führt beide zusammen.
Umfang klein (ca. 2 Stunden).

## Sehr oft committen und pushen

Nach jedem Punkt committen und sofort `git push -u origin codex/rad-anzeige`. Jeder Commit lauffähig, Tests grün.
Abschnitt „Fortschritt“ unten bei jedem Commit pflegen (erledigt, offen, nächster Schritt, Testergebnis, Abweichungen).

## Sicherheit (verbindlich)

Nur zusätzliche **Anzeige-/Lesefelder**. Kein neuer Befehl an Rolle oder Laufband, keine Änderung an Grenzen, Rampen,
Steuer-, Verbindungs- oder Abbruchwegen. Laufband-Snapshot, Lauf-Summary und Lauf-FIT bleiben **unverändert** (keine neuen
Felder bei Läufen, bestehende Tests unverändert grün). Keine persönlichen Daten.

## Punkte (je ein Commit mit Tests)

1. **Geltende Leistungsgrenze:** `snap.bike.max_power_w` = der Wert, den `BikeTrainingEngine._bounds()` als Leistungsgrenze
   liefert (Minimum aus Nutzer-, globaler und Gerätegrenze); `null` ohne Nutzer.
2. **Watt-Ziele in Schritten:** Bei Rad-Workouts enthalten `current_step`, `next_step`, `upcoming_steps` (Kurzinfo der
   Schritte, `engine/runner.py` `_step_brief` bzw. Rad-Engine) und das Workout-Profil (`profile` im Snapshot,
   `profile_points` in `workouts/model.py`) zusätzlich `power_w_start`/`power_w_end` (aufgelöste Watt). Bei Lauf-Workouts
   keine neuen Felder (Test: Lauf-Snapshot unverändert).
3. **Rad-Kennzahlen:** Rad-Zusammenfassung (`summary.json` → `totals`) mit `avg_power_w`, `max_power_w`, `avg_cadence_rpm`
   (aus der Aufzeichnung, nur gültige Werte; `null`, wenn keine). `GET /api/history/{user}` gibt sie je Fahrt mit aus
   (alte Läufe ohne die Felder bleiben lesbar).
4. **Nutzerliste:** `GET /api/users` liefert je Nutzer zusätzlich `ftp_w`, `weight_kg`, `max_power_w` (wie
   `GET /api/users/{id}`).

## Tests und Doku

Je Punkt pytest (Rad-Simulator wie `tests/test_bike_api_integration.py`, Laufen unverändert). Alle Tests grün:
`uv run --extra dev python -m pytest -q -x -p no:cacheprovider` und `node --test tests/*.test.mjs`.
Doku: docs/WEB_API.md (Felder), docs/RAD.md, docs/ENGINE.md. Relative Links prüfen. `docs/STAND.md` **nicht** ändern,
`uv.lock` nie committen.

## Fortschritt (vom Bearbeiter bei jedem Commit gepflegt)

- Punkt 1 erledigt. `bike.max_power_w` zeigt die geltende Grenze aus Profil, Konfiguration und Rolle an.
  Ohne geladenen Nutzer liefert der Rad-Snapshot `null`. Die Prüfung verwendet den bestehenden Grenzwert.
  Fünf gezielte Tests bestanden. In der Vollsuite und dem Nachlauf ab einem Timeout im bestehenden
  Rollentreibertest zusammen 1569 bestanden, 31 optionale übersprungen. Node: 88 bestanden.
  Als Nächstes folgen die Wattziele in Schritten und Profil.
- Punkt 2 erledigt. Rad-Snapshots zeigen aufgelöste Wattziele in aktuellen und folgenden Schritten sowie
  als zwei zusätzliche Werte am Ende jeder Profilzeile. Freie Abschnitte liefern `null`. Die REST-Vorschau
  bleibt beim bisherigen Profilformat. Lauf-Snapshot und Laufprofil stimmen mit `main` überein.
  Python-Vollsuite: 1572 bestanden, 31 optionale übersprungen. Node: 88 bestanden.
  Als Nächstes folgen Rad-Kennzahlen in Zusammenfassung und Historie.
- Punkt 3 erledigt. Rad-Zusammenfassungen und Historienliste liefern mittlere und höchste Leistung sowie
  mittlere Trittfrequenz aus gültigen Messwerten im Zustand `running`. Null zählt mit, fehlende Werte
  erscheinen als `null`. Die Historie zeigt `null` auch bei älteren Radfahrten ohne Kennzahlen. Alte
  Laufdaten behalten ihre Form. Simulator-Kennzahlen gegen die gespeicherte CSV geprüft.
  Python-Vollsuite: 1574 bestanden, 31 optionale übersprungen. Node: 88 bestanden.
  Als Nächstes folgen Rad-Profilwerte in der Nutzerliste.
- Punkt 4 erledigt. `GET /api/users` liefert `ftp_w`, `weight_kg` und `max_power_w` je Nutzer wie der
  Einzelabruf. Bei fehlenden Angaben liefert die Liste `null`. Die Prüfung umfasst mehrere Profile
  mit und ohne Radwerte. Python-Vollsuite: 1575 bestanden, 31 optionale übersprungen. Node: 88 bestanden.
- Abschlussprüfung: Der HTTP-Simulator lieferte alle vier Ergänzungen einschließlich einer 220-W-Grenze,
  aufgelöster Wattziele und der Kennzahlen aus dem aufgezeichneten CSV. Lauf-Snapshot und Lauf-Summary
  sowie der SHA-256-Wert des Lauf-FIT stimmen im Vergleich mit `6679d17` überein. Alle Änderungen am
  Server dienen der Anzeige. Die Oberfläche bleibt bei Gemini. [API-Felder](../WEB_API.md#radtraining)
