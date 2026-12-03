// Auswahl an Kreuzungen des Wegenetzes (H11): Overlay mit Richtungsknöpfen, sobald der Server eine nächste Kreuzung
// (scene3d.next_junction, höchstens 200 m entfernt) meldet. Auswahl per Tippen/Klick oder Pfeiltasten (← ↑ →).
// Das Modul sendet selbst nichts: die Wahl geht an den Rückruf onChoose({ node_id, edge_id }), den die Seite stellt
// und der ein Promise liefern darf. Ohne Eingabe gilt die Standardwahl des Servers; nach der Kreuzung verschwindet das Overlay.
import { h } from '../util.js';

const ARROWS = { links: '←', geradeaus: '↑', rechts: '→' };
const KEYS = { ArrowLeft: 'links', ArrowUp: 'geradeaus', ArrowRight: 'rechts' };
const fmtNum = (v) => String(Math.round(v * 10) / 10).replace('.', ',');
const fmtLength = (m) => (m >= 1000 ? `${fmtNum(m / 1000)} km` : `${Math.round(m / 10) * 10} m`);

export function createJunctions(container, { onChoose, onTurnAround } = {}) {
  const title = h('div', { class: 's3d-junc-title' });
  const buttons = h('div', { class: 's3d-junc-options' });
  const hint = h('div', { class: 's3d-junc-hint', role: 'status' });
  const turn = h('button', { type: 'button', class: 's3d-junc-turn', onclick: () => turnAround() }, 'Umkehren');
  const root = h('div', { class: 's3d-junc', role: 'group', 'aria-label': 'Weg wählen oder umkehren', hidden: true }, title, buttons, turn, hint);
  container.append(root);
  let current = null, picked = null, shownKey = '', error = '';
  let canTurn = false, turning = false, turnTimer = null, disposed = false;

  function turnAround() {
    if (!canTurn || turning) return;
    turning = true; error = ''; paint();
    Promise.resolve().then(() => onTurnAround && onTurnAround()).catch((e) => {
      error = e && e.message ? e.message : 'Umkehren nicht möglich';
    }).finally(() => {
      if (disposed) return;
      turnTimer = setTimeout(() => { turning = false; turnTimer = null; paint(); }, 900);
      paint();
    });
  }

  function choose(opt) {
    if (!current) return;
    const node_id = current.node_id;
    picked = { node_id, edge_id: opt.edge_id }; error = '';
    paint();
    Promise.resolve(onChoose ? onChoose({ node_id, edge_id: opt.edge_id }) : null).catch((e) => {
      if (picked && picked.node_id === node_id) picked = null;
      error = e && e.message ? e.message : 'Wahl nicht möglich';
      paint();
    });
  }

  function chosenId() {
    if (!current) return null;
    if (current.chosen_edge_id) return current.chosen_edge_id;
    return picked && picked.node_id === current.node_id ? picked.edge_id : null;
  }

  function paint() {
    // Ohne nahe Kreuzung bleibt das Feld zu; „Umkehren“ gibt es dann in der Werkzeugleiste (pages/scene3d.js)
    turn.hidden = !canTurn || !current;
    turn.disabled = turning;
    title.hidden = buttons.hidden = !current;
    if (!current) {
      root.hidden = true; shownKey = '';
      hint.textContent = error;
      hint.classList.toggle('is-error', !!error);
      return;
    }
    const sel = chosenId(), def = current.default_edge_id;
    title.textContent = `${current.name} – in ${Math.max(0, Math.round(current.distance_m / 10) * 10)} m`;
    const key = [current.node_id, sel, error, current.options.map((o) => o.edge_id).join()].join('|');
    if (key !== shownKey) {
      shownKey = key;
      buttons.replaceChildren(...current.options.map((o) => {
        const active = (sel || def) === o.edge_id;
        return h('button', {
          type: 'button', class: `s3d-junc-btn${active ? ' is-active' : ''}`, 'aria-pressed': String(active),
          'data-edge': o.edge_id, 'data-direction': o.direction, onclick: () => choose(o),
        },
        h('span', { class: 's3d-junc-arrow', 'aria-hidden': 'true' }, ARROWS[o.direction] || '↑'),
        h('span', { class: 's3d-junc-name' }, o.name),
        h('span', { class: 's3d-junc-len' }, `${o.direction} · ${fmtLength(o.length_m)}`),
        !sel && o.edge_id === def ? h('span', { class: 's3d-junc-tag' }, 'Vorgabe') : null);
      }));
    }
    hint.textContent = error || 'Antippen oder ← ↑ → – ohne Wahl geht es auf der gewählten Route (Vorgabe) weiter';
    hint.classList.toggle('is-error', !!error);
    root.hidden = false;
  }

  function onKey(ev) {
    if (!current || root.hidden || ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
    const dir = KEYS[ev.key], t = ev.target;
    if (!dir || (t && /^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName))) return;
    const opt = current.options.find((o) => o.direction === dir);
    if (opt) { ev.preventDefault(); choose(opt); }
  }
  window.addEventListener('keydown', onKey);

  return {
    update(snapshot) {
      const nj = snapshot && snapshot.scene3d && snapshot.scene3d.next_junction;
      canTurn = snapshot?.scene3d?.can_turn === true;
      if (!nj || !Array.isArray(nj.options) || !nj.options.length) {
        if (current) { current = null; picked = null; error = ''; }
        paint();
        return;
      }
      if (!current || current.node_id !== nj.node_id) { picked = null; error = ''; }
      current = nj;
      paint();
    },
    get visible() { return !root.hidden; },
    dispose() { disposed = true; clearTimeout(turnTimer); window.removeEventListener('keydown', onKey); root.remove(); },
  };
}
