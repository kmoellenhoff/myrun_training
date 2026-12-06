// Trainingswerte als DOM-Overlay. Die Seite liefert Daten und optional den STOP-Handler.
import { ACTIVE_STATES, dur, h, km, num, pace } from '../util.js';
import { createStatusVisibility } from './toolbar_model.js';
import {
  formatStepAmount,
  formatStepLabel,
  formatUpcomingStep,
  formatWorkoutRemaining,
  selectUpcomingSteps,
} from '../workout-steps.js';
import {
  formatRouteProgress,
  interpolateAltitude,
  resolveElevationData,
} from '../route-progress.js';
import { formatPower, formatCadence, formatGear, formatGrade, isBikeSnap, effectiveBikeMode, isFreeSection, FREE_SECTION_HINT, formatOffsetPct } from '../bike-ui-model.js';
import { formatTrainingStats } from '../training-stats.js';
import { mountSegmentCountdown } from '../segment-countdown.js';

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const firstNumber = (...values) => values.find(Number.isFinite);
const cleanText = (value) => typeof value === 'string' ? value.trim() : '';
const signed = (value) => `${value > 0 ? '+' : ''}${num(value)}`;

function metric(id, label, unit = '') {
  const value = h('span', { class: 's3d-hud-value' });
  const labelEl = h('div', { class: 's3d-hud-label' }, label);
  if (unit) labelEl.append(h('span', { class: 's3d-hud-unit' }, ` ${unit}`));
  const node = h('div', { class: 's3d-hud-panel s3d-hud-metric', 'data-metric': id }, labelEl, value);
  const setLabel = (text, unitText = '') => {
    labelEl.replaceChildren(text);
    if (unitText) labelEl.append(h('span', { class: 's3d-hud-unit' }, ` ${unitText}`));
  };
  return { node, value, setLabel };
}

// Profil und Markierung teilen dieselbe Skalierung. Die Punkte sind nach Strecke sortiert.
function createElevationPanel() {
  const width = 320, height = 52, inset = 5;
  const title = h('div', { class: 's3d-hud-profile-title' });
  const bounds = h('div', { class: 's3d-hud-profile-bounds' });
  // Der HTML-Parser setzt den SVG-Namensraum für die statische Vorlage.
  const template = '<svg aria-hidden="true"><path class="s3d-hud-elevation-fill"></path>'
    + '<polyline class="s3d-hud-elevation-line"></polyline><circle class="s3d-hud-marker" r="3.5"></circle></svg>';
  const parsed = new DOMParser().parseFromString(template, 'text/html');
  const svg = document.importNode(parsed.querySelector('svg'), true);
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const [fill, line, marker] = svg.children;
  const node = h('div', { class: 's3d-hud-panel s3d-hud-profile', hidden: true }, title, svg, bounds);
  let profileKey = '', profile = [], start = 0, end = 0, xSpan = 1, min = 0, span = 1;
  const x = (metres) => inset + (width - 2 * inset) * clamp((metres - start) / xSpan, 0, 1);
  const y = (altitude) => height - inset - (height - 2 * inset) * clamp((altitude - min) / span, 0, 1);

  function setProfile(points, nextStart, nextEnd) {
    const key = `${nextStart}:${nextEnd}:${points.map(([a, b]) => `${a},${b}`).join(';')}`;
    if (key === profileKey) return;
    profileKey = key;
    profile = points;
    start = nextStart;
    end = nextEnd;
    xSpan = Math.max(1e-6, end - start);
    let low = profile[0][1], high = low;
    for (const [, altitude] of profile) {
      low = Math.min(low, altitude);
      high = Math.max(high, altitude);
    }
    min = low === high ? low - 0.5 : low;
    span = high - low || 1;
    const coords = profile.map(([metres, altitude]) => `${x(metres).toFixed(1)},${y(altitude).toFixed(1)}`);
    line.setAttribute('points', coords.join(' '));
    fill.setAttribute('d', `M${coords.join(' L')} L${x(end)},${height - inset} L${x(start)},${height - inset}Z`);
  }

  function update(course, scene) {
    const data = resolveElevationData(course, scene);
    if (data === null) {
      node.hidden = true;
      return;
    }
    setProfile(data.points, data.start, data.end);
    node.hidden = false;
    title.textContent = data.title;
    bounds.textContent = data.bounds;
    if (data.position != null) {
      const at = clamp(data.position, start, end);
      const altitude = interpolateAltitude(profile, at);
      if (Number.isFinite(altitude)) {
        marker.setAttribute('cx', x(at));
        marker.setAttribute('cy', y(altitude));
        marker.setAttribute('visibility', 'visible');
      } else {
        marker.setAttribute('visibility', 'hidden');
      }
    } else {
      marker.setAttribute('visibility', 'hidden');
    }
  }

  return { node, update };
}

