# Vulkaninsel – Karte, Wege und Routen (H16b)

Zweite begehbare Insel neben [Klaus Island](KLAUS_ISLAND_KARTE.md): fiktiv, mit Vulkan, Krater, Serpentinen und Lavafeld, gedacht für
Bergintervalle. Technik und Entscheidungen: [3D.md, Abschnitt H16b](3D.md#h16b--vulkaninsel). **In der App unter „Inselkarte“
(`#/karte`, Insel „Vulkaninsel“) ist die Karte immer aktuell**; die Bilder unten sind ein Stand für die Doku. Die Insel erscheint dort
und in der Auswahl beim Training von selbst, weil beides den Katalog (`GET /api/courses3d`) liest.

![2D-Karte der Vulkaninsel](img/vulkaninsel_karte_2d.png)

## Maße

| | |
|---|---|
| Küstenrunde (Standardroute) | 7,00 km, geschlossen, Start am Aschenkai (Hafen) |
| Ausdehnung | rund 2,2 × 2,3 km, Küstenradius 925 bis 1236 m |
| Krater | Kante in 235 m Radius um das Kraterzentrum, Höhe **205 m**, Kraterboden (Lavasee) auf 150 m |
| Küstenweg | 1,5 bis 7,4 m über dem Wasser, Steigungen höchstens 3 % (am Hafen 1,5 m, damit Steg und Anleger niedrig liegen) |
| Serpentinen | `serp_up` 2,27 km (3,2 → 201 m, mittel 8,7 %) und `abstieg` 2,31 km (201 → 7,4 m, mittel 8,4 %), je vier Kehren; die Steigung schwankt zwischen etwa 6 und 10 % (Höchstwert 10,0 %) |
| Kraterkante | `rim_kurz` 0,32 km, `rim_voll` 1,16 km, auf 201 m, Steigung unter 4 % |
| Lavafeld | `lava_a` + `lava_b` 1,49 km, unterer Hang, bis 16 m, bis 8,5 % |
| Klaus Island zum Vergleich | höchster Anstieg einer Kante 60 m, Steigungen bis etwa 6 % |

Alle Höhen sind echte Höhen aus den Kantenprofilen (Darstellung auf dem Bildschirm ohne Überhöhung; auf der Inselkarte standardmäßig 2×).

## Wegenetz

Küstenknoten gegen den Uhrzeigersinn: **Aschenkai** (Start/Ziel, Bar „Zum Laufenden Fass“, Hafensteg) · Weggabel Serpentinen (1,10 km) ·
Schlackenhang-Fuß (2,70 km) · Weggabel Lavafeld (3,50 km) · Lavafeld-Ausgang (5,10 km) · Rußbucht (5,90 km). Orte abseits der Küste:
**Kraterrand** (Grog-Brauerei am Krater; hier die Wahl „Kraterrunde ganz herum“ oder „Kurz zur Abstiegsgabel“), **Abstiegsgabel am
Krater**, **Lavafeld Schwarzfurt**. Der **Fähranleger Aschenkai** (`n_anleger`) am Ende des Hafenstegs ist ein Knoten; die
Fähre ([H16a](3D.md#h16a--archipel-und-fähre)) schließt ihn an: im Archipel-Kurs (`vulkaninsel_archipel`) liegt 30 m nach dem Start die Kreuzung **Weggabel Fähre** (Vorgabe: auf der Insel bleiben), der Steg führt zum Anleger, das Speedboot setzt nach Klaus Island über.

| Kante | Name | Länge | Höhe |
|---|---|---|---|
| `kueste_1` … `kueste_6` | Küstenweg | 1,10 / 1,60 / 0,80 / 1,60 / 0,80 / 1,10 km | 1,5–7,4 m |
| `serp_up` | Serpentinen zum Kraterrand | 2,27 km | 3,2 → 201 m |
| `rim_kurz` | Kurz zur Abstiegsgabel | 0,32 km | 201 m |
| `rim_voll` | Kraterrunde ganz herum | 1,16 km | 201 m |
| `abstieg` | Abstieg Schlackenhang | 2,31 km | 201 → 7,4 m |
| `lava_a` / `lava_b` | Lavafeld Schwarzfurt / Weg zurück zur Küste | 0,76 / 0,74 km | 3,6 → 16,4 → 5,4 m |

## Routen

| Route (`route_id`) | Länge | Anstieg | Verlauf |
|---|---|---|---|
| Aschenküste 7 km (`aschenkueste`, Standard) | 7,00 km | 28 m | nur Küstenweg |
| Lavafeldweg (`lavafeldweg`) | 6,89 km | 47 m | Lavafeld Schwarzfurt |
| Serpentinen zum Gipfel (`serpentinen`) | 10,30 km | 222 m | Serpentinen, kurz am Krater, Abstieg |
| Kraterrunde (`kraterrunde`) | 11,14 km | 229 m | Serpentinen, einmal ganz um den Krater, Abstieg |
| Große Vulkanrunde (`grosse_vulkanrunde`) | 11,03 km | 248 m | Kraterrunde und Lavafeld |

Der Anstieg ist die Summe aller Höhenzunahmen entlang der Kanten (aus den Kantenprofilen). An jeder Kreuzung ist der Weg der gewählten
Route vorausgewählt; ohne Wahl am Kraterrand geht es auf der Kraterrunde ganz herum bzw. kurz zur Abstiegsgabel (je nach Route).

## Gestaltung

Theme „Vulkan“ (`3d/theme.js`): dunkler Basalt, Asche und Obsidian, rötlicher Himmel, glühende Lavaspalten im Lavafeld, Lavaströme
und ein Lavasee im Krater, eine Rauchsäule aus dem Krater, Funken und Aschenflocken, kahle Bäume, Aschesträucher, Basaltsäulen,
Leitpfosten an den Serpentinen. Wahrzeichen: **Grog-Brauerei am Krater** (eigenes Low-Poly-Modell am Kraterrand), Bar „Zum Laufenden
Fass“ am Hafen, Fähranleger am Ende des Stegs, km-Truhen an jedem Kilometer (1 bis 6 km), die Gummiente (versteckt, geheim bis zum Fund).
Ortsnamen und Modelle sind eigene Erfindungen, siehe den Leitfaden „Hommage ja, Nachbau nein“ in [3D_THEMEN.md](3D_THEMEN.md).

![Hafen mit Bar](img/3d_h16b_hafen.png)

![Serpentinen](img/3d_h16b_serpentinen.png)

![Kraterrand mit Grog-Brauerei](img/3d_h16b_kraterrand.png)

![Lavafeld](img/3d_h16b_lavafeld.png)

![3D-Ansicht der Inselkarte mit Krater und Rauchsäule](img/3d_h16b_karte_3d.png)

![Brauerei und Fähranleger als Modelle](img/3d_h16b_modelle.png)

## Lage und Prüfung

Mittelpunkt 40,1999° N, 8,1509° O: offenes Meer vor der Westküste Sardiniens (italienische Hoheitsgewässer, Zeitzone Europe/Rome),
etwa 15 km westlich von Klaus Island, rund 26 km vom nächsten Land. Prüfung (nur mit den optionalen Paketen, in einer eigenen venv):

```bash
python3 -m venv /tmp/coursecheck && /tmp/coursecheck/bin/pip install global-land-mask timezonefinder
/tmp/coursecheck/bin/python tools/check_course_location.py --island vulkaninsel
```

Ergebnis: alle 6115 Punkte (Küste, alle Wegenetz-Kanten, Knoten, Objekte, Landumriss) liegen auf Wasser, kein Land im Umkreis von 3 km
um die Stichprobenpunkte, 12,6 km Abstand zwischen den nächsten Punkten von Vulkaninsel und Klaus Island, Zeitzone überall Europe/Rome.
Die Küstenlinie erzeugt `tools/make_vulkaninsel.py` (fester Seed); die Datei liegt unter `courses/islands/` (nicht unter
`courses/*.json`, das sind die virtuellen GPS-Kurse der Nutzer). Die FIT-Datei bekommt die Lage über `geomap.py` wie bei Klaus Island.

## Übersichtskarte als Bild

```bash
python tools/make_island_map.py --course vulkaninsel --out docs/img/vulkaninsel_karte_2d.png
```
