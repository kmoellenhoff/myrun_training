// Reine Darstellungs- und Steuerlogik für die Rad-Oberfläche (ohne DOM-, Window- oder Netzabhängigkeiten).
// Enthält keine Gerätebefehle und berechnet keine Sicherheitsgrenzen (diese erzwingt allein der Server).

export const BIKE_GEARS_DEFAULT = 24;
export const BIKE_POWER_STEP_SMALL = 5;
export const BIKE_POWER_STEP_LARGE = 10;
export const BIKE_POWER_MIN = 0;
export const BIKE_POWER_MAX = 2000;

/**
 * Prüft, ob ein Snapshot zu einem Radtraining gehört.
 * @param {object | null | undefined} snap
 * @returns {boolean}
 */
export function isBikeSnap(snap) {
  return Boolean(snap && snap.sport === 'bike');
}

/**
 * Formatiert eine Leistung in Watt (ganze Zahl, optional mit Einheit „W“).
 * @param {number | null | undefined} watts
 * @param {{ unit?: boolean }} [options]
 * @returns {string}
 */
export function formatPower(watts, { unit = true } = {}) {
  if (!Number.isFinite(watts) || watts < 0) return '–';
  const rounded = Math.round(watts) || 0;
  return unit ? `${rounded} W` : String(rounded);
}

/**
 * Formatiert eine Trittfrequenz in U/min (ganze Zahl, optional mit Einheit „U/min“).
 * @param {number | null | undefined} rpm
 * @param {{ unit?: boolean }} [options]
 * @returns {string}
 */
export function formatCadence(rpm, { unit = true } = {}) {
  if (!Number.isFinite(rpm) || rpm < 0) return '–';
  const rounded = Math.round(rpm) || 0;
  return unit ? `${rounded} U/min` : String(rounded);
}

/**
 * Formatiert die virtuelle Ganganzeige (z. B. „12/24“).
 * @param {number | null | undefined} gear
 * @param {number} [gears]
 * @returns {string}
 */
export function formatGear(gear, gears = BIKE_GEARS_DEFAULT) {
  if (!Number.isFinite(gear) || gear < 1) return '–';
  const total = Number.isFinite(gears) && gears >= 1 ? Math.round(gears) : BIKE_GEARS_DEFAULT;
  return `${Math.round(gear)}/${total}`;
}

/**
 * Formatiert eine Steigung mit deutschem Komma und Vorzeichen bei positiver Steigung.
 * @param {number | null | undefined} gradePct
 * @returns {string}
 */
export function formatGrade(gradePct) {
  if (!Number.isFinite(gradePct)) return '–';
  const rounded = Math.round(gradePct * 10) / 10;
  if (rounded === 0) return '0,0 %';
  const sign = rounded > 0 ? '+' : '';
  return `${sign}${rounded.toFixed(1).replace('.', ',')} %`;
}

/**
 * Bezeichnet den Betriebsmodus der Rolle für die Anzeige.
 * @param {string | null | undefined} mode
 * @returns {'Steigung' | 'ERG'}
 */
export function formatBikeMode(mode) {
  return mode === 'sim' ? 'Steigung' : 'ERG';
}

/**
 * Modus für die Zusammenfassung: bei freiem Fahren im Steigungsmodus „Steigung (nach Strecke)“.
 * @param {string | null | undefined} mode
 * @param {boolean} [free]
 * @returns {string}
 */
export function formatBikeModeSummary(mode, free = false) {
  return mode === 'sim' && free ? 'Steigung (nach Strecke)' : formatBikeMode(mode);
}

/**
 * Formatiert das Leistungsziel eines Workout-Schritts (konstant, Rampe oder „halten“), optional mit % FTP.
 * @param {{ power_w_start?: number | null, power_w_end?: number | null } | null | undefined} step
 * @param {number | null} [ftpW]
 * @returns {string}
 */
