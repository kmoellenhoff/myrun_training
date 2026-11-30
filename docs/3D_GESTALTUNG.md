# H9 – Gestaltung der 3D-Strecken

Die Insel- und Workout-Strecken zeigen eine tropische Küste bei Sonnenuntergang. Flächige Palmen,
kantige Felsen und wenige kräftige Farben machen den Verlauf des Wegs aus der Laufperspektive gut
erkennbar. Auf der 400-m-Bahn übernehmen die helle Linienführung und der ziegelrote Belag diese
Aufgabe. Himmel und Meer verbinden das Stadion mit der Inselkulisse. Die drei Zielbilder stehen im
[3D-Plan](PLAN_3D.md#konzeptbilder-prototyp-29112026).

## Farbpalette

Die sRGB-Farben stehen als Daten in [theme.js](../src/myrun_training/web/static/3d/theme.js).
`THEMES` verwendet die vorhandenen Werte von `scenery.theme`. Feste und mitlaufende Inselrunde,
Workout-Strecke und angepasste Runde nutzen `tropical`. Die 400-m-Bahn nutzt `stadium`.

| Fläche | `tropical` | `stadium` |
|---|---|---|
| Himmel von oben bis zum Horizont | `#534776` → `#E57696` → `#FFBD80` | `#5A4A78` → `#E37C80` → `#FFC78C` |
| Tief stehende Sonne | `#FFF0BB` | `#FFF0BB` |
| Nebel am Horizont | `#FFBD80` | `#FFC78C` |
| Wasser und flache Uferzone | `#237F85` / `#53AAA2` | `#377F89` / `#69AAA7` |
| Land | Gras `#6C883D`, Vegetation `#315F34`, Strand `#DEA96F` | Innenrasen `#6B8839` |
| Weg und Rand | `#ECC28B` / `#B98559` | Belag `#B84632`, Rand `#D7AA81`, Linien `#FFF0D3` |
| Tribüne und Sitzplätze | – | `#586275`, Sitze `#2E527B`, Akzent `#CA503D` |
| Schild und Schrift | `#563526` / `#FFF0D3` | `#563526` / `#FFF0D3` |

Für H5 schließt die Nebelfarbe an den Himmel am Horizont an. Die Nebeldistanzen folgen der
Qualitätsstufe. Kräftiges Hemisphärenlicht und ein Zusatzlicht von der Kameraseite halten die
Läuferfigur im Gegenlicht lesbar. Weg und benachbartes Gelände liegen leicht über dem Wasserstand.
Das Wegband bekommt nach oben zeigende Normalen, einen kleinen vertikalen Abstand zum Gelände und
Polygon-Offset. Ein einstellbarer Faktor kann Steigungen nur im Bild überhöhen. Höhenprofil,
Trainingswerte und Bandsteuerung verwenden die echten Werte. Schilder brauchen große
unbeleuchtete Schrift und ausreichend Vorlauf. Oben links,
oben rechts und unten bleiben die HUD-Zonen frei von wichtigen Kulissendetails. Palmen und andere
wiederholte Objekte werden instanziert oder zusammengeführt, Schatten bleiben lokal um die Figur,
und die sichtbaren Bahnlinien sind mindestens 5 cm breit.

## Orte und Wahrzeichen

`PLACE_NAMES` enthält die Beschriftungen für Schilder und die späteren Ziele im Wegenetz von H11.
Die Namen beschreiben die Kulisse vor Ort und geben eine Richtung vor.

| Ort | Name |
|---|---|
| Bucht | Segelfalterbucht |
| Leuchtturmkap | Kap der Windlaternen |
| Wrackriff | Treibholzriff |
| Inselgipfel | Fächerpalmenhöhe |
| Hafen | Salzmuschelkai |
| Dorf | Windseildorf |
| 400-m-Bahn | Stadion am Salzmuschelkai |

Die Bar **„Zum Laufenden Fass“** gehört an jede Strecke. Auf Klaus Island steht sie am Hafensteg,
auf Workout-Strecken und angepassten Runden am Start oder Ziel und an der 400-m-Bahn als
Kiosk oder Tribünenbar an der Zielgeraden. Ein Holzvordach mit einem eigenen Fass-Schild macht
die Bar wiedererkennbar. Die Gummiente liegt versteckt am Wegrand. Die Affenstatue mit fünf
Köpfen steht am Gipfel oder am Dschungelrand. Für das eigene Low-Poly-Modell bildet ein
fünfeckiger Steinsockel die Basis. Die fünf als getrennte Reliefs gestalteten Köpfe blicken
auf fünf Seiten des Sockels.

H3d liefert für beide Varianten von Klaus Island bereits Koordinaten für Hafensteg, Bar,
Gummiente, Affenstatue, Leuchtturm, Wrack und Schatztruhen. H4 liefert die Modelle.
H5 setzt die vorhandenen Platzierungen in die Szene um und ergänzt die Bar bei den übrigen
Strecken. Die benannten Wegziele und Abzweigungen folgen in H11.

## Schatztruhen an Kilometermarken

`KM_CHEST_STYLE` ordnet jeder Streckenmarke vom Typ `km` visuell eine Truhe vom Typ `chest` zu.
Die Truhe aus dunklem Holz (`#673D27`) mit Messingbeschlägen (`#DAA755`) steht sicher neben dem
Weg, mit gut lesbarer Kilometerzahl am Schild. H5 verwendet dafür vorhandene Truhen derselben
Kilometermarke aus `scenery.objects`. Fehlt eine Truhe an einer vorhandenen `km`-Marke, setzt H5
sie seitlich des Wegs an der Marke. Die beiden Klaus-Island-Varianten haben neun Truhen bei
Kilometer 1 bis 9 und separate Start- und Zielmarken. Die 400-m-Bahn hat eine Start-/Ziellinie
und keine Kilometermarken auf der Runde. Die goldene Bestleistungstruhe und die
Abzeichen folgen mit H14.

## Eigenständiges Insel-Abenteuer

Insel-Abenteuerspiele inspirieren die Atmosphäre. Aus Motiven wie Piraten, Schatzkarten,
einem Wrack und tropischen Küsten entstehen eigene Grafiken, Texte, Modelle und Namen.
Fremde Originalnamen und ähnlich klingende Varianten, Figuren,
Orte, Zitate, Logos, Musik sowie erkennbare Modell- und Szenennachbildungen sind
ausgeschlossen. Für zugekaufte oder übernommene Modelle und Audiodateien sind die in den
jeweiligen Häppchen vorgesehenen Lizenzen zu prüfen und zu dokumentieren. Die Welt enthält
keine Voodoo-Hütte. Die gewählten Hommagen und Spielideen stehen in der
[Themenplanung](3D_THEMEN.md).

Geister-Tempomacher, eigene Sprüche, Schatzkarte und Abzeichen sowie adaptive Musik und
Signale folgen in H12 bis H15. Weitere Inseln sind H16 und kommen ganz zuletzt.
