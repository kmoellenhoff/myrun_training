// Bedienung für das Radtraining (3D-Leiste und Live-Seite): Modus ERG ↔ Steigung, Gang −/+ (Steigungsmodus), Ziel-Watt −/+
// (freies Fahren im ERG-Modus). Nur Aufrufe der Server-API; die Rolle steuert allein der Server (Leistungsgrenzen dort).
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, clear } from './util.js';
import {
  BIKE_POWER_STEP_SMALL, BIKE_POWER_STEP_LARGE, BIKE_POWER_MAX, isBikeSnap, formatPower, formatGear, formatGrade,
  formatBikeMode, stepTargetPower, gearDeltaFromKey, canAdjustFreeTargetPower, canUseBikeGear, effectiveBikeMaxPower,
} from './bike-ui-model.js';

const isTyping = (el) => Boolean(el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)));

export function createBikeControls({ compact = false, enableKeyboard = false, onInteract = null } = {}) {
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
  const gear = (delta) => run(() => api.bikeGear(delta));
  const power = (delta) => run(() => {
    const maxW = effectiveBikeMaxPower(snap);
    return api.bikeTargetPower(stepTargetPower(snap?.bike?.target_power_w, delta, { max: maxW ?? BIKE_POWER_MAX }));
  });

  function btn(text, label, onclick, extra = {}) {
    return h('button', { type: 'button', class: 'btn' + (extra.cls ? ` ${extra.cls}` : ''), 'aria-label': label, title: label, disabled: extra.disabled, onclick }, text);
  }

  let gearVal = null;
  let powerVal = null;

  function paint() {
    if (disposed) return;
    const bike = isBikeSnap(snap);
    root.hidden = !bike;
    clear(root);
    gearVal = null;
    powerVal = null;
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
    if (canUseBikeGear(snap)) {
      gearVal = h('span', { class: 'num bike-gear-val' }, `${formatGear(b.gear, b.gears)} · ${formatGrade(b.grade_pct)}`);
      root.append(h('div', { class: 'bike-ctrl-group bike-gear', role: 'group', 'aria-label': 'Gang' },
        btn('Gang −', 'Gang herunterschalten', () => gear(-1), { disabled: off }),
        gearVal,
        btn('Gang +', 'Gang hochschalten', () => gear(1), { disabled: off })));
    }
    if (canAdjustFreeTargetPower(snap)) {
      powerVal = h('span', { class: 'num bike-power-val' }, formatPower(b.target_power_w));
      root.append(h('div', { class: 'bike-ctrl-group bike-power', role: 'group', 'aria-label': 'Zielleistung' },
        btn(`−${BIKE_POWER_STEP_LARGE}`, `Zielleistung um ${BIKE_POWER_STEP_LARGE} Watt senken`, () => power(-BIKE_POWER_STEP_LARGE), { cls: 'bike-step-large', disabled: off }),
        btn(`−${BIKE_POWER_STEP_SMALL}`, `Zielleistung um ${BIKE_POWER_STEP_SMALL} Watt senken`, () => power(-BIKE_POWER_STEP_SMALL), { cls: 'bike-step-small', disabled: off }),
        powerVal,
        btn(`+${BIKE_POWER_STEP_SMALL}`, `Zielleistung um ${BIKE_POWER_STEP_SMALL} Watt erhöhen`, () => power(BIKE_POWER_STEP_SMALL), { cls: 'bike-step-small', disabled: off }),
        btn(`+${BIKE_POWER_STEP_LARGE}`, `Zielleistung um ${BIKE_POWER_STEP_LARGE} Watt erhöhen`, () => power(BIKE_POWER_STEP_LARGE), { cls: 'bike-step-large', disabled: off })));
    }
  }

  function updateValues() {
    const b = snap?.bike || {};
    if (gearVal) gearVal.textContent = `${formatGear(b.gear, b.gears)} · ${formatGrade(b.grade_pct)}`;
    if (powerVal) powerVal.textContent = formatPower(b.target_power_w);
  }

  function onKey(e) {
    if (disposed || e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return;
    const delta = gearDeltaFromKey(e.key);
    if (!delta || !canUseBikeGear(snap) || busy || ctx.link !== 'up') return;
    if (snap.state !== 'running' && snap.state !== 'paused') return;
    e.preventDefault();
    gear(delta);
  }
  if (enableKeyboard) window.addEventListener('keydown', onKey);

  const keyOf = (s) => (isBikeSnap(s) ? [s.state, s.erg_enabled, s.course_walk ? 1 : 0, s.bike?.mode, canUseBikeGear(s) ? 1 : 0, canAdjustFreeTargetPower(s) ? 1 : 0].join('~') : '');
  let lastKey = null;
  paint();
  return {
    el: root,
    update(next) {
      snap = next;
      const key = keyOf(next) + (busy ? 'b' : '') + ctx.link;
      if (key === lastKey) {
        updateValues();
        return;
      }
      lastKey = key;
      paint();
    },
    dispose() {
      disposed = true;
      if (enableKeyboard) window.removeEventListener('keydown', onKey);
      clear(root);
    },
  };
}
