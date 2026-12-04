// Reine Logik für das große +/− (Laufen und Rad): Lage aus dem Snapshot bestimmen, Beschriftung, Wertanzeige, Endpunkt/Body
// und Tastenzuordnung. Ohne DOM-, Window- oder Netzabhängigkeiten. Die Grenzen (Tempo, Steigung, Leistung) erzwingt allein der Server.
import {
  isBikeSnap, canUseBikeGear, canUseIntensity, canAdjustFreeTargetPower,
  formatIntensity, formatPower, formatGear, formatGrade, formatOffsetPct,
} from './bike-ui-model.js';

export const PM_STEP_PCT = 5;           // Prozent je Druck (Laufen Tempo, Rad Intensität/Zielleistung)
const MIN_RUNNING_KMH = 0.3;            // Näherung für „Band läuft“ (der Server prüft selbst)

/** Lagen des +/−. */
export const PM_MODES = Object.freeze({
  RUN_WORKOUT: 'run_workout',
  RUN_WALK: 'run_walk',
  BIKE_ERG_OFFSET: 'bike_erg_offset',
  BIKE_POWER: 'bike_power',
  BIKE_GEAR: 'bike_gear',
});

const fmtKmh = (v) => `${(Math.round(v * 10) / 10).toFixed(1).replace('.', ',')} km/h`;

/**
 * Bestimmt, ob und wie das +/− wirkt. `null` = ausblenden (Training läuft nicht, ERG aus, Verbindung weg, Band steht,
 * kein Soll-Tempo, Rolle nicht im passenden Modus).
 * @param {object | null | undefined} snap
 * @param {{ link?: string, limits?: { max_speed_kmh?: number, min_speed_kmh?: number } | null }} [opts]
 * @returns {null | { mode: string, caption: string, value: string, short: string, plusLabel: string, minusLabel: string, canPlus: boolean, canMinus: boolean, key: string }}
 */
export function plusMinusState(snap, { link = 'up', limits = null } = {}) {
  if (!snap || link !== 'up') return null;
  if (snap.state !== 'running' || snap.erg_enabled === false || snap.connection_lost) return null;
  if (isBikeSnap(snap)) {
    const b = snap.bike || {};
    if (canUseBikeGear(snap)) {
      return make(PM_MODES.BIKE_GEAR, 'Gang', `Gang ${formatGear(b.gear, b.gears)} · ${formatGrade(b.grade_pct)}`,
        'Gang hoch', 'Gang runter', { short: formatGear(b.gear, b.gears) });
    }
    if (canUseIntensity(snap)) {
      return make(PM_MODES.BIKE_ERG_OFFSET, '5 %', formatIntensity(b.erg_offset_pct),
        'Intensität um 5 Prozent erhöhen', 'Intensität um 5 Prozent senken', { short: formatOffsetPct(b.erg_offset_pct) });
    }
    if (canAdjustFreeTargetPower(snap)) {
      return make(PM_MODES.BIKE_POWER, '5 %', formatPower(b.target_power_w),
        'Zielleistung um 5 Prozent erhöhen', 'Zielleistung um 5 Prozent senken', { short: formatPower(b.target_power_w) });
    }
    return null;
  }
  const t = snap.telemetry || {};
  if (!((t.speed_meas_kmh || 0) > MIN_RUNNING_KMH)) return null;      // Band muss laufen
  const maxKmh = limits && Number.isFinite(limits.max_speed_kmh) ? limits.max_speed_kmh : null;
  const minKmh = limits && Number.isFinite(limits.min_speed_kmh) ? limits.min_speed_kmh : 0.5;
  if (snap.course_walk) {
    const cur = t.speed_set_kmh;
    if (!Number.isFinite(cur)) return null;
    const cwLimit = Number.isFinite(snap.course_walk.speed_limit_kmh) ? snap.course_walk.speed_limit_kmh : maxKmh;
    return make(PM_MODES.RUN_WALK, '5 %', fmtKmh(cur), 'Tempo um 5 Prozent erhöhen', 'Tempo um 5 Prozent senken', {
      short: `${fmtKmh(cur)}`.replace(' km/h', ''),
      canPlus: cwLimit == null || cur < cwLimit - 0.05,      // erst an der Grenze gesperrt (davor kappt der Server den Schritt)
      canMinus: cur > minKmh + 0.05,
    });
  }
  const kmh = snap.current_step?.target_speed?.kmh;
  if (!Number.isFinite(kmh)) return null;      // ohne Soll-Tempo nichts zu verstellen
  const shown = maxKmh != null ? Math.min(kmh, maxKmh) : kmh;
  const pct = snap.manual_offsets?.speed_pct;
  const offset = formatOffsetPct(Number.isFinite(pct) ? pct : 0);
  return make(PM_MODES.RUN_WORKOUT, '5 %', `Tempo ${offset} · ${fmtKmh(shown)}`,
    'Tempo um 5 Prozent erhöhen', 'Tempo um 5 Prozent senken', { short: offset });
}

function make(mode, caption, value, plusLabel, minusLabel, extra = {}) {
  return { mode, caption, value, short: value, plusLabel, minusLabel, canPlus: true, canMinus: true, key: `${mode}|${caption}`, ...extra };
}

