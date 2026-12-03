// SPDX-License-Identifier: EUPL-1.2
// Leichtgewichtige runde 2D-Canvas-Minikarte für die 3D-Ansicht.
// Reine Anzeige ohne Netzkommunikation: Hintergrundschicht (Insel und Wegenetz) wird zwischengespeichert,
// Vordergrund (gelaufene Spur, Bots, eigene Figur) wird auf höchstens ~10 Hz gedrosselt.
import { h } from '../util.js';
import {
  MINIMAP_PALETTES,
  buildProjection,
  headingVector,
  extractVisitedPaths,
} from './minimap_model.js';

export const MINIMAP_REDRAW_MS = 100;

const DEFAULT_CSS_SIZE = 136;
const MAP_PADDING = 10;
const BOT_RADIUS_PX = 2.3;
const FOLLOWER_COLOR = '#7de7ac';
const ROAMER_COLOR = '#ffd166';
const RUNNER_FILL = '#ff5a36';
const RUNNER_STROKE = '#ffffff';
const VISITED_COLOR = '#4cc2ff';

function pickPalette(course) {
  const theme = course?.scenery?.theme || (course?.kind === 'track_400' ? 'stadium' : 'tropical');
  return MINIMAP_PALETTES[theme] || MINIMAP_PALETTES.tropical;
}

function projectPosition(point, proj) {
  if (!point || !Number.isFinite(point.x)) return null;
  if (Number.isFinite(point.z)) return proj.projectWorld(point.x, point.z);
  if (Number.isFinite(point.y)) return proj.project(point.x, point.y);
  return null;
}

function tracePolyline(ctx, points, proj, close = false) {
  if (!Array.isArray(points) || points.length < 2) return false;
  let started = false;
  let count = 0;
  ctx.beginPath();
  for (const pt of points) {
    if (!Array.isArray(pt) || pt.length < 2 || !Number.isFinite(pt[0]) || !Number.isFinite(pt[1])) continue;
    const [px, py] = proj.project(pt[0], pt[1]);
    if (!started) {
      ctx.moveTo(px, py);
      started = true;
    } else {
      ctx.lineTo(px, py);
    }
    count++;
  }
  if (count < 2) return false;
  if (close) ctx.closePath();
  return true;
}

