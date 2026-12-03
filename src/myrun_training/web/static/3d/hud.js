// Trainingswerte als DOM-Overlay. Die Seite liefert Daten und optional den STOP-Handler.
import { dur, h, km, num, pace } from '../util.js';
import { createStatusVisibility } from './toolbar_model.js';

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const firstNumber = (...values) => values.find(Number.isFinite);
const cleanText = (value) => typeof value === 'string' ? value.trim() : '';
const signed = (value) => `${value > 0 ? '+' : ''}${num(value)}`;

function metric(id, label, unit = '') {
  const value = h('span', { class: 's3d-hud-value' });
  const labelEl = h('div', { class: 's3d-hud-label' }, label);
  if (unit) labelEl.append(h('span', { class: 's3d-hud-unit' }, ` ${unit}`));
  const node = h('div', { class: 's3d-hud-panel s3d-hud-metric', 'data-metric': id }, labelEl, value);
  return { node, value };
}

function stepLabel(step) {
  return cleanText(step.label) || (Number.isFinite(step.index) ? `Schritt ${step.index}` : 'Intervall');
}

function stepAmount(seconds, metres) {
  if (Number.isFinite(seconds)) return dur(seconds);
  if (Number.isFinite(metres)) return `${num(Math.max(0, metres), 0)} m`;
  return '';
}

