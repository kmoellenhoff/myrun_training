// Mitläufer (Bots) in der 3D-Ansicht. Reine Anzeige: sendet nichts an das Laufband, ändert keine Einstellung am Server.
// Rechenlogik (Plan, Tempo-Modell, Zufallsweg, Namen, Leistungsschutz) steht in bots_model.js (ohne three, in Node testbar).
// Folger laufen auf demselben `path` wie die eigene Figur und der Geist (bei Wegenetz entlang derselben Kantenfolge, also mit
// denselben Abbiegungen). Streuner laufen auf einem eigenen Zufallsweg im Netz bzw. (ohne Netz) als Gegenverkehr auf der Runde.
import { THREE } from './engine.js';
import { clamp } from './noise.js';
import { createAvatar } from './avatar.js';
import { loadFigure } from './assets.js';
import {
  botPlan, botGap, botRatio, roamDistance, createRoamWalk, nearEdges, gapText, themeKeyFor, normalizeLevel, effectiveLevel, botCount, createFpsGuard,
} from './bots_model.js';

const FAR_M = 300, NEAR_CAM_M = 3.5, SIGN_MIN_M = 12, SIGN_NEAR_M = 150, JUMP_M = 8, FADE_S = 0.4;
const SIGN_W = 2.8, SIGN_H = 0.5, SIGN_Y = 2.45;

function makeSign() {
  const cv = document.createElement('canvas'); cv.width = 640; cv.height = 112;
  const c = cv.getContext('2d');
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, opacity: 0.9 });
  const sprite = new THREE.Sprite(mat);
  let shown = '';
  return {
    sprite,
    set(text) {
      if (text === shown) return;
      shown = text;
      c.clearRect(0, 0, 640, 112);
      c.fillStyle = 'rgba(22,52,40,0.8)'; c.beginPath(); c.roundRect ? c.roundRect(6, 8, 628, 96, 24) : c.rect(6, 8, 628, 96); c.fill();
      c.strokeStyle = 'rgba(150,230,180,0.9)'; c.lineWidth = 4; c.stroke();
      c.fillStyle = '#e9fff1'; c.font = '700 48px system-ui, "DejaVu Sans", sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillText(text, 320, 58, 600);
      tex.needsUpdate = true;
    },
    dispose() { tex.dispose(); mat.dispose(); },
  };
}

