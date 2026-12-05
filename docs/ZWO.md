# ZWO-Import und -Export (Lauf- und Radworkouts)

Für `.zwo`-Dateien (Zwift-Workouts) gibt es **keine offizielle Spezifikation**. Die Abbildung beruht auf
Community-Quellen; Abweichungen zwischen Programmen sind möglich. Zurück zu [PLAN.md](PLAN.md).

## Quellen

- h4l/zwift-workout-file-reference (GitHub): Beschreibung der Elemente und Attribute (`workout_file`,
  `SteadyState`, `Warmup`, `Cooldown`, `Ramp`, `IntervalsT`, `FreeRide`, `MaxEffort`, `textevent`).
- Zwift Insider, „create run workouts“: Laufworkouts mit `sportType` `run`, Attribut `pace` für die Referenz.
- nene.github.io/2021/01/14/zwo-sucks: Erfahrungsbericht zu Eigenheiten und Lücken des Formats.
- Zwift-Forum (Diskussion zu Steigung in Workouts): ZWO kennt keine Steigungsangabe.

## Interpretation

`Power` wird als **Anteil der Referenzgeschwindigkeit** gelesen (1,1 = 10 % schneller als die Referenz), nicht
als Anteil der Pace-Zeit. Das ist nicht offiziell belegt, sondern eine Entscheidung des Nutzers (PLAN.md,
Abschnitt 7). Im Modell: `pace_pct = Power × 100`.

Das `pace`-Attribut wählt die Referenz: 0 = 1 Meile, 1 = 5 km, 2 = 10 km, 3 = Halbmarathon, 4 = Marathon;
fehlt es, gilt 10 km. Die Referenz wird gespeichert, bei der Auflösung wird aber zunächst immer die
10-km-Pace des Nutzers benutzt (`resolve(..., use_reference_keys=False)`).

Für `sportType="bike"` bezeichnet `Power` einen Anteil der FTP: `0.8` entspricht
`power_pct_start=80` (% FTP). Rampen und Intervalle werden ebenso übertragen. Die
Auflösung in Watt setzt einen gültigen FTP-Wert im Nutzerprofil voraus; ohne diesen
Wert wird ein Workout mit Leistungsvorgaben abgelehnt. `FreeRide` und `MaxEffort`
bleiben `hold` ohne Leistungsziel. Radworkouts unterstützen zeitbasierte Segmente;
Distanzsegmente werden nicht in Zeit umgerechnet.

## Abbildung Import

| ZWO | Modell |
|---|---|
| `SteadyState` (Duration, Power) | Segment, konstant `pace_pct = Power × 100` |
| `Warmup` / `Cooldown` / `Ramp` (Duration, PowerLow, PowerHigh) | Segment, linear von PowerLow nach PowerHigh (Reihenfolge nicht erzwungen) |
| `IntervalsT` (Repeat, OnDuration, OffDuration, OnPower, OffPower) | Wiederholung mit zwei Segmenten „An“ / „Aus“; PowerOnLow usw. werden ignoriert (Warnung) |
| `FreeRide`, `MaxEffort` | Segment `hold` (kein Sollwert, Tempo bleibt), Warnung: manuell steuern |
| `textevent` (timeoffset, message) | Meldung (`messages`) des Segments |
| `pace` | `reference` |
| `sportType` | Groß/Klein egal; `run` und `bike` werden importiert; andere Sportarten nur mit Option `allow_non_run` als Lauf |
| `durationType="distance"` | nicht belegt; Duration wird als Meter gelesen, mit Warnung |

Warnungen gibt es außerdem für unbekannte Elemente/Attribute (werden übersprungen), `pace`-Werte außerhalb
0–4 (Rückfall auf 10 km) und Power außerhalb 0,3–2,0 für Laufworkouts bzw. 0–10 für Radworkouts (wird begrenzt).

