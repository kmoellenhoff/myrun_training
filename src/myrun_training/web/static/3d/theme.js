// SPDX-License-Identifier: EUPL-1.2
// Farbwerte als sRGB-Hexstrings. Die Schlüssel der Themen entsprechen scenery.theme.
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
});

export const KM_CHEST_STYLE = Object.freeze({
  markerType: 'km',
  objectType: 'chest',
  wood: '#673D27',
  fittings: '#DAA755',
});