export function createMinimap(host, { getState, visible = true } = {}) {
  const canvas = h('canvas', { class: 's3d-minimap-canvas' });
  const el = h('div', { class: 's3d-minimap', 'aria-label': 'Minikarte', role: 'img' }, canvas);
  const bgCanvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  const bgCtx = bgCanvas.getContext('2d');

  let course = null;
  let lastSnap = null;
  let proj = null;
  let isVis = Boolean(visible);
  let disposed = false;
  let bgDirty = true;
  let cachedCssSize = 0;
  let cachedDpr = 0;
  let lastDrawMs = -1;

  if (host) {
    host.append(el);
    host.classList.toggle('minimap-on', isVis);
  }
  el.classList.toggle('hidden', !isVis);

  function nowTime(nowMs) {
    if (Number.isFinite(nowMs)) return nowMs;
    return typeof performance !== 'undefined' ? performance.now() : Date.now();
  }

  function measureSize() {
    const w = el.clientWidth || canvas.clientWidth || 0;
    const hPx = el.clientHeight || canvas.clientHeight || 0;
    let cssSize = DEFAULT_CSS_SIZE;
    if (w > 0 && hPx > 0) cssSize = Math.min(w, hPx);
    else if (w > 0) cssSize = w;
    else if (hPx > 0) cssSize = hPx;
    const rawDpr = typeof window !== 'undefined' && Number.isFinite(window.devicePixelRatio) ? window.devicePixelRatio : 1;
    const dpr = Math.min(2, Math.max(1, rawDpr));
    return { cssSize: Math.max(32, Math.round(cssSize)), dpr };
  }

  function rebuildBackground(cssSize, dpr) {
    const pixelSize = Math.max(1, Math.round(cssSize * dpr));
    if (canvas.width !== pixelSize || canvas.height !== pixelSize) {
      canvas.width = pixelSize;
      canvas.height = pixelSize;
    }
    if (bgCanvas.width !== pixelSize || bgCanvas.height !== pixelSize) {
      bgCanvas.width = pixelSize;
      bgCanvas.height = pixelSize;
    }
    cachedCssSize = cssSize;
    cachedDpr = dpr;
    bgDirty = false;

    proj = buildProjection(course, cssSize, MAP_PADDING);
    if (!bgCtx) return;

    bgCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    bgCtx.clearRect(0, 0, cssSize, cssSize);
    if (!proj) return;

    const pal = pickPalette(course);
    const half = cssSize / 2;

    bgCtx.save();
    bgCtx.beginPath();
    bgCtx.arc(half, half, half, 0, Math.PI * 2);
    bgCtx.clip();

    // Halbtransparenter Meereshintergrund
    bgCtx.fillStyle = pal.ocean;
    bgCtx.fillRect(0, 0, cssSize, cssSize);

    // Landfläche der Insel
    const land = course?.scenery?.land;
    if (Array.isArray(land) && land.length >= 3 && tracePolyline(bgCtx, land, proj, true)) {
      bgCtx.fillStyle = pal.land;
      bgCtx.fill();
      bgCtx.strokeStyle = pal.landStroke;
      bgCtx.lineWidth = 1.2;
      bgCtx.lineJoin = 'round';
      bgCtx.stroke();
    }

    // Wegenetz oder geschlossener bzw. offener Kursverlauf
    const edges = course?.network?.edges;
    bgCtx.strokeStyle = pal.road;
    bgCtx.lineCap = 'round';
    bgCtx.lineJoin = 'round';
    if (Array.isArray(edges) && edges.length > 0) {
      bgCtx.lineWidth = Math.max(1.4, cssSize * 0.014);
      for (const edge of edges) {
        if (tracePolyline(bgCtx, edge?.path, proj, false)) bgCtx.stroke();
      }
    } else if (Array.isArray(course?.path) && course.path.length >= 2) {
      bgCtx.lineWidth = Math.max(2, cssSize * 0.02);
      if (tracePolyline(bgCtx, course.path, proj, course.closed !== false)) bgCtx.stroke();
    }

    // Dezenter Nord-Strich und „N“-Markierung am oberen Rand
    bgCtx.strokeStyle = pal.north;
    bgCtx.lineWidth = 1;
    bgCtx.beginPath();
    bgCtx.moveTo(half, 2);
    bgCtx.lineTo(half, 5.5);
    bgCtx.stroke();

    bgCtx.fillStyle = pal.north;
    bgCtx.font = '700 8px system-ui, sans-serif';
    bgCtx.textAlign = 'center';
    bgCtx.textBaseline = 'middle';
    bgCtx.fillText('N', half, 10.5);

    // Feiner Kreisrand
    bgCtx.strokeStyle = pal.ring;
    bgCtx.lineWidth = 1.2;
    bgCtx.beginPath();
    bgCtx.arc(half, half, half - 0.75, 0, Math.PI * 2);
    bgCtx.stroke();

    bgCtx.restore();
  }

  function draw(nowMs, force = false) {
    if (disposed || !isVis || !ctx || !bgCtx) return;
    if (!course) {
      if (force && canvas.width > 0 && canvas.height > 0) {
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
      return;
    }

    const t = nowTime(nowMs);
    if (!force && lastDrawMs >= 0 && t - lastDrawMs < MINIMAP_REDRAW_MS) return;

    const { cssSize, dpr } = measureSize();
    if (bgDirty || cssSize !== cachedCssSize || dpr !== cachedDpr || !proj) {
      rebuildBackground(cssSize, dpr);
    }
    if (!proj) return;

    lastDrawMs = t;
    const pixelSize = canvas.width;
    const half = cssSize / 2;

    // Zwischengespeicherten Hintergrund übernehmen
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, pixelSize, pixelSize);
    ctx.drawImage(bgCanvas, 0, 0);

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.save();
    ctx.beginPath();
    ctx.arc(half, half, half, 0, Math.PI * 2);
    ctx.clip();

    // Gelaufene Strecke in klarem Cyan
    const visited = extractVisitedPaths(course, lastSnap);
    if (visited.length > 0) {
      const pal = pickPalette(course);
      ctx.strokeStyle = pal.visited || VISITED_COLOR;
      ctx.lineWidth = Math.max(2.2, cssSize * 0.022);
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      for (const poly of visited) {
        if (tracePolyline(ctx, poly, proj, false)) ctx.stroke();
      }
    }

    const state = typeof getState === 'function' ? getState() : null;

    // Mitläufer (Bots) als kleine Punkte
    if (Array.isArray(state?.bots)) {
      for (const bot of state.bots) {
        const pos = projectPosition(bot, proj);
        if (!pos) continue;
        ctx.beginPath();
        ctx.arc(pos[0], pos[1], BOT_RADIUS_PX, 0, Math.PI * 2);
        ctx.fillStyle = bot.kind === 'roam' ? ROAMER_COLOR : FOLLOWER_COLOR;
        ctx.fill();
        ctx.strokeStyle = 'rgba(10, 16, 24, 0.75)';
        ctx.lineWidth = 0.8;
        ctx.stroke();
      }
    }

    // Eigene Läuferposition als Richtungspfeil
    const runnerPos = projectPosition(state, proj);
    if (runnerPos) {
      const [rx, ry] = runnerPos;
      const [vx, vy] = headingVector(state);
      const px = -vy;
      const py = vx;

      ctx.beginPath();
      ctx.moveTo(rx + vx * 6.5, ry + vy * 6.5);
      ctx.lineTo(rx - vx * 4.5 + px * 4.2, ry - vy * 4.5 + py * 4.2);
      ctx.lineTo(rx - vx * 2.2, ry - vy * 2.2);
      ctx.lineTo(rx - vx * 4.5 - px * 4.2, ry - vy * 4.5 - py * 4.2);
      ctx.closePath();
      ctx.fillStyle = RUNNER_FILL;
      ctx.fill();
      ctx.strokeStyle = RUNNER_STROKE;
      ctx.lineWidth = 1.4;
      ctx.lineJoin = 'round';
      ctx.stroke();
    }

    ctx.restore();
  }

  return {
    el,
    setCourse(nextCourse) {
      if (disposed) return;
      course = nextCourse || null;
      proj = null;
      bgDirty = true;
      lastDrawMs = -1;
      if (isVis) draw(undefined, true);
    },
    update(snapshot) {
      if (disposed) return;
      lastSnap = snapshot || null;
      draw(undefined, false);
    },
    tick(nowMs) {
      if (disposed) return;
      draw(nowMs, false);
    },
    setVisible(on) {
      if (disposed) return;
      isVis = Boolean(on);
      el.classList.toggle('hidden', !isVis);
      if (host) host.classList.toggle('minimap-on', isVis);
      if (isVis) {
        lastDrawMs = -1;
        draw(undefined, true);
      }
    },
    isVisible() {
      return isVis;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      el.remove();
      if (host) host.classList.remove('minimap-on');
      course = null;
      lastSnap = null;
      proj = null;
      bgCanvas.width = 0;
      bgCanvas.height = 0;
      canvas.width = 0;
      canvas.height = 0;
    },
  };
}
