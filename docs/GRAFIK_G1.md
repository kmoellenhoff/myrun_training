# Grafik Stufe 1 (G1) – Low-Poly bleibt, wird veredelt

Entscheidung des Nutzers vom 01.12.2026 (siehe [RESTPUNKTE_PLAN](auftraege/RESTPUNKTE_PLAN.md)). Reine Darstellung: keine Änderung an
Engine, Server oder Laufband-Befehlen. Technische Einordnung im Abschnitt „G1“ von [3D.md](3D.md), vendorte Addons in [3D_ASSETS.md](3D_ASSETS.md).

## Was sich ändert

- **Filmische Farben:** ACES-Filmic-Tone-Mapping mit Belichtung je Thema (`look.exposure` in `3d/theme.js`). Himmel, Sonnenhof und Leuchtendes
  werden als HDR-Werte in einen Halbfloat-Puffer gezeichnet, Tone Mapping und sRGB erfolgen im `OutputPass`.
- **Bloom nur für Leuchtendes:** Schwellwert im linearen HDR-Raum (je Thema 0,95–1,8). Nur Dinge mit Wert über dem Schwellwert leuchten:
  Lavasee, Lavaströme und -flecken, Glut, Glühwürmchen und Lampenhöfe der Nebelinsel, Leuchtfeuer, Laternen und Fenster (`matGlow`, Faktor 3),
  Lampe des Nebelboots, Sonnenscheibe. Beleuchtete Flächen und die HUD-Elemente (HTML) liegen darunter.
- **Kantenglättung:** FXAA nur in „hoch“ (statt Multisampling des Kontexts); niedrig und mittel behalten das bisherige Pixelverhältnis ohne Glättungspass.
- **Wasser:** prozedurale, kachelbare Normalkarte (`3d/watertex.js`, keine Bilddatei). Mittel: Phong-Wasser mit bewegter Normalkarte. Hoch: dasselbe,
  auf Vulkaninsel und Nebelinsel zusätzlich three.js `Water` mit Spiegelung (halbe Aktualisierungsrate, Spiegelpuffer HDR). Auf Klaus Island, Atoll und
  Stadion sah das Spiegelwasser flauer aus als das bisherige türkise/goldene Wasser mit Sonnenglanz und wurde dort nicht übernommen.
- **Himmel:** der eigene Verlaufshimmel bleibt (er trifft die Themenstimmung besser als `Sky`, vor allem Vulkan und Nebel/Mond), wird aber linear/HDR
  gezeichnet und hat einen kräftigeren Sonnenhof. `objects/Sky.js` liegt vendort bereit, wird aber nicht benutzt.
- **Umgebungslicht:** PMREM aus dem eigenen Himmel (ab mittel; wirkt auf `MeshStandardMaterial`, z. B. Figur und Modelle).
- **Schatten:** wie bisher (hoch: weich gefiltert, PCFSoft).
- **Hoch zusätzlich:** Farbfeinschliff (Sättigung 1,18, Kontrast 1,05) und leichte Vignette.
- **Nicht umgesetzt:** SSAO/GTAO (optional im Auftrag; die Kosten wären auf Tablets zu hoch). Figuren-Vorschau im Profil nutzt einen eigenen Renderer und
  bleibt unverändert. Aktivitätsfotos werden mit demselben Tone Mapping gerendert (ohne Bloom/FXAA/Feinschliff).

## Qualitätsstufen

| Stufe | Pässe | Wasser | Umgebungslicht |
|---|---|---|---|
| niedrig | kein Composer: direkt rendern, ACES-Tone-Mapping und Belichtung über den Renderer | wie bisher | aus |
| mittel | Composer: Rendern, Bloom (Viertelauflösung des Bildes), Output (Tone Mapping) | Normalkarte, keine Spiegelung | PMREM |
| hoch | + Bloom (halbe Auflösung), Feinschliff, FXAA | + Spiegelwasser (Vulkan, Nebel) | PMREM |

Die automatische Absenkung (< 30 FPS) schaltet über `engine.post.setQuality` die Pässe ab (geprüft im Browser: hoch → mittel → niedrig, dort ohne Composer und Zwischenpuffer, Größe und
Pixelverhältnis des Composers folgen der Fenstergröße). Ohne Halbfloat-Unterstützung rendert die Engine direkt mit Tone Mapping des Renderers.

## Vorher/Nachher (Qualität hoch, 1280 × 720, gleiche Kamera)

| Ort | vorher | nachher (hoch) |
|---|---|---|
| Klaus Island, Abendlicht (Küstenweg) | ![vorher](img/g1_vorher_klaus.png) | ![nachher](img/g1_nachher_klaus.png) |
| Vulkaninsel, Lavafeld | ![vorher](img/g1_vorher_vulkan_lava.png) | ![nachher](img/g1_nachher_vulkan_lava.png) |
| Vulkaninsel, Kraterrand | ![vorher](img/g1_vorher_vulkan_krater.png) | ![nachher](img/g1_nachher_vulkan_krater.png) |
| Lagunen-Atoll, Steg | ![vorher](img/g1_vorher_atoll_steg.png) | ![nachher](img/g1_nachher_atoll_steg.png) |
| Nebelinsel, Glühwürmchen | ![vorher](img/g1_vorher_nebel.png) | ![nachher](img/g1_nachher_nebel.png) |
| Stadion mit Fans | ![vorher](img/g1_vorher_stadion.png) | ![nachher](img/g1_nachher_stadion.png) |

Stufen im Vergleich (Klaus Island, Nebelinsel): [niedrig](img/g1_stufe_niedrig_klaus.png), [mittel](img/g1_stufe_mittel_klaus.png),
[niedrig](img/g1_stufe_niedrig_nebel.png), [mittel](img/g1_stufe_mittel_nebel.png).

## Bildrate (nur relativ)

Chromium mit SwiftShader (reine Software, kein Maßstab für echte Geräte), 1000 × 600, Klaus Island, stehende Szene, 15 s Messung:

| Stufe | FPS vorher | FPS nachher |
|---|---:|---:|
| niedrig | 40,1 | 35,7 (−11 %) |
| mittel | 19,0 | 13,6 (71 %) |
| hoch | 5,8 | 6,0 |

Eine erste Fassung mit Composer und FXAA auch in „niedrig“ und „mittel“ kam nur auf 22,1 bzw. 9,0 FPS; deshalb läuft „niedrig“ jetzt ohne Composer. „Mittel“ erreicht
das Ziel von 75 % in SwiftShader knapp nicht: der Halbfloat-Puffer in Bildschirmgröße und der Output-Pass kosten dort Füllrate, auch bei Bloom in Viertelauflösung und ohne FXAA.
Der Bloom-Anteil ist klein (0,5 → 0,25 brachte nur 12,4 → 13,6 FPS).

SwiftShader ist füllratenbegrenzt, jeder zusätzliche Vollbild-Pass kostet dort viel; auf einer GPU ist der Mehraufwand deutlich kleiner. Die Messung auf
echten Geräten (Tablet, Laptop, Handy) steht aus und gehört in die Gerätetest-Checkliste. Mit der Automatik fällt ein zu langsames Gerät weiterhin selbst
auf „niedrig“.

## Nachstellen

Simulator mit eigener Konfiguration starten, Nutzer anlegen, Kurs laden, im Browser (Playwright, Chromium mit `--use-gl=swiftshader`) `#/3d?debug=1` öffnen und
mit `window.__s3d` Position setzen; Vorher-Stand per `git archive HEAD` in ein temporäres Verzeichnis und separaten Simulator.
