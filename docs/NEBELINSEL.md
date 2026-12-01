# Nebelinsel – Karte, Wege und Routen

Vierte begehbare Insel neben [Klaus Island](KLAUS_ISLAND_KARTE.md), der [Vulkaninsel](VULKANINSEL.md) und dem [Lagunen-Atoll](LAGUNEN_ATOLL.md): fiktiv, eine Nacht mit Mondlicht und Nebel,
Glühwürmchen im Wald, ein Leuchtfeuer auf der Irrlichthöhe, eine verlassene Kapelle und ein Geisterschiff in der Bucht. Sanft wellig, gedacht für ruhige lange Läufe. Technik:
[3D.md, Abschnitt Nebelinsel](3D.md#nebelinsel). **In der App unter „Inselkarte“ (`#/karte`, Insel „Nebelinsel“) ist die Karte immer aktuell**; die Insel steht von selbst in der Auswahl
beim Training (Katalog `GET /api/courses3d`).

![2D-Übersichtskarte](img/nebelinsel_karte_2d.png)

## Maße

| | |
|---|---|
| Küstenrunde (Standardroute) | 9,00 km, geschlossen, Start am Laternenkai (Hafen, Norden) |
| Ausdehnung | rund 3,4 × 2,3 km |
| Höhen | Küste 1,2 bis etwa 7 m, Mooskapelle 17 m, Leuchtfeuer 20 m; Steigungen höchstens 2,7 % |

## Wegenetz und Routen

Küstenknoten gegen den Uhrzeigersinn: **Laternenkai** (Start/Ziel, Bar „Zum Laufenden Fass“, Nebelboot-Anleger) · Weggabel Nebelwald (1,80 km) · Waldausgang (4,00 km) · **Geisterbucht** (4,70 km) ·
Weggabel Leuchtfeuer (5,94 km) · Feuerpfad-Ausgang (7,56 km). Orte im Inneren: **Glühwürmchenlichtung**, **Mooskapelle** (Waldpfad), **Leuchtfeuer Irrlichthöhe** (Feuerpfad).

| Route (`route_id`) | Länge | Anstieg | Verlauf |
|---|---|---|---|
| Nebelküste 9 km (`nebelkueste`, Standard) | 9,00 km | 14 m | nur Küstenweg |
| Glühwürmchenwald (`gluehwuermchenwald`) | 9,59 km | 24 m | Waldpfad über Lichtung und Mooskapelle |
| Leuchtfeuer-Schleife (`leuchtfeuerschleife`) | 9,22 km | 27 m | hinauf zum Leuchtfeuer und hinunter |
| Große Nebelrunde (`grosse_nebelrunde`) | 9,81 km | 37 m | Waldpfad und Leuchtfeuer |

## Gestaltung

Theme „Nebel“: Nachtblau, Mondlicht, kühle Nebelfarben, dunkles Wasser. Der Weg ist hell und von Wegleuchten gesäumt, der Nebel lässt den Weg stets sichtbar. Wahrzeichen: **Mooskapelle** (Ruine mit Glockenstuhl
und trüben Lichtern), **Leuchtfeuer** (Turmruine mit Feuerkorb und kreisendem Lichtstrahl), **Geisterschiff** (durchscheinend, Geisterkapitän am Ruder), Bar „Zum Laufenden Fass“ am Laternenkai, 8 km-Truhen,
Gummiente (versteckt), Wegweiser. **Glühwürmchen** schweben vor allem im Wald und an der Lichtung (Stufe „niedrig“ ohne Glühwürmchen, Sterne, Lichtstrahl und Geisterschiff). Ortsnamen und Modelle sind eigene
Erfindungen ([3D_THEMEN.md](3D_THEMEN.md)).

![Start mit Bar](img/3d_nebel_start_bar.png)
![Glühwürmchenwald](img/3d_nebel_wald_gluehwuermchen.png)
![Mooskapelle](img/3d_nebel_kapelle.png)
![Leuchtfeuer](img/3d_nebel_leuchtfeuer.png)
![Geisterschiff in der Geisterbucht](img/3d_nebel_geisterbucht.png)

## Nebelboot zu Klaus Island

Das **Nebelboot** (Stil `lantern`) verbindet den Laternenkai mit der Südküste von Klaus Island (Wrackstrand, „Weggabel Nebelboot“, Anleger „Laternensteg Wrackstrand“); die Anleger liegen 2,3 km auseinander.
Technisch wie das Speedboot: 20 m gelaufene Strecke im Zeitraffer, ohne Laufunterbrechung; ohne Wahl bleibt es auf der Insel. Archipel-Routen: *Nebelboot zur Nebelinsel*, *Nebel-Hüpfer (Klaus Island – Nebelinsel –
zurück)*, *Nebelboot nach Klaus Island*, *Nebel-Hüpfer (Nebelinsel – Klaus Island – zurück)*. Die Überfahrt ab Klaus Island liegt bei Start im Hafen wegen der Küstenführung erst nach 8,2 km. **Früher (C3):** *Nebelboot ab Wrackstrand* (572 m) und *Nebel-Runde ab Wrackstrand* (Klaus Island – Nebelinsel – zurück, 9,66 km) beginnen am Wrackstrand (Knoten `n_riff_ab`, Südküste), die Überfahrt kommt nach 516 m (480 m Küste, 36 m Steg). Der Start ist die erste Kante der Route, Figur, GPS und Geist folgen der Kantenfolge; auf der Archipel-Übersicht (Inselkarte) markiert eine rote Flagge den Startpunkt.

![Start am Wrackstrand](img/c3_nebelboot_1_start.png)
![Anleger](img/c3_nebelboot_2_anleger.png)
![Steg](img/c3_nebelboot_3_steg.png)
![Überfahrt](img/c3_nebelboot_4_ueberfahrt.png)
![Ankunft](img/c3_nebelboot_5_ankunft.png)
![Start-Flagge in der Übersicht](img/c3_archipel_karte_start.png)

![Nebelboot-Steg](img/3d_nebel_steg.png)
![Nebelboot](img/3d_nebel_nebelboot.png)
![Streckenauswahl](img/3d_nebel_auswahl.png)
![Inselkarte](img/3d_nebel_inselkarte.png)
![Archipel-Übersicht mit vier Inseln](img/3d_nebel_archipel_karte.png)

## Musik

Stimmung „Nebel“ (`klang.js`): entspannte Chillout-/Elektro-Musik in E-Moll, ruhiger und dunkler als das Atoll: tiefe Pads mit Hall, Sub-Bass, gedämpfter Beat um 80 bis 90 BPM, Nachtwind, ferne Glocke; generativ,
keine bekannten Stücke. Alarmton hat Vorrang, die Lautstärkegrenze bleibt.

## Lage und Prüfung

Mittelpunkt 40,1553° N, 8,3385° O (Ursprung 40,156° N, 8,340° O): offenes Meer südlich von Klaus Island (Zeitzone Europe/Rome). Prüfung (nur mit den optionalen Paketen, in eigener venv):

```bash
python3 -m venv /tmp/coursecheck && /tmp/coursecheck/bin/pip install global-land-mask timezonefinder
/tmp/coursecheck/bin/python tools/check_course_location.py --island nebelinsel
/tmp/coursecheck/bin/python tools/check_course_location.py --ferry
```

Ergebnis: alle 8360 Punkte auf Wasser, kein Land im Umkreis von 3 km, Zeitzone überall Europe/Rome, 2,3 km zu Klaus Island, 5,2 km zum Lagunen-Atoll, 14 km zur Vulkaninsel. Ohne die Pakete prüft
`tests/test_nebel.py` Abstände und Überlappung. Die Küstenlinie erzeugt `tools/make_nebelinsel.py`.

## Übersichtskarte als Bild

```bash
python tools/make_island_map.py --course nebelinsel --out docs/img/nebelinsel_karte_2d.png
```
