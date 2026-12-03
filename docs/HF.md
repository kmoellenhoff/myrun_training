# Herzfrequenz (Phase 4)

Brustgurt (oder Uhr mit HF-Broadcast) über BLE Heart Rate Service (0x180D, Messwert 0x2A37). Die HF ist
**reine Anzeige und Aufzeichnung** – sie steuert nichts am Laufband, und ein Ausfall des Gurts stört das
Training nie (Fehler werden nur geloggt, in der Oberfläche steht ein Hinweis). Der Not-Stopp-Schlüssel bleibt
die eigentliche Sicherung. Siehe auch [WEB_UI.md](WEB_UI.md), [WEB_API.md](WEB_API.md), [CLI.md](CLI.md).

## Kopplung

1. Gurt anlegen bzw. die Kontaktflächen befeuchten (sonst sendet er nicht), andere Apps vom Gurt trennen.
2. Weboberfläche: **Einstellungen → Nutzer → Bearbeiten → „HF-Gurt koppeln“ → Auswählen**. Die Adresse wird im Nutzerprofil
   auf dem Pi gemerkt (nicht im Repo). Oder per CLI: `myrun-training hr scan`, dann `hr monitor --address ADR`.
3. Beim Laden eines Trainings verbindet der Pi den Gurt des Nutzers im Hintergrund (nacheinander nach dem
   Laufband, über die gespeicherte Adresse, ohne weiteren Scan zwischendurch). Bei Verbindungsverlust versucht er
   es alle 5 s erneut, solange der Monitor läuft. Beim Nutzerwechsel wird umgeschaltet.
4. Während eines Trainings sucht der Pi **nicht** nach Gurten (API: 409), damit die Laufband-Verbindung nicht
   gestört wird. BlueZ verträgt Scannen und Verbinden gleichzeitig schlecht: Scan und Verbindungsaufbau von
   Laufband und Gurt laufen deshalb nacheinander über eine gemeinsame Sperre (`ble/coordinator.py`).

## Anzeige, Aufzeichnung, Zonen

- Live-Kachel: Wert, Zone und Status. Der Wert verfällt, wenn der letzte gültige Wert älter als 5 s ist oder
  der Gurt „kein Hautkontakt“ meldet (dann „–“). Werte 0 und über 250 gelten als ungültig.
- Zonen aus dem Maximalpuls des Nutzers (Profilfeld, optional): 1 < 60 %, 2 60–70 %, 3 70–80 %, 4 80–90 %,
  5 ≥ 90 %. Ohne Maximalpuls keine Zone.
- Aufzeichnung: Spalte `hr_bpm` in `samples.csv` (1 Hz), je Runde Ø/max. HF (`laps`), im Lauf `totals.avg_hr_bpm`
  und `totals.max_hr_bpm`; Historie-Diagramm mit HF-Linie.
- Fällt die HF ≥ 10 s aus, erscheint der Hinweis „Herzfrequenz: kein Signal“ (kein Alarm, keine Reaktion).

## Stabilitätstest: hält der Pi-Adapter zwei Verbindungen?

```bash
myrun-training stability --minutes 60 --hr-address ADRESSE_DES_GURTS
```

Was passiert: Das Laufband wird nur vorbereitet (`prepare()`: FTMS-Init, Lesebefehle) – **kein START, kein
Tempo- oder Steigungsbefehl, das Band bleibt stehen** (ein Test prüft, dass nie 0x07/0x02/0x03 gesendet wird).
Parallel läuft der HF-Monitor. Alle 2 s wird `@STATUS#` abgefragt. Ausgabe nach `<data_dir>/stability/` (oder
`--output-dir`): `stability_*.csv` (je Abfrage: Zeit, Laufband verbunden, Antwortzeit, HF-Wert, Ereignis),
`stability_*.json` und `stability_*.txt` (Zusammenfassung mit Bewertung).

So gehst du vor:

1. WLAN am Pi **aktiv lassen** (WLAN und Bluetooth teilen sich beim Pi die Antenne – genau das soll getestet werden).
2. Gurt tragen oder die Kontakte befeuchten, Laufband einschalten, Not-Stopp-Schlüssel gesteckt, niemand auf dem Band.
3. Befehl starten, 60 min laufen lassen (Strg+C wertet vorzeitig aus). Während des Tests die Weboberfläche vom
   Handy offen halten, wenn das später der Normalfall ist.
4. Die `.txt` und `.json` (bei Auffälligkeiten auch die `.csv`) an Claude/Codex geben.

### Bewertung

| Messgröße | gut | Problem |
|---|---|---|
| Laufband-Abbrüche (`connection_lost`) | 0 | jeder Abbruch |
| HF-Abbrüche (`hr_lost`) | 0 | jeder Abbruch |
| HF-Lücken > 5 s | 0 | jede Lücke (Länge und Zeitpunkt stehen im JSON) |
| Status-Antwortzeit, 95-%-Wert | < 3 s | ≥ 3 s |
| fehlgeschlagene `@STATUS#`-Abfragen | 0 | beobachten, häufen sie sich: Problem |

Hinweis: Ein Gurt ohne Hautkontakt erzeugt ebenfalls HF-Lücken – das ist dann kein Adapterproblem.

### Empfehlung bei Problemen

- USB-Bluetooth-5-Dongle für das Laufband oder den Gurt (zweiter Adapter statt geteiltem Chip).
- WLAN auf 5 GHz stellen oder den Pi per LAN anbinden (weniger Störungen im 2,4-GHz-Band).
- Abstand zu Laufband und Gurt verringern, Pi nicht hinter Metall oder dem Gerät verstecken.

## Simulator

`--sim` (CLI und `serve`) startet einen simulierten Gurt `SIM-HR-00-01`: HF = 70 + 9 × km/h mit Trägheit
(Zeitkonstante 20 s); Fehlerinjektion in den Tests (Abbruch, Wiederverbindung, Kontakt verloren).
`myrun-training --sim hr scan`, `--sim hr monitor --seconds 5`, `--sim --time-scale 30 stability --minutes 2`.

## Nur am echten Pi prüfbar

Echter Scan/Verbindungsaufbau mit BlueZ, Gurtmodell (Advertising, Kontaktstatus, Notify-Verhalten), ob ein
Adapter beide Verbindungen hält (Stabilitätstest oben), Verhalten bei WLAN-Last.

## Vorrang des Laufbands

Das Laufband hat bei Scan und Verbindungsaufbau immer Vorrang (`BleCoordinator`, `priority=True`):
- Ein laufender HF-Scan oder -Verbindungsaufbau wird abgebrochen (Client wird sauber getrennt), sobald das
  Laufband sich verbinden oder wiederverbinden muss; neue HF-Versuche warten, bis das Laufband fertig ist.
  So wartet die Wiederverbindung des Bandes (und damit ein STOP) nie auf einen HF-Versuch.
- Solange das Laufband getrennt ist bzw. sich neu verbindet, macht der HF-Monitor keine Versuche.
- Die HF-Suche nach dem gespeicherten Gurt dauert höchstens 5 s; bei erfolglosen Versuchen wächst die Pause
  von 5 s über 10 und 20 bis auf 30 s und beginnt nach einer erfolgreichen Verbindung neu.
- Der API-Scan (`GET /api/hr/scan`) ist ebenfalls abbrechbar (dann 503 mit Hinweis) und läuft nie im Training.

## Rolle und Radsensoren

Der HF-Gurt bleibt auch beim Radtraining eine eigene, lesende Quelle. FTMS-Rollen und lesende
Cycling-Power-/CSC-Messungen sowie deren Simulator sind in [RAD.md](RAD.md) beschrieben.
