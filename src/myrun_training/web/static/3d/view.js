// Einbindung der Streckenansicht: verbindet Modelle (props), Szene (scenery), Figur (avatar), Kamera (camera) und
// Bewegung (motion). createCourseView(engine, {quality}) → {setCourse(course3d), update(snapshot), setCameraMode, dispose}.
// Reine Anzeige, keine Steuerbefehle.
import { loadAssets, loadFigure } from './assets.js';
import { DEFAULT_FIGURE } from './figures.js';
import { createProps } from './props.js';
import { buildCourse } from './scenery.js';
import { createAvatar } from './avatar.js';
import { createCameraRig } from './camera.js';
import { createMotion } from './motion.js';
import { createGhost } from './ghost.js';      // H12

export function createCourseView(engine, { quality, exag = 3, cameraMode = 'verfolger' } = {}) {
  let props = null, course = null, avatar = null, ghost = null, rig = null, motion = null, c3d = null, lastSnap = null, mode = cameraMode, gone = false;

  let assets, figureId = 'classic', figureAsset = null;

  function teardown() {
    if (avatar) { avatar.group.removeFromParent(); avatar.dispose(); }
    if (ghost) ghost.dispose();
    if (course) course.dispose();
    if (props) props.dispose();
    props = course = avatar = ghost = rig = motion = null;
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
    rig = createCameraRig(engine, { style: course.stadium ? 'stadium' : 'island', groundAt: course.groundAt });
    rig.setMode(mode);
    motion = createMotion({ engine, course, avatar, camera: rig, ghost });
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
  const offQuality = engine.onQuality(() => { if (c3d && !gone) { const c = c3d; setCourse(c); } });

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
    setCameraMode(m) { mode = m; if (rig) rig.setMode(m); },
    get cameraMode() { return rig ? rig.mode : mode; },
    get courseId() { return c3d ? c3d.id : null; },
    get engine() { return engine; },
    debug() { return motion ? { ...motion.debug(), gates: course.gates } : null; },
    dispose() { gone = true; offFrame(); offQuality(); teardown(); },
  };
}
