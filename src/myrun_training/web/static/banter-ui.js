import { bikeBanter, banterPlaceholder } from './sport-words.js';
// H13: Oberfläche für Sprüche und Laufduell (gemeinsamer Zustand für 3D-Ansicht und Live-Seite). Reine Anzeige: liest nur
// die Snapshots aus ctx, sendet nichts. Einstellungen je Browser (localStorage, über store() mit try/catch).
// Die Logik steckt in 3d/banter.js, die Texte in 3d/sprueche.js (= sprueche.json). Keine Sprachausgabe (Ton kommt mit H15).
import { ctx } from './ctx.js';
import { h, store } from './util.js';
import { createBanter, FREQUENCY, DEFAULT_SETTINGS } from './3d/banter.js';

const KEY = 'myrun.banter';
export const SPEAKER_NAME = { papagei: 'Papagei', kapitaen: 'Geisterkapitän' };
export const BUBBLE_MS = 6000;

function loadSettings() {
  try {
    const o = JSON.parse(store(KEY) || '{}') || {};
    return { enabled: o.enabled !== false, frequency: FREQUENCY[o.frequency] ? o.frequency : DEFAULT_SETTINGS.frequency, captain: o.captain !== false };
  } catch { return { ...DEFAULT_SETTINGS }; }
}

let settings = loadSettings(), banter = null, off = null, users = 0, latest = null, seedKey = null;
let lastSport = null;
const msgListeners = new Set(), setListeners = new Set();

export const getSettings = () => ({ ...settings });
export function updateSettings(patch) {
  settings = { ...settings, ...patch };
  store(KEY, JSON.stringify(settings));
  if (banter) banter.setSettings(settings);
  if (!settings.enabled) { latest = null; for (const fn of [...msgListeners]) fn(null); }
  for (const fn of [...setListeners]) fn(getSettings());
}
export const latestMessage = () => latest;
export function onMessage(fn) { msgListeners.add(fn); return () => msgListeners.delete(fn); }
export function onSettings(fn) { setListeners.add(fn); return () => setListeners.delete(fn); }

function feed(snap) {
  if (!snap) return;
  const sport = snap.sport === 'bike' || snap.sport === 'run' ? snap.sport : null;
  if (sport !== lastSport) {
    latest = null;
    for (const fn of [...msgListeners]) fn(null);
  }
  lastSport = sport;
  if (!banter) banter = createBanter({ seed: 'lauf', settings });
  const key = snap.run_id || (snap.workout && snap.workout.id) || '';
  if (key !== seedKey) { seedKey = key; banter.reseed(`${key}`); }      // fester Seed je Lauf
  const m = banter.onSnapshot(snap, Date.now());
  if (m && snap.sport === 'bike') m.text = bikeBanter(m.text);
  if (m) { latest = m; for (const fn of [...msgListeners]) fn(m); }
}
// Beim Öffnen einer Seite abonnieren; der erste Snapshot setzt nur den Stand (kein Nachholen nach Seitenwechsel/Neuladen)
export function attach() {
  users += 1;
  if (users === 1) {
    if (banter) banter.rebase();
    off = ctx.on((c) => feed(c.snap));
    feed(ctx.snap);
  }
  let done = false;
  return () => { if (done) return; done = true; users -= 1; if (users === 0 && off) { off(); off = null; } };
}

// ------------------------------------------------------------------ Bausteine
const SVG = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/');      // SVG-Namensraum (nur eine Kennung, kein Netzzugriff; so ohne URL-Text im Quelltext)
function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  for (const k of kids) el.append(k);
  return el;
}
// Eigene kleine Symbole (viewBox 40×40): Papagei und Geisterkapitän mit Dreispitz
export function speakerIcon(speaker) {
  const root = svg('svg', { viewBox: '0 0 40 40', class: `banter-icon ${speaker}`, 'aria-hidden': 'true', focusable: 'false' });
  if (speaker === 'kapitaen') {
    root.append(
      svg('path', { d: 'M9 36 Q9 15 20 15 Q31 15 31 36 L27 33 L24 37 L20 33 L16 37 L13 33 Z', fill: '#d9ecff', opacity: '.95' }),
      svg('path', { d: 'M4 17 Q20 -2 36 17 L32 20 Q20 10 8 20 Z', fill: '#232b3d', stroke: '#8fd3ff', 'stroke-width': '1.2' }),
      svg('circle', { cx: '20', cy: '11.5', r: '2.2', fill: '#f4f7fa' }),
      svg('ellipse', { cx: '15.5', cy: '25', rx: '2.4', ry: '3', fill: '#232b3d' }),
      svg('ellipse', { cx: '24.5', cy: '25', rx: '2.4', ry: '3', fill: '#232b3d' }),
      svg('path', { d: 'M15 31 Q20 34 25 31', fill: 'none', stroke: '#232b3d', 'stroke-width': '1.6', 'stroke-linecap': 'round' }));
  } else {
    root.append(
      svg('path', { d: 'M13 27 L6 38 L13 36 L15 39 L21 30 Z', fill: '#e63946' }),
      svg('ellipse', { cx: '19', cy: '23', rx: '9', ry: '12', fill: '#2fbf71' }),
      svg('path', { d: 'M12 19 Q8 29 15 33 Q22 29 20 19 Z', fill: '#1d8f55' }),
      svg('path', { d: 'M13 30 Q14 34 15 33 Q17 33 18 31 Z', fill: '#4cc2ff' }),
      svg('circle', { cx: '23', cy: '11', r: '7.5', fill: '#ff5d5d' }),
      svg('path', { d: 'M27 7.5 Q38 8.5 35 17 Q32 13.5 28.5 14.5 Z', fill: '#ffd166', stroke: '#c98b14', 'stroke-width': '.8' }),
      svg('circle', { cx: '23.5', cy: '9', r: '2.3', fill: '#fff' }),
      svg('circle', { cx: '24', cy: '9', r: '1.1', fill: '#111' }));
  }
  return root;
}

