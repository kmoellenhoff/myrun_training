import { sportWords } from '../sport-words.js';
// Live-Seite: große Werte, Intervall, Profil mit Fortschrittsmarke, Bedienung.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { calendarRunUrl, dateKey, plannedRun, todayRuns } from '../calendar-runs.js';
import { profileChart, powerProfileChart, bikeRunChart, legend } from '../chart.js';
import { createBikeControls } from '../bike-controls-ui.js';      // Rad: Umschalter ERG/Steigung
import { createPlusMinus } from '../plus-minus-ui.js';      // großes +/−: Tempo ±5 %, Gang, Intensität, Zielleistung
import {
  isBikeSnap, formatPower, formatCadence, formatGear, formatGrade, bikeProfileFromSnapshot, effectiveBikeMaxPower,
  effectiveBikeMode, isFreeSection, FREE_SECTION_HINT, formatTargetWithOffset,
} from '../bike-ui-model.js';
import { createWalkSpeed } from '../walk-speed-ui.js';      // Strecke ablaufen: Tempo per App
import { createErgControl } from '../erg-ui.js';      // gemeinsamer ERG-Schalter mit Sicherheits-Rückfrage
import { h, clear, num, dur, km, pace, store, ACTIVE_STATES, UPLOAD_TEXT } from '../util.js';
import { wake } from '../wake.js';
import { overviewBox } from '../overview.js';
import { createIslandSwitch } from '../island-mode.js';      // H11b
import { ghostGap } from '../ghost-ui.js';      // H12
import { attach as attachBanter, createLine, ensureCss } from '../banter-ui.js';      // H13
import { klangMenu } from '../klang-ui.js';      // H15
import { createBotsCard } from '../bots-ui.js';      // Mitläufer (Bots)
import { ensureCss as ensureTreasureCss, loadTreasure, newBadgesBox } from '../treasure-ui.js';      // H14
import { formatStepAmount, formatStepLabel, formatUpcomingStep, formatWorkoutRemaining, selectUpcomingSteps } from '../workout-steps.js';
import { formatRouteProgress } from '../route-progress.js';
import { formatTrainingStats } from '../training-stats.js';
import { mountSegmentCountdown } from '../segment-countdown.js';      // Countdown am Segmentende

const firstDefined = (...v) => v.find((x) => x != null);
const sg = (v, d = 1) => (v > 0 ? '+' : '') + num(v, d);   // Zahl mit Vorzeichen (+0,4)
function walkTitle(s, rp, bike) {
  if (rp && rp.name) return `Route: ${rp.name}`;
  const raw = (s?.workout?.name || '').trim();
  if (!bike) return raw || 'Strecke ablaufen';
  return raw.replace(/^Strecke ablaufen\s*:?\s*/i, '').trim() || 'Freies Fahren';
}

const IMAGE_TEXT = { pending: 'werden angehängt', ok: 'angehängt', failed: 'fehlgeschlagen', skipped: 'übersprungen' };
const OUTCOME = { finished: 'Training beendet', aborted: 'Training abgebrochen' };
const ZONE_TEXT = { 1: 'Zone 1 · unter 60 %', 2: 'Zone 2 · 60–70 %', 3: 'Zone 3 · 70–80 %', 4: 'Zone 4 · 80–90 %', 5: 'Zone 5 · ab 90 %' };
const HR_STATE_TEXT = { none: 'kein Gurt verbunden', stopped: 'kein Gurt verbunden', connecting: 'Gurt wird verbunden …',
  reconnecting: 'Gurt getrennt – verbinde neu …', connected: 'Gurt verbunden, kein Messwert' };

// HF-Kachel: Wert, Zone (Farbe und Text) und Verbindungsstatus. Nur Anzeige – steuert nichts am Laufband.
export function hrView(hr, linkUp) {
  const bpm = linkUp && hr && hr.bpm != null ? Math.round(hr.bpm) : null;
  if (bpm != null) {
    const z = hr.zone;
    return { value: String(bpm), zone: z || 0, sub: z ? ZONE_TEXT[z] : 'Schläge/min (Maximalpuls nicht gesetzt)' };
  }
  return { value: '–', zone: 0, sub: !hr ? 'kein Gurt' : (HR_STATE_TEXT[hr.state] || 'kein Gurt verbunden') };
}

