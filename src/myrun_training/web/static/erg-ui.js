// Gemeinsamer ERG-Schalter mit Sicherheits-Rückfrage (für Live-Seite und 3D-Ansicht).
// Aus geht sofort (keine Befehle mehr ans Band); Ein erst nach ausdrücklicher Bestätigung
// mit Anzeige des nächsten Soll-Tempos bzw. der Soll-Steigung.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, clear, num, ACTIVE_STATES } from './util.js';

export function renderErgConfirm(container, snap, { busy = false, onConfirm, onCancel } = {}) {
  const rp = (snap && snap.erg_resume) || {};
  const kmh = rp.speed && rp.speed.kmh != null ? num(rp.speed.kmh) : '–';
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

  const currentBusy = () => ownBusy || (typeof isBusy === 'function' ? Boolean(isBusy()) : false);

  function notifyChange() {
    if (notifying || typeof onChange !== 'function') return;
    notifying = true;
    try { onChange(); } finally { notifying = false; }
  }

  async function exec(fn) {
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
      update(lastSnap || ctx.snap, lastOpts);
      notifyChange();
    }
  }

  function onConfirm() {
    if (currentBusy()) return;
    askErg = false;
    if (typeof runTask === 'function') {
      update(lastSnap || ctx.snap, lastOpts);
      notifyChange();
    }
    exec(() => api.erg(true));
  }

  function onButtonClick() {
    const s = lastSnap || ctx.snap;
    if (!s || currentBusy()) return;
    // ERG einschalten nur nach Bestätigung im Dialog; niemals direkt api.erg(true) rufen
    if (s.erg_enabled === false) {
      askErg = true;
      update(s, lastOpts);
      notifyChange();
      return;
    }
    exec(() => api.erg(false));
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

  function update(snap, opts = {}) {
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

    button.textContent = ergOn ? `${labelPrefix}: an` : `${labelPrefix}: aus`;
    button.setAttribute('aria-pressed', String(ergOn));
    button.classList.toggle('off', !ergOn);
    button.disabled = !(st === 'running' || st === 'paused') || waiting || !connected;
    if (hideWhenInactive) {
      button.classList.toggle('hidden', !(active && typeof s?.erg_enabled === 'boolean'));
    }

    const wasAsking = askErg;
    if (ergOn || !active) askErg = false;
    confirmEl.classList.toggle('hidden', !askErg);
    if (askErg) {
      renderErgConfirm(confirmEl, s, {
        busy: busyNow,
        onConfirm,
        onCancel: cancel,
      });
    } else {
      clear(confirmEl);
    }
    if (wasAsking && !askErg) notifyChange();
  }

  function isConfirming() {
    return askErg;
  }

  function cancel() {
    askErg = false;
    update(lastSnap || ctx.snap, lastOpts);
    notifyChange();
  }

  function dispose() {
    button.removeEventListener('click', onButtonClick);
    askErg = false;
    confirmEl.classList.add('hidden');
    clear(confirmEl);
  }

  return { button, confirmEl, update, isConfirming, cancel, dispose };
}