export function formatPowerTarget(step, ftpW = null) {
  const hasStart = Number.isFinite(step?.power_w_start) && step.power_w_start >= 0;
  const hasEnd = Number.isFinite(step?.power_w_end) && step.power_w_end >= 0;
  if (!hasStart && !hasEnd) return 'halten';

  const rawStart = hasStart ? step.power_w_start : step.power_w_end;
  const rawEnd = hasEnd ? step.power_w_end : step.power_w_start;
  const w0 = Math.round(rawStart) || 0;
  const w1 = Math.round(rawEnd) || 0;
  const hasFtp = Number.isFinite(ftpW) && ftpW > 0;

  if (w0 === w1) {
    if (!hasFtp) return `${w0} W`;
    const pct = Math.round((rawStart / ftpW) * 100) || 0;
    return `${w0} W (${pct} % FTP)`;
  }

  if (!hasFtp) return `${w0}→${w1} W`;
  const pct0 = Math.round((rawStart / ftpW) * 100) || 0;
  const pct1 = Math.round((rawEnd / ftpW) * 100) || 0;
  return `${w0}→${w1} W (${pct0}→${pct1} % FTP)`;
}

/**
 * Berechnet den nächsten Ziel-Wattwert für die +/−-Tasten (gerundet und auf [min, max] begrenzt).
 * @param {number | null | undefined} currentWatts
 * @param {number} delta
 * @param {{ min?: number, max?: number, fallback?: number }} [options]
 * @returns {number}
 */
export function stepTargetPower(
  currentWatts,
  delta,
  { min = BIKE_POWER_MIN, max = BIKE_POWER_MAX, fallback = 100 } = {},
) {
  const lo = Number.isFinite(min) ? min : BIKE_POWER_MIN;
  const hi = Number.isFinite(max) ? max : BIKE_POWER_MAX;
  const base = Number.isFinite(currentWatts) ? currentWatts : fallback;
  const step = Number.isFinite(delta) ? delta : 0;
  const next = Math.round(base + step);
  return Math.min(hi, Math.max(lo, next)) || 0;
}

/**
 * Übersetzt Tastendrücke für die virtuelle Gangschaltung in +1, −1 oder 0.
 * @param {string | null | undefined} key
 * @returns {-1 | 0 | 1}
 */
export function gearDeltaFromKey(key) {
  // Keine Pfeiltasten: ← ↑ → wählen an Kreuzungen die Richtung (3d/junctions.js); ↑ würde sonst zugleich schalten.
  if (key === '+' || key === '=' || key === 'PageUp') return 1;
  if (key === '-' || key === 'PageDown') return -1;
  return 0;
}

/**
 * Prüft, ob Ziel-Watt im freien Fahren (ERG-Modus) direkt verstellt werden darf.
 * @param {object | null | undefined} snap
 * @returns {boolean}
 */
export function canAdjustFreeTargetPower(snap) {
  return (
    isBikeSnap(snap) &&
    snap.erg_enabled !== false &&
    effectiveBikeMode(snap) !== 'sim' &&
    Boolean(snap.course_walk)
  );
}

export const FREE_SECTION_HINT = 'Freier Abschnitt – Widerstand nach Strecke';
export const BIKE_INTENSITY_MAX_STEPS = 10;
export const BIKE_INTENSITY_STEP_PCT = 5;

/**
 * Wirksamer Modus der Rolle: im FreeRide-Abschnitt eines ERG-Workouts „sim“, sonst der gewählte Modus.
 * @param {object | null | undefined} snap
 * @returns {'erg' | 'sim'}
 */
export function effectiveBikeMode(snap) {
  const b = snap?.bike;
  const eff = b?.effective_mode;
  if (eff === 'sim' || eff === 'erg') return eff;
  return b?.mode === 'sim' ? 'sim' : 'erg';
}

/**
 * Läuft gerade ein freier Abschnitt (Steigung nach Strecke, obwohl ERG gewählt ist)?
 * @param {object | null | undefined} snap
 * @returns {boolean}
 */
export function isFreeSection(snap) {
  return isBikeSnap(snap) && snap.bike?.free_section === true;
}

/**
 * Prüft, ob die virtuelle Gangschaltung aktiv ist (Radtraining im wirksamen Steigungsmodus mit aktivem ERG).
 * @param {object | null | undefined} snap
 * @returns {boolean}
 */
