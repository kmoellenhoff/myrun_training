// SPDX-License-Identifier: EUPL-1.2
// Farbwerte als sRGB-Hexstrings. Die Schlüssel der Themen entsprechen scenery.theme.
// H16b: Vulkaninsel – dunkler Basalt, Asche, glühende Lava, rötlicher Himmel. `lights` und `terrain` sind optional (die anderen
// Themen behalten ihre festen Werte); `terrain` sind die Gelände-Farben der Vulkaninsel (volcano.js).
const VOLCANO_THEME = Object.freeze({
  skyZenith: '#2a1830',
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

export const THEMES = Object.freeze({
  tropical: Object.freeze({
    skyZenith: '#534776',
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
});

export const KM_CHEST_STYLE = Object.freeze({
  markerType: 'km',
  objectType: 'chest',
  wood: '#673D27',
  fittings: '#DAA755',
});
