// Seite „Strecke 3D“. Reine Anzeige: sendet nichts an das Laufband.
// Der globale STOP-Knopf der App bleibt unten sichtbar; die Szene füllt den Bereich darüber.
// Später andockende Module: H4 assets.js, H5 scenery.js, H6 motion.js.
import { h, clear, store } from '../util.js';
import { ctx } from '../ctx.js';
import { api } from '../api.js';        // H5/H6: Kurs vom Server laden (nur lesen)
import { detectDevice } from '../3d/device.js';
import { createHud } from '../3d/hud.js';
import { createJunctions } from '../3d/junctions.js';      // H11
import { createIslandSwitch } from '../island-mode.js';      // H11b
import { createBikeControls } from '../bike-controls-ui.js';      // Rad: Umschalter ERG/Steigung
import { createPlusMinus } from '../plus-minus-ui.js';      // großes +/− (Tempo ±5 %, Gang, Intensität, Zielleistung)
import { plusMinusPlace } from '../plus-minus-model.js';
import { isCompactBikeToolbar } from '../bike-ui-model.js';
import { createErgControl } from '../erg-ui.js';      // ERG-Knopf mit Sicherheits-Rückfrage
import { createWalkSpeed } from '../walk-speed-ui.js';      // Strecke ablaufen: Tempo per App
import { createGhostBadge } from '../3d/ghost.js';      // H12
import { attach as attachBanter, createBubble, settingsMenu, ensureCss } from '../banter-ui.js';      // H13
import { klangMenu, setView3d } from '../klang-ui.js';      // H15
import { botsMenu, createBotsNotice } from '../bots-ui.js';      // Mitläufer (Bots)
import { duckSpot, createDuckWatcher, hasGolden } from '../3d/treasure.js';      // H14
import { loadTreasure, duckToast, goldenChestEffect } from '../treasure-ui.js';      // H14
import { createToolbarTimer } from '../3d/toolbar_model.js';      // Ausblendbare Werkzeugleiste
import { createMinimap } from '../3d/minimap.js';      // Minikarte unten rechts
// ===== Fotos Anfang =====
import { createPhotoTriggers, createPhotoCapture } from '../3d/photos.js';
import { uploadActivityPhoto } from '../activity-photos.js';
// ===== Fotos Ende =====

const KEY_PHONE = 'myrun3d.phone_active';
const KEY_QUALITY = 'myrun3d.quality';
const QUALITY_LABEL = { auto: 'Automatisch', niedrig: 'niedrig', mittel: 'mittel', hoch: 'hoch' };
const KEY_CAMERA = 'myrun3d.camera';      // H5/H6
const KEY_MINIMAP = 'myrun3d.minimap';    // Minikarte an/aus

