// Geister-Tempomacher (H12): durchscheinende Läuferfigur, die den Vergleichslauf (bester/letzter Lauf oder feste Pace) abläuft,
// mit kleinem Schild „Geist · +12 m“, sowie ein eigenes Abstandsfeld oben mittig. Reine Anzeige: kein Netz, keine Befehle.
// Der Server rechnet die Geist-Distanz (snapshot.ghost, snapshot.scene3d.ghost_progress_m bzw. ghost_route_distance_m);
// hier wird nur weich zwischen den ~1-Hz-Snapshots bewegt (wie die eigene Figur in motion.js).
import { THREE } from './engine.js';
import { clamp } from './noise.js';
import { createAvatar } from './avatar.js';
import { ghostRouteSegment } from './ghost-route.js';

const STALE_S = 3.5, JUMP_M = 30, CATCHUP_MS = 25;
const SIGN_W = 2.6, SIGN_H = 0.65, SIGN_Y = 2.55;      // Schild: Breite/Höhe in m, Höhe über dem Boden

// Text für Schild und Abstandsfeld. gap_m > 0: du bist vorn (Geist hinter dir). Das Schild zeigt die Lage des Geists
// relativ zu dir: „+12 m“ = Geist vor dir, „−12 m“ = Geist hinter dir.
export function ghostTexts(g) {
  if (!g || !Number.isFinite(g.gap_m)) return null;
  const m = Math.round(Math.abs(g.gap_m)), even = m < 1;
  const sec = Number.isFinite(g.gap_s) && !even ? Math.round(Math.abs(g.gap_s)) : null;
  const youAhead = g.gap_m >= 0;
  return {
    even, youAhead,
    sign: even ? 'Geist · 0 m' : `Geist · ${youAhead ? '−' : '+'}${m} m`,
    badge: (even ? 'Geist: gleichauf' : `Geist: ${m} m ${youAhead ? 'hinter dir' : 'vor dir'}${sec != null ? ` · ${sec} s` : ''}`) + (g.finished ? ' (im Ziel)' : ''),
  };
}

// Abstandsfeld oben mittig (eigenes Element, grün = du bist vorn, orange = Geist vorn). host: .s3d-box
export function createGhostBadge(host) {
  const el = document.createElement('div');
  el.className = 's3d-ghost-badge hidden'; el.setAttribute('role', 'status'); el.setAttribute('aria-live', 'off');
  host.append(el);
  return {
    el,
    update(snapshot) {
      const t = snapshot && snapshot.state !== 'idle' ? ghostTexts(snapshot.ghost) : null;
      el.classList.toggle('hidden', !t);
      if (!t) return;
      el.textContent = t.badge;
      el.classList.toggle('ahead', t.youAhead || t.even);
      el.classList.toggle('behind', !t.youAhead && !t.even);
    },
    dispose() { el.remove(); },
  };
}

function makeSign() {
  const cv = document.createElement('canvas'); cv.width = 512; cv.height = 128;
  const c = cv.getContext('2d');
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, opacity: 0.92 });
  const sprite = new THREE.Sprite(mat);
  let shown = '';
  return {
    sprite,
    set(text) {
      if (text === shown) return;
      shown = text;
      c.clearRect(0, 0, 512, 128);
      c.fillStyle = 'rgba(20,40,70,0.78)'; c.beginPath(); c.roundRect ? c.roundRect(6, 10, 500, 108, 26) : c.rect(6, 10, 500, 108); c.fill();
      c.strokeStyle = 'rgba(160,205,255,0.9)'; c.lineWidth = 4; c.stroke();
      c.fillStyle = '#e8f3ff'; c.font = '700 58px system-ui, "DejaVu Sans", sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillText(text, 256, 66, 480);
      tex.needsUpdate = true;
    },
    dispose() { tex.dispose(); mat.dispose(); },
  };
}

