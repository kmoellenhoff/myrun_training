# Lagunen-Atoll – Karte, Wege und Routen

Dritte begehbare Insel neben [Klaus Island](KLAUS_ISLAND_KARTE.md) und der [Vulkaninsel](VULKANINSEL.md): fiktiv, ein Ring aus Sandstrand und Palmen um eine türkise Lagune, mit
Holzstegen auf Pfählen, Sandbänken und Delfinen. Fast eben, gedacht für Erholungsläufe. Technik: [3D.md, Abschnitt Lagunen-Atoll](3D.md#lagunen-atoll). **In der App
unter „Inselkarte“ (`#/karte`, Insel „Lagunen-Atoll“) ist die Karte immer aktuell**; die Insel steht von selbst in der Auswahl beim Training (Katalog `GET /api/courses3d`).

![2D-Übersichtskarte](img/lagunen_atoll_karte_2d.png)

## Maße

| | |
|---|---|
| Atollring (Standardroute) | 7,00 km, geschlossen, Start am Perlmuttkai (Hafen, Osten) |
| Ausdehnung | rund 2,6 × 1,9 km; Landstreifen 62 m nach außen, 48 m nach innen |
| Höhen | Ring 1,0 bis etwa 1,6 m über dem Wasser, Stege flach; Steigung praktisch 0 % |
| Lagune | Tiefe 0,7 bis 3 m, helle Flachstellen und dunklere Rinnen |

## Wegenetz und Routen

Ringknoten gegen den Uhrzeigersinn: **Perlmuttkai** (Start/Ziel, Bar „Zum Laufenden Fass“, Brückenkopf) · Weggabel Seeschwalbenbank (1,56 km) · Bankausgang (2,04 km) ·
Weggabel Stegpfad (3,70 km) · **Delfinbucht** (5,00 km) · Stegpfad-Ausgang (6,61 km). Orte in der Lagune: **Seeschwalbenbank** (Sandbank, Wahl: Ufer zum Ring oder zur
Lagune) und **Stelzenhain** (Sandbank mit Pfahlhütten, mitten auf dem Stegpfad).

| Route (`route_id`) | Länge | Verlauf |
|---|---|---|
| Atollring 7 km (`ringrunde`, Standard) | 7,00 km | nur Ring |
| Stegpfad über die Lagune (`stegpfad`) | 6,43 km | Ring, 2,35 km Holzsteg über die Lagune via Stelzenhain, Ring |
| Sandbankschleife (`sandbankschleife`) | 7,29 km | Steg zur Seeschwalbenbank, um die Sandbank, Steg zurück |
| Große Lagunenrunde (`grosse_lagunenrunde`) | 6,72 km | Sandbank und Stegpfad |

Stege (`deck`) sind Kanten ohne Wegband: Holzplanken auf Pfählen mit Geländer und Laternen. Anstieg je Route höchstens 3 m.

## Gestaltung

Theme „Lagune“: helles Türkis (Wasser halbtransparent, der helle Sandboden scheint durch), weißer Sand, Palmen, Abendlicht. Wahrzeichen: Pfahlhütten im Stelzenhain
(auch auf Pfählen im Wasser), Bar „Zum Laufenden Fass“ am Perlmuttkai, Brückenkopf (Torbogen), 6 km-Truhen, Gummiente (versteckt), Wegweiser. **Delfine** springen im
Takt (animiert, eine instanzierte Gruppe, Stufe „niedrig“ ohne Delfine, „mittel“ zwei Drittel). **C3:** drei Begegnungsstellen liegen 20 m neben dem Stegpfad (Stegbeginn beim Ring, Lagunenmitte, südlicher Steg; kleine Schwimmbahn 9–10 m), die älteren vier Gruppen weiter draußen.

![Delfine am Stegbeginn](img/c3_delfine_steg_1.png)
![Delfine in der Lagunenmitte](img/c3_delfine_steg_2.png)
![Delfine am südlichen Steg](img/c3_delfine_steg_3.png) Ortsnamen und Modelle sind eigene Erfindungen (Leitfaden in
[3D_THEMEN.md](3D_THEMEN.md)).

![Start mit Bar](img/3d_atoll_start_bar.png)
![Stegpfad über die Lagune](img/3d_atoll_steg_delfine.png)
![Stelzenhain](img/3d_atoll_stelzenhain.png)

## Brücke zu Klaus Island

Die Verbindung ist eine **Brücke** (Stil `bridge`): auf Klaus Island liegt die Kreuzung „Weggabel Atollbrücke“ 4,14 km nach dem Start an der Westküste (Vorgabe: auf der
Insel bleiben), am Perlmuttkai die „Weggabel Brücke“ 30 m nach dem Start. Wer abbiegt, läuft auf den Steg und über die Brücke; die Überfahrt ist wie beim Speedboot
20 m gelaufene Strecke (Zeitraffer), im Nebel wird ausgeblendet, drüben läuft man von der anderen Brücke herunter. Gelände-Modus auf Brücke und Übergang: 0 %.
Archipel-Routen: *Brücke zum Lagunen-Atoll* (4,23 km), *Atoll-Hüpfer* (Klaus Island – Atoll – zurück, 11,3 km), *Brücke nach Klaus Island* und *Atoll-Hüpfer
(Lagunen-Atoll – Klaus Island – zurück)*.

![Brückenkopf Klaus Island](img/3d_atoll_bruecke_klaus.png)
![Brücke im Nebel](img/3d_atoll_bruecke_nebel.png)
![Ankunft am Atoll](img/3d_atoll_bruecke_ankunft.png)
![Inselkarte](img/3d_atoll_inselkarte.png)
![Archipel-Übersicht](img/3d_atoll_archipel_karte.png)

## Lage und Prüfung

Mittelpunkt 40,2056° N, 8,2767° O: offenes Meer westlich von Klaus Island (Zeitzone Europe/Rome), nächste Punkte 1,7 km von Klaus Island, 8,3 km von der Vulkaninsel; die
Brückenköpfe liegen 1,8 km auseinander (kleiner GPS-Sprung). Prüfung (nur mit den optionalen Paketen, in eigener venv):

```bash
python3 -m venv /tmp/coursecheck && /tmp/coursecheck/bin/pip install global-land-mask timezonefinder
/tmp/coursecheck/bin/python tools/check_course_location.py --island lagunen_atoll
/tmp/coursecheck/bin/python tools/check_course_location.py --ferry
```

Ergebnis: alle 5190 Punkte auf Wasser, kein Land im Umkreis von 3 km, Zeitzone überall Europe/Rome, Brücke 1,8 km. Ohne die Pakete prüft `tests/test_lagoon.py` Abstände und
Überlappung mit Klaus Island und Vulkaninsel. Die Küstenlinie erzeugt `tools/make_lagunen_atoll.py`.

## Übersichtskarte als Bild

```bash
python tools/make_island_map.py --course lagunen_atoll --out docs/img/lagunen_atoll_karte_2d.png
```
