# 3D-Modelle

Die 20 GLB-Dateien belegen zusammen 2.270.924 Bytes. Die Modelle werden mit
der Weboberfläche ausgeliefert. Für die Darstellung wird keine Verbindung
zu den Modellanbietern benötigt.

| Einsatz | Modelle | Quelle |
| --- | --- | --- |
| Küste | Drei Palmenvarianten, Steg, Wrack, Boot und Schatztruhe | [Kenney Pirate Kit](https://kenney.nl/assets/pirate-kit) |
| Vegetation und Felsen | Baum, zwei Buschvarianten und drei Felsvarianten | [Kenney Nature Kit](https://kenney.nl/assets/nature-kit) |
| Intervalltor | Holztor | [Kenney Toy Car Kit](https://kenney.nl/assets/toy-car-kit) |
| Leuchtturmkap und Stadion | Leuchtturm und überdachte Tribüne | [tevy Lighthouse](https://tevy.dev/models/lighthouse), [tevy Covered Grandstand](https://tevy.dev/models/grandstand) |
| Läuferfigur | Skelettmodell mit Stand- und Laufanimation | [Quaternius Man](https://poly.pizza/m/HMnuH5geEG) |
| Alternative Läuferfiguren | Matrose, Lotsin und Kundschafterin | [Kenney Mini Characters 2.0](https://opengameart.org/sites/default/files/kenney_mini-characters_2.0.zip) |

Die [Lizenzliste](../src/myrun_training/web/static/3d/assets/LICENSES.md)
nennt für jede Datei den Urheber, die Downloadadresse und die Anpassungen.
Alle 20 GLB-Dateien stehen unter [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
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

Die drei zusätzlichen Figuren belegen 533.988 Bytes. Zusammen mit fünf lokalen WebP-Vorschaubildern
sind es 564.660 Bytes zusätzlicher Paketdaten. [Figurenvergleich](3D_FIGUREN.md)

## G1 – Vendorte three.js-Addons (Grafik Stufe 1)

Aus dem npm-Paket `three@0.170.0` (`examples/jsm/`) liegen unverändert (MIT, Lizenz in `vendor/three/LICENSE`) lokal unter
`web/static/vendor/three/`; nur der Import `from 'three'` wurde auf `../three.module.min.js` umgestellt und Kommentarzeilen mit
Internetadressen wurden entfernt. Es gibt keinen CDN-Zugriff und keine Import-Map; die CSP bleibt „nur lokale Module“.

| Datei | Zweck |
|---|---|
| `postprocessing/EffectComposer.js`, `Pass.js`, `MaskPass.js`, `ShaderPass.js`, `RenderPass.js` | Ablauf der Nachbearbeitung (HDR-Halbfloat-Puffer) |
| `postprocessing/UnrealBloomPass.js`, `shaders/LuminosityHighPassShader.js` | Bloom (nur Stufen mittel/hoch) |
| `postprocessing/OutputPass.js`, `shaders/OutputShader.js` | ACES-Filmic-Tone-Mapping und sRGB-Ausgabe |
| `shaders/FXAAShader.js`, `shaders/CopyShader.js` | Kantenglättung (hoch) und Kopierschritt des Composers |
| `objects/Sky.js` | Himmelsmodell nach Preetham (vendort, derzeit ungenutzt: der eigene Verlaufshimmel passt besser zu den Themen) |
| `objects/Water.js` | Wasser mit Spiegelung und Normalkarte (Stufe hoch); **eine lokale Änderung:** der Spiegelpuffer ist `HalfFloatType` (HDR) |

Die Wasser-Normalkarte entsteht prozedural (`3d/watertex.js`, 128 × 128, kachelbar); es gibt keine Bild- oder HDR-Datei.
Die Umgebungsbeleuchtung (PMREM) wird zur Laufzeit aus dem eigenen Himmel berechnet (`scenery.js`). Erneut vendoren:
`npm pack three@0.170.0` in einem leeren Verzeichnis außerhalb des Repos, die Dateien der Tabelle kopieren, Importe und die
Wasser-Änderung wiederholen. Der statische Test `tests/test_g1_grafik.py` prüft, dass alle Dateien vorhanden sind, ihre Importe
auflösen und keine Internetadressen enthalten.
