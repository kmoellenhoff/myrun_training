# 3D-Modelle

Die 17 GLB-Dateien belegen zusammen 1.736.936 Bytes. Die Modelle werden mit
der Weboberfläche ausgeliefert. Für die Darstellung wird keine Verbindung
zu den Modellanbietern benötigt.

| Einsatz | Modelle | Quelle |
| --- | --- | --- |
| Küste | Drei Palmenvarianten, Steg, Wrack, Boot und Schatztruhe | [Kenney Pirate Kit](https://kenney.nl/assets/pirate-kit) |
| Vegetation und Felsen | Baum, zwei Buschvarianten und drei Felsvarianten | [Kenney Nature Kit](https://kenney.nl/assets/nature-kit) |
| Intervalltor | Holztor | [Kenney Toy Car Kit](https://kenney.nl/assets/toy-car-kit) |
| Leuchtturmkap und Stadion | Leuchtturm und überdachte Tribüne | [tevy Lighthouse](https://tevy.dev/models/lighthouse), [tevy Covered Grandstand](https://tevy.dev/models/grandstand) |
| Läuferfigur | Skelettmodell mit Stand- und Laufanimation | [Quaternius Man](https://poly.pizza/m/HMnuH5geEG) |

Die [Lizenzliste](../src/myrun_training/web/static/3d/assets/LICENSES.md)
nennt für jede Datei den Urheber, die Downloadadresse und die Anpassungen.
Alle 17 GLB-Dateien stehen unter [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
Die Bar „Zum Laufenden Fass“, die Gummiente und die Affenstatue mit fünf Köpfen
sind eigene, prozedural erzeugte Modelle in
[`props.js`](../src/myrun_training/web/static/3d/props.js).

Die statischen GLBs bestehen jeweils aus einem indizierten Dreiecksnetz mit
Scheitelfarben und Normalen. Bei Kenney-Modellen mit Farbtextur sind die
Palettenfarben in den Scheitelfarben hinterlegt. Leuchtturm und Tribüne
übernehmen die Farben der Szene. Vegetation und Felsen verwenden innerhalb
einer Zelle gemeinsame Geometrie und gemeinsames Material. Die statischen
und animierten Dateien enthalten alle benötigten Daten und verwenden keine
Texturen oder zusätzlichen glTF-Decoder.

Die Clips der Läuferfigur heißen `Idle` und `Run`. Der Laufzyklus folgt
dem angezeigten Tempo. Fehlt ein Modell oder kann es nicht geladen werden,
bleibt für dieses Objekt der prozedurale Ersatz verfügbar.
