// Popup „nur beobachten“: Training im Zustand listen_only (lange Trennung, veralteter Status) und Dienststart bei
// laufendem Band. Modal, aber die STOP-Leiste bleibt bedienbar (Overlay endet oberhalb der Leiste). Alle Texte als
// Textknoten (DOM-Aufbau nur über h()).
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, clear, num, pace } from './util.js';

let dismissed = null;      // Schlüssel der Beobachtung, deren Popup mit „Weiter beobachten“ geschlossen wurde
let busy = false, lastKey = null;

// Liefert die Anzeigedaten für den aktuellen Snapshot oder null (kein Popup).
export function observeModel(s) {
  if (!s) return null;
  const tel = s.telemetry || {};
  const alarm = (kind) => (s.alarms || []).find((a) => a.active && a.kind === kind);
  if (s.state === 'listen_only') {
    const stale = s.listen_reason === 'status_stale';
    const tk = s.takeover || {};
    const speed = tk.speed && tk.speed.kmh != null ? tk.speed.kmh : null;
    const a = alarm('listen_only');
    return {
      key: `training:${s.listen_reason}`, kind: stale ? 'status_stale' : 'reconnect_long', training: true,
      title: stale ? 'Laufband antwortet nicht – nur beobachten' : 'Verbindung unterbrochen – nur beobachten',
      text: stale ? 'Das Laufband antwortet nicht auf Statusabfragen – es wird nicht mehr gesteuert.' : (a ? a.message : 'Das Band läuft weiter und wird nur beobachtet.'),
      actual: tel.speed_meas_kmh, speed, incline: tk.incline_pct,
      canTake: s.can_take_control !== false,
      takeHint: s.can_take_control === false ? 'Erst möglich, wenn das Laufband wieder auf Statusabfragen antwortet.' : null,
      dismissable: false,
    };
  }
  const o = s.service_observe;
  // Zustand unbekannt ohne Training: nur der ruhige Hinweis im Banner (Stufe info, Entscheidung 01.12.2026), kein Popup.
  if (o && o.reason !== 'state_unknown' && !['starting', 'running', 'pausing', 'paused', 'resuming', 'connection_lost'].includes(s.state)) {
    const a = alarm('service_observe');
    return {
      key: `service:${o.reason}`, kind: o.reason === 'state_unknown' ? 'state_unknown' : 'service_start', training: false,
      title: 'Band läuft (Bedienung an der Konsole)',
      text: a ? a.message : 'Das Band wird nur beobachtet.',
      actual: tel.speed_meas_kmh, dismissable: true,
    };
  }
  return null;
}

export function mountObserve(box) {
  const paint = () => {
    const m = observeModel(ctx.snap);
    if (!m) { dismissed = null; lastKey = null; clear(box); box.classList.add('hidden'); return; }
    if (m.dismissable && dismissed === m.key) { clear(box); box.classList.add('hidden'); return; }
    if (m.key !== lastKey) { lastKey = m.key; dismissed = null; }
    const first = box.classList.contains('hidden');
    box.classList.remove('hidden');
    clear(box);
    const kids = [h('h2', { id: 'obs-title' }, m.title), h('p', { class: 'obs-text' }, m.text)];
    const vals = [['Ist-Tempo', m.actual != null ? `${num(m.actual)} km/h · ${pace(m.actual)} min/km` : '–']];
    if (m.training) vals.push(['Zieltempo', m.speed != null ? `${num(m.speed)} km/h · ${pace(m.speed)} min/km` : 'halten'], ['Zielsteigung', m.incline != null ? `${num(m.incline)} %` : '–']);
    kids.push(h('div', { class: 'obs-vals' }, vals.map(([k, v]) => h('div', null, h('span', { class: 'k' }, k), h('strong', { class: 'num' }, v)))));
    const btns = [];
    if (m.training) {
      btns.push(h('button', { class: 'btn go', type: 'button', disabled: busy || !m.canTake, onclick: () => takeControl() },
        m.speed != null ? `Steuerung übernehmen (${num(m.speed)} km/h, ${num(m.incline)} %)` : 'Steuerung übernehmen'));
      if (m.takeHint) kids.push(h('p', { class: 'muted' }, m.takeHint));
      btns.push(h('button', { class: 'btn danger', type: 'button', onclick: () => stopBar() }, 'STOP / Pause (Training pausieren)'));
    } else {
      btns.push(h('button', { class: 'btn danger', type: 'button', onclick: () => stopBar() }, 'Band stoppen (STOP)'));
      btns.push(h('button', { class: 'btn', type: 'button', onclick: () => { dismissed = m.key; paint(); } }, 'Weiter beobachten'));
    }
    kids.push(h('div', { class: 'obs-btns' }, btns));
    box.append(h('div', { class: 'obs-card', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'obs-title' }, kids));
    if (first) { const b = box.querySelector('button'); if (b && !b.disabled) b.focus(); }
  };

  async function takeControl() {
    if (busy) return;
    busy = true; paint();
    try {
      const snap = await api.takeControl();
      if (snap && snap.state) ctx.setSnap(snap);
    } catch (e) {
      ctx.notify(e.message, 'error');
    } finally { busy = false; paint(); }
  }

  function stopBar() { const b = document.getElementById('stop'); if (b) b.click(); }   // gleicher Weg wie die STOP-Leiste

  ctx.on(paint);
  paint();
}
