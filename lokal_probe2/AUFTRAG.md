# Probeauftrag 2 für lokale Modelle (Routineaufgabe)

Erstellt von der Cloud-Sitzung „Myrun training Steuerung“ (Claude). Ausführung durch die Claude-Sitzung auf dem Rechner
des Nutzers mit Ollama. **Den Code schreiben die Modelle, nicht du.** Du orchestrierst nur, misst und berichtest; Code
nicht von Hand reparieren. Der Nutzer schläft währenddessen – keine Rückfragen nötig, bei Problemen im Bericht notieren
und mit dem nächsten Modell weitermachen.

## Branch
`lokal/probe-2` liegt schon auf GitHub (dieser Auftrag, `lokal_probe2/test_laps.py`, `lokal_probe2/__init__.py`).
`git fetch origin lokal/probe-2 && git checkout -B lokal/probe-2 origin/lokal/probe-2`. Die Testdatei **nicht ändern**.
Alle Ergebnisse auf diesen Branch committen und pushen (`git push origin lokal/probe-2`). Nicht auf `main`, nichts mergen.
**Nach jedem fertigen Modell committen und pushen** (Zwischenstand), damit Claude den Fortschritt sieht.

## Modelle (alle verpflichtend, nacheinander, jeweils allein geladen)

| Nr. | Modell | Kurzname | Hinweis |
|---|---|---|---|
| 1 | `qwen3-coder:30b` | `qwen` | installiert |
| 2 | `devstral-small-2` | `devstral` | falls gelöscht: `ollama pull devstral-small-2` |
| 3 | `gpt-oss:20b` | `gptoss` | falls nicht installiert: `ollama pull gpt-oss:20b` |
| 4 | Qwen 3.6 35B-A3B | `qwen36` | genauen Tag in der Ollama-Bibliothek nachsehen (ollama.com/library, Suche „qwen3.6“), Variante 35B-A3B in Q4; `ollama pull <tag>`; den verwendeten Tag im Bericht nennen |

Zwischen den Modellen `ollama stop <modell>`. Lässt sich ein Modell nicht laden (Tag nicht gefunden, zu wenig Speicher),
das im Bericht mit Fehlermeldung festhalten und mit dem nächsten weitermachen.

## Ablauf je Modell
1. Ollama-API `POST http://localhost:11434/api/chat`, `stream: false`, `options: {temperature: 0, num_ctx: 16384}`.
   - System: „Du bist ein sorgfältiger Python-Entwickler. Antworte nur mit einem einzigen ```python-Codeblock mit dem
     vollständigen Inhalt der Datei.“
   - User: Abschnitt „Spezifikation“ unten plus der vollständige Inhalt von `lokal_probe2/test_laps.py`.
   - gpt-oss denkt vor der Antwort („thinking“); nur den Codeblock aus `message.content` verwenden.
2. Codeblock nach `lokal_probe2/laps_<kurzname>.py` speichern, zum Testen nach `lokal_probe2/laps.py` kopieren und
   `python -m pytest -q lokal_probe2` ausführen.
3. Bei Fehlschlägen genau EIN zweiter Versuch (dieselbe Unterhaltung): Die Nachricht nennt jeden fehlgeschlagenen Test
   einzeln mit Testname, Eingabe, erwartetem und tatsächlichem Ergebnis bzw. Ausnahme, dann „Korrigiere genau diese
   Fälle, ohne die anderen zu verschlechtern. Wieder nur ein vollständiger Codeblock.“ Ergebnis überschreibt
   `laps_<kurzname>.py`; erneut testen.
4. `lokal_probe2/laps.py` wieder löschen (nur `laps_<kurzname>.py` behalten). `lokal_probe2/BERICHT.md` um eine Zeile
   ergänzen (Tabelle unten), committen („Probeauftrag 2: <Modell>“) und pushen.

## Bericht (`lokal_probe2/BERICHT.md`)
Eine Tabelle, eine Zeile je Modell:

| Modell (Tag) | Versuche | bestanden/24 V1 | bestanden/24 V2 | V2 anders als V1? | Tokens/s | Dauer V1 / V2 (s) | Ladezeit (s) | Speicher, CPU/GPU (`ollama ps`) | am Ende noch fehlschlagende Tests |
|---|---|---|---|---|---|---|---|---|---|

Tokens/s aus `eval_count`/`eval_duration`, Ladezeit aus `load_duration`. Darunter kurz besondere Beobachtungen.
Zum Schluss alle Modelle entladen und eine abschließende Zeile „Fertig: <Datum/Uhrzeit>“ in den Bericht, committen,
pushen.

## Spezifikation
Schreibe die Datei `lokal_probe2/laps.py` mit genau einer öffentlichen Funktion `def lap_summary(laps: list) -> dict`,
die Trainingsrunden zusammenfasst.
Jede Runde ist ein dict mit den Schlüsseln `distance_m` (Zahl ≥ 0), `duration_s` (Zahl > 0) und `avg_hr` (int ≥ 0 oder
None). „Zahl“ heißt int oder float, aber nicht bool und nicht str.
Rückgabe: dict mit genau diesen Schlüsseln:
- `count`: Anzahl der Runden
- `distance_km`: Summe der Distanzen in km, auf 2 Nachkommastellen kaufmännisch gerundet (x,xx5 aufwärts), als float
- `duration_s`: Summe der Dauern, kaufmännisch auf ganze Sekunden gerundet (0,5 aufwärts, NICHT Pythons `round`), als int
- `pace`: Pace aus den Summen als String `"m:ss"` (Minuten pro km, Minuten ohne führende Null, Sekunden zweistellig).
  Zuerst die Sekunden pro km kaufmännisch auf ganze Sekunden runden, dann in Minuten und Sekunden zerlegen
  (359,6 s/km ergibt `"6:00"`). `None`, wenn die Gesamtdistanz 0 ist.
- `avg_hr`: nach Dauer gewichteter Mittelwert von `avg_hr` über die Runden, bei denen `avg_hr` nicht None ist,
  kaufmännisch auf int gerundet; `None`, wenn keine Runde einen Wert hat.

Leere Liste: `{"count": 0, "distance_km": 0.0, "duration_s": 0, "pace": None, "avg_hr": None}`.
`TypeError`, wenn `laps` keine Liste ist. `ValueError`, wenn ein Element kein dict ist, ein Schlüssel fehlt oder ein Wert
die Regeln oben verletzt. Die Eingabe darf nicht verändert werden. Nur Standardbibliothek, keine Ausgaben.
