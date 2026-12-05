// Vorschläge im Workout-JSON-Format; jeder Aufruf erzeugt unabhängige Objekte.
const run = (label, duration_s, pace_pct_start, incline_pct_start = 0) => ({
  type: 'segment', label, duration_s, speed_mode: 'pace_pct', pace_pct_start, incline_pct_start,
});
const bike = (label, duration_s, power_pct_start) => ({
  type: 'segment', label, duration_s, speed_mode: 'power_pct', power_pct_start,
});
const repeat = (count, ...segments) => ({ type: 'repeat', count, segments });

const PRESETS = {
  run: [
    ['Einlaufen 10 min', () => [run('Einlaufen', 600, 75)]],
    ['Auslaufen 10 min', () => [run('Auslaufen', 600, 70)]],
    ['Intervalle 5 × (3 min schnell / 2 min locker)', () => [repeat(5, run('Schnell', 180, 105), run('Locker', 120, 70))]],
    ['Pyramide 1-2-3-2-1 min', () => [1, 2, 3, 2, 1].flatMap((minutes, i) => i < 4
      ? [run(`Schnell ${minutes} min`, minutes * 60, 105), run('Locker', 60, 70)]
      : [run(`Schnell ${minutes} min`, minutes * 60, 105)])],
    ['Steigerungsläufe 4 × 20 s', () => [repeat(4, { ...run('Steigerung', 20, 75), pace_pct_end: 110 }, run('Locker', 60, 70))]],
    ['Bergintervalle 6 × 2 min mit Steigung', () => [repeat(6, run('Berg', 120, 90, 5), run('Locker', 120, 70))]],
  ],
  bike: [
    ['Einfahren 10 min', () => [bike('Einfahren', 600, 55)]],
    ['Ausfahren 10 min', () => [bike('Ausfahren', 600, 50)]],
    ['Sweet Spot 3 × 10 min', () => [repeat(3, bike('Sweet Spot', 600, 90), bike('Locker', 300, 55))]],
    ['VO2max 5 × 3 min', () => [repeat(5, bike('VO2max', 180, 115), bike('Locker', 180, 55))]],
    ['Over-Unders', () => [repeat(4, bike('Under', 120, 90), bike('Over', 60, 105))]],
    ['Kadenz-Drills', () => [repeat(4, bike('Hohe Kadenz', 60, 65), bike('Locker', 60, 55))]],
  ],
};

export function presetNames(sport) {
  return (PRESETS[sport] || []).map(([name]) => name);
}
export function createPreset(sport, index) {
  const entry = PRESETS[sport]?.[index];
  if (!entry) throw new Error('Unbekannter Baustein');
  return entry[1]();
}
export function duplicateBlock(list, index) {
  if (index < 0 || index >= list.length) return false;
  list.splice(index + 1, 0, structuredClone(list[index]));
  return true;
}
