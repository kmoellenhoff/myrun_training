// Trainingsübersicht (HTML): gleiche Inhalte wie das Übersichtsbild, aus /api/history/.../overview (alle Texte fertig formatiert).
// Nur Textknoten (ohne HTML-Zeichenketten); Bilder über die API-URLs.
import { api } from './api.js';
import { h, clear } from './util.js';

const ZONE_COLORS = ['#9ad7ff', '#35d07f', '#ffd23f', '#ff9f1c', '#ff5a5f'];

// Rundentabelle, auf dem Smartphone verdichtet: Schritt + Ergebnis in einer Zelle, Strecke und Steigung unter Zeit bzw. Pace
export function lapTable(data) {
  const laps = data.laps || [];
  if (!laps.length) return h('p', { class: 'muted' }, 'Keine Runden.');
  const [cStep, cTime, cDist, cPace, cHr, cInc] = data.lap_columns;
  const rows = laps.map((l) => h('tr', null,
    h('td', { class: 'lapname' }, h('span', { class: 'idx' }, String(l.index)), ' ', l.label,
      l.result && l.result !== 'fertig' ? h('span', { class: 'lapres' }, l.result) : null),
    h('td', { class: 'num' }, l.duration),
    h('td', { class: 'num wide' }, l.distance),
    h('td', { class: 'num' }, l.pace),
    h('td', { class: 'num' }, l.hr),
    h('td', { class: 'num wide' }, l.incline)));
  return h('div', { class: 'tablewrap' }, h('table', { class: 'laptable' },
    h('thead', null, h('tr', null, h('th', null, cStep), h('th', null, cTime), h('th', { class: 'wide' }, cDist), h('th', null, cPace), h('th', null, cHr), h('th', { class: 'wide' }, cInc))),
    h('tbody', null, rows)));
}

export function zoneBar(data) {
  const z = data.zones || [];
  if (!z.length) return null;
  return h('div', { class: 'zonebox' },
    h('div', { class: 'zonebar', role: 'img', 'aria-label': 'Herzfrequenz-Zonen: ' + z.map((x) => `${x.name} ${x.text}`).join(', ') },
      z.map((x) => h('span', { style: `width:${x.percent}%;background:${ZONE_COLORS[x.zone - 1]}` }))),
    h('div', { class: 'legend' }, z.map((x) => h('span', null, h('span', { class: 'sw', style: `--c:${ZONE_COLORS[x.zone - 1]}` }), `${x.name}: ${x.text}`))));
}

export function statTiles(data) {
  return h('div', { class: 'ovstats' }, (data.stats || []).map((s) =>
    h('div', { class: 'val' }, h('div', { class: 'k' }, s.label), h('div', { class: 'v num ov' }, s.value, s.unit ? h('small', null, ` ${s.unit}`) : null))));
}

// Bilder zum Ansehen, Herunterladen, Teilen. `files`: summary.files; `stamp`: Cache-Marke (z. B. Zeit der Bilderzeugung)
export function imageBlock(userId, runId, files, stamp) {
  if (!files || !files.overview_png) return h('p', { class: 'muted' }, 'Noch kein Übersichtsbild.');
  const ov = api.overviewUrl(userId, runId, stamp), ch = api.chartsUrl(userId, runId, stamp);
  const share = (url, name) => async () => {
    try {
      const blob = await (await fetch(url)).blob();
      const file = new File([blob], name, { type: 'image/png' });
      if (navigator.canShare && navigator.canShare({ files: [file] })) await navigator.share({ files: [file], title: name });
      else window.open(url, '_blank');
    } catch (e) { /* Teilen abgebrochen */ }
  };
  return h('div', { class: 'imgblock' },
    h('a', { href: ov, target: '_blank', rel: 'noopener' }, h('img', { src: ov, alt: 'Trainingsübersicht als Bild', loading: 'lazy' })),
    h('div', { class: 'row' },
      h('a', { class: 'btn primary', href: ov, download: `${userId}_${runId}_uebersicht.png` }, 'Übersicht laden'),
      files.charts_png ? h('a', { class: 'btn', href: ch, download: `${userId}_${runId}_diagramme.png` }, 'Diagramme laden') : null,
      navigator.share ? h('button', { class: 'btn', type: 'button', onclick: share(ov, `${runId}_uebersicht.png`) }, 'Teilen') : null),
    files.charts_png ? h('a', { href: ch, target: '_blank', rel: 'noopener' }, h('img', { src: ch, alt: 'Diagramme (Tempo, Herzfrequenz, Steigung)', loading: 'lazy' })) : null);
}

// Übersicht am Trainingsende: Kennwerte, Zonen, Runden, Bild. Wartet kurz auf die Bilderzeugung (läuft nach dem Speichern).
export function overviewBox(userId, runId) {
  const box = h('div', { class: 'ovbox' }, h('p', { class: 'muted' }, 'Übersicht wird erstellt …'));
  let dead = false, timer = null, tries = 0;
  async function load() {
    try {
      const [data, sum] = await Promise.all([api.overview(userId, runId), api.run(userId, runId)]);
      if (dead) return;
      const files = sum.files || {}, img = sum.images || {};
      clear(box).append(...[
        h('h3', null, data.title), h('p', { class: 'muted' }, `${data.user_name} · ${data.start_text}`),
        statTiles(data), zoneBar(data), h('h3', null, 'Runden'), lapTable(data),
        h('h3', null, 'Bild'),
        files.overview_png ? imageBlock(userId, runId, files, img.t)
          : h('p', { class: img.state === 'failed' ? 'err' : 'muted' }, img.state === 'failed' ? `Bild nicht erzeugt: ${img.message}` : 'Bild wird erzeugt …')].filter(Boolean));
      if (!files.overview_png && img.state !== 'failed' && tries++ < 15) timer = setTimeout(load, 2000);
    } catch (e) {
      if (!dead) clear(box).append(h('p', { class: 'err' }, e.message));
    }
  }
  load();
  return { el: box, destroy() { dead = true; clearTimeout(timer); } };
}
