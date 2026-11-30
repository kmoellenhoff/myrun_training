// Profilauswahl mit lokaler Mini-Szene. Modelle und Renderer werden erst im sichtbaren Ausschnitt geladen.
import { h } from '../util.js';
import { hasWebGL2 } from './device.js';
import { FIGURES, getFigure } from './figures.js';

const TURN_STEP = Math.PI / 12;
const FULL_TURN = 2 * Math.PI;

export function createFigurePreview(id) {
  let figure = getFigure(id);
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let running = !reducedMotion.matches;
  const choices = h('fieldset', { class: 'figure-choices', 'aria-labelledby': 'profile-figure-title' },
    FIGURES.map((option) => h('label', { class: 'figure-option' },
      h('input', { type: 'radio', name: 'avatar', value: option.id, checked: option.id === figure.id,
        onchange: (event) => { if (event.target.checked) select(option); } }),
      h('img', { src: option.thumbnail, alt: '', loading: 'lazy', width: 52, height: 52 }),
      h('span', null, option.label))));

  const still = h('img', { class: 'figure-still', src: figure.thumbnail, alt: '', loading: 'lazy' });
  const canvas = h('canvas', { role: 'img', tabindex: 0, hidden: true, 'aria-describedby': 'figure-turn-help' });
  const stage = h('div', { class: 'figure-stage' }, still, canvas);
  const stand = modeButton('Stand', false), run = modeButton('Lauf', true);
  const tools = h('div', { class: 'figure-tools', hidden: true },
    h('div', { class: 'figure-modes', role: 'group', 'aria-label': 'Bewegung der Figur' }, stand, run),
    h('p', { id: 'figure-turn-help', class: 'muted' }, 'Ziehen, wischen oder mit ← und → drehen.'));
  const status = h('p', { class: 'figure-status muted', role: 'status' });
  const preview = h('div', { class: 'figure-preview' }, stage, tools, status);
  const el = h('section', { class: 'card figure-picker' },
    h('h3', { id: 'profile-figure-title' }, 'Läuferfigur'),
    h('div', { class: 'figure-layout' }, choices, preview));

  const listeners = new AbortController();
  const listen = (target, event, callback) => target.addEventListener(event, callback, { signal: listeners.signal });
  let visible = false, gone = false, preparing = false, unavailable = false;
  let scene = null, avatar = null, pending = null, requestModel = null;
  let angle = -0.35, drag = null, frame = null, lastFrame = null;

  const observer = typeof IntersectionObserver === 'function' ? new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }, { rootMargin: '0px 0px -64px', threshold: 0.01 }) : null;
  const resize = typeof ResizeObserver === 'function' ? new ResizeObserver(resizeScene) : null;
  observer?.observe(stage);
  resize?.observe(stage);
  listen(window, 'resize', resizeScene);
  listen(document, 'visibilitychange', sync);
  listen(reducedMotion, 'change', sync);
  listen(canvas, 'webglcontextlost', showThumbnails);
  listen(canvas, 'keydown', (event) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    turn(event.key === 'ArrowLeft' ? -TURN_STEP : TURN_STEP);
  });
  listen(canvas, 'pointerdown', (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    drag = { id: event.pointerId, x: event.clientX };
    canvas.setPointerCapture(event.pointerId);
  });
  listen(canvas, 'pointermove', (event) => {
    if (drag?.id !== event.pointerId) return;
    turn((event.clientX - drag.x) * 0.012);
    drag.x = event.clientX;
  });
  listen(canvas, 'lostpointercapture', () => { drag = null; });

  function modeButton(label, mode) {
    return h('button', { class: 'btn small', type: 'button', 'aria-pressed': String(running === mode),
      onclick: () => {
        running = mode;
        stand.setAttribute('aria-pressed', String(!running));
        run.setAttribute('aria-pressed', String(running));
        pose();
        draw();
      } }, label);
  }

  function active() { return visible && !document.hidden && el.isConnected && !gone && !unavailable; }

  function stop() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = lastFrame = null;
  }

  function turn(delta) {
    angle = (angle + delta) % FULL_TURN;
    draw();
  }

  function pose() {
    if (!avatar) return;
    avatar.setSpeed(9, running);
    avatar.update(1 / 6);
  }

  function resizeScene() {
    if (!active() || !scene) return;
    scene.resize();
    draw();
  }

  function draw() {
    if (!active() || !avatar) return;
    avatar.group.rotation.y = angle;
    scene.draw();
  }

  function tick(now) {
    frame = null;
    if (!active() || !avatar || reducedMotion.matches) {
      stop();
      return;
    }
    const dt = lastFrame === null ? 0 : Math.min(0.1, (now - lastFrame) / 1000);
    lastFrame = now;
    if (!drag) angle = (angle + dt * 0.48) % FULL_TURN;
    avatar.update(dt);
    draw();
    frame = requestAnimationFrame(tick);
  }

  function removeAvatar() {
    stop();
    if (!avatar) return;
    avatar.group.removeFromParent();
    avatar.dispose();
    avatar = null;
  }

  function select(option) {
    figure = option;
    if (unavailable) return;
    still.src = option.thumbnail;
    canvas.setAttribute('aria-label', `3D-Vorschau: ${option.label}`);
    pending = null;
    angle = -0.35;
    activeCanvas(false);
    removeAvatar();
    sync();
  }

  function activeCanvas(on) {
    canvas.hidden = tools.hidden = !on;
    still.hidden = on;
    status.textContent = '';
  }

  function showThumbnails() {
    unavailable = true;
    observer?.disconnect();
    resize?.disconnect();
    listeners.abort();
    removeAvatar();
    scene?.dispose(false);
    scene = pending = null;
    el.classList.add('figure-static');
    stage.hidden = tools.hidden = true;
    status.textContent = 'Interaktive Vorschau nicht verfügbar.';
  }

  async function prepare() {
    preparing = true;
    try {
      if (!hasWebGL2()) { showThumbnails(); return; }
      const [{ THREE }, { loadFigure }, { createAvatar }] = await Promise.all([
        import('./engine.js'), import('./assets.js'), import('./avatar.js'),
      ]);
      if (gone || !el.isConnected) return;
      if (!active()) return;
      scene = makeScene(THREE, canvas, stage);
      requestModel = async (request) => {
        const asset = await loadFigure(request.figure.id);
        if (pending !== request || gone || unavailable) return;
        request.makeAvatar = () => createAvatar(asset);
        request.fallback = !asset && !!request.figure.model;
        sync();
      };
    } catch {
      if (!gone) showThumbnails();
    } finally {
      preparing = false;
    }
    sync();
  }

  function sync() {
    if (!active()) { stop(); return; }
    if (!scene) {
      if (!preparing) void prepare();
      return;
    }
    if (!pending) {
      pending = { figure };
      status.textContent = 'Vorschau wird geladen …';
      void requestModel(pending);
    }
    if (!avatar && pending.makeAvatar) {
      avatar = pending.makeAvatar();
      scene.world.add(avatar.group);
      pose();
      activeCanvas(true);
      if (pending.fallback) status.textContent = 'Modell nicht verfügbar. Klötzchenläufer wird angezeigt.';
    }
    if (!avatar) return;
    resizeScene();
    if (reducedMotion.matches) stop();
    else if (frame === null) frame = requestAnimationFrame(tick);
  }

  canvas.setAttribute('aria-label', `3D-Vorschau: ${figure.label}`);
  if (!observer) showThumbnails();
  return {
    el,
    value: () => figure.id,
    destroy() {
      gone = true;
      observer?.disconnect();
      resize?.disconnect();
      listeners.abort();
      pending = null;
      removeAvatar();
      scene?.dispose(true);
      scene = null;
    },
  };
}

function makeScene(THREE, canvas, stage) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  const world = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 20);
  camera.position.set(0, 1.58, 4.5);
  camera.lookAt(0, 0.75, 0);

  const sun = new THREE.DirectionalLight(0xffe5bd, 2.0);
  sun.position.set(3, 5, 4);
  const rim = new THREE.DirectionalLight(0xc5e9ff, 1.3);
  rim.position.set(-3, 2, -4);
  world.add(new THREE.HemisphereLight(0xf5faff, 0x5b677e, 1.65), sun, rim);

  const geometry = new THREE.CylinderGeometry(0.83, 0.9, 0.09, 40);
  const material = new THREE.MeshStandardMaterial({ color: 0x36747a, roughness: 0.85 });
  const plinth = new THREE.Mesh(geometry, material);
  plinth.position.y = -0.055;
  world.add(plinth);
  let width = 0, height = 0;

  return {
    world,
    resize() {
      const w = stage.clientWidth, h = stage.clientHeight;
      if (!w || !h || (w === width && h === height)) return;
      width = w;
      height = h;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    },
    draw() { renderer.render(world, camera); },
    dispose(releaseContext) {
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      if (releaseContext) renderer.forceContextLoss();
    },
  };
}
