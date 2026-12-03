// Gemeinsamer ERG-Schalter mit Sicherheits-Rückfrage (für Live-Seite und 3D-Ansicht).
// Aus geht sofort (keine Befehle mehr ans Band); Ein erst nach ausdrücklicher Bestätigung
// mit Anzeige des nächsten Soll-Tempos bzw. der Soll-Steigung.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, clear, num, ACTIVE_STATES } from './util.js';
import { formatPower } from './bike-ui-model.js';

export function renderErgConfirm(container, snap, { busy = false, onConfirm, onCancel } = {}) {
  const rp = (snap && snap.erg_resume) || {};
  const kmh = rp.speed && rp.speed.kmh != null ? num(rp.speed.kmh) : '–';
  if (snap && snap.sport === 'bike') {
    const text = rp.mode === 'sim'
      ? `Die Rolle folgt wieder dem Gelände (Steigung ${num(rp.grade_pct)} %).`
      : `Die Rolle wird wieder auf ${rp.target_power_w != null ? formatPower(rp.target_power_w) : 'die Zielleistung'} gesetzt.`;
    clear(container).append(
      h('p', null, h('strong', null, text), ' Rad sicher in der Rolle eingespannt, Umfeld frei?'),
      h('div', { class: 'row' },
        h('button', { class: 'btn go', type: 'button', disabled: Boolean(busy), onclick: () => { if (typeof onConfirm === 'function') onConfirm(); } }, 'ERG einschalten'),
        h('button', { class: 'btn', type: 'button', onclick: () => { if (typeof onCancel === 'function') onCancel(); } }, 'Abbrechen')));
    return container;
  }
  clear(container).append(
    snap && snap.course_walk
      ? h('p', null,
        h('strong', null, `Die Steigung wird auf ${num(rp.incline_pct)} % gesetzt`),
        ' (Gelände + Versatz); das Tempo kommt von der Konsole oder per App-Tasten (nur bei ERG an); über der Grenze setzt die App es zurück. Niemand ungesichert auf dem Band?')
      : h('p', null,
        h('strong', null, `Tempo wird auf ${kmh} km/h gesetzt`),
        ` und die Steigung auf ${num(rp.incline_pct)} % (Plan + Versatz). Niemand ungesichert auf dem Band?`),
    h('div', { class: 'row' },
      h('button', {
        class: 'btn go',
        type: 'button',
        disabled: Boolean(busy),
        onclick: () => { if (typeof onConfirm === 'function') onConfirm(); },
      }, 'ERG einschalten'),
      h('button', {
        class: 'btn',
        type: 'button',
        onclick: () => { if (typeof onCancel === 'function') onCancel(); },
      }, 'Abbrechen')));
  return container;
}