/**
 * Endpunkt und Body für einen Druck (`dir` = +1 oder −1).
 * @param {string} mode
 * @param {1 | -1} dir
 * @returns {{ call: 'adjust' | 'setWalkSpeed' | 'bikeGear', arg: object | number }}
 */
export function plusMinusRequest(mode, dir) {
  const d = dir > 0 ? 1 : -1;
  if (mode === PM_MODES.RUN_WORKOUT) return { call: 'adjust', arg: { speed_delta_pct: d * PM_STEP_PCT } };
  if (mode === PM_MODES.RUN_WALK) return { call: 'setWalkSpeed', arg: { delta_pct: d * PM_STEP_PCT } };
  return { call: 'bikeGear', arg: d };
}

/**
 * Tastenzuordnung: `+`, `=`, `PageUp` = +1; `-`, `PageDown` = −1. Keine Pfeiltasten (Kreuzungswahl), keine Strg/Alt/Meta-Kombinationen,
 * keine automatische Tastenwiederholung (`event.repeat`: ein Druck = ein Schritt), nicht beim Tippen in Eingabefeldern.
 * @param {{ key?: string, repeat?: boolean, ctrlKey?: boolean, altKey?: boolean, metaKey?: boolean, target?: any }} e
 * @returns {-1 | 0 | 1}
 */
export function plusMinusKeyDelta(e) {
  if (!e || e.repeat || e.ctrlKey || e.altKey || e.metaKey || isTypingTarget(e.target)) return 0;
  return keyDirection(e.key);
}

/** Wie `plusMinusKeyDelta`, aber ohne Wiederholungs-Prüfung (zum Unterdrücken der Standardaktion, z. B. Bild↑ scrollt). */
export function keyDirection(key) {
  if (key === '+' || key === '=' || key === 'PageUp') return 1;
  if (key === '-' || key === 'PageDown') return -1;
  return 0;
}

export function isTypingTarget(el) {
  return Boolean(el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)));
}

export const PM_MIN_BTN = 64;       // kleinste Kantenlänge einer Fläche (Smartphone)
export const PM_MAX_BTN = 96;       // größte Kantenlänge (Desktop/Tablet)
export const PM_VALUE_H = 44;       // Höhe der Wertanzeige zwischen den Flächen (Spalte)
export const PM_GAP = 8;
const PM_ROW_VALUE_MIN = 64;        // schmalste Wertanzeige in der Reihe
const PM_ROW_VALUE_MAX = 150;
const PM_JUNC_RESERVE = 60;         // Platz, den die kompakte Kreuzungswahl über der Werkzeugleiste braucht

/**
 * Anordnung in der 3D-Ansicht. Alle Maße in px, Koordinaten relativ zum 3D-Feld; Rechtecke {left, top, right, bottom} oder null.
 * 1. Spalte am rechten Rand (+ oben, Wert, − unten), senkrecht mittig im freien Streifen zwischen den HUD-Kacheln rechts oben und
 *    der Werkzeugleiste (Desktop/Tablet). Die Minikarte rückt dann links neben die Spalte (CSS, Klasse pm-col).
 * 2. Reihe (− Wert +) in der Lücke zwischen den HUD-Kacheln links und rechts, unter dem Geist-Feld und über der Kreuzungswahl
 *    (Smartphone quer, wo für eine Spalte die Höhe fehlt).
 * Die Flächen sind nie kleiner als 64 px. Passt keine Anordnung ganz, gilt die Reihe (ohne Gewähr gegen Überdeckung).
 * @param {{ box: { w: number, h: number }, hudLeft?: object | null, hudRight?: object | null, tools?: object | null, ghost?: object | null }} g
 * @returns {{ layout: 'column' | 'row', size: number, top: number, left?: number, width?: number, valueW?: number, fits: boolean }}
 */
export function plusMinusPlace({ box, hudLeft = null, hudRight = null, tools = null, ghost = null }) {
  const topY = (hudRight ? Math.ceil(hudRight.bottom) : 0) + PM_GAP;
  const bottomY = (tools ? Math.floor(tools.top) : box.h - 48) - PM_GAP;
  const free = bottomY - topY;
  const size = Math.min(PM_MAX_BTN, Math.floor((free - PM_VALUE_H - 2 * PM_GAP) / 2));
  if (size >= PM_MIN_BTN) {
    const total = 2 * size + PM_VALUE_H + 2 * PM_GAP;
    const mid = Math.round(box.h / 2 - total / 2);
    return { layout: 'column', size, top: Math.min(Math.max(mid, topY), bottomY - total), fits: true };
  }
  const left0 = hudLeft ? Math.ceil(hudLeft.right) + PM_GAP : PM_GAP;
  const right0 = hudRight ? Math.floor(hudRight.left) - PM_GAP : box.w - PM_GAP;
  const width = Math.min(right0 - left0, 2 * PM_MIN_BTN + 2 * 6 + PM_ROW_VALUE_MAX);
  const top = ghost ? Math.ceil(ghost.bottom) + 6 : PM_GAP;
  const juncTop = (tools ? tools.top : box.h - 48) - PM_JUNC_RESERVE;
  const fits = width >= 2 * PM_MIN_BTN + 2 * 6 + PM_ROW_VALUE_MIN && top + PM_MIN_BTN <= juncTop;
  return { layout: 'row', size: PM_MIN_BTN, top, left: right0 - width, width, valueW: width - 2 * PM_MIN_BTN - 12, fits };
}