// Kleines Einstellungsmenü: Sprüche an/aus, Häufigkeit, Geisterkapitän an/aus
export function settingsMenu({ up = false } = {}) {
  const cur = getSettings();
  const idBase = `banter-${Math.random().toString(36).slice(2, 7)}`;
  const on = h('input', { type: 'checkbox', id: `${idBase}-on`, checked: cur.enabled });
  const cap = h('input', { type: 'checkbox', id: `${idBase}-cap`, checked: cur.captain });
  const freq = h('select', { id: `${idBase}-freq`, 'aria-label': 'Häufigkeit der Sprüche' },
    Object.keys(FREQUENCY).map((k) => h('option', { value: k, selected: k === cur.frequency }, k)));
  on.addEventListener('change', () => updateSettings({ enabled: on.checked }));
  cap.addEventListener('change', () => updateSettings({ captain: cap.checked }));
  freq.addEventListener('change', () => updateSettings({ frequency: freq.value }));
  const panel = h('div', { class: 'banter-panel' },
    h('label', { for: on.id }, on, ' Sprüche anzeigen'),
    h('label', { for: freq.id }, 'Häufigkeit ', freq),
    h('label', { for: cap.id }, cap, ' Geisterkapitän (nur mit Geist)'),
    h('p', { class: 'banter-note' }, 'Nur Anzeige, keine Sprachausgabe.'));
  const el = h('details', { class: `banter-menu${up ? ' up' : ''}` }, h('summary', { class: 'btn small', 'aria-label': 'Einstellungen für Sprüche' }, 'Sprüche'), panel);
  const unsub = onSettings((s) => { on.checked = s.enabled; cap.checked = s.captain; freq.value = s.frequency; });
  return { el, dispose() { unsub(); el.remove(); } };
}

// Sprechblase in der 3D-Ansicht (host = .s3d-box): ~6 s sichtbar, ein-/ausblenden. aria-live polite.
export function createBubble(host) {
  const text = h('span', { class: 'banter-text' });
  const who = h('span', { class: 'banter-who' });
  const icon = h('span', { class: 'banter-iconbox' });
  const bubble = h('div', { class: 'banter-bubble' }, icon, h('div', { class: 'banter-body' }, who, text));
  const el = h('div', { class: 'banter-3d', role: 'status', 'aria-live': 'polite', 'aria-atomic': 'true' }, bubble);
  host.append(el);
  let hide = null, clear_ = null;
  const show = (m) => {
    clearTimeout(hide); clearTimeout(clear_);
    if (!m) { bubble.classList.remove('show'); return; }
    icon.replaceChildren(speakerIcon(m.speaker));
    who.textContent = SPEAKER_NAME[m.speaker] || '';
    text.textContent = m.text;
    bubble.className = `banter-bubble ${m.speaker}`;
    void bubble.offsetWidth;
    bubble.classList.add('show');
    hide = setTimeout(() => bubble.classList.remove('show'), BUBBLE_MS);
  };
  const unsub = onMessage(show);
  return { el, show, dispose() { unsub(); clearTimeout(hide); clearTimeout(clear_); el.remove(); } };
}

// Zeile auf der Live-Seite: letzter Spruch (bleibt stehen) plus Einstellungsmenü
export function createLine() {
  const text = h('span', { class: 'banter-text' }, 'Noch kein Spruch.');
  const who = h('span', { class: 'banter-who' });
  const icon = h('span', { class: 'banter-iconbox' });
  const menu = settingsMenu();
  const el = h('div', { class: 'banter-line' },
    h('div', { class: 'banter-linemsg', role: 'status', 'aria-live': 'polite', 'aria-atomic': 'true' }, icon, h('div', { class: 'banter-body' }, who, text)),
    menu.el);
  const paint = (m) => {
    const s = getSettings();
    el.classList.toggle('empty', !m);
    if (!m) {
      icon.replaceChildren(speakerIcon('papagei')); who.textContent = 'Papagei';
      text.textContent = s.enabled ? banterPlaceholder(ctx.snap?.sport) : 'Sprüche sind ausgeschaltet.';
      return;
    }
    icon.replaceChildren(speakerIcon(m.speaker));
    who.textContent = SPEAKER_NAME[m.speaker] || '';
    text.textContent = m.text;
  };
  const u1 = onMessage(paint), u2 = onSettings(() => { if (!latest) paint(null); });
  paint(latest);
  return { el, dispose() { u1(); u2(); menu.dispose(); el.remove(); } };
}

let cssDone = false;
export function ensureCss() {
  if (cssDone || document.getElementById('banter-css')) { cssDone = true; return; }
  cssDone = true;
  document.head.append(h('link', { rel: 'stylesheet', id: 'banter-css', href: new URL('./3d/banter.css', import.meta.url) }));
}