function createLapPanel() {
  const title = h('div', { class: 's3d-hud-lap-title' });
  const distance = h('div', { class: 's3d-hud-label' });
  const progress = h('progress', { class: 's3d-hud-progress', max: 400, 'aria-label': 'Fortschritt der Runde' });
  const node = h('div', { class: 's3d-hud-panel s3d-hud-lap', hidden: true }, title, distance, progress);

  function update(course, scene, distanceM) {
    node.hidden = (scene?.kind ?? course?.kind) !== 'track_400';
    if (node.hidden) return;
    const metres = Number.isFinite(distanceM) ? Math.max(0, distanceM) : undefined;
    const lap = Number.isFinite(metres) ? Math.floor(metres / 400) + 1 : undefined;
    const inLap = Number.isFinite(metres) ? metres % 400 : scene?.course_progress_m;
    title.textContent = Number.isFinite(lap) ? `Runde ${lap} · 400 m` : '400-m-Bahn';
    distance.textContent = Number.isFinite(inLap) ? `${Math.floor(clamp(inLap, 0, 400))} von 400 m` : '';
    progress.hidden = !Number.isFinite(inLap);
    if (!progress.hidden) progress.value = clamp(inLap, 0, 400);
  }

  return { node, update };
}

export function createHud(container, { onStop, showStop = false } = {}) {
  const speed = metric('speed', 'Tempo', 'km/h');
  const paceMetric = metric('pace', 'Pace', 'min/km');
  const incline = metric('incline', 'Steigung', '%');
  const hr = metric('hr', 'Puls', 'bpm');
  const gearMetric = metric('gear', 'Gang');
  gearMetric.node.hidden = true;
  let bikeMode = false;
  const distance = metric('distance', 'Distanz', 'km');
  const time = metric('time', 'Zeit');
  const speedTarget = h('div', { class: 's3d-hud-label', hidden: true });
  speed.node.append(speedTarget);
  const zone = h('div', { class: 's3d-hud-zone', hidden: true });
  hr.node.append(zone);

  const statsFull = h('span', { class: 's3d-hud-stats-full' });
  const statsCompact = h('span', { class: 's3d-hud-stats-compact' });
  const statsPanel = h('div', {
    class: 's3d-hud-panel s3d-hud-stats',
    hidden: true,
    'aria-label': 'Durchschnittswerte und Höhenmeter',
  }, statsFull, statsCompact);

  const erg = h('span', { class: 's3d-hud-badge s3d-hud-erg', hidden: true });
  const offsets = h('span', { class: 's3d-hud-badge s3d-hud-offsets', hidden: true });
  const left = h('div', { class: 's3d-hud-left' }, speed.node,
    h('div', { class: 's3d-hud-vitals' }, paceMetric.node, incline.node, gearMetric.node, hr.node),
    statsPanel,
    h('div', { class: 's3d-hud-badges' }, erg, offsets));

  const step = h('div', { class: 's3d-hud-label' });
  const totalRem = h('span', { class: 's3d-hud-total-rem', hidden: true });
  const stepName = h('strong', { class: 's3d-hud-step-name' });
  const remaining = h('strong', { class: 's3d-hud-remaining' });
  const progress = h('progress', { class: 's3d-hud-progress', max: 1, 'aria-label': 'Fortschritt im Intervall' });
  const upcomingList = h('ol', { class: 's3d-hud-upcoming', 'aria-label': 'Nächste Schritte', hidden: true });
  const next = h('div', { class: 's3d-hud-next', hidden: true });
  let lastUpcomingKey = '';
  const interval = h('div', { class: 's3d-hud-panel s3d-hud-interval', hidden: true },
    h('div', { class: 's3d-hud-interval-head' }, step, totalRem),
    h('div', { class: 's3d-hud-step' }, stepName, remaining), progress, upcomingList, next);
  const pi = h('span', { class: 's3d-hud-badge s3d-hud-link-pi' });
  const band = h('span', { class: 's3d-hud-badge s3d-hud-link-band' });
  const right = h('div', { class: 's3d-hud-right' },
    h('div', { class: 's3d-hud-totals' }, distance.node, time.node), interval,
    h('div', { class: 's3d-hud-badges s3d-hud-links' }, pi, band));

  const elevation = createElevationPanel();
  const lap = createLapPanel();
  const stop = showStop ? h('button', { type: 'button', class: 's3d-hud-stop' }, 'STOP / Pause') : null;
  const stopClick = () => onStop?.();
  if (stop) stop.addEventListener('click', stopClick);
  const root = h('section', { class: 's3d-hud', 'aria-label': 'Trainingswerte' }, left, right,
    h('div', { class: 's3d-hud-bottom' }, elevation.node, lap.node), stop);
  container.append(root);
  const countdown = mountSegmentCountdown(root);      // Segmentende-Countdown (nur Anzeige, pointer-events: none)

  // Grüne Statusbadges (Pi, Band, ERG) blenden nach dem Zeitfenster weich aus; Fehler bleiben sichtbar.
  const statusVis = createStatusVisibility();
  let statusTimer = null;

  function applyStatusVisibility(nowMs = Date.now()) {
    const vis = statusVis.evaluate(nowMs);
    pi.classList.toggle('is-faded', !vis.pi);
    pi.setAttribute('aria-hidden', vis.pi ? 'false' : 'true');
    band.classList.toggle('is-faded', !vis.band);
    band.setAttribute('aria-hidden', vis.band ? 'false' : 'true');
    erg.classList.toggle('is-faded', !vis.erg);
    erg.setAttribute('aria-hidden', vis.erg ? 'false' : 'true');

    clearTimeout(statusTimer);
    statusTimer = null;
    const waitMs = statusVis.nextChangeMs(nowMs);
    if (waitMs != null) statusTimer = setTimeout(() => applyStatusVisibility(), waitMs + 20);
  }

  function update(snapshot) {
    const s = snapshot ?? {};
    const t = s.telemetry ?? {};
    const piUnavailable = s.link_status === 'down' || s.link_status === 'connecting';
    const bandUnavailable = piUnavailable || (isBikeSnap(s) ? s.bike?.trainer_connected === false : s.connected === false);
    const isBike = isBikeSnap(s);
    if (isBike !== bikeMode) {
      bikeMode = isBike;
      speed.node.dataset.sport = isBike ? 'bike' : 'run';
      if (isBike) {
        speed.setLabel('Leistung', 'W');
        paceMetric.setLabel('Trittfrequenz', 'U/min');
        incline.setLabel('Tempo', 'km/h');
      } else {
        speed.setLabel('Tempo', 'km/h');
        paceMetric.setLabel('Pace', 'min/km');
        incline.setLabel('Steigung', '%');
      }
    }
    const speedKmh = bandUnavailable ? undefined : firstNumber(t.speed_meas_kmh, t.speed_set_kmh);
    const b = isBike ? (s.bike ?? {}) : null;
    if (isBike) {
      const live = bandUnavailable ? undefined : firstNumber(t.power_w);
      speed.value.textContent = formatPower(live, { unit: false });
      paceMetric.value.textContent = formatCadence(bandUnavailable ? undefined : firstNumber(t.cadence_rpm), { unit: false });
      incline.value.textContent = num(bandUnavailable ? undefined : firstNumber(t.speed_kmh, t.speed_meas_kmh));
      const simMode = effectiveBikeMode(s) === 'sim';
      gearMetric.node.hidden = !simMode;
      if (simMode) gearMetric.value.textContent = `${formatGear(b.gear, b.gears)} · ${formatGrade(b.grade_pct)}`;
    } else {
      speed.value.textContent = num(speedKmh);
      paceMetric.value.textContent = pace(speedKmh);
      incline.value.textContent = num(bandUnavailable ? undefined : firstNumber(t.incline_meas_pct, t.incline_set_pct));
      gearMetric.node.hidden = true;
    }
    const distanceM = firstNumber(s.distance_m, t.distance_m);
    distance.value.textContent = km(distanceM);
    time.value.textContent = dur(s.elapsed_s);

    const bpm = s.hr?.bpm;
    const haveHr = !piUnavailable && Number.isFinite(bpm) && bpm > 0;
    const z = s.hr?.zone;
    const haveZone = haveHr && Number.isInteger(z) && z >= 1 && z <= 5;
    hr.value.textContent = num(haveHr ? bpm : undefined, 0);
    hr.node.dataset.zone = haveZone ? String(z) : '';
    zone.hidden = !haveZone;
    zone.textContent = haveZone ? `Zone ${z}` : '';

    const stSummary = formatTrainingStats(s);
    statsPanel.hidden = !stSummary.visible;
    statsFull.textContent = stSummary.hudFull;
    statsCompact.textContent = stSummary.hudCompact;

    const current = s.current_step;
    const target = current?.target_speed?.kmh;
    const speedLimit = s.limits?.max_speed_kmh;
    if (isBike) {
      const wTarget = effectiveBikeMode(s) !== 'sim' ? firstNumber(b.target_power_w, current?.power_w_start) : undefined;
      const maxP = Number.isFinite(b.max_power_w) && b.max_power_w >= 0 ? b.max_power_w : null;
      if (Number.isFinite(wTarget)) {
        const shownW = maxP != null ? Math.min(wTarget, maxP) : wTarget;
        speedTarget.hidden = false;
        const off = Number.isFinite(b.erg_offset_pct) && Math.round(b.erg_offset_pct) !== 0 ? ` (${formatOffsetPct(b.erg_offset_pct)})` : '';
        speedTarget.textContent = `Soll ${formatPower(shownW)}${off}${maxP != null ? ` · Rolle: bis ${formatPower(maxP)}` : ''}${s.erg_enabled === false ? ' laut Plan' : ''}`;
      } else if (isFreeSection(s)) {
        speedTarget.hidden = false;
        speedTarget.textContent = FREE_SECTION_HINT;
      } else if (maxP != null) {
        speedTarget.hidden = false;
        speedTarget.textContent = `Rolle: bis ${formatPower(maxP)}`;
      } else {
        speedTarget.hidden = true;
        speedTarget.textContent = '';
      }
    } else {
      speedTarget.hidden = !Number.isFinite(target);
      const shownTarget = Number.isFinite(speedLimit) ? Math.min(target, speedLimit) : target;
      speedTarget.textContent = speedTarget.hidden ? ''
        : `Soll ${num(shownTarget)} km/h${s.erg_enabled === false ? ' laut Plan' : ''}`;
    }
    interval.hidden = !current;
    if (current && s.course_walk) {
      // Strecke ablaufen bzw. Freies Fahren: mit gewählter Route Rest und Fortschritt, sonst offen
      const rp = formatRouteProgress(s.scene3d?.route_progress, distanceM);
      step.textContent = isBike ? 'Freies Fahren' : 'Strecke ablaufen';
      const rawName = cleanText(s.workout?.name);
      const bikeWalkName = isBike ? rawName.replace(/^Strecke ablaufen\s*:?\s*/i, '').trim() : rawName;
      stepName.textContent = rp.name || bikeWalkName || (isBike ? 'Freies Fahren' : 'Strecke ablaufen');
      if (lastUpcomingKey) {
        upcomingList.replaceChildren();
        lastUpcomingKey = '';
      }
      upcomingList.hidden = true;
      if (rp.hasRoute) {
        if (rp.state === 'on') {
          totalRem.hidden = true;
          totalRem.textContent = '';
          remaining.textContent = rp.remainingText;
          progress.hidden = false;
          progress.value = clamp(rp.progress, 0, 1);
          next.hidden = false;
          next.textContent = rp.line;
        } else if (rp.state === 'done') {
          totalRem.hidden = false;
          totalRem.textContent = 'Route geschafft';
          remaining.textContent = rp.remainingText;
          progress.hidden = false;
          progress.value = 1;
          next.hidden = false;
          next.textContent = rp.line;
        } else {      // abseits der Route: Hinweis nur einmal, Distanz steht in der Distanz-Kachel
          totalRem.hidden = true;
          totalRem.textContent = '';
          remaining.textContent = rp.remainingText;
          progress.hidden = true;
          next.hidden = true;
          next.textContent = '';
        }
      } else {
        totalRem.hidden = true;
        totalRem.textContent = '';
        remaining.textContent = rp.remainingText;
        progress.hidden = true;
        next.hidden = true;
        next.textContent = '';
      }
    } else if (current) {
      const index = firstNumber(s.step_index, current.index);
      step.textContent = Number.isFinite(index) && index > 0
        ? `Intervall ${index}${Number.isFinite(s.step_count) && s.step_count > 0 ? `/${s.step_count}` : ''}` : 'Intervall';
      const wrText = formatWorkoutRemaining(s.workout_remaining);
      totalRem.hidden = !wrText;
      totalRem.textContent = wrText ? `Gesamt ${wrText}` : '';
      stepName.textContent = formatStepLabel(current);
      const amount = formatStepAmount(current.remaining_s, current.remaining_m);
      remaining.textContent = amount ? `noch ${amount}` : '';
      progress.hidden = !Number.isFinite(current.progress);
      if (!progress.hidden) progress.value = clamp(current.progress, 0, 1);
      const upcoming = selectUpcomingSteps(s, 3).map((item) => formatUpcomingStep(item, { bike: isBike })).filter(Boolean);
      if (upcoming.length > 0) {
        next.hidden = true;
        next.textContent = '';
        upcomingList.hidden = false;
        const key = upcoming.map((item) => `${item.label}\0${item.meta}`).join('\n');
        if (key !== lastUpcomingKey) {
          lastUpcomingKey = key;
          upcomingList.replaceChildren(...upcoming.map((item) => h('li', { class: 's3d-hud-upcoming-item' },
            h('span', { class: 's3d-hud-upcoming-name' }, item.label),
            h('span', { class: 's3d-hud-upcoming-meta' }, item.meta))));
        }
      } else {
        if (lastUpcomingKey) {
          upcomingList.replaceChildren();
          lastUpcomingKey = '';
        }
        upcomingList.hidden = true;
        next.hidden = false;
        next.textContent = 'Danach: Ende des Workouts';
      }
    } else {
      totalRem.hidden = true;
      totalRem.textContent = '';
      if (lastUpcomingKey) {
        upcomingList.replaceChildren();
        lastUpcomingKey = '';
      }
      upcomingList.hidden = true;
      next.hidden = true;
      next.textContent = '';
    }

    erg.hidden = typeof s.erg_enabled !== 'boolean';
    erg.dataset.state = s.erg_enabled === true ? 'up' : 'down';
    erg.textContent = s.erg_enabled === true ? 'ERG an' : 'ERG aus';
    const off = s.manual_offsets;
    const changes = [];
    if (!isBike && Number.isFinite(off?.speed_kmh) && off.speed_kmh !== 0) changes.push(`Tempo ${signed(off.speed_kmh)} km/h`);
    if (!isBike && Number.isFinite(off?.incline_pct) && off.incline_pct !== 0) changes.push(`Steigung ${signed(off.incline_pct)} %`);
    offsets.hidden = changes.length === 0;
    offsets.textContent = changes.length ? `Versatz ${changes.join(' · ')}` : '';

    const link = s.link_status;
    pi.dataset.state = link === 'up' ? 'up' : link === 'down' ? 'down' : 'unknown';
    pi.textContent = link === 'up' ? 'Pi verbunden' : link === 'down' ? 'Pi getrennt'
      : link === 'connecting' ? 'Pi verbindet …' : 'Pi –';
    // Ohne aktives Training ist „nicht verbunden“ der Normalzustand (Band verbindet beim Start): neutral statt „Band getrennt“.
    const trainingActive = ACTIVE_STATES.includes(s.state);
    const deviceConnected = isBike ? b.trainer_connected : s.connected;
    const idleBand = !piUnavailable && deviceConnected === false && !trainingActive && (isBike || s.band_connect === 'on_start');
    band.dataset.state = !piUnavailable && deviceConnected === true ? 'up'
      : idleBand ? 'idle'
      : !piUnavailable && deviceConnected === false ? 'down' : 'unknown';
    band.textContent = band.dataset.state === 'up' ? (isBike ? 'Rolle verbunden' : 'Band verbunden')
      : band.dataset.state === 'idle' ? (isBike ? 'Rolle: verbindet beim Start' : 'Laufband: verbindet beim Start')
      : band.dataset.state === 'down' ? (isBike ? 'Rolle getrennt' : 'Band getrennt') : (isBike ? 'Rolle –' : 'Band –');

    statusVis.observe({
      piState: pi.dataset.state,
      piText: pi.textContent,
      bandState: band.dataset.state,
      bandText: band.textContent,
      ergState: erg.hidden ? 'none' : erg.dataset.state,
      loadId: s.load_id ?? null,
      trainingState: s.state ?? '',
    });
    applyStatusVisibility();

    const scene = s.scene3d;
    const course = s.course3d;
    lap.update(course, scene, distanceM);
    elevation.update(course, scene);
    countdown.update(s, { linkUp: !piUnavailable });
  }

  function revealStatus() {
    statusVis.poke();
    applyStatusVisibility();
  }

  function dispose() {
    clearTimeout(statusTimer);
    statusTimer = null;
    countdown.dispose();
    if (stop) stop.removeEventListener('click', stopClick);
    root.remove();
  }

  update();
  return { update, revealStatus, dispose };
}