export function canUseBikeGear(snap) {
  return (
    isBikeSnap(snap) &&
    snap.erg_enabled !== false &&
    effectiveBikeMode(snap) === 'sim'
  );
}

/**
 * Schalten ändert die Intensität (±5 %): wirksames ERG in einem Workout (nicht beim freien Fahren;
 * dort ändern die Tasten die Zielleistung wie die ±W-Knöpfe).
 * @param {object | null | undefined} snap
 * @returns {boolean}
 */
export function canUseIntensity(snap) {
  return (
    isBikeSnap(snap) &&
    snap.erg_enabled !== false &&
    !snap.course_walk &&
    effectiveBikeMode(snap) === 'erg'
  );
}

/**
 * Darf Schalten (Gang oder Intensität oder ±5 % Zielleistung) ausgelöst werden?
 * @param {object | null | undefined} snap
 * @returns {boolean}
 */
export function canShift(snap) {
  return canUseBikeGear(snap) || canUseIntensity(snap) || canAdjustFreeTargetPower(snap);
}

/**
 * Formatiert den Intensitäts-Offset, z. B. „+10 %“, „−5 %“, „±0 %“.
 * @param {number | null | undefined} pct
 * @returns {string}
 */
export function formatOffsetPct(pct) {
  if (!Number.isFinite(pct)) return '±0 %';
  const r = Math.round(pct);
  if (r === 0) return '±0 %';
  return `${r > 0 ? '+' : '−'}${Math.abs(r)} %`;
}

/**
 * Anzeige der Intensität, z. B. „Intensität +10 %“.
 * @param {number | null | undefined} pct
 * @returns {string}
 */
export function formatIntensity(pct) {
  return `Intensität ${formatOffsetPct(pct)}`;
}

/**
 * Sollleistung für HUD/Live, bei Offset ≠ 0 mit Zusatz „(+10 %)“.
 * @param {number | null | undefined} watts
 * @param {number | null | undefined} offsetPct
 * @returns {string}
 */
export function formatTargetWithOffset(watts, offsetPct) {
  const base = `Soll ${formatPower(watts)}`;
  return Number.isFinite(offsetPct) && Math.round(offsetPct) !== 0 ? `${base} (${formatOffsetPct(offsetPct)})` : base;
}

/**
 * Vollständige deutsche Bezeichnung einer Sportart.
 * @param {string | null | undefined} sport
 * @returns {'Radfahren' | 'Laufen'}
 */
export function sportLabel(sport) {
  return sport === 'bike' ? 'Radfahren' : 'Laufen';
}

/**
 * Kurze deutsche Bezeichnung einer Sportart (für Filter und Badges).
 * @param {string | null | undefined} sport
 * @returns {'Rad' | 'Laufen'}
 */
export function sportShort(sport) {
  return sport === 'bike' ? 'Rad' : 'Laufen';
}

/**
 * Prüft, ob ein Rad-Workout eine FTP-Angabe im Profil benötigt (Listen- oder Voll-Objekt).
 * @param {object | null | undefined} workout
 * @returns {boolean}
 */
export function workoutNeedsFtp(workout) {
  if (!workout || typeof workout !== 'object' || workout.sport !== 'bike') return false;
  if (typeof workout.error === 'string' && workout.error.toUpperCase().includes('FTP')) return true;
  if (!Array.isArray(workout.blocks)) return false;
  for (const block of workout.blocks) {
    if (!block || typeof block !== 'object') continue;
    if (block.speed_mode === 'power_pct') return true;
    if (Array.isArray(block.segments) && block.segments.some((seg) => seg?.speed_mode === 'power_pct')) {
      return true;
    }
  }
  return false;
}

/**
 * Berechnet Mittel- und Höchstwerte einer Radfahrt aus geparsten CSV-Zeilen.
 * @param {Array<{ power_w?: number | null, cadence_rpm?: number | null, speed_kmh?: number | null, speed_meas_kmh?: number | null }> | null | undefined} samples
 * @returns {{ avg_power_w: number | null, max_power_w: number | null, avg_cadence_rpm: number | null, avg_speed_kmh: number | null }}
 */