// ------------------------------------------------------------------ Seite
export function mount(view, { query } = {}) {
  let engine = null, stateKey = '', destroyed = false, fitTimer = null, unsubQ = null;
  let box = null, label = null;
  let hud = null, unsubHud = null, paintHud = null, sceneVersion = 0;
  let offLayout = null, syncLayout = null, lastLayoutKey = null;
  const R = { root: h('div', { class: 's3d', role: 'region', 'aria-label': 'Strecke 3D' }) };
  view.classList.add('view3d');
  view.append(R.root);

  const message = (title, ...kids) => h('div', { class: 'card s3d-msg' }, h('h2', null, title), ...kids);

  // ===== H5/H6 Anfang: Streckenansicht – Kurs laden, Szene aufbauen, Snapshots weiterreichen =====
  let courseView = null, offCtx = null, courseKey = '', loadSeq = 0, retryAfter = 0, lastSnap = null, loadedCourse = null;
  const FALLBACK_COURSE = 'klaus_island';     // Kulisse ohne geladenes Training
  const wantedCourse = () => {
    const snap = ctx.snap, sc = snap && snap.scene3d;
    return sc ? { key: `T:${sc.course_id}:${sc.length_m}:${(snap.workout || {}).id || ''}:${(snap.user || {}).id || ''}`, training: true }
      : { key: `K:${FALLBACK_COURSE}`, training: false };
  };
  async function loadCourse() {
    if (!courseView || Date.now() < retryAfter) return;
    const want = wantedCourse();
    if (want.key === courseKey) return;
    courseKey = want.key;
    const seq = ++loadSeq;
    try {
      const pre = want.training ? takePreloaded() : null;      // H16a: vorgeladene Zielinsel
      const course = pre || (want.training ? await api.course3d() : await api.course3dById(FALLBACK_COURSE));
      if (seq !== loadSeq || !courseView) return;
      loadedCourse = course;
      courseView.setCourse(course);
      minimapCourse(course);
      if (paintHud) paintHud();
      // ===== Fotos Anfang =====
      photoCourse(course);
      // ===== Fotos Ende =====
    } catch (e) { console.error(e); courseKey = ''; retryAfter = Date.now() + 5000; }
  }
  function startCourseView(engine_, quality, mod, cameraBtn) {
    const mode = store(KEY_CAMERA) === 'ego' ? 'ego' : 'verfolger';
    courseView = mod.createCourseView(engine_, {
      quality, cameraMode: mode,
      onBotsReduced: () => { if (botsNotice) botsNotice.show(); revealToolbar(); },
    });
    cameraBtn.textContent = mode === 'ego' ? 'Kamera: Ego' : 'Kamera: Verfolger';
    cameraBtn.onclick = () => {
      const next = courseView.cameraMode === 'ego' ? 'verfolger' : 'ego';
      courseView.setCameraMode(next); store(KEY_CAMERA, next);
      cameraBtn.textContent = next === 'ego' ? 'Kamera: Ego' : 'Kamera: Verfolger';
    };
    const sync = (c) => {
      if (c.snap !== lastSnap) { lastSnap = c.snap; courseView.update(c.snap); }
      loadCourse();
    };
    offCtx = ctx.on(sync);
    if (query && query.get && query.get('debug')) window.__s3d = courseView;      // Prüfhilfe für Tests (#/3d?debug=1)
    sync(ctx);
  }
  function stopCourseView() {
    if (offCtx) { offCtx(); offCtx = null; }
    if (courseView) { courseView.dispose(); courseView = null; }
    courseKey = ''; loadSeq++; lastSnap = null; loadedCourse = null;
    delete window.__s3d;
  }
  // ===== H5/H6 Ende =====

  // ===== Fotos Anfang: nur bei geöffneter 3D-Ansicht und aktivierter Einstellung =====
  let photoTriggers = null, photoCapture = null, photoOff = null, photoLoad = null, photoOverview = null;
  let photoLatest = null, photoAlive = false, photoCourseData = null;
  function photoCourse(course) {
    photoCourseData = course;
    if (photoTriggers) photoTriggers.setCourse(course);
    photoTick(ctx.snap);
  }
  function photoTick(snap) {
    photoLatest = snap;
    if (!photoAlive || !snap || !snap.load_id || !snap.scene3d || !snap.photo_settings?.enabled) return;
    if (photoLoad !== snap.load_id) {
      photoLoad = snap.load_id; photoOverview = null;
      photoTriggers = createPhotoTriggers({ limit: snap.photo_settings.max_count });
      if (photoCourseData) photoTriggers.setCourse(photoCourseData);
    }
    if (!photoCourseData || !courseView || courseView.courseId !== snap.scene3d.course_id) return;
    // Triggerzustand auch im Hintergrund fortschreiben, aber dort nie aufnehmen.
    const events = photoTriggers.update(snap);
    if (document.hidden) return;
    if (snap.state === 'ready' && !photoOverview) {
      photoOverview = snap.photo_route_id || snap.load_id;
      takePhoto({ kind: 'overview', distance_m: snap.distance_m || 0, elapsed_s: snap.elapsed_s || 0 }, snap);
    }
    for (const event of events) takePhoto(event, snap);
  }
  function takePhoto(event, snap) {
    const loadId = snap.load_id;
    photoCapture.capture(event.kind, snap).then((blob) => {
      if (!blob) { if (event.kind === 'overview' && photoLoad === loadId) photoOverview = null; return; }
      const metadata = { ...event, kind: event.kind === 'landmark' ? 'poi' : event.kind };
      // Bereits gerenderte Fotos auch nach einem Seitenwechsel zu Ende senden.
      return uploadActivityPhoto(blob, metadata, snap);
    }).catch(() => { /* Fotos sind optional; eine Ablehnung unterbricht das Training nicht. */ });
  }
  function startPhotos() {
    photoAlive = true;
    photoCapture = createPhotoCapture(courseView);
    photoOff = ctx.on((c) => photoTick(c.snap));
    document.addEventListener('visibilitychange', photoVisibility);
    photoTick(ctx.snap);
  }
  function photoVisibility() { photoTick(ctx.snap); }
  function stopPhotos() {
    photoAlive = false;
    if (photoOff) photoOff();
    document.removeEventListener('visibilitychange', photoVisibility);
    photoOff = photoCapture = photoTriggers = photoLatest = photoCourseData = null;
    photoLoad = photoOverview = null;
  }
  // ===== Fotos Ende =====

  // ===== H16a Anfang: Klaus-Archipel – Zielinsel beim Annähern an den Anleger vorladen (nur die Kursdaten, die 3D-Szene bleibt die
  // einer einzigen Insel), Überblendung bei der Überfahrt (Ausblenden kurz vor der Ankunft, Einblenden an der Zielinsel). Der Server
  // wechselt die Insel in der Mitte der Überfahrt (scene3d.course_id), loadCourse() baut dann die neue Szene, setCourse() gibt die alte
  // frei. Reine Anzeige; die Daten kommen über api.course3dById(scene3d.next_island.course_id).
  let preload = null, preloadBusy = '', fadeEl = null, fadeText = null, offArch = null;
  function takePreloaded() {
    const sc = ctx.snap && ctx.snap.scene3d;
    if (!preload || !sc || preload.id !== sc.course_id) return null;
    const c = preload.course; preload = null; return c;
  }
  function archTick(snap) {
    const sc = snap && snap.scene3d;
    if (!fadeEl) return;
    const next = sc && sc.next_island;
    if (next && next.course_id && (!preload || preload.id !== next.course_id) && preloadBusy !== next.course_id) {
      const id = next.course_id; preloadBusy = id;
      api.course3dById(id).then((c) => { if (preloadBusy === id) preload = { id, course: c }; }).catch(() => {}).finally(() => { if (preloadBusy === id) preloadBusy = ''; });
    }
    if (preload && sc && sc.course_id === preload.id && !sc.next_island) { /* wird in loadCourse verbraucht */ }
    if (!next && preload && (!sc || (sc.course_id !== preload.id && !sc.transfer))) preload = null;      // nicht mehr unterwegs dorthin: Daten verwerfen
    const tr = sc && sc.transfer;
    const swapped = !courseView || !sc || courseView.courseId === sc.course_id;
    const dark = !!tr && ((tr.half === 'out' && tr.progress >= 0.6) || !swapped);
    fadeEl.style.opacity = dark ? '1' : '0';
    if (tr) fadeText.textContent = `${tr.style === 'bridge' ? 'Über die Brücke' : tr.style === 'lantern' ? 'Mit dem Nebelboot' : 'Überfahrt'} ${tr.to === 'vulkaninsel' ? 'zur Vulkaninsel' : tr.to === 'lagunen_atoll' ? 'zum Lagunen-Atoll' : tr.to === 'nebelinsel' ? 'zur Nebelinsel' : 'nach Klaus Island'} …`;
  }
  function startArchipelago(host) {
    fadeText = h('div', { class: 's3d-fade-text' });
    fadeEl = h('div', { class: 's3d-fade', 'aria-hidden': 'true' }, fadeText);
    fadeEl.style.cssText = 'position:absolute;inset:0;z-index:0;display:flex;align-items:center;justify-content:center;pointer-events:none;'
      + 'background:radial-gradient(circle at 50% 55%,#20516b,#0b1b2a 75%);opacity:0;transition:opacity .55s ease;';
    fadeText.style.cssText = 'color:#e8f3f8;font-size:1.3rem;letter-spacing:.04em;text-shadow:0 1px 6px #000a;';
    host.append(fadeEl);
    offArch = ctx.on((c) => archTick(c.snap));
    archTick(ctx.snap);
  }
  function stopArchipelago() {
    if (offArch) { offArch(); offArch = null; }
    if (fadeEl) { fadeEl.remove(); fadeEl = null; fadeText = null; }
    preload = null; preloadBusy = '';
  }
  // ===== H16a Ende

  // ===== H11 Anfang: Kreuzungsauswahl (3d/junctions.js); die Wahl geht an den Server (nur Anzeige, kein Befehl ans Band) =====
  let junctions = null, offJunctions = null;
  function startJunctions(host) {
    host.append(h('link', { rel: 'stylesheet', href: new URL('../3d/junctions.css', import.meta.url) }));
    junctions = createJunctions(host, { onChoose: ({ node_id, edge_id }) => api.routeChoice(node_id, edge_id), onTurnAround: () => api.turnAround() });
    offJunctions = ctx.on((c) => { if (junctions) junctions.update(c.snap); });
    junctions.update(ctx.snap);
  }
  function stopJunctions() {
    if (offJunctions) { offJunctions(); offJunctions = null; }
    if (junctions) { junctions.dispose(); junctions = null; }
  }
  // ===== H11 Ende =====

  // ===== H11b Anfang: Insel-Modus umschalten (Kulisse | Weg folgt Band | Gelände) mit Bestätigungsdialog; der Kurswechsel
  // lädt die Szene über wantedCourse() (course_id im Snapshot) von selbst neu. Sitzt in der Werkzeugleiste und blendet mit ihr aus. =====
  let islandSwitch = null, offIsland = null;
  function startIslandSwitch(tools) {
    ensureCss();
    islandSwitch = createIslandSwitch();
    const label = { scenery: 'Kulisse', follow: 'Weg folgt Band', terrain: 'Gelände' };
    const summary = h('summary', { class: 'btn small' }, 'Insel-Modus');
    const panel = h('div', { class: 'banter-panel s3d-island-panel' }, islandSwitch.el);
    const details = h('details', { class: 'banter-menu s3d-island up hidden' }, summary, panel);
    islandSwitch.box = details;
    tools.prepend(details);
    const paint = (s) => {
      if (!islandSwitch) return;
      islandSwitch.update(s);
      const hidden = islandSwitch.el.classList.contains('hidden') || (s && s.sport === 'bike');
      details.classList.toggle('hidden', hidden);
      if (hidden && details.open) details.open = false;
      const m = s && s.island_mode;
      summary.textContent = m ? `Insel: ${label[m] || m}${m === 'terrain' && s.terrain_incline_pct != null ? ` · ${String(s.terrain_incline_pct).replace('.', ',')} %` : ''}` : 'Insel-Modus';
    };
    offIsland = ctx.on((c) => paint(c.snap));
    paint(ctx.snap);
  }
  function stopIslandSwitch() {
    if (offIsland) { offIsland(); offIsland = null; }
    if (islandSwitch) { islandSwitch.box.remove(); islandSwitch = null; }
  }
  // ===== H11b Ende =====

  // ===== H12 Anfang: Abstand zum Geist (eigenes Feld oben mittig; die Geistfigur selbst steckt in 3d/view.js) =====
  let ghostBadge = null, offGhost = null;
  function startGhostBadge(host) {
    host.append(h('link', { rel: 'stylesheet', href: new URL('../3d/ghost.css', import.meta.url) }));
    ghostBadge = createGhostBadge(host);
    offGhost = ctx.on((c) => { if (ghostBadge) ghostBadge.update(c.snap); });
    ghostBadge.update(ctx.snap);
  }
  function stopGhostBadge() {
    if (offGhost) { offGhost(); offGhost = null; }
    if (ghostBadge) { ghostBadge.dispose(); ghostBadge = null; }
  }
  // ===== H12 Ende =====

  // ===== Strecke ablaufen Anfang: Tempo-Tasten und Schnellwahl als einklappbare Spalte am rechten Rand über der Werkzeugleiste
  // (nur in diesem Modus; verdeckt weder Kreuzungsauswahl, HUD, Werkzeugleiste noch die Mitte des Wegs) =====
  let walkSpeed = null, offWalk = null, walkToggle = null, walkOpen = false, walkStyle = null;
  function startWalkSpeed(host, tools) {
    walkSpeed = createWalkSpeed({ compact: true, stack: true, idPrefix: 's3d-walk' });
    walkSpeed.el.classList.add('s3d-walk-panel');
    // Bei offener Tafel rückt die Kreuzungsauswahl (schmale Ansicht) nach links, damit beide frei bleiben.
    walkStyle = h('style', null, '.s3d-walk-panel{position:absolute;right:8px;bottom:70px;z-index:6;width:216px;padding:5px;border-radius:8px;background:rgba(11,16,24,.87);font-size:12px;text-align:center;max-height:calc(100% - 150px);overflow:auto}.s3d-walk-panel p{margin:4px 0 0;font-size:11px}'
      + '.s3d-walk-panel .btn{min-height:34px}'
      + '@media (max-width:1100px){.s3d-box.walk-open .s3d-junc{left:8px;transform:none;width:calc(100% - 240px)}}');
    walkToggle = h('button', { type: 'button', class: 'btn small', id: 's3d-walk-toggle', 'aria-expanded': 'false', 'aria-controls': 's3d-walk-panel', onclick: () => { walkOpen = !walkOpen; paintWalkPanel(ctx.snap); } }, 'Tempo');
    walkSpeed.el.id = 's3d-walk-panel';
    host.append(walkStyle, walkSpeed.el);
    tools.prepend(walkToggle);
    offWalk = ctx.on((c) => paintWalkPanel(c.snap));
    paintWalkPanel(ctx.snap);
  }
  function paintWalkPanel(s) {
    if (!walkSpeed) return;
    const cw = !!(s && s.course_walk) && s.sport !== 'bike';      // Rad: keine Laufband-Tempotasten
    walkToggle.classList.toggle('hidden', !cw);
    const open = cw && walkOpen;
    walkToggle.setAttribute('aria-expanded', String(open));
    walkToggle.classList.toggle('primary', open);
    walkSpeed.el.style.display = open ? '' : 'none';
    walkSpeed.el.parentElement?.classList.toggle('walk-open', open);
    walkSpeed.update(s);
    if (!open) walkSpeed.el.style.display = 'none';
  }
  function stopWalkSpeed() {
    if (offWalk) { offWalk(); offWalk = null; }
    if (walkSpeed) { walkSpeed.el.remove(); walkSpeed = null; }
    if (walkToggle) { walkToggle.remove(); walkToggle = null; }
    if (walkStyle) { walkStyle.remove(); walkStyle = null; }
  }
  // ===== Strecke ablaufen Ende =====

  // ===== H13 Anfang: Sprüche (Papagei, Geisterkapitän): Sprechblase unter dem Geist-Feld, Menü in der Werkzeugleiste (reine Anzeige) =====
  let bubble = null, bubbleMenu = null, detachBanter = null;
  function startBanter(host, tools) {
    ensureCss();
    bubble = createBubble(host);
    bubbleMenu = settingsMenu({ up: true });
    tools.prepend(bubbleMenu.el);
    detachBanter = attachBanter();
  }
  function stopBanter() {
    if (detachBanter) { detachBanter(); detachBanter = null; }
    if (bubbleMenu) { bubbleMenu.dispose(); bubbleMenu = null; }
    if (bubble) { bubble.dispose(); bubble = null; }
  }
  // ===== H13 Ende =====

  // ===== H15 Anfang: Menü „Klang“ in der Werkzeugleiste; Jubel im Stadion nur, solange die 3D-Ansicht offen ist (reine Ausgabe) =====
  let klangUi = null;
  function startKlang(tools) {
    klangUi = klangMenu({ up: true });
    tools.prepend(klangUi.el);
    setView3d(true);
  }
  function stopKlang() {
    setView3d(false);
    if (klangUi) { klangUi.dispose(); klangUi = null; }
  }
  // ===== H15 Ende =====

  // ===== Mitläufer (Bots): Menü in der Werkzeugleiste und Hinweis bei Reduzierung wegen niedriger Bildrate (reine Anzeige) =====
  let botsUi = null, botsNotice = null;
  function startBots(host, tools) {
    botsUi = botsMenu({ up: true });
    tools.prepend(botsUi.el);
    botsNotice = createBotsNotice(host);
  }
  function stopBots() {
    if (botsUi) { botsUi.dispose(); botsUi = null; }
    if (botsNotice) { botsNotice.dispose(); botsNotice = null; }
  }
  // ===== Mitläufer Ende =====

  // ===== H14 Anfang: Einblendung „Gummiente gefunden!“ beim Passieren (nur Anzeige; die verbindliche Auswertung macht der Server
  // beim Speichern) und Truhen-Effekt „Goldene Truhe“, wenn der gespeicherte Lauf als Bestleistung gewertet wurde =====
  let trState = null, offTreasure = null;
  const KEY_GOLD_SHOWN = 'myrun3d.gold.shown';
  function startTreasure(host) {
    trState = { host, courseId: null, watcher: null, foundBefore: false, goldKey: null, toast: null, gold: null, seq: 0 };
    offTreasure = ctx.on((c) => treasureTick(c.snap));
    treasureTick(ctx.snap);
  }
  async function loadWatcher(st, snap) {
    const id = snap.scene3d.course_id, seq = ++st.seq;
    st.courseId = id; st.watcher = null;
    try {
      const [course, tr] = await Promise.all([api.course3dById(id), snap.user ? loadTreasure(snap.user.id, snap.sport === 'bike' ? 'bike' : 'run').catch(() => null) : null]);
      if (trState !== st || seq !== st.seq) return;
      const spot = duckSpot(course);
      st.foundBefore = !!(tr && tr.duck_found);
      st.watcher = spot ? createDuckWatcher(spot) : null;
    } catch { /* kein Kurs im Katalog (erzeugte Strecke): keine Ente */ }
  }
  function treasureTick(snap) {
    const st = trState;
    if (!st || !snap) return;
    const sc = snap.scene3d;
    if (sc && sc.course_id && sc.course_id !== st.courseId) loadWatcher(st, snap);
    if (st.watcher && st.watcher.update(snap, `${(snap.user || {}).id || ''}:${snap.load_id || ''}`)) {
      if (st.toast) st.toast.dispose();
      st.toast = duckToast(st.host, { first: !st.foundBefore });
      st.foundBefore = true;
    }
    const key = snap.state === 'finished' && snap.user && snap.run_id ? `${snap.user.id}/${snap.run_id}` : null;
    if (key && key !== st.goldKey) {
      st.goldKey = key;
      if (store(KEY_GOLD_SHOWN) === key) return;
      loadTreasure(snap.user.id, snap.sport === 'bike' ? 'bike' : 'run').then((tr) => {
        if (trState !== st || !tr || tr.last_run_id !== snap.run_id || !hasGolden((tr.new_badges_of_last_run || []).map((b) => b.id))) return;
        store(KEY_GOLD_SHOWN, key);
        if (st.gold) st.gold.dispose();
        st.gold = goldenChestEffect(st.host);
      }).catch(() => {});
    }
  }
  function stopTreasure() {
    if (offTreasure) { offTreasure(); offTreasure = null; }
    if (trState) { if (trState.toast) trState.toast.dispose(); if (trState.gold) trState.gold.dispose(); trState = null; }
  }
  // ===== H14 Ende =====

  // ===== Vollbild Anfang: 3D-Ansicht ohne Kopfzeile/Menü; die STOP-Leiste bleibt immer sichtbar. Fullscreen-API, wo
  // vorhanden (iPhone-Safari kann es für Seiten nicht: dort nur die Kopfzeile ausblenden) =====
  let fsBtn = null;
  const fsActive = () => document.body.classList.contains('s3d-full');
  function setFull(on) {
    document.body.classList.toggle('s3d-full', on);
    if (fsBtn) { fsBtn.textContent = on ? 'Vollbild aus' : 'Vollbild'; fsBtn.setAttribute('aria-pressed', on ? 'true' : 'false'); }
    const de = document.documentElement;
    try {
      if (on && !document.fullscreenElement && de.requestFullscreen) de.requestFullscreen({ navigationUI: 'hide' }).catch(() => {});
      if (!on && document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
    } catch { /* ohne Fullscreen-API bleibt das Ausblenden der Kopfzeile */ }
    setTimeout(fit, 50); setTimeout(fit, 400);
  }
  function onFsChange() { if (!document.fullscreenElement && fsActive()) setFull(false); }    // Esc/Zurück beendet auch die Ansicht
  function startFullscreen(tools) {
    fsBtn = h('button', { type: 'button', class: 'btn small', 'aria-pressed': 'false', 'aria-label': 'Vollbild umschalten',
      onclick: () => setFull(!fsActive()) }, 'Vollbild');
    tools.prepend(fsBtn);
    document.addEventListener('fullscreenchange', onFsChange);
  }
  function stopFullscreen() {
    document.removeEventListener('fullscreenchange', onFsChange);
    if (fsActive()) setFull(false);
    fsBtn = null;
  }
  // ===== Vollbild Ende =====

  // ===== Rad-Bedienung in der Werkzeugleiste (nur bei sport === 'bike'; blendet mit der Leiste ein/aus) =====
  let bikeUi = null, offBike = null;
  function startBikeControls(tools) {
    bikeUi = createBikeControls({ compact: true, onInteract: () => revealToolbar({ alsoStatus: true }) });
    tools.prepend(bikeUi.el);
    let lastKey = '';
    offBike = ctx.on((c) => {
      const b = c.snap && c.snap.sport === 'bike' ? c.snap.bike : null;
      const key = b ? `${b.mode}|${b.effective_mode}|${b.gear}|${b.erg_offset_pct}` : '';
      if (lastKey && key !== lastKey) revealToolbar();
      lastKey = key;
      if (bikeUi) bikeUi.update(c.snap);
    });
    bikeUi.update(ctx.snap);
  }
  function stopBikeControls() {
    if (offBike) { offBike(); offBike = null; }
    if (bikeUi) { bikeUi.dispose(); bikeUi.el.remove(); bikeUi = null; }
  }

  // ===== Großes +/−: Spalte am rechten Rand (+ oben, Wert, − unten), senkrecht mittig im freien Streifen zwischen den HUD-Kacheln
  // rechts oben und der Werkzeugleiste; nur sichtbar, wenn es wirkt (Training läuft, ERG an, Verbindung). Reine Bedienfläche. =====
  let pmUi = null, offPm = null, pmKey = '';
  function startPlusMinus(host) {
    pmUi = createPlusMinus({ variant: 's3d', onInteract: () => revealToolbar({ alsoStatus: true }) });
    host.append(pmUi.el);
    offPm = ctx.on((c) => { if (!pmUi) return; pmUi.update(c.snap); layoutPlusMinus(); });
    pmUi.update(ctx.snap);
    layoutPlusMinus();
  }
  function layoutPlusMinus() {
    if (!box || !pmUi) return;
    const on = !pmUi.el.hidden;
    box.classList.toggle('pm-on', on);
    if (!on) { pmKey = ''; box.classList.remove('pm-col'); box.style.removeProperty('--pm-w'); return; }
    const br = box.getBoundingClientRect();
    const rel = (sel) => {
      const el = box.querySelector(sel);
      if (!el || !el.offsetParent) return null;
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) return null;
      return { left: r.left - br.left, top: r.top - br.top, right: r.right - br.left, bottom: r.bottom - br.top };
    };
    const lay = plusMinusPlace({ box: { w: br.width, h: br.height }, hudLeft: rel('.s3d-hud-left'), hudRight: rel('.s3d-hud-right'),
      tools: rel('.s3d-tools'), ghost: rel('.s3d-ghost-badge') });
    const key = `${lay.layout}|${lay.size}|${lay.top}|${lay.left}|${lay.width}`;
    if (key === pmKey) return;
    pmKey = key;
    const el = pmUi.el;
    el.dataset.layout = lay.layout;
    el.dataset.vshort = lay.layout === 'row' && lay.valueW < 84 ? '1' : '';
    el.style.setProperty('--pm-size', `${lay.size}px`);
    el.style.top = `${lay.top}px`;
    if (lay.layout === 'row') { el.style.left = `${lay.left}px`; el.style.width = `${lay.width}px`; el.style.right = 'auto'; }
    else { el.style.left = ''; el.style.width = ''; el.style.right = ''; }
    box.classList.toggle('pm-col', lay.layout === 'column');
    box.style.setProperty('--pm-w', `${lay.layout === 'column' ? lay.size : 0}px`);
    box.style.setProperty('--pm-top', `${lay.top}px`);
  }
  function stopPlusMinus() {
    if (offPm) { offPm(); offPm = null; }
    if (pmUi) { pmUi.dispose(); pmUi = null; }
    if (box) box.classList.remove('pm-on');
  }

  // ===== ERG-Knopf in der Werkzeugleiste: Aus sofort, Ein nur nach Sicherheits-Rückfrage (gemeinsamer Baustein erg-ui.js) =====
  let ergUi = null, offErg = null;
  function startErg(host, tools) {
    ergUi = createErgControl({
      labelPrefix: 'ERG',
      buttonClass: 'btn small s3d-erg-btn',
      confirmClass: 'card ergconfirm s3d-erg-confirm hidden',
      hideWhenInactive: true,
      onChange: () => updateToolbarMenuHold(),
    });
    tools.prepend(ergUi.button);
    host.append(ergUi.confirmEl);
    const paint = (c) => { if (ergUi) ergUi.update(c.snap, { connected: c.link === 'up' }); };
    offErg = ctx.on(paint);
    paint(ctx);
  }
  function stopErg() {
    if (offErg) { offErg(); offErg = null; }
    if (ergUi) { ergUi.dispose(); ergUi.button.remove(); ergUi.confirmEl.remove(); ergUi = null; }
  }
  // ===== ERG Ende =====

  // ===== Umkehren in der Werkzeugleiste (zweiseitige Wege): nur mit scene3d.can_turn, blendet mit der Leiste aus.
  // Reine Routenwahl am Server (Endpunkt turn_around), kein Befehl ans Laufband. =====
  let turnBtn = null, offTurn = null, turnBusy = false, turnTimer = null;
  function startTurn(tools) {
    turnBtn = h('button', {
      type: 'button', class: 'btn small s3d-turn-btn', hidden: true, 'aria-label': 'Umkehren (Laufrichtung wenden)',
      onclick: () => {
        if (turnBusy || ctx.snap?.scene3d?.can_turn !== true) return;
        turnBusy = true; paintTurn(ctx);
        Promise.resolve().then(() => api.turnAround()).catch((e) => ctx.notify(e && e.message ? e.message : 'Umkehren nicht möglich', 'error'))
          .finally(() => { if (!turnBtn) return; turnTimer = setTimeout(() => { turnBusy = false; turnTimer = null; paintTurn(ctx); }, 900); });
      },
    }, 'Umkehren');
    tools.prepend(turnBtn);
    offTurn = ctx.on(paintTurn);
    paintTurn(ctx);
  }
  function paintTurn(c) {
    if (!turnBtn) return;
    turnBtn.hidden = c?.snap?.scene3d?.can_turn !== true;
    turnBtn.disabled = turnBusy;
  }
  function stopTurn() {
    clearTimeout(turnTimer); turnTimer = null; turnBusy = false;
    if (offTurn) { offTurn(); offTurn = null; }
    if (turnBtn) { turnBtn.remove(); turnBtn = null; }
  }
  // ===== Umkehren Ende =====

  // ===== Minikarte unten rechts: runde Canvas-2D-Karte über der Werkzeugleiste, Wahl per Knopf „Karte“ gemerkt =====
  let minimap = null, minimapBtn = null, offMinimap = null, offMinimapFrame = null;
  function minimapCourse(course) {
    if (minimap) minimap.setCourse(course);
  }
  function startMinimap(host, tools) {
    let on = store(KEY_MINIMAP) !== '0';
    minimap = createMinimap(host, { getState: () => (courseView ? courseView.mapState() : null), visible: on });
    minimapBtn = h('button', {
      type: 'button',
      class: `btn small${on ? ' primary' : ''}`,
      'aria-pressed': String(on),
      'aria-label': 'Minikarte umschalten',
      onclick: () => {
        on = !on;
        store(KEY_MINIMAP, on ? '1' : '0');
        if (minimap) minimap.setVisible(on);
        minimapBtn.setAttribute('aria-pressed', String(on));
        minimapBtn.classList.toggle('primary', on);
      },
    }, 'Karte');
    tools.prepend(minimapBtn);
    if (loadedCourse) minimap.setCourse(loadedCourse);
    offMinimap = ctx.on((c) => { if (minimap) minimap.update(c.snap); });
    if (engine) offMinimapFrame = engine.onFrame(() => { if (minimap) minimap.tick(); });
    minimap.update(ctx.snap);
  }
  function stopMinimap() {
    if (offMinimapFrame) { offMinimapFrame(); offMinimapFrame = null; }
    if (offMinimap) { offMinimap(); offMinimap = null; }
    if (minimap) { minimap.dispose(); minimap = null; }
    if (minimapBtn) { minimapBtn.remove(); minimapBtn = null; }
  }
  // ===== Minikarte Ende =====

  // ===== Ausblendbare Werkzeugleiste: nach 5 s Inaktivität weich ausblenden; bei Aktivität, Hover, Fokus, offenem Menü
  // oder automatischen Änderungen (Qualität gesenkt, Mitläufer reduziert, Insel-Modus, ERG) wieder einblenden =====
  let toolbarTimer = null, toolbarHideId = null, toolbarEl = null, offToolbar = null, toolbarCleanup = null;
  let lastIslandMode = undefined, lastErgEnabled = undefined;
  function syncToolbar() {
    if (!toolbarEl || !toolbarTimer) return;
    const vis = toolbarTimer.evaluate();
    toolbarEl.classList.toggle('is-hidden', !vis);
    clearTimeout(toolbarHideId); toolbarHideId = null;
    if (vis) {
      const wait = toolbarTimer.remainingMs();
      if (Number.isFinite(wait)) toolbarHideId = setTimeout(syncToolbar, wait + 20);
    }
  }
  function updateToolbarMenuHold() {
    if (!toolbarTimer || !toolbarEl) return;
    const menuOpen = Boolean(toolbarEl.querySelector('details[open]')) || Boolean(ergUi && ergUi.isConfirming());
    toolbarTimer.setHold({ menuOpen });
    syncToolbar();
  }
  function revealToolbar({ alsoStatus = false } = {}) {
    if (toolbarTimer) {
      toolbarTimer.activity();
      syncToolbar();
    }
    if (alsoStatus && hud && typeof hud.revealStatus === 'function') hud.revealStatus();
  }
  function clampOpenPanel(host, details) {
    if (!details || !details.open || !host || details.closest('.s3d-more-panel')) return;
    const panel = details.querySelector('.banter-panel');
    if (!panel) return;
    panel.style.left = ''; panel.style.right = '';
    const hr = host.getBoundingClientRect();
    const pr = panel.getBoundingClientRect();
    if (pr.left < hr.left + 8) { panel.style.left = '0'; panel.style.right = 'auto'; }
    const pr2 = panel.getBoundingClientRect();
    if (pr2.right > hr.right - 8) { panel.style.left = 'auto'; panel.style.right = '0'; }
  }
  function startToolbarAutoHide(host, tools) {
    toolbarEl = tools;
    toolbarTimer = createToolbarTimer();
    let lastMove = 0;
    const onMove = () => {
      const now = Date.now();
      if (!toolbarTimer.evaluate(now) || now - lastMove >= 150) {
        lastMove = now;
        revealToolbar({ alsoStatus: true });
      }
    };
    const onInteract = () => revealToolbar({ alsoStatus: true });
    const onEnter = () => { toolbarTimer.setHold({ hovering: true }); syncToolbar(); };
    const onLeave = () => { toolbarTimer.setHold({ hovering: false }); syncToolbar(); };
    const isHeldFocus = (el) => Boolean(el && tools.contains(el)
      && (el.matches?.(':focus-visible') || el.tagName === 'SELECT' || el.tagName === 'INPUT'));
    const onFocusIn = (e) => {
      if (isHeldFocus(e.target)) { toolbarTimer.setHold({ focused: true }); syncToolbar(); }
      else revealToolbar();
    };
    const onFocusOut = (e) => {
      if (!isHeldFocus(e.relatedTarget)) { toolbarTimer.setHold({ focused: false }); syncToolbar(); }
    };
    const onToggle = (e) => {
      if (e.target && e.target.tagName === 'DETAILS') clampOpenPanel(host, e.target);
      updateToolbarMenuHold();
    };
    host.addEventListener('pointermove', onMove);
    host.addEventListener('pointerdown', onInteract);
    host.addEventListener('touchstart', onInteract, { passive: true });
    window.addEventListener('keydown', onInteract);
    tools.addEventListener('pointerenter', onEnter);
    tools.addEventListener('pointerleave', onLeave);
    tools.addEventListener('focusin', onFocusIn);
    tools.addEventListener('focusout', onFocusOut);
    tools.addEventListener('toggle', onToggle, true);
    toolbarCleanup = () => {
      host.removeEventListener('pointermove', onMove);
      host.removeEventListener('pointerdown', onInteract);
      host.removeEventListener('touchstart', onInteract);
      window.removeEventListener('keydown', onInteract);
      tools.removeEventListener('pointerenter', onEnter);
      tools.removeEventListener('pointerleave', onLeave);
      tools.removeEventListener('focusin', onFocusIn);
      tools.removeEventListener('focusout', onFocusOut);
      tools.removeEventListener('toggle', onToggle, true);
    };
    const initSnap = ctx.snap;
    lastIslandMode = initSnap ? initSnap.island_mode : undefined;
    lastErgEnabled = initSnap ? initSnap.erg_enabled : undefined;
    offToolbar = ctx.on((c) => {
      const s = c.snap;
      const im = s ? s.island_mode : undefined;
      const erg = s ? s.erg_enabled : undefined;
      if ((lastIslandMode !== undefined && im !== lastIslandMode)
        || (lastErgEnabled !== undefined && erg !== lastErgEnabled)) {
        revealToolbar();
      }
      lastIslandMode = im;
      lastErgEnabled = erg;
    });
    syncToolbar();
  }
  function stopToolbarAutoHide() {
    clearTimeout(toolbarHideId); toolbarHideId = null;
    if (offToolbar) { offToolbar(); offToolbar = null; }
    if (toolbarCleanup) { toolbarCleanup(); toolbarCleanup = null; }
    toolbarTimer = null; toolbarEl = null;
    lastIslandMode = undefined; lastErgEnabled = undefined;
  }
  // ===== Ausblendbare Werkzeugleiste Ende =====

  function teardown() {
    sceneVersion += 1;
    // ===== Fotos Anfang =====
    stopPhotos();
    // ===== Fotos Ende =====
    if (offLayout) { offLayout(); offLayout = null; }
    syncLayout = null; lastLayoutKey = null;
    window.removeEventListener('resize', fit);
    stopToolbarAutoHide();                  // Ausblendbare Werkzeugleiste
    stopArchipelago();                      // H16a
    stopIslandSwitch();                     // H11b
    stopErg();                              // ERG-Knopf
    stopBikeControls();                     // Rad-Bedienung
    stopPlusMinus();                        // großes +/−
    stopTurn();                             // Umkehren
    stopMinimap();                          // Minikarte
    stopGhostBadge();                       // H12
    stopWalkSpeed();                        // Strecke ablaufen
    stopBanter();                           // H13
    stopKlang();                            // H15
    stopBots();                             // Mitläufer
    stopTreasure();                         // H14
    stopFullscreen();                       // Vollbild
    stopCourseView();                       // H5/H6
    stopJunctions();                        // H11
    clearInterval(fitTimer); fitTimer = null;
    if (unsubQ) { unsubQ(); unsubQ = null; }
    if (unsubHud) { unsubHud(); unsubHud = null; }
    paintHud = null;
    if (hud) { hud.dispose(); hud = null; }
    if (engine) { engine.dispose(); engine = null; }       // Speicher freigeben
    box = null; label = null;
    delete window.__ready;
    clear(R.root);
  }

  function fit() {
    if (!box) return;
    syncLayout?.();
    const stop = document.querySelector('.stopbar');
    const top = box.getBoundingClientRect().top + window.scrollY;
    const free = window.innerHeight - top - (stop ? stop.offsetHeight : 56) - 6;
    box.style.height = `${Math.max(120, Math.floor(free))}px`;
    if (toolbarEl) {
      const gap = window.innerHeight <= 500 ? 8 : 16;
      const minH = window.innerHeight <= 500 ? 40 : 58;
      box.style.setProperty('--tools-h', `${Math.max(minH, toolbarEl.offsetHeight + gap)}px`);
    }
    layoutPlusMinus();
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
    const viewMod = await import('../3d/view.js');       // H5/H6
    if (version !== sceneVersion) return;
    const saved = store(KEY_QUALITY);
    const preference = THREE_.QUALITIES.includes(saved) ? saved : 'auto';
    const autoQuality = preference === 'auto';
    const quality = autoQuality ? dev.suggestedQuality : preference;
    const canvas = h('canvas', { class: 's3d-canvas', 'aria-label': '3D-Ansicht der Laufstrecke', tabindex: '-1' });
    label = h('span');
    const qualityHint = h('div', { role: 'status' });
    const qualityStatus = h('div', { class: 's3d-fps num' }, label, qualityHint);
    const select = h('select', { id: 's3d-quality', 'aria-label': 'Qualität' },
      ['auto', ...THREE_.QUALITIES].map((q) => h('option', { value: q, selected: q === preference }, QUALITY_LABEL[q])));
    const cameraBtn = h('button', { type: 'button', class: 'btn small', 'aria-label': 'Kameraansicht wechseln' }, 'Kamera: Verfolger');    // H5/H6
    const qualityLabel = h('label', { for: 's3d-quality' }, 'Qualität');
    const phoneOffBtn = dev.kind === 'phone' ? h('button', { type: 'button', class: 'btn small', onclick: () => { store(KEY_PHONE, null); refresh(true); } }, '3D aus') : null;
    const qualityRow = h('div', { class: 's3d-more-row' });
    const morePanel = h('div', { class: 'banter-panel s3d-more-panel' });
    const moreDetails = h('details', { class: 'banter-menu s3d-more up', hidden: true },
      h('summary', { class: 'btn small', 'aria-label': 'Weitere Optionen' }, 'Mehr'), morePanel);
    moreDetails.addEventListener('toggle', () => {
      if (!moreDetails.open) for (const d of morePanel.querySelectorAll('details[open]')) d.open = false;
    });
    const tools = h('div', { class: 's3d-tools' }, qualityStatus, cameraBtn, qualityLabel, select, phoneOffBtn, moreDetails);
    box = h('div', { class: 's3d-box' }, canvas, tools);
    clear(R.root);
    const styles = h('link', { rel: 'stylesheet', href: new URL('../3d/hud.css', import.meta.url) });
    R.root.append(styles, box);
    fit();
    engine = THREE_.createEngine(canvas, { quality, autoQuality });
    startCourseView(engine, quality, viewMod, cameraBtn);       // H5/H6
    // ===== Fotos Anfang =====
    startPhotos();
    // ===== Fotos Ende =====
    startJunctions(box);                                        // H11
    startArchipelago(box);                                      // H16a
    startGhostBadge(box);                                       // H12
    startWalkSpeed(box, tools);                                 // Strecke ablaufen
    startBanter(box, tools);                                    // H13
    startKlang(tools);                                          // H15
    startBots(box, tools);                                      // Mitläufer
    startMinimap(box, tools);                                   // Minikarte
    startErg(box, tools);                                       // ERG-Knopf
    startBikeControls(tools);                                   // Rad-Bedienung
    startPlusMinus(box);                                        // großes +/−
    startTurn(tools);                                           // Umkehren (zweiseitige Wege)
    startIslandSwitch(tools);                                   // H11b (in Werkzeugleiste)
    startTreasure(box);                                         // H14
    startFullscreen(tools);                                     // Vollbild
    engine.onContextLost(() => {
      teardown();
      R.root.append(message('3D-Ansicht angehalten', h('p', null, 'Der Browser hat die Grafik freigegeben (zu wenig Speicher). Die Seite neu laden, um sie wieder zu starten.'), liveLink()));
    });
    hud = createHud(box, { showStop: false });
    paintHud = () => hud.update({
      ...ctx.snap,
      course3d: loadedCourse && (!ctx.snap?.scene3d?.course_id || loadedCourse.id === ctx.snap.scene3d.course_id) ? loadedCourse : null,
      link_status: ctx.link,
    });
    unsubHud = ctx.on(paintHud);
    paintHud();
    startToolbarAutoHide(box, tools);                           // Ausblendung der Werkzeugleiste
    const resetNestedPanels = () => {
      for (const d of [botsUi?.el, klangUi?.el, bubbleMenu?.el].filter(Boolean)) {
        d.open = false;
        const p = d.querySelector('.banter-panel');
        if (p) { p.style.left = ''; p.style.right = ''; }
      }
    };
    const syncToolbarLayout = () => {
      if (!box || !tools) return;
      const sport = ctx.snap?.sport ?? null;
      const isBike = sport === 'bike';
      const compact = isCompactBikeToolbar({ sport, width: window.innerWidth, height: window.innerHeight });
      const key = `${isBike ? '1' : '0'}:${compact ? '1' : '0'}`;
      if (key === lastLayoutKey) return;
      lastLayoutKey = key;
      box.classList.toggle('s3d-bike', isBike);
      box.classList.toggle('s3d-bike-compact', compact);
      if (compact) {
        resetNestedPanels();
        moreDetails.hidden = false;
        qualityRow.replaceChildren(qualityLabel, select);
        morePanel.replaceChildren(...[cameraBtn, qualityRow, botsUi?.el, klangUi?.el, bubbleMenu?.el, qualityStatus, phoneOffBtn].filter(Boolean));
      } else {
        moreDetails.open = false;
        resetNestedPanels();
        moreDetails.hidden = true;
        const midAnchor = walkToggle && walkToggle.parentElement === tools ? walkToggle : moreDetails;
        for (const el of [botsUi?.el, klangUi?.el, bubbleMenu?.el].filter(Boolean)) tools.insertBefore(el, midAnchor);
        for (const el of [qualityStatus, cameraBtn, qualityLabel, select, phoneOffBtn].filter(Boolean)) tools.insertBefore(el, moreDetails);
        qualityRow.remove();
      }
      fit();
    };
    syncLayout = syncToolbarLayout;
    offLayout = ctx.on(() => syncToolbarLayout());
    syncToolbarLayout();
    const paint = () => {
      if (!label || !engine) return;
      label.textContent = `${engine.fps || '–'} FPS · ${QUALITY_LABEL[engine.quality]}`;
      const hint = engine.qualityReduced ? 'Automatisch gesenkt' : '';
      if (qualityHint.textContent !== hint) qualityHint.textContent = hint;
    };
    select.addEventListener('change', () => {
      store(KEY_QUALITY, select.value);
      if (select.value === 'auto') engine.setAutoQuality(true, dev.suggestedQuality);
      else engine.setQuality(select.value);
      paint();
    });
    unsubQ = engine.onQuality(() => {
      paint();
      if (engine && engine.qualityReduced) revealToolbar();
    });
    window.addEventListener('resize', fit);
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
