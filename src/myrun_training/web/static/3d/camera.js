// Kameras der Szene: „Verfolger“ (Standard, leicht erhöht hinter der Figur, geglättet) und „Ego“ (Augenhöhe).
// Reine Anzeige; verändert nur die Kamera der Engine.
import { THREE } from './engine.js';

export const CAMERA_MODES = ['verfolger', 'ego'];
export const EGO_AHEAD_M = 0.3;     // Ego: Kamera so weit vor der Figurmitte

export function createCameraRig(engine, { style = 'island', groundAt = null } = {}) {
  const cam = engine.camera;
  const P = style === 'stadium'
    ? { back: 9.5, up: 3.2, ahead: 14, lookUp: 1.0, fov: 54, lat: 0.0 }
    : { back: 7.6, up: 3.2, ahead: 16, lookUp: 1.0, fov: 50, lat: 0.0 };
  let mode = 'verfolger', first = true;
  const pos = new THREE.Vector3(), look = new THREE.Vector3(), want = new THREE.Vector3(), wantLook = new THREE.Vector3();
  const fovTarget = { v: P.fov };
  let shotW = 0, shotFov = 58;      // C2: Anteil der Überfahrt-Kamera (weich nachgeführt) und deren Sichtfeld
  const shotWant = new THREE.Vector3(), shotLook = new THREE.Vector3();

  function applyFov(dt) {
    fovTarget.v = (mode === 'ego' ? 64 : P.fov) * (1 - shotW) + shotFov * shotW;
    if (Math.abs(cam.fov - fovTarget.v) > 0.05) { cam.fov += (fovTarget.v - cam.fov) * Math.min(1, dt * 4); cam.updateProjectionMatrix(); }
  }
  const rig = {
    get mode() { return mode; },
    setMode(m) { if (CAMERA_MODES.includes(m)) { mode = m; first = true; } },
    toggle() { rig.setMode(mode === 'verfolger' ? 'ego' : 'verfolger'); return mode; },
    snap() { first = true; },
    get backM() { return P.back; },
    get aheadM() { return mode === 'ego' ? 25 : P.ahead; },
    // Verfolger: Kamera hinter der Figur auf dem Weg (back) und erhöht; Ego: Augenhöhe an der Figur. ahead = Blickpunkt auf dem Weg.
    // shot (C2, optional): Überfahrt-Kamera { pos, look, fov, weight } an der gezeichneten Position der Figur (3d/ferrycam.js)
    follow(dt, { figure, back, ahead, dir, shot = null }) {
      if (mode === 'ego') {
        // Augen knapp vor der Figur und ohne Nachlauf: sonst ragt die Figur beim Laufen ins Bild (Figur ist ausgeblendet)
        want.copy(figure).addScaledVector(dir, EGO_AHEAD_M); want.y += 1.62;
        wantLook.copy(ahead); wantLook.y += 1.3;
      } else {
        want.copy(back); want.y += P.up;
        wantLook.copy(ahead); wantLook.y += P.lookUp;
        if (groundAt) { const g = groundAt(want.x, want.z); if (want.y < g + 1.4) want.y = g + 1.4; }
      }
      // C2: Überfahrt-Kamera einblenden. Gewicht weich nachführen (kein Sprung zwischen Verfolger/Ego und Boot), Glättung mit dem Gewicht
      // verkürzen: die gezeichnete Figur bewegt sich im Zeitraffer 10-fach schnell, eine träge Kamera bliebe sonst weit zurück.
      const wTarget = shot ? shot.weight : 0;
      if (shot) { shotWant.set(shot.pos.x, shot.pos.y, shot.pos.z); shotLook.set(shot.look.x, shot.look.y, shot.look.z); shotFov = shot.fov; }
      if (first) shotW = wTarget; else shotW += (wTarget - shotW) * (1 - Math.exp(-dt / 0.45));
      if (shot && shotW > 0.001) { want.lerp(shotWant, shotW); wantLook.lerp(shotLook, shotW); }
      if (first) { pos.copy(want); look.copy(wantLook); first = false; }
      else {
        const k = 1 - Math.exp(-dt / ((mode === 'ego' ? 0.12 : 0.38) * (1 - shotW) + 0.04 * shotW)), k2 = 1 - Math.exp(-dt / (0.3 * (1 - shotW) + 0.06 * shotW));
        if (mode === 'ego') pos.copy(want); else pos.lerp(want, k);
        // Nach der Glättung noch einmal: die nachgeführte Kamera darf bei steil wechselndem Gelände (Weggabel, Rampe) nie im Boden stecken
        if (groundAt && mode !== 'ego') { const g = groundAt(pos.x, pos.z); if (pos.y < g + 1.0) pos.y = g + 1.0; }
        look.lerp(wantLook, k2);
      }
      cam.position.copy(pos); cam.lookAt(look); applyFov(dt);
    },
    // Leerlauf: Kamera von außen vorgegeben
    place(position, target) { cam.position.copy(position); cam.lookAt(target); pos.copy(position); look.copy(target); first = true; },
    setStyle(s) { Object.assign(P, s === 'stadium' ? { back: 9.5, up: 3.2, ahead: 14, fov: 54 } : { back: 7.6, up: 3.2, ahead: 16, fov: 50 }); },
  };
  return rig;
}
