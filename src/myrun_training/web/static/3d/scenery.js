import { reverseEdgeModel, baseEdgeId } from './edge-id.js';
import { createLiveNetwork } from './live_network.js';
import { createGroundAnchors } from './ground_anchors.js';
import { createHeightRelaxer } from './hoehenausgleich.js';
import { liveTerrainEnabled, createLiveCorridor, applyLiveCorridor, flatReferenceModel, REACH_M, PLATEAU_CORE_M, PLATEAU_MAX_BLEND_M } from './live_terrain.js';      // C6
// Szenenaufbau aus einem course3d: Himmel, Licht, Meer, Gelände mit Weg-Band, Vegetation (instanziert), Marken, Tore,
// Wahrzeichen (Bar „Zum Laufenden Fass“ an jeder Strecke), Stadion für track_400.
// buildCourse(engine, course3d, props, opts) → { curve, heightAt, positionAt, tangentAt, groundAt, setLive, update, dispose }
// Reine Anzeige. Kurs-Koordinaten (x Ost, y Nord) werden zu Welt (x, Höhe, z = −y).
import { THREE } from './engine.js';
import { rng, clamp, smooth } from './noise.js';
import { THEMES } from './theme.js';
import {
  SEA_DEPTH, createPathModel, createIslandProvider, createStadiumProvider, createTerrain, createRibbon, applyBumps,
  createEdgeModel, createBranchIndex, createStadiumSite, applyPlateau,
} from './terrain.js';
import { createSignpost } from './signs.js';          // H11: Wegweiser
import { directions } from './route.js';
import { Water } from '../vendor/three/objects/Water.js';      // G1: Spiegelwasser (Stufe hoch)
import { createWaterNormalMap } from './watertex.js';      // G1
// ===== H17 Anfang: Piraten-Sportfest im Innenraum der 400-m-Bahn
import { buildStadiumInfield, STADIUM_TYPES, buildStadiumCrowd, buildGhostShip } from './stadium_props.js';
import { createStadiumFun, findSeaSpot } from './stadium_fun.js';
// ===== H17 Ende
// ===== H16b Anfang: Vulkaninsel (Theme „volcano“): Gelände, Lava, Rauch, Brauerei
import { createVolcanoProvider, createVolcanoFeatures } from './volcano.js';
import { createVolcanoProps } from './volcano_props.js';
import { createFerry } from './ferry.js';      // H16a
// ===== H16b Ende
// ===== Lagunen-Atoll Anfang: Theme „lagoon“ (Ring um eine Lagune, Holzstege, Delfine, Pfahlhütten, Brückenkopf)
import { createLagoonProvider, createLagoonFeatures } from './lagoon.js';
import { createLagoonProps } from './lagoon_props.js';
// ===== Lagunen-Atoll Ende
// ===== Nebelinsel Anfang: Theme „nebel“ (Nacht, Nebel, Glühwürmchen, Leuchtfeuer, Mooskapelle, Geisterschiff)
import { createNebelProvider, createNebelFeatures } from './nebel.js';
import { createNebelProps } from './nebel_props.js';
// ===== Nebelinsel Ende

const STADIUM_Y = 1.52;

function makeSky(sunDir, th) {
  // G1: Die Verlaufsfarben bleiben wie bisher in sRGB gemischt (Themenfarben), erst danach wird linearisiert; Sonnenhof und -scheibe kommen
  // als HDR-Werte in linearem Licht dazu (Bloom). Der Himmel wird in den linearen Puffer gezeichnet, Tone Mapping + sRGB folgen im OutputPass.
  const C = (hex) => new THREE.Vector3(parseInt(hex.slice(1, 3), 16) / 255, parseInt(hex.slice(3, 5), 16) / 255, parseInt(hex.slice(5, 7), 16) / 255);
  const Lg = (a, k) => new THREE.Vector3(...a).multiplyScalar(k);
  const cH = C(th.skyHorizon), cS = C(th.skySunset), cZ = C(th.skyZenith);
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: { sun: { value: sunDir.clone().normalize() }, c0: { value: cH }, c1: { value: cH.clone().lerp(cS, 0.5) }, c2: { value: cS }, c3: { value: cS.clone().lerp(cZ, 0.6) }, c4: { value: cZ },
      g1: { value: Lg(th.sunGlow || [1.0, 0.55, 0.25], 1.8) }, g2: { value: Lg(th.sunGlow2 || [1.0, 0.75, 0.4], 2.4) }, disc: { value: Lg(th.sunDisc || [1.0, 0.97, 0.86], th.look?.sunDiscBoost ?? 7) } },
    vertexShader: 'varying vec3 vD; void main(){ vD=normalize(position); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `varying vec3 vD; uniform vec3 sun; uniform vec3 c0; uniform vec3 c1; uniform vec3 c2; uniform vec3 c3; uniform vec3 c4; uniform vec3 g1; uniform vec3 g2; uniform vec3 disc;
      void main(){ float h=vD.y;
        vec3 col=c0;
        col=mix(col,c1,smoothstep(0.0,0.10,h)); col=mix(col,c2,smoothstep(0.08,0.28,h)); col=mix(col,c3,smoothstep(0.26,0.55,h)); col=mix(col,c4,smoothstep(0.5,1.0,h));
        col=pow(col,vec3(2.2));
        float d=max(dot(normalize(vD),sun),0.);
        col+=g1*pow(d,5.)*0.35; col+=g2*pow(d,40.)*0.55;
        col=mix(col,disc,smoothstep(0.9990,0.9994,d));
        if(h<0.) col=pow(c0,vec3(2.2));
        gl_FragColor=vec4(col,1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  const m = new THREE.Mesh(new THREE.SphereGeometry(1, 40, 20), mat);
  m.frustumCulled = false; m.renderOrder = -10;
  return m;
}

// Wolkenbänder (unbeleuchtet), hängen an der Kamera
function makeClouds(sunDir, rand, palette = null) {
  const g = new THREE.Group(), list = [[-55, 11, 1.4], [20, 17, 1.2], [60, 9, 1.0], [-20, 27, 1.5], [95, 20, 1.2], [-100, 14, 1.2]];
  const base = Math.atan2(-sunDir.x, -sunDir.z), pos = [], col = [];
  const lo = new THREE.Color(palette ? palette.lo : 0xb85a92), hi = new THREE.Color(palette ? palette.hi : 0xffcfa0), c = new THREE.Color();
  for (const [az, el, sc] of list) {
    const n = 4 + Math.floor(rand() * 3), a = base + az * Math.PI / 180, e = el * Math.PI / 180, R = 520;
    const cx = Math.sin(a) * Math.cos(e) * R, cy = Math.sin(e) * R, cz = -Math.cos(a) * Math.cos(e) * R;
    for (let i = 0; i < n; i++) {
      const ico = new THREE.IcosahedronGeometry(1, 1), p = ico.attributes.position;
      const m = new THREE.Matrix4().compose(
        new THREE.Vector3(cx + Math.cos(a) * (i - n / 2) * 19 * sc, cy + rand() * 3, cz + Math.sin(a) * (i - n / 2) * 19 * sc),
        new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), -a),
        new THREE.Vector3(24 * (0.5 + rand() * 0.6) * sc, 24 * (0.18 + rand() * 0.1) * sc, 7 * sc));
      for (let k = 0; k < p.count; k += 3) {
        const ny = (p.getY(k) + p.getY(k + 1) + p.getY(k + 2)) / 3;
        c.copy(lo).lerp(hi, smooth(-0.6, 0.7, ny));
        for (let q = 0; q < 3; q++) { const v = new THREE.Vector3(p.getX(k + q), p.getY(k + q), p.getZ(k + q)).applyMatrix4(m); pos.push(v.x, v.y, v.z); col.push(c.r, c.g, c.b); }
      }
      ico.dispose();
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, fog: false }));
  mesh.frustumCulled = false; g.add(mesh);
  return g;
}

