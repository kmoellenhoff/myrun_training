// Laufband: Verbindung, Status, Telemetrie, Fehlerspeicher.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear, num, dur, km, pace, ACTIVE_STATES } from '../util.js';
import { mountUpdate } from './update_panel.js';
import { mountTrainerPanel } from './trainer_panel.js';

export async function mount(view) {
  const R = { status: h('div', { class: 'card' }), known: h('div', { class: 'card' }), log: h('div'), events: h('div'), trainer: h('div', { class: 'card' }), update: h('div', { class: 'card updatebox' }) };
  let busy = false;
  const connectBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => act(() => api.connect(), 'Verbindung hergestellt.') }, 'Verbinden');
  const discBtn = h('button', { class: 'btn', type: 'button', onclick: () => act(() => api.disconnect(), 'Getrennt.') }, 'Trennen');
  const logBtn = h('button', { class: 'btn', type: 'button', onclick: loadLog }, 'Fehlerspeicher lesen');
  view.append(h('h1', null, 'Laufband'), R.status,
    h('div', { class: 'row' }, connectBtn, discBtn, logBtn), R.known, R.log,
    h('h2', null, 'Letzte Ereignisse'), R.events, h('h2', null, 'Rolle (Indoor Cycling)'), R.trainer, h('h2', null, 'Software-Update'), R.update);

  async function act(fn, okText) {
    if (busy) return;
    busy = true;
    try { await fn(); ctx.notify(okText, 'ok'); } catch (e) { ctx.notify(e.message, 'error'); }
    busy = false; await refresh();
  }
  async function loadLog() {
    clear(R.log);
    try {
      const e = await api.errorlog();
      R.log.append(h('div', { class: 'card' }, h('strong', null, 'Fehlerspeicher'), e.length ? h('table', null, h('tbody', null, e.map((x) => h('tr', null, h('td', null, x.code), h('td', null, x.time))))) : h('p', null, 'leer')));
    } catch (e) { ctx.notify(e.message, 'error'); }
  }
  // Gemerktes Laufband (BLE-Adresse, nach dem ersten Fund per Namen); „Vergessen“ nur ohne aktives Training
  async function paintKnown(active) {
    let k;
    try { k = await api.treadmillKnown(); } catch (e) { return; }
    clear(R.known);
    if (k.sim) { R.known.append(h('p', { class: 'muted' }, 'Simulator: es wird kein Laufband gemerkt.')); return; }
    const forget = h('button', { class: 'btn', type: 'button', disabled: !k.remembered || !!active,
      title: active ? 'Nicht während eines Trainings' : '',
      onclick: () => {
        if (!confirm('Gemerktes Laufband vergessen? Beim nächsten Verbinden wird wieder per Namen gesucht.')) return;
        act(() => api.treadmillForget(), 'Gemerktes Laufband vergessen.');
      } }, 'Vergessen');
    const since = k.learned_at ? new Date(k.learned_at).toLocaleDateString('de-DE') : '';
    R.known.append(
      h('p', null, k.remembered
        ? `Laufband gemerkt: ${k.address} (${[k.name, since ? 'seit ' + since : ''].filter(Boolean).join(', ')})`
        : 'Laufband: noch keins gemerkt'),
      k.config_address ? h('p', { class: 'muted' }, 'In der Konfiguration (config.toml) ist eine Adresse gesetzt – diese ist aktiv.') : null,
      h('div', { class: 'row' }, forget));
  }
  async function refresh() {
    let t;
    try { t = await api.treadmill(); } catch (e) { clear(R.status); R.status.append(h('p', { class: 'err' }, e.message)); return; }
    const tel = t.telemetry || {};
    const active = ctx.snap && ACTIVE_STATES.includes(ctx.snap.state);
    const idleBand = !active && ctx.snap && ctx.snap.band_connect === 'on_start';   // ohne Training ist „nicht verbunden“ normal
    clear(R.status);
    R.status.append(...[h('p', null, 'Verbindung Pi ↔ Laufband: ', h('strong', { class: t.connected ? 'okc' : (idleBand ? 'muted' : 'err') }, t.connected ? 'verbunden' : 'nicht verbunden'),
        !t.connected && idleBand ? ' – verbindet beim Start eines Trainings' : '', t.sim ? ' (Simulator)' : ''),
      t.fault ? h('p', { class: 'err' }, 'Hardwarefehler gemeldet!') : null,
      h('table', null, h('tbody', null,
        row('Zustand (Gerät)', tel.state || '–'), row('Tempo Ist', `${num(tel.speed_meas_kmh)} km/h · ${pace(tel.speed_meas_kmh)} min/km`), row('Tempo Soll', `${num(tel.speed_set_kmh)} km/h · ${pace(tel.speed_set_kmh)} min/km`),
        row('Steigung', `${num(tel.incline_meas_pct ?? tel.incline_set_pct)} %`), row('Distanz', `${km(tel.distance_m)} km`),
        row('Alter des Status', t.status_age_s == null ? '–' : `${num(t.status_age_s)} s`), row('Letzte Meldung', tel.last_message || '–')))].filter(Boolean));   // append(null) schriebe „null“
    await paintKnown(active);
    discBtn.disabled = !t.connected || !!active;
    connectBtn.disabled = !!t.connected;
  }
  const row = (k, v) => h('tr', null, h('th', null, k), h('td', { class: 'num' }, v));
  function paintEvents() {
    clear(R.events);
    if (!ctx.events.length) R.events.append(h('p', { class: 'muted' }, 'Keine Ereignisse seit dem Öffnen der Seite.'));
    for (const e of ctx.events.slice(0, 15)) R.events.append(h('p', null, h('span', { class: 'muted num' }, (e.t || '').slice(11, 19) + ' '), `${e.kind}: ${e.message}`));
  }
  paintEvents();
  const off = ctx.on(paintEvents);
  const iv = setInterval(refresh, 3000);
  const tr = mountTrainerPanel(R.trainer, () => !!(ctx.snap && ACTIVE_STATES.includes(ctx.snap.state)));
  const upd = mountUpdate(R.update, () => !!(ctx.snap && ACTIVE_STATES.includes(ctx.snap.state)));
  await refresh();
  return { destroy() { off(); clearInterval(iv); tr.destroy(); upd.destroy(); } };
}
