// Hilfsfunktionen: DOM-Aufbau ohne HTML-Zeichenketten (alle Texte als Textknoten) und Formatierung.

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'selected') el[k] = v;
      else el.setAttribute(k, v === true ? '' : String(v));
    }
  }
  add(el, kids);
  return el;
}

export function add(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}

export function clear(el) { el.replaceChildren(); return el; }

export function num(v, d = 1) {
  return v == null || !Number.isFinite(v) ? '–' : v.toFixed(d).replace('.', ',');
}

export function dur(s) {
  if (s == null || !Number.isFinite(s)) return '–:––';
  s = Math.max(0, Math.round(s));
  const hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60), ss = s % 60;
  const p = (x) => String(x).padStart(2, '0');
  return hh > 0 ? `${hh}:${p(mm)}:${p(ss)}` : `${p(mm)}:${p(ss)}`;
}

export function km(m, d = 2) { return m == null || !Number.isFinite(m) ? '–' : num(m / 1000, d); }

export function pace(kmh) {
  if (kmh == null || !(kmh > 0.3)) return '–:––';
  const s = Math.round(3600 / kmh);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function parseNum(text) {
  const t = String(text ?? '').trim().replace(',', '.');
  if (t === '') return null;
  const v = Number(t);
  return Number.isFinite(v) ? v : NaN;
}

// "mm:ss", "h:mm:ss" oder nur Minuten; liefert Sekunden, null (leer) oder NaN (ungültig)
export function parseDur(text) {
  const t = String(text ?? '').trim();
  if (t === '') return null;
  const parts = t.split(':');
  if (parts.length > 3 || parts.some((p) => !/^\d+([.,]\d+)?$/.test(p.trim()))) return NaN;
  const n = parts.map((p) => Number(p.replace(',', '.')));
  if (n.length === 1) return n[0] * 60;
  if (n.length === 2) return n[0] * 60 + n[1];
  return n[0] * 3600 + n[1] * 60 + n[2];
}

export function dateTime(iso) {
  if (!iso) return '–';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
}

export function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
  } catch (e) { /* Speicher nicht verfügbar */ }
  return null;
}

export const ACTIVE_STATES = ['starting', 'running', 'pausing', 'paused', 'resuming', 'connection_lost', 'listen_only'];

// Garmin-Upload-Status (summary.json: upload.state) in lesbarer Form
export const UPLOAD_TEXT = { pending: 'läuft', ok: 'hochgeladen', duplicate: 'bereits bei Garmin vorhanden', failed: 'fehlgeschlagen', skipped: 'übersprungen' };
