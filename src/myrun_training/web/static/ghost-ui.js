import { sportWords } from './sport-words.js';
// H12: Oberfläche für den Geister-Tempomacher (Auswahl beim Laden, Abstandstext, Historie). Reine Anzeige:
// der Geist sendet nie etwas ans Laufband; geladen wird er über POST /api/training/load (Feld `ghost`).
import { api } from './api.js';
import { h, num, store } from './util.js';

export const GHOST_PACE_MIN_S = 150, GHOST_PACE_MAX_S = 900;     // 2:30 bis 15:00 min/km (wie der Server)
export const GHOST_MODES = [['off', 'Aus'], ['best', 'Bester Lauf'], ['last', 'Letzter Lauf'], ['pace', 'Feste Pace']];
const DEFAULT_PACE = '6:00';

// "6:00" oder "6:05" → Sekunden je km; ungültig oder außerhalb 2:30–15:00 → null
export function parsePaceInput(text) {
  const m = /^\s*(\d{1,2}):([0-5]\d)\s*$/.exec(String(text || ''));
  if (!m) return null;
  const s = Number(m[1]) * 60 + Number(m[2]);
  return s >= GHOST_PACE_MIN_S && s <= GHOST_PACE_MAX_S ? s : null;
}
export const formatPace = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

// Abstand zum Geist als Text und Vorzeichen: gap_m > 0 heißt „du bist vorn“. { text, short, ahead, even }
export function ghostGap(g) {
  if (!g || !Number.isFinite(g.gap_m)) return null;
  const m = Math.round(Math.abs(g.gap_m)), even = m < 1;
  const sec = Number.isFinite(g.gap_s) ? Math.round(Math.abs(g.gap_s)) : null;
  const ahead = g.gap_m >= 0;
  const tail = sec != null && !even ? ` · ${sec} s` : '';
  const text = even ? 'Geist: gleichauf' : `Geist: ${m} m ${ahead ? 'hinter dir' : 'vor dir'}${tail}`;
  const short = even ? 'gleichauf' : `${m} m ${ahead ? 'vorn' : 'zurück'}${tail}`;
  return { text: g.finished ? `${text} (Geist im Ziel)` : text, short, ahead, even };
}

// Historie: „Geist: 120 m voraus“ aus summary.ghost
export function ghostSummaryText(g) {
  if (!g || !Number.isFinite(g.final_gap_m)) return null;
  const m = Math.round(Math.abs(g.final_gap_m));
  const sec = Number.isFinite(g.final_gap_s) ? ` (${Math.round(Math.abs(g.final_gap_s))} s)` : '';
  const what = m < 1 ? 'gleichauf' : g.final_gap_m > 0 ? `${m} m voraus${sec}` : `${m} m zurück${sec}`;
  return `Geist (${g.label || g.mode}): ${what}`;
}

const dateDe = (iso) => (iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : '');
const paceOf = (c) => (c.pace_s_per_km ? `${formatPace(c.pace_s_per_km)} min/km` : '');

