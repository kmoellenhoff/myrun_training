// Diagramme mit uPlot (lokal unter vendor/uplot). Fällt auf eine Textzeile zurück, falls uPlot fehlt.
import { h } from './util.js';

const AX = '#c9d2dc', GRID = '#2b333d';
const hasUPlot = () => typeof window.uPlot === 'function';

function axes(extra) {
  const base = { stroke: AX, grid: { stroke: GRID, width: 1 }, ticks: { stroke: GRID, width: 1 }, font: '13px system-ui' };
  return [{ ...base, space: 60 }, { ...base, size: 44 }, ...extra];
}

function mount(container, build) {
  container.replaceChildren();
  if (!hasUPlot()) { container.append(h('p', { class: 'muted' }, 'Diagramm nicht verfügbar.')); return { setMarker() {}, destroy() {} }; }
  const wrap = h('div', { class: 'chart-box' });
  container.append(wrap);
  let marker = null, u = null;
  const width = () => Math.max(200, wrap.clientWidth);
  const heightFor = (w) => (w < 500 ? 190 : 230);
  u = build(width(), heightFor(width()), () => marker, wrap);
  const ro = new ResizeObserver(() => { const w = width(); if (u && Math.abs(w - u.width) > 2) u.setSize({ width: w, height: heightFor(w) }); });
  ro.observe(wrap);
  return {
    setMarker(x) { marker = x; if (u) u.redraw(false, false); },
    destroy() { ro.disconnect(); if (u) u.destroy(); container.replaceChildren(); },
  };
}

function markerHook(getMarker) {
  return (u) => {
    const m = getMarker();
    if (m == null) return;
    const x = u.valToPos(m, 'x', true);
    if (x < u.bbox.left || x > u.bbox.left + u.bbox.width) return;
    const c = u.ctx;
    c.save(); c.strokeStyle = '#ffffff'; c.lineWidth = 3 * (window.devicePixelRatio || 1) / 1.5;
    c.beginPath(); c.moveTo(x, u.bbox.top); c.lineTo(x, u.bbox.top + u.bbox.height); c.stroke(); c.restore();
  };
}

// pts: Zeilen [t0, t1, v0, v1, i0, i1] (Sekunden, km/h, %), wie profile_points der API
export function profileChart(container, pts) {
  const xs = [], sp = [], inc = [];
  for (const p of pts) {
    xs.push(p[0] / 60, p[1] / 60); sp.push(p[2], p[3]); inc.push(p[4], p[5]);
  }
  return mount(container, (w, ht, getMarker) => new window.uPlot({
    width: w, height: ht, legend: { show: false }, cursor: { show: false }, select: { show: false },
    scales: {
      x: { time: false },
      y: { range: (u, mn, mx) => [0, Math.max(5, (mx || 0) * 1.15)] },
      inc: { range: (u, mn, mx) => [Math.min(0, mn || 0), Math.max(2, (mx || 0) * 1.5)] },
    },
    axes: axes([{ scale: 'inc', side: 1, stroke: '#ffb000', grid: { show: false }, ticks: { show: false }, size: 38, font: '13px system-ui' }]),
    series: [{},
      { scale: 'y', stroke: '#4cc2ff', width: 3, fill: 'rgba(76,194,255,0.18)', points: { show: false } },
      { scale: 'inc', stroke: '#ffb000', width: 2, dash: [6, 4], points: { show: false } }],
    hooks: { draw: [markerHook(getMarker)] },
  }, [xs, sp, inc], container.querySelector('.chart-box')));
}

