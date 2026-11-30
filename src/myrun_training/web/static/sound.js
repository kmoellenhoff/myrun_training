// Warnton per Web Audio. Der AudioContext wird erst nach der ersten Berührung freigeschaltet (Browserregel).
import { store } from './util.js';

let ac = null;
let muted = store('myrun.mute') === '1';
let timer = null;
let seen = new Set();
let wantAlarm = false;
const noticed = new Set();

export const sound = {
  get muted() { return muted; },
  get unlocked() { return !!ac && ac.state === 'running'; },
  // H15 (nur lesend): Alarm aktiv? und der freigeschaltete AudioContext. Die Alarmlogik bleibt unverändert.
  get alarmActive() { return wantAlarm; },
  get audioContext() { return ac; },
  setMuted(v) { muted = v; store('myrun.mute', v ? '1' : '0'); if (v) stopLoop(); else if (wantAlarm) startLoop(); },
  unlock() {
    try {
      if (!ac) { const C = window.AudioContext || window.webkitAudioContext; if (C) ac = new C(); }
      if (ac && ac.state !== 'running') ac.resume();
    } catch (e) { /* kein Ton möglich */ }
  },
  // keys: Menge eindeutiger Kennungen aller aktiven kritischen Alarme
  update(keys) {
    const fresh = [...keys].filter((k) => !seen.has(k));
    seen = new Set(keys);
    wantAlarm = keys.size > 0;
    if (!wantAlarm) { stopLoop(); return; }
    if (fresh.length && !muted) beep();
    if (!muted) startLoop();
  },
  // Kurzer Ton genau einmal je neuer Meldung (Warnungen ohne Dauerton)
  notice(keys) {
    const fresh = keys.filter((k) => !noticed.has(k));
    for (const k of fresh) noticed.add(k);
    if (fresh.length && !muted) beep();
  },
  test() { this.unlock(); beep(); },
};

function beep() {
  if (!ac || ac.state !== 'running') return;
  const t0 = ac.currentTime;
  [[880, 0], [660, 0.22], [880, 0.44]].forEach(([f, dt]) => {
    const o = ac.createOscillator(), g = ac.createGain();
    o.type = 'square'; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t0 + dt);
    g.gain.exponentialRampToValueAtTime(0.25, t0 + dt + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dt + 0.2);
    o.connect(g); g.connect(ac.destination);
    o.start(t0 + dt); o.stop(t0 + dt + 0.22);
  });
  try { if (navigator.vibrate) navigator.vibrate([200, 100, 200]); } catch (e) { /* egal */ }
}

function startLoop() { if (!timer) timer = setInterval(() => { if (!muted) beep(); }, 2000); }
function stopLoop() { if (timer) { clearInterval(timer); timer = null; } }

for (const ev of ['pointerdown', 'touchstart', 'keydown', 'click']) {
  window.addEventListener(ev, () => sound.unlock(), { passive: true });
}
