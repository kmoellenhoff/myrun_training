// Rahmen der Oberfläche: Kopf, Navigation, Verbindungs- und Alarmbanner, STOP-Leiste, Router.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { connectLive } from './ws.js';
import { sound } from './sound.js';
import { wake } from './wake.js';
import { mountObserve } from './observe.js';
import { createAuto3d } from './auto-3d.js';
import { resolveRoute } from './start-flow.js';
import { isBikeSnap, bikeHeaderLimits } from './bike-ui-model.js';
import { navigationMenu, navigationRoute } from './navigation-menu.js';
import { h, clear, num, ACTIVE_STATES } from './util.js';

const ROUTES = {
  start: () => import('./pages/start.js'),
  live: () => import('./pages/live.js'),
  '3d': () => import('./pages/scene3d.js'),
  historie: () => import('./pages/history.js'),
  kalender: () => import('./pages/calendar.js'),
  bibliothek: () => import('./pages/library.js'),
  editor: () => import('./pages/editor.js'),
  karte: () => import('./pages/karte.js'),
  einstellungen: () => import('./pages/settings.js'),
};
const NAV = { start: 'Training', live: 'Live', '3d': 'Strecke 3D', historie: 'Historie',
  bibliothek: 'Bibliothek', kalender: 'Kalender', karte: 'Inselkarte', einstellungen: 'Einstellungen' };

const $ = (id) => document.getElementById(id);
let current = null, navToken = 0, defaultPending = false;

// ------------------------------------------------------------------ Meldungen
let toastTimer = null;
ctx.notify = (text, kind = 'info') => {
  const t = $('toast');
  clear(t);
  t.className = 'toast ' + kind;
  t.append(h('span', { text }), h('button', { class: 'x', 'aria-label': 'Schließen', onclick: () => { t.className = 'toast hidden'; } }, '✕'));
  clearTimeout(toastTimer);
  if (kind !== 'error') toastTimer = setTimeout(() => { t.className = 'toast hidden'; }, 6000);
};

// ------------------------------------------------------------------ Kopf, Navigation
let navSignature = '';
function closeMore(focus = false) {
  const button = $('nav-more');
  const panel = $('nav-more-panel');
  if (!button || !panel || panel.hidden) return;
  panel.hidden = true;
  button.setAttribute('aria-expanded', 'false');
  if (focus) button.focus();
}

function renderNavigation() {
  const nav = $('nav');
  const { primary, more } = navigationMenu(ctx.snap?.state, wasActive());
  const route = navigationRoute(parseHash().route);
  const signature = JSON.stringify([primary, more, route]);
  if (signature === navSignature) return;
  navSignature = signature;
  const hadFocus = nav.contains(document.activeElement);
  clear(nav);
  const link = (id) => h('a', { href: `#/${id}`, 'data-route': id,
    class: `navlink${route === id ? ' active' : ''}`, ...(route === id ? { 'aria-current': 'page' } : {}) }, NAV[id]);
  for (const id of primary) nav.append(link(id));
  const button = h('button', { id: 'nav-more', type: 'button', class: `navlink nav-more${more.includes(route) ? ' active' : ''}`,
    'aria-expanded': 'false', 'aria-controls': 'nav-more-panel' }, '⋮ Mehr');
  const panel = h('div', { id: 'nav-more-panel', class: 'nav-more-panel', hidden: true });
  for (const id of more) panel.append(link(id));
  const wrapper = h('div', { class: 'nav-more-wrap' }, button, panel);
  nav.append(wrapper);
  button.addEventListener('click', () => {
    if (!panel.hidden) { closeMore(); return; }
    // Der Inhalt endet immer oberhalb der festen STOP-Leiste, auch im Querformat.
    const stopTop = document.querySelector('.stopbar').getBoundingClientRect().top;
    panel.style.maxHeight = `${Math.max(0, stopTop - button.getBoundingClientRect().bottom - 8)}px`;
    panel.hidden = false;
    button.setAttribute('aria-expanded', 'true');
  });
  panel.addEventListener('click', (event) => { if (event.target.closest('a')) closeMore(); });
  if (hadFocus) button.focus();
}

function buildHeader() {
  renderNavigation();
  document.addEventListener('click', (event) => { if (!$('nav').contains(event.target)) closeMore(); });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && $('nav-more')?.getAttribute('aria-expanded') === 'true') {
      event.preventDefault(); closeMore(true);
    }
  });
  window.addEventListener('resize', () => closeMore());
  const snd = $('sound');
  const paint = () => { snd.textContent = sound.muted ? 'Ton aus' : 'Ton an'; snd.classList.toggle('off', sound.muted); snd.setAttribute('aria-pressed', sound.muted ? 'true' : 'false'); };
  snd.addEventListener('click', () => { sound.setMuted(!sound.muted); if (!sound.muted) sound.test(); paint(); });
  paint();
}

