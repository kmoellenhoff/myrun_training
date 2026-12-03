// Oberfläche für „Mitläufer (Bots)“: ausklappbare Karte auf der Live-Seite, Menü in der 3D-Werkzeugleiste, Hinweis bei Reduzierung.
// Die Stufe liegt im Nutzerprofil (Server, PUT /api/users/{id}/bots, auch im Training erlaubt). Reine Anzeige: steuert nichts am Band.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, store } from './util.js';
import { ensureCss as ensureBanterCss } from './banter-ui.js';
import { LEVEL_NAMES, LEVEL_LABEL, normalizeLevel, botPlan, botGap, gapText, themeKeyFor } from './3d/bots_model.js';

const KEY_OPEN = 'myrun.bots.open';
const NOTE = 'Reine Anzeige in der 3D-Ansicht; die Bots laufen ungefähr dein Tempo mit langsamen Schwankungen. '
  + 'Wenige folgen deiner Route, bei Mittel und Viele laufen weitere frei über die Insel.';

let cssDone = false;
export function ensureBotsCss() {
  if (cssDone || document.getElementById('bots-css')) { cssDone = true; return; }
  cssDone = true;
  document.head.append(h('link', { rel: 'stylesheet', id: 'bots-css', href: new URL('./bots.css', import.meta.url) }));
}

const currentLevel = () => normalizeLevel(ctx.snap && ctx.snap.user ? ctx.snap.user.bots : 'off');

// Stufe speichern (sofort, Fehler als Meldung). Sagt der 3D-Ansicht per Ereignis, dass der Nutzer selbst gewählt hat.
async function saveLevel(level) {
  const user = ctx.snap && ctx.snap.user;
  if (!user) return false;
  try {
    await api.userBots(user.id, level);
    user.bots = level;
    window.dispatchEvent(new CustomEvent('myrun-bots-pick'));
    ctx.emit();
    return true;
  } catch (e) {
    ctx.notify(e.message, 'error');
    return false;
  }
}

// Auswahl Aus · Wenige · Mittel · Viele als Radiogruppe
function levelPicker(idPrefix) {
  const name = `${idPrefix}-${Math.random().toString(36).slice(2, 7)}`;
  const inputs = LEVEL_NAMES.map((lv) => {
    const i = h('input', { type: 'radio', name, id: `${name}-${lv}`, value: lv });
    i.addEventListener('change', async () => {
      if (!i.checked) return;
      el.setAttribute('aria-busy', 'true'); inputs.forEach((x) => { x.disabled = true; });
      await saveLevel(lv);
      el.removeAttribute('aria-busy'); inputs.forEach((x) => { x.disabled = false; });
      set(currentLevel());
    });
    return i;
  });
  const el = h('div', { class: 'bots-levels', role: 'radiogroup', 'aria-label': 'Anzahl der Mitläufer' },
    LEVEL_NAMES.map((lv, k) => h('label', { for: inputs[k].id }, inputs[k], h('span', null, LEVEL_LABEL[lv]))));
  function set(level) { inputs.forEach((i) => { i.checked = i.value === level; }); }
  return { el, set };
}

// Karte für die Live-Seite
export function createBotsCard() {
  ensureBotsCss();
  const cur = h('span', { class: 'bots-cur' });
  const picker = levelPicker('bots-card');
  const list = h('ul', { class: 'bots-list' });
  const listTitle = h('h3', null, 'Folger');
  const el = h('details', { class: 'card bots-card hidden' }, h('summary', null, 'Mitläufer (Bots) ', cur),
    picker.el, h('p', { class: 'muted bots-note' }, NOTE), listTitle, list);
  el.open = store(KEY_OPEN) === '1';
  el.addEventListener('toggle', () => store(KEY_OPEN, el.open ? '1' : '0'));
  let listKey = '';
  function paint() {
    const s = ctx.snap, user = s && s.user;
    el.classList.toggle('hidden', !user);
    if (!user) return;
    const level = currentLevel();
    cur.textContent = `· ${LEVEL_LABEL[level]}`;
    if (!el.contains(document.activeElement)) picker.set(level);
    const training = s.state && s.state !== 'idle' && s.scene3d && level !== 'off';
    listTitle.classList.toggle('hidden', !training); list.classList.toggle('hidden', !training);
    if (!training) { listKey = ''; return; }
    const plan = botPlan(level, String(s.load_id ?? ''), user.avatar, themeKeyFor(s.scene3d.course_id)).filter((b) => b.kind === 'follow');
    const D = Number.isFinite(s.distance_m) ? s.distance_m : 0;
    const rows = plan.map((b) => [b.name, gapText(botGap(b, D))]);
    const key = JSON.stringify(rows);
    if (key === listKey) return;
    listKey = key;
    list.replaceChildren(...rows.map(([n, g]) => h('li', null, h('span', null, n), h('span', { class: 'num' }, g))));
  }
  const off = ctx.on(paint);
  paint();
  return { el, dispose() { off(); el.remove(); } };
}

// Menü „Mitläufer“ für die 3D-Werkzeugleiste (wie „Klang“)
export function botsMenu({ up = false } = {}) {
  ensureBanterCss(); ensureBotsCss();
  const picker = levelPicker('bots-menu');
  const panel = h('div', { class: 'banter-panel bots-panel' }, picker.el, h('p', { class: 'banter-note' }, NOTE));
  const el = h('details', { class: `banter-menu bots-menu${up ? ' up' : ''}` },
    h('summary', { class: 'btn small', 'aria-label': 'Einstellungen für Mitläufer' }, 'Mitläufer'), panel);
  const paint = () => { el.classList.toggle('hidden', !(ctx.snap && ctx.snap.user)); if (!panel.contains(document.activeElement)) picker.set(currentLevel()); };
  const off = ctx.on(paint);
  paint();
  return { el, dispose() { off(); el.remove(); } };
}

// Kurzer Hinweis in der 3D-Ansicht, wenn die Bots wegen niedriger Bildrate auf „Wenige“ reduziert wurden (blendet nach 5 s aus)
export function createBotsNotice(host) {
  ensureBotsCss();
  const el = h('div', { class: 's3d-bots-hint', role: 'status', 'aria-live': 'polite' }, 'Mitläufer auf ‚Wenige‘ reduziert (Bildrate)');
  host.append(el);
  let timer = null;
  return {
    el,
    show() { el.classList.add('show'); clearTimeout(timer); timer = setTimeout(() => el.classList.remove('show'), 5000); },
    dispose() { clearTimeout(timer); el.remove(); },
  };
}