// G1: Wasser in drei Ausführungen. basic = bisheriges Phong-Wasser mit Wellen (niedrig); normal = zusätzlich bewegte Normalkarte (mittel);
// reflect = three.js `Water` mit Spiegelung der Szene und Normalkarte (hoch). `th` liefert Farbe, Deckkraft, Glanz und Sonne.
let sharedNormalMap = null;
const waterNormals = () => (sharedNormalMap || (sharedNormalMap = createWaterNormalMap()));

function makeWater(waterY, th, { size = 2600, calm = false, mode = 'basic', sunDir = null, sunColor = 0xffffff } = {}) {
  const color = th.water, opacity = th.waterOpacity ?? 0.8, specular = th.waterSpecular ?? 0xffd9a8;
  const seg = Math.min(110, Math.max(64, Math.round(size / 40))), cell = size / seg;
  if (mode === 'reflect') {
    const night = th.look?.waterMode === 'night';
    const g = new THREE.PlaneGeometry(size, size).rotateX(-Math.PI / 2);
    const w = new Water(g, { textureWidth: 512, textureHeight: 512, waterNormals: waterNormals(), sunDirection: sunDir.clone(), sunColor: new THREE.Color(sunColor).multiplyScalar(night ? 0.8 : 3.0),
      waterColor: new THREE.Color(color).multiplyScalar(th.look?.waterTint ?? 0.9), distortionScale: night ? 1.4 : 2.6, alpha: opacity, fog: true });
    w.material.uniforms.size.value = th.look?.waterSize ?? 2.2;
    w.material.transparent = opacity < 1; w.material.depthWrite = opacity >= 1;
    w.renderOrder = 2; w.position.y = waterY;
    // Die Spiegelung reicht auch alle zwei Bilder (halbe Last); mit Parallelkamera (Übersichtsfoto) entfällt sie.
    const base = w.onBeforeRender; let n = 0;
    w.onBeforeRender = function (r, sc, cam, ...rest) { if (cam.isOrthographicCamera || (n++ & 1) && w.userData.mirrored) return; w.userData.mirrored = true; base.call(this, r, sc, cam, ...rest); };
    w.userData.update = (t, fx, fz) => { w.material.uniforms.time.value = t * 0.9; w.position.x = Math.round(fx / 50) * 50; w.position.z = Math.round(fz / 50) * 50; };
    return w;
  }
  const g = new THREE.PlaneGeometry(size, size, seg, seg); g.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshPhongMaterial({ color, flatShading: mode === 'basic', shininess: calm ? 12 : 70, specular: calm ? 0x1a1410 : specular, transparent: true, opacity, depthWrite: false });      // calm (Karte): kein Sonnenglanz über dem weiten Meer
  let nm = null;
  if (mode === 'normal') {
    nm = waterNormals().clone(); nm.needsUpdate = true; nm.repeat.set(size / 36, size / 36);
    mat.normalMap = nm; mat.normalScale.set(0.55, 0.55);
  }
  const mesh = new THREE.Mesh(g, mat); mesh.renderOrder = 2; mesh.position.y = waterY;
  const pos = g.attributes.position, bx = new Float32Array(pos.count), bz = new Float32Array(pos.count);
  for (let i = 0; i < pos.count; i++) { bx[i] = pos.getX(i); bz[i] = pos.getZ(i); }
  mesh.userData.update = (t, fx, fz) => {
    const ox = Math.round(fx / cell) * cell, oz = Math.round(fz / cell) * cell;
    mesh.position.x = ox; mesh.position.z = oz;
    if (nm) { nm.offset.set(t * 0.012 + ox / size * nm.repeat.x, -t * 0.008 - oz / size * nm.repeat.y); }
    for (let i = 0; i < pos.count; i++) {
      const x = bx[i] + ox, z = bz[i] + oz;
      pos.setY(i, Math.sin(x * 0.045 + t * 0.7) * 0.22 + Math.sin(z * 0.06 - t * 0.55) * 0.2 + Math.sin((x + z) * 0.11 + t * 1.1) * 0.08);
    }
    pos.needsUpdate = true;
  };
  return mesh;
}

const fmtNum = (v) => String(Math.round(v * 10) / 10).replace('.', ',');
const fmtTime = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
const fmtDist = (m) => (m >= 1000 ? `${fmtNum(m / 1000)} km` : `${Math.round(m)} m`);

