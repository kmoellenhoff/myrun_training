// H15: Klang (Signale, adaptive Musik, Vorlesen). Reine Ausgabe: liest nur Snapshots, sendet nichts, keine Audiodateien.
// Alle Klänge werden hier mit Web Audio synthetisiert (Kanone, Schiffsglocke, Glasen, Fanfare, Jubel, Papageienkrächzen)
// und die Musik ist eine eigene generative Seemanns-Stimmung (feste Tonart, feste Akkordfolge, Melodiebausteine mit festem
// Seed). Es werden keine bekannten Melodien nachgebildet.
//
// SICHERHEIT: Der Alarmton (sound.js) hat immer Vorrang. `createKlang` bekommt drei Rückrufe (audio, muted, alarm); sobald
// ein kritischer Alarm aktiv ist, „Ton aus“ gilt oder der AudioContext nicht läuft, wird der Master-Gain SOFORT auf 0 gesetzt,
// die Musik angehalten und das Vorlesen abgebrochen. Die Lautstärke ist über MAX_OUT fest unter dem Alarmton (0,25) gedeckelt.
//
// Stimmungen: Seemanns-Stimmung (Standard), Vulkaninsel (dunkel), Lagunen-Atoll (entspannte Chillout-/Elektro-Musik: weiche Pads, warmer
// Bass, ruhiger Beat um 90 bis 100 BPM, Wellenrauschen; ebenfalls generativ aus eigenen Klangbausteinen), Nebelinsel („Nebel“: Chillout in
// E-Moll, ruhiger und dunkler als das Atoll – tiefe Pads mit Hall, gedämpfter Beat um 80 bis 90 BPM, Nachtwind und eine ferne Glocke).
//
// Reine Logik (zum Testen exportiert): normalizeSettings, moodFor, createTriggers, isStadium, isVolcano, isLagoon, isFog, mulberry32; Controller: createKlang.
import { kmCrossed } from './3d/stadium_fun.js';

export const MAX_OUT = 0.12;             // Obergrenze des Master-Gains (bei 100 %); der Alarmton schwingt mit 0,25 pro Stimme
export const ALARM_PEAK = 0.25;          // nur zum Vergleich (Wert aus sound.js beep())
export const MUSIC_BUS_MAX = 0.8;        // Musik höchstens so laut relativ zum Master (Signale bis 1,0)
export const DEFAULTS = Object.freeze({ volume: 50, music: false, signals: true, speech: false, cannonOnInterval: false });
export const ACTIVE_RUN = ['starting', 'running', 'resuming'];        // Zustände, in denen Musik/Signale auslösen dürfen
const ACTIVE = ['starting', 'running', 'pausing', 'paused', 'resuming', 'connection_lost', 'listen_only'];
export const SEED = 20261130;
export const SPEECH_MAX_WAIT_S = 8;      // wartendes Vorlesen verfällt nach so vielen Sekunden Audiozeit

export function normalizeSettings(o) {
  const s = o && typeof o === 'object' ? o : {};
  const v = Number(s.volume);
  return {
    volume: Number.isFinite(v) ? Math.max(0, Math.min(100, Math.round(v))) : DEFAULTS.volume,
    music: s.music === true,
    signals: s.signals !== false,
    speech: s.speech === true,
    cannonOnInterval: s.cannonOnInterval === true,
  };
}

