// Läuferfigur mit Stand- und Laufanimation; prozeduraler Ersatz bei fehlendem Modell.
// Blickrichtung der Figur = +z des Objekts. Reine Anzeige.
import { THREE } from './engine.js';
import { clamp, mix } from './noise.js';
import { createCyclistFigure } from './cyclist.js';

const cadenceAt = (kmh) => clamp(140 + kmh * 3.2, 140, 200);  // Schritte je Minute

function addGroundShadow(group) {
  const geometry = new THREE.CircleGeometry(0.6, 16);
  geometry.rotateX(-Math.PI / 2);
  const material = new THREE.MeshBasicMaterial({
    color: 0x1a1020, transparent: true, opacity: 0.22, depthWrite: false,
    polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4,
  });
  const shadow = new THREE.Mesh(geometry, material);
  shadow.position.y = 0.04;
  group.add(shadow);
  return () => { geometry.dispose(); material.dispose(); };
}

const GHOST_TINT = new THREE.Color(0x9cc8ff);
// opts.ghost (H12): durchscheinende, bläuliche Geisterfigur ohne Schatten und Bodenfleck (gleiches Modell, gleiche Animation)
function ghostMaterial(m) {
  const g = m.clone();
  if (g.color) g.color.lerp(GHOST_TINT, 0.65);
  g.transparent = true; g.opacity = 0.35; g.depthWrite = false;
  return g;
}

export function createAvatar(asset = null, opts = {}) {
  const ghost = !!opts.ghost;
  // opts.tint (Hexfarbe): Trikotfarbe bzw. Farbstich (Mitläufer); opts.castShadow (Standard true): Schattenwurf (Mitläufer: false)
  const style = { tint: opts.tint ?? null, shadow: opts.castShadow !== false };
  const group = new THREE.Group();
  let sport = 'run', speed = 0, active = false, cadence = null;
  // Rad: Radfahrerfigur (3d/cyclist.js) statt Läufer/GLB; der Läufer-Asset bleibt für den Wechsel zurück gemerkt
  const build = (asset) => (sport === 'bike' ? createCyclistFigure(ghost, style)
    : asset ? createModelAvatar(asset, ghost, style) : createFallbackAvatar(ghost, style));
  let figure = build(asset);
  group.add(figure.group);
  function swap(next) {
    next.setSpeed(speed, active, cadence);
    figure.group.removeFromParent();
    figure.dispose();
    figure = next;
    group.add(figure.group);
  }

  return {
    group,
    setAsset(next = null) {
      if (asset === next) return;
      asset = next;
      if (sport === 'bike') return;
      swap(build(next));
    },
    setSport(next) {
      const s = next === 'bike' ? 'bike' : 'run';
      if (s === sport) return;
      sport = s;
      swap(build(asset));
    },
    get sport() { return sport; },
    setSpeed(kmh, running, cadenceRpm = null) {
      speed = kmh;
      active = running;
      cadence = cadenceRpm;
      figure.setSpeed(kmh, running, cadenceRpm);
    },
    get moving() { return figure.moving; },
    update(dt) { figure.update(dt); },
    dispose() { figure.dispose(); },
  };
}

function createModelAvatar(asset, ghost, style = {}) {
  const group = new THREE.Group(), model = asset.clone();
  group.add(model);
  const disposeShadow = ghost ? () => {} : addGroundShadow(group);
  const skeletons = new Set(), ghostMats = [];
  const tintColor = style.tint != null ? new THREE.Color(style.tint) : null;
  const tintMat = (m) => { const c = m.clone(); if (c.color) c.color.lerp(tintColor, 0.35); return c; };
  model.traverse((object) => {
    if (object.isSkinnedMesh) {
      skeletons.add(object.skeleton);
      object.castShadow = !ghost && style.shadow !== false;
    }
    if (tintColor && !ghost && object.isMesh) {      // Mitläufer: eigene Materialkopien mit Farbstich
      object.material = Array.isArray(object.material) ? object.material.map(tintMat) : tintMat(object.material);
      ghostMats.push(...[].concat(object.material));
    }
    if (ghost && object.isMesh) {
      object.castShadow = false;
      object.material = Array.isArray(object.material) ? object.material.map(ghostMaterial) : ghostMaterial(object.material);
      ghostMats.push(...[].concat(object.material));
    }
  });

  const mixer = new THREE.AnimationMixer(model);
  const idle = mixer.clipAction(asset.idle).play();
  const run = mixer.clipAction(asset.run).setEffectiveWeight(0).play();
  mixer.update(0);
  let moving = 0, speedKmh = 0;

  return {
    group,
    setSpeed(kmh, active) { speedKmh = active ? Math.max(0, kmh || 0) : 0; },
    get moving() { return moving; },
    update(dt) {
      moving += ((speedKmh > 0.4 ? 1 : 0) - moving) * Math.min(1, dt * 6);
      idle.setEffectiveWeight(1 - moving);
      run.setEffectiveWeight(moving).setEffectiveTimeScale(asset.run.duration * cadenceAt(speedKmh) / 120);
      mixer.update(dt);
    },
    dispose() {
      mixer.stopAllAction();
      mixer.uncacheRoot(model);
      for (const skeleton of skeletons) skeleton.dispose();
      for (const m of ghostMats) m.dispose();
      disposeShadow();
    },
  };
}

