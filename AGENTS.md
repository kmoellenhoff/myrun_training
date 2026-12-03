# Hinweise für KI-Agenten (Codex u. a.)

Dieses Repo wurde mit Claude Code begonnen. Die verbindlichen Arbeitsregeln stehen in
[CLAUDE.md](CLAUDE.md) und gelten für alle Agenten gleichermaßen (Sprache Deutsch, Sicherheitsregeln,
keine Zugangsdaten/persönlichen Daten im Repo, nach jeder Änderung committen und pushen).

**Arbeit auf eigenen Branches (ab 03.12.2026):** Aufträge aus [docs/auftraege/BRANCHES_0312.md](docs/auftraege/BRANCHES_0312.md)
werden auf dem dort genannten Branch bearbeitet – nie auf `main` pushen oder mergen; gemergt wird erst nach Prüfung durch
Claude. `docs/STAND.md` auf dem Branch nicht ändern, Fortschritt in der Auftragsdatei festhalten.

So geht es weiter:

1. [docs/STAND.md](docs/STAND.md) lesen – aktueller Stand, offene Punkte, nächste Phase.
2. Den Auftrag der nächsten offenen Phase in [docs/auftraege/](docs/auftraege/) umsetzen.
3. Vorher und nachher `python -m pytest -q` (alle Tests müssen grün bleiben).
4. `docs/STAND.md` aktualisieren (Status, Verlauf, offene Punkte), committen, pushen.

Bei sichtbaren Zwischenständen der Weboberfläche Screenshots mit Simulator und Testdaten unter
`docs/img/` ablegen und mit nach GitHub pushen. Screenshots dürfen keine Konto- oder Zugangsdaten enthalten.

Besonders wichtig (Laufband mit Motor, Verletzungsgefahr):

- An die Laufbandsteuerung gehen nur die Befehle aus der Whitelist in
  `src/myrun_training/ble/protocol.py`. Keine neuen Befehle ohne Beleg in
  https://github.com/kmoellenhoff/myrun_diagnostics und ohne Freigabe des Nutzers.
- Tempo/Steigung immer über `MyRunTreadmill` (SafetyGuard), nie direkt.
- Die Phase-0-Sperre (`phase0_lock`) ist auf Wunsch des Nutzers entfernt (01.12.2026); Tempo-Grenzen (global, Nutzer) bleiben
  verbindlich und werden serverseitig erzwungen.
- Verhalten bei Verbindungsverlust ist eine Entscheidung des Nutzers (29.11.2026, docs/PLAN.md Abschnitt 7,
  docs/auftraege/VERBINDUNGSVERLUST.md): nicht ohne seine Freigabe ändern.
- Alarme (Entscheidung des Nutzers, 01.12.2026): **laute Alarme (Ton, Blinken, rotes Banner) nur im aktiven Training
  in der App.** Ohne Training (Leerlauf, Dienststart ohne Verbindung, Zustand unbekannt, Status veraltet im Leerlauf)
  nur ruhig (Stufe `info`). Das gilt auch, wenn das Band nachweislich läuft (Dienststart mit laufendem Band): Jemand
  trainiert womöglich direkt an der Konsole. Nur Darstellung, keine Änderung an Befehlen oder Sicherheitslogik. Aufgestaute Befehle werden nach einer
  Wiederverbindung nie nachgeholt; ein während der Trennung angeforderter STOP wird immer gesendet.