export function mount(view) {
  const R = {};   // Referenzen auf DOM-Knoten
  let busy = false, chart = null, chartKey = null, resuming = false;
  let shownDay = null, destroyed = false, turning = false, turnTimer = null;

  const cell = (id, label, cls = '') => {
    R[id] = h('div', { class: 'v num' }, '–');
    R[id + 's'] = h('div', { class: 's' }, '');
    return h('div', { class: 'val ' + cls }, h('div', { class: 'k' }, label), R[id], R[id + 's']);
  };

  const countdown = mountSegmentCountdown(document.body, { fixed: true });      // Bildschirmmitte, nie klickbar
  R.status = h('div', { class: 'statusline' });
  R.idle = h('div', { class: 'card hidden' });
  R.end = h('div', { class: 'card hidden' });
  R.overview = h('div', { class: 'card hidden' });
  let ovKey = null, ovHandle = null;
  R.today = h('div', { role: 'status' });
  const suggestions = h('section', { class: 'card today-runs hidden' }, h('h2', null, 'Heute geplant'), R.today);
  const values = h('div', { class: 'values' },
    cell('speed', 'Tempo km/h', 'wide speed'), cell('pace', 'Pace min/km', 'mmss'), cell('incline', 'Steigung %'),
    cell('hr', 'Herzfrequenz', 'hr'), cell('remain', 'Restzeit Intervall', 'mmss'), cell('dist', 'Distanz km', 'span'),
    cell('ghost', 'Geist', 'span ghostcell hidden'),      // H12: nur mit Geist sichtbar
    cell('ascent', 'Höhenmeter ↑ m', 'statcell hidden'),
    cell('avgPrimary', 'Ø Pace min/km', 'mmss statcell hidden'),
    cell('avgPower', 'Ø Leistung W', 'statcell hidden'),
    cell('avgHr', 'Ø HF bpm', 'statcell hidden'));
  R.stepcur = h('div', { class: 'cur' }, '');
  R.steprem = h('span', { class: 'steprem num hidden' }, '');
  R.workoutrem = h('div', { class: 'workout-rem num hidden' });
  R.stepnext = h('div', { class: 'muted hidden' }, '');
  R.steplist = h('ol', { class: 'steplist hidden', 'aria-label': 'Nächste Schritte' });
  R.bar = h('i');
  R.chartBox = h('div');
  R.chartTitle = h('h3', null, 'Verlauf des Workouts');
  R.legend = legend([['#4cc2ff', 'Tempo km/h'], ['#ffb000', 'Steigung %', true], ['#ffffff', 'aktuelle Position']]);
  R.legendBike = legend([['#6be37a', 'Leistung W'], ['#ffb000', 'Trittfrequenz U/min']]);
  R.legendBike.classList.add('hidden');
  R.legendBikeProf = legend([['#6be37a', 'Leistung W'], ['#ffffff', 'aktuelle Position']]);
  R.legendBikeProf.classList.add('hidden');
  R.hints = h('ul', { class: 'hints' });
  let bikeSamples = [], bikeSampleAt = 0, bikeChart = null, bikeChartAt = 0, bikeLoadId = null;

  const mk = (label, fn, cls = '') => {
    const b = h('button', { class: 'btn ' + cls, type: 'button', onclick: () => run(fn) }, label);
    return b;
  };
  R.pause = h('button', { class: 'btn', type: 'button' }, 'Pause');
  R.pause.addEventListener('click', () => {
    const s = ctx.snap && ctx.snap.state;
    if (s === 'paused') { resuming = true; paint(); run(() => api.resume()).finally(() => { resuming = false; paint(); }); } else run(() => api.pause());
  });
  R.skip = mk('Überspringen', () => api.skip());
  R.im = mk('Steigung −0,5', () => api.adjust({ incline_delta_pct: -0.5 }));
  R.ip = mk('Steigung +0,5', () => api.adjust({ incline_delta_pct: 0.5 }));
  R.pause.classList.add('full');
  R.reset = mk('Versatz zurücksetzen', () => api.resetOffsets('all'));
  const ergCtrl = createErgControl({
    labelPrefix: 'ERG-Modus',
    buttonClass: 'btn ergtoggle',
    confirmClass: 'card ergconfirm hidden',
    isBusy: () => busy,
    runTask: run,
    onChange: () => { if (!destroyed) paint(); },
  });
  R.erg = ergCtrl.button;
  R.ergconfirm = ergCtrl.confirmEl;
  R.offsetline = h('p', { class: 'offsetline hidden', role: 'status' });
  R.turn = h('button', { class: 'btn hidden', type: 'button', onclick: () => {
    if (turning || busy || ctx.snap?.scene3d?.can_turn !== true) return;
    turning = true;
    run(() => api.turnAround()).finally(() => {
      if (destroyed) return;
      turnTimer = setTimeout(() => { turning = false; turnTimer = null; paint(); }, 900);
    });
  } }, 'Umkehren');
  R.controls = h('div', { class: 'controls' }, R.pause, R.im, R.ip, R.skip, R.reset, R.erg, R.turn);
  const bikeCtrl = createBikeControls({ compact: false });
  const plusMinus = createPlusMinus({ variant: 'live' });      // großes +/− (Laufen: Tempo ±5 %, Rad: Gang/Intensität/Leistung)
  values.firstElementChild.after(plusMinus.el);      // direkt unter den großen Ziffern (Tempo bzw. Leistung)
  const island = createIslandSwitch();       // H11b: Insel-Modus (nur bei Klaus Island sichtbar)

  // ===== Strecke ablaufen Anfang: Start/Weiter per App, Tempo per App oder Konsole; „Training beenden“ nur in der Pause mit Rückfrage =====
  R.walkbox = h('section', { class: 'card walkbox hidden', 'aria-label': 'Strecke ablaufen' });
  let askFinish = false, cwConfirm = false;
  const walkSpeed = createWalkSpeed({ idPrefix: 'walk' });
  // „Training beenden“ mit Rückfrage (alle Modi, nur in der Pause bei stehendem Band)
  function finishBlock(s) {
    const canFinish = s.can_finish === true && !busy;
    if (!askFinish) {
      return [h('button', { class: 'btn danger', type: 'button', id: 'walk-finish', disabled: !canFinish, onclick: () => { askFinish = true; paint(); } }, 'Training beenden'),
        ...(!canFinish && s.state !== 'connection_lost' ? [h('p', { class: 'muted' }, s.sport === 'bike' ? 'Das Training wird angehalten – gleich möglich.' : 'Das Band läuft noch aus – gleich möglich.')] : [])];
    }
    return [h('div', { class: 'card', role: 'alertdialog', 'aria-label': 'Training beenden' },
      h('p', null, h('strong', null, 'Training wirklich beenden?'), ` ${sportWords(s.sport || 'run').saved} wird gespeichert (Historie, FIT, Garmin) und kann danach nicht fortgesetzt werden.`),
      h('div', { class: 'row' },
        h('button', { class: 'btn danger', type: 'button', id: 'walk-finish-yes', disabled: !canFinish, onclick: () => { askFinish = false; run(async () => (await api.finish()).snapshot); } }, 'Ja, beenden'),
        h('button', { class: 'btn', type: 'button', id: 'walk-finish-no', onclick: () => { askFinish = false; paint(); } }, sportWords(s.sport || 'run').continue)))];
  }
  function paintWalk(s, st, rp) {
    R.walkbox.setAttribute('aria-label', s?.sport === 'bike' ? 'Freies Fahren' : 'Strecke ablaufen');
    const cw = !!(s && s.course_walk);
    const bike = isBikeSnap(s);
    const hasRoute = !!(cw && rp && rp.hasRoute);
    for (const e of [R.skip, R.chartTitle, R.chartBox, R.legend]) if (e) e.classList.toggle('hidden', cw);
    if (R.bar.parentElement) R.bar.parentElement.classList.toggle('hidden', cw ? !(hasRoute && rp.progress != null) : false);
    if (cw) {
      for (const e of [R.steplist, R.stepnext]) if (e) e.classList.add('hidden');
      if (!hasRoute) for (const e of [R.steprem, R.workoutrem]) if (e) e.classList.add('hidden');
    }
    R.remain.parentElement.classList.toggle('hidden', false);
    R.walkbox.classList.toggle('hidden', cw ? !['running', 'paused', 'connection_lost', 'listen_only', 'pausing'].includes(st) : !['paused', 'connection_lost'].includes(st));
    if (!cw) {      // normales Workout: nach STOP / Pause nur das Beenden mit Rückfrage anbieten (Fortsetzen: Knopf oben)
      if (st === 'connection_lost') { clear(R.walkbox).append(h('p', null, h('strong', null, 'Verbindung verloren. '), 'Band physisch prüfen (Not-Stopp-Schlüssel). Kommt die Verbindung zurück, geht ein gemerkter STOP sofort raus. Das Training kann auch jetzt beendet werden.'), ...finishBlock(s)); return; }
      if (st !== 'paused') { askFinish = false; return; }
      clear(R.walkbox).append(h('p', null, h('strong', null, 'Pause. '), 'Mit „Fortsetzen“ läuft das Training weiter. Oder das Training beenden.'), ...finishBlock(s));
      return;
    }
    const lim = ctx.limits();
    if (!bike) {
      R.speeds.textContent = 'per App oder Konsole eingestellt' + (lim ? ` (Grenze ${num(lim.max_speed_kmh)} km/h)` : '');
      R.paces.textContent = '';
      R.inclines.textContent = s.terrain_incline_pct != null && s.erg_enabled !== false ? `Gelände ${num(s.terrain_incline_pct)} %` : (s.erg_enabled === false ? 'ERG aus' : '');
    }
    R.stepcur.textContent = walkTitle(s, rp, bike);
    if (st === 'ready') {
      const startBtn = h('button', { class: 'btn go workout-start', type: 'button', id: 'walk-start', disabled: !cwConfirm || busy || ctx.link !== 'up',
        onclick: () => { if (cwConfirm) run(() => api.start(s.load_id)); } }, 'Start');
      const confirm = h('input', { type: 'checkbox', id: 'walk-confirm', checked: cwConfirm, disabled: busy });
      confirm.addEventListener('change', () => { cwConfirm = confirm.checked; startBtn.disabled = !cwConfirm || busy || ctx.link !== 'up'; });
      if (bike) clear(R.idle).append(h('strong', null, 'Freies Fahren: mit „Start“ losfahren.'),
        h('p', null, 'Im ERG-Modus stellst du die Zielleistung mit dem großen + und − ein, im Steigungsmodus folgt die Rolle dem Gelände (Gang mit dem großen + und −).'),
        h('label', { class: 'check', for: 'walk-confirm' }, confirm, h('span', null, 'Rad sicher in der Rolle eingespannt, Umfeld frei.')),
        startBtn);
      else clear(R.idle).append(h('strong', null, 'Strecke ablaufen: mit „Start“ das Band starten.'),
        h('p', null, 'Tempo per App oder Konsole, Steigung aus dem Gelände. Das Band läuft mit dem Starttempo des Geräts an; die Konsole ignoriert die Starttaste, solange die App das Laufband steuert.'),
        h('label', { class: 'check', for: 'walk-confirm' }, confirm, h('span', null, 'Das Band ist frei, niemand steht darauf, und der Not-Stopp-Schlüssel ist befestigt (in Reichweite).')),
        startBtn);
    } else cwConfirm = false;
    if (st === 'running') R.pause.textContent = 'Pause (STOP)';
    else if (st === 'paused' && !resuming) R.pause.textContent = 'Weiter';
    if (st !== 'paused' && st !== 'connection_lost') askFinish = false;
    clear(R.walkbox);
    if (st === 'paused') {
      R.walkbox.append(h('p', null, h('strong', null, 'Pause. '), bike ? '„Weiter“ setzt das freie Fahren fort. Oder das Training beenden.' : '„Weiter“ startet das Band neu (mit dem Starttempo des Geräts; das letzte Tempo wird nicht wiederhergestellt – Tempo per App oder Konsole einstellen). Oder das Training beenden.'), ...finishBlock(s));
    } else if (st === 'running' && bike) {
      R.walkbox.append(h('p', null, h('strong', null, 'Freies Fahren läuft. '), '„Pause (STOP)“ hält an; beendet wird erst nach einer Pause.'));
    } else if (st === 'running') {
      R.walkbox.append(h('p', null, h('strong', null, 'Strecke ablaufen läuft. '), 'Tempo per App oder Konsole, Steigung aus dem Gelände. „Pause (STOP)“ hält das Band an (auch Stop an der Konsole); beendet wird erst nach einer Pause.'), walkSpeed.el);
      walkSpeed.update(s);
    } else if (st === 'connection_lost') {
      R.walkbox.append(h('p', null, h('strong', null, 'Verbindung verloren. '), bike ? 'Rolle prüfen. Das Training kann auch jetzt beendet werden.' : 'Band physisch prüfen (Not-Stopp-Schlüssel). Kommt die Verbindung zurück, geht ein gemerkter STOP sofort raus. Das Training kann auch jetzt beendet werden.'), ...finishBlock(s));
    } else {
      R.walkbox.append(h('p', null, s.state_text + '.'));
    }
  }
  // ===== Strecke ablaufen Ende =====

  async function run(fn) {
    if (busy) return;
    busy = true; paint();
    try {
      const snap = await fn();
      if (snap && snap.state) ctx.setSnap(snap);
    } catch (e) {
      ctx.notify(e.message, 'error');
    } finally { busy = false; paint(); }
  }

  // ===== H13 Anfang: Spruchzeile (letzter Spruch von Papagei/Geisterkapitän, Einstellungen); reine Anzeige =====
  ensureCss();
  const banterLine = createLine(), detachBanter = attachBanter();
  // ===== H13 Ende =====

  // ===== H15 Anfang: Menü „Klang“ neben den Sprüchen (Lautstärke, Musik, Signale, Vorlesen); reine Ausgabe =====
  const klangUi = klangMenu();
  banterLine.el.append(klangUi.el);
  // ===== H15 Ende =====

  // Mitläufer (Bots): ausklappbare Karte, reine Anzeige-Einstellung
  const botsCard = createBotsCard();

  // ===== H14 Anfang: „Neue Abzeichen“ am Trainingsende (der Server wertet beim Speichern aus; hier nur Anzeige) =====
  R.newBadges = h('div', { class: 'hidden' });
  let badgeKey = null;
  function paintNewBadges(s, ended) {
    const key = ended && s.user && s.run_id ? `${s.user.id}/${s.run_id}` : null;
    if (key === badgeKey) return;
    badgeKey = key;
    clear(R.newBadges); R.newBadges.classList.add('hidden');
    if (!key) return;
    ensureTreasureCss();
    loadTreasure(s.user.id, s.sport === 'bike' ? 'bike' : 'run').then((tr) => {
      if (destroyed || badgeKey !== key || !tr || tr.last_run_id !== s.run_id || !(tr.new_badges_of_last_run || []).length) return;
      R.newBadges.append(newBadgesBox(tr.new_badges_of_last_run)); R.newBadges.classList.remove('hidden');
    }).catch(() => {});
  }
  // ===== H14 Ende =====

  view.append(h('h1', null, 'Live'), R.status, banterLine.el, R.idle, suggestions,
    h('div', { class: 'livegrid' },
      h('div', null, values),
      h('div', null,
        h('div', { class: 'stepbox' },
          h('div', { class: 'stephead' }, R.stepcur, R.steprem),
          h('div', { class: 'progressbar' }, R.bar),
          R.workoutrem,
          R.stepnext,
          R.steplist),
        R.controls, bikeCtrl.el, R.walkbox, R.ergconfirm, island.el, R.offsetline, botsCard.el, R.end, R.newBadges, R.overview,
        R.chartTitle, R.chartBox, R.legend, R.legendBike, R.legendBikeProf,
        R.hints)));

  async function loadToday(day) {
    shownDay = day;
    clear(R.today).append(h('p', { class: 'muted' }, 'Kalender wird geladen …'));
    try {
      const users = await api.users();
      if (destroyed || day !== shownDay) return;
      const saved = store('myrun.user');
      const user = users.find((profile) => profile.id === saved) || users[0];
      if (!user) {
        clear(R.today).append(h('p', { class: 'muted' }, 'Es gibt noch keinen Nutzer.'),
          h('a', { class: 'btn small', href: '#/einstellungen/nutzer' }, 'Nutzer anlegen'));
        return;
      }
      const { events } = await todayRuns(user.id, day);
      if (destroyed || day !== shownDay) return;
      clear(R.today);
      if (!events.length) R.today.append(h('p', { class: 'muted' }, 'Heute ist kein Training geplant.'));
      for (const event of events) {
        R.today.append(plannedRun(event, h('a', { class: 'btn small primary', href: calendarRunUrl(user.id, event) }, 'Im Kalender prüfen')));
      }
    } catch (error) {
      if (!destroyed && day === shownDay) clear(R.today).append(h('p', { class: 'muted' }, error.message));
    }
  }

  // Rad: Leistung/Trittfrequenz der laufenden Fahrt (im Browser gesammelt, alle 2 s ein Punkt; Neuzeichnen alle 6 s)
  function paintBikeChart(s, active, tel, connected) {
    if (s.load_id !== bikeLoadId) { bikeLoadId = s.load_id; bikeSamples = []; bikeSampleAt = 0; bikeChartAt = 0; }
    const now = Date.now();
    if (active && connected && s.state === 'running' && now - bikeSampleAt >= 2000 && tel.power_w != null) {
      bikeSampleAt = now;
      bikeSamples.push([(s.elapsed_s || 0) / 60, tel.power_w, tel.cadence_rpm ?? null, s.hr?.bpm ?? null]);
      if (bikeSamples.length > 900) bikeSamples.shift();
    }
    const show = bikeSamples.length >= 2;
    for (const e of [R.chartTitle, R.chartBox, R.legendBike]) e.classList.toggle('hidden', !show);
    R.legend.classList.add('hidden');
    R.chartTitle.textContent = 'Leistung und Trittfrequenz';
    if (!show) return;
    if (!bikeChart || now - bikeChartAt >= 6000) {
      bikeChartAt = now;
      if (bikeChart) bikeChart.destroy();
      bikeChart = bikeRunChart(R.chartBox, { x: bikeSamples.map((p) => p[0]), power: bikeSamples.map((p) => p[1]),
        cadence: bikeSamples.map((p) => p[2]), hr: bikeSamples.map((p) => p[3]) });
    }
  }

  function paint() {
    const s = ctx.snap;
    const st = s ? s.state : 'idle';
    const active = ACTIVE_STATES.includes(st);
    const tel = (s && s.telemetry) || {};
    const connected = ctx.link === 'up';

    // Statuszeile
    clear(R.status);
    if (s && s.workout) {
      R.status.append(h('span', { class: 'wname' }, s.workout.name), h('span', { class: 'muted' }, s.user ? s.user.name : ''));
    }
    R.status.append(h('span', { class: `badge ${st}` }, s ? s.state_text : 'keine Daten'));
    if (s && s.erg_enabled === false && active) R.status.append(h('span', { class: 'badge ergoff' }, 'ERG aus'));
    if (active) R.status.append(wake.enabled
      ? h('span', { class: 'wakeinfo on' }, 'Bildschirm bleibt an')
      : h('span', { class: 'wakeinfo off' }, wake.available ? 'Bildschirm kann ausgehen – einmal tippen' : 'Bildschirm kann ausgehen'));
    if (s && s.step_count && active && !s.course_walk) R.status.append(h('span', { class: 'muted num' }, `Schritt ${s.step_index}/${s.step_count}`));

    // Werte
    const cur = s && s.current_step;
    const measured = tel.speed_meas_kmh != null ? tel.speed_meas_kmh : tel.speed_set_kmh;
    const shown = connected ? measured : null;
    R.speed.textContent = num(shown);
    const lim = ctx.limits();
    const tgt = cur && cur.target_speed ? { kmh: cur.target_speed.kmh == null || !lim ? cur.target_speed.kmh : Math.min(cur.target_speed.kmh, lim.max_speed_kmh) } : null;
    if (tgt) tgt.pace = tgt.kmh > 0 ? pace(tgt.kmh) : null;
    const mo = (s && s.manual_offsets) || {};
    R.speeds.textContent = tgt && tgt.kmh != null ? `Soll ${num(tgt.kmh)} km/h` + (mo.speed_pct || mo.speed_kmh ? ` (Versatz ${[mo.speed_pct ? `${sg(mo.speed_pct)} %` : '', mo.speed_kmh ? `${sg(mo.speed_kmh)} km/h` : ''].filter(Boolean).join(' · ')})` : '') + (s.erg_enabled === false ? ' laut Plan' : '') : (active ? 'Soll: halten' : '');
    R.pace.textContent = pace(shown);
    R.paces.textContent = tgt && tgt.pace ? `Soll ${tgt.pace}` : '';
    const incl = tel.incline_meas_pct != null ? tel.incline_meas_pct : tel.incline_set_pct;
    R.incline.textContent = connected ? num(incl) : '–';
    R.inclines.textContent = cur ? `Soll ${num(cur.target_incline_pct)} %` : '';
    const bike = isBikeSnap(s);
    const kOf = (id) => R[id].parentElement.querySelector('.k');
    kOf('speed').textContent = bike ? 'Leistung W' : 'Tempo km/h';
    kOf('pace').textContent = bike ? 'Trittfrequenz U/min' : 'Pace min/km';
    kOf('incline').textContent = bike ? 'Tempo km/h' : 'Steigung %';
    if (bike) {
      const b = s.bike || {};
      const maxP = effectiveBikeMaxPower(s);
      const wTarget = firstDefined(b.target_power_w, cur?.power_w_start);
      const shownW = wTarget != null && maxP != null ? Math.min(wTarget, maxP) : wTarget;
      const maxSuffix = maxP != null ? ` · Rolle: bis ${formatPower(maxP)}` : '';
      R.speed.textContent = connected && tel.power_w != null ? formatPower(tel.power_w, { unit: false }) : '–';
      R.speeds.textContent = effectiveBikeMode(s) === 'sim'
        ? (isFreeSection(s) ? `${FREE_SECTION_HINT} · ` : 'Steigungsmodus · ') + `${formatGear(b.gear, b.gears)} · ${formatGrade(b.grade_pct)}${maxSuffix}`
        : (shownW != null ? `${formatTargetWithOffset(shownW, b.erg_offset_pct)}${maxSuffix}` + (s.erg_enabled === false ? ' laut Plan' : '') : (active ? `Soll: halten${maxSuffix}` : ''));
      R.pace.textContent = connected && tel.cadence_rpm != null ? formatCadence(tel.cadence_rpm, { unit: false }) : '–';
      R.paces.textContent = '';
      R.incline.textContent = connected ? num(firstDefined(tel.speed_kmh, tel.speed_meas_kmh)) : '–';
      R.inclines.textContent = s.bike?.trainer_connected === false ? 'Rolle nicht verbunden' : '';
    }
    const dm = s && active || (s && s.distance_m > 0) ? s.distance_m : tel.distance_m;
    const cw = !!(s && s.course_walk);
    const rp = cw ? formatRouteProgress(s.scene3d?.route_progress, dm) : null;
    R.remain.parentElement.querySelector('.k').textContent = cw ? 'Restdistanz' : 'Restzeit Intervall';
    if (cw) {
      if (rp.hasRoute) {
        if (rp.state === 'on') {
          R.remain.textContent = rp.remainingText.replace(/^noch /, '');
          R.remains.textContent = rp.line;
        } else if (rp.state === 'done') {
          R.remain.textContent = 'geschafft';
          R.remains.textContent = rp.line;
        } else {
          R.remain.textContent = 'abseits';
          R.remains.textContent = 'abseits der Route – kein geschätzter Rest';
        }
      } else {
        R.remain.textContent = 'offen';
        R.remains.textContent = bike ? 'Freies Fahren – kein Ziel, Ende nur mit „Training beenden“' : 'Strecke ablaufen – kein Ziel, Ende nur mit „Training beenden“';
      }
    } else if (cur && cur.remaining_s != null) { R.remain.textContent = dur(cur.remaining_s); R.remains.textContent = 'Restzeit im Intervall'; }
    else if (cur && cur.remaining_m != null) { R.remain.textContent = `${Math.round(cur.remaining_m)} m`; R.remains.textContent = 'Restdistanz im Intervall'; }
    else { R.remain.textContent = '–'; R.remains.textContent = ''; }
    R.dist.textContent = km(dm);
    const workoutRem = active && !cw ? formatWorkoutRemaining(s.workout_remaining) : '';
    const distRem = workoutRem || (active && !cw && s && s.remaining_est_s != null ? `noch ca. ${dur(s.remaining_est_s)}` : '');
    R.dists.textContent = s && s.elapsed_s != null && (active || s.elapsed_s > 0) ? `Zeit ${dur(s.elapsed_s)}` + (distRem ? ` · ${distRem}` : '') : '';
    // H12: Geist (Abstand in m und s; grün = vorn, orange = hinten)
    const gg = s && s.ghost && active ? ghostGap(s.ghost) : null;
    R.ghost.parentElement.classList.toggle('hidden', !gg);
    if (gg) {
      R.ghost.textContent = gg.short;
      R.ghost.className = 'v num ' + (gg.even ? '' : gg.ahead ? 'ghost-ahead' : 'ghost-behind');
      R.ghosts.textContent = s.ghost.label + (s.ghost.finished ? ' – im Ziel' : '');
    }
    const hv = hrView(s && s.hr, connected);
    R.hr.textContent = hv.value;
    R.hr.className = 'v num' + (hv.zone ? ` zone${hv.zone}` : '');
    R.hrs.textContent = hv.sub;

    const liveStats = formatTrainingStats(s).live;
    for (const [id, item] of [
      ['ascent', liveStats.ascent],
      ['avgPrimary', liveStats.avgPrimary],
      ['avgPower', liveStats.avgPower],
      ['avgHr', liveStats.avgHr],
    ]) {
      const box = R[id].parentElement;
      box.classList.toggle('hidden', !item.show);
      if (item.show) {
        box.querySelector('.k').textContent = item.label;
        R[id].textContent = item.value;
        R[id + 's'].textContent = item.sub;
      }
    }

    // Schritte
    clear(R.steplist);
    if (cw) {
      if (rp.hasRoute) {
        R.stepcur.textContent = walkTitle(s, rp, bike);
        R.steprem.textContent = rp.state === 'done' ? 'Route geschafft' : rp.remainingText;
        R.steprem.classList.remove('hidden');
        R.bar.style.width = rp.progress != null ? `${Math.round(rp.progress * 100)}%` : '0';
        R.workoutrem.textContent = rp.line;
        R.workoutrem.classList.remove('hidden');
      } else {
        R.stepcur.textContent = walkTitle(s, rp, bike);
        R.steprem.textContent = '';
        R.steprem.classList.add('hidden');
        R.bar.style.width = '0';
        R.workoutrem.textContent = '';
        R.workoutrem.classList.add('hidden');
      }
      R.stepnext.textContent = '';
      R.stepnext.classList.add('hidden');
      R.steplist.classList.add('hidden');
    } else if (cur) {
      R.stepcur.textContent = `Jetzt: ${formatStepLabel(cur)}`;
      const stepRem = formatStepAmount(cur.remaining_s, cur.remaining_m);
      R.steprem.textContent = stepRem ? `noch ${stepRem}` : '';
      R.steprem.classList.toggle('hidden', !stepRem);
      R.bar.style.width = `${Math.round((cur.progress || 0) * 100)}%`;
      R.workoutrem.textContent = workoutRem ? `Workout gesamt: ${workoutRem}` : '';
      R.workoutrem.classList.toggle('hidden', !workoutRem);
      const upcoming = selectUpcomingSteps(s, 3).map((item) => formatUpcomingStep(item, { bike })).filter(Boolean);
      if (upcoming.length) {
        R.stepnext.textContent = 'Danach:';
        R.stepnext.classList.remove('hidden');
        for (const item of upcoming) {
          R.steplist.append(h('li', { class: 'stepitem' },
            h('strong', { class: 'stepitem-name' }, item.label),
            item.meta ? h('span', { class: 'stepitem-meta muted num' }, item.meta) : null));
        }
        R.steplist.classList.remove('hidden');
      } else {
        R.stepnext.textContent = 'Danach: Ende des Workouts';
        R.stepnext.classList.remove('hidden');
        R.steplist.classList.add('hidden');
      }
    } else {
      R.stepcur.textContent = '';
      R.steprem.textContent = '';
      R.steprem.classList.add('hidden');
      R.workoutrem.textContent = '';
      R.workoutrem.classList.add('hidden');
      R.stepnext.textContent = '';
      R.stepnext.classList.add('hidden');
      R.steplist.classList.add('hidden');
      R.bar.style.width = '0';
    }

    // Hinweise
    clear(R.hints);
    for (const t of (s && s.hints) || []) R.hints.append(h('li', null, t));

    // Leerlauf / bereit / Ende
    R.idle.classList.toggle('hidden', !(st === 'idle' || st === 'ready'));
    clear(R.idle);
    if (st === 'ready') R.idle.append(h('strong', null, 'Training bereit.'), h('p', null, 'Der Start erfolgt mit Sicherheitsbestätigung auf der Seite „Start“.'), h('a', { class: 'btn go', href: `#/start?${new URLSearchParams({ user: s.user.id, ready: '1' })}` }, 'Zum Start'));
    else if (st === 'idle') R.idle.append(h('p', null, 'Kein Training aktiv.'), h('a', { class: 'btn primary', href: '#/start' }, 'Training wählen'));
    const ended = st === 'finished' || st === 'aborted';
    const showToday = s && (st === 'idle' || ended);
    suggestions.classList.toggle('hidden', !showToday);
    if (showToday) {
      const day = dateKey(new Date());
      if (day !== shownDay) loadToday(day);
    }
    R.end.classList.toggle('hidden', !ended);
    clear(R.end);
    if (ended) {
      const up = s.upload;
      R.end.append(...[h('strong', null, OUTCOME[st] || s.state_text), s.reason ? h('p', null, s.reason) : null,
        up ? h('p', null, 'Garmin-Upload: ', h('span', { class: `upstate ${up.state}` }, UPLOAD_TEXT[up.state] || up.state), up.message ? h('span', { class: 'muted' }, ` ${up.message}`) : null) : null,
        up && up.images ? h('p', null, 'Garmin-Bilder: ', h('span', { class: `upstate ${up.images.state}` }, IMAGE_TEXT[up.images.state] || up.images.state), up.images.message ? h('span', { class: 'muted' }, ` ${up.images.message}`) : null) : null,
        s.user && s.run_id ? h('a', { class: 'btn primary', href: `#/historie/${encodeURIComponent(s.user.id)}/${encodeURIComponent(s.run_id)}` }, sportWords(s.sport || 'run').history) : null].filter(Boolean));
    }

    // Übersicht mit allen Werten und Bild (einmal je Lauf laden, nicht bei jedem Telemetrie-Takt)
    const ovk = ended && s.user && s.run_id ? `${s.user.id}/${s.run_id}` : null;
    if (ovk !== ovKey) {
      ovKey = ovk;
      if (ovHandle) { ovHandle.destroy(); ovHandle = null; }
      clear(R.overview);
      if (ovk) { ovHandle = overviewBox(s.user.id, s.run_id); R.overview.append(h('h2', null, 'Übersicht'), ovHandle.el); }
    }
    R.overview.classList.toggle('hidden', !ovk);

    island.update(bike ? null : s);       // H11b: nur beim Laufen sichtbar
    paintNewBadges(s || {}, ended);       // H14

    // Versatz und ERG
    const offs = !bike && (mo.speed_pct || mo.speed_kmh || mo.incline_pct);
    R.offsetline.classList.toggle('hidden', !(active && offs));
    R.offsetline.textContent = offs ? `Versatz ${[mo.speed_pct ? `Tempo ${sg(mo.speed_pct)} %` : '', mo.speed_kmh ? `Tempo ${sg(mo.speed_kmh)} km/h` : '', mo.incline_pct ? `Steigung ${sg(mo.incline_pct)} %` : ''].filter(Boolean).join(' · ')} (bis Trainingsende)` : '';
    const ergOn = !s || s.erg_enabled !== false;

    // Bedienung
    const canAdj = st === 'running';
    const waiting = busy || resuming || st === 'resuming' || st === 'starting' || st === 'pausing';
    R.pause.disabled = !(st === 'running' || st === 'paused') || (busy && !resuming) || resuming || st === 'resuming';
    R.pause.textContent = (resuming || st === 'resuming') ? (bike ? 'Training wird fortgesetzt …' : 'Band läuft an …') : st === 'paused' ? 'Fortsetzen' : 'Pause';
    R.pause.classList.toggle('go', st === 'paused' || resuming || st === 'resuming');
    for (const b of [R.im, R.ip, R.skip, R.reset]) b.disabled = !canAdj || waiting || !connected;
    for (const b of [R.im, R.ip]) if (!ergOn) b.disabled = true;
    R.reset.disabled = R.reset.disabled || !offs;
    ergCtrl.update(s, { waiting, connected });
    R.turn.classList.toggle('hidden', s?.scene3d?.can_turn !== true);
    R.turn.disabled = turning || busy;

    paintWalk(s, st, rp);       // Strecke ablaufen
    countdown.update(s, { linkUp: connected });
    // Rad: keine Laufband-Tempo-/Steigungstasten, Leistungsdiagramm statt Tempoprofil
    if (bike) for (const b of [R.im, R.ip, R.reset]) b.classList.add('hidden');
    else for (const b of [R.im, R.ip, R.reset]) b.classList.remove('hidden');
    bikeCtrl.update(s);
    plusMinus.update(s);

    // Diagramm
    if (bike) {
      const bikePlan = !cw ? bikeProfileFromSnapshot(s && s.profile) : [];
      if (bikePlan.length) {
        if (bikeChart) { bikeChart.destroy(); bikeChart = null; }
        R.legend.classList.add('hidden');
        R.legendBike.classList.add('hidden');
        R.legendBikeProf.classList.remove('hidden');
        R.chartTitle.classList.remove('hidden');
        R.chartBox.classList.remove('hidden');
        R.chartTitle.textContent = 'Leistungsprofil des Workouts';
        const bKey = `bike:${s.load_id}:${s.workout?.id}:${bikePlan.length}:${bikePlan[bikePlan.length - 1][1]}`;
        if (bKey !== chartKey) {
          chartKey = bKey;
          if (chart) { chart.destroy(); chart = null; }
          chart = powerProfileChart(R.chartBox, bikePlan);
        }
        if (chart && cur) {
          const p = bikePlan[Math.max(0, Math.min(bikePlan.length - 1, (s.step_index || 1) - 1))];
          chart.setMarker((p[0] + (p[1] - p[0]) * (cur.progress || 0)) / 60);
        } else if (chart) chart.setMarker(null);
      } else {
        R.legendBikeProf.classList.add('hidden');
        if (chart) { chart.destroy(); chart = null; chartKey = null; }
        paintBikeChart(s, active, tel, connected);
      }
      return;
    }
    if (bikeChart) { bikeChart.destroy(); bikeChart = null; bikeSamples = []; }
    R.legendBike.classList.add('hidden');
    R.legendBikeProf.classList.add('hidden');
    R.chartTitle.textContent = 'Verlauf des Workouts';
    const prof = (s && s.profile) || [];
    const key = prof.length ? `${s.load_id}:${s.workout?.id}:${prof.length}:${prof[prof.length - 1][1]}` : null;
    if (key !== chartKey) {
      chartKey = key;
      if (chart) { chart.destroy(); chart = null; }
      if (prof.length) chart = profileChart(R.chartBox, prof);
      else clear(R.chartBox);
    }
    if (chart && prof.length && cur) {
      const p = prof[Math.max(0, Math.min(prof.length - 1, s.step_index - 1))];
      chart.setMarker((p[0] + (p[1] - p[0]) * (cur.progress || 0)) / 60);
    } else if (chart) chart.setMarker(null);
  }

  const off = ctx.on(paint);
  paint();
  return { destroy() { destroyed = true; countdown.dispose(); clearTimeout(turnTimer); off(); detachBanter(); banterLine.dispose(); klangUi.dispose(); botsCard.dispose(); ergCtrl.dispose(); bikeCtrl.dispose(); plusMinus.dispose();      // H13, H15, Bots, ERG, Rad
    if (ovHandle) ovHandle.destroy(); if (chart) chart.destroy(); if (bikeChart) bikeChart.destroy(); } };
}
