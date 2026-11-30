// Einbindung der Streckenansicht: verbindet Modelle (props), Szene (scenery), Figur (avatar), Kamera (camera) und
// Bewegung (motion). createCourseView(engine, {quality}) → {setCourse(course3d), update(snapshot), setCameraMode, dispose}.
// Reine Anzeige: kein Netz, keine Befehle.
import { createProps } from './props.js';
import { buildCourse } from './scenery.js';
import { createAvatar } from './avatar.js';
import { createCameraRig } from './camera.js';
import { createMotion } from './motion.js';

export function createCourseView(engine, { quality, exag = 3, cameraMode = 'verfolger' } = {}) {
  let props = null, course = null, avatar = null, rig = null, motion = null, c3d = null, lastSnap = null, mode = cameraMode, gone = false;

  function teardown() {
    if (avatar) { avatar.group.removeFromParent(); avatar.dispose(); }
    if (course) course.dispose();
    if (props) props.dispose();
    props = course = avatar = rig = motion = null;
  }

  function setCourse(next) {
    teardown();
    c3d = next;
    if (!next) return;
    props = createProps(engine.quality || quality);
    course = buildCourse(engine, next, props, { exag });
    course.id = next.id;
    avatar = createAvatar();
    engine.scene.add(avatar.group);
    rig = createCameraRig(engine, { style: course.stadium ? 'stadium' : 'island', groundAt: course.groundAt });
    rig.setMode(mode);
    motion = createMotion({ engine, course, avatar, camera: rig });
    if (lastSnap) motion.update(lastSnap);
  }

  const offFrame = engine.onFrame((dt, t) => {
    if (!course || gone) return;
    motion.tick(dt);
    course.update(dt, t, motion.focus, engine.camera.position);
  });
  // Qualitätswechsel: Szene mit der neuen Stufe neu aufbauen (Dichte, Detailstufen, Schatten)
  const offQuality = engine.onQuality(() => { if (c3d && !gone) { const c = c3d; setCourse(c); } });

  return {
    setCourse,
    update(snapshot) { lastSnap = snapshot; if (motion) motion.update(snapshot); },
    setCameraMode(m) { mode = m; if (rig) rig.setMode(m); },
    get cameraMode() { return rig ? rig.mode : mode; },
    get courseId() { return c3d ? c3d.id : null; },
    get engine() { return engine; },
    debug() { return motion ? { ...motion.debug(), gates: course.gates } : null; },
    dispose() { gone = true; offFrame(); offQuality(); teardown(); },
  };
}
