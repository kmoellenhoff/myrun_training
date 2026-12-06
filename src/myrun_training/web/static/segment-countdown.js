// Countdown am Segmentende (reine Anzeige): in den letzten ~10 s eines Zeit- oder Distanzschritts groß und blinkend
// die Restsekunden bzw. Restmeter. Reine Funktionen (mit node --test testbar) plus ein kleines DOM-Overlay.
// Ändert nichts an Engine, Befehlen oder Grenzen; das Overlay fängt nie Klicks (pointer-events: none).

export const COUNTDOWN_S = 10;

const finite = (v) => typeof v === 'number' && Number.isFinite(v);

// Ist-Geschwindigkeit in m/s (Messwert; Soll-Tempo zählt nicht). Unbekannt oder ≤ 0 → null.
export function actualSpeedMps(snap) {
  const t = snap?.telemetry ?? {};
  const kmh = finite(t.speed_meas_kmh) ? t.speed_meas_kmh : (finite(t.speed_kmh) ? t.speed_kmh : null);
  return kmh != null && kmh > 0 ? kmh / 3.6 : null;
}

// Restmeter für die Anzeige: ab 10 m auf 5 m gerundet, darunter auf 1 m (mindestens 1 m).
export function roundMeters(m) {
  if (!finite(m) || m <= 0) return 1;
  if (m >= 10) return Math.max(10, Math.round(m / 5) * 5);
  return Math.max(1, Math.round(m));
}

// Gilt der Schritt als Kandidat? Nur Zustand „läuft“, verbunden, regulärer Schritt (nicht offen, kein Strecke-ablaufen).
export function countdownEligible(snap, { linkUp = true } = {}) {
  if (!snap || snap.state !== 'running' || !linkUp) return false;
  if (snap.link_status === 'down' || snap.link_status === 'connecting') return false;
  if (snap.course_walk) return false;
  if (snap.pause && snap.pause.disconnected) return false;
  const deviceConnected = snap.bike ? snap.bike.trainer_connected : snap.connected;
  if (deviceConnected === false) return false;
  const cur = snap.current_step;
  if (!cur || cur.open) return false;
  return true;
}

// Ergebnis: null oder { kind: 'time'|'distance', value, text, label }.
// elapsedS: seit Eintreffen des Snapshots vergangene Zeit (lokale Fortschreibung, Reste nie unter 0).
export function segmentCountdown(snap, { elapsedS = 0, linkUp = true } = {}) {
  if (!countdownEligible(snap, { linkUp })) return null;
  const cur = snap.current_step;
  const dt = finite(elapsedS) && elapsedS > 0 ? elapsedS : 0;
  if (finite(cur.remaining_s)) {
    const rem = Math.max(0, cur.remaining_s - dt);
    if (rem > 0 && rem <= COUNTDOWN_S) {
      const value = Math.max(1, Math.min(COUNTDOWN_S, Math.ceil(rem - 1e-9)));
      return { kind: 'time', value, text: String(value), label: `${value} Sekunden bis zum Schrittende` };
    }
    return null;
  }
  if (finite(cur.remaining_m)) {
    const v = actualSpeedMps(snap);
    if (v == null) return null;
    const rem = Math.max(0, cur.remaining_m - v * dt);
    if (rem > 0 && rem / v <= COUNTDOWN_S) {
      const value = roundMeters(rem);
      return { kind: 'distance', value, text: `${value} m`, label: `noch ${value} Meter bis zum Schrittende` };
    }
  }
  return null;
}

const STYLE_ID = 'seg-countdown-style';
const CSS = `
.seg-cd { position: absolute; inset: 0; z-index: 2; display: flex; align-items: center; justify-content: center; pointer-events: none; }
.seg-cd[hidden] { display: none; }
.seg-cd.seg-cd-fixed { position: fixed; z-index: 30; bottom: calc(var(--stop-h, 56px) + var(--safe-b, 0px) + 8px); }
.seg-cd-num { font: 900 clamp(48px, 18vmin, 150px)/1 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: #fff;
  padding: .04em .22em; border-radius: .2em; background: rgba(11, 16, 24, .42);
  -webkit-text-stroke: 2px rgba(0, 0, 0, .55); paint-order: stroke fill;
  text-shadow: 0 2px 4px rgba(0, 0, 0, .9), 0 0 22px rgba(0, 0, 0, .75); animation: seg-cd-blink 1s ease-in-out infinite; }
/* Läuft der Countdown, während die Kreuzungsauswahl sichtbar ist, steht die Zahl in deren Kopfzeile (der Titel „Weggabel …“
   weicht für die paar Sekunden); das Panel wächst dadurch kaum, Knöpfe bleiben frei, +/− und HUD-Kacheln werden nicht überdeckt.
   Die Zahl nimmt keine Klicks an. */
.s3d-junc.seg-cd-has { --seg-h: 26px; padding-top: calc(var(--seg-h) + 5px) !important; }
@media (min-width: 1000px) { .s3d-junc.seg-cd-has { --seg-h: 34px; } }
.s3d-junc.seg-cd-has .s3d-junc-title { display: none; }
.seg-cd-num.seg-cd-inj { position: absolute; left: 10px; top: 3px; z-index: 1; height: var(--seg-h); box-sizing: border-box; display: flex; align-items: center;
  font: 900 calc(var(--seg-h) - 5px)/1 system-ui, sans-serif; padding: 0 7px; -webkit-text-stroke: 1px rgba(0, 0, 0, .55); pointer-events: none; }
@keyframes seg-cd-blink { 0%, 100% { opacity: 1; } 50% { opacity: .35; } }
@media (prefers-reduced-motion: reduce) { .seg-cd-num { animation: none; } }
.banners { position: relative; z-index: 35; }
`;

