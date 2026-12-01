# Klaus Island – Übersichtskarte

Die zweite Insel steht in [VULKANINSEL.md](VULKANINSEL.md) (`tools/make_island_map.py --course vulkaninsel`).

Karten der fiktiven Insel aus [Wegenetz (H11)](3D.md#h11--wegenetz), [Routenwahl (H11b)](3D.md#h11b--route-vorab-wählen-wegenetz-bei-weg-folgt-band-insel-steuert-steigung)
und [Ortsnamen und Farben](3D_GESTALTUNG.md). **In der App unter „Inselkarte“ (`#/karte`) ist die Karte immer aktuell**: Die
Seite liest zur Laufzeit `GET /api/courses3d` und `GET /api/courses3d/<id>` (Land, Wahrzeichen, Marken, Netz mit Kanten,
Knoten und Routen). Neue Routen, Abzweige und Orte erscheinen dort von selbst, Farben und Legende werden aus den Daten
gebildet. Die PNG-Bilder unten sind ein Stand für die Doku.

## 2D-Aufsicht

![2D-Karte von Klaus Island](img/klaus_island_karte_2d.png)

Land mit Höhenfärbung (aus den Wegeprofilen interpoliert, 0 bis 60 m), Küstenrunde (hell) mit km-Marken 1–9 und
Start/Ziel, die vier Abzweige in eigener Farbe, Kreuzungen als Punkte mit Namen, Orte und Wahrzeichen als Symbole,
Nordpfeil und Maßstab (lokale Meter). Rechts: Routentabelle, eine Mini-Karte je Route (Route hervorgehoben) und Legende.

## 3D-Ansicht (schräg)

Die echte Szene (`3d/scenery.js`, Qualität „hoch“) aus Südwesten und aus Nordosten, Wege als farbige Bänder, Ortsnamen als
Beschriftung über der Szene. Die Höhen sind vierfach überhöht (nur Darstellung).

![3D aus Südwesten](img/klaus_island_karte_3d.png)

![3D aus Nordosten](img/klaus_island_karte_3d_no.png)

## Routen

| Route | Länge | Anstieg | Abzweige |
|---|---|---|---|
| Küstenrunde 10 km | 10,00 km | 72 m | – (nur Küstenweg) |
| Dorfrunde | 10,02 km | 72 m | Windseildorf |
| Leuchtturmschleife | 10,06 km | 74 m | Kap der Windlaternen |
| Gipfelrunde | 10,06 km | 83 m | Fächerpalmenhöhe |
| Wrackstrand-Runde | 9,95 km | 70 m | Treibholzriff |
| Große Inselrunde | 10,09 km | 82 m | Windseildorf, Kap der Windlaternen, Fächerpalmenhöhe, Treibholzriff |

Der Anstieg ist die Summe aller Höhenzunahmen entlang der Kanten der Route (aus den Kantenprofilen).

Farben der Abzweige in der Karte: Küstenweg hell (`#F4E3C1`), Abzweige der Reihe nach aus einer festen Palette (Rot,
Gelb, Grün, Violett, …). Die Küstenrunde besteht aus den Kanten `kueste_1` bis `kueste_10`; ein Abzweig besteht aus
zwei Kanten (hin zum Ort und zurück zur Küste), siehe [3D.md](3D.md#klaus-island).

## Weboberfläche „Inselkarte“

- **2D** (SVG im Browser): zoom- und verschiebbar (Mausrad, Pinch, Ziehen, Knöpfe), Route wählen hebt sie hervor, Tippen auf
  Weg oder Kreuzung zeigt Name und Länge, Nordpfeil, Maßstab, Höhenfärbung.
- **3D-Ansicht**: Umschalter auf derselben Seite; echte Szene, Orbit-Steuerung (Ziehen = drehen, Mausrad/Pinch = zoomen,
  Doppeltippen = Ausgangsansicht), Routen farbig, Beschriftung als Overlay. Rendert nur, solange sichtbar; ohne WebGL 2 nur
  2D; nutzt die gespeicherte Qualitätsstufe (sonst die für das Gerät empfohlene).
- Adressparameter (`#/karte?…`): `ansicht=3d`, `route=<id>`, `kurs=<id>`, `az`, `tilt`, `dist`, `debug=1`.
- Reine Anzeige, es geht nichts an das Laufband.

| 2D Desktop | 3D Desktop |
|---|---|
| ![2D Desktop](img/karte_web_2d_desktop.png) | ![3D Desktop](img/karte_web_3d_desktop.png) |

| 2D Handy | 3D Handy |
|---|---|
| ![2D Handy](img/karte_web_2d_handy.png) | ![3D Handy](img/karte_web_3d_handy.png) |

## Überhöhung und Regler (3D-Ansicht)

Die 3D-Karte zeigt das Gelände **stark überhöht**: Standard **6×**, einstellbar mit dem Regler „Überhöhung“ (1× bis 10×,
unten links in der Karte; der Wert wird je Browser gemerkt). Beim Verschieben des Reglers wird die Szene nach kurzer Ruhe
neu aufgebaut (ca. 1–2 s). Nur Gelände, Wege (Wegbänder, Stadionfläche) und Beschriftungen werden höher; Palmen,
Gebäude und Statuen behalten ihre Proportionen und stehen auf dem höheren Gelände. Das Stadion bleibt eben, Kanten des
Wegenetzes und Stadionfläche benutzen denselben Faktor wie der Hauptweg (keine schwebenden oder versunkenen Wege).

Technik: `buildCourse(…, {exag, maxDisplayRange: Infinity, fineCell, waterSize})` in `3d/islandmap.js`. Ohne diese Optionen
(Laufansicht `#/3d`) bleibt alles wie bisher: Überhöhung 3 bzw. 4 und Deckel `MAX_DISPLAY_RANGE_M = 90` m für den
dargestellten Höhenunterschied (auf Klaus Island wirkt 4× dort nur als ca. 1,9×). `fineCell` baut das Gelände überall gleich fein
in großen Kacheln (Zellgröße je Qualitätsstufe: niedrig 18 m, mittel 11 m, hoch 7 m), `waterSize` lässt die Wasserfläche alle
Kacheln bedecken (kein quadratischer Rand, kein heller Geländeblock mehr). Test: `tests/test_karte_ueberhoehung.py`.

## Meine Schatzkarte (H14)

Der Schalter **Meine Schatzkarte** färbt die Wege nach deinem Lauffortschritt (Nutzerwahl, Abdeckung in %, Truhen an erreichten Orten,
gestrichelter Nebel für Ungelaufenes); er gilt für 2D- und 3D-Ansicht. Die Gummiente erscheint erst, wenn der Nutzer sie gefunden hat.
Unter der Karte steht die Abzeichen-Übersicht. Abzeichen bleiben dauerhaft (auch nach dem Löschen eines Laufs); die Wege
spiegeln die vorhandenen Läufe und werden beim Löschen und beim App-Start automatisch neu berechnet (kein Knopf, siehe [3D.md](3D.md#c4--abzeichen-dauerhaft-wege-karte-spiegelt-die-läufe)). Details und Regeln: [3D.md](3D.md#h14--schatzkarte-abzeichen-goldene-truhe).
Screenshots: [2D](img/3d_h14_schatzkarte_2d.png), [3D](img/3d_h14_schatzkarte_3d.png).

## Neu erzeugen

```bash
# 2D-Karte (nur Pillow; Daten aus courses/island3d.py)
python tools/make_island_map.py                      # → docs/img/klaus_island_karte_2d.png (2400 × 1800)

# 3D-Bilder: Server im Simulator starten, dann mit Node-Playwright (global installiert) die Seite #/karte aufnehmen
myrun-training --config <toml mit data_dir unter /tmp> --sim serve --port 8774 &
NODE_PATH=$(npm root -g) node tools/island_map_3d/render.mjs --url http://127.0.0.1:8774 --out docs/img
```

`render.mjs` verändert keinen App-Code: es öffnet `#/karte?ansicht=3d&az=…&tilt=…` mit Software-Rendering
(SwiftShader), setzt die Qualität „hoch“ und speichert den Ausschnitt mit Routen-Auswahl und Karte
(`klaus_island_karte_3d.png` aus Südwesten, `…_3d_no.png` aus Nordosten). Test: `tests/test_island_map.py`.

**Fähranleger (H16a):** Im Archipel-Kurs (`klaus_island_archipel`) liegt 170 m nach dem Start am Salzmuschelkai die Kreuzung **Weggabel Fähre**
(*Weiter auf der Küste*, Vorgabe, oder *Fähre zur Vulkaninsel* über den Steg zum Fähranleger); siehe [3D.md](3D.md#h16a--archipel-und-fähre). Die
Inselkarte zeigt die Insel allein oder als Teil der Archipel-Übersicht mit Fährlinie.

*Fiktive Insel, GPS-Lage im Mittelmeer vor Sardinien (nur für Virtual Run).
Workout-Strecken liegen nicht auf der Insel.*
