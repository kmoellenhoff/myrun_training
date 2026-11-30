# Läuferfiguren im Vergleich

Die drei Kandidaten aus Kenneys *Mini Characters* ergänzen die beiden bisherigen Figuren. Sie
unterscheiden sich in Kleidung, Kopfbedeckung und Silhouette. Im Nutzerprofil stehen alle fünf
Figuren zur Auswahl. Voreingestellt ist der aktuelle Läufer (`runner`).
[360°-Vorschau im Nutzerprofil](img/figuren/profil-vorschau.png)

| Figur | Quelle | Lizenz | Dreiecke | Modelldatei | Animationen | Bilder |
|---|---|---|---:|---:|---|---|
| Klötzchenfigur (`classic`) | [Projektmodell](../src/myrun_training/web/static/3d/avatar.js) | [EUPL 1.2](../LICENSE) | 428 | prozedural | Stand, Lauf (berechnet) | [Ansichten](#klötzchenfigur) |
| Aktueller Läufer (`runner`) | [Quaternius – Man](https://poly.pizza/m/HMnuH5geEG) | CC0 1.0 | 1.852 | 422.708 B | `Idle`, `Run` | [Ansichten](#aktueller-läufer) |
| Matrose (`kenney-sailor`) | [Kenney Mini Characters 2.0][mini], `character-male-g.glb` | CC0 1.0 | 877 | 181.188 B | `Idle`, `Run` | [Ansichten](#matrose) |
| Lotsin (`kenney-navigator`) | [Kenney Mini Characters 2.0][mini], `character-female-c.glb` | CC0 1.0 | 780 | 170.212 B | `Idle`, `Run` | [Ansichten](#lotsin) |
| Kundschafterin (`kenney-scout`) | [Kenney Mini Characters 2.0][mini], `character-raider.glb` | CC0 1.0 | 880 | 182.588 B | `Idle`, `Run` | [Ansichten](#kundschafterin) |

Die Dreieckszahlen beziehen sich auf die Figur. Die drei Kandidaten belegen zusammen **533.988 Bytes**.
Sie verwenden glTF-Skelette, Scheitelfarben und eingebettete Geometrie. Für die Vergleiche wurde Kenneys
`idle` zu `Idle` und `sprint` zu `Run`. Der Laufzyklus folgt dem Tempo der 3D-Ansicht. Die Bearbeitung
vereinheitlicht Größe, Bodenhöhe und Blickrichtung und begrenzt die vertikale Bewegung der Laufpose.

## Geprüfte Quellen

| Paket | Befund |
|---|---|
| [Kenney Pirate Kit 2.1][pirate] | CC0 in `License.txt`. Kulissen und ein animierter Gegenstand. Das Paket enthält keine humanoide Läuferfigur. |
| [Kenney Mini Characters 2.0][mini] | CC0 in `License.txt`. 20 geskinte Figuren mit `idle` und `sprint`. Die drei ausgewählten Figuren decken Kopftuch, Mütze und einfache Lederkleidung ab. |
| [Kenney Blocky Characters 2.0][blocky] | CC0 in `License.txt`. 18 Figuren mit `idle` und `sprint` über starre Gliederknoten. Für diese Auswahl wurden Modelle mit glTF-Skin bevorzugt. |
| [Quaternius Pirate Pack][quaternius] | Die Seite des Urhebers weist CC0 aus. Das Archiv enthält Kulissen und eine animierte Truhe. |
| [KayKit Adventurers][adventurers] | Kein passender OpenGameArt-Spiegel gefunden. Das Paket bleibt außerhalb der Auswahl. |
| [KayKit Character Animations 1.2][animations] | CC0 in `License.txt`. Die Beispiel-GLB trägt `Idle` und `Run`, ihr Skelett enthält keine Beingelenke. |

## Aufnahmen auf Klaus Island

Klaus Island im Simulator mit Phase-0-Sperre und Testprofil „Läufer A“. Chromium/Playwright mit
SwiftShader rendert alle Ansichten in **1600 × 900**. Die Figuren teilen denselben Laufabschnitt und
dieselbe Ausrichtung. Die Verfolgeransicht nutzt die App-Kamera. Die Nah- und die Frontansicht
entstehen mit einer Prüfkamera in demselben Szenenausschnitt. Die Aufnahmen zeigen die Laufpose
bei 2,8 km/h rund 8,5 m nach dem Start der Küstenrunde.

Der Matrose setzt mit Augenklappe und Bart den deutlichsten Piratenakzent. Die Lotsin trägt Blau
und Rot, die Kundschafterin Grün und Braun. Alle drei haben kompaktere Körperproportionen als die
bisherigen Läuferfiguren.

### Klötzchenfigur

| Verfolger | Hinten nah | Frontal |
|---|---|---|
| ![Klötzchenfigur aus der Verfolgerkamera](img/figuren/classic-verfolger.png) | ![Klötzchenfigur von hinten nah](img/figuren/classic-hinten-nah.png) | ![Klötzchenfigur frontal](img/figuren/classic-frontal.png) |

### Aktueller Läufer

| Verfolger | Hinten nah | Frontal |
|---|---|---|
| ![Aktueller Läufer aus der Verfolgerkamera](img/figuren/runner-verfolger.png) | ![Aktueller Läufer von hinten nah](img/figuren/runner-hinten-nah.png) | ![Aktueller Läufer frontal](img/figuren/runner-frontal.png) |

### Matrose

| Verfolger | Hinten nah | Frontal |
|---|---|---|
| ![Matrose aus der Verfolgerkamera](img/figuren/kenney-sailor-verfolger.png) | ![Matrose von hinten nah](img/figuren/kenney-sailor-hinten-nah.png) | ![Matrose frontal](img/figuren/kenney-sailor-frontal.png) |

### Lotsin

| Verfolger | Hinten nah | Frontal |
|---|---|---|
| ![Lotsin aus der Verfolgerkamera](img/figuren/kenney-navigator-verfolger.png) | ![Lotsin von hinten nah](img/figuren/kenney-navigator-hinten-nah.png) | ![Lotsin frontal](img/figuren/kenney-navigator-frontal.png) |

### Kundschafterin

| Verfolger | Hinten nah | Frontal |
|---|---|---|
| ![Kundschafterin aus der Verfolgerkamera](img/figuren/kenney-scout-verfolger.png) | ![Kundschafterin von hinten nah](img/figuren/kenney-scout-hinten-nah.png) | ![Kundschafterin frontal](img/figuren/kenney-scout-frontal.png) |

[mini]: https://opengameart.org/sites/default/files/kenney_mini-characters_2.0.zip
[pirate]: https://opengameart.org/sites/default/files/kenney_pirate-kit_2.1.zip
[blocky]: https://opengameart.org/sites/default/files/kenney_blocky-characters_2.0.zip
[quaternius]: https://opengameart.org/content/low-poly-pirate-pack
[adventurers]: https://kaylousberg.itch.io/kaykit-adventurers
[animations]: https://opengameart.org/sites/default/files/kaykit_character_animations_1.2.zip
