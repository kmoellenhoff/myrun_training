// Bedienung für das Radtraining (3D-Leiste und Live-Seite): Umschalter ERG ↔ Steigung und Hinweis auf freie Abschnitte.
// Gang, Intensität und Zielleistung stellt das gemeinsame große +/− (plus-minus-ui.js) ein. Nur Aufrufe der Server-API;
// die Rolle steuert allein der Server (Gerätebereich dort).
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, clear } from './util.js';
import { isBikeSnap, formatBikeMode, isFreeSection, FREE_SECTION_HINT } from './bike-ui-model.js';

export function createBikeControls({ compact = false, onInteract = null } = {}) {
  let snap = ctx.snap;
  let busy = false;
  let disposed = false;

  const root = h('div', { class: 'bike-ctrl' + (compact ? ' compact' : ''), role: 'group', 'aria-label': 'Rad-Bedienung' });
  root.hidden = true;

  async function run(fn) {
    if (busy || disposed) return;
    busy = true;
    onInteract?.();
    paint();
    try {
      const next = await fn();
      if (next && next.state) ctx.setSnap(next);
    } catch (e) {
      ctx.notify(e.message, 'error');
    } finally {
      busy = false;
      if (!disposed) paint();
    }
  }

  const setMode = (mode) => run(() => api.bikeMode(mode));

  function btn(text, label, onclick, extra = {}) {
    return h('button', { type: 'button', class: 'btn' + (extra.cls ? ` ${extra.cls}` : ''), 'aria-label': label, title: label, disabled: extra.disabled, onclick }, text);
  }

  function paint() {
    if (disposed) return;
    const bike = isBikeSnap(snap);
    root.hidden = !bike;
    clear(root);
    if (!bike) return;
    const b = snap.bike || {};
    const active = snap.state === 'running' || snap.state === 'paused';
    const off = !active || busy || ctx.link !== 'up';
    const sim = b.mode === 'sim';
    root.append(
      h('div', { class: 'bike-ctrl-group bike-mode', role: 'group', 'aria-label': 'Modus' },
        btn('ERG', 'ERG-Modus (feste Zielleistung)', () => setMode('erg'), { cls: sim ? '' : 'primary', disabled: off || !sim }),
        btn('Steigung', 'Steigungsmodus (Gelände, Gangschaltung)', () => setMode('sim'), { cls: sim ? 'primary' : '', disabled: off || sim }),
        h('span', { class: 'bike-ctrl-state muted', role: 'status' }, formatBikeMode(b.mode))));
    if (isFreeSection(snap)) root.append(h('span', { class: 'bike-ctrl-hint muted', role: 'status' }, FREE_SECTION_HINT));
  }

  const keyOf = (s) => (isBikeSnap(s) ? [s.state, s.bike?.mode, isFreeSection(s) ? 1 : 0].join('~') : '');
  let lastKey = null;
  paint();
  return {
    el: root,
    update(next) {
      snap = next;
      const key = keyOf(next) + (busy ? 'b' : '') + ctx.link;
      if (key === lastKey) return;
      lastKey = key;
      paint();
    },
    dispose() {
      disposed = true;
      clear(root);
    },
  };
}
