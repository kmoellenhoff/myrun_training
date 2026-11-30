// H15: Oberfläche und Verdrahtung für Klang (klang.js): eine Instanz für die ganze Oberfläche (Live- und 3D-Seite), Menü „Klang“,
// Einstellungen je Browser (localStorage über store() mit try/catch), Vorlesen über speechSynthesis (nur Sprüche aus H13).
// Reine Ausgabe: liest Snapshots aus ctx, sendet nichts. Der Alarmton (sound.js) hat immer Vorrang (siehe klang.js).
import { ctx } from './ctx.js';
import { sound } from './sound.js';
import { h, store } from './util.js';
import { createKlang, normalizeSettings, DEFAULTS } from './klang.js';
import { onMessage, ensureCss as ensureBanterCss } from './banter-ui.js';

const KEY = 'myrun.klang';
let klang = null, started = false, lastSnap = null;
let settings = load();
const setListeners = new Set();

function load() {
  try { return normalizeSettings(JSON.parse(store(KEY) || '{}')); } catch { return normalizeSettings(DEFAULTS); }
}
export const getSettings = () => ({ ...settings });
export function updateSettings(patch) {
  settings = normalizeSettings({ ...settings, ...patch });
  store(KEY, JSON.stringify(settings));
  if (klang) klang.setSettings(settings);
  for (const fn of [...setListeners]) fn(getSettings());
}
export function onSettings(fn) { setListeners.add(fn); return () => setListeners.delete(fn); }

// Vorlesen: deutsche Stimme, falls vorhanden; sonst still
const speechAdapter = {
  speak(text, volume) {
    const ss = typeof window !== 'undefined' ? window.speechSynthesis : null;
    if (!ss || typeof SpeechSynthesisUtterance === 'undefined') return false;
    const voice = (ss.getVoices ? ss.getVoices() : []).find((v) => /^de([-_]|$)/i.test(v.lang || ''));
    if (!voice) return false;
    ss.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice; u.lang = voice.lang; u.volume = volume; u.rate = 1;
    ss.speak(u);
    return true;
  },
  cancel() { const ss = typeof window !== 'undefined' ? window.speechSynthesis : null; if (ss) ss.cancel(); },
};

// Warum ist es gerade still? 'ok' | 'alarm' | 'muted' | 'locked'
export function status() {
  if (sound.alarmActive) return 'alarm';
  if (sound.muted) return 'muted';
  return sound.unlocked ? 'ok' : 'locked';
}
const STATUS_TEXT = {
  ok: '', alarm: 'Stumm: Alarm aktiv (der Alarmton hat Vorrang).', muted: 'Stumm: „Ton aus“ ist eingestellt (oben im Kopf).',
  locked: 'Ton noch nicht freigeschaltet – den Bildschirm einmal berühren.',
};

// Einmal beim Start der Oberfläche (app.js) aufrufen
export function initKlang() {
  if (klang) return klang;
  klang = createKlang({ audio: () => sound.audioContext, muted: () => sound.muted, alarm: () => sound.alarmActive, speech: speechAdapter, settings });
  const feed = (c) => {
    if (c.link !== 'up') { klang.rebase(); lastSnap = null; klang.tick(); return; }         // nach Verbindungsverlust nie nachholen
    if (c.snap && c.snap !== lastSnap) { lastSnap = c.snap; klang.onSnapshot(c.snap); } else klang.tick();
  };
  ctx.on(feed);
  onMessage((m) => {                                  // nur Sprüche, die H13 ohnehin anzeigt
    if (!m || !m.text) return;
    if (m.speaker === 'papagei') klang.squawk();
    klang.speak(m.text);
  });
  if (!started) { started = true; setInterval(() => klang.tick(), 120); }
  try { window.__myrunKlang = { debug: () => klang.debug() }; } catch { /* egal */ }
  return klang;
}
export const setView3d = (v) => { if (klang) klang.setView3d(v); };
export const playProbe = () => { sound.unlock(); if (klang) klang.probe(); };

let cssDone = false;
export function ensureKlangCss() {
  if (cssDone || document.getElementById('klang-css')) { cssDone = true; return; }
  cssDone = true;
  document.head.append(h('link', { rel: 'stylesheet', id: 'klang-css', href: new URL('./klang.css', import.meta.url) }));
}

// Menü „Klang“ (wie „Sprüche“): Lautstärke, Musik, Signale, Vorlesen, Probe hören
export function klangMenu({ up = false } = {}) {
  ensureKlangCss(); ensureBanterCss();
  const cur = getSettings();
  const base = `klang-${Math.random().toString(36).slice(2, 7)}`;
  const vol = h('input', { type: 'range', min: '0', max: '100', step: '5', id: `${base}-vol`, value: String(cur.volume), 'aria-label': 'Lautstärke Klang' });
  const volTxt = h('span', { class: 'klang-vol', text: `${cur.volume} %` });
  const box = (id, label, on) => { const i = h('input', { type: 'checkbox', id: `${base}-${id}`, checked: on }); return { i, l: h('label', { for: i.id }, i, ` ${label}`) }; };
  const music = box('music', 'Musik', cur.music), sig = box('sig', 'Signale (Kanone, Glocke, Kilometer, Ziel)', cur.signals);
  const speech = box('speech', 'Sprüche vorlesen', cur.speech), cannon = box('cannon', 'Kanone auch beim Intervallwechsel', cur.cannonOnInterval);
  const stat = h('p', { class: 'banter-note klang-status', role: 'status', 'aria-live': 'polite' });
  const test = h('button', { type: 'button', class: 'btn small', onclick: () => { playProbe(); paintStatus(); } }, 'Probe hören');
  vol.addEventListener('input', () => { volTxt.textContent = `${vol.value} %`; updateSettings({ volume: Number(vol.value) }); });
  music.i.addEventListener('change', () => updateSettings({ music: music.i.checked }));
  sig.i.addEventListener('change', () => updateSettings({ signals: sig.i.checked }));
  speech.i.addEventListener('change', () => updateSettings({ speech: speech.i.checked }));
  cannon.i.addEventListener('change', () => updateSettings({ cannonOnInterval: cannon.i.checked }));
  const panel = h('div', { class: 'banter-panel klang-panel' },
    h('label', { for: vol.id, class: 'klang-volrow' }, 'Lautstärke ', vol, volTxt),
    music.l, sig.l, cannon.l, speech.l, test, stat,
    h('p', { class: 'banter-note' }, 'Klänge werden im Browser erzeugt. Alarm und „Ton aus“ haben Vorrang; der Klang bleibt leiser als der Alarmton.'));
  const el = h('details', { class: `banter-menu klang-menu${up ? ' up' : ''}` }, h('summary', { class: 'btn small', 'aria-label': 'Einstellungen für Klang' }, 'Klang'), panel);
  function paintStatus() { stat.textContent = STATUS_TEXT[status()]; stat.hidden = status() === 'ok'; }
  const unsub = onSettings((s) => { vol.value = String(s.volume); volTxt.textContent = `${s.volume} %`; music.i.checked = s.music; sig.i.checked = s.signals; speech.i.checked = s.speech; cannon.i.checked = s.cannonOnInterval; });
  const timer = setInterval(() => { if (el.open) paintStatus(); }, 500);
  el.addEventListener('toggle', paintStatus);
  paintStatus();
  return { el, dispose() { unsub(); clearInterval(timer); el.remove(); } };
}
