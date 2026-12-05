# Aufträge auf eigenen Branches (03.12.2026)

Voneinander unabhängige Aufträge, jeder auf **einem eigenen Branch**. Gemergt wird erst nach Prüfung durch Claude
(Code lesen, Tests, Simulator). Bis dahin bleibt `main` unverändert und voll funktionsfähig.

**Stand 05.12.2026:** Alle bisherigen Branches sind geprüft und in `main` gemergt, zuletzt `claude/status-auto` und `gemini/trainingswerte` (inkl. `codex/trainingswerte`, 05.12.2026). Neue Arbeit zweigt vom aktuellen `main` ab.

| Auftrag | Branch | Werkzeug | Schwierigkeit |
|---|---|---|---|
| [Zweiseitige Wege (Variante B) + Routenrest/Höhenprofil](CODEX_ZWEISEITIGE_WEGE.md) | `codex/zweiseitige-wege` | Codex (ChatGPT) | komplex |
| [3D-Bedienleiste, Anzeigen, ERG-Knopf, Minikarte](GEMINI_3D_LEISTE.md) | `gemini/3d-leiste` | Google Antigravity | einfach bis mittel |
| [Workout-Schritte und Restdauer](GEMINI_WORKOUT_REST.md) | `gemini/workout-rest` | Google Antigravity | einfach bis mittel |
| [Routenrest und Höhenprofil (Teil 2)](GEMINI_ROUTENREST.md) | `gemini/routenrest` | Google Antigravity (sonst Codex) | mittel |
| [Radfahren: Bluetooth Rolle + Radmodus Engine](CODEX_RAD.md) | `codex/rad` | Codex (ChatGPT) | komplex |
| [Neuer Startablauf und Menü](GEMINI_STARTABLAUF.md) | `gemini/startablauf` | Google Antigravity | mittel |
| [Rad-Oberfläche (S2): Startablauf Rad, Rolle, Profil, HUD, Radfigur](GEMINI_RAD_UI.md) | `gemini/rad-ui` | Google Antigravity (sonst Codex) | mittel bis komplex |
| [Anzeigefelder für die Rad-Oberfläche (Server)](CODEX_RAD_ANZEIGE.md) | `codex/rad-anzeige` | Codex (ChatGPT) | einfach |
| [Rad-Feinschliff: Startleistung, Kopfzeile, Smartphone quer](GEMINI_RAD_FEINSCHLIFF.md) | `gemini/rad-feinschliff` | Google Antigravity (sonst Codex) | einfach bis mittel |
| [Startablauf behält seinen Stand, schlankeres Menü](CODEX_NAVIGATION.md) | `codex/navigation` | Codex (ChatGPT) | mittel |
| [Workout-Editor ausbauen, Rad-Texte](CODEX_EDITOR.md) | `codex/editor` | Codex (ChatGPT) | mittel bis komplex |
| [Trainingswerte im HUD: Rest-km, Höhenmeter, Ø-Pace, Ø-HF](CODEX_TRAININGSWERTE.md) | `codex/trainingswerte` (Punkte 1–2), weiter auf `gemini/trainingswerte` (Punkte 3–5) | Codex (ChatGPT), dann Gemini | mittel |

## Gemeinsame Regeln für alle

- Zuerst [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md) und [docs/STAND.md](../STAND.md) lesen. Sie gelten vollständig
  (Deutsch für Doku/UI/Commits, Code-Bezeichner englisch, Sicherheitsregeln, keine persönlichen Daten, Hommage-Regeln).
- **Branch:** vom aktuellen `main` abzweigen (`git switch -c <branch> origin/main`), nur auf diesem Branch committen und
  pushen (`git push -u origin <branch>`). **Nie auf `main` pushen, nie mergen, keinen Pull Request mergen.** `main` darf
  zwischendurch in den Branch gemergt werden (`git merge origin/main`), kein Rebase/Force-Push.
- **Funktionsfähigkeit:** Jeder Commit lässt die App lauffähig und alle Tests grün:
  `uv run --extra dev python -m pytest -q -x -p no:cacheprovider` und `node --test tests/*.test.mjs`. Kleine Schritte,
  häufig committen und pushen.
- `uv.lock` nie committen (falls sie entsteht: löschen).
- **`docs/STAND.md` auf dem Branch nicht ändern** (sonst Konflikte zwischen den Branches). Stattdessen den eigenen Fortschritt
  in der Auftragsdatei unter „Fortschritt (vom Bearbeiter gepflegt)“ festhalten: erledigt, offen, Abweichungen, Testergebnisse.
- Simulator zum Ausprobieren: `uv run myrun-training --config <toml> --sim serve --port 8090` (Config mit
  `[paths] data_dir = "<tmp>"`). Screenshots mit Simulator und Testdaten nach `docs/img/`, keine Konto-/Zugangsdaten.
- **Mit Unteragenten arbeiten:** den Auftrag in Teilschritte zerlegen, unabhängige Teile parallel von Unteragenten
  bearbeiten lassen, am Ende selbst (bzw. mit einem prüfenden Agenten) den Code gegen den Auftrag, die Sicherheitsregeln und
  die Tests prüfen. Bei echten Unklarheiten nachfragen statt raten.
- Fertig heißt: alle Punkte umgesetzt, Tests grün, Doku aktualisiert, Branch gepusht, Fortschrittsabschnitt ausgefüllt.

## Überschneidungen (zur Kenntnis, Claude löst sie beim Mergen)

- Rad-Oberfläche: Gemini (`gemini/rad-ui`) ändert nur Oberfläche (plus `BIKE_AVAILABLE` und Tests), Codex
  (`codex/rad-anzeige`) nur Server-Anzeigefelder, keine Oberfläche. Schnittstellen nach
  [PLAN_CYCLING.md](../PLAN_CYCLING.md) Abschnitt 5 und [CODEX_RAD_ANZEIGE.md](CODEX_RAD_ANZEIGE.md).

- `web/static/3d/hud.js` / `hud.css`: `gemini/3d-leiste` ändert Transparenz und Statusanzeigen, `gemini/workout-rest` das
  Intervall-Feld. Jeweils nur den eigenen Bereich ändern.
- `engine/runner.py`: `gemini/workout-rest` ergänzt nur ein Snapshot-Feld; `codex/zweiseitige-wege` ändert Routenlogik.
- Minikarte (`gemini/3d-leiste`) liest Kanten über ihre ID aus `course3d.network.edges`. Nach den zweiseitigen Wegen gibt es
  zusätzliche Kanten-IDs für die Gegenrichtung; die Minikarte muss unbekannte IDs still ignorieren.