export function buildCourse(engine, course, props, opts = {}) {
  const { scene } = engine, S = engine.settings, quality = engine.quality;
  const root = new THREE.Group(); scene.add(root);
  const scn = course.scenery || {}, waterY = scn.water_level_m ?? 0, rand = rng((scn.seed | 0) || 1);
  const stadium = course.kind === 'track_400' || scn.theme === 'stadium';
  const th = THEMES[stadium ? 'stadium' : (scn.theme in THEMES ? scn.theme : 'tropical')];    // Farben aus theme.js (H9)
  const volcanoData = !stadium && scn.volcano && th.terrain ? scn.volcano : null;      // H16b: Vulkaninsel
  const lagoonData = !stadium && scn.lagoon && th.terrain ? scn.lagoon : null;      // Lagunen-Atoll
  const nebelData = !stadium && scn.nebel && th.terrain ? scn.nebel : null;      // Nebelinsel
  const lights = th.lights || {};
  const model = createPathModel(course, { exag: opts.exag ?? 3, waterY, ...(opts.maxDisplayRange != null ? { maxDisplayRange: opts.maxDisplayRange } : {}) });
  if (volcanoData && scene.fog) { scene.fog.near *= 1.2; scene.fog.far *= 1.35; }      // H16b: der Vulkan soll von weitem sichtbar bleiben
  if (lagoonData && scene.fog) { scene.fog.near *= 1.3; scene.fog.far *= 1.3; }      // Lagunen-Atoll: weiter Blick über das Wasser
  if (nebelData && scene.fog) { scene.fog.near *= th.fogScale?.near ?? 0.35; scene.fog.far *= th.fogScale?.far ?? 0.5; }      // Nebelinsel: Nebel, aber der Weg bleibt lesbar
  if (stadium) { model.hs.fill(STADIUM_Y); model.meanY = model.maxY = model.minDispY = STADIUM_Y; }
  const L = course.length_m, closed = !!course.closed;
  // ---- H11 Anfang: Wegenetz (Kantenmodelle, Index der Abzweige); nur bei festen Inselstrecken mit `network`
  const stadiumData = !stadium && scn.stadium && course.network ? scn.stadium : null;      // H11c: Stadion auf Klaus Island
  const netData = !stadium && course.network && (course.network.edges || []).length ? course.network : null;
  let net = null, branchIndex = null;
  const branchModels = [];
  if (netData) {
    const defIds = new Set(netData.default_route), edges = new Map(), out = new Map(), defAt = new Map(), nodeDef = new Map();
    for (const n of netData.nodes) { out.set(n.id, []); if (n.default_edge) nodeDef.set(n.id, n.default_edge); }
    for (const e of [...netData.edges].sort((a, b) => Number(!!a.reverse_of) - Number(!!b.reverse_of))) {
      const original = e.reverse_of && edges.get(e.reverse_of);
      const m = original ? reverseEdgeModel(original.model, e.id) : createEdgeModel(e, model);
      edges.set(e.id, { id: e.id, from: e.from, to: e.to, len: e.length_m, model: m, data: e });
      out.get(e.from).push(e.id);
      if (defIds.has(e.id)) { if (!defAt.has(e.from)) defAt.set(e.from, e.id); } else if (!e.reverse_of && !e.ferry && !e.deck) branchModels.push(m);      // H16a: Stege und Überfahrt ohne Wegband (der Steg liegt als Modell im Wasser); Lagunen-Atoll: Holzstege (`deck`) ebenso
    }
    const prev = (id) => {
      const from = edges.get(id).from;
      const cands = netData.edges.filter((e) => e.to === from).map((e) => e.id);
      return cands.find((c) => defIds.has(c)) || cands[0] || null;
    };
    net = { edges, out, defaultOut: (node) => defAt.get(node) || nodeDef.get(node) || (out.get(node) || [])[0] || null, prevEdge: prev, data: netData };
    if (branchModels.length) branchIndex = createBranchIndex(branchModels, opts.fineCell ? 110 : 40);
  }
  // ---- H11 Ende
  const tA = {}, tB = {};
  const tmpC = {};

  // ---- Himmel, Licht (Sonne links vorn zur Startrichtung, Gegenlicht-Ausgleich von hinten)
  scene.background = new THREE.Color(th.fog); scene.fog.color.set(th.fog);
  const start = model.at(0, {}), headingA = Math.atan2(start.tx, -start.ty);        // Welt: (tx, −ty)
  const az = headingA - 0.2, el = stadium ? 0.2 : (th.sunEl ?? 0.17);
  const sunDir = new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).normalize();
  const sky = makeSky(sunDir, th); sky.scale.setScalar(S.far * 0.9);
  const clouds = makeClouds(sunDir, rng(9), th.clouds || null);
  const sun = new THREE.DirectionalLight(lights.sun ?? 0xffb36e, lights.sunI ?? 3.4);
  const shadowExt = S.shadowExtent;
  sun.castShadow = S.shadowMap > 0;
  if (sun.castShadow) {
    sun.shadow.mapSize.set(S.shadowMap, S.shadowMap);
    Object.assign(sun.shadow.camera, { left: -shadowExt, right: shadowExt, top: shadowExt, bottom: -shadowExt, near: 10, far: 320 });
    sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.06;
  }
  const hemi = new THREE.HemisphereLight(lights.hemiSky ?? 0xffd7bd, lights.hemiGround ?? 0x8a6f78, lights.hemiI ?? 1.6);
  const back = new THREE.DirectionalLight(lights.back ?? 0xffe0cc, lights.backI ?? 1.25);
  root.add(sky, clouds, sun, sun.target, hemi, back, back.target);
  // G1: Belichtung/Bloom je Thema und Umgebungslicht (PMREM aus dem eigenen Himmel, kein externes HDR) ab Stufe „mittel“
  engine.post?.setLook(th.look);
  let envTex = null;
  if (S.post.env && !opts.fineCell) {
    try {
      const envScene = new THREE.Scene(), pm = new THREE.PMREMGenerator(engine.renderer);
      envScene.add(new THREE.Mesh(new THREE.SphereGeometry(1, 24, 12), sky.material));
      envTex = pm.fromScene(envScene, 0.02, 0.1, 10).texture; pm.dispose();
      scene.environment = envTex; scene.environmentIntensity = th.look?.envIntensity ?? 0.5;
    } catch (e) { console.warn('Umgebungslicht nicht verfügbar', e); }
  }
  // Spiegelwasser (hoch) nur, wo es zur Stimmung passt (look.reflect: Vulkan, Nebel); Inselkarte: keine Spiegelung (große Fläche)
  const waterMode = S.post.water === 'reflect' && (opts.fineCell || !th.look?.reflect) ? 'normal' : S.post.water;
  const water = makeWater(waterY, th, { size: opts.waterSize || 2600, calm: !!opts.fineCell, mode: waterMode, sunDir, sunColor: lights.sun ?? 0xffb36e });      // opts.waterSize: Inselkarte (Wasser über alle Kacheln)
  const deep = new THREE.Mesh(new THREE.PlaneGeometry(7000, 7000).rotateX(-Math.PI / 2), new THREE.MeshLambertMaterial({ color: th.deepWater ?? 0x16709f }));
  deep.position.y = waterY - SEA_DEPTH - 0.06;
  root.add(water, deep);

  // ---- Gelände-Anbieter und Grenzen
  const bumps = [];
  for (const ob of scn.objects || []) if (ob.type === 'lighthouse') bumps.push({ x: ob.x, z: -ob.y, top: waterY + 6.5, sig: 14 });
  let provider, bounds, plateau = null, plateauLevel = 0, liveTerrain = null;
  // C6: bei „Weg folgt Band“ übernimmt der Korridor (live_terrain.js) das Anschmiegen an alle Wege; die Anbieter bekommen dann keinen Abzweig-Index
  const followTerrain = liveTerrainEnabled(model, { hasNetwork: !!net, mapView: opts.fineCell });
  const providerBranches = followTerrain ? null : branchIndex;
  const groundModel = followTerrain ? flatReferenceModel(model) : model;      // Höhenausgleich: Anbieter sieht die Grundhöhe, der Korridor hebt an
  const bb = model.bbox, pad = 230;
  if (stadium) {
    bumps.push({ x: -150, z: -205, top: waterY + 6.5, sig: 16 });
    provider = applyBumps(createStadiumProvider(waterY), bumps);
    bounds = { x0: -300, x1: 300, z0: -300, z1: 300 };
  } else {
    provider = volcanoData ? createVolcanoProvider(groundModel, course, providerBranches, th)          // H16b
      : lagoonData ? createLagoonProvider(groundModel, course, providerBranches, th)          // Lagunen-Atoll
      : nebelData ? createNebelProvider(groundModel, course, providerBranches, th)          // Nebelinsel
      : createIslandProvider(groundModel, course, providerBranches, opts.fineCell ? Math.max(1, (model.maxY - waterY) / 90) : 1);      // Karte: Fels erst ab dem Vielfachen der Höhengrenzen
    if (stadiumData && net && net.edges.has(stadiumData.loop_edge)) {          // H11c: Fläche für das Stadion einebnen
      plateauLevel = net.edges.get(stadiumData.loop_edge).model.hs[0];
      plateau = createStadiumSite(stadiumData);
      const pathSample = {}, pathResult = { d: 0, h: 0 };
      const plateauPath = (x, z) => {
        const a = model.nearest(x, -z, pathSample), b = branchIndex?.nearestSegment(x, -z);
        if (b && (!a || b.d < a.d)) { pathResult.d = b.d; pathResult.h = b.h; return pathResult; }
        if (!a) return null;
        pathResult.d = a.d; pathResult.h = a.ph; return pathResult;
      };
      applyPlateau(provider, plateau, () => plateauLevel, model.follow ? plateauPath : null, { adaptive: model.follow });      // C6: bei „Weg folgt Band“ flache Flanke
    }
    provider = applyBumps(provider, bumps);
    // C6: bei „Weg folgt Band“ folgt das Gelände den live angehobenen Wegen (Korridor); in der Kulisse (kein follow) bleibt alles wie es war
    if (followTerrain) {
      liveTerrain = createLiveCorridor(branchModels.filter((m) => !(stadiumData && m.id === stadiumData.loop_edge)), { waterY, main: model });
      provider = applyLiveCorridor(provider, liveTerrain);
    }
    let x0 = bb.x0, x1 = bb.x1, y0 = bb.y0, y1 = bb.y1;
    for (const [x, y] of scn.land || []) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    bounds = { x0: x0 - pad, x1: x1 + pad, z0: -(y1 + pad), z1: -(y0 - pad) };
  }
  const gOut = {};
  const groundWorld = (x, z) => { provider.eval(x, z, gOut); return gOut.h; };
  const ground = (cx, cy) => groundWorld(cx, -cy);
  const anchors = model.follow && !opts.fineCell ? createGroundAnchors({ invalidateShadows: () => engine.invalidateShadows(), reach: liveTerrain ? REACH_M + 10 : 50 }) : null;

  const terrain = createTerrain(provider, bounds, { quality, parent: root, fineCell: opts.fineCell || 0 });
  const ribbon = stadium ? null : createRibbon(model, root, { colA: th.walkway, colB: th.walkwayEdge });
  // H11: Abzweige als etwas schmalere Wege (die Standardroute liegt im Haupt-Band)
  // (die Rundkante des Stadions bekommt kein Band: dort liegt die Kunststoffbahn des Stadions)
  const ribbonModels = branchModels.filter((m) => !(stadiumData && m.id === stadiumData.loop_edge));
  const branchRibbons = ribbonModels.map((m) => createRibbon(m, root, { width: 2.5, colA: th.walkway, colB: th.walkwayEdge, lift: 0.05 }));
  const ribbonOf = new Map(ribbonModels.map((m, i) => [m, branchRibbons[i]]));

  // ---- Platzierungshilfen
  const lateral = (dist, lat) => {                    // lat > 0: landeinwärts
    const p = model.at(dist, tA);
    return [p.x - p.ty * model.landSign * lat, p.y + p.tx * model.landSign * lat];
  };
  const place = (obj, cx, cy, { dy = 0, yaw = null, h = null } = {}) => {
    obj.position.set(cx, (h ?? ground(cx, cy)) + dy, -cy);
    if (yaw != null) obj.rotation.y = yaw;
    root.add(obj);
    if (h == null) anchorObject(obj, () => ground(cx, cy) + dy);
    return obj;
  };
  // Initiale Offsets bleiben erhalten; nur tatsächlich betroffene Anker werden neu abgetastet.
  const anchorObject = (obj, height) => {
    if (!anchors) return;
    anchors.add({ x: obj.position.x, z: obj.position.z, apply: () => {
      const y = height(); if (Math.abs(obj.position.y - y) < 1e-5) return false;
      obj.position.y = y; return true;
    } });
  };
  const anchorInstances = (group) => {
    if (!anchors) return;
    group.traverse((im) => {
      if (!im.isInstancedMesh) return;
      const matrix = new THREE.Matrix4();
      const flush = () => { im.instanceMatrix.needsUpdate = true; im.computeBoundingSphere(); if (im.boundingBox) im.computeBoundingBox(); };
      for (let i = 0; i < im.count; i++) {
        im.getMatrixAt(i, matrix); const x = matrix.elements[12], z = matrix.elements[14];
        const offset = matrix.elements[13] - groundWorld(x, z);
        anchors.add({ x, z, flush, apply: () => {
          im.getMatrixAt(i, matrix); const y = groundWorld(x, z) + offset;
          if (Math.abs(matrix.elements[13] - y) < 1e-5) return false;
          matrix.elements[13] = y; im.setMatrixAt(i, matrix); return true;
        } });
      }
    });
  };
  const yawFacing = (dx, dz) => Math.atan2(dx, dz);   // lokale +z-Achse zeigt in Richtung (dx, dz)
  const nearestPath = (cx, cy) => { const n = model.nearest(cx, cy, tmpC); return n ? { x: model.xs[n.i] + (model.xs[(n.i + 1) % model.count] - model.xs[n.i]) * n.t, y: model.ys[n.i] + (model.ys[(n.i + 1) % model.count] - model.ys[n.i]) * n.t, ph: n.ph, d: n.d } : null; };
  const onPath = (cx, cy, minD) => {
    const n = model.nearest(cx, cy, tmpC);
    if (n && n.d < minD) return true;
    const b = branchIndex && branchIndex.nearest(cx, cy);       // H11: auch nicht auf den Abzweigen
    return !!b && b.d < minD - 0.4;
  };

  // ---- Objekte
  let objects = (scn.objects || []).slice();
  const has = (t) => objects.some((o) => o.type === t);
  if (!stadium && !volcanoData && !nebelData) {          // H16b: die Vulkaninsel bringt ihre Kulisse selbst (kahle Bäume, Aschesträucher, Basalt); Nebelinsel: Nadelbäume, Birken, Farne
    if (!has('palm')) {
      const nP = Math.round(clamp(L / 25, 40, 400)), nR = Math.round(clamp(L / 90, 12, 90));
      for (let i = 0; i < nP; i++) {
        const lat = rand() < 0.2 ? -(4 + rand() * 3.5) : 4.5 + Math.pow(rand(), 1.5) * 45, [x, y] = lateral(rand() * L, lat);
        objects.push({ type: 'palm', x, y, rot: rand() * 6.28, scale: 0.85 + rand() * 0.4 });
      }
      for (let i = 0; i < nR; i++) {
        const lat = rand() < 0.5 ? -(3.2 + rand() * 14) : 4 + rand() * 30, [x, y] = lateral(rand() * L, lat);
        objects.push({ type: 'rock', x, y, rot: rand() * 6.28, scale: 0.5 + Math.pow(rand(), 2) * 2.4 });
      }
    }
    // zusätzliche Palmen nahe am Weg (Kulisse), auch wenn der Kurs eigene Objekte liefert
    const nX = Math.round(clamp(L / 30, 20, 260));
    for (let i = 0; i < nX; i++) {
      const lat = rand() < 0.25 ? -(4 + rand() * 3.5) : 5 + Math.pow(rand(), 1.6) * 38, [x, y] = lateral(rand() * L, lat);
      objects.push({ type: 'palm', x, y, rot: rand() * 6.28, scale: 0.85 + rand() * 0.4 });
    }
    // Büsche immer aus dem Seed (landeinwärts, nicht am Start)
    const nB = Math.round(clamp(L / 60, 30, 150));
    for (let i = 0; i < nB; i++) { const d = rand() * L, [x, y] = lateral(d, 4 + rand() * 28); if (d > 25 || !closed) objects.push({ type: 'bush', x, y, rot: rand() * 6.28, scale: 0.8 + rand() * 1.1 }); }
  } else if (stadium) {
    // Stadioninsel: Palmen, Büsche und Felsen im Gelände um die Bahn
    const dsq = (x, z) => Math.hypot(Math.max(Math.abs(x) - 42.2, 0), z);
    for (let tries = 0, n = 0; n < 120 && tries < 3000; tries++) {
      const th = rand() * 6.283, rr = 20 + rand() * 175, x = Math.cos(th) * rr * 1.1, z = Math.sin(th) * rr, d = dsq(x, z);
      if (d < 70 || d > 150 || groundWorld(x, z) < waterY + 0.9 || Math.hypot(x, z) > 160) continue;
      objects.push({ type: 'palm', x, y: -z, rot: rand() * 6, scale: 0.85 + rand() * 0.55 }); n++;
    }
    for (let i = 0; i < 70; i++) { const th = rand() * 6.283, rr = 70 + rand() * 130, x = Math.cos(th) * rr, z = Math.sin(th) * rr; if (dsq(x, z) < 66 || groundWorld(x, z) < waterY + 1) continue; objects.push({ type: 'bush', x, y: -z, rot: rand() * 6, scale: 0.9 + rand() }); }
    for (let i = 0; i < 40; i++) { const th = rand() * 6.283, rr = 120 + rand() * 90, x = Math.cos(th) * rr, z = Math.sin(th) * rr; if (groundWorld(x, z) < waterY - 0.2 || dsq(x, z) < 66) continue; objects.push({ type: 'rock', x, y: -z, rot: rand() * 6, scale: 0.8 + rand() * 2.2 }); }
    objects.push({ type: 'lighthouse', x: -150, y: 205, rot: 0, scale: 1.4 });
  }

  // ===== H17 Anfang: Innenraum-Kulisse (Koordinaten lokal zum Bahnmittelpunkt) und ihre Reaktionen auf den Lauf
  let infield = null, infieldFun = null;
  const infieldFocus = new THREE.Vector3();
  if (stadium) {
    const mine = new Set(STADIUM_TYPES), items = objects.filter((o) => mine.has(o.type));
    objects = objects.filter((o) => !mine.has(o.type));
    if (items.length) {
      infield = buildStadiumInfield(props, { objects: items, quality: engine.quality });
      infield.group.position.y = STADIUM_Y - 0.04;       // Rasenhöhe; die Gruppe lässt sich versetzen/drehen
      root.add(infield.group);
      infieldFun = createStadiumFun(infield.parts, { quality: engine.quality, courseId: course.id });
    }
  }
  // ===== H17 Ende

  // ===== H17c Anfang: Publikum, Papagei und Geisterschiff (hängen an der Stadiongruppe bzw. am Meer; Reaktionen über `infieldFun`)
  const h17cDispose = [];
  // stg: Stadiongruppe aus props.make('stadium'), parent: Gruppe im Koordinatensystem der Bahn (Welt bzw. gedrehte Inselgruppe),
  // level: Höhe des Bodens, ground(lx, lz): Gelände in Koordinaten von `parent` → Weltgelände, seaFrom: ab hier (m) nach Meer suchen
  function addStadiumH17c(stg, parent, level, ground, seaFrom) {
    const stand = stg.getObjectByName('grandstand');
    const crowd = buildStadiumCrowd({ placements: (stand && stand.userData.placements) || [], y: level, quality: engine.quality });
    parent.add(crowd.group); h17cDispose.push(crowd.dispose);
    const parts = { ...crowd.parts };
    if (engine.quality !== 'niedrig') {
      const spot = findSeaSpot(ground, waterY, { dir: [0.12, 1], from: seaFrom, to: seaFrom + 500, extra: stadium ? 40 : 70 });
      if (spot) {
        const ship = buildGhostShip();
        ship.parts.ghost.place(spot.x, waterY, spot.z);
        if (model.follow && parent !== root) {
          // Eigener Träger bewahrt das lokale Koordinatensystem für die Schiffsanimation,
          // bleibt aber unabhängig von der später angehobenen Stadiongruppe.
          const seaFrame = new THREE.Group();
          parent.add(seaFrame); seaFrame.add(ship.group); root.attach(seaFrame);
        } else parent.add(ship.group);
        h17cDispose.push(ship.dispose);
        parts.ghost = ship.parts.ghost;
      }
    }
    if (infieldFun) infieldFun.addParts(parts);
  }
  // ===== H17c Ende

  // ===== H11c Anfang: Stadion auf der Insel (Bahn, Tribünen, Bar und Innenraum aus H17 an Lage und Drehung der Fläche)
  let stadiumSite = null;
  if (plateau) {
    const sg = new THREE.Group();
    sg.position.set(plateau.cx, 0, plateau.cz); sg.rotation.y = plateau.rot;      // Gruppendrehung = Drehung der Bahn (Kurskoordinaten, gegen den Uhrzeigersinn)
    root.add(sg);
    const stadiumGroup = props.make('stadium', { y: plateauLevel, theme: THEMES.stadium, gate: true });
    sg.add(stadiumGroup);
    const bar = props.make('bar'); bar.position.set(46.5, plateauLevel - 0.05, 53.4); bar.rotation.y = Math.PI; sg.add(bar);
    const items = (stadiumData.objects || []).filter((o) => STADIUM_TYPES.includes(o.type));
    if (items.length) {
      infield = buildStadiumInfield(props, { objects: items, quality: engine.quality });
      infield.group.position.y = plateauLevel - 0.04;         // Rasenhöhe
      sg.add(infield.group);
      // Runde und Weg in der Runde: die Rundenzählung folgt der Distanz auf der Stadionrunde (Kante `loop_edge`), nicht dem Gesamtweg
      const lap = { lastDist: null, direction: null, distance: 0, completed: 0 };
      const lapDistance = (snap) => {
        const sc = snap && snap.scene3d;
        if (!sc || baseEdgeId(sc.edge_id) !== stadiumData.loop_edge || !Number.isFinite(sc.route_distance_m) || !Number.isFinite(sc.edge_offset_m)) {
          lap.lastDist = null; lap.direction = null; lap.distance = 0;
          return null;
        }
        if (lap.direction !== sc.edge_id || lap.lastDist == null || sc.route_distance_m < lap.lastDist) {
          lap.distance = lap.direction == null ? sc.edge_offset_m : 0;
        } else {
          lap.distance += sc.route_distance_m - lap.lastDist;
          while (lap.distance >= stadiumData.lap_m) { lap.distance -= stadiumData.lap_m; lap.completed++; }
        }
        lap.direction = sc.edge_id; lap.lastDist = sc.route_distance_m;
        return lap.completed * stadiumData.lap_m + lap.distance;
      };
      infieldFun = createStadiumFun(infield.parts, { quality: engine.quality, lapLength: stadiumData.lap_m, lapDistance });
    }
    // ===== H17c Anfang
    addStadiumH17c(stadiumGroup, sg, plateauLevel, (lx, lz) => { const c = Math.cos(plateau.rot), n = Math.sin(plateau.rot); return groundWorld(plateau.cx + lx * c + lz * n, plateau.cz - lx * n + lz * c); }, 330);
    // ===== H17c Ende
    stadiumSite = { group: sg, level: plateauLevel, plateau };
  }
  // ===== H11c Ende

  // instanziert: Palmen, Felsen, Büsche (nicht auf dem Weg, nicht unter Wasser)
  const inst = { palm: [], rock: [], bush: [] };
  for (const ob of objects) {
    if (!inst[ob.type]) continue;
    const x = ob.x, z = -ob.y;
    if (!stadium && onPath(ob.x, ob.y, ob.type === 'rock' ? 2.6 : 3.4)) continue;
    if (plateau && plateau.dist(x, z) < plateau.core + 4) continue;           // H11c: nichts auf dem Stadiongelände
    const g = groundWorld(x, z);
    if (g < waterY + (ob.type === 'rock' ? -0.3 : 0.6)) continue;
    const s = ob.scale || 1, r = rand;
    if (ob.type === 'palm') inst.palm.push({ x, z, y: g - 0.15, rot: ob.rot || 0, scale: s, shade: 0.9 + r() * 0.2 });
    else if (ob.type === 'rock') inst.rock.push({ x, z, y: g + 0.05, rot: ob.rot || 0, scale: s, sx: 0.9 + r() * 0.5, sy: 0.6 + r() * 0.4, sz: 0.9 + r() * 0.5, shade: volcanoData ? 0.42 + r() * 0.22 : 0.85 + r() * 0.3 });
    else inst.bush.push({ x, z, y: g, rot: ob.rot || 0, scale: s, shade: 0.9 + r() * 0.2 });
  }
  const vegetationRand = rng(12);
  for (const [type, transforms] of Object.entries(inst)) {
    const instances = type === 'rock' ? transforms : transforms.filter(() => vegetationRand() < S.vegetationDensity);
    if (instances.length) { const group = props.instanced(type, instances); root.add(group); anchorInstances(group); }
  }

  // ===== H16b Anfang: Vulkaninsel – eigene Modelle, kahle Bäume/Aschesträucher/Basalt, Lava, Rauch, Glutlicht
  // ===== H16a Anfang: Speedboot der Fähre (nur Inselkurse mit Fähr-Anzeigekanten, siehe courses/archipelago.py)
  const ferryList = !stadium && net ? (scn.ferries && scn.ferries.length ? scn.ferries : scn.ferry ? [scn.ferry] : []).filter((f) => f.edges && net.edges.has(f.edges.out)) : [];
  const ferryFxs = ferryList.map((f) => createFerry({ root, net, ferry: f, waterY, quality, ground: groundWorld }));
  // Mehrere Verbindungen je Insel (Klaus Island: Fähre und Atollbrücke): eine Hülle mit der Schnittstelle von createFerry
  const ferryFx = ferryFxs.length === 0 ? null : ferryFxs.length === 1 ? ferryFxs[0] : {
    isBoat: (id) => ferryFxs.some((f) => f.isBoat(id)), follow: (p, d, id) => ferryFxs.forEach((f) => f.follow(p, d, id)),
    update: (dt, t) => ferryFxs.forEach((f) => f.update(dt, t)), dispose: () => ferryFxs.forEach((f) => f.dispose()),
    debug: () => ferryFxs.map((f) => f.debug()), get sailing() { return ferryFxs.some((f) => f.sailing); }, fxs: ferryFxs,
  };
  // ===== H16a Ende
  let vprops = null, volcanoFx = null;
  if (volcanoData) {
    vprops = createVolcanoProps(engine.quality);
    const vegetation = vprops.vegetation(objects, groundWorld, S.vegetationDensity); root.add(vegetation); anchorInstances(vegetation);
    volcanoFx = createVolcanoFeatures({ root, course, ground: groundWorld, model, quality: engine.quality, th });
  }
  // ===== H16b Ende
  // ===== Lagunen-Atoll Anfang: Stege und Delfine; Modelle (Pfahlhütte, Brückenkopf auch auf Klaus Island)
  const lprops = lagoonData || objects.some((o) => o.type === 'bridge_head') ? createLagoonProps(engine.quality) : null;
  const lagoonFx = lagoonData ? createLagoonFeatures({ root, course, ground: groundWorld, net, quality: engine.quality, waterY }) : null;
  // ===== Lagunen-Atoll Ende
  // ===== Nebelinsel Anfang: Wald, Wegleuchten, Glühwürmchen, Leuchtfeuer und Geisterschiff; Modelle Kapelle und Leuchtfeuer
  const nprops = nebelData ? createNebelProps(engine.quality) : null;
  let nebelFx = null;
  if (nebelData) {
    const vegetation = nprops.vegetation(objects, groundWorld, S.vegetationDensity, waterY); root.add(vegetation); anchorInstances(vegetation);
    nebelFx = createNebelFeatures({ root, course, ground: groundWorld, net, model, quality: engine.quality, waterY, th, nprops, far: S.far, anchors });
  }
  // ===== Nebelinsel Ende

  // Aufbauten an bestehenden Überfahrten bleiben mit deren festem Deck verbunden.
  const atFerry = (ob, style) => ferryList.some((f) => (!style || f.style === style) && Math.hypot(ob.x - f.x, ob.y - f.y) < 80);

  // benannte Objekte
  const barYaw = (cx, cy) => { const n = nearestPath(cx, cy); return n ? yawFacing(n.x - cx, -(n.y - cy)) : 0; };
  for (const ob of objects) {
    const type = ob.type;
    if (type === 'palm' || type === 'rock' || type === 'bush') continue;
    const s = ob.scale || 1;
    if (type === 'lighthouse') place(props.make('lighthouse', { scale: s }), ob.x, ob.y, { dy: 0 });
    else if (type === 'bar') place(props.make('bar', { scale: s }), ob.x, ob.y, { dy: -0.15, yaw: barYaw(ob.x, ob.y) });
    else if (type === 'monkey_statue_5') place(props.make('monkey_statue_5', { scale: s }), ob.x, ob.y, { dy: -0.2, yaw: ob.rot || 0 });
    else if (type === 'duck') place(props.make('duck', { scale: s }), ob.x, ob.y, { dy: 0.0, yaw: ob.rot || 0 });
    else if (type === 'chest') place(props.make('chest', { label: ob.label || '' }), ob.x, ob.y, { dy: 0.0, yaw: barYaw(ob.x, ob.y) + 1.2 });
    else if (volcanoData && (type === 'brewery' || type === 'ferry_dock')) {      // H16b
      if (type === 'brewery') place(vprops.make('brewery', { scale: s }), ob.x, ob.y, { dy: -0.05, yaw: ob.rot || 0 });
      else {
        const n = nearestPath(ob.x, ob.y);
        if (n) {
          const i = tmpC.i, sx = model.ty[i] * model.landSign, sy = -model.tx[i] * model.landSign;      // seewärts wie beim Steg
          const dock = place(vprops.make('ferry_dock'), ob.x, ob.y, { h: n.ph - 0.25, yaw: Math.atan2(-sx, sy) });
          if (!atFerry(ob, 'speedboat')) anchorObject(dock, () => nearestPath(ob.x, ob.y).ph - 0.25);
        }
      }
    }
    else if (type === 'stilt_hut' && lprops) {      // Lagunen-Atoll: Pfahlhütte auf der Sandbank oder auf Pfählen im Wasser
      const g = groundWorld(ob.x, -ob.y), dry = g > waterY + 0.9, floor = dry ? g + 0.8 : waterY + 2.0;
      const hut = place(lprops.make('stilt_hut', { pile: Math.max(1.2, floor - g + 0.5), scale: s, variant: Math.abs(Math.round(ob.x + ob.y)) % 3 }), ob.x, ob.y, { h: floor, yaw: (ob.rot || 0) + Math.PI / 2 });
      if (dry) anchorObject(hut, () => groundWorld(ob.x, -ob.y) + 0.8);
    }
    else if (type === 'bridge_head' && lprops) {      // Lagunen-Atoll und Klaus Island: Torbogen am Anfang der Brücke
      const n = nearestPath(ob.x, ob.y);
      if (n) {
        const i = tmpC.i, sx = model.ty[i] * model.landSign, sy = -model.tx[i] * model.landSign;      // seewärts wie beim Steg
        const lines = scn.lagoon ? ['Brücke nach', 'Klaus Island'] : ['Brücke zum', 'Lagunen-Atoll'];
        const head = place(lprops.make('bridge_head', { lines }), ob.x, ob.y, { h: n.ph - 0.1, yaw: Math.atan2(-sx, sy) });
        if (!atFerry(ob, 'bridge')) anchorObject(head, () => nearestPath(ob.x, ob.y).ph - 0.1);
      }
    }
    else if (nebelData && (type === 'chapel' || type === 'beacon')) {      // Nebelinsel: Mooskapelle und Leuchtfeuer (Ruinen) stehen auf der höchsten Stelle ihrer Grundfläche
      const c = Math.cos(ob.rot || 0), sn = Math.sin(ob.rot || 0), r = type === 'chapel' ? [4, 6] : [3.5, 3.5];
      let top = -1e9;
      for (const [u, v] of [[0, 0], [r[0], r[1]], [-r[0], r[1]], [r[0], -r[1]], [-r[0], -r[1]]]) top = Math.max(top, groundWorld(ob.x + u * c + v * sn, -ob.y - u * sn + v * c));
      const obj = place(nprops.make(type, { scale: s }), ob.x, ob.y, { h: top - 0.3, yaw: ob.rot || 0 });
      anchorObject(obj, () => {
        let h = -Infinity;
        for (const [u, v] of [[0, 0], [r[0], r[1]], [-r[0], r[1]], [r[0], -r[1]], [-r[0], -r[1]]]) h = Math.max(h, groundWorld(ob.x + u * c + v * sn, -ob.y - u * sn + v * c));
        return h - 0.3;
      });
      if (type === 'beacon' && nebelFx) nebelFx.addBeacon(obj);
    }
    else if (type === 'wreck') {
      const wreck = place(props.make('wreck', { scale: s }), ob.x, ob.y, { h: Math.max(groundWorld(ob.x, -ob.y), waterY - 1.0), dy: 0.55, yaw: ob.rot || 0 });
      anchorObject(wreck, () => Math.max(groundWorld(ob.x, -ob.y), waterY - 1.0) + 0.55);
    }
    else if (type === 'pier') {
      const n = nearestPath(ob.x, ob.y);
      if (n) {
        const i = tmpC.i, sx = model.ty[i] * model.landSign, sy = -model.tx[i] * model.landSign;      // seewärts (Kurs-Koordinaten)
        const o = props.make('pier', { length: 34, width: 2.4 });
        o.rotation.y = Math.atan2(-sx, sy);                    // lokale −z-Achse = Welt (sx, −sy)
        o.position.set(n.x + sx * 2, n.ph - 0.25, -(n.y + sy * 2));
        root.add(o);
        if (!atFerry(ob)) anchorObject(o, () => nearestPath(ob.x, ob.y).ph - 0.25);
      }
    }
  }

  // ---- H11: Wegweiser an den Knoten des Netzes (Ortsname, Richtung, Ziel, Länge), links der Laufrichtung (landeinwärts)
  if (net) {
    const order = { links: 0, geradeaus: 1, rechts: 2 };
    const nodesById = new Map(net.data.nodes.map(node => [node.id, node]));
    for (const node of net.data.nodes) {
      const outIds = net.out.get(node.id) || [];
      if (!outIds.length || /^n_anleger/.test(node.id) && net.data.edges.some((e) => e.display_only)) continue;      // H16a: am Anleger kein Wegweiser
      const incoming = [...net.edges.values()].filter((e) => e.to === node.id && !e.data.display_only);
      for (const inc of incoming) {
        const reverse = inc.data.reverse_of || inc.id + '~r';
        const outEdges = outIds.filter(id => id !== reverse).map(id => net.edges.get(id).data).filter(e => !e.display_only && !(e.reverse_of && e.ferry));
        if (!outEdges.length) continue;
        const dirs = directions(inc.data, outEdges);
        const rows = outEdges.map((e) => ({ direction: dirs.get(e.id), name: e.reverse_of ? (e.from === e.to ? e.name + ' (Gegenrichtung)' : 'Richtung ' + (nodesById.get(e.to)?.name || e.name)) : e.name, length_m: e.length_m })).sort((a, b) => order[a.direction] - order[b.direction]);
        const sign = createSignpost({ title: node.name, rows, th });
        const m = inc.model, last = m.count - 1;
        const tx = m.tx[last], ty = m.ty[last], side = model.landSign * 4.6;
        const cx = node.x - ty * side - tx * 2, cy = node.y + tx * side - ty * 2;
        place(sign, cx, cy, { dy: -0.1, yaw: Math.atan2(-tx, ty) });
      }
    }
  }

  // Boote im Meer als Kulisse
  if (!stadium) {
    for (let k = 0, n = 0; k < 40 && n < 3; k++) {
      const [x, y] = lateral(rand() * L, -(90 + rand() * 170));
      if (groundWorld(x, -y) > waterY - 3) continue;
      const b = props.make('boat', { scale: 1.3 + rand() * 0.9 }); b.rotation.y = rand() * 6; place(b, x, y, { h: waterY + 0.1 }); n++;
    }
  } else {
    for (const [x, z, sc, r] of [[130, -250, 1.8, 0.7], [-40, -330, 2.4, -0.5]]) { const b = props.make('boat', { scale: sc }); b.rotation.y = r; b.position.set(x, waterY + 0.1, z); root.add(b); }
  }

  // km-Truhen aus den Marken (nur wenn der Kurs keine eigenen Truhen liefert); Ziel-Tor
  const chestObjs = objects.some((o) => o.type === 'chest');
  for (const m of course.markers || []) {
    if (m.type === 'km' && !chestObjs && !stadium) {
      const [x, y] = lateral(m.dist_m, 4.6), p = model.at(m.dist_m, tB);
      place(props.make('chest', { label: m.label || '' }), x, y, { yaw: Math.atan2(-p.tx, p.ty) + 1.2 });
    }
  }
  const gates = [];
  const gatePlace = (dist, lines, width = 14) => {
    const p = model.at(dist, tB), g = props.make('gate', { lines, width, scale: 1.8 });
    gates.push({ dist, lines, x: p.x, y: p.y, h: p.h });
    g.position.set(p.x, p.h - 0.1, -p.y);
    g.rotation.y = Math.atan2(-p.tx, p.ty);                 // Brettfront zur Figur (entgegen der Laufrichtung)
    root.add(g);
    anchorObject(g, () => model.at(dist, {}).h - 0.1);
  };
  const kind = course.kind;
  if (!stadium && !closed) {
    const fin = (course.markers || []).find((m) => m.type === 'finish');
    if (fin) gatePlace(fin.dist_m, ['Ziel'], 12);
  }
  // Intervall-Tore für Workout-Strecken (Anfang jedes Schritts)
  if ((kind === 'workout_generated' || kind === 'loop_adapted') && course.steps?.length) {
    const steps = course.steps, m = steps.length, prof = course.elevation?.profile || [];
    const profAt = (d) => { if (!prof.length) return 0; let lo = 0; while (lo < prof.length - 2 && prof[lo + 1][0] < d) lo++; const [a, ha] = prof[lo], [b, hb] = prof[Math.min(lo + 1, prof.length - 1)]; return b === a ? hb : ha + (hb - ha) * clamp((d - a) / (b - a), 0, 1); };
    const every = Math.max(1, Math.ceil(m / 40));
    steps.forEach((st, i) => {
      if (i % every !== 0 || st.end_m - st.start_m < 20) return;
      const grade = (profAt(st.end_m) - profAt(st.start_m)) / (st.end_m - st.start_m) * 100;
      const what = st.duration_s != null ? fmtTime(st.duration_s) : fmtDist(st.distance_m ?? (st.end_m - st.start_m));
      gatePlace(Math.max(st.start_m, 16), [`Intervall ${i + 1}/${m}`, `${fmtNum(grade)} % · ${what}`]);
    });
  }
  // Bar „Zum Laufenden Fass“ an jeder Strecke: Workout-Strecken am Start, Stadion an der Zielgeraden
  if (stadium) {
    const st = props.make('stadium', { y: STADIUM_Y, theme: th });
    root.add(st);
    // ===== H17c Anfang
    addStadiumH17c(st, root, STADIUM_Y, groundWorld, 215);
    // ===== H17c Ende
    const bar = props.make('bar'); bar.position.set(46.5, STADIUM_Y - 0.05, 53.4); bar.rotation.y = Math.PI; root.add(bar);
  } else if (!has('bar')) {
    const [x, y] = lateral(14, 13);
    place(props.make('bar'), x, y, { dy: -0.15, yaw: barYaw(x, y) });
  }

  // ---- Linie (für Kamerafahrten); höchstens 300 Stützpunkte
  const curvePts = [], stepN = Math.max(1, Math.ceil(model.count / 300));
  for (let i = 0; i < model.count; i += stepN) curvePts.push(new THREE.Vector3(model.xs[i], model.hs[i], -model.ys[i]));
  const curve = new THREE.CatmullRomCurve3(curvePts, closed, 'catmullrom', 0.5);

  // ---- follow_incline: Höhe live aus dem Verlauf der Steigung
  const relaxer = createHeightRelaxer({ factor: model.factor });
  const live = { lastFrac: null, lastH: 0, slope: 0, dirty: false, lastRebuild: -9, i0: 0, i1: 0, dist: 0 };
  // H11b: „Weg folgt Band“ mit Wegenetz: die live aufsummierte Höhe liegt auf der tatsächlich gelaufenen Kantenfolge
  // (net.track.segments(), Distanz entlang der Route); alle anderen Kanten bleiben flach auf der Grundhöhe. Kanten der
  // Standardroute werden zusätzlich in das Haupt-Band (Ring) gespiegelt, das sie darstellt.
  let plateauDirty = false;
  const netLive = net ? createLiveNetwork({ net, model, stadiumData, onPlateau(level) {
    if (Math.abs(level - plateauLevel) < 1e-5) return;
    plateauLevel = level;
    if (stadiumSite) { stadiumSite.group.position.y += level - stadiumSite.level; stadiumSite.level = level; }
    plateauDirty = true;
  } }) : null;
  function setLiveNet(state) {
    netLive.setLive(state);
    if (netLive.dirty.size || netLive.ring || plateauDirty) live.dirty = true;
    live.dist = state.dist;
  }
  function setLive({ dist, alt, incline }) {
    if (!model.follow || !Number.isFinite(dist) || !Number.isFinite(alt)) return;
    if (net && net.track && net.track.ready) { setLiveNet({ dist, alt, incline }); return; }
    const n = model.count, ds = model.ds, hs = model.hs, wrap = (i) => (closed ? ((i % n) + n) % n : clamp(i, 0, n - 1));
    const hNow = Math.max(model.minY, model.heightOfAlt(0) + relaxer.step(dist, alt * model.factor)), f = model.fracOf(dist);      // Höhenausgleich (hoehenausgleich.js)
    live.slope = live.lastFrac == null ? (incline || 0) : live.slope + ((incline || 0) - live.slope) * 0.5;
    let lo = Math.floor(f);
    if (live.lastFrac != null) {
      let adv = f - live.lastFrac; if (closed && adv < -n / 2) adv += n;
      if (adv > 0 && adv < 200 / ds) {
        const a = Math.floor(live.lastFrac) + 1;
        for (let i = a; i <= Math.floor(f); i++) hs[wrap(i)] = live.lastH + (hNow - live.lastH) * ((i - live.lastFrac) / adv);
      }
    } else hs[wrap(lo)] = hNow;
    live.lastFrac = f; live.lastH = hNow;
    const ahead = Math.ceil(150 / ds), blend = Math.ceil(300 / ds), perM = relaxer.aheadSlope((live.slope / 100) * model.factor) * ds;
    let hEnd = hNow;
    for (let k = 1; k <= ahead; k++) { hEnd = Math.max(model.minY, hNow + (Math.floor(f) + k - f) * perM); hs[wrap(Math.floor(f) + k)] = hEnd; }
    for (let k = 1; k <= blend; k++) { const i = wrap(Math.floor(f) + ahead + k), w = k / blend; hs[i] = hEnd + (hs[i] - hEnd) * w; }
    hs[wrap(lo)] = hs[wrap(lo)] || hNow;
    live.i0 = Math.floor(f) - Math.ceil(60 / ds); live.i1 = Math.floor(f) + ahead + blend; live.dirty = true; live.dist = dist;
  }

  // ---- Bild für Bild: Licht und Schatten folgen der Figur, Gelände nachladen, Wellen
  let waveAcc = 0;
  const snapStep = 2;
  const shadowFocus = new THREE.Vector3();
  function update(dt, t, focus, camPos) {
    sky.position.copy(camPos); clouds.position.copy(camPos);
    sun.target.position.set(Math.round(focus.x / snapStep) * snapStep, focus.y, Math.round(focus.z / snapStep) * snapStep);
    sun.position.copy(sun.target.position).addScaledVector(sunDir, 140);
    if (sun.castShadow && shadowFocus.distanceToSquared(focus) >= 0.25) {
      shadowFocus.copy(focus);
      engine.invalidateShadows();
    }
    back.target.position.copy(focus);
    back.position.set(focus.x - sunDir.x * 60, focus.y + 40, focus.z - sunDir.z * 60);
    deep.position.x = focus.x; deep.position.z = focus.z;
    waveAcc += dt;
    if (waveAcc > 0.05) { waveAcc = 0; water.userData.update(t, focus.x, focus.z); }
    if (live.dirty && t - live.lastRebuild > 1.2) {
      live.dirty = false; live.lastRebuild = t;
      const changed = [], changedRing = [], changedBranch = [];      // C6: getrennt nach Haupt-Band (weite Wirkung) und Kanten (Korridor)
      const collect = (m, lo, hi, into = null) => {
        const n = m.count, wrap = i => m.closed ? ((i % n) + n) % n : Math.max(0, Math.min(n - 1, i));
        for (let i = lo - 1; i < hi + 1; i++) {
          const a = wrap(i), b = wrap(i + 1);
          if (a !== b) { const seg = { x1: m.xs[a], z1: -m.ys[a], x2: m.xs[b], z2: -m.ys[b] }; changed.push(seg); if (into) into.push(seg); }
        }
      };
      if (netLive && (netLive.dirty.size || netLive.ring)) {          // H11b: Wegenetz bei „Weg folgt Band“
        for (const [m, r] of netLive.dirty) collect(m, r[0], r[1], changedBranch);
        if (netLive.ring) collect(model, netLive.ring[0], netLive.ring[1], changedRing);
        if (netLive.ring && ribbon) { ribbon.rebuild(netLive.ring[0] - 2, netLive.ring[1] + 2); }
        for (const [m, r] of netLive.dirty) ribbonOf.get(m)?.rebuild(r[0] - 2, r[1] + 2);
        netLive.clearDirty();
      } else { collect(model, live.i0, live.i1); ribbon?.rebuild(live.i0, live.i1); }
      const plateauReach = plateau ? (model.follow ? PLATEAU_CORE_M + PLATEAU_MAX_BLEND_M : plateau.outer) + plateau.half : 0;      // C6: adaptive Flanke
      const areas = plateauDirty && plateau ? [{ x: plateau.cx, z: plateau.cz, radius: plateauReach }] : [];
      anchors?.update(changed, focus, 200, areas);
      if (plateauDirty && plateau) terrain.invalidate(plateau.cx, plateau.cz, plateauReach);
      plateauDirty = false;
      // C6: nur Kacheln neu aufbauen, die geänderte Wege samt Korridor berühren (statt immer alles im Umkreis der Figur)
      if (liveTerrain && (changedRing.length || changedBranch.length)) {
        terrain.invalidateAlong(changedRing, 200, focus.x, focus.z, 260);
        terrain.invalidateAlong(changedBranch, REACH_M, focus.x, focus.z, 260);
      } else terrain.invalidate(focus.x, focus.z, 200);
    }
    anchors?.step(focus, 200);
    terrain.update(focus.x, focus.z);
    terrain.step(live.dirty ? 2 : 3);
    if (volcanoFx) volcanoFx.update(dt, t, focus);      // H16b
    if (ferryFx) ferryFx.update(dt, t);      // H16a
    if (lagoonFx) lagoonFx.update(dt, t, focus);      // Lagunen-Atoll
    if (nebelFx) nebelFx.update(dt, t, focus);      // Nebelinsel
    // ===== H17 Anfang
    if (infieldFun) infieldFun.tick(dt, t, infield.group.worldToLocal(infieldFocus.copy(focus)));
    // ===== H17 Ende
  }

  // Beim Aufbau alles Nahe sofort fertigstellen (kein Aufpoppen beim ersten Bild)
  terrain.update(opts.fineCell ? (bounds.x0 + bounds.x1) / 2 : start.x, opts.fineCell ? (bounds.z0 + bounds.z1) / 2 : -start.y);
  terrain.flush();
  if (sun.castShadow) engine.invalidateShadows(true);

  const api = {
    curve, model, kind, closed, length: L, stadium, gates, network: net,
    heightAt(dist) { return model.at(dist, tA).h; },
    positionAt(dist, out = new THREE.Vector3()) { const p = model.at(dist, tA); return out.set(p.x, p.h, -p.y); },
    tangentAt(dist, out = new THREE.Vector3()) { const p = model.at(dist, tA); return out.set(p.tx, 0, -p.ty).normalize(); },
    groundAt: groundWorld,
    setLive, update,
    ferry: ferryFx,          // H16a
    nebel: nebelFx,          // Nebelinsel (Prüfung: nebel.counts())
    stadiumFun: infieldFun, infield, stadiumSite,          // H17, H11c
    dispose() {
      volcanoFx?.dispose(); vprops?.dispose();        // H16b
      ferryFx?.dispose();        // H16a
      lagoonFx?.dispose(); lprops?.dispose();        // Lagunen-Atoll
      nebelFx?.dispose(); nprops?.dispose();        // Nebelinsel
      infield?.dispose();        // H17
      h17cDispose.forEach((f) => f());        // H17c
      terrain.dispose(); ribbon?.dispose(); branchRibbons.forEach((r) => r.dispose());
      root.traverse((o) => {
        o.geometry?.dispose?.();
        const m = o.material;
        if (m) for (const x of Array.isArray(m) ? m : [m]) { x.map?.dispose?.(); x.dispose?.(); }
        o.shadow?.map?.dispose?.();
      });
      if (envTex) { if (scene.environment === envTex) scene.environment = null; envTex.dispose(); }
      scene.remove(root);
    },
  };
  return api;
}