function renderLimits() {
  const box = $('limits');
  clear(box);
  if (isBikeSnap(ctx.snap)) {
    const { maxPowerText, gradeText } = bikeHeaderLimits(ctx.snap);
    if (maxPowerText || gradeText) {
      const span = h('span', { class: 'bike-limits' }, 'Rolle: ');
      if (maxPowerText) span.append(h('strong', null, maxPowerText));
      if (maxPowerText && gradeText) span.append(' · ');
      if (gradeText) span.append(gradeText);
      box.append(span);
    }
    if (ctx.info && ctx.info.sim) box.append(h('span', { class: 'simtag' }, 'SIMULATOR'));
    return;
  }
  const lim = ctx.limits();
  if (!lim) { box.append(h('span', { class: 'muted' }, 'Grenzen werden geladen …')); return; }
  const src = { global: 'global', user: 'Nutzer' }[lim.speed_limit_source] || lim.speed_limit_source;
  box.append(h('span', { title: `Quelle der Tempogrenze: ${src}` }, 'Grenzen: Tempo max. ', h('strong', null, `${num(lim.max_speed_kmh)} km/h`),
    ` · Steigung ${num(lim.min_incline_pct, 0)}–${num(lim.max_incline_pct, 0)} %`));
  if (ctx.info && ctx.info.sim) box.append(h('span', { class: 'simtag' }, 'SIMULATOR'));
}

// ------------------------------------------------------------------ Banner (Verbindung, Alarme)
function activeAlarms() {
  const s = ctx.snap;
  return s && Array.isArray(s.alarms) ? s.alarms.filter((a) => a.active) : [];
}

function wasActive() {
  const s = ctx.snap;
  return !!s && ACTIVE_STATES.includes(s.state);
}

function renderBanners() {
  const box = $('banners');
  clear(box);
  const criticalKeys = new Set();
  if (ctx.link !== 'up') {
    const connecting = ctx.link === 'connecting';
    const msg = connecting ? 'Verbinde mit dem Pi …' : 'Verbindung zum Pi unterbrochen – verbinde neu …';
    const cls = connecting ? 'banner info' : 'banner critical blink';
    const kids = [h('strong', null, msg)];
    if (!connecting) {
      kids.push(h('div', null, wasActive()
        ? 'Das Training läuft auf dem Pi weiter. Angezeigte Werte sind nicht aktuell. Not-Stopp-Schlüssel in Reichweite halten; STOP unten versucht weiter zu senden.'
        : 'Angezeigte Werte sind nicht aktuell.'));
      if (wasActive()) criticalKeys.add('link_down');
    }
    box.append(h('div', { class: cls, role: 'alert' }, kids));
  }
  if (ctx.link === 'up' && ctx.snap && ctx.snap.connected === false) {
    if (ctx.snap.pause && ctx.snap.pause.disconnected) {
      // Gewolltes Trennen in der langen Pause (Entscheidung des Nutzers, 06.12.2026): kein Verbindungsverlust, kein Alarm;
      // der ruhige Hinweis kommt als Alarm der Stufe „info“ aus dem Snapshot.
    } else if (wasActive()) {
      box.append(h('div', { class: 'banner critical blink', role: 'alert' },
        h('strong', null, 'Keine Verbindung vom Pi zum Laufband'),
        h('div', null, 'Der Pi versucht die Wiederverbindung. Band ggf. physisch prüfen, Not-Stopp-Schlüssel bereithalten.')));
    } else if (ctx.snap.band_connect === 'on_start') {
      // Normalzustand: Das Band wird erst beim Start eines Trainings verbunden (Entscheidung des Nutzers, 03.12.2026).
      // Kein Banner (wäre ohne Training dauerhaft auf jeder Seite); Laufband-Seite und 3D-Anzeige zeigen den Zustand.
    } else {
      box.append(h('div', { class: 'banner warn', role: 'alert' }, h('strong', null, 'Keine Verbindung vom Pi zum Laufband')));
    }
  }
  for (const a of activeAlarms()) {
    const crit = a.level === 'critical';
    if (crit) criticalKeys.add(`${a.kind}@${a.wallclock || a.t}`);
    box.append(h('div', { class: `banner ${crit ? 'critical blink' : a.level === 'info' ? 'info' : 'warn'}`, role: 'alert' },
      h('strong', null, crit ? 'ALARM: ' : a.level === 'info' ? 'Hinweis: ' : 'Warnung: '), a.message));
  }
  const unlockHint = criticalKeys.size > 0 && !sound.muted && !sound.unlocked;
  if (unlockHint) box.append(h('div', { class: 'banner warn' }, 'Warnton noch nicht freigeschaltet – den Bildschirm einmal berühren.'));
  sound.update(criticalKeys);
  sound.notice(activeAlarms().filter((a) => a.level === 'warning' && a.kind === 'resumed_after_reconnect').map((a) => `${a.kind}@${a.wallclock || a.t}`));
}

