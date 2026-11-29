// Bildschirm während des Trainings anlassen. Die Oberfläche läuft meist über Klartext-HTTP im Heimnetz (kein sicherer Kontext):
// dort fehlt navigator.wakeLock. NoSleep.js (vendor/nosleep, MIT) nutzt die Wake Lock API, wenn vorhanden, sonst ein
// stummes, verstecktes Endlos-Video (Daten-URI). Aktiviert wird nur aus einer Benutzergeste heraus (START, Fortsetzen,
// Steuerung übernehmen, ERG an, erste Berührung bei aktivem Training); Abschalten bei Trainingsende.
import { ctx } from './ctx.js';
import { ACTIVE_STATES } from './util.js';

const GRACE_MS = 8000;          // nach einer Aktivierung (z. B. START) gilt das Training schon als aktiv
let noSleep = null;
let busy = false;
let graceUntil = 0;

function lib() {
  if (!noSleep && typeof window.NoSleep === 'function') {
    try { noSleep = new window.NoSleep(); window.__noSleep = noSleep; } catch (e) { noSleep = null; }
  }
  return noSleep;
}

export const wake = {
  get enabled() { return !!(noSleep && noSleep.isEnabled); },
  get available() { return typeof window.NoSleep === 'function'; },

  // Muss synchron aus einem Klick-/Touch-Handler aufgerufen werden (Benutzergeste).
  activate() {
    const ns = lib();
    if (!ns) return Promise.resolve(false);
    graceUntil = Date.now() + GRACE_MS;
    setTimeout(() => wake.sync(), GRACE_MS + 200);
    if (ns.isEnabled || busy) return Promise.resolve(ns.isEnabled);
    busy = true;
    return ns.enable().then(() => true, () => false).finally(() => { busy = false; ctx.emit(); });
  },

  deactivate() {
    if (noSleep && noSleep.isEnabled) { try { noSleep.disable(); } catch (e) { /* ignorieren */ } ctx.emit(); }
  },

  trainingActive() {
    const s = ctx.snap;
    return !!s && ACTIVE_STATES.includes(s.state);
  },

  // Bei Zustandsänderungen: nach Trainingsende (oder ohne aktives Training) wieder freigeben.
  sync() {
    if (!this.trainingActive() && Date.now() >= graceUntil) this.deactivate();
  },

  // Tab wieder sichtbar: iOS gibt die Sperre beim Wegwechseln frei -> erneut anfordern (best effort).
  onVisible() {
    if (document.hidden || !this.trainingActive()) return;
    const ns = lib();
    if (ns && ns.isEnabled) ns.disable();
    this.activate();
  },
};

// Erste Berührung bei aktivem Training (z. B. nach Seitenneuladen): aktivieren, solange noch nicht an.
for (const type of ['pointerdown', 'touchend', 'click']) {
  document.addEventListener(type, () => { if (wake.trainingActive() && !wake.enabled) wake.activate(); }, { capture: true, passive: true });
}
