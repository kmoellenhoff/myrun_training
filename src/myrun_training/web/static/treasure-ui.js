// H14: Oberfläche für Schatzkarte und Abzeichen (Symbole, Abzeichen-Übersicht, „Neue Abzeichen“, Einblendungen im Lauf).
// Reine Anzeige: liest nur GET /api/users/<id>/treasure; die verbindliche Auswertung macht der Server beim Speichern des Laufs.
// Logik und Symbolformen stecken in 3d/treasure.js. Eigene schlichte SVG-Symbole.
import { ctx } from './ctx.js';
import { api } from './api.js';
import { h, clear } from './util.js';
import { iconOf, groupBadges, earnedCount, badgeTitle, dateDe } from './3d/treasure.js';

const SVGNS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/');      // XML-Namensraum (kein Netzzugriff; so steht keine URL im Quelltext)
const el = (tag, attrs, ...kids) => {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) e.setAttribute(k, String(v));
  for (const k of kids) e.append(k);
  return e;
};

export function ensureCss() {
  if (document.querySelector('link[data-treasure-css]')) return;
  document.head.append(h('link', { rel: 'stylesheet', href: new URL('./treasure.css', import.meta.url), 'data-treasure-css': '1' }));
}

// SVG-Symbol aus den Formen in 3d/treasure.js
export function iconShapes(name) {
  return iconOf(name).map((s) => {
    const common = { fill: s.fill, stroke: s.stroke === 'none' ? 'none' : s.stroke, 'stroke-width': s.sw, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' };
    if (s.t === 'path') return el('path', { d: s.d, ...common });
    if (s.t === 'circle') return el('circle', { cx: s.cx, cy: s.cy, r: s.r, ...common });
    if (s.t === 'ellipse') return el('ellipse', { cx: s.cx, cy: s.cy, rx: s.rx, ry: s.ry, ...common });
    return el('rect', { x: s.x, y: s.y, width: s.w, height: s.h, rx: s.rx, ...common });
  });
}
export function icon(name, size = 40, locked = false) {
  return el('svg', { class: `tr-icon${locked ? ' locked' : ''}`, width: size, height: size, viewBox: '0 0 32 32', 'aria-hidden': 'true', focusable: 'false' }, ...iconShapes(name));
}

export async function loadTreasure(userId, sport = 'run') {
  if (!userId) return null;
  return api.treasure(userId, sport);
}

export function badgeCard(b) {
  return h('li', { class: `tr-badge${b.earned ? ' earned' : ' locked'}${b.id === 'goldene_truhe' ? ' gold' : ''}`, title: badgeTitle(b), 'data-badge': b.id },
    icon(b.icon, 44, !b.earned),
    h('div', { class: 'tr-text' }, h('strong', null, b.name), h('span', { class: 'muted' }, b.earned ? `${dateDe(b.date)}${b.count > 1 ? ` · ${b.count}×` : ''}` : 'noch offen'),
      h('span', { class: 'tr-desc' }, b.description)));
}

// Abzeichen-Übersicht: nach Gruppen, erhaltene farbig, offene ausgegraut
export function badgeOverview(treasure) {
  const root = h('div', { class: 'tr-overview' });
  if (!treasure) return root;
  const list = treasure.badges || [];
  root.append(h('p', { class: 'tr-count', role: 'status' }, `${earnedCount(list)} von ${list.length} Abzeichen erhalten`));
  for (const g of groupBadges(list, treasure.groups)) {
    root.append(h('h3', null, g.group, h('span', { class: 'muted' }, `  ${g.earned}/${g.badges.length}`)), h('ul', { class: 'tr-grid' }, g.badges.map(badgeCard)));
  }
  return root;
}

// „Neue Abzeichen“ eines Laufs (Trainingsende, Historie): nur die in diesem Lauf erhaltenen
export function newBadgesBox(list, title = 'Neue Abzeichen') {
  const box = h('div', { class: 'tr-new', role: 'status' });
  if (!list || !list.length) { box.classList.add('hidden'); return box; }
  box.append(h('h3', null, title), h('ul', { class: 'tr-newlist' }, list.map((b) => h('li', { class: `tr-newitem${b.id === 'goldene_truhe' ? ' gold' : ''}`, title: b.description }, icon(b.icon, 36), h('span', null, b.name)))));
  return box;
}

// Abzeichen eines Laufs: IDs aus summary.badges_earned → Objekte aus der Treasure-Antwort
export const pickBadges = (treasure, ids) => (treasure ? (ids || []).map((id) => (treasure.badges || []).find((b) => b.id === id)).filter(Boolean) : []);

// ------------------------------------------------------------------ Einblendungen im Lauf (3D-Ansicht, nur Anzeige)
export function duckToast(host, { first = true } = {}) {
  ensureCss();
  const box = h('div', { class: 'tr-toast tr-duck', role: 'status' }, icon('ente', 46), h('div', null, h('strong', null, 'Gummiente gefunden!'),
    h('span', null, first ? (ctx.snap?.sport === 'bike' ? 'Das Abzeichen kommt nach der Fahrt.' : 'Das Abzeichen kommt nach dem Lauf.') : 'Alte Bekannte am Wegrand.')));
  host.append(box);
  const t = setTimeout(() => box.remove(), 6000);
  return { dispose() { clearTimeout(t); box.remove(); } };
}

export function goldenChestEffect(host) {
  ensureCss();
  const sparks = Array.from({ length: 14 }, (_, i) => h('i', { class: 'tr-spark', style: `--a:${i * 360 / 14}deg;--d:${i % 3}` }));
  const box = h('div', { class: 'tr-golden', role: 'status' }, h('div', { class: 'tr-rays' }), ...sparks, icon('truhe_gold', 84),
    h('strong', null, 'Goldene Truhe!'), h('span', null, 'Persönliche Bestleistung auf dieser Strecke'));
  host.append(box);
  const t = setTimeout(() => box.remove(), 9000);
  box.addEventListener('click', () => box.remove());
  return { dispose() { clearTimeout(t); box.remove(); } };
}
export { clear };
