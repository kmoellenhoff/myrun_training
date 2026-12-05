// VORÜBERGEHEND (Entwicklung) – wird entfernt: Simulator-Schalter (Einstellungen → Geräte).
// Umschalten per Neustart des Dienstes (siehe web/devsim.py). Nach dem Absenden wird /api/info abgefragt,
// bis der Dienst wieder antwortet; dann lädt die Seite neu.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear } from '../util.js';

export const POLL_MS = 1000;
export const POLL_MAX_MS = 60000;

/** Rückfragetext (rein, testbar). */
export function confirmText(toSim, warning = null) {
  return (toSim ? 'Auf den Simulator umschalten?' : 'Auf das echte Laufband umschalten?')
    + (warning ? `\n\nAchtung: ${warning}.` : '')
    + '\n\nDer Dienst wird dafür neu gestartet (Verbindungen werden getrennt). '
    + 'Er verbindet sich danach nicht von selbst mit dem Laufband.';
}

/** Zustandstext (rein, testbar). */
export function modeText(d) { return d && d.sim ? 'Simulator' : 'Echtes Laufband'; }

export function mountDevSim(box) {
  let data = null, error = null, busy = false, waiting = false, timedOut = false, dead = false, timer = null;

  async function load() {
    try { data = await api.devSim(); error = null; } catch (e) { error = e.message; }
    if (!dead) paint();
  }

  async function toggle() {
    if (busy || !data) return;
    const toSim = !data.sim;
    if (!confirm(confirmText(toSim, data.warning))) return;
    busy = true; paint();
    try {
      await api.devSimSet(toSim);
      waiting = true; busy = false; paint();
      waitForService();
    } catch (e) {
      busy = false;
      ctx.notify(e.message, 'error');
      await load();
    }
  }

  function waitForService() {
    const t0 = Date.now();
    let seenDown = false;
    const tick = async () => {
      if (dead) return;
      let up = false;
      try { await api.info(); up = true; } catch (e) { up = false; }
      if (!up) seenDown = true;
      // Der Dienst fährt erst nach ca. 0,5 s herunter: erst nach dem ersten Ausfall (oder nach 5 s) gilt „wieder da“.
      if (up && (seenDown || Date.now() - t0 > 5000)) { location.reload(); return; }
      if (Date.now() - t0 > POLL_MAX_MS) { timedOut = true; paint(); return; }
      timer = setTimeout(tick, POLL_MS);
    };
    timer = setTimeout(tick, POLL_MS);
  }

  function paint() {
    clear(box);
    box.append(h('h2', null, 'Simulator (Entwicklung, vorübergehend)'));
    if (!data) { box.append(h('p', { class: error ? 'err' : 'muted' }, error || 'Lade …')); return; }
    box.append(h('p', null, 'Aktueller Modus: ', h('strong', { id: 'devsim-mode' }, modeText(data))));
    if (waiting) {
      box.append(h('p', { class: 'banner warn', id: 'devsim-wait' }, timedOut
        ? 'Der Dienst antwortet noch nicht. Ohne systemd bitte manuell neu starten.'
        : 'Dienst startet neu …'));
      return;
    }
    if (data.forced_by_cli) box.append(h('p', { class: 'muted' }, 'per --sim erzwungen (systemd-Override)'));
    else if (!data.switchable && data.reason) box.append(h('p', { class: 'muted', id: 'devsim-reason' }, data.reason));
    if (data.switchable && data.warning) box.append(h('p', { class: 'banner warn', id: 'devsim-warning' }, data.warning));
    box.append(h('button', { class: 'btn', type: 'button', id: 'devsim-toggle', disabled: busy || !data.switchable,
      title: data.switchable ? '' : (data.reason || ''), onclick: toggle },
    data.sim ? 'Auf echtes Laufband umschalten' : 'Auf Simulator umschalten'));
    box.append(h('p', { class: 'muted' }, 'Umschalten per Neustart des Dienstes; gesperrt nur während eines Trainings mit echter Hardware. Ohne systemd endet der Dienst nur und muss manuell neu gestartet werden. '
      + 'Simulator-Trainings werden nicht automatisch hochgeladen.'));
  }

  load();
  return { destroy() { dead = true; clearTimeout(timer); } };
}
