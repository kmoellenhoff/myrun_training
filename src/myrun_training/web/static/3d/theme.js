// SPDX-License-Identifier: EUPL-1.2
// Farbwerte als sRGB-Hexstrings. Die Schlüssel der Themen entsprechen scenery.theme.
// H16b: Vulkaninsel – dunkler Basalt, Asche, glühende Lava, rötlicher Himmel. `lights` und `terrain` sind optional (die anderen
// Themen behalten ihre festen Werte); `terrain` sind die Gelände-Farben der Vulkaninsel (volcano.js).
const VOLCANO_THEME = Object.freeze({
  skyZenith: '#2a1830',
  look: Object.freeze({ exposure: 1.3, bloom: { strength: 0.9, radius: 0.6, threshold: 0.95, soft: 0.8 }, waterMode: 'sea', waterTint: 0.9, reflect: true }),
  skySunset: '#b4402c',
  skyHorizon: '#f0904e',
  sun: '#ffd2a2',
  fog: '#a35c49',
  water: '#1f4a58',
  waterShallow: '#3d7a7a',
  deepWater: 0x123a4e,
  land: '#3b3639',
  vegetation: '#4a4636',
  beach: '#2c282b',
  walkway: '#9a8672',
  walkwayEdge: '#5a483c',
  sign: '#3b2a24',
  signText: '#ffe6c8',
  lights: Object.freeze({ sun: 0xffb27a, sunI: 3.2, hemiSky: 0xffc2a4, hemiGround: 0x5a4c52, hemiI: 1.5, back: 0xffbcae, backI: 1.05 }),
  clouds: Object.freeze({ lo: 0x4a2230, hi: 0xe07a4e }),
  terrain: Object.freeze({
    deepA: '#4a4144', deepB: '#12465e', foam: '#e9ddd2', wet: '#26211f', sand: '#322d30', sand2: '#4a4042',
    scrubA: '#59593c', scrubB: '#454b33', scrubC: '#6a6240', ashA: '#4b4648', ashB: '#5f585c', basalt: '#312e36',
    scoria: '#5f3429', sulfur: '#7d7138', rock: '#5a5360', obsidian: '#17151b', crack: '#ff5f14', rimGlow: '#8a3b25',
  }),
});

// Lagunen-Atoll: helles Türkis, weißer Sand, Palmen, Abendlicht. `terrain` = Gelände-Farben (lagoon.js); `waterOpacity` lässt den hellen
// Sandboden der Lagune durchscheinen (Tiefe sichtbar: flach hellgrün, tiefer blaugrün).
const LAGOON_THEME = Object.freeze({
  skyZenith: '#3d5f9a',
  look: Object.freeze({ exposure: 0.9, bloom: { strength: 0.3, radius: 0.5, threshold: 1.7, soft: 0.7 }, waterMode: 'lagoon', waterTint: 1.6 }),
  skySunset: '#f3a5a0',
  skyHorizon: '#ffd9a4',
  sun: '#fff2c8',
  fog: '#d6ecf0',
  water: '#37c9c4',
  waterShallow: '#7fe0d4',
  waterOpacity: 0.58,
  deepWater: 0x1a7fa8,
  land: '#a9c46a',
  vegetation: '#3f8f46',
  beach: '#f4e8c0',
  walkway: '#f6ecd0',
  walkwayEdge: '#d2bf91',
  sign: '#2f6f72',
  signText: '#fff6dc',
  lights: Object.freeze({ sun: 0xffd2a0, sunI: 3.1, hemiSky: 0xcfeaf5, hemiGround: 0xe8d6b0, hemiI: 1.75, back: 0xffe4cc, backI: 1.1 }),
  clouds: Object.freeze({ lo: 0xe7a6b8, hi: 0xfff0d6 }),
  terrain: Object.freeze({
    wet: '#dcc995', sand: '#f9f0d2', sand2: '#f1e3b6', grassA: '#9ec96a', grassB: '#7fb352', grassC: '#bfd274', foam: '#f7fffb',
    lagShallow: '#f6efd8', lagMid: '#b6e8dc', lagDeep: '#6dc7c3', seagrass: '#3f9a8c', reef: '#cde7d8', seaA: '#35a1b8', seaB: '#1c6b9c',
  }),
});

