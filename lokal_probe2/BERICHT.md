# Probeauftrag 2: lokale Modelle schreiben `lap_summary`

Auftrag: [AUFTRAG.md](AUFTRAG.md), Tests: [test_laps.py](test_laps.py) (24 Tests, unverändert). Den Code in `laps_<kurzname>.py` haben ausschließlich die Modelle geschrieben, nichts ist von Hand repariert.

Umgebung: Windows 11, Quadro P5000 (16 GB), Ollama 0.40.21, Python 3.12.10, pytest 9.2.0. Alle Aufrufe mit `temperature: 0`, `num_ctx: 16384`.

| Modell (Tag) | Versuche | bestanden/24 V1 | bestanden/24 V2 | V2 anders als V1? | Tokens/s | Dauer V1 / V2 (s) | Ladezeit (s) | Speicher, CPU/GPU (`ollama ps`) | am Ende noch fehlschlagende Tests |
|---|---|---|---|---|---|---|---|---|---|
| `qwen3-coder:30b` | 2 | 20 | 20 | ja | 29,8 / 28,9 | 39,5 / 27,0 | 12,8 | 19 GB, 24%/76% CPU/GPU | `test_totals_and_rounding`, `test_distance_km_two_decimals`, `test_pace_carry_minute`, `test_invalid_lap[bad7]` |
| `devstral-small-2` | 2 | 22 | 22 | ja | 9,3 / 9,1 | 93,2 / 71,2 | 19,5 | 16 GB, 12%/88% CPU/GPU | `test_distance_km_two_decimals`, `test_pace_carry_minute` |
| `gpt-oss:20b` | 1 | 24 | – | – | 42,5 | 76,2 | 23,9 | 12 GB, 100% GPU | keine |
| `qwen3.6:35b-a3b-q4_K_M` | 1 | 24 | – | – | 26,0 | 403,7 | 22,1 | 23 GB, 39%/61% CPU/GPU | keine |

Tokens/s = `eval_count` / `eval_duration`, Dauer = `total_duration`, Ladezeit = `load_duration` des ersten Versuchs.
Bei gpt-oss und Qwen 3.6 zählen die Denk-Tokens („thinking“) mit. Verwendet wurde nur der Codeblock aus `message.content`.

## Beobachtungen

- **Nur die beiden denkenden Modelle lösen die Aufgabe vollständig**, beide im ersten Versuch. gpt-oss ist dabei mit
  Abstand am schnellsten: 76 s insgesamt, 1.735 Ausgabe-Tokens (davon rund 3.100 Zeichen Denktext). Als einziges Modell
  passt es mit 12 GB ganz in den Grafikspeicher.
- **Qwen 3.6 denkt sehr lange:** 9.605 Ausgabe-Tokens, davon rund 29.000 Zeichen Denktext. Mit 404 s war es das
  langsamste Modell, obwohl es mit 26 Tokens/s erzeugt. 39 % liefen auf der CPU (23 GB).
- **Der zweite Versuch hat bei Qwen3-Coder und Devstral nichts gebracht.** Beide haben den Code geändert, aber genau
  dieselben Tests schlagen weiter fehl.
- **Gemeinsame Fehlerquelle: Runden.** Die Testfälle für kaufmännisches Runden prüfen Grenzfälle, an denen Gleitkommazahlen
  scheitern (`1005 m` ergibt 1,005 km, das als Binärzahl knapp unter 1,005 liegt). Ohne `decimal` oder eine
  gleichwertige Lösung bleibt `test_distance_km_two_decimals` rot.
  - Qwen3-Coder rundet die Pace mit `math.ceil` immer auf (`359,4 s/km` ergibt `6:00` statt `5:59`, `300,3` ergibt
    `5:01`) und lässt `avg_hr=True` durch, weil `bool` nicht ausgeschlossen wird.
  - Devstral rundet die Distanz mit Pythons `round`. Bei der Pace addiert es 0,5 zur Dauer, bevor es durch die Distanz
    teilt, und schneidet danach ab. Das Runden landet so an der falschen Stelle (`500 m in 600 s` ergibt 1.201 s/km,
    also `20:01`). Außerdem gibt es eine ganzzahlige Distanz als `int` statt `float` zurück, was die
    Tests wegen `1 == 1.0` nicht bemerken.
- **Ablauf:** Qwen3-Coder wurde zweimal ausgeführt. Im ersten Durchlauf (Commit `ccae685`) fehlten in der Rückmeldung
  für Versuch 2 bei den nicht parametrisierten Tests Eingabe und Erwartung. Das war ein Fehler im Steuerskript, nicht
  beim Modell. Die Zeile oben stammt aus dem zweiten Durchlauf mit vollständiger Rückmeldung. Das Ergebnis war dasselbe
  (20/24, dieselben vier Tests).
- Qwen 3.6 wurde für diesen Auftrag neu installiert (`ollama pull qwen3.6:35b-a3b-q4_K_M`, 23 GB). Devstral und gpt-oss
  waren schon vorhanden.

Fertig: 07.12.2026, 00:12
