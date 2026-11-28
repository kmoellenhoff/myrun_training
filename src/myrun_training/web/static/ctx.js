// Gemeinsamer Zustand der Oberfläche (zuletzt empfangener Snapshot, Verbindung, Grenzen) mit Abonnenten.

export const ctx = {
  snap: null,          // letzter Snapshot vom Pi
  info: null,          // GET /api/info
  link: 'connecting',  // 'connecting' | 'up' | 'down'
  events: [],          // letzte Laufband-Ereignisse
  listeners: new Set(),
  notify: () => {},    // wird von app.js gesetzt
  setSnap(s) { this.snap = s; this.emit(); },
  setLink(v) { this.link = v; this.emit(); },
  addEvent(e) { this.events.unshift(e); this.events.length = Math.min(this.events.length, 30); this.emit(); },
  emit() { for (const fn of [...this.listeners]) { try { fn(this); } catch (e) { console.error(e); } } },
  on(fn) { this.listeners.add(fn); return () => this.listeners.delete(fn); },
  limits() { return (this.snap && this.snap.limits) || (this.info && this.info.limits) || null; },
};