// ------------------------------------------------------------------ STOP
function buildStop() {
  const btn = $('stop');
  btn.addEventListener('click', async () => {
    const res = $('stopresult');
    btn.classList.add('sending');
    const label = btn.querySelector('.lbl');
    label.textContent = 'STOP wird gesendet …';
    try {
      const r = await api.stop();
      showStop(!!r.stop_confirmed, r.message || (r.stop_confirmed ? 'STOP bestätigt.' : 'STOP nicht bestätigt.'));
    } catch (e) {
      showStop(false, `STOP konnte nicht gesendet werden: ${e.message}. Band physisch prüfen, Not-Stopp-Schlüssel ziehen!`);
    } finally {
      btn.classList.remove('sending');
      label.textContent = 'STOP / Pause';
    }
    res.focus?.();
  });
}

let stopTimer = null;
function showStop(ok, text) {
  const res = $('stopresult');
  clearTimeout(stopTimer);
  if (ok) stopTimer = setTimeout(() => { res.className = 'stopresult hidden'; }, 8000);
  clear(res);
  res.className = 'stopresult ' + (ok ? 'ok' : 'fail');
  res.append(h('span', { class: 'msg' }, h('strong', null, ok ? 'STOP bestätigt. ' : 'STOP NICHT bestätigt! '), text.replace(/^STOP (bestätigt|NICHT bestätigt)[.:]?\s*/, '')),
    h('button', { class: 'x', 'aria-label': 'Meldung schließen', onclick: () => { res.className = 'stopresult hidden'; } }, '✕'));
}

// ------------------------------------------------------------------ Router
function parseHash() {
  return resolveRoute(location.hash, { trainingActive: wasActive() });
}

async function route() {
  const resolved = parseHash();
  const { route: name, args, query } = resolved;
  if (resolved.redirect) history.replaceState(null, '', location.pathname + location.search + resolved.redirect);
  if (resolved.isDefault && !ctx.snap) defaultPending = true;
  const loader = ROUTES[name] || (wasActive() ? ROUTES.live : ROUTES.start);
  const token = ++navToken;
  if (current && current.destroy) { try { current.destroy(); } catch (e) { console.error(e); } }
  current = null;
  const view = $('view');
  clear(view);
  renderNavigation();
  window.scrollTo(0, 0);
  try {
    const mod = await loader();
    if (token !== navToken) return;
    const handle = (await mod.mount(view, { args, query })) || null;
    if (token !== navToken) {
      if (handle && handle.destroy) { try { handle.destroy(); } catch (e) { console.error(e); } }
      return;
    }
    current = handle;
  } catch (e) {
    console.error(e);
    view.append(h('div', { class: 'banner critical' }, `Seite konnte nicht geladen werden: ${e.message}`));
  }
}

// ------------------------------------------------------------------ Start
function start() {
  buildHeader();
  buildStop();
  mountObserve($('observe'));
  ctx.on(() => { renderLimits(); renderBanners(); renderNavigation(); wake.sync(); });
  ctx.on((c) => {
    if (defaultPending && c.snap) {
      defaultPending = false;
      if (wasActive() && resolveRoute(location.hash).isDefault) route();
    }
  });
  // Nutzereinstellung „Beim Trainingsstart automatisch zur 3D-Ansicht“ (reine Anzeige, Regeln in auto-3d.js)
  const auto3d = createAuto3d({ route: () => parseHash().route, go: () => { location.hash = '#/3d'; } });
  ctx.on((c) => auto3d.update(c.snap));
  // H15: Klang (Signale, Musik, Vorlesen) – nachgeladen und abgesichert: ein Fehler im Klangmodul darf die Oberfläche
  // (STOP, Alarme) nie verhindern. Registriert sich NACH renderBanners, damit der Alarmstatus aktuell ist.
  import('./klang-ui.js').then((m) => m.initKlang()).catch((e) => console.warn('Klang nicht verfügbar', e));
  document.addEventListener('visibilitychange', () => wake.onVisible());
  window.addEventListener('hashchange', () => {
    defaultPending = false;
    route();
  });
  api.info().then((i) => { ctx.info = i; ctx.emit(); }).catch(() => {});
  connectLive({
    onSnapshot: (s) => { ctx.setSnap(s); },
    onEvent: (e) => ctx.addEvent(e),
    onStatus: (up) => {
      ctx.setLink(up ? 'up' : 'down');
      if (up && !ctx.info) api.info().then((i) => { ctx.info = i; ctx.emit(); }).catch(() => {});
    },
  });
  renderLimits(); renderBanners();
  route();
}

start();