Sicherheit beim Einlesen: Parser ist `defusedxml` (DTD, Entities und externe Verweise werden abgelehnt,
schützt vor Entity-Expansion/XXE); Dateien über 1 MB werden abgelehnt.

## Abbildung Export

`sportType` ist `run` oder `bike` entsprechend dem Workout, `durationType` ist `time`. Bei Radworkouts werden FTP-Prozent als Power-Anteile geschrieben und kein `pace`-Attribut ausgegeben.

| Modell | ZWO |
|---|---|
| konstantes `pace_pct`-Segment | `SteadyState` |
| Rampe, erstes Block-Segment, steigend | `Warmup` |
| Rampe, letztes Block-Segment, fallend | `Cooldown` |
| sonstige Rampe | `Ramp` |
| Wiederholung mit genau 2 konstanten Segmenten (gleiche Referenz, ohne Meldungen) | `IntervalsT` |
| andere Wiederholungen | ausgerollt |
| verschachtelte Wiederholungen | vollständig ausgerollt, mit Warnung |
| absolutes Tempo | `Power` = Tempo / Referenzgeschwindigkeit des Nutzers (ohne Nutzer: Fehler) |
| absolute Pace | relative `Power` plus MyRun-Attribute für Start und Ende; Nutzerreferenz erforderlich |
| Distanz-Segment | Dauer über das mittlere Tempo, Warnung „Distanz in Zeit umgerechnet“ |
| `hold` | `FreeRide` |
| Meldungen | `textevent` |
| `reference` | `pace` |

Zwift kennt keine verschachtelten Wiederholungen. Beim Export werden betroffene Wiederholungsblöcke in
ihre einzelnen Schritte aufgelöst; die Reihenfolge bleibt erhalten, die Verschachtelung selbst geht verloren.
Die Warnung erscheint beim Export und wird über die Web-API im Header `X-Warnings` übermittelt.

Für eine absolute Lauf-Pace schreibt MyRun die Erweiterungsattribute `myrun_pace_s_per_km_start` und
`myrun_pace_s_per_km_end` in Sekunden pro Kilometer. Beim erneuten Import in MyRun wird die Pace daraus
wiederhergestellt. Zusätzlich enthält die Datei eine aus der Referenzgeschwindigkeit des ausgewählten Nutzers
berechnete relative `Power`. Deshalb benötigt der Export einen Nutzer mit Referenz-Pace. Andere Programme können
die MyRun-Attribute ignorieren und verwenden dann diese relative Power. Deren tatsächliches Tempo hängt dort von
der jeweiligen Referenz ab. MyRun gibt beim Export eine entsprechende Warnung aus.

## Was verloren geht

- Steigung: ZWO kennt sie nicht (Warnung „ZWO kennt keine Steigung - geht verloren“).
- Distanzangaben (werden in Zeit umgerechnet), Bezeichnungen der Segmente, Meldungen bei zusammengefassten
  Intervallen (dann wird ausgerollt, nichts geht verloren, die Datei wird nur länger).
- Beim Import: Radspezifisches (Kadenz u. Ä.) und alles Unbekannte.
- Einlesen und wieder Schreiben ist bis auf Rundung (ganze Sekunden, 4 Nachkommastellen Power) verlustfrei.

## FIT-Radworkouts

Geplante FIT-Workouts mit Sport `cycling` können zeitbasierte offene Schritte und
benutzerdefinierte Leistungsbereiche enthalten. Die FIT-Kodierung unterscheidet
0–1000 als FTP-Prozent und Werte über 1000 als Watt plus 1000 (Garmin FIT SDK,
`WorkoutPower`). Ein Bereich wird mit Warnung durch seinen Mittelwert dargestellt.
Zonen, gemischte Einheiten und andere Zielarten werden ausdrücklich abgelehnt.
Absolute Wattvorgaben bleiben im Workout als `power_absolute` und benötigen zum
Auflösen keine FTP; für den Export nach ZWO ist eine gültige FTP notwendig.
