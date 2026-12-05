// Pace-Eingabe im Editor: ganze Sekunden, min:ss und derselbe Tempobereich wie km/h.
export function parsePace(value) {
  const text = String(value ?? '').trim();
  if (!text) return null;
  const match = /^(\d+):([0-5]\d)$/.exec(text);
  if (!match) return NaN;
  const seconds = Number(match[1]) * 60 + Number(match[2]);
  return Number.isSafeInteger(seconds) && seconds >= 144 && seconds <= 4500 ? seconds : NaN;
}
export function formatPace(seconds) {
  if (!Number.isInteger(seconds) || seconds < 0) return '';
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}
