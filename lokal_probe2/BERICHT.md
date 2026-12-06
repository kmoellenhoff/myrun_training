# Probeauftrag 2: lokale Modelle schreiben `lap_summary`

Auftrag: [AUFTRAG.md](AUFTRAG.md), Tests: [test_laps.py](test_laps.py) (24 Tests, unverändert). Den Code in `laps_<kurzname>.py` haben ausschließlich die Modelle geschrieben, nichts ist von Hand repariert.

Umgebung: Windows 11, Quadro P5000 (16 GB), Ollama 0.40.21, Python 3.12.10, pytest 9.2.0. Alle Aufrufe mit `temperature: 0`, `num_ctx: 16384`.

| Modell (Tag) | Versuche | bestanden/24 V1 | bestanden/24 V2 | V2 anders als V1? | Tokens/s | Dauer V1 / V2 (s) | Ladezeit (s) | Speicher, CPU/GPU (`ollama ps`) | am Ende noch fehlschlagende Tests |
|---|---|---|---|---|---|---|---|---|---|
| `qwen3-coder:30b` | 2 | 20 | 20 | ja | 29,8 / 28,9 | 39,5 / 27,0 | 12,8 | 19 GB, 24%/76% CPU/GPU | `test_totals_and_rounding`, `test_distance_km_two_decimals`, `test_pace_carry_minute`, `test_invalid_lap[bad7]` |
| `devstral-small-2` | 2 | 22 | 22 | ja | 9,3 / 9,1 | 93,2 / 71,2 | 19,5 | 16 GB, 12%/88% CPU/GPU | `test_distance_km_two_decimals`, `test_pace_carry_minute` |
| `gpt-oss:20b` | 1 | 24 | – | – | 42,5 | 76,2 | 23,9 | 12 GB, 100% GPU | keine |
| `qwen3.6:35b-a3b-q4_K_M` | 1 | 24 | – | – | 26,0 | 403,7 | 22,1 | 23 GB, 39%/61% CPU/GPU | keine |