function nextStepText(step) {
  if (!step) return 'Ende des Workouts';
  const details = [stepLabel(step), stepAmount(step.duration_s, step.distance_m)];
  if (Number.isFinite(step.speed_start_kmh)) details.push(`${num(step.speed_start_kmh)} km/h`);
  if (Number.isFinite(step.incline_start_pct)) details.push(`${num(step.incline_start_pct)} %`);
  return details.filter(Boolean).join(' · ');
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
  let input, profile = [], end = 0, min = 0, span = 1;
  const x = (metres) => inset + (width - 2 * inset) * clamp(metres / end, 0, 1);
  const y = (altitude) => height - inset - (height - 2 * inset) * clamp((altitude - min) / span, 0, 1);

  function setProfile(points) {
    if (input === points) return;
    input = points;
    profile = Array.isArray(points)
      ? points.filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1])) : [];
    end = profile[profile.length - 1]?.[0] ?? 0;
    if (profile.length < 2 || end <= 0) return;
    let low = profile[0][1], high = low;
    for (const [, altitude] of profile) {
      low = Math.min(low, altitude);
      high = Math.max(high, altitude);
    }
    min = low === high ? low - 0.5 : low;
    span = high - low || 1;
    const coords = profile.map(([metres, altitude]) => `${x(metres).toFixed(1)},${y(altitude).toFixed(1)}`);
    line.setAttribute('points', coords.join(' '));
    fill.setAttribute('d', `M${coords.join(' L')} L${x(end)},${height - inset} L${x(profile[0][0])},${height - inset}Z`);
  }

  function update(course, scene) {
    setProfile(course?.elevation?.profile ?? scene?.elevation?.profile);
    node.hidden = profile.length < 2 || end <= 0;
    if (node.hidden) return;
    const name = cleanText(course?.name);
    title.textContent = name ? `Höhenprofil · ${name}` : 'Höhenprofil';
    const position = scene?.course_progress_m;
    const knownPosition = Number.isFinite(position);
    marker.setAttribute('visibility', knownPosition ? 'visible' : 'hidden');
    const at = knownPosition ? clamp(position, 0, end) : 0;
    if (knownPosition) {
      // Interpolation entlang derselben Linie, die das Profil zeichnet.
      const right = profile.findIndex(([metres]) => metres >= at);
      const [m1, h1] = profile[Math.max(0, right - 1)];
      const [m2, h2] = profile[Math.max(0, right)];
      const altitude = m2 > m1 ? h1 + (h2 - h1) * (at - m1) / (m2 - m1) : h2;
      marker.setAttribute('cx', x(at));
      marker.setAttribute('cy', y(altitude));
    }
    bounds.textContent = knownPosition ? `${km(at)} von ${km(end)} km` : `Strecke ${km(end)} km`;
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
  const distance = metric('distance', 'Distanz', 'km');
  const time = metric('time', 'Zeit');
  const speedTarget = h('div', { class: 's3d-hud-label', hidden: true });
  speed.node.append(speedTarget);
  const zone = h('div', { class: 's3d-hud-zone', hidden: true });
  hr.node.append(zone);

  const erg = h('span', { class: 's3d-hud-badge s3d-hud-erg', hidden: true });
  const offsets = h('span', { class: 's3d-hud-badge s3d-hud-offsets', hidden: true });
  const left = h('div', { class: 's3d-hud-left' }, speed.node,
    h('div', { class: 's3d-hud-vitals' }, paceMetric.node, incline.node, hr.node),
    h('div', { class: 's3d-hud-badges' }, erg, offsets));

  const step = h('div', { class: 's3d-hud-label' });
  const stepName = h('strong', { class: 's3d-hud-step-name' });
  const remaining = h('strong', { class: 's3d-hud-remaining' });
  const progress = h('progress', { class: 's3d-hud-progress', max: 1, 'aria-label': 'Fortschritt im Intervall' });
  const next = h('div', { class: 's3d-hud-next' });
  const interval = h('div', { class: 's3d-hud-panel s3d-hud-interval', hidden: true }, step,
    h('div', { class: 's3d-hud-step' }, stepName, remaining), progress, next);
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
    const bandUnavailable = piUnavailable || s.connected === false;
    const speedKmh = bandUnavailable ? undefined : firstNumber(t.speed_meas_kmh, t.speed_set_kmh);
    speed.value.textContent = num(speedKmh);
    paceMetric.value.textContent = pace(speedKmh);
    incline.value.textContent = num(bandUnavailable ? undefined : firstNumber(t.incline_meas_pct, t.incline_set_pct));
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

    const current = s.current_step;
    const target = current?.target_speed?.kmh;
    const speedLimit = s.limits?.max_speed_kmh;
    speedTarget.hidden = !Number.isFinite(target);
    const shownTarget = Number.isFinite(speedLimit) ? Math.min(target, speedLimit) : target;
    speedTarget.textContent = speedTarget.hidden ? ''
      : `Soll ${num(shownTarget)} km/h${s.erg_enabled === false ? ' laut Plan' : ''}`;
    interval.hidden = !current;
    if (current && s.course_walk) {
      // Strecke ablaufen: offenes Workout ohne Restdistanz, ohne Fortschritt, ohne Folgeschritt
      step.textContent = 'Strecke ablaufen';
      stepName.textContent = cleanText(s.workout?.name) || 'Strecke ablaufen';
      remaining.textContent = Number.isFinite(distanceM) && distanceM > 0 ? `offen · ${km(distanceM)} km` : 'offen';
      progress.hidden = true;
      next.textContent = '';
    } else if (current) {
      const index = firstNumber(s.step_index, current.index);
      step.textContent = Number.isFinite(index) && index > 0
        ? `Intervall ${index}${Number.isFinite(s.step_count) && s.step_count > 0 ? `/${s.step_count}` : ''}` : 'Intervall';
      stepName.textContent = stepLabel(current);
      const amount = stepAmount(current.remaining_s, current.remaining_m);
      remaining.textContent = amount ? `noch ${amount}` : '';
      progress.hidden = !Number.isFinite(current.progress);
      if (!progress.hidden) progress.value = clamp(current.progress, 0, 1);
      next.textContent = `Danach: ${nextStepText(s.next_step)}`;
    }

    erg.hidden = typeof s.erg_enabled !== 'boolean';
    erg.dataset.state = s.erg_enabled === true ? 'up' : 'down';
    erg.textContent = s.erg_enabled === true ? 'ERG an' : 'ERG aus';
    const off = s.manual_offsets;
    const changes = [];
    if (Number.isFinite(off?.speed_kmh) && off.speed_kmh !== 0) changes.push(`Tempo ${signed(off.speed_kmh)} km/h`);
    if (Number.isFinite(off?.incline_pct) && off.incline_pct !== 0) changes.push(`Steigung ${signed(off.incline_pct)} %`);
    offsets.hidden = changes.length === 0;
    offsets.textContent = changes.length ? `Versatz ${changes.join(' · ')}` : '';

    const link = s.link_status;
    pi.dataset.state = link === 'up' ? 'up' : link === 'down' ? 'down' : 'unknown';
    pi.textContent = link === 'up' ? 'Pi verbunden' : link === 'down' ? 'Pi getrennt'
      : link === 'connecting' ? 'Pi verbindet …' : 'Pi –';
    band.dataset.state = !piUnavailable && s.connected === true ? 'up'
      : !piUnavailable && s.connected === false ? 'down' : 'unknown';
    band.textContent = band.dataset.state === 'up' ? 'Band verbunden' : band.dataset.state === 'down' ? 'Band getrennt' : 'Band –';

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
  }

  function revealStatus() {
    statusVis.poke();
    applyStatusVisibility();
  }

  function dispose() {
    clearTimeout(statusTimer);
    statusTimer = null;
    if (stop) stop.removeEventListener('click', stopClick);
    root.remove();
  }

  update();
  return { update, revealStatus, dispose };
}
