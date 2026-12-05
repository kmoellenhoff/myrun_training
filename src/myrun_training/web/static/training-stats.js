// Reine Formatierungslogik für Live-Trainingswerte (Höhenmeter, Ø-Pace/Tempo, Ø-Leistung, Ø-HF).
// Ohne DOM-, Window-, Speicher- oder Netzabhängigkeiten; reine Anzeige ohne Steuerbefehle.

const DISPLAY_STATES = new Set([
  'running', 'paused', 'pausing', 'resuming', 'finishing', 'listen_only', 'connection_lost', 'finished', 'aborted',
]);

function finiteNum(value) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/**
 * Formatiert eine Pace in Sekunden pro Kilometer als „M:SS“ (z. B. 365 -> „6:05“).
 * @param {number | null | undefined} secondsPerKm
 * @returns {string | null}
 */
export function formatPaceSeconds(secondsPerKm) {
  const raw = finiteNum(secondsPerKm);
  if (raw == null || raw <= 0) return null;
  const total = Math.max(1, Math.round(raw));
  const min = Math.floor(total / 60);
  const sec = total % 60;
  return `${min}:${String(sec).padStart(2, '0')}`;
}

/**
 * Formatiert ein Tempo in km/h mit deutschem Komma (eine Nachkommastelle).
 * @param {number | null | undefined} kmh
 * @returns {string | null}
 */
export function formatSpeed(kmh) {
  const raw = finiteNum(kmh);
  if (raw == null || raw <= 0) return null;
  return raw.toFixed(1).replace('.', ',');
}

/**
 * Formatiert eine Leistung in Watt als ganze Zahl.
 * @param {number | null | undefined} watts
 * @returns {string | null}
 */
export function formatWatts(watts) {
  const raw = finiteNum(watts);
  if (raw == null || raw < 0) return null;
  return String(Math.round(raw));
}

/**
 * Formatiert eine Herzfrequenz in bpm als ganze positive Zahl (ohne HF-Gurt immer null, nie „0“).
 * @param {number | null | undefined} bpm
 * @returns {string | null}
 */
export function formatHr(bpm) {
  const raw = finiteNum(bpm);
  if (raw == null || raw <= 0) return null;
  const rounded = Math.round(raw);
  return rounded > 0 ? String(rounded) : null;
}

/**
 * Formatiert kumulierte Höhenmeter als ganze nicht-negative Meterzahl.
 * @param {number | null | undefined} ascentM
 * @returns {string | null}
 */
export function formatAscent(ascentM) {
  const raw = finiteNum(ascentM);
  if (raw == null || raw < 0) return null;
  return String(Math.round(raw));
}

/**
 * Bereitet Live-Statistiken aus einem Training-Snapshot für 3D-HUD (voll/kompakt) und Live-Kacheln auf.
 * @param {object | null | undefined} snapshot
 */
export function formatTrainingStats(snapshot) {
  const s = snapshot && typeof snapshot === 'object' ? snapshot : null;
  const isBike = Boolean(s && s.sport === 'bike');
  const state = typeof s?.state === 'string' ? s.state : 'idle';
  const showState = DISPLAY_STATES.has(state);
  const stats = s?.stats && typeof s.stats === 'object' ? s.stats : null;
  const total = stats?.total && typeof stats.total === 'object' ? stats.total : null;
  const current = stats?.current && typeof stats.current === 'object' ? stats.current : null;
  const windowMode = stats?.window === 'segment' ? 'segment' : 'km';
  const hudWin = windowMode === 'segment' ? 'Segment' : 'km';
  const liveWin = windowMode === 'segment' ? 'Segment' : 'Letzter km';

  const ascent = formatAscent(s?.ascent_m);
  const totalPace = isBike ? null : formatPaceSeconds(total?.avg_pace_s_per_km);
  const curPace = isBike ? null : formatPaceSeconds(current?.avg_pace_s_per_km);
  const totalSpeed = isBike ? formatSpeed(total?.avg_speed_kmh) : null;
  const curSpeed = isBike ? formatSpeed(current?.avg_speed_kmh) : null;
  const totalPower = isBike ? formatWatts(total?.avg_power_w) : null;
  const curPower = isBike ? formatWatts(current?.avg_power_w) : null;
  const totalHr = formatHr(total?.avg_hr_bpm);
  const curHr = formatHr(current?.avg_hr_bpm);

  const hasAnyMetric = Boolean(
    ascent != null || totalPace || totalSpeed || totalPower || totalHr,
  );
  const visible = showState && hasAnyMetric;

  const fullParts = [];
  const compactParts = [];

  if (visible) {
    if (ascent != null) {
      fullParts.push(`Hm ↑ ${ascent}`);
      compactParts.push(`↑ ${ascent} m`);
    }
    if (isBike) {
      if (totalSpeed) {
        fullParts.push(`Ø ${totalSpeed} km/h${curSpeed ? ` (${hudWin} ${curSpeed})` : ''}`);
        compactParts.push(`Ø ${totalSpeed}${totalPower ? '' : ' km/h'}`);
      }
      if (totalPower) {
        fullParts.push(`Ø ${totalPower} W${curPower ? ` (${hudWin} ${curPower})` : ''}`);
        compactParts.push(`Ø ${totalPower} W`);
      }
    } else if (totalPace) {
      fullParts.push(`Ø ${totalPace}${curPace ? ` (${hudWin} ${curPace})` : ''}`);
      compactParts.push(`Ø ${totalPace}`);
    }
    if (totalHr) {
      fullParts.push(`Ø HF ${totalHr}${curHr ? ` (${hudWin} ${curHr})` : ''}`);
      compactParts.push(`HF ${totalHr}`);
    }
  }

  return {
    visible,
    isBike,
    window: windowMode,
    hudFull: fullParts.join(' · '),
    hudCompact: compactParts.join(' · '),
    live: {
      ascent: {
        show: visible && ascent != null,
        label: 'Höhenmeter ↑ m',
        value: ascent ?? '–',
        sub: isBike ? 'simulierte Steigung' : 'bisher gesamt',
      },
      avgPrimary: isBike
        ? {
          show: visible && totalSpeed != null,
          label: 'Ø Tempo km/h',
          value: totalSpeed ?? '–',
          sub: curSpeed ? `${liveWin} ${curSpeed} km/h` : 'gesamt',
        }
        : {
          show: visible && totalPace != null,
          label: 'Ø Pace min/km',
          value: totalPace ?? '–',
          sub: curPace ? `${liveWin} ${curPace}` : 'gesamt',
        },
      avgPower: {
        show: visible && isBike && totalPower != null,
        label: 'Ø Leistung W',
        value: totalPower ?? '–',
        sub: curPower ? `${liveWin} ${curPower} W` : 'gesamt',
      },
      avgHr: {
        show: visible && totalHr != null,
        label: 'Ø HF bpm',
        value: totalHr ?? '–',
        sub: curHr ? `${liveWin} ${curHr} bpm` : 'gesamt',
      },
    },
  };
}