export function computeBikeSampleStats(samples) {
  const empty = {
    avg_power_w: null,
    max_power_w: null,
    avg_cadence_rpm: null,
    avg_speed_kmh: null,
  };
  if (!Array.isArray(samples) || samples.length === 0) return empty;

  let powerSum = 0;
  let powerCount = 0;
  let maxPower = null;
  let cadSum = 0;
  let cadCount = 0;
  let speedSum = 0;
  let speedCount = 0;

  for (const row of samples) {
    if (!row || typeof row !== 'object') continue;
    const p = row.power_w;
    if (Number.isFinite(p) && p >= 0) {
      powerSum += p;
      powerCount += 1;
      maxPower = maxPower == null ? p : Math.max(maxPower, p);
    }
    const c = row.cadence_rpm;
    if (Number.isFinite(c) && c >= 0) {
      cadSum += c;
      cadCount += 1;
    }
    const sp = row.speed_kmh !== undefined ? row.speed_kmh : row.speed_meas_kmh;
    if (Number.isFinite(sp) && sp >= 0) {
      speedSum += sp;
      speedCount += 1;
    }
  }

  return {
    avg_power_w: powerCount > 0 ? powerSum / powerCount : null,
    max_power_w: maxPower,
    avg_cadence_rpm: cadCount > 0 ? cadSum / cadCount : null,
    avg_speed_kmh: speedCount > 0 ? speedSum / speedCount : null,
  };
}

/**
 * Erzeugt Profilpunkte `[t0, t1, w0, w1]` und `max_power_w` aus aufgelösten Rad-Schritten.
 * @param {Array<{ duration_s?: number | null, est_duration_s?: number | null, power_w_start?: number | null, power_w_end?: number | null }> | null | undefined} steps
 * @returns {{ points: Array<[number, number, number | null, number | null]>, max_power_w: number | null }}
 */
export function bikeProfilePoints(steps) {
  const points = [];
  let maxPower = null;
  if (!Array.isArray(steps) || steps.length === 0) {
    return { points, max_power_w: null };
  }

  let t = 0;
  let last = null;
  for (const step of steps) {
    if (!step || typeof step !== 'object') continue;
    const rawDur = Number.isFinite(step.duration_s) ? step.duration_s : step.est_duration_s;
    if (!Number.isFinite(rawDur) || rawDur <= 0) continue;

    const w0 = Number.isFinite(step.power_w_start) && step.power_w_start >= 0 ? step.power_w_start : last;
    const w1 = Number.isFinite(step.power_w_end) && step.power_w_end >= 0 ? step.power_w_end : w0;

    points.push([t, t + rawDur, w0, w1]);
    t += rawDur;
    last = w1;

    if (w0 != null) maxPower = maxPower == null ? w0 : Math.max(maxPower, w0);
    if (w1 != null) maxPower = maxPower == null ? w1 : Math.max(maxPower, w1);
  }

  return { points, max_power_w: maxPower };
}

/**
 * Extrahiert Watt-Profilpunkte `[t0, t1, w0, w1]` defensiv aus `snap.profile`
 * (unterstützt 8-elementige Einträge mit Watt am Ende, 4-elementige Einträge sowie Objekte).
 * Gibt ein leeres Array zurück, wenn keine Wattwerte enthalten sind.
 * @param {Array<unknown> | null | undefined} profile
 * @returns {Array<[number, number, number | null, number | null]>}
 */
export function bikeProfileFromSnapshot(profile) {
  if (!Array.isArray(profile) || profile.length === 0) return [];
  const points = [];
  let hasPower = false;
  let last = null;

  for (const entry of profile) {
    let t0 = null;
    let t1 = null;
    let rawW0 = null;
    let rawW1 = null;

    if (Array.isArray(entry)) {
      if (entry.length >= 8) {
        [t0, t1, , , , , rawW0, rawW1] = entry;
      } else if (entry.length === 4) {
        [t0, t1, rawW0, rawW1] = entry;
      } else {
        continue;
      }
    } else if (entry && typeof entry === 'object') {
      t0 = entry.t_start ?? entry.t0;
      t1 = entry.t_end ?? entry.t1;
      rawW0 = entry.power_w_start;
      rawW1 = entry.power_w_end;
    } else {
      continue;
    }

    if (!Number.isFinite(t0) || !Number.isFinite(t1) || t1 <= t0) continue;
    const valid0 = Number.isFinite(rawW0) && rawW0 >= 0;
    const valid1 = Number.isFinite(rawW1) && rawW1 >= 0;
    if (valid0 || valid1) hasPower = true;

    const w0 = valid0 ? rawW0 : last;
    const w1 = valid1 ? rawW1 : w0;
    points.push([t0, t1, w0, w1]);
    last = w1;
  }

  return hasPower ? points : [];
}

