# Arbeitsregeln für dieses Repo (myrun_training)

Trainingssteuerung für ein Technogym MyRun über einen Raspberry Pi (BLE, FastAPI, Weboberfläche).
Plan, Architektur und Phasen: [docs/PLAN.md](docs/PLAN.md). BLE-Grundlagen stammen aus
https://github.com/kmoellenhoff/myrun_diagnostics (nur lesen, nicht verändern).

## Sprache
- Deutsch für Doku, UI-Texte und Commit-Nachrichten. Code-Bezeichner (Variablen, Funktionen, Module) englisch.

## Git
- Nach jeder abgeschlossenen Änderung committen und pushen.
- Häufig committen (kleine Schritte), Branch `main`. `docs/STAND.md` (Übergabe/Projektstand) nach jedem
  Arbeitsschritt aktualisieren – andere Agenten (z. B. Codex, siehe AGENTS.md) sollen jederzeit übernehmen können.
- Relative Links in .md-Dateien nach Änderungen prüfen.

## Datenschutz und Zugangsdaten
- **Keine Zugangsdaten, Tokens, Passwörter oder persönlichen Daten ins Repo** (auch keine BLE-Adressen
  realer Geräte, Namen, Garmin-Konten, Trainingsdaten echter Personen).
- Konfiguration liegt außerhalb des Repos (`/etc/myrun_training/` bzw. `~/.config/myrun_training/`),
  Daten in einem konfigurierbaren lokalen Verzeichnis. Geheimnisse pro Nutzer mit Dateirechten 600.
- Passwörter nie loggen; im UI nach dem Speichern nur „hinterlegt“ anzeigen.

## Sicherheit (verbindlich)
- Grenzen für Tempo/Steigung serverseitig erzwingen, nicht nur im UI. Steigungsänderungen nur bei laufendem Band.
- Keine Schreib- oder Konfigurationsbefehle an die Steuerung außer den in myrun_diagnostics belegten
  (FTMS-Init, `@DISABLE_PACE#`, `@SSIUNITS#`, `@RJSK_EN 1#`, `@LJSK_EN 1#`, FTMS 0x07/0x02/0x03/0x08)
  und den belegten Lesebefehlen (`@STATUS#`, `@RERRORLOG#`, `@DUMPIO#`, `@RENC#`, `@FWVER#` …). Kein `@SETDATE#`.
- Die Phase-0-Sperre (max. 3 km/h) wurde auf ausdrücklichen Wunsch des Nutzers entfernt (01.12.2026). Es gelten die
  globale Tempo-Grenze (Konfiguration) und die Nutzergrenze; der BLE-Abbruchtest (Phase 0) wird vom Nutzer noch gemacht.
- Der Not-Stopp-Schlüssel bleibt die eigentliche Sicherung; ein Software-STOP ersetzt nie den physischen Stopp.
- **Smarttrainer (Rolle, Entscheidung des Nutzers 03.12.2026):** an die Rolle nur FTMS-Steuerpunkt 0x00 (Steuerung
  anfordern), 0x05 (Zielleistung, ERG), 0x11 (Simulationsparameter, Steigungsmodus) und 0x07/0x08 (Start/Pause).
  Zielleistung: keine Nutzer- oder globale Leistungsgrenze (Entscheidung des Nutzers 04.12.2026), nur auf den von der
  Rolle gemeldeten Leistungsbereich begrenzt. Simulierte Steigung serverseitig begrenzt (Nutzer- und globale Grenze).
  Änderungen von Leistung und Steigung immer als sanfte Rampe (10 W/s, 0,5 %/s).
  ERG aus = keine Befehle an die Rolle. Kein Reverse Engineering geschlossener Protokolle (z. B. Zwift-Schalthebel).
- **Fremde Sensoren und Geräte nur lesend** (Leistungsmesser, Trittfrequenz, fremde Laufbänder), bis der Nutzer ein
  Gerät ausdrücklich zur Steuerung freigibt. Das MyRun-Laufband und seine Sicherheitslogik bleiben unverändert.

## Arbeitsweise mit Agenten
- Claude (Hauptagent) plant, Agenten führen aus.
- Ausführende Agenten: **höchstens Modell `sonnet` mit Aufwand `medium`**. Einfache Aufgaben
  (Suchen, Kopieren, Formatieren) an `haiku` mit Aufwand `low`.
- **Immer die neueste Version jedes eingesetzten Modells verwenden** (Vorgabe des Nutzers 22.12.2026). Stand jetzt:
  Sonnet 5.6, Haiku 5.5, Opus 5.6. Das gilt für alle Agenten und alle Modelle, die zum Einsatz kommen.
- Größere Modelle für Agenten nur nach ausdrücklicher Freigabe des Nutzers.
- Am Ende prüft Claude das Ergebnis selbst (Code lesen, Tests ausführen, gegen Plan und Sicherheitsregeln).
- Bei Unzufriedenheit Kritik einmal an einen Agenten zurückgeben; passt es dann nicht, den Nutzer fragen.
- Bei Unklarheiten nachfragen, nicht raten.

## Phasen
Arbeit in Phasen (siehe docs/PLAN.md). Am Ende jeder Phase: Tests (pytest, Simulator), kurzer Bericht,
Commit und Push.