function ensureStyle() {
  if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return;
  const el = document.createElement('style');
  el.id = STYLE_ID;
  el.textContent = CSS;
  document.head.append(el);
}

// Overlay einhängen. fixed=true: Bildschirmmitte oberhalb der STOP-Leiste (Live-Seite); sonst absolut im Container (3D-HUD).
// Gibt { update(snap, { linkUp }), dispose() } zurück. Schreibt zwischen Snapshots mit eigenem Takt fort.
export function mountSegmentCountdown(container, { fixed = false } = {}) {
  ensureStyle();
  const num = document.createElement('div');
  num.className = 'seg-cd-num';
  const root = document.createElement('div');
  root.className = `seg-cd${fixed ? ' seg-cd-fixed' : ''}`;
  root.hidden = true;
  root.setAttribute('aria-hidden', 'true');
  root.dataset.segCountdown = '';
  root.append(num);
  container.append(root);
  let snap = null, linkUp = true, atMs = 0, timer = null;
  const now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());

  // 3D: Ist die Kreuzungsauswahl (.s3d-junc) sichtbar, wandert die Zahl in eine eigene Zeile oben in deren Panel (sonst überdeckt sie Panel/Knöpfe).
  let host = null;
  function placeNumber(active) {
    if (fixed) return;
    const juncs = container.parentElement ? Array.from(container.parentElement.querySelectorAll('.s3d-junc')) : [];
    const want = active ? (juncs.find((j) => !j.hidden) || null) : null;
    if (want === host) return;
    if (host) host.classList.remove('seg-cd-has');
    host = want;
    if (host) { host.classList.add('seg-cd-has'); host.append(num); num.classList.add('seg-cd-inj'); }
    else { num.classList.remove('seg-cd-inj'); num.style.left = ''; root.append(num); }
  }

  // Waagerechte Position in der oberen Zeile des Panels: möglichst mittig, aber nicht unter anderen HUD-Elementen (Kacheln, +/−, Minikarte).
  function positionInHost() {
    const pr = host.getBoundingClientRect();
    const w = num.offsetWidth || 40, hgt = num.offsetHeight || 26;
    const y0 = pr.top + 4, y1 = y0 + hgt;
    const others = Array.from(container.parentElement.querySelectorAll('.s3d-hud-panel, .s3d-hud-badge, .pm-btn, .pm-val, .s3d-minimap, .s3d-tools, .s3d-walk-panel'))
      .filter((el) => !host.contains(el) && !el.closest('[hidden]'))
      .map((el) => el.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0 && r.top < y1 + 1 && r.bottom > y0 - 1);
    const free = (x) => !others.some((r) => pr.left + x < r.right + 2 && pr.left + x + w > r.left - 2);
    const mid = Math.max(10, (pr.width - w) / 2);
    let best = mid, bestD = Infinity;
    for (let x = 10; x <= pr.width - w - 10; x += 6) {
      const d = Math.abs(x - mid);
      if (d < bestD && free(x)) { best = x; bestD = d; }
    }
    num.style.left = `${Math.round(best)}px`;
  }

  function render() {
    const c = segmentCountdown(snap, { elapsedS: (now() - atMs) / 1000, linkUp });
    placeNumber(Boolean(c));
    root.hidden = !c || host !== null;
    num.hidden = !c;
    if (c) {
      if (num.textContent !== c.text) num.textContent = c.text;
      if (host) positionInHost();
      root.dataset.kind = c.kind;
    } else {
      num.textContent = '';
      delete root.dataset.kind;
    }
    // Takt nur laufen lassen, solange ein Schritt aktiv ist.
    const want = countdownEligible(snap, { linkUp });
    if (want && !timer) timer = setInterval(render, 250);
    else if (!want && timer) { clearInterval(timer); timer = null; }
  }

  return {
    update(next, opts = {}) {
      if (next !== snap) { snap = next; atMs = now(); }
      linkUp = opts.linkUp !== false;
      render();
    },
    dispose() { if (timer) clearInterval(timer); timer = null; if (host) host.classList.remove('seg-cd-has'); num.remove(); root.remove(); },
  };
}
