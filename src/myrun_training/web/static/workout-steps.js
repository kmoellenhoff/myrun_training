// Reine Formatierungslogik für Workout-Restdauer und kommende Schritte (ohne DOM-/Netzwerkabhängigkeiten).
import { dur, km, num, pace } from './util.js';

// Gesamt-Restdauer eines Workouts als kompakte deutsche Anzeige („noch 32:10“, „noch 4,3 km“, „noch ca. 32:10“).
export function formatWorkoutRemaining(rem) {
  if (!rem || typeof rem !== 'object') return '';
  const prefix = rem.approx ? 'noch ca. ' : 'noch ';
  if (rem.basis === 'distance' && Number.isFinite(rem.m)) {
    const m = Math.max(0, rem.m);
    return m >= 1000 ? `${prefix}${km(m, 1)} km` : `${prefix}${num(m, 0)} m`;
  }
  if ((rem.basis === 'time' || rem.basis === 'mixed') && Number.isFinite(rem.s)) {
    return `${prefix}${dur(Math.max(0, rem.s))}`;
  }
  return '';
}

// Schrittname mit optionalem Wiederholungszusatz („An (2/5)“).
export function formatStepLabel(step) {
  const raw = typeof step?.label === 'string' ? step.label.trim() : '';
  const base = raw || (Number.isFinite(step?.index) ? `Schritt ${step.index}` : 'Intervall');
  const path = step?.repeat_path;
  if (Array.isArray(path) && path.length > 1 && path.every((r) =>
    Number.isInteger(r?.index) && Number.isInteger(r?.count) && r.count > 0)) {
    const innerSuffix = ` (${path[path.length - 1].index}/${path[path.length - 1].count})`;
    const label = base.endsWith(innerSuffix) ? base.slice(0, -innerSuffix.length) : base;
    return `${label} (${path.map((r) => `${r.index}/${r.count}`).join(' · ')})`;
  }
  if (
    Number.isInteger(step?.repeat_index) &&
    Number.isInteger(step?.repeat_count) &&
    step.repeat_count > 1
  ) {
    const suffix = ` (${step.repeat_index}/${step.repeat_count})`;
    return base.endsWith(suffix) ? base : `${base}${suffix}`;
  }
  return base;
}

// Schrittumfang als Zeit („03:00“) oder Distanz („400 m“).
export function formatStepAmount(seconds, metres) {
  if (Number.isFinite(seconds)) return dur(Math.max(0, seconds));
  if (Number.isFinite(metres)) return `${num(Math.max(0, metres), 0)} m`;
  return '';
}

// Plantempo inkl. Pace-Angabe, Rampe oder „halten“.
export function formatStepSpeed(step) {
  if (!step) return '';
  if (!Number.isFinite(step.speed_start_kmh)) return 'halten';
  if (
    Number.isFinite(step.speed_end_kmh) &&
    Math.abs(step.speed_end_kmh - step.speed_start_kmh) >= 0.05
  ) {
    return `${num(step.speed_start_kmh)}–${num(step.speed_end_kmh)} km/h (${pace(step.speed_start_kmh)}–${pace(step.speed_end_kmh)})`;
  }
  return `${num(step.speed_start_kmh)} km/h (${pace(step.speed_start_kmh)})`;
}

// Plansteigung (konstant oder Rampe) in Prozent.
export function formatStepIncline(step) {
  if (!step || !Number.isFinite(step.incline_start_pct)) return '';
  if (
    Number.isFinite(step.incline_end_pct) &&
    Math.abs(step.incline_end_pct - step.incline_start_pct) >= 0.05
  ) {
    return `${num(step.incline_start_pct)}–${num(step.incline_end_pct)} %`;
  }
  return `${num(step.incline_start_pct)} %`;
}

// Planleistung (konstant oder Rampe) in Watt für Rad-Schritte.
export function formatStepPower(step) {
  if (!step) return '';
  const hasStart = Number.isFinite(step.power_w_start) && step.power_w_start >= 0;
  const hasEnd = Number.isFinite(step.power_w_end) && step.power_w_end >= 0;
  if (!hasStart && !hasEnd) return '';
  const w0 = Math.round(hasStart ? step.power_w_start : step.power_w_end) || 0;
  const w1 = Math.round(hasEnd ? step.power_w_end : step.power_w_start) || 0;
  return w0 === w1 ? `${w0} W` : `${w0}→${w1} W`;
}

// Aufbereitete Darstellung eines kommenden Schritts als Einzelfelder und kompakte Zeile.
export function formatUpcomingStep(step, { bike = false } = {}) {
  if (!step) return null;
  const label = formatStepLabel(step);
  const amount = formatStepAmount(step.duration_s, step.distance_m);
  const hasPower = Number.isFinite(step.power_w_start) || Number.isFinite(step.power_w_end);
  const power = hasPower ? formatStepPower(step) : '';
  const speed = power || formatStepSpeed(step);
  const incline = (power || bike) ? '' : formatStepIncline(step);
  const meta = [amount, speed, incline].filter(Boolean).join(' · ');
  const line = [label, meta].filter(Boolean).join(' · ');
  return { label, amount, speed, incline, meta, line };
}

// Kommende Schritte aus einem Snapshot auswählen (ohne „Strecke ablaufen“, mit Fallback auf next_step).
export function selectUpcomingSteps(snapshot, maxCount = 3) {
  if (!snapshot || snapshot.course_walk) return [];
  const limit = Number.isFinite(maxCount) ? Math.max(0, maxCount) : 0;
  if (Array.isArray(snapshot.upcoming_steps)) {
    return snapshot.upcoming_steps.slice(0, limit);
  }
  if (snapshot.next_step && limit > 0) {
    return [snapshot.next_step];
  }
  return [];
}