export function mulberry32(a) {
  return function rnd() {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

// Stadion: eigener Kurs „track_400“ oder die Stadionkanten auf der Insel (wie 3d/banter.js)
export const isStadium = (snap) => {
  const sc = snap && snap.scene3d;
  return !!sc && (sc.kind === 'track_400' || (typeof sc.edge_id === 'string' && /^stadion_/.test(sc.edge_id)));
};

// H16b: Vulkaninsel (Kurs `vulkaninsel`, auch „folgt Band“): dunklere Stimmung (phrygisch, tiefer Grundton, Bordun, Donnergrollen)
export const isVolcano = (snap) => {
  const sc = snap && snap.scene3d;
  return !!sc && typeof sc.course_id === 'string' && /^vulkaninsel(_follow)?(_archipel)?$/.test(sc.course_id);
};

// Lagunen-Atoll (Kurs `lagunen_atoll`, auch „folgt Band“ und als Archipel-Kurs): entspannte Chillout-Stimmung
export const isLagoon = (snap) => {
  const sc = snap && snap.scene3d;
  return !!sc && typeof sc.course_id === 'string' && /^lagunen_atoll(_follow)?(_archipel)?$/.test(sc.course_id);
};

// Nebelinsel (Kurs `nebelinsel`, auch „folgt Band“ und als Archipel-Kurs): Chillout-Stimmung „Nebel“
export const isFog = (snap) => {
  const sc = snap && snap.scene3d;
  return !!sc && typeof sc.course_id === 'string' && /^nebelinsel(_follow)?(_archipel)?$/.test(sc.course_id);
};

// ------------------------------------------------------------------ Stimmung der Musik je Abschnitt
// Rückgabe { mode: 'off' | 'calm' | 'drive', bpm, high }. Aus bei Pause/Verbindungsverlust/Ende; ruhig bei Einlaufen/Erholung
// (Soll-Tempo klar unter dem Höchsttempo des Trainings oder unter 5 km/h); treibend sonst, höheres Tempo → schneller.
export function moodFor(snap) {
  const m = baseMood(snap);
  if (m.mode === 'off') return m;
  if (isLagoon(snap)) {          // Atoll: Chillout um 90–94 BPM; im Intervall (treibend) leicht lebhafter, höchstens 104 BPM
    const kmh = snap.current_step && snap.current_step.target_speed && Number.isFinite(snap.current_step.target_speed.kmh) ? snap.current_step.target_speed.kmh : 4;
    return { ...m, lagoon: true, bpm: m.mode === 'drive' ? Math.round(96 + 8 * clamp((kmh - 4) / 10, 0, 1)) : Math.round(88 + 4 * clamp((kmh - 2) / 6, 0, 1)) };
  }
  if (isFog(snap)) {          // Nebel: Chillout um 80–83 BPM, im Intervall (treibend) etwas lebhafter, höchstens 90 BPM
    const kmh = snap.current_step && snap.current_step.target_speed && Number.isFinite(snap.current_step.target_speed.kmh) ? snap.current_step.target_speed.kmh : 4;
    return { ...m, fog: true, bpm: m.mode === 'drive' ? Math.round(85 + 5 * clamp((kmh - 4) / 10, 0, 1)) : Math.round(80 + 3 * clamp((kmh - 2) / 6, 0, 1)) };
  }
  return isVolcano(snap) ? { ...m, volcano: true } : m;
}
function baseMood(snap) {
  const off = { mode: 'off', bpm: 0, high: false };
  if (!snap || !ACTIVE_RUN.includes(snap.state)) return off;
  const cs = snap.current_step;
  const kmh = cs && cs.target_speed && Number.isFinite(cs.target_speed.kmh) ? cs.target_speed.kmh : null;
  let maxKmh = null;
  for (const p of Array.isArray(snap.profile) ? snap.profile : []) {
    for (const v of [p && p[2], p && p[3]]) if (Number.isFinite(v)) maxKmh = maxKmh === null ? v : Math.max(maxKmh, v);
  }
  if (kmh === null) return { mode: 'calm', bpm: 66, high: false };
  const rel = maxKmh && maxKmh > 0 ? kmh / maxKmh : 1;
  if (kmh < 5 || rel < 0.8) return { mode: 'calm', bpm: Math.round(66 + 12 * clamp((kmh - 2) / 6, 0, 1)), high: false };
  return { mode: 'drive', bpm: Math.round(84 + 36 * clamp((kmh - 4) / 10, 0, 1)), high: kmh >= 11 };
}

// ------------------------------------------------------------------ Auslöser aus Snapshot-Folgen
// Rückgabe je Snapshot: Liste { type: 'cannon' | 'bell' | 'km' | 'finish' | 'ferry', n? }. Der erste Snapshot (Neuladen, Seitenwechsel,
// Wiederverbindung nach `rebase()`) setzt nur den Stand: es wird nie nachgeholt.
export function createTriggers() {
  let prev = null, sawActive = false;
  return {
    rebase() { prev = null; sawActive = false; },
    onSnapshot(snap) {
      if (!snap || typeof snap.state !== 'string') return [];
      const cur = {
        state: snap.state,
        step: Number.isFinite(snap.step_index) ? snap.step_index : 0,
        count: Number.isFinite(snap.step_count) ? snap.step_count : 0,
        dist: Number.isFinite(snap.distance_m) ? snap.distance_m : null,
        ferry: !!(snap.scene3d && snap.scene3d.transfer),      // H16a: Überfahrt läuft
        bridge: !!(snap.scene3d && snap.scene3d.transfer && snap.scene3d.transfer.style === 'bridge'),      // Brücke (Lagunen-Atoll)
        lantern: !!(snap.scene3d && snap.scene3d.transfer && snap.scene3d.transfer.style === 'lantern'),      // Nebelboot (Nebelinsel)
      };
      const out = [];
      if (prev) {
        const live = ACTIVE_RUN.includes(cur.state) && ACTIVE_RUN.includes(prev.state);
        if (ACTIVE_RUN.includes(cur.state) && prev.step === 0 && cur.step === 1) out.push({ type: 'cannon' });
        else if (live && prev.step > 0 && cur.step > prev.step) out.push({ type: 'bell', n: cur.step >= cur.count && cur.count > 1 ? 3 : 2 });
        if (cur.ferry && !prev.ferry && ACTIVE_RUN.includes(cur.state)) out.push({ type: 'ferry', bridge: cur.bridge, ...(cur.lantern ? { lantern: true } : {}) });      // H16a: Leinen los (Brücke: Windspiel, Nebelboot: tiefe Glocke)
        if (cur.state === 'running' && prev.state === 'running' && kmCrossed(prev.dist, cur.dist)) out.push({ type: 'km' });
        if (sawActive && cur.state === 'finished' && snap.outcome === 'finished') { out.push({ type: 'finish' }); sawActive = false; }
      }
      if (ACTIVE.includes(cur.state)) sawActive = true;
      else if (cur.state !== 'finishing' && cur.state !== 'finished') sawActive = false;
      prev = cur;
      return out;
    },
  };
}

// ------------------------------------------------------------------ Musik: feste Tonart (D-dorisch), feste Akkordfolge
const SCALE = [0, 2, 3, 5, 7, 9, 10];                       // dorisch ab D
const D2 = 73.416;                                            // Hz
export const PROGRESSION = Object.freeze([[0, 'm'], [0, 'm'], [-2, 'M'], [0, 'm'], [0, 'm'], [5, 'M'], [-2, 'M'], [0, 'm']]);
const CHORD = { m: [0, 3, 7], M: [0, 4, 7] };
// Melodiebausteine: [Achtel im Takt (0–5), Stufe in der Skala (0–9, über zwei Oktaven), Länge in Achteln]
export const MOTIFS = Object.freeze([
  [[0, 4, 2], [2, 6, 1], [3, 5, 2], [5, 3, 1]],
  [[0, 2, 1], [1, 4, 1], [2, 5, 2], [4, 4, 2]],
  [[0, 6, 3], [3, 4, 1], [4, 2, 2]],
  [[0, 5, 2], [2, 3, 1], [3, 5, 1], [4, 7, 2]],
  [[1, 4, 2], [3, 2, 1], [4, 3, 1], [5, 4, 1]],
  [[0, 3, 2], [2, 5, 2], [4, 6, 1], [5, 7, 1]],
]);
const SCALE_VOLCANO = [0, 1, 3, 5, 7, 8, 10];                // H16b: phrygisch ab D (dunkler)
// Lagunen-Atoll: A-Moll-Pentatonik, Akkordfolge (Grundton relativ zu A2, Töne) über 8 Takte; Melodiebausteine [Achtel 0–7, Stufe 0–9, Länge]
const A2 = 110;
const PENTA = [0, 3, 5, 7, 10];
const lagoonNote = (st) => A2 * Math.pow(2, st / 12);
export const LAGOON_PROGRESSION = Object.freeze([
  [0, [0, 3, 7, 10, 14]], [0, [0, 3, 7, 10, 14]], [-4, [0, 4, 7, 11, 14]], [-4, [0, 4, 7, 11, 14]],
  [3, [0, 4, 7, 11, 14]], [-2, [0, 4, 7, 9, 14]], [-4, [0, 4, 7, 11, 14]], [-5, [0, 3, 7, 10]],
]);
export const LAGOON_MOTIFS = Object.freeze([
  [[0, 5, 2], [3, 4, 1], [4, 3, 3]],
  [[1, 3, 2], [3, 5, 1], [5, 4, 2]],
  [[0, 6, 3], [4, 5, 1], [5, 3, 3]],
  [[0, 4, 1], [2, 5, 1], [3, 7, 2], [6, 5, 2]],
  [[2, 3, 2], [4, 4, 1], [5, 6, 3]],
  [[0, 7, 2], [3, 5, 2], [6, 4, 2]],
]);
// Nebelinsel: E-Moll (Grundton E2), Akkordfolge (Grundton in Halbtönen relativ zu E2, Töne über dem Grundton) über 8 Takte; Melodiebausteine
// [Achtel 0–7, Stufe 0–9 der Moll-Pentatonik, Länge in Achteln] – spärlich und tief
const E2 = 82.407;
const FOG_PENTA = [0, 3, 5, 7, 10];
const fogNote = (st) => E2 * Math.pow(2, st / 12);
export const FOG_PROGRESSION = Object.freeze([
  [0, [0, 3, 7, 10, 14]], [0, [0, 3, 7, 10, 14]], [-4, [0, 4, 7, 11, 14]], [-4, [0, 4, 7, 11, 14]],
  [5, [0, 3, 7, 10, 14]], [-2, [0, 2, 7, 14]], [-4, [0, 4, 7, 11]], [-5, [0, 3, 7, 10]],
]);
export const FOG_MOTIFS = Object.freeze([
  [[0, 4, 3], [4, 3, 3]],
  [[2, 5, 2], [5, 3, 2], [7, 2, 1]],
  [[0, 3, 4], [5, 4, 2]],
  [[1, 6, 2], [4, 5, 2], [6, 3, 2]],
  [[3, 4, 3], [6, 2, 2]],
]);
const semi = (root, st) => D2 * Math.pow(2, (root + st) / 12);

export function createKlang({ audio, muted = () => false, alarm = () => false, speech = null, settings = DEFAULTS, log = null } = {}) {
  let cfg = normalizeSettings(settings);
  const triggers = createTriggers();
  const rnd = mulberry32(SEED);
  const stats = { cannon: 0, bell: 0, bell_strokes: 0, km: 0, finish: 0, cheer: 0, squawk: 0, probe: 0, music_bars: 0, speak: 0, speak_cancel: 0, suppressed: 0 };
  const events = [];
  let bus = null, view3d = false, mood = { mode: 'off', bpm: 0, high: false }, demoUntil = 0;
  let nextBar = 0, barIdx = 0, tempo = 84, musicFadeEnd = 0;
  let busyUntil = 0, pending = null, speakingUntil = 0, lastAllowed = false, noise = null;

  const ac = () => { try { return audio() || null; } catch { return null; } };
  const allowed = () => { const a = ac(); return !!a && a.state === 'running' && !muted() && !alarm(); };
  const record = (type, extra) => { stats[type] = (stats[type] || 0) + 1; events.push({ type, ...extra }); if (events.length > 60) events.shift(); if (log) log(type, extra); };

  // ---- Bus: Master (Obergrenze) → Ziel; darunter Signale (mit Echo) und Musik (Stimmen)
  function ensureBus() {
    const a = ac();
    if (!a) return null;
    if (bus && bus.ac === a) return bus;
    const master = a.createGain(); master.gain.value = 0; master.connect(a.destination);
    const sig = a.createGain(); sig.gain.value = 1; sig.connect(master);
    const echo = a.createDelay(0.5); echo.delayTime.value = 0.14;
    const fb = a.createGain(); fb.gain.value = 0.28;
    const wet = a.createGain(); wet.gain.value = 0.35;
    echo.connect(fb); fb.connect(echo); echo.connect(wet); wet.connect(sig);
    const mus = a.createGain(); mus.gain.value = 0; mus.connect(master);
    const voices = {};
    for (const k of ['bass', 'chord', 'mel', 'drum']) { const g = a.createGain(); g.gain.value = 0; g.connect(mus); voices[k] = g; }
    // Hall für die Nebel-Stimmung: zwei gegenläufig rückgekoppelte Verzögerungen (dunkel gefiltert) – gibt den Pads und Glocken Raum
    const hallIn = a.createGain(); hallIn.gain.value = 1;
    const hallLp = a.createBiquadFilter(); hallLp.type = 'lowpass'; hallLp.frequency.value = 1700;
    const d1 = a.createDelay(1.0), d2 = a.createDelay(1.0); d1.delayTime.value = 0.31; d2.delayTime.value = 0.47;
    const f1 = a.createGain(), f2 = a.createGain(), hallOut = a.createGain(); f1.gain.value = 0.52; f2.gain.value = 0.46; hallOut.gain.value = 0.5;
    hallIn.connect(hallLp); hallLp.connect(d1); d1.connect(f1); f1.connect(d2); d2.connect(f2); f2.connect(d1); d1.connect(hallOut); d2.connect(hallOut); hallOut.connect(mus);
    bus = { ac: a, master, sig, echo, mus, voices, hall: { in: hallIn } };
    return bus;
  }
  const targetMaster = () => (cfg.volume / 100) * MAX_OUT;

  // Wird bei jedem Takt, jedem Snapshot und bei jeder Einstellungsänderung aufgerufen. Bei Alarm/„Ton aus“ sofort stumm.
  function applyGate() {
    const ok = allowed();
    const b = ac() ? ensureBus() : null;
    if (b) {
      const g = b.master.gain, t = b.ac.currentTime;
      if (g.cancelScheduledValues) g.cancelScheduledValues(t);
      if (ok) g.setValueAtTime(targetMaster(), t); else g.setValueAtTime(0, t);
      g.value = ok ? targetMaster() : 0;
    }
    if (!ok) {
      const a = ac();
      if ((pending || (a && a.currentTime < speakingUntil) || lastAllowed) && speech) { try { speech.cancel(); } catch { /* egal */ } stats.speak_cancel += 1; }
      pending = null; speakingUntil = 0;
      musicFadeEnd = 0;
    }
    lastAllowed = ok;
    return ok;
  }

  // ---- Bausteine der Synthese
  function noiseBuf(a) {
    if (noise && noise.ac === a) return noise.buf;
    const n = Math.floor(a.sampleRate * 1.5), buf = a.createBuffer(1, n, a.sampleRate), d = buf.getChannelData(0), r = mulberry32(7);
    for (let i = 0; i < n; i++) d[i] = r() * 2 - 1;
    noise = { ac: a, buf };
    return buf;
  }
  const env = (g, t, peak, atk, dec) => {
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(Math.max(0.0002, peak), t + atk);
    g.gain.exponentialRampToValueAtTime(0.0001, t + atk + dec);
  };
  function tone(b, dest, type, f, t, dur, peak, atk = 0.01) {
    const a = b.ac, o = a.createOscillator(), g = a.createGain();
    o.type = type; o.frequency.setValueAtTime(f, t);
    env(g, t, peak, atk, dur);
    o.connect(g); g.connect(dest);
    o.start(t); o.stop(t + atk + dur + 0.05);
    return { o, g };
  }
  function noiseHit(b, dest, t, dur, peak, { type = 'lowpass', f0 = 800, f1 = 200, q = 0.7 } = {}) {
    const a = b.ac, s = a.createBufferSource(), fl = a.createBiquadFilter(), g = a.createGain();
    s.buffer = noiseBuf(a); fl.type = type; fl.Q.value = q;
    fl.frequency.setValueAtTime(f0, t); fl.frequency.exponentialRampToValueAtTime(Math.max(20, f1), t + dur);
    env(g, t, peak, 0.005, dur);
    s.connect(fl); fl.connect(g); g.connect(dest);
    s.start(t); s.stop(t + dur + 0.05);
  }

  function cannonAt(b, t) {
    noiseHit(b, b.sig, t, 0.6, 0.9, { f0: 520, f1: 70 });
    const { o } = tone(b, b.sig, 'sine', 120, t, 0.5, 0.9, 0.004);
    o.frequency.exponentialRampToValueAtTime(34, t + 0.4);
    return t + 0.7;
  }
  // Additive Glocke mit unharmonischen Teiltönen; Glasen = ein heller Schlag
  function bellAt(b, t, f, peak, decay) {
    [[1, 1], [2.32, 0.55], [3.9, 0.35], [5.4, 0.2]].forEach(([r, k]) => {
      const x = tone(b, b.sig, 'sine', f * r, t, decay / (0.6 + r * 0.4), peak * k, 0.004);
      x.g.connect(b.echo);
    });
    return t + decay;
  }
  function fanfareAt(b, t) {
    const seq = [[293.66, 0, 0.16], [440, 0.17, 0.16], [587.33, 0.34, 0.16], [698.46, 0.52, 0.8], [880, 0.52, 0.8], [587.33, 0.52, 0.8]];
    for (const [f, dt, d] of seq) {
      const a = b.ac, o = a.createOscillator(), fl = a.createBiquadFilter(), g = a.createGain();
      o.type = 'sawtooth'; o.frequency.value = f; fl.type = 'lowpass'; fl.frequency.value = 1800;
      env(g, t + dt, 0.28, 0.03, d);
      o.connect(fl); fl.connect(g); g.connect(b.sig); g.connect(b.echo);
      o.start(t + dt); o.stop(t + dt + d + 0.1);
    }
    return t + 1.5;
  }
  function cheerAt(b, t) {
    const a = b.ac, s = a.createBufferSource(), fl = a.createBiquadFilter(), g = a.createGain();
    s.buffer = noiseBuf(a); s.loop = true; fl.type = 'bandpass'; fl.frequency.value = 1300; fl.Q.value = 0.5;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.55, t + 1.0);
    g.gain.setTargetAtTime(0.3, t + 1.1, 0.4);
    g.gain.setTargetAtTime(0.0001, t + 2.0, 0.5);
    s.connect(fl); fl.connect(g); g.connect(b.sig);
    s.start(t); s.stop(t + 3.6);
    return t + 3.6;
  }
  function squawkAt(b, t) {
    for (const dt of [0, 0.3]) {
      const a = b.ac, o = a.createOscillator(), fl = a.createBiquadFilter(), g = a.createGain();
      o.type = 'sawtooth'; o.frequency.setValueAtTime(900, t + dt);
      o.frequency.exponentialRampToValueAtTime(1500, t + dt + 0.08); o.frequency.exponentialRampToValueAtTime(650, t + dt + 0.24);
      fl.type = 'bandpass'; fl.frequency.value = 1500; fl.Q.value = 1.2;
      env(g, t + dt, 0.35, 0.02, 0.22);
      o.connect(fl); fl.connect(g); g.connect(b.sig);
      o.start(t + dt); o.stop(t + dt + 0.3);
    }
    return t + 0.6;
  }

  // H16a: Überfahrt – Schiffsglocke und aufheulender Außenborder (gefiltertes Rauschen)
  function ferryAt(b, t) {
    bellAt(b, t, 700, 0.4, 1.2);
    noiseHit(b, b.sig, t + 0.5, 2.2, 0.28, { f0: 220, f1: 900, q: 0.8 });
    return t + 3.0;
  }

  // Brücke (Lagunen-Atoll): weiches Windspiel aus drei aufsteigenden Glockentönen statt Außenborder
  function bridgeAt(b, t) {
    [0, 0.28, 0.56].forEach((dt, i) => bellAt(b, t + dt, [880, 1175, 1568][i], 0.3, 1.5));
    return t + 2.2;
  }

  // Nebelboot (Nebelinsel): eine tiefe, ferne Glocke und ein leises Anschwellen des Nachtwinds statt Außenborder
  function lanternAt(b, t) {
    bellAt(b, t, 330, 0.34, 2.6);
    noiseHit(b, b.sig, t + 0.4, 2.6, 0.12, { f0: 160, f1: 420, q: 0.5 });
    return t + 3.2;
  }

  // Signal abspielen. force: Probe (ignoriert nur den Schalter „Signale“, nie die Stummschaltung)
  function signal(type, { n = 1, force = false } = {}) {
    if (!force && !cfg.signals) return false;
    if (!applyGate()) { stats.suppressed += 1; return false; }
    const b = ensureBus();
    if (!b) return false;
    const t0 = b.ac.currentTime + 0.03;
    let end = t0;
    if (type === 'cannon') end = cannonAt(b, t0);
    else if (type === 'bell') { for (let i = 0; i < n; i++) end = bellAt(b, t0 + i * 0.62, 520, 0.5, 1.6); stats.bell_strokes += n; }
    else if (type === 'km') end = bellAt(b, t0, 1180, 0.45, 1.1);
    else if (type === 'finish') end = fanfareAt(b, t0);
    else if (type === 'cheer') end = cheerAt(b, t0);
    else if (type === 'squawk') end = squawkAt(b, t0);
    else if (type === 'ferry') end = ferryAt(b, t0);      // H16a
    else if (type === 'bridge') end = bridgeAt(b, t0);
    else if (type === 'lantern') end = lanternAt(b, t0);
    else return false;
    busyUntil = Math.max(busyUntil, end);
    record(type, { n });
    return true;
  }

  // ---- Musik
  // Lagunen-Atoll: Chillout in A-Moll-Pentatonik mit Septimen und Nonen. Takt = 4 Schläge (4/4), Achtel mit leichtem Swing.
  // Weiche Pads (verstimmte Dreiecke, langsam einblendend), warmer Bass, ruhiger Beat (weiche Kick, Rim, Hi-Hat), pentatonische Zupfmelodie
  // mit Echo, gelegentliche helle Glitzertöne und Wellenrauschen. Alles aus festen Bausteinen und dem festen Zufallsstrom.
  function lagoonBar(b, t) {
    const [rootSt, chord] = LAGOON_PROGRESSION[barIdx % LAGOON_PROGRESSION.length];
    const beat = 60 / tempo, e = beat / 2, barDur = beat * 4, drive = mood.mode === 'drive', lvl = drive ? 1 : 0.8;
    const sw = (pos) => t + pos * e + (pos % 2 ? e * 0.14 : 0);               // Swing auf den Achtel-Zwischenschlägen
    const a = b.ac;
    // Pad: jeder Akkordton zweifach leicht verstimmt, Filter öffnet sich über den Takt, Überlappung zum nächsten Takt
    chord.forEach((st, i) => {
      for (const det of [0.9965, 1.0035]) {
        const o = a.createOscillator(), fl = a.createBiquadFilter(), g = a.createGain();
        o.type = i % 2 ? 'sine' : 'triangle'; o.frequency.value = lagoonNote(rootSt + 12 + st) * det;
        fl.type = 'lowpass'; fl.Q.value = 0.4; fl.frequency.setValueAtTime(650, t); fl.frequency.linearRampToValueAtTime(drive ? 1500 : 1150, t + barDur);
        env(g, t, 0.055 * lvl, 1.15, barDur * 1.05);
        o.connect(fl); fl.connect(g); g.connect(b.voices.chord);
        o.start(t); o.stop(t + 1.15 + barDur * 1.05 + 0.4);
      }
    });
    // Bass: Grundton auf 1, kurzer Nachschlag auf der Zwei-und (und im Intervall ein Auftakt vor der nächsten Eins)
    const bassSt = rootSt < -3 ? rootSt : rootSt - 12;
    for (const [pos, len, k] of drive ? [[0, 3, 1], [3, 1.4, 0.7], [7, 1, 0.55]] : [[0, 3.4, 1], [3, 1.2, 0.6]]) {
      const f = lagoonNote(bassSt), tt = sw(pos);
      const x = tone(b, b.voices.bass, 'sine', f, tt, len * e, 0.62 * k * lvl, 0.03);
      const y = tone(b, b.voices.bass, 'triangle', f * 2, tt, len * e * 0.7, 0.1 * k * lvl, 0.03);
      void x; void y;
    }
    // Beat: weiche Kick auf 1 (und 3), Rim auf 2 und 4 (mit Echo), Hi-Hat auf den Achteln
    for (const pos of drive ? [0, 4, 5.4] : [0, 4]) {
      const k = tone(b, b.voices.drum, 'sine', 125, t + pos * e, 0.2, pos === 4 ? 0.4 : 0.55, 0.004);
      k.o.frequency.exponentialRampToValueAtTime(46, t + pos * e + 0.17);
    }
    for (const pos of [2, 6]) {
      noiseHit(b, b.voices.drum, t + pos * e, 0.11, drive ? 0.2 : 0.14, { type: 'bandpass', f0: 1900, f1: 1500, q: 0.9 });
      noiseHit(b, b.echo, t + pos * e, 0.09, 0.07, { type: 'bandpass', f0: 1900, f1: 1500, q: 0.9 });
    }
    for (let pos = 0; pos < 8; pos++) {
      if (!drive && pos % 2 === 0) continue;                                    // ruhig: nur auf den Zwischenschlägen
      noiseHit(b, b.voices.drum, sw(pos), 0.035, pos % 2 ? 0.07 : 0.05, { type: 'highpass', f0: 7000, f1: 6500 });
    }
    // Melodie (Zupfklang mit Echo), nicht in jedem Takt; dazu Glitzertöne
    const pick = rnd(), mi = Math.floor(rnd() * LAGOON_MOTIFS.length), shift = Math.floor(rnd() * 3) - 1, sparkle = rnd();
    if (pick < (drive ? 0.78 : 0.62)) {
      for (const [pos, deg, len] of LAGOON_MOTIFS[mi]) {
        const d = clamp(deg + shift, 0, 9), st = PENTA[d % 5] + 12 * Math.floor(d / 5), f = lagoonNote(24 + st), tt = sw(pos);
        const x = tone(b, b.voices.mel, 'triangle', f, tt, len * e * 1.5, 0.3, 0.012);
        tone(b, b.voices.mel, 'sine', f * 2, tt, len * e * 0.9, 0.08, 0.01);
        x.g.connect(b.echo);
      }
    }
    if (sparkle < (drive ? 0.55 : 0.35)) {
      for (let i = 0; i < 3; i++) {
        const d = Math.floor(rnd() * 5), pos = Math.floor(rnd() * 8), f = lagoonNote(48 + PENTA[d]);
        const x = tone(b, b.voices.mel, 'sine', f, sw(pos) + 0.01, 0.9, 0.07, 0.004);
        x.g.connect(b.echo);
      }
    }
    // Wellenrauschen: jeden zweiten Takt ein langsames Anschwellen und Verebben
    if (barIdx % 2 === 0) {
      const s = a.createBufferSource(), fl = a.createBiquadFilter(), g = a.createGain(), dur = barDur * 1.9;
      s.buffer = noiseBuf(a); s.loop = true; fl.type = 'lowpass'; fl.Q.value = 0.3;
      fl.frequency.setValueAtTime(260, t); fl.frequency.linearRampToValueAtTime(1100, t + dur * 0.45); fl.frequency.linearRampToValueAtTime(240, t + dur);
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.11, t + dur * 0.42); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      s.connect(fl); fl.connect(g); g.connect(b.voices.chord);
      s.start(t); s.stop(t + dur + 0.1);
    }
    record('music_bars', { bar: barIdx, mode: mood.mode, lagoon: true });
    barIdx += 1;
    return t + barDur;
  }

  // Nebelinsel: Chillout in E-Moll, dunkler und ruhiger als das Atoll. Tiefe Pads (Dreieck und Sinus, Tiefpass, langer Einsatz) mit Hall, Sub-Bass,
  // gedämpfter Beat (Tiefpass über allen Trommeln: weiche Kick, dumpfes Rim, nur im Intervall ein leises Hi-Hat-Ticken), spärliche Zupfmelodie mit Hall,
  // Nachtwind (langsam anschwellendes Rauschen) und alle acht Takte eine ferne tiefe Glocke. Alles aus festen Bausteinen und dem festen Zufallsstrom.
  function fogBar(b, t) {
    const [rootSt, chord] = FOG_PROGRESSION[barIdx % FOG_PROGRESSION.length];
    const beat = 60 / tempo, e = beat / 2, barDur = beat * 4, drive = mood.mode === 'drive', lvl = drive ? 1 : 0.8;
    const sw = (pos) => t + pos * e + (pos % 2 ? e * 0.18 : 0);               // stärkerer Swing: schleppender, ruhiger
    const a = b.ac, hall = b.hall.in;
    // Pad: jeder Akkordton dreifach leicht verstimmt, dunkler Tiefpass öffnet sich nur wenig, Überlappung zum nächsten Takt
    chord.forEach((st, i) => {
      for (const det of [0.9958, 1.0, 1.0042]) {
        const o = a.createOscillator(), fl = a.createBiquadFilter(), g = a.createGain();
        o.type = i % 2 ? 'sine' : 'triangle'; o.frequency.value = fogNote(rootSt + 12 + st) * det;
        fl.type = 'lowpass'; fl.Q.value = 0.5; fl.frequency.setValueAtTime(480, t); fl.frequency.linearRampToValueAtTime(drive ? 900 : 700, t + barDur);
        env(g, t, 0.05 * lvl, 1.7, barDur * 1.2);
        o.connect(fl); fl.connect(g); g.connect(b.voices.chord); g.connect(hall);
        o.start(t); o.stop(t + 1.7 + barDur * 1.2 + 0.4);
      }
    });
    // Sub-Bass: Grundton lang gehalten; im Intervall ein leiser Nachschlag
    const bassSt = rootSt < -2 ? rootSt : rootSt - 12 + 12;
    for (const [pos, len, k] of drive ? [[0, 3.6, 1], [5, 1.6, 0.6]] : [[0, 4.2, 1]]) {
      const f = fogNote(bassSt), tt = sw(pos);
      tone(b, b.voices.bass, 'sine', f, tt, len * e, 0.66 * k * lvl, 0.05);
      tone(b, b.voices.bass, 'triangle', f * 2, tt, len * e * 0.6, 0.07 * k * lvl, 0.05);
    }
    // gedämpfter Beat: alle Trommeln durch einen Tiefpass
    const dl = a.createBiquadFilter(); dl.type = 'lowpass'; dl.frequency.value = 780; dl.Q.value = 0.4; dl.connect(b.voices.drum);
    for (const pos of drive ? [0, 4, 7] : [0, 5]) {
      const k = tone(b, dl, 'sine', 108, t + pos * e, 0.22, pos === 7 || pos === 5 ? 0.3 : 0.5, 0.005);
      k.o.frequency.exponentialRampToValueAtTime(42, t + pos * e + 0.19);
    }
    for (const pos of drive ? [2, 6] : [6]) {
      noiseHit(b, dl, t + pos * e, 0.16, drive ? 0.22 : 0.15, { type: 'bandpass', f0: 1300, f1: 900, q: 0.8 });
      noiseHit(b, hall, t + pos * e, 0.12, 0.08, { type: 'bandpass', f0: 1300, f1: 900, q: 0.8 });
    }
    if (drive) for (let pos = 1; pos < 8; pos += 2) noiseHit(b, dl, sw(pos), 0.03, 0.05, { type: 'highpass', f0: 5000, f1: 4500 });
    // Melodie: spärlich, weiche Zupftöne mit Hall; dazu gelegentlich ein hoher Glitzerton
    const pick = rnd(), mi = Math.floor(rnd() * FOG_MOTIFS.length), shift = Math.floor(rnd() * 3) - 1, sparkle = rnd();
    if (pick < (drive ? 0.66 : 0.42)) {
      for (const [pos, deg, len] of FOG_MOTIFS[mi]) {
        const d = clamp(deg + shift, 0, 9), st = FOG_PENTA[d % 5] + 12 * Math.floor(d / 5), f = fogNote(24 + st), tt = sw(pos);
        const x = tone(b, b.voices.mel, 'triangle', f, tt, len * e * 1.7, 0.26, 0.02);
        const y = tone(b, b.voices.mel, 'sine', f * 2, tt, len * e * 1.0, 0.06, 0.015);
        x.g.connect(b.echo); x.g.connect(hall); y.g.connect(hall);
      }
    }
    if (sparkle < (drive ? 0.4 : 0.25)) {
      const d = Math.floor(rnd() * 5), pos = Math.floor(rnd() * 8), f = fogNote(48 + FOG_PENTA[d]);
      const x = tone(b, b.voices.mel, 'sine', f, sw(pos) + 0.01, 1.2, 0.05, 0.004);
      x.g.connect(hall);
    }
    // Nachtwind: jeden zweiten Takt langsam an- und abschwellendes, dunkles Rauschen
    if (barIdx % 2 === 0) {
      const s = a.createBufferSource(), fl = a.createBiquadFilter(), g = a.createGain(), dur = barDur * 2.1;
      s.buffer = noiseBuf(a); s.loop = true; fl.type = 'lowpass'; fl.Q.value = 0.3;
      fl.frequency.setValueAtTime(180, t); fl.frequency.linearRampToValueAtTime(760, t + dur * 0.5); fl.frequency.linearRampToValueAtTime(170, t + dur);
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.09, t + dur * 0.5); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      s.connect(fl); fl.connect(g); g.connect(b.voices.chord); g.connect(hall);
      s.start(t); s.stop(t + dur + 0.1);
    }
    // ferne Glocke (Geisterschiff): alle acht Takte ein tiefer, langer Schlag
    if (barIdx % 8 === 5) {
      const f = fogNote(12 + FOG_PENTA[3]);
      [[1, 1], [2.32, 0.5], [3.9, 0.3]].forEach(([r, k]) => { const x = tone(b, b.voices.mel, 'sine', f * r, t + e, 3.4 / (0.6 + r * 0.4), 0.2 * k, 0.01); x.g.connect(hall); });
    }
    record('music_bars', { bar: barIdx, mode: mood.mode, fog: true });
    barIdx += 1;
    return t + barDur;
  }

  function musicBar(b, t) {
    if (mood.fog === true) return fogBar(b, t);
    if (mood.lagoon === true) return lagoonBar(b, t);
    const [root, q] = PROGRESSION[barIdx % PROGRESSION.length];
    const e = 60 / (tempo * 3);                     // Achtel (6/8: zwei Schläge zu je drei Achteln)
    const drive = mood.mode === 'drive', lvl = drive ? 1 : 0.6, vol = mood.volcano === true;
    const bassF = semi(root, 0), tones = CHORD[q];
    if (vol) {          // Vulkan: tiefer Bordun (Grundton eine Oktave tiefer) und fernes Grollen auf der Eins
      tone(b, b.voices.bass, 'sine', semi(root, -12), t, e * 5.6, 0.7 * lvl, 0.15);
      if (barIdx % 2 === 0) noiseHit(b, b.voices.bass, t, 1.1, 0.22, { f0: 180, f1: 40, q: 0.5 });
    }
    // Bass: Grundton auf 1, Quinte auf 4
    tone(b, b.voices.bass, 'triangle', bassF, t, e * 2.6, 0.55 * lvl, 0.02);
    tone(b, b.voices.bass, 'triangle', semi(root, 7), t + 3 * e, e * 2.4, 0.45 * lvl, 0.02);
    // Akkordeon-artig: zwei leicht verstimmte Sägezähne, tiefpassgefiltert; ruhig lang gehalten, treibend auf 2/3 und 5/6
    const pads = drive ? [[1, 1], [2, 1], [4, 1], [5, 1]] : [[0, 6]];
    for (const [pos, len] of pads) {
      for (const st of tones) {
        const f = semi(root, 12 + st);
        for (const det of [-1.002, 1.002]) {
          const a = b.ac, o = a.createOscillator(), fl = a.createBiquadFilter(), g = a.createGain();
          o.type = 'sawtooth'; o.frequency.value = f * det; fl.type = 'lowpass'; fl.frequency.value = vol ? (drive ? 900 : 520) : drive ? 1500 : 900;
          env(g, t + pos * e, 0.07, drive ? 0.015 : 0.25, len * e * (drive ? 0.8 : 0.9));
          o.connect(fl); fl.connect(g); g.connect(b.voices.chord);
          o.start(t + pos * e); o.stop(t + pos * e + len * e + 0.3);
        }
      }
    }
    // Melodie: Baustein aus fester Zufallsfolge, nicht in jedem Takt
    const pick = rnd(), mi = Math.floor(rnd() * MOTIFS.length), shift = Math.floor(rnd() * 3) - 1;
    if (pick < (drive ? 0.85 : 0.6)) {
      for (const [pos, deg, len] of MOTIFS[mi]) {
        const d = clamp(deg + shift, 0, 9), st = (vol ? SCALE_VOLCANO : SCALE)[d % 7] + 12 * Math.floor(d / 7);
        const x = tone(b, b.voices.mel, 'triangle', semi(0, 12 + st), t + pos * e, len * e * 0.95, 0.4, 0.02);
        const lfo = b.ac.createOscillator(), lg = b.ac.createGain();
        lfo.frequency.value = 5; lg.gain.value = 4; lfo.connect(lg); lg.connect(x.o.frequency);
        lfo.start(t + pos * e); lfo.stop(t + (pos + len) * e + 0.1);
      }
    }
    // Trommel nur treibend: dumpfe Trommel auf 1 und 4, leichter Schlag auf 3 und 6, bei hohem Tempo Besen auf jedem Achtel
    if (drive) {
      for (const pos of [0, 3]) { const k = tone(b, b.voices.drum, 'sine', 110, t + pos * e, 0.18, 0.7, 0.003); k.o.frequency.exponentialRampToValueAtTime(48, t + pos * e + 0.15); }
      for (const pos of [2, 5]) noiseHit(b, b.voices.drum, t + pos * e, 0.09, 0.28, { type: 'bandpass', f0: 2200, f1: 1800, q: 0.8 });
      if (mood.high) for (let i = 0; i < 6; i++) noiseHit(b, b.voices.drum, t + i * e, 0.04, 0.1, { type: 'highpass', f0: 6000, f1: 5500 });
    }
    record('music_bars', { bar: barIdx, mode: mood.mode });
    barIdx += 1;
    return t + 6 * e;
  }

  function setMoodGains(b, now) {
    const calm = mood.mode === 'calm', drive = mood.mode === 'drive';
    const tgt = { bass: drive ? 1 : calm ? 0.9 : 0, chord: drive ? 0.8 : calm ? 0.7 : 0, mel: drive ? 0.8 : calm ? 0.5 : 0,
      drum: drive ? 0.8 : calm && mood.lagoon === true ? 0.5 : calm && mood.fog === true ? 0.4 : 0 };         // Atoll und Nebel: auch ruhig ein leiser Beat
    for (const k of Object.keys(tgt)) b.voices[k].gain.setTargetAtTime(tgt[k], now, 1.0);          // Übergang ≈ 3 s
    b.mus.gain.setTargetAtTime(drive ? MUSIC_BUS_MAX : calm ? 0.55 : 0, now, mood.mode === 'off' ? 0.6 : 1.0);
  }

  function setMood(m) {
    const was = mood.mode;
    mood = m;
    const b = ac() ? ensureBus() : null;
    if (b) {
      setMoodGains(b, b.ac.currentTime);
      if (was === 'off' && m.mode !== 'off') { nextBar = Math.max(nextBar, b.ac.currentTime + 0.1); musicFadeEnd = 0; }
      if (m.mode === 'off' && was !== 'off') musicFadeEnd = b.ac.currentTime + 3;
    }
  }

  function wantedMood(snap) {
    const m = cfg.music ? moodFor(snap) : { mode: 'off', bpm: 0, high: false };
    if (m.mode === 'off' && cfg.music && Date.now() < demoUntil) return { mode: 'calm', bpm: 72, high: false };
    return m;
  }

  let lastSnap = null;
  function refreshMood() {
    const ok = allowed();
    const m = ok ? wantedMood(lastSnap) : { mode: 'off', bpm: 0, high: false };
    if (m.mode !== mood.mode || (m.mode !== 'off' && m.bpm !== mood.bpm)) setMood(m);
    else mood = m;
  }

  // Aufruf alle ~120 ms (Uhr) oder von Tests: Gate prüfen, Musiktakte vorausplanen (Vorlauf 1,2 s), Vorlesen nachholen
  function tick() {
    const ok = applyGate();
    refreshMood();
    const a = ac();
    if (!ok || !a) return;
    const b = ensureBus(), now = a.currentTime;
    if (mood.mode !== 'off' || now < musicFadeEnd) {
      if (nextBar < now) nextBar = now + 0.05;
      while (nextBar < now + 1.2) { nextBar = musicBar(b, nextBar); if (mood.mode !== 'off') tempo += clamp(mood.bpm - tempo, -4, 4); }       // Tempo gleitet taktweise
    }
    if (pending) {
      if (now - pending.at > SPEECH_MAX_WAIT_S) pending = null;
      else if (now >= busyUntil + 0.2) { const text = pending.text; pending = null; doSpeak(text); }
    }
  }

  // ---- Vorlesen (nur Sprüche, die H13 anzeigt; wartet auf Signale)
  function doSpeak(text) {
    if (!speech || !allowed()) return false;
    const a = ac();
    try {
      if (!speech.speak(text, Math.min(1, (cfg.volume / 100) * 0.8))) return false;
    } catch { return false; }
    speakingUntil = a.currentTime + Math.max(2, text.length * 0.09);
    record('speak', { len: text.length });
    return true;
  }
  function speak(text) {
    if (!cfg.speech || !text) return false;
    if (!applyGate()) { stats.suppressed += 1; return false; }
    const a = ac();
    if (a.currentTime < busyUntil + 0.2) { pending = { text: String(text), at: a.currentTime }; return true; }
    return doSpeak(String(text));
  }

  return {
    get settings() { return { ...cfg }; },
    setSettings(patch) {
      const was = cfg;
      cfg = normalizeSettings({ ...cfg, ...patch });
      if (!cfg.speech && speech) { pending = null; try { speech.cancel(); } catch { /* egal */ } }
      applyGate(); refreshMood();
      return was;
    },
    allowed,
    tick,
    applyGate,
    speak,
    signal,
    setView3d(v) { view3d = !!v; },
    rebase() { triggers.rebase(); },
    // Snapshot verarbeiten: Signale auslösen und Stimmung der Musik nachführen
    onSnapshot(snap) {
      lastSnap = snap;
      const evs = triggers.onSnapshot(snap);
      applyGate();
      for (const e of evs) {
        if (e.type === 'cannon') signal('cannon');
        else if (e.type === 'bell') {
          if (cfg.cannonOnInterval && cfg.signals && allowed()) signal('cannon');
          signal('bell', { n: e.n });
        } else if (e.type === 'km') {
          signal('km');
          if (view3d && isStadium(snap)) signal('cheer');
        } else if (e.type === 'finish') signal('finish');
        else if (e.type === 'ferry') signal(e.bridge ? 'bridge' : e.lantern ? 'lantern' : 'ferry');      // H16a
      }
      refreshMood();
      return evs;
    },
    // „Probe hören“: Glasen + Schiffsglocke (immer, wenn nicht stumm), Vorlesen und Musik nur wenn eingeschaltet
    probe() {
      if (!applyGate()) return false;
      record('probe', {});
      signal('km', { force: true });
      const b = ensureBus();
      if (b) { bellAt(b, b.ac.currentTime + 0.9, 520, 0.5, 1.6); busyUntil = Math.max(busyUntil, b.ac.currentTime + 2.6); }
      if (cfg.speech) speak('Probe: Der Papagei meldet sich.');
      if (cfg.music) { demoUntil = Date.now() + 8000; refreshMood(); }
      return true;
    },
    squawk() { return signal('squawk'); },
    debug() { return { stats: { ...stats }, events: events.slice(-30), mood: { ...mood }, tempo, settings: { ...cfg }, allowed: allowed(), pending: !!pending }; },
  };
}
