// Seite „Strecke 3D“. Reine Anzeige: sendet nichts an das Laufband.
// Der globale STOP-Knopf der App bleibt unten sichtbar; die Szene füllt den Bereich darüber.
// Später andockende Module: H4 assets.js, H5 scenery.js, H6 motion.js, H8 quality.js.
import { h, clear, store } from '../util.js';
import { ctx } from '../ctx.js';
import { detectDevice } from '../3d/device.js';
import { createHud } from '../3d/hud.js';

const KEY_PHONE = 'myrun3d.phone_active';
const KEY_QUALITY = 'myrun3d.quality';
const QUALITY_LABEL = { niedrig: 'niedrig', mittel: 'mittel', hoch: 'hoch' };

const SUN_DIR = [-0.55, 0.16, -0.82];
const FOG_HEX = 0xffb875;

// ------------------------------------------------------------------ Hilfen für die Platzhalter-Szene
function rng(seed) {
  return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}
function hash2(i, j) { let x = (i * 374761393 + j * 668265263) | 0; x = (x ^ (x >>> 13)) * 1274126177 | 0; return ((x ^ (x >>> 16)) >>> 0) / 4294967296; }
function vnoise(x, y) {
  const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j;
  const u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy);
  const a = hash2(i, j), b = hash2(i + 1, j), c = hash2(i, j + 1), d = hash2(i + 1, j + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

function makeSky(THREE, sunDir) {
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: { sun: { value: sunDir.clone().normalize() } },
    vertexShader: 'varying vec3 vD; void main(){ vD=normalize(position); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `varying vec3 vD; uniform vec3 sun;
      void main(){ float h=vD.y;
        vec3 c0=vec3(1.0,0.722,0.459); vec3 c1=vec3(1.0,0.56,0.42); vec3 c2=vec3(0.86,0.34,0.55); vec3 c3=vec3(0.45,0.27,0.65); vec3 c4=vec3(0.20,0.17,0.50);
        vec3 col=c0;
        col=mix(col,c1,smoothstep(0.0,0.10,h)); col=mix(col,c2,smoothstep(0.08,0.28,h)); col=mix(col,c3,smoothstep(0.26,0.55,h)); col=mix(col,c4,smoothstep(0.5,1.0,h));
        float d=max(dot(normalize(vD),sun),0.);
        col+=vec3(1.0,0.55,0.25)*pow(d,5.)*0.35; col+=vec3(1.0,0.75,0.4)*pow(d,40.)*0.55;
        col=mix(col,vec3(1.0,0.97,0.86),smoothstep(0.9990,0.9994,d));
        if(h<0.) col=c0;
        gl_FragColor=vec4(col,1.); }`,
  });
  const m = new THREE.Mesh(new THREE.SphereGeometry(1, 40, 20), mat);
  m.frustumCulled = false; m.renderOrder = -10;
  return m;
}

// Meer: große Fläche, Wellen werden pro Bild verschoben (flache Schattierung, kein Normalenupdate nötig).
function makeWater(THREE) {
  const size = 3200, seg = 90;
  const g = new THREE.PlaneGeometry(size, size, seg, seg);
  g.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshPhongMaterial({ color: 0x28c4d6, flatShading: true, shininess: 70, specular: 0xffd9a8 });
  const mesh = new THREE.Mesh(g, mat);
  mesh.renderOrder = 2;
  const pos = g.attributes.position;
  const baseX = new Float32Array(pos.count), baseZ = new Float32Array(pos.count);
  for (let i = 0; i < pos.count; i++) { baseX[i] = pos.getX(i); baseZ[i] = pos.getZ(i); }
  mesh.userData.update = (t) => {
    for (let i = 0; i < pos.count; i++) {
      const x = baseX[i], z = baseZ[i];
      pos.setY(i, Math.sin(x * 0.045 + t * 0.7) * 0.22 + Math.sin(z * 0.06 - t * 0.55) * 0.2 + Math.sin((x + z) * 0.11 + t * 1.1) * 0.08);
    }
    pos.needsUpdate = true;
  };
  return mesh;
}

// Platzhalter-Eiland: flaches Gelände mit Sandstrand (Scheitel-Farben), kein Gelände-Modul (kommt mit H5).
function makeIsland(THREE) {
  const R = 62, size = 240, seg = 60;
  const g = new THREE.PlaneGeometry(size, size, seg, seg);
  g.rotateX(-Math.PI / 2);
  const p = g.attributes.position;
  const heightAt = (x, z) => {
    const r = Math.hypot(x, z) + (vnoise(x * 0.05 + 5, z * 0.05) - 0.5) * 22;
    return 3.2 * smooth(R, R - 30, r) - 1.4 * smooth(R - 25, R + 30, r) + 0.15 * vnoise(x * 0.1, z * 0.1) - 0.1;
  };
  for (let i = 0; i < p.count; i++) p.setY(i, heightAt(p.getX(i), p.getZ(i)));
  const ng = g.toNonIndexed();
  const q = ng.attributes.position, cols = [];
  const sand = new THREE.Color(0xf0c58a), wet = new THREE.Color(0xc79a6a), grass = new THREE.Color(0x5fae4c), c = new THREE.Color();
  const jr = rng(7);
  for (let i = 0; i < q.count; i += 3) {
    const y = (q.getY(i) + q.getY(i + 1) + q.getY(i + 2)) / 3;
    if (y < 0.15) c.copy(wet).lerp(sand, smooth(-0.6, 0.15, y)); else c.copy(sand).lerp(grass, smooth(0.5, 1.1, y));
    const j = 0.93 + jr() * 0.1;
    for (let k = 0; k < 3; k++) cols.push(c.r * j, c.g * j, c.b * j);
  }
  ng.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3));
  ng.computeVertexNormals();
  const mesh = new THREE.Mesh(ng, new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true }));
  mesh.receiveShadow = true;
  return { mesh, heightAt };
}

function addRocks(THREE, scene, heightAt) {
  const r = rng(11);
  for (let i = 0; i < 9; i++) {
    const a = r() * Math.PI * 2, d = 10 + r() * 40;
    const geo = new THREE.IcosahedronGeometry(1, 0);
    const m = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ color: new THREE.Color(0x8d8798).multiplyScalar(0.85 + r() * 0.3), flatShading: true }));
    const s = 1.2 + r() * 2.2;
    m.scale.set(s, s * 0.6, s);
    m.position.set(Math.cos(a) * d, heightAt(Math.cos(a) * d, Math.sin(a) * d) + s * 0.2, Math.sin(a) * d);
    m.rotation.y = r() * 6;
    m.castShadow = true; m.receiveShadow = true;
    scene.add(m);
  }
}

// Sonne mit Schatten, kräftiges Hemisphärenlicht und Zusatzlicht von hinten (Gegenlicht macht Figuren sonst dunkel).
function addLights(THREE, scene) {
  const sunDir = new THREE.Vector3(...SUN_DIR).normalize();
  const sun = new THREE.DirectionalLight(0xffb36e, 3.4);
  sun.position.copy(sunDir).multiplyScalar(140);
  const e = 140;
  Object.assign(sun.shadow.camera, { left: -e, right: e, top: e, bottom: -e, near: 10, far: 320 });
  sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.06;
  scene.add(sun, sun.target);
  scene.add(new THREE.HemisphereLight(0xffd7bd, 0x8a6f78, 1.6));
  const back = new THREE.DirectionalLight(0xffe0cc, 1.25);     // Zusatzlicht von der Sonnenseite abgewandt
  back.position.set(-sunDir.x * 60, 40, -sunDir.z * 60);
  scene.add(back, back.target);
  return { sun, sunDir };
}

function buildBaseScene(engine, THREE) {
  const { scene } = engine;
  scene.background = new THREE.Color(FOG_HEX);
  scene.fog.color.set(FOG_HEX);
  const { sun, sunDir } = addLights(THREE, scene);
  const sky = makeSky(THREE, sunDir);
  const water = makeWater(THREE);
  const island = makeIsland(THREE);
  scene.add(sky, water, island.mesh);
  addRocks(THREE, scene, island.heightAt);

  const applyQ = (q, s) => {
    sky.scale.setScalar(s.far * 0.9);
    sun.castShadow = s.shadowMap > 0;
    if (s.shadowMap > 0 && sun.shadow.mapSize.x !== s.shadowMap) {
      sun.shadow.mapSize.set(s.shadowMap, s.shadowMap);
      sun.shadow.map?.dispose(); sun.shadow.map = null;
    }
  };
  applyQ(engine.quality, engine.settings);
  engine.onQuality(applyQ);

  // Leerlauf-Ansicht: Kamera kreist langsam um das Eiland. H6 (motion.js) übernimmt die Kamera später.
  const cam = engine.camera;
  let angle = 0.6, waterT = 0, waterAcc = 0;
  engine.onFrame((dt, t) => {
    angle += dt * 0.045;
    const rad = 150;
    cam.position.set(Math.cos(angle) * rad, 30 + Math.sin(t * 0.2) * 2, Math.sin(angle) * rad);
    cam.lookAt(0, 2, 0);
    sky.position.copy(cam.position);
    waterAcc += dt; waterT = t;
    if (waterAcc > 0.05) { waterAcc = 0; water.userData.update(waterT); }   // Wellen mit ~20 Hz genügen
  });
  return { sky, water, island };
}

// ------------------------------------------------------------------ Seite
export function mount(view) {
  let engine = null, stateKey = '', destroyed = false, fitTimer = null, unsubQ = null;
  let box = null, label = null;
  let hud = null, unsubHud = null, sceneVersion = 0;
  const R = { root: h('div', { class: 's3d', role: 'region', 'aria-label': 'Strecke 3D' }) };
  view.classList.add('view3d');
  view.append(R.root);

  const message = (title, ...kids) => h('div', { class: 'card s3d-msg' }, h('h2', null, title), ...kids);

  function teardown() {
    sceneVersion += 1;
    clearInterval(fitTimer); fitTimer = null;
    if (unsubQ) { unsubQ(); unsubQ = null; }
    if (unsubHud) { unsubHud(); unsubHud = null; }
    if (hud) { hud.dispose(); hud = null; }
    if (engine) { engine.dispose(); engine = null; }       // Speicher freigeben
    box = null; label = null;
    delete window.__ready;
    clear(R.root);
  }

  function fit() {
    if (!box) return;
    const stop = document.querySelector('.stopbar');
    const top = box.getBoundingClientRect().top + window.scrollY;
    const free = window.innerHeight - top - (stop ? stop.offsetHeight : 56) - 6;
    box.style.height = `${Math.max(120, Math.floor(free))}px`;
  }

  function decide() {
    const dev = detectDevice();
    if (!dev.webgl2) return 'nowebgl';
    if (dev.kind === 'phone') {
      if (store(KEY_PHONE) !== '1') return 'activate';
      if (!dev.landscape) return 'rotate';
    }
    return 'scene';
  }

  async function showScene(dev, version) {
    const THREE_ = await import('../3d/engine.js');
    if (version !== sceneVersion) return;
    const saved = store(KEY_QUALITY);
    const quality = THREE_.QUALITIES.includes(saved) ? saved : dev.suggestedQuality;
    const canvas = h('canvas', { class: 's3d-canvas', 'aria-label': '3D-Ansicht der Laufstrecke', tabindex: '-1' });
    label = h('span', { class: 's3d-fps num', role: 'status' }, '');
    const select = h('select', { id: 's3d-quality', 'aria-label': 'Qualität' },
      THREE_.QUALITIES.map((q) => h('option', { value: q, selected: q === quality }, QUALITY_LABEL[q])));
    const tools = h('div', { class: 's3d-tools' }, label, h('label', { for: 's3d-quality' }, 'Qualität'), select,
      dev.kind === 'phone' ? h('button', { type: 'button', class: 'btn small', onclick: () => { store(KEY_PHONE, null); refresh(true); } }, '3D aus') : null);
    box = h('div', { class: 's3d-box' }, canvas, tools);
    clear(R.root);
    const styles = h('link', { rel: 'stylesheet', href: new URL('../3d/hud.css', import.meta.url) });
    R.root.append(styles, box);
    fit();
    engine = THREE_.createEngine(canvas, { quality });
    buildBaseScene(engine, THREE_.THREE);
    engine.onContextLost(() => {
      teardown();
      R.root.append(message('3D-Ansicht angehalten', h('p', null, 'Der Browser hat die Grafik freigegeben (zu wenig Speicher). Die Seite neu laden, um sie wieder zu starten.'), liveLink()));
    });
    hud = createHud(box, { showStop: false });
    const paintHud = () => hud.update({ ...ctx.snap, link_status: ctx.link });
    unsubHud = ctx.on(paintHud);
    paintHud();
    // H5: buildCourse(engine, course, assets) · H6: createMotion({engine, course, avatar})
    select.addEventListener('change', () => { store(KEY_QUALITY, select.value); engine.setQuality(select.value); paint(); });
    const paint = () => { if (label && engine) label.textContent = `${engine.fps || '–'} FPS · ${QUALITY_LABEL[engine.quality]}`; };
    fitTimer = setInterval(() => { fit(); paint(); }, 500);
    paint();
  }

  function liveLink() { return h('p', null, h('a', { class: 'btn', href: '#/live' }, 'Zur Live-Seite')); }

  async function refresh(force = false) {
    if (destroyed) return;
    const state = decide();
    if (state === stateKey && !force) return;
    stateKey = state;
    teardown();
    if (state === 'nowebgl') {
      R.root.append(message('3D-Ansicht nicht möglich', h('p', null, 'Dieser Browser bzw. dieses Gerät unterstützt WebGL 2 nicht (oder es ist abgeschaltet). Die 3D-Ansicht kann hier nicht angezeigt werden. Das Training selbst ist davon nicht betroffen.'), liveLink()));
    } else if (state === 'activate') {
      R.root.append(message('3D-Ansicht auf dem Smartphone',
        h('p', null, 'Die 3D-Ansicht belastet Prozessor, Grafik und Akku stark und läuft nur im Querformat. Besser ein Tablet oder PC verwenden.'),
        h('div', { class: 'row' },
          h('button', { type: 'button', class: 'btn primary', onclick: () => { store(KEY_PHONE, '1'); refresh(); } }, '3D-Ansicht aktivieren (hoher Akkuverbrauch)'),
          h('a', { class: 'btn', href: '#/live' }, 'Zur Live-Seite'))));
    } else if (state === 'rotate') {
      R.root.append(message('Bitte Gerät quer halten', h('p', null, 'Die 3D-Ansicht wird auf dem Smartphone nur im Querformat angezeigt.'),
        h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/live' }, 'Zur Live-Seite'),
          h('button', { type: 'button', class: 'btn small', onclick: () => { store(KEY_PHONE, null); refresh(true); } }, '3D wieder abschalten'))));
    } else {
      const version = sceneVersion;
      try {
        await showScene(detectDevice(), version);
      } catch (e) {
        if (version !== sceneVersion) return;
        console.error(e);
        teardown();
        R.root.append(message('3D-Ansicht nicht verfügbar', h('p', null, `Die Szene konnte nicht gestartet werden: ${e.message}`), liveLink()));
      }
    }
  }

  const onResize = () => { refresh(); fit(); };
  window.addEventListener('resize', onResize);
  window.addEventListener('orientationchange', onResize);
  refresh();

  return {
    destroy() {
      destroyed = true;
      window.removeEventListener('resize', onResize);
      window.removeEventListener('orientationchange', onResize);
      teardown();
      view.classList.remove('view3d');
    },
  };
}
