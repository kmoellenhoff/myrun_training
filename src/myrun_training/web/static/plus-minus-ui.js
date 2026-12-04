// Ein großes, halbtransparentes + und − für Laufen und Rad (Live-Seite und Strecke 3D). Was ein Druck bewirkt, entscheidet die
// Lage (plus-minus-model.js): Laufen Tempo ±5 %, Rad Gang ±1 / Intensität ±5 % / Zielleistung ±5 %. Nur Aufrufe der Server-API;
// Grenzen und Rampen erzwingt der Server. Ein Druck (Fläche oder Taste) = genau ein Schritt: Tastenwiederholung wird ignoriert,
// und solange eine Anfrage läuft, werden weitere Drücke verworfen (nicht gepuffert).
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h } from './util.js';
import { plusMinusState, plusMinusRequest, plusMinusKeyDelta, keyDirection, isTypingTarget } from './plus-minus-model.js';

let keyOwner = null;       // nur eine Instanz wertet die Tasten aus (nie doppelte Auslösung)

/**
 * @param {{ variant?: 'live' | 's3d', enableKeyboard?: boolean, onInteract?: (() => void) | null }} [opts]
 */
export function createPlusMinus({ variant = 'live', enableKeyboard = true, onInteract = null } = {}) {
  let snap = ctx.snap;
  let state = null;
  let busy = false;
  let disposed = false;
  const token = {};

  const cap = () => h('span', { class: 'pm-cap' });
  const mkBtn = (cls, sym, label, dir) => {
    const b = h('button', { type: 'button', class: `pm-btn ${cls}`, 'aria-label': label, title: label, 'data-dir': String(dir) },
      h('span', { class: 'pm-sym', 'aria-hidden': 'true' }, sym), cap());
    b.addEventListener('click', () => press(dir));
    // Gehaltene Eingabetaste löst an fokussierten Knöpfen sonst fortlaufend Klicks aus.
    b.addEventListener('keydown', (e) => { if (e.repeat) e.preventDefault(); });
    return b;
  };
  const plus = mkBtn('pm-plus', '+', 'Erhöhen', 1);
  const minus = mkBtn('pm-minus', '−', 'Senken', -1);
  const valueLong = h('span', { class: 'pm-val-long' });
  const valueShort = h('span', { class: 'pm-val-short', 'aria-hidden': 'true' });
  const value = h('div', { class: 'pm-val num', role: 'status', 'aria-live': 'polite' }, valueLong, valueShort);       // Kurzform nur in sehr schmaler Reihe
  const el = h('div', { class: `pm pm-${variant}`, role: 'group', 'aria-label': 'Tempo, Leistung oder Gang anpassen', hidden: true }, plus, value, minus);

  async function press(dir) {
    if (disposed || busy || !state) return;
    if ((dir > 0 && !state.canPlus) || (dir < 0 && !state.canMinus)) return;
    const req = plusMinusRequest(state.mode, dir);
    busy = true;
    onInteract?.();
    paint();
    try {
      const next = await api[req.call](req.arg);
      if (next && next.state) ctx.setSnap(next);
    } catch (e) {
      ctx.notify(e.message, 'error');
    } finally {
      busy = false;
      if (!disposed) paint();
    }
  }

  function paint() {
    if (disposed) return;
    state = plusMinusState(snap, { link: ctx.link, limits: ctx.limits() });
    el.hidden = !state;
    if (!state) return;
    el.dataset.mode = state.mode;
    el.classList.toggle('is-busy', busy);
    for (const b of [plus, minus]) b.querySelector('.pm-cap').textContent = state.caption;
    plus.setAttribute('aria-label', state.plusLabel);
    plus.title = state.plusLabel;
    minus.setAttribute('aria-label', state.minusLabel);
    minus.title = state.minusLabel;
    plus.setAttribute('aria-disabled', String(busy || !state.canPlus));
    minus.setAttribute('aria-disabled', String(busy || !state.canMinus));
    if (valueLong.textContent !== state.value) valueLong.textContent = state.value;
    if (valueShort.textContent !== state.short) valueShort.textContent = state.short;
  }

  function onKey(e) {
    if (disposed || keyOwner !== token || !state) return;
    const dir = plusMinusKeyDelta(e);
    if (dir) {
      e.preventDefault();
      press(dir);
      return;
    }
    // Wiederholte Taste: nichts auslösen, aber die Standardaktion (Bild↑/↓ scrollt) unterdrücken, solange das +/− wirkt
    if (e.repeat && keyDirection(e.key) && !e.ctrlKey && !e.altKey && !e.metaKey && !isTypingTarget(e.target)) e.preventDefault();
  }
  if (enableKeyboard) {
    keyOwner = token;
    window.addEventListener('keydown', onKey);
  }

  paint();
  return {
    el,
    update(next) { snap = next; paint(); },
    dispose() {
      disposed = true;
      if (enableKeyboard) window.removeEventListener('keydown', onKey);
      if (keyOwner === token) keyOwner = null;
      el.remove();
    },
  };
}
