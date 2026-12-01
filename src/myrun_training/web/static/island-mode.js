// H11b: Umschalter „Insel-Modus“ (Kulisse | Weg folgt Band | Gelände) mit Regler „Gelände-Steigung 0–100 %“ und
// Bestätigungsdialog. Genutzt von der Live-Seite und der Seite „Strecke 3D“. Die Steigung geht nur über den Server
// (Engine, SafetyGuard); bei ERG aus wird nichts am Band geändert.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, clear, num, store } from './util.js';

export const ISLAND_MODES = [['scenery', 'Kulisse'], ['follow', 'Weg folgt Band'], ['terrain', 'Gelände']];
const MODE_NOTE = {
  scenery: 'Feste Hügel; die Steigung kommt aus dem Workout.',
  follow: 'Die Weghöhe folgt der echten Bandsteigung (aus Workout bzw. von Hand).',
  terrain: 'Die Insel steuert die Steigung (bergab = 0 %), das Tempo bleibt aus dem Workout.',
};

export function strengthKey(user) { return `myrun.terrain_strength.${user}`; }
export function savedStrength(user) {
  const v = Number(store(strengthKey(user)));
  return Number.isFinite(v) && store(strengthKey(user)) != null && v >= 0 && v <= 100 ? v : 100;
}

export function createIslandSwitch() {
  const select = h('select', { id: 'island-mode', 'aria-label': 'Insel-Modus' },
    ISLAND_MODES.map(([value, text]) => h('option', { value }, text)));
  const range = h('input', { id: 'island-strength', type: 'range', min: '0', max: '100', step: '5', value: '100',
    'aria-label': 'Gelände-Steigung in Prozent' });
  const out = h('output', { class: 'num', for: 'island-strength' }, '100 %');
  const strengthRow = h('label', { for: 'island-strength' }, 'Gelände-Steigung 0–100 % ', range, ' ', out);
  const note = h('p', { class: 'muted' });
  const confirmBox = h('div', { class: 'card hidden', role: 'alertdialog', 'aria-label': 'Insel-Modus wechseln' });
  const modeLabel = h('label', { for: 'island-mode' }, 'Modus ');
  const el = h('section', { class: 'card island-mode hidden' }, h('h3', null, 'Insel-Modus'),
    modeLabel, select, strengthRow, note, confirmBox);
  let busy = false, pending = null, userId = '';

  async function send(mode, strength, confirm) {
    if (busy) return;
    busy = true;
    try {
      const snap = await api.islandMode(mode, { confirm, strength: mode === 'terrain' ? strength : null });
      pending = null;
      if (snap && snap.state) ctx.setSnap(snap);
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        pending = { mode, strength, preview: e.data.preview || {} };
      } else {
        pending = null;
        ctx.notify(e.message, 'error');
      }
    } finally { busy = false; paint(ctx.snap); }
  }
  const strength = () => Number(range.value);
  select.addEventListener('change', () => { if (!busy) send(select.value, strength(), false); });
  range.addEventListener('input', () => { out.textContent = `${range.value} %`; });
  range.addEventListener('change', () => {
    if (userId) store(strengthKey(userId), range.value);
    if (select.value === 'terrain' && ctx.snap && ctx.snap.island_mode === 'terrain') send('terrain', strength(), false);
  });

  function paint(s) {
    const mode = s && s.island_mode;
    const usable = mode && ['ready', 'running', 'paused'].includes(s.state);
    el.classList.toggle('hidden', !usable);
    if (!usable) { pending = null; return; }
    userId = (s.user && s.user.id) || userId;
    modeLabel.classList.toggle('hidden', !!s.course_walk);
    select.classList.toggle('hidden', !!s.course_walk);       // Strecke ablaufen: Steigung immer aus dem Gelände, nur die Stärke ist wählbar
    if (!pending) select.value = mode;
    if (mode === 'terrain' && document.activeElement !== range) {
      range.value = String(s.terrain_strength_pct ?? 100);
      out.textContent = `${range.value} %`;
    }
    strengthRow.classList.toggle('hidden', (pending ? pending.mode : select.value) !== 'terrain');
    select.disabled = busy; range.disabled = busy;
    const shown = pending ? pending.mode : select.value;
    clear(note).append(s.course_walk ? 'Die Insel steuert die Steigung (bergab = 0 %); das Tempo stellst du per App oder an der Konsole ein.' : (MODE_NOTE[shown] || ''));
    if (s.erg_enabled === false) note.append(' ERG aus – keine Steigungsbefehle.');
    else if (mode === 'terrain' && s.terrain_incline_pct != null) note.append(` Gelände jetzt ${num(s.terrain_incline_pct)} %.`);
    clear(confirmBox);
    confirmBox.classList.toggle('hidden', !pending);
    if (pending) {
      const p = pending;
      confirmBox.append(h('p', null, h('strong', null, `Steigung wird auf ${num(p.preview.incline_pct)} % gesetzt`),
        p.preview.current_pct != null ? ` (jetzt ${num(p.preview.current_pct)} %). Das Band fährt die neue Steigung an.` : '.'),
        h('div', { class: 'row' },
          h('button', { class: 'btn go', type: 'button', disabled: busy, onclick: () => send(p.mode, p.strength, true) }, 'Wechseln'),
          h('button', { class: 'btn', type: 'button', onclick: () => { pending = null; paint(ctx.snap); } }, 'Abbrechen')));
    }
  }
  return { el, update: paint };
}