// Auswahl „Geister-Läufer“; je Nutzer gemerkt (myrun.ghost.<user>). getCourse() liefert die gewählte 3D-Strecke (oder null),
// getWorkout() die Workout-ID. Feste Pace geht auch ohne 3D-Strecke.
export function createGhostChooser(getUser, getCourse, getWorkout, opts = {}) {
  const ID = opts.idPrefix || 'ghost', STORE = opts.storagePrefix || 'myrun.ghost';
  const select = h('select', { id: `${ID}-mode` }, GHOST_MODES.map(([v, t]) => h('option', { value: v }, t)));
  const paceInput = h('input', { id: `${ID}-pace`, type: 'text', inputmode: 'numeric', placeholder: 'mm:ss', value: DEFAULT_PACE,
    size: '6', class: 'num', 'aria-label': 'Pace des Geists in Minuten pro Kilometer' });
  const paceRow = h('label', { for: `${ID}-pace` }, 'Pace (min/km) ', paceInput);
  const variantSelect = h('select', { id: `${ID}-variant`, 'aria-label': 'Aufzeichnung mit Gegenrichtung' });
  const variantRow = h('label', { for: `${ID}-variant` }, 'Aufzeichnung mit Gegenrichtung ', variantSelect);
  variantRow.hidden = true;
  const info = h('p', { class: 'muted', role: 'status' });
  const ghostLabel = h('label', { for: `${ID}-mode` });
  const note = h('p', { class: 'muted' });
  const box = h('div', { class: 'card ghost-choice' }, ghostLabel, select, paceRow, variantRow, info, note);
  let seq = 0;
  const sportOf = () => (opts.getSport ? opts.getSport() : 'run') || 'run';
  const key = (user) => `${STORE}${sportOf() === 'bike' ? '.bike' : ''}.${user}`;

  function save() {
    store(key(getUser()), JSON.stringify({ mode: select.value, pace: paceInput.value }));
  }
  function restore() {
    let saved = null;
    try { saved = JSON.parse(store(key(getUser())) || 'null'); } catch (e) { saved = null; }
    select.value = GHOST_MODES.some(([v]) => v === saved?.mode) ? saved.mode : 'off';
    paceInput.value = parsePaceInput(saved?.pace) ? saved.pace : DEFAULT_PACE;
    sync();
  }
  async function refreshInfo() {
    const mode = select.value, mine = ++seq, words = sportWords(sportOf());
    ghostLabel.textContent = words.ghost;
    note.textContent = sportOf() === 'bike' ? 'Der Geist fährt nur als Anzeige mit; die Rolle steuert er nie.' : 'Der Geist läuft nur als Anzeige mit (3D-Ansicht und Live-Seite); das Laufband steuert er nie.';
    select.querySelector('[value=best]').textContent = words.best;
    select.querySelector('[value=last]').textContent = words.last;
    paceRow.hidden = mode !== 'pace';
    for (const o of select.options) o.hidden = sportOf() === 'bike' && o.value === 'pace';
    if (sportOf() === 'bike' && mode === 'pace') { select.value = 'off'; return refreshInfo(); }
    variantRow.hidden = true;
    info.textContent = '';
    if (mode === 'pace') {
      info.textContent = parsePaceInput(paceInput.value) ? '' : 'Pace als mm:ss von 2:30 bis 15:00 eingeben.';
    } else if (mode === 'best' || mode === 'last') {
      const workoutId = getWorkout();
      if (!workoutId) return;
      const course = getCourse();
      if (!course) { info.textContent = sportOf() === 'bike' ? 'Ohne 3D-Strecke gibt es keine Vergleichsfahrt – bitte eine 3D-Strecke wählen.' : 'Ohne 3D-Strecke gibt es keinen Vergleichslauf – bitte eine 3D-Strecke oder „Feste Pace“ wählen.'; return; }
      const params = { kind: course.kind, workout_id: workoutId };
      if (sportOf() === 'bike') params.sport = 'bike';
      if (course.island) params.island = course.island;
      if (course.archipelago) params.id = `${['vulkaninsel', 'lagunen_atoll', 'nebelinsel'].includes(course.island) ? course.island : 'klaus_island'}${course.kind === 'island_follow' ? '_follow' : ''}_archipel`;      // H16a
      if (course.route_id) params.route_id = course.route_id;
      if (course.loop_km != null) params.loop_km = String(course.loop_km);
      if (course.kind === 'loop_adapted') params.id = `loop_${workoutId}`;
      try {
        const res = await api.ghostCandidates(getUser(), params);
        if (mine !== seq) return;
        const selected = variantSelect.value;
        const variants = Array.isArray(res.variants) ? res.variants : [];
        variantSelect.replaceChildren(h('option', { value: '' }, 'Automatische Auswahl'), ...variants.map((v) =>
          h('option', { value: v.run_id }, `${dateDe(v.start)} · ${num(v.distance_m / 1000, 2)} km · ${paceOf(v)}`)));
        if (variants.some((v) => v.run_id === selected)) variantSelect.value = selected;
        variantRow.hidden = variants.length === 0;
        const c = mode === 'best' ? res.best : res.last;
        info.textContent = c ? `${mode === 'best' ? words.best : words.last} auf dieser Strecke: ${dateDe(c.start)}, ${num(c.distance_m / 1000, 2)} km, ${paceOf(c)}`
          : sportOf() === 'bike' ? 'Noch keine frühere Fahrt auf dieser Strecke – das Training läuft ohne Geist.' : 'Noch kein früherer Lauf auf dieser Strecke – das Training läuft ohne Geist.';
        if (variantSelect.value) info.textContent = `Vergleich mit der gewählten Aufzeichnung, solange die ${sportOf() === 'bike' ? 'gefahrene' : 'gelaufene'} Strecke übereinstimmt.`;
      } catch (e) { if (mine === seq) info.textContent = ''; }
    }
  }
  function sync() { refreshInfo(); }
  select.addEventListener('change', () => { save(); sync(); });
  paceInput.addEventListener('input', () => { save(); sync(); });
  variantSelect.addEventListener('change', sync);
  sync();
  return {
    box, restore, refresh: sync,
    snapshot() {
      const pace = parsePaceInput(paceInput.value);
      return { mode: select.value, pace: pace === null ? DEFAULT_PACE : formatPace(pace), variant: variantSelect.value };
    },
    applySnapshot(value) {
      if (!value || typeof value !== 'object') return;
      select.value = GHOST_MODES.some(([v]) => v === value.mode) ? value.mode : 'off';
      paceInput.value = parsePaceInput(value.pace) ? value.pace : DEFAULT_PACE;
      // The variant list arrives asynchronously; retain its ID until refreshed.
      if (typeof value.variant === 'string' && value.variant) variantSelect.append(h('option', { value: value.variant }, value.variant));
      variantSelect.value = typeof value.variant === 'string' ? value.variant : '';
      sync();
    },
    // Wert für POST /api/training/load oder null (aus bzw. ungültige Pace)
    value() {
      if (select.value === 'off') return null;
      if (select.value === 'pace') { const s = parsePaceInput(paceInput.value); return s ? { mode: 'pace', pace_s_per_km: s } : null; }
      return { mode: select.value, ...(!variantRow.hidden && variantSelect.value ? { run_id: variantSelect.value } : {}) };
    },
  };
}
