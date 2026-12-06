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

  function render() {
    const c = segmentCountdown(snap, { elapsedS: (now() - atMs) / 1000, linkUp });
    root.hidden = !c;
    if (c) {
      if (num.textContent !== c.text) num.textContent = c.text;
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
    dispose() { if (timer) clearInterval(timer); timer = null; root.remove(); },
  };
}