// Geistfigur in der Szene. Positionen und Richtungen kommen von motion.js über das Objekt `path`
// ({ posAt(d, out), tanAt(d, out), routed, closed, length }) – so gilt dieselbe Positionsberechnung wie für die eigene Figur,
// bei Wegenetz entlang der Kantenfolge (route.js).
export function createGhost(engine, asset = null) {
  const avatar = createAvatar(asset, { ghost: true });     // gleiches Modell wie die eigene Figur (H4), sonst Ersatzfigur
  const sign = makeSign();
  avatar.group.visible = false;
  engine.scene.add(avatar.group);
  sign.sprite.position.y = SIGN_Y; sign.sprite.visible = false; avatar.group.add(sign.sprite);
  const pos = new THREE.Vector3(), dirV = new THREE.Vector3(), tmp = new THREE.Vector3();
  let p = 0, have = false, tgt = 0, tgtT = 0, prevTgt = null, prevT = 0, vProg = 0, moving = false, lastSnapT = 0, usingNet = null;
  let yaw = 0, yawInit = false, y = 0, yInit = false, active = false, text = '';
  let recordedSegments = null;
  const recordedPoint = {};
  function atRecorded(distance, path, out, tangent = false) {
    const s = ghostRouteSegment(recordedSegments, path.network?.edges, distance);
    if (!s) return false;
    const point = s.edge.model.at(s.offset, recordedPoint);
    if (tangent) out.set(point.tx, 0, -point.ty).normalize();
    else out.set(point.x, point.h, -point.y);
    return true;
  }
  const now = () => performance.now() / 1000;
  const wrap = (d, path) => (path.closed && !path.routed ? ((((d + path.length / 2) % path.length) + path.length) % path.length) - path.length / 2 : d);

  return {
    group: avatar.group,
    setAsset(asset) { avatar.setAsset(asset); },
    get active() { return active; },
    // Snapshot auswerten; path wie oben. Ohne Geist (oder ohne Kurs im Snapshot) wird die Figur ausgeblendet.
    update(snapshot, path) {
      const sc = snapshot && snapshot.scene3d, g = snapshot && snapshot.ghost;
      const useNet = !!path.routed;
      recordedSegments = useNet && Array.isArray(sc?.ghost_route_segments) ? sc.ghost_route_segments : null;
      const v = sc && g ? (useNet ? sc.ghost_route_distance_m : sc.ghost_progress_m) : null;
      if (!Number.isFinite(v) || snapshot.state === 'idle') { active = false; have = false; prevTgt = null; return; }
      const t = now();
      avatar.setSport(snapshot.sport === 'bike' ? 'bike' : 'run');      // Rad: Geist als Radfahrer
      moving = snapshot.state === 'running' && !g.finished;
      if (usingNet !== useNet) { usingNet = useNet; have = false; prevTgt = null; }
      if (!have) { p = v; have = true; prevTgt = null; yInit = false; }
      if (prevTgt != null && t - prevT > 0.25) {
        const dv = wrap(v - prevTgt, path) / (t - prevT);
        vProg = moving ? vProg + (clamp(dv, 0, 40) - vProg) * 0.6 : 0;
        prevTgt = v; prevT = t;
      } else if (prevTgt == null) { prevTgt = v; prevT = t; vProg = 0; }
      if (!moving) vProg = 0;
      tgt = v; tgtT = t; lastSnapT = t; active = true;
      const tx = ghostTexts(g); text = tx ? tx.sign : '';
    },
    tick(dt, path) {
      avatar.group.visible = active;
      if (!active) return;
      const t = now(), fresh = t - lastSnapT < STALE_S;
      const pred = moving && fresh ? tgt + vProg * Math.min(t - tgtT, 2.5) : tgt;
      const err = wrap(pred - p, path);
      let v;
      if (Math.abs(err) > JUMP_M) v = Math.sign(err) * Math.min(CATCHUP_MS, Math.abs(err) * 1.5);
      else { v = (moving && fresh ? vProg : 0) + err * 1.5; if (moving && fresh) v = Math.max(0, v); }
      p = path.routed ? Math.max(0, p + v * dt) : path.closed ? (((p + v * dt) % path.length) + path.length) % path.length : clamp(p + v * dt, 0, path.length);
      if (recordedSegments) {
        if (!atRecorded(p, path, pos)) { avatar.group.visible = false; return; }
      } else path.posAt(p, pos);
      if (!yInit) { y = pos.y; yInit = true; }
      y += (pos.y - y) * Math.min(1, dt / 0.15 || 1);
      pos.y = Math.abs(pos.y - y) > 4 ? pos.y : y;
      if (recordedSegments) {
        atRecorded(p, path, dirV, true);
        if (atRecorded(p + 5, path, tmp, true)) dirV.add(tmp).normalize();
      } else { path.tanAt(p, dirV); path.tanAt(p + 5, tmp); dirV.add(tmp).normalize(); }
      const ty = Math.atan2(dirV.x, dirV.z);
      if (!yawInit) { yaw = ty; yawInit = true; }
      let dy = ty - yaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy));
      yaw += dy * Math.min(1, dt / 0.12 || 1);
      avatar.group.position.copy(pos); avatar.group.rotation.y = yaw;
      avatar.setSpeed(vProg * 3.6, moving && fresh); avatar.update(dt);
      // Schild: Text, immer zur Kamera (Sprite), mit der Entfernung mitwachsend, damit es lesbar bleibt
      sign.set(text); sign.sprite.visible = !!text;
      const distance = engine.camera.position.distanceTo(avatar.group.position);
      const k = clamp(distance / 14, 1, 7);
      // In der Ferne bleibt die Figur erkennbar; in der Nähe ist sie unverändert.
      const figureScale = 1 + 1.5 * clamp((distance - 14) / 80, 0, 1);
      avatar.group.scale.setScalar(figureScale);
      // Das Schild ist Kind der Figur: deren Skalierung für Größe und Höhe ausgleichen.
      sign.sprite.scale.set(SIGN_W * k / figureScale, SIGN_H * k / figureScale, 1);
      const signY = Math.max(SIGN_Y + (k - 1) * 0.25, 2.1 * figureScale + SIGN_H * k / 2);
      sign.sprite.position.y = signY / figureScale;
    },
    debug() { return { active, progress: p, target: tgt, vProg, text, x: pos.x, y: pos.y, z: pos.z }; },
    dispose() { avatar.group.removeFromParent(); avatar.dispose(); sign.dispose(); },
  };
}
