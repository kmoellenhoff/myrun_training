// Einbindung der Streckenansicht: verbindet Modelle (props), Szene (scenery), Figur (avatar), Kamera (camera) und
// Bewegung (motion). createCourseView(engine, {quality}) → {setCourse(course3d), update(snapshot), setCameraMode, dispose}.
// Reine Anzeige, keine Steuerbefehle.
import { THREE } from './engine.js';      // Aktivitätsfotos: separate Übersichtskamera
import { THEMES } from './theme.js';      // Aktivitätsfotos: Meereshintergrund der Übersicht
import { loadAssets, loadFigure } from './assets.js';
import { DEFAULT_FIGURE } from './figures.js';
import { createProps } from './props.js';
import { buildCourse } from './scenery.js';
import { createAvatar } from './avatar.js';
import { createCameraRig } from './camera.js';
import { createMotion } from './motion.js';
import { createGhost } from './ghost.js';      // H12
import { createBots } from './bots.js';      // Mitläufer (Bots)
import { createFpsGuard } from './bots_model.js';

export function createCourseView(engine, { quality, exag = 3, cameraMode = 'verfolger', onBotsReduced = null } = {}) {
  let props = null, course = null, avatar = null, ghost = null, bots = null, rig = null, motion = null, c3d = null, lastSnap = null, mode = cameraMode, gone = false;

  let assets, figureId = 'classic', figureAsset = null;
  // Leistungsschutz der Mitläufer (nur Ansicht und Sitzung); lebt über den Neuaufbau der Szene hinweg
  const botsGuard = createFpsGuard();
  const onBotsPick = () => botsGuard.reset();      // bots-ui.js: der Nutzer wählt die Stufe selbst neu
  window.addEventListener('myrun-bots-pick', onBotsPick);

  function teardown() {
    if (avatar) { avatar.group.removeFromParent(); avatar.dispose(); }
    if (ghost) ghost.dispose();
    if (bots) bots.dispose();
    if (course) course.dispose();
    if (props) props.dispose();
    props = course = avatar = ghost = bots = rig = motion = null;
  }

  function setCourse(next) {
    teardown();
    c3d = next;
    if (!next) return;
    props = createProps(engine.quality || quality, assets);
    course = buildCourse(engine, next, props, { exag });
    course.id = next.id;
    avatar = createAvatar(figureAsset);
    engine.scene.add(avatar.group);
    ghost = createGhost(engine, figureAsset);      // H12: Geist-Tempomacher (reine Anzeige)
    bots = createBots(engine, { guard: botsGuard, onReduced: () => { if (onBotsReduced) onBotsReduced(); } });      // Mitläufer: reine Anzeige
    rig = createCameraRig(engine, { style: course.stadium ? 'stadium' : 'island', groundAt: course.groundAt });
    rig.setMode(mode);
    motion = createMotion({ engine, course, avatar, camera: rig, ghost, bots });
    if (lastSnap) motion.update(lastSnap);
    // ===== H17 Anfang
    if (lastSnap && course.stadiumFun) course.stadiumFun.onSnapshot(lastSnap);
    // ===== H17 Ende
  }

  function setFigureAsset(asset) {
    if (asset === figureAsset) return;
    figureAsset = asset;
    if (!avatar) return;
    avatar.setAsset(asset);
    ghost.setAsset(asset);
    engine.invalidateShadows();
  }

  function selectFigure(id = DEFAULT_FIGURE) {
    if (id === figureId) return;
    figureId = id;
    setFigureAsset(null);
    loadFigure(id).then((asset) => {
      if (!gone && id === figureId) setFigureAsset(asset);
    });
  }

  // Der Kurs erscheint sofort mit Ersatzmodellen und wird nach dem Laden einmal neu aufgebaut.
  loadAssets(engine.quality || quality).then((loaded) => {
    if (gone) return;
    assets = loaded;
    if (c3d && Object.values(assets).some(Boolean)) setCourse(c3d);
  });

  const offFrame = engine.onFrame((dt, t) => {
    if (!course || gone) return;
    motion.tick(dt);
    course.update(dt, t, motion.focus, engine.camera.position);
  });
  // Qualitätswechsel: Szene mit der neuen Stufe neu aufbauen (Dichte, Detailstufen, Schatten)
  const offQuality = engine.onQuality(() => { botsGuard.noteQualityChange(); if (c3d && !gone) { const c = c3d; setCourse(c); } });

  return {
    setCourse,
    update(snapshot) {
      lastSnap = snapshot;
      if (snapshot) selectFigure(snapshot.user?.avatar);
      if (motion) motion.update(snapshot);
      // ===== H17 Anfang: Reaktionen der Innenraum-Kulisse (nur Snapshot-Daten)
      if (course && course.stadiumFun) course.stadiumFun.onSnapshot(snapshot);
      // ===== H17 Ende
    },
    // ===== Aktivitätsfotos Anfang: separate Übersichtskamera und markierte Route.
    capturePhoto(kind, snapshot) {
      if (!course || !c3d || gone) return Promise.resolve(null);
      if (kind !== 'overview') {
        const photoCamera = engine.camera.clone();
        photoCamera.aspect = 16 / 9; photoCamera.updateProjectionMatrix();
        return engine.capturePhoto(photoCamera);
      }
      const network = c3d.network, route = network?.routes?.find(r => r.id === snapshot?.photo_route_id);
      const ids = route?.edges || network?.default_route;
      const paths = ids?.map(id => network.edges.find(e => e.id === id)?.path).filter(Boolean) || [c3d.path];
      const points = [...(c3d.scenery?.land || []), ...(c3d.path || []), ...paths.flatMap(path => path || [])];
      if (!points.length) return Promise.resolve(null);
      const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
      const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
      const span = Math.max(maxX - minX, maxY - minY, 100), x = (minX + maxX) / 2, z = -(minY + maxY) / 2;
      const halfHeight = span * 0.65;
      const camera = new THREE.OrthographicCamera(-halfHeight * 16 / 9, halfHeight * 16 / 9, halfHeight, -halfHeight, 0.1, span * 10 + 1000);
      camera.position.set(x + span, span * 1.6, z + span);
      camera.lookAt(x, 0, z); camera.updateMatrixWorld();
      const overlay = new THREE.Group(), material = new THREE.MeshBasicMaterial({ color: 0xff4433, depthTest: false, side: THREE.DoubleSide });
      for (const path of paths) {
        if (!path || path.length < 2) continue;
        const verts = [], width = Math.max(2, span * 0.003);
        for (let i = 1; i < path.length; i++) {
          const a = path[i - 1], b = path[i], dx = b[0] - a[0], dz = -(b[1] - a[1]), len = Math.hypot(dx, dz);
          if (!len) continue;
          const ox = -dz / len * width, oz = dx / len * width;
          const ay = course.groundAt(a[0], -a[1]) + 5, by = course.groundAt(b[0], -b[1]) + 5;
          const al = [a[0] + ox, ay, -a[1] + oz], ar = [a[0] - ox, ay, -a[1] - oz];
          const bl = [b[0] + ox, by, -b[1] + oz], br = [b[0] - ox, by, -b[1] - oz];
          verts.push(...al, ...ar, ...bl, ...ar, ...br, ...bl);
        }
        const geometry = new THREE.BufferGeometry(); geometry.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
        const line = new THREE.Mesh(geometry, material); line.renderOrder = 999; overlay.add(line);
      }
      engine.scene.add(overlay);
      const fog = engine.scene.fog, background = engine.scene.background;
      engine.scene.fog = null;
      engine.scene.background = new THREE.Color((THEMES[c3d.scenery?.theme] || THEMES.tropical).water).multiplyScalar(0.8);
      try { return engine.capturePhoto(camera); }
      finally {
        engine.scene.fog = fog; engine.scene.background = background; overlay.removeFromParent();
        overlay.traverse(o => o.geometry?.dispose()); material.dispose();
      }
    },
    // ===== Aktivitätsfotos Ende
    setCameraMode(m) { mode = m; if (rig) rig.setMode(m); },
    get cameraMode() { return rig ? rig.mode : mode; },
    get courseId() { return c3d ? c3d.id : null; },
    get engine() { return engine; },
    // Leichtgewichtiger 2D-Zustand für die Minikarte
    mapState() { return motion ? motion.mapState() : null; },
    debug() { return motion ? { ...motion.debug(), gates: course.gates } : null; },
    dispose() { gone = true; offFrame(); offQuality(); window.removeEventListener('myrun-bots-pick', onBotsPick); teardown(); },
  };
}