/**
 * Liefert den von der Rolle gemeldeten Leistungsbereich (Maximum) aus `snap.bike.max_power_w`, sofern bekannt (sonst null).
 * @param {object | null | undefined} snap
 * @returns {number | null}
 */
export function effectiveBikeMaxPower(snap) {
  if (!isBikeSnap(snap)) return null;
  const maxP = snap.bike?.max_power_w;
  return Number.isFinite(maxP) && maxP >= 0 ? maxP : null;
}

function formatBoundPct(v) {
  const rounded = Math.round(v * 10) / 10;
  const normalized = Object.is(rounded, -0) || rounded === 0 ? 0 : rounded;
  return Number.isInteger(normalized) ? String(normalized) : normalized.toFixed(1).replace('.', ',');
}

function extractBikeGradeBounds(bike) {
  if (!bike || typeof bike !== 'object') return null;
  if (Number.isFinite(bike.min_grade_pct) && Number.isFinite(bike.max_grade_pct)) {
    return [bike.min_grade_pct, bike.max_grade_pct];
  }
  if (Number.isFinite(bike.min_incline_pct) && Number.isFinite(bike.max_incline_pct)) {
    return [bike.min_incline_pct, bike.max_incline_pct];
  }
  if (Number.isFinite(bike.inclination_range?.minimum) && Number.isFinite(bike.inclination_range?.maximum)) {
    return [bike.inclination_range.minimum, bike.inclination_range.maximum];
  }
  if (Number.isFinite(bike.grade_range?.minimum) && Number.isFinite(bike.grade_range?.maximum)) {
    return [bike.grade_range.minimum, bike.grade_range.maximum];
  }
  return null;
}

/**
 * Formatiert die Rollen-Grenzen für die Kopfzeile ausschließlich aus `snap.bike` (nie aus Laufband-`limits`).
 * @param {object | null | undefined} snap
 * @returns {{ maxPowerText: string | null, gradeText: string | null, text: string | null }}
 */
export function bikeHeaderLimits(snap) {
  if (!isBikeSnap(snap) || !snap.bike || typeof snap.bike !== 'object') {
    return { maxPowerText: null, gradeText: null, text: null };
  }
  const b = snap.bike;
  const maxPowerText = Number.isFinite(b.max_power_w) && b.max_power_w > 0
    ? `bis ${Math.round(b.max_power_w)} W`
    : null;
  const bounds = extractBikeGradeBounds(b);
  const gradeText = bounds && bounds[0] <= bounds[1]
    ? `Steigung ${formatBoundPct(bounds[0])} bis ${formatBoundPct(bounds[1])} %`
    : null;
  const parts = [maxPowerText, gradeText].filter(Boolean);
  const text = parts.length ? `Rolle: ${parts.join(' · ')}` : null;
  return { maxPowerText, gradeText, text };
}

/**
 * Liefert den kombinierten Kopfzeilentext für das Radtraining oder null, wenn keine Rollen-Grenzen bekannt sind.
 * @param {object | null | undefined} snap
 * @returns {string | null}
 */
export function formatBikeHeaderLimits(snap) {
  return bikeHeaderLimits(snap).text;
}

/**
 * Prüft, ob im Radtraining das kompakte Smartphone-Querformat-Layout für die 3D-Leiste aktiv ist.
 * @param {{ sport?: string | null, width?: number, height?: number }} [view]
 * @returns {boolean}
 */
export function isCompactBikeToolbar({ sport = null, width = 0, height = 0 } = {}) {
  if (sport !== 'bike') return false;
  return Number.isFinite(width) && Number.isFinite(height) && width > height && height > 0 && height <= 500;
}

