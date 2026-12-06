# Probeauftrag lokales Modell: `parse_duration_s`

Ziel: prüfen, wie gut ein lokales Modell einen genau spezifizierten Kleinauftrag löst.
Den Code in [duration.py](duration.py) hat ausschließlich das Modell geschrieben. Er wurde nicht von Hand
verändert. Die Testdatei [test_duration.py](test_duration.py) ist unverändert aus dem Auftrag übernommen.

## Aufbau

- Modell: `qwen3-coder:30b` über Ollama (`POST /api/chat`, `stream: false`, `temperature: 0`, `num_ctx: 16384`)
- Rechner: Windows 11, Quadro P5000 (16 GB), Ollama 0.40.21
- Tests: `python -m pytest -q lokal_probe` (Python 3.12.10, pytest 9.2.0)
- Versuch 2: dieselbe Unterhaltung plus die gekürzte pytest-Ausgabe (Zeilen `E …` und `FAILED …`) und
  „Korrigiere die Datei. Wieder nur ein vollständiger Codeblock.“

## Ergebnis

| Versuch | Tests bestanden | Tokens/s | Ausgabe-Tokens | Gesamtdauer | davon Laden | CPU/GPU (`ollama ps`) |
|---|---|---|---|---|---|---|
| 1 | 26 / 33 | 30,3 | 415 | 40,4 s | 25,1 s | 24 % / 76 % (19 GB) |
| 2 | 26 / 33 | 29,6 | 415 | 14,9 s | 0,0 s | 24 % / 76 % (19 GB) |

Tokens/s = `eval_count` / `eval_duration`, Gesamtdauer = `total_duration` der API-Antwort.

**Versuch 2 ist Zeichen für Zeichen identisch mit Versuch 1.** Das Modell hat die Rückmeldung aus pytest
nicht umgesetzt, sondern dieselbe Datei noch einmal ausgegeben.

## Fehlgeschlagene Tests (beide Versuche)

| Test | Ursache im Code |
|---|---|
| `12:05` → 725, `100:00` → 6000 | Bei zwei Feldern wird das erste als Stunden gelesen statt als Minuten (`m:ss`). |
| `-5s`, `+3s`, `1.5h`, `1h30`, `1h:30` sollen `ValueError` auslösen | Die Einheitenform sucht Teile mit `re.findall` und prüft nicht, ob der ganze Text aus diesen Teilen besteht. Vorzeichen, Nachkommastellen und Reste werden still ignoriert. |

Bestanden haben unter anderem: Einheitenform mit Leerzeichen und Großbuchstaben, Reihenfolge und doppelte
Einheiten, `h:mm:ss`, Feldgrenzen 00–59, reine Ganzzahl, `TypeError` bei Nicht-`str`.

## Hinweise

- Im Auftrag waren `->` und `<Ganzzahl>` als HTML-Entitäten (`-&gt;`, `&lt;…&gt;`) übermittelt worden. An das Modell
  ging die lesbare Form.
- pytest meldet zwei Warnungen, weil `pytest-asyncio` in der Testumgebung nicht installiert war
  (`asyncio_mode` in `pyproject.toml`). Für diese Tests ohne Bedeutung.