function createFallbackAvatar(ghost = false, style = {}) {
  const group = new THREE.Group();
  const root = new THREE.Group(); group.add(root);
  const lam = (c) => (ghost
    ? new THREE.MeshLambertMaterial({ color: new THREE.Color(c).lerp(GHOST_TINT, 0.65), flatShading: true, transparent: true, opacity: 0.35, depthWrite: false })
    : new THREE.MeshLambertMaterial({ color: c, flatShading: true }));
  const M = { shirt: lam(style.tint != null && !ghost ? style.tint : 0x2f9de6), shirt2: lam(0xdff3ff), shorts: lam(0x1b2740), skin: lam(0xe9b48b), hair: lam(0x3b2a20), shoe: lam(0xf4f4f4), sole: lam(0xff7a3d), band: lam(0xff4d4d) };
  const geos = [];
  const box = (w, h, d, mat, x, y, z, parent) => {
    const g = new THREE.BoxGeometry(w, h, d); geos.push(g);
    const m = new THREE.Mesh(g, mat); m.position.set(x, y, z); m.castShadow = !ghost && style.shadow !== false; parent.add(m); return m;
  };
  const hips = new THREE.Group(); hips.position.y = 0.93; root.add(hips);
  box(0.37, 0.2, 0.25, M.shorts, 0, 0, 0, hips);
  const torso = new THREE.Group(); torso.position.y = 0.08; torso.rotation.x = 0.17; hips.add(torso);
  box(0.43, 0.58, 0.26, M.shirt, 0, 0.3, 0, torso); box(0.44, 0.08, 0.27, M.shirt2, 0, 0.18, 0, torso);
  box(0.1, 0.1, 0.1, M.skin, 0, 0.64, 0, torso);
  const head = new THREE.Group(); head.position.set(0, 0.8, 0.02); head.rotation.x = -0.12; torso.add(head);
  const hg = new THREE.IcosahedronGeometry(0.135, 1); geos.push(hg);
  const hm = new THREE.Mesh(hg, M.skin); hm.castShadow = !ghost && style.shadow !== false; head.add(hm);
  const hairG = new THREE.SphereGeometry(0.145, 8, 5, 0, Math.PI * 2, 0, Math.PI * 0.55); geos.push(hairG);
  const hair = new THREE.Mesh(hairG, M.hair); hair.position.set(0, 0.01, -0.02); hair.rotation.x = -0.35; hair.castShadow = !ghost && style.shadow !== false; head.add(hair);
  const bandG = new THREE.CylinderGeometry(0.142, 0.142, 0.04, 9); geos.push(bandG);
  const band = new THREE.Mesh(bandG, M.band); band.position.y = 0.045; head.add(band);

  const arm = (sx) => {
    const sh = new THREE.Group(); sh.position.set(sx * 0.255, 0.54, 0); torso.add(sh);
    box(0.1, 0.3, 0.1, M.shirt, 0, -0.14, 0, sh);
    const el = new THREE.Group(); el.position.y = -0.29; sh.add(el);
    box(0.085, 0.27, 0.085, M.skin, 0, -0.13, 0, el); box(0.09, 0.09, 0.09, M.skin, 0, -0.3, 0, el);
    return { sh, el };
  };
  const leg = (sx) => {
    const hp = new THREE.Group(); hp.position.set(sx * 0.1, -0.08, 0); hips.add(hp);
    box(0.16, 0.46, 0.16, M.skin, 0, -0.22, 0, hp); box(0.175, 0.2, 0.175, M.shorts, 0, -0.1, 0, hp);
    const kn = new THREE.Group(); kn.position.y = -0.45; hp.add(kn);
    box(0.125, 0.44, 0.125, M.skin, 0, -0.22, 0, kn);
    const ft = new THREE.Group(); ft.position.y = -0.44; kn.add(ft);
    box(0.125, 0.07, 0.29, M.shoe, 0, -0.04, 0.07, ft); box(0.13, 0.035, 0.3, M.sole, 0, -0.085, 0.07, ft);
    return { hp, kn, ft };
  };
  const A = [arm(1), arm(-1)], Lg = [leg(1), leg(-1)];

  const disposeShadow = ghost ? () => {} : addGroundShadow(group);

  let phase = 0, moving = 0, speedKmh = 0;
  const api = {
    group,
    // Tempo in km/h; run = Figur läuft (sonst Stand)
    setSpeed(kmh, run) { speedKmh = run ? Math.max(0, kmh || 0) : 0; },
    get moving() { return moving; },
    update(dt) {
      const target = speedKmh > 0.4 ? 1 : 0;
      moving += (target - moving) * Math.min(1, dt * 6);
      const cadence = cadenceAt(speedKmh);
      phase += dt * (cadence / 120) * Math.PI * 2 * (moving > 0.05 ? 1 : 0);
      const amp = clamp(0.45 + speedKmh * 0.045, 0.45, 1.05) * moving;
      for (let k = 0; k < 2; k++) {
        const ph = phase + k * Math.PI, L = Lg[k], Ar = A[k], s = Math.sin(ph), c = Math.cos(ph);
        L.hp.rotation.x = mix(0.0, 0.1 + 0.62 * s * amp, moving);
        L.kn.rotation.x = mix(0.04, (0.55 + 0.75 * (0.5 - 0.5 * c)) * amp + 0.12, moving);
        L.ft.rotation.x = mix(0, 0.25 - 0.3 * s * amp, moving);
        Ar.sh.rotation.x = mix(0.05, -0.85 * s * amp * 0.9 + 0.1, moving);
        Ar.el.rotation.x = mix(-0.15, -1.25, moving);
      }
      hips.position.y = 0.93 - 0.035 * moving + 0.03 * moving * Math.abs(Math.sin(phase)) * amp;
      torso.rotation.x = mix(0.03, 0.17 + 0.03 * amp, moving);
      root.position.y = -0.04;
    },
    dispose() { for (const g of geos) g.dispose(); for (const m of Object.values(M)) m.dispose(); disposeShadow(); },
  };
  return api;
}