export function createErgControl({
  labelPrefix = 'ERG-Modus',
  buttonClass = 'btn ergtoggle',
  confirmClass = 'card ergconfirm hidden',
  hideWhenInactive = false,
  isBusy = null,
  runTask = null,
  onChange = null,
} = {}) {
  let askErg = false;
  let ownBusy = false;
  let lastSnap = ctx.snap;
  let lastOpts = {};
  let notifying = false;
  let disposed = false;
  let confirmKey = '';

  const currentBusy = () => ownBusy || (typeof isBusy === 'function' ? Boolean(isBusy()) : false);

  function notifyChange() {
    if (disposed || notifying || typeof onChange !== 'function') return;
    notifying = true;
    try { onChange(); } finally { notifying = false; }
  }

  async function exec(fn) {
    if (disposed) return;
    if (typeof runTask === 'function') return runTask(fn);
    if (ownBusy) return;
    ownBusy = true;
    update(lastSnap || ctx.snap, lastOpts);
    notifyChange();
    try {
      const snap = await fn();
      if (snap && snap.state) {
        lastSnap = snap;
        ctx.setSnap(snap);
      }
      return snap;
    } catch (e) {
      ctx.notify(e.message, 'error');
    } finally {
      ownBusy = false;
      if (!disposed) {
        update(lastSnap || ctx.snap, lastOpts);
        notifyChange();
      }
    }
  }

  function onConfirm() {
    if (disposed || currentBusy()) return;
    askErg = false;
    confirmKey = '';
    if (typeof runTask === 'function') {
      update(lastSnap || ctx.snap, lastOpts);
      notifyChange();
    }
    exec(() => api.erg(true));
  }

  function onButtonClick() {
    const s = lastSnap || ctx.snap;
    if (disposed || !s || currentBusy()) return;
    // ERG einschalten nur nach Bestätigung im Dialog; niemals direkt api.erg(true) rufen
    if (s.erg_enabled === false) {
      askErg = true;
      update(s, lastOpts);
      notifyChange();
      return;
    }
    exec(() => api.erg(false));
  }

  function onKeyDown(e) {
    if (e.key === 'Escape' && askErg) {
      e.preventDefault();
      cancel();
    }
  }

  const button = h('button', {
    class: buttonClass,
    type: 'button',
    'aria-pressed': 'true',
  }, `${labelPrefix}: an`);
  if (hideWhenInactive) button.classList.add('hidden');
  button.addEventListener('click', onButtonClick);

  const confirmEl = h('div', {
    class: confirmClass,
    role: 'alertdialog',
    'aria-label': 'ERG einschalten',
  });
  confirmEl.addEventListener('keydown', onKeyDown);

  function update(snap, opts = {}) {
    if (disposed) return;
    const s = snap;
    lastSnap = s;
    lastOpts = opts;
    const st = s ? s.state : 'idle';
    const active = ACTIVE_STATES.includes(st);
    const ergOn = !s || s.erg_enabled !== false;
    const busyNow = currentBusy();
    const connected = opts.connected !== undefined ? Boolean(opts.connected) : ctx.link === 'up';
    const waiting = opts.waiting !== undefined
      ? (ownBusy || Boolean(opts.waiting))
      : (busyNow || st === 'resuming' || st === 'starting' || st === 'pausing');
    const controlDisabled = !(st === 'running' || st === 'paused') || waiting || !connected;

    button.textContent = ergOn ? `${labelPrefix}: an` : `${labelPrefix}: aus`;
    button.setAttribute('aria-pressed', String(ergOn));
    button.classList.toggle('off', !ergOn);
    button.disabled = controlDisabled;
    if (hideWhenInactive) {
      button.classList.toggle('hidden', !(active && typeof s?.erg_enabled === 'boolean'));
    }

    const wasAsking = askErg;
    if (ergOn || !active) askErg = false;
    confirmEl.classList.toggle('hidden', !askErg);
    if (askErg) {
      const rp = (s && s.erg_resume) || {};
      const kmh = rp.speed && rp.speed.kmh != null ? num(rp.speed.kmh) : '–';
      const nextKey = `${Boolean(s && s.course_walk)}|${kmh}|${num(rp.incline_pct)}|${controlDisabled}|${s?.sport}|${rp.mode}|${rp.target_power_w}|${rp.grade_pct}`;
      // DOM nur bei echtem Text- oder Statuswechsel neu aufbauen, damit Fokus und Klicks über 1-Hz-Snapshots erhalten bleiben
      if (nextKey !== confirmKey) {
        confirmKey = nextKey;
        renderErgConfirm(confirmEl, s, {
          busy: controlDisabled,
          onConfirm,
          onCancel: cancel,
        });
      }
    } else if (confirmKey !== '') {
      confirmKey = '';
      clear(confirmEl);
    }
    if (wasAsking && !askErg) notifyChange();
  }

  function isConfirming() {
    return askErg;
  }

  function cancel() {
    if (disposed) return;
    askErg = false;
    confirmKey = '';
    update(lastSnap || ctx.snap, lastOpts);
    notifyChange();
  }

  function dispose() {
    disposed = true;
    button.removeEventListener('click', onButtonClick);
    confirmEl.removeEventListener('keydown', onKeyDown);
    askErg = false;
    confirmKey = '';
    confirmEl.classList.add('hidden');
    clear(confirmEl);
  }

  return { button, confirmEl, update, isConfirming, cancel, dispose };
}