// Rad: pts: Zeilen [t0, t1, w0, w1] (Sekunden, Watt), siehe bikeProfilePoints
export function powerProfileChart(container, pts) {
  const xs = [], w = [];
  for (const p of pts) { xs.push(p[0] / 60, p[1] / 60); w.push(p[2], p[3]); }
  return mount(container, (wd, ht, getMarker) => new window.uPlot({
    width: wd, height: ht, legend: { show: false }, cursor: { show: false }, select: { show: false },
    scales: { x: { time: false }, y: { range: (u, mn, mx) => [0, Math.max(100, (mx || 0) * 1.15)] } },
    axes: axes([]),
    series: [{}, { scale: 'y', stroke: '#6be37a', width: 3, fill: 'rgba(107,227,122,0.18)', points: { show: false }, spanGaps: true }],
    hooks: { draw: [markerHook(getMarker)] },
  }, [xs, w], container.querySelector('.chart-box')));
}

// Rad (Historie): cols: {x (min), power, cadence, speed, hr}
export function bikeRunChart(container, cols) {
  const series = [{}], data = [cols.x];
  const scales = { x: { time: false }, y: { range: (u, mn, mx) => [0, Math.max(100, (mx || 0) * 1.15)] },
    cad: { range: (u, mn, mx) => [0, Math.max(60, (mx || 0) * 1.2)] } };
  series.push({ scale: 'y', stroke: '#6be37a', width: 3, points: { show: false }, spanGaps: true }); data.push(cols.power);
  series.push({ scale: 'cad', stroke: '#ffb000', width: 1.5, points: { show: false }, spanGaps: true }); data.push(cols.cadence);
  const ax = [{ scale: 'cad', side: 1, stroke: '#ffb000', grid: { show: false }, ticks: { show: false }, size: 38, font: '13px system-ui' }];
  if (cols.hr && cols.hr.some((v) => v != null)) {
    scales.hr = { range: (u, mn, mx) => [Math.max(0, (mn || 60) - 10), (mx || 180) + 10] };
    series.push({ scale: 'hr', stroke: '#ff6b81', width: 2, points: { show: false }, spanGaps: true }); data.push(cols.hr);
  }
  return mount(container, (w, ht) => new window.uPlot({
    width: w, height: ht, legend: { show: false }, cursor: { show: false }, select: { show: false },
    scales, axes: axes(ax), series,
  }, data, container.querySelector('.chart-box')));
}

// rows: [{x (min), speed_set, speed_meas, incline, hr}] für die Historie
export function runChart(container, cols) {
  const series = [{}], data = [cols.x];
  const scales = { x: { time: false }, y: { range: (u, mn, mx) => [0, Math.max(5, (mx || 0) * 1.15)] },
    inc: { range: (u, mn, mx) => [Math.min(0, mn || 0), Math.max(2, (mx || 0) * 1.5)] } };
  series.push({ scale: 'y', stroke: '#4cc2ff', width: 3, points: { show: false }, spanGaps: true }); data.push(cols.speed_meas);
  series.push({ scale: 'y', stroke: '#9ad7ff', width: 1.5, dash: [4, 4], points: { show: false }, spanGaps: true }); data.push(cols.speed_set);
  series.push({ scale: 'inc', stroke: '#ffb000', width: 2, points: { show: false }, spanGaps: true }); data.push(cols.incline);
  const ax = [{ scale: 'inc', side: 1, stroke: '#ffb000', grid: { show: false }, ticks: { show: false }, size: 38, font: '13px system-ui' }];
  if (cols.hr && cols.hr.some((v) => v != null)) {
    scales.hr = { range: (u, mn, mx) => [Math.max(0, (mn || 60) - 10), (mx || 180) + 10] };
    series.push({ scale: 'hr', stroke: '#ff6b81', width: 2, points: { show: false }, spanGaps: true }); data.push(cols.hr);
  }
  return mount(container, (w, ht) => new window.uPlot({
    width: w, height: ht, legend: { show: false }, cursor: { show: false }, select: { show: false },
    scales, axes: axes(ax), series,
  }, data, container.querySelector('.chart-box')));
}

export function legend(items) {
  return h('p', { class: 'legend' }, items.map(([color, text, dashed]) =>
    h('span', { class: 'lg' }, h('i', { class: 'sw' + (dashed ? ' dashed' : ''), style: `--c:${color}` }), text)));
}