// opts.guard: Leistungsschutz (bots_model.createFpsGuard, von view.js gehalten, damit er einen Neuaufbau der Szene überlebt)
// opts.onReduced(): wird einmal gerufen, wenn wegen niedriger Bildrate auf „Wenige“ reduziert wurde
export function createBots(engine, { guard = createFpsGuard(), onReduced = null } = {}) {
  let bots = [], built = '', snap = null, course = null, profileLevel = 'off', eff = 'off', active = false, dead = false, loadId = '';
  const found = {}, pos = new THREE.Vector3(), dir = new THREE.Vector3(), tmp = new THREE.Vector3(), right = new THREE.Vector3();
  const now = () => performance.now() / 1000;

  function clearBots() {
    for (const b of bots) { b.avatar.group.removeFromParent(); b.avatar.dispose(); if (b.sign) b.sign.dispose(); }
    bots = []; built = '';
  }

  function ensure() {
    const want = active ? eff : 'off';
    const key = want === 'off' ? '' : `${want}|${loadId}|${course ? course.id : ''}`;
    if (key === built) return;
    clearBots();
    if (!key || !course) return;
    built = key;
    const theme = themeKeyFor(course.id, course.stadium ? 'stadium' : null);
    const plan = botPlan(want, loadId, snap && snap.user ? snap.user.avatar : null, theme);
    const net = course.network || null;
    const first = net && net.data && net.data.default_route ? net.data.default_route[0] : null;
    const near = net && first ? nearEdges(net, first, 900) : null;      // Streuner starten zuerst nahe dem Anfang (deterministisch)
    for (const p of plan) {
      const avatar = createAvatar(null, { tint: p.tint, castShadow: false });
      avatar.group.visible = false;
      engine.scene.add(avatar.group);
      const bot = { plan: p, avatar, sign: null, have: false, fade: 0, yaw: 0, y: 0, vis: false, gap: 0, edge: null,
        walk: p.kind === 'roam' && net ? createRoamWalk(net, `${loadId}:${p.id}:${course.id}`, { near }) : null, text: '' };
      if (p.kind === 'follow') {
        bot.sign = makeSign(); bot.sign.sprite.visible = false; bot.sign.sprite.position.y = SIGN_Y; avatar.group.add(bot.sign.sprite);
      }
      bots.push(bot);
      loadFigure(p.figure).then((asset) => { if (!dead && asset && bots.includes(bot)) { avatar.setAsset(asset); engine.invalidateShadows(); } }).catch(() => {});
    }
  }

  function recompute() {
    const sc = snap && snap.scene3d;
    profileLevel = normalizeLevel(snap && snap.user ? snap.user.bots : 'off');
    loadId = snap && snap.load_id != null ? String(snap.load_id) : '';
    if (snap && snap.user) guard.observe(profileLevel, loadId);
    eff = effectiveLevel(profileLevel, guard.reduced);
    active = !!(sc && snap && snap.state !== 'idle' && snap.user && eff !== 'off' && course);
  }

  const wrapLap = (s, L) => ((s % L) + L) % L;

  // Weltlage, Laufrichtung und Kante des Bots; false = kein Platz (z. B. Boot der Fähre)
  function locate(bot, path, runner, D) {
    const p = bot.plan, L = path.length;
    bot.edge = null;
    let d, reverse = false, lat = p.lateral_m;
    if (p.kind === 'roam' && bot.walk) {
      const a = bot.walk.at(roamDistance(p, D));
      if (!a) return false;
      const e = course.network.edges.get(a.edge_id), q = e.model.at(a.offset, found);
      pos.set(q.x, q.h, -q.y); dir.set(q.tx, 0, -q.ty).normalize();
      bot.edge = a.edge_id; bot.restarted = a.restarted;
      if (lat) { right.set(-dir.z, 0, dir.x); pos.addScaledVector(right, lat); }      // seitlich versetzt (nie in der eigenen Figur)
      return true;
    }
    if (p.kind === 'roam' && path.closed && !path.routed) {      // ohne Netz: Runde, die Hälfte als Gegenverkehr (rechts halten)
      reverse = p.reverse; lat = reverse ? 0.9 : p.lateral_m;
      const u = roamDistance(p, D);
      d = wrapLap(p.lap_frac * L + (reverse ? -u : u), L);
    } else {
      const gap = p.kind === 'roam' ? botGap({ ...p, start_m: (p.reverse ? -1 : 1) * (40 + p.start_m) }, D) : botGap(p, D);      // ohne Netz offen: Streuner = Folger mit Versatz
      bot.gap = p.kind === 'follow' ? gap : 0;
      d = runner.p + gap;
      d = path.routed ? Math.max(0, d) : path.closed ? wrapLap(d, L) : clamp(d, 0, L);
    }
    path.posAt(d, pos);
    path.tanAt(d, dir); path.tanAt(d + 5, tmp); dir.add(tmp).normalize();
    if (reverse) dir.negate();
    if (path.edgeAt) {
      const at = path.edgeAt(d);
      if (at) { bot.edge = at.edge_id; if (course.ferry && course.ferry.isBoat(at.edge_id)) return false; }
    }
    if (lat) { right.set(-dir.z, 0, dir.x); pos.addScaledVector(right, lat); }
    return true;
  }

  return {
    group: null,
    // Snapshot auswerten (aus motion.update, auch mit null im Leerlauf)
    update(snapshot, path, course_) {
      snap = snapshot; if (course_) course = course_;
      recompute(); ensure();
      if (!active) for (const b of bots) b.avatar.group.visible = false;
    },
    tick(dt, path, runner) {
      const t = now();
      if (active && runner && runner.active) {
        if (guard.sample(t, engine.fps, botCount(effectiveLevel(profileLevel, false)))) { recompute(); ensure(); if (onReduced) onReduced(); }
      }
      if (!active || !runner || !runner.active || !snap) { for (const b of bots) b.avatar.group.visible = false; return; }
      const D = (Number.isFinite(snap.distance_m) ? snap.distance_m : 0) + (runner.lead || 0);
      const cam = engine.camera.position;
      for (const b of bots) {
        const g = b.avatar.group;
        b.restarted = false;
        if (!locate(b, path, runner, D)) { g.visible = false; b.have = false; continue; }
        const jump = b.have && Math.hypot(pos.x - g.position.x, pos.y - g.position.y, pos.z - g.position.z) > JUMP_M;
        if (jump || b.restarted) b.fade = FADE_S;
        if (b.fade > 0) b.fade -= dt;
        const first = !b.have;
        b.have = true;
        if (first || jump) { b.y = pos.y; g.position.copy(pos); }
        b.y += (pos.y - b.y) * Math.min(1, dt / 0.15 || 1);
        pos.y = Math.abs(pos.y - b.y) > 4 ? pos.y : b.y;
        g.position.copy(pos);
        const ty = Math.atan2(dir.x, dir.z);
        if (first || jump) b.yaw = ty;
        let dy = ty - b.yaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy));
        b.yaw += dy * Math.min(1, dt / 0.12 || 1);
        g.rotation.y = b.yaw;
        const distance = cam.distanceTo(g.position);
        b.vis = b.fade <= 0 && distance < FAR_M && distance > NEAR_CAM_M;      // direkt an der Kamera ausblenden (verdeckt sonst das Bild)
        g.visible = b.vis;
        if (!b.vis) continue;
        b.avatar.setSport(snap.sport === 'bike' ? 'bike' : 'run');      // Rad: Mitfahrer als Radfahrer
        b.avatar.setSpeed(runner.speedKmh * botRatio(b.plan, D), runner.moving); b.avatar.update(dt);
        const figureScale = 1 + 1.5 * clamp((distance - 14) / 80, 0, 1);
        g.scale.setScalar(figureScale);
        if (b.sign) {
          const show = distance < SIGN_NEAR_M && distance > SIGN_MIN_M;      // nah an der Kamera kein Schild (wäre bildfüllend)
          b.sign.sprite.visible = show;
          if (show) {
            b.sign.set(`${b.plan.name} · ${gapText(b.gap)}`);
            const k = clamp(distance / 14, 1, 6);
            b.sign.sprite.scale.set(SIGN_W * k / figureScale, SIGN_H * k / figureScale, 1);
            b.sign.sprite.position.y = Math.max(SIGN_Y + (k - 1) * 0.25, 2.1 * figureScale + SIGN_H * k / 2) / figureScale;
          }
        }
      }
    },
    // Leichtgewichtige 2D-Kurspositionen für die Minikarte (ohne vollständiges Debug-Objekt)
    mapPositions() {
      if (!active) return [];
      const out = [];
      for (const b of bots) {
        if (b.have) out.push({ x: b.avatar.group.position.x, y: -b.avatar.group.position.z, kind: b.plan.kind });
      }
      return out;
    },
    debug() {
      return {
        level: profileLevel, effective: eff, reduced: guard.reduced, active, count: bots.length, built,
        bots: bots.map((b) => ({ id: b.plan.id, name: b.plan.name, kind: b.plan.kind, visible: b.avatar.group.visible, gap: Math.round(b.gap * 10) / 10,
          edge: b.edge, x: b.avatar.group.position.x, y: b.avatar.group.position.y, z: b.avatar.group.position.z })),
      };
    },
    dispose() { dead = true; clearBots(); },
  };
}