// Nebelinsel: mondhelle Nacht in Blau- und Nebelfarben, dunkles Wasser, kühles Mondlicht. Der Himmel ist am Horizont heller (Dunst), damit das Bild
// nicht zu dunkel wird und der Weg lesbar bleibt (der Weg ist hell, dazu stehen Wegleuchten). `sunEl` = Höhe des Mondes (Radiant), `sunGlow`/`sunDisc`
// = Farben des Mondhofs und der Scheibe im Himmel, `waterSpecular` = kühler Glanz auf dem Wasser, `fogScale` = Nebeldichte gegenüber der Qualitätsstufe.
const NEBEL_THEME = Object.freeze({
  skyZenith: '#101b3c',
  look: Object.freeze({ exposure: 1.3, bloom: { strength: 0.5, radius: 0.6, threshold: 1.2, soft: 0.6 }, waterMode: 'night', waterTint: 0.5, reflect: true }),
  skySunset: '#2f4573',
  skyHorizon: '#7b92bb',
  sun: '#dbe6ff',
  sunEl: 0.46,
  sunGlow: Object.freeze([0.42, 0.55, 0.9]),
  sunGlow2: Object.freeze([0.62, 0.72, 1.0]),
  sunDisc: Object.freeze([0.93, 0.96, 1.0]),
  fog: '#52678b',
  fogScale: Object.freeze({ near: 0.34, far: 0.5 }),
  water: '#213f5c',
  waterShallow: '#33607a',
  waterOpacity: 0.9,
  waterSpecular: 0xa9c2ff,
  deepWater: 0x11273d,
  land: '#2c4a40',
  vegetation: '#1d3a38',
  beach: '#7f8a9c',
  walkway: '#cfd9ea',
  walkwayEdge: '#7a8cab',
  sign: '#1b2539',
  signText: '#eaf1ff',
  lights: Object.freeze({ sun: 0xb4c8ff, sunI: 2.3, hemiSky: 0x93aadc, hemiGround: 0x35445d, hemiI: 2.0, back: 0x91a8dc, backI: 1.0 }),
  clouds: Object.freeze({ lo: 0x1c2848, hi: 0x6a80ae }),
  terrain: Object.freeze({
    wet: '#2b3a4a', sand: '#7e8a9d', sand2: '#66748a', foam: '#d3e0f4', deepA: '#33465a', deepB: '#12293f',
    mossA: '#2f5c4c', mossB: '#27493f', mossC: '#43705c', litter: '#3a4a3c', heather: '#4b4a63', rock: '#5a647a', rockD: '#3f485a',
  }),
});

export const THEMES = Object.freeze({
  tropical: Object.freeze({
    skyZenith: '#534776',
  look: Object.freeze({ exposure: 1.0, bloom: { strength: 0.3, radius: 0.5, threshold: 1.7, soft: 0.7 }, waterMode: 'sea', waterTint: 0.9 }),
    skySunset: '#E57696',
    skyHorizon: '#FFBD80',
    sun: '#FFF0BB',
    fog: '#FFBD80',
    water: '#237F85',
    waterShallow: '#53AAA2',
    land: '#6C883D',
    vegetation: '#315F34',
    beach: '#DEA96F',
    walkway: '#ECC28B',
    walkwayEdge: '#B98559',
    sign: '#563526',
    signText: '#FFF0D3',
  }),
  stadium: Object.freeze({
    skyZenith: '#5A4A78',
  look: Object.freeze({ exposure: 1.1, bloom: { strength: 0.25, radius: 0.5, threshold: 1.8, soft: 0.7 }, waterMode: 'sea', waterTint: 0.9 }),
    skySunset: '#E37C80',
    skyHorizon: '#FFC78C',
    sun: '#FFF0BB',
    fog: '#FFC78C',
    water: '#377F89',
    waterShallow: '#69AAA7',
    land: '#6B8839',
    walkway: '#B84632',
    walkwayEdge: '#D7AA81',
    laneLine: '#FFF0D3',
    grandstand: '#586275',
    seating: '#2E527B',
    seatingAccent: '#CA503D',
    sign: '#563526',
    signText: '#FFF0D3',
  }),
  volcano: VOLCANO_THEME,
  lagoon: LAGOON_THEME,
  nebel: NEBEL_THEME,
});

export const PLACE_NAMES = Object.freeze({
  bay: 'Segelfalterbucht',
  lighthouseCape: 'Kap der Windlaternen',
  wreckReef: 'Treibholzriff',
  summit: 'Fächerpalmenhöhe',
  harbor: 'Salzmuschelkai',
  village: 'Windseildorf',
  stadium: 'Stadion am Salzmuschelkai',
  bar: 'Zum Laufenden Fass',
  // H16b: Vulkaninsel
  volcanoHarbor: 'Aschenkai',
  volcanoCrater: 'Kraterrand',
  volcanoLavaField: 'Lavafeld Schwarzfurt',
  volcanoBrewery: 'Grog-Brauerei am Krater',
  volcanoFerry: 'Fähranleger Aschenkai',
  // Lagunen-Atoll
  lagoonHarbor: 'Perlmuttkai',
  lagoonBank: 'Seeschwalbenbank',
  lagoonVillage: 'Stelzenhain',
  lagoonDolphins: 'Delfinbucht',
  lagoonBridgeHead: 'Brückenkopf Perlmuttkai',
  lagoonBridgeKlaus: 'Brückenkopf Westdüne',
  // Nebelinsel
  fogHarbor: 'Laternenkai',
  fogClearing: 'Glühwürmchenlichtung',
  fogChapel: 'Mooskapelle',
  fogBeacon: 'Leuchtfeuer Irrlichthöhe',
  fogBay: 'Geisterbucht',
  fogDock: 'Nebelboot-Anleger Laternenkai',
  fogDockKlaus: 'Laternensteg Wrackstrand',
});

export const KM_CHEST_STYLE = Object.freeze({
  markerType: 'km',
  objectType: 'chest',
  wood: '#673D27',
  fittings: '#DAA755',
});
