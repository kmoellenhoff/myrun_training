// Geführter Startablauf (Grundgerüst für Commit 2; wird im nächsten Schritt auf die 5 Schritte ausgebaut).
import { ctx } from '../ctx.js';
import { h, clear, ACTIVE_STATES } from '../util.js';

export function mount(view, { query = new URLSearchParams() } = {}) {
  const box = h('div');
  view.append(box);

  function render() {
    clear(box);
    const active = ACTIVE_STATES.includes(ctx.snap?.state);
    if (active) {
      box.append(
        h('div', { class: 'card' },
          h('h1', null, 'Training läuft'),
          h('p', { class: 'muted' }, 'Es ist bereits ein Training aktiv. Wechsle direkt zur laufenden Anzeige.'),
          h('div', { class: 'row' },
            h('a', { class: 'btn primary', href: '#/3d' }, 'Zur 3D-Ansicht'),
            h('a', { class: 'btn', href: '#/live' }, 'Live'),
          ),
        ),
      );
      return;
    }

    const workout = query.get('workout');
    box.append(
      h('div', { class: 'card' },
        h('h1', null, 'Training starten'),
        h('p', { class: 'muted' }, workout
          ? `Vorausgewähltes Training: ${workout}`
          : 'Nutzer, Sportart, Training und Gerät werden hier im geführten Startablauf gewählt.'),
      ),
    );
  }

  render();
  const off = ctx.on(render);
  return {
    destroy() {
      off();
    },
  };
}
