// Gemeinsame Streckenauswahl für Kalender und Bibliothek.
import { api } from './api.js';
import { h, store } from './util.js';
import { savedStrength, strengthKey } from './island-mode.js';      // H11b
import {
  DEFAULT_STATE, DEFAULT_ROUTE, LOOP_KM_DEFAULT, ISLANDS, isIsland, hasNetwork, isArchipelago, islandKeyOf, defaultRouteOf, showInclineQuestion, showViewQuestion,
  stateToChoice, restoreState, serializeState,
} from './course-choice.js';      // H11c, H16b, H16a

const ROUTE_NOTES = {
  kuestenrunde: 'Einmal rund um die Insel, die Standardstrecke.',
  stadion: 'Runden auf der 400-m-Bahn im Stadion am Salzmuschelkai.',
  // H16b: Vulkaninsel
  aschenkueste: 'Einmal rund um die Vulkaninsel, fast eben, die Standardstrecke.',
  lavafeldweg: 'Durch das Lavafeld Schwarzfurt auf dem unteren Hang, leicht wellig.',
  serpentinen: 'Serpentinen zum Kraterrand (bis ca. 10 %), kurz am Krater entlang, auf der anderen Seite hinunter.',
  kraterrunde: 'Wie die Serpentinen, aber einmal ganz um den Krater herum (Grog-Brauerei).',
  grosse_vulkanrunde: 'Lavafeld und Kraterrunde: alles, was die Vulkaninsel hat.',
  // Lagunen-Atoll
  ringrunde: 'Einmal rund um die Lagune auf dem Atollring, fast eben, die Standardstrecke.',
  stegpfad: 'Über die Lagune: Holzsteg auf Pfählen zum Stelzenhain mit den Pfahlhütten und weiter zum anderen Ufer.',
  sandbankschleife: 'Über einen Steg zur Seeschwalbenbank, am Ufer der Sandbank entlang und zurück auf den Ring.',
  grosse_lagunenrunde: 'Sandbank und Stegpfad: das Beste des Atolls in einer Runde.',
  bruecke_atoll: 'Kurz an der Westküste, dann über die Brücke zum Lagunen-Atoll; dort geht es auf der Insel weiter.',
  atoll_huepfer: 'Klaus Island, über die Brücke zum Atoll, einmal rund um die Lagune und über die Brücke zurück.',
  bruecke_klaus_island: 'Kurz am Perlmuttkai, dann über die Brücke nach Klaus Island; dort geht es auf der Insel weiter.',
  atoll_huepfer_atoll: 'Lagunen-Atoll, über die Brücke nach Klaus Island, einmal rund um Klaus Island und über die Brücke zurück.',
  // Nebelinsel
  nebelkueste: 'Einmal rund um die Nebelinsel bei Nacht und Nebel, sanft wellig, die Standardstrecke.',
  gluehwuermchenwald: 'Durch den Nebelwald mit Glühwürmchen, über die Lichtung zur verlassenen Mooskapelle und zurück zur Küste.',
  leuchtfeuerschleife: 'Hinauf zum Leuchtfeuer auf der Irrlichthöhe und auf der anderen Seite wieder hinunter.',
  grosse_nebelrunde: 'Glühwürmchenwald und Leuchtfeuer: alles, was die Nebelinsel hat.',
  nebelboot: 'Ab dem Hafen die Küste von Klaus Island entlang (Überfahrt erst nach rund 8,2 km), dann mit dem Nebelboot zur Nebelinsel. Früher geht es mit „Nebelboot ab Wrackstrand“.',
  nebel_huepfer: 'Ab dem Hafen von Klaus Island (Überfahrt erst nach rund 8,2 km), mit dem Nebelboot zur Nebelinsel, einmal rund um die Nebelinsel und zurück.',
  nebelboot_wrackstrand: 'Start am Wrackstrand von Klaus Island (Südküste): nach rund 500 m das Nebelboot zur Nebelinsel; dort geht es auf der Insel weiter.',
  nebel_huepfer_wrackstrand: 'Start am Wrackstrand, nach rund 500 m mit dem Nebelboot zur Nebelinsel, einmal rund um die Nebelinsel und zurück nach Klaus Island.',
  nebelboot_klaus_island: 'Kurz am Laternenkai, dann mit dem Nebelboot nach Klaus Island; dort geht es auf der Insel weiter.',
  nebel_huepfer_nebel: 'Nebelinsel, mit dem Nebelboot nach Klaus Island, einmal rund um Klaus Island und zurück.',
  // H16a: Archipel-Routen
  faehre_vulkaninsel: 'Kurz an der Küste, dann mit dem Speedboot zur Vulkaninsel; dort geht es auf der Insel weiter.',
  inselhuepfer: 'Klaus Island, mit der Fähre zur Vulkaninsel, einmal rund um die Vulkaninsel und mit der Fähre zurück.',
  faehre_klaus_island: 'Kurz an der Aschenküste, dann mit dem Speedboot nach Klaus Island; dort geht es auf der Insel weiter.',
  inselhuepfer_vulkan: 'Vulkaninsel, mit der Fähre nach Klaus Island, einmal rund um Klaus Island und mit der Fähre zurück.',
};

// Name mit Länge: „Dorfrunde – 10,0 km“, „Stadion (400-m-Bahn) – 400 m“ (Namen mit Längenangabe bleiben, wie sie sind)
function routeLabel(r) {
  if (/\d\s*km/.test(r.name)) return r.name;
  const len = r.length_m < 1000 ? `${Math.round(r.length_m)} m` : `${(r.length_m / 1000).toFixed(1).replace('.', ',')} km`;
  return `${r.name} – ${len}`;
}

// Auswahl der 3D-Strecke beim Laden in drei Fragen (H11c): Strecke, Steigung, Darstellung. Die Abbildung auf die API
// steht in course-choice.js. Nur Anzeige auf der Seite „Strecke 3D“ (außer „aus dem Gelände der Insel“, H11b); die Wahl
// wird je Nutzer im Browser gemerkt.
// opts (Strecke ablaufen): idPrefix (eigene Element-IDs), storagePrefix (eigener Merker im Browser), courseWalk (nur Inseln
// und Archipel, Steigung fest „aus dem Gelände“, Darstellung fest Kulisse, nur der Stärke-Regler bleibt)
export function createCourseChooser(getUser, onCatalog, opts = {}) {
  const ID = opts.idPrefix || 'course3d', STORE = opts.storagePrefix || 'myrun.course3d';
  const walk = opts.courseWalk === true;
  const getSport = opts.getSport || (() => 'run');
  const isBike = () => getSport() === 'bike';
  let st = { ...DEFAULT_STATE, ...(walk ? { incline: 'terrain', view: 'scenery' } : {}) };
  let catalogState = 'pending'; // pending | ready | error
  let generators = null;       // null: noch unbekannt oder nicht erreichbar
  let routesByIsland = null;   // Routen der Wegenetze je Insel (Schlüssel wie `course`: island | vulkaninsel)
  let archRoutes = {};         // H16a: Archipel-Routen je Startinsel (Schlüssel island | vulkaninsel)
  // Routen der Wahl: Inselrouten, beim Archipel zusätzlich die Archipel-Routen der Startinsel
  const routesOf = (course, start = 'island') => (isArchipelago(course)
    ? [...(routesByIsland?.[start] || []), ...(archRoutes[start] || [])] : routesByIsland?.[course] || []);
  const supportsLoop = () => generators?.includes('loop_adapted') === true;
  const key = () => `${STORE}.${getUser()}`;
  const routeKey = () => `${STORE}_route.${getUser()}`;
  const cards = [];            // { input, label, group, value }

  // eine anklickbare Karte (Einfachauswahl) mit Titel und einer Erklärzeile
  function card(group, value, title, text, extra) {
    const input = h('input', { type: 'radio', name: `${ID}-${group}`, value, id: `${ID}-${group}-${value}` });
    const label = h('label', { class: 'choice-card', for: input.id }, input,
      h('span', { class: 'choice-text' }, h('strong', null, title), h('span', { class: 'muted' }, text)));
    cards.push({ input, label, group, value });
    input.addEventListener('change', () => {
      st = { ...st, [group]: value };
      if (group === 'course') { if (hasNetwork(value)) st.route = defaultRouteOf(value, st.start); fillRoutes(); }
      sync(); save();
    });
    return { label, input, extra };
  }
  const group = (name, ...kids) => h('div', { class: 'choice-cards', role: 'radiogroup', 'aria-label': name }, ...kids);

  // 1. Strecke
  const routeSelect = h('select', { id: `${ID}-route` }, h('option', { value: DEFAULT_ROUTE }, 'Küstenrunde 10 km'));
  const routeNote = h('p', { class: 'muted choice-note' });
  // H16a: Startinsel beim Klaus-Archipel
  const startSelect = h('select', { id: `${ID}-start` }, h('option', { value: 'island' }, 'Klaus Island'), h('option', { value: 'vulkaninsel' }, 'Vulkaninsel'), h('option', { value: 'lagunen_atoll' }, 'Lagunen-Atoll'), h('option', { value: 'nebelinsel' }, 'Nebelinsel'));
  const startRow = h('div', { class: 'choice-sub' }, h('label', { for: `${ID}-start` }, 'Startinsel'), startSelect);
  const routeRow = h('div', { class: 'choice-sub' }, h('label', { for: `${ID}-route` }, 'Route'), routeSelect, routeNote);
  const loopBox = h('input', { type: 'checkbox', id: `${ID}-loop` });
  const loopKm = h('input', { id: `${ID}-km`, type: 'number', min: '1', max: '50', step: '0.5', value: String(LOOP_KM_DEFAULT), class: 'num' });
  const loopNote = h('span', { class: 'muted' });
  const loopRow = h('div', { class: 'choice-sub' },
    h('label', { class: 'inline', for: `${ID}-loop` }, loopBox, ' als Runde von '), loopKm, ' km', loopNote);
  const cIsland = card('course', 'island', 'Klaus Island', 'Die Insel mit Küste, Dorf, Leuchtturm und Stadion; du wählst eine Route.');
  const cVolcano = card('course', 'vulkaninsel', 'Vulkaninsel', 'Serpentinen zum Kraterrand, Lavafeld und Grog-Brauerei: steile Anstiege für Bergintervalle.');
  const cLagoon = card('course', 'lagunen_atoll', 'Lagunen-Atoll', 'Ring um eine türkise Lagune mit Holzstegen, Sandbänken und Delfinen: fast eben, ideal für Erholungsläufe.');
  const cFog = card('course', 'nebelinsel', 'Nebelinsel', 'Nacht, Nebel und Glühwürmchen: Leuchtfeuer, Mooskapelle und Geisterschiff, sanft wellig für ruhige lange Läufe.');
  const cWorkout = card('course', 'workout', 'Workout-Strecke', 'Die Hügel folgen dem Workout; die Strecke entsteht aus dem Training.');
  const cArch = card('course', 'archipel', 'Klaus-Archipel', 'Klaus Island, Vulkaninsel, Lagunen-Atoll und Nebelinsel: an der Kreuzung abbiegen, mit dem Speedboot, über die Brücke oder mit dem Nebelboot übersetzen und auf der anderen Insel weiterlaufen.');
  const cNone = card('course', 'none', 'Keine 3D-Strecke', 'Nur die Live-Seite, ohne Streckenansicht.');
  const q1 = h('fieldset', { class: 'choice-q' }, h('legend', null, '1  Strecke'),
    group('Strecke', cIsland.label, cVolcano.label, cLagoon.label, cFog.label, cArch.label, cWorkout.label, cNone.label), startRow, routeRow, loopRow);

  // 2. Steigung (nur Inseln)
  const strengthInput = h('input', { id: `${ID}-strength`, type: 'range', min: '0', max: '100', step: '5', value: '100' });
  const strengthOut = h('output', { class: 'num', for: `${ID}-strength` }, '100 %');
  const strengthRow = h('label', { class: 'choice-sub', for: `${ID}-strength` }, 'Gelände-Steigung 0–100 % ', strengthInput, ' ', strengthOut);
  const cInclWork = card('incline', 'workout', 'aus dem Workout', 'Die Steigung kommt aus dem Training; die Insel ist Kulisse.');
  const cInclTerr = card('incline', 'terrain', 'aus dem Gelände der Insel', 'Die Insel bestimmt die Steigung (bergab 0 %), das Tempo bleibt aus dem Workout.');
  const q2 = h('fieldset', { class: 'choice-q' }, h('legend', null, '2  Steigung'),
    group('Steigung', cInclWork.label, cInclTerr.label), strengthRow);

  // 3. Darstellung (nur Inseln mit Steigung aus dem Workout)
  const cViewFix = card('view', 'scenery', 'feste Kulisse', 'Feste Hügel der Insel.');
  const cViewFol = card('view', 'follow', 'Weg folgt Band', 'Die Weghöhe folgt der echten Bandsteigung.');
  const q3 = h('fieldset', { class: 'choice-q' }, h('legend', null, '3  Darstellung'), group('Darstellung', cViewFix.label, cViewFol.label));

  const noteEl = h('p', { class: 'muted' });
  const box = h('div', { class: 'card course3d-choice' }, h('h3', null, walk ? 'Strecke' : '3D-Strecke'), q1, ...(walk ? [q2] : [q2, q3]), noteEl);
  if (walk) {       // Strecke ablaufen: nur Inseln und Archipel; Steigung fest aus dem Gelände (nur der Stärke-Regler)
    for (const c of [cWorkout, cNone, cInclWork, cInclTerr]) c.label.classList.add('hidden');
    q2.querySelector('legend').textContent = '2  Stärke der Gelände-Steigung';
  }

  function sync() {
    const bike = isBike();
    cLagoon.label.querySelector('.muted').textContent = bike ? 'Ring um eine türkise Lagune mit Holzstegen, Sandbänken und Delfinen: fast eben, ideal für Erholungsfahrten.' : 'Ring um eine türkise Lagune mit Holzstegen, Sandbänken und Delfinen: fast eben, ideal für Erholungsläufe.';
    cFog.label.querySelector('.muted').textContent = bike ? 'Nacht, Nebel und Glühwürmchen: Leuchtfeuer, Mooskapelle und Geisterschiff, sanft wellig für ruhige lange Fahrten.' : 'Nacht, Nebel und Glühwürmchen: Leuchtfeuer, Mooskapelle und Geisterschiff, sanft wellig für ruhige lange Läufe.';
    cArch.label.querySelector('.muted').textContent = `Klaus Island, Vulkaninsel, Lagunen-Atoll und Nebelinsel: an der Kreuzung abbiegen, mit dem Speedboot, über die Brücke oder mit dem Nebelboot übersetzen und auf der anderen Insel ${bike ? 'weiterfahren' : 'weiterlaufen'}.`;
    for (const c of cards) {
      const on = st[c.group] === c.value;
      c.input.checked = on;
      c.label.classList.toggle('sel', on);
    }
    const loopOk = supportsLoop();
    loopBox.disabled = !loopOk && !st.loop;
    loopNote.textContent = loopOk ? '' : ' – noch nicht verfügbar';
    loopBox.checked = st.loop;
    loopKm.hidden = !loopBox.checked;
    loopKm.disabled = !loopBox.checked;
    loopKm.value = String(st.loop_km);
    routeRow.hidden = !hasNetwork(st.course);
    startRow.hidden = !isArchipelago(st.course);
    startSelect.value = isIsland(st.start) ? st.start : 'island';
    loopRow.hidden = st.course !== 'workout';
    q2.hidden = bike || !showInclineQuestion(st);
    q3.hidden = walk || bike || !showViewQuestion(st);
    strengthRow.hidden = bike || st.incline !== 'terrain';
    if (bike) {
      noteEl.textContent = walk
        ? 'Die Steigung der gewählten Route wirkt im Steigungsmodus über die Gangschaltung. Im ERG-Modus steuerst du die Zielleistung direkt in Watt.'
        : 'Anzeige auf der Seite Strecke 3D. Die Rolle steuert im ERG-Modus die Zielleistung; im Steigungsmodus folgt sie dem Gelände über die Gangschaltung.';
    } else {
      noteEl.textContent = walk
        ? 'Die Steigung kommt aus dem Gelände der Route (bergab 0 %, nur bei laufendem Band, mit Begrenzung). Das Band startest du mit „Start“, das Tempo stellst du per App oder an der Konsole ein.'
        : 'Anzeige auf der Seite Strecke 3D. Die Steuerung des Laufbands bleibt unverändert, außer bei „aus dem Gelände der Insel“ (Steigung wie bisher begrenzt und nur bei laufendem Band).';
    }
    const routes = routesOf(st.course, st.start), r = routes.find((x) => x.id === st.route);
    routeNote.textContent = ROUTE_NOTES[st.route] || (r ? `${routeLabel(r)}.` : '');
    routeSelect.value = st.route;
  }
  const FALLBACK_ROUTES = { island: [{ id: DEFAULT_ROUTE, name: 'Küstenrunde 10 km', length_m: 10000 }],
    vulkaninsel: [{ id: ISLANDS.vulkaninsel.route, name: 'Aschenküste 7 km', length_m: 7000 }],
    lagunen_atoll: [{ id: ISLANDS.lagunen_atoll.route, name: 'Atollring 7 km', length_m: 7000 }],
    nebelinsel: [{ id: ISLANDS.nebelinsel.route, name: 'Nebelküste 9 km', length_m: 9000 }] };
  // Routenliste der gewählten Insel einsetzen; eine Route der anderen Insel wird zur Standardroute dieser Insel
  function fillRoutes() {
    if (!hasNetwork(st.course)) return;
    const routes = routesOf(st.course, st.start), list = routes.length ? routes : FALLBACK_ROUTES[islandKeyOf(st)];
    const options = list.map((r) => h('option', { value: r.id }, routeLabel(r)));
    if (!list.some((r) => r.id === st.route)) {
      options.push(h('option', { value: st.route }, `${st.route} (gespeichert)`));
    }
    routeSelect.replaceChildren(...options);
  }
  function save() { store(key(), serializeState(st)); }
  function restore() {
    let saved = null;
    try { saved = JSON.parse(store(key()) || 'null'); } catch (e) { saved = null; }
    st = restoreState(saved, store(routeKey()) || '');
    if (walk) st = { ...st, incline: 'terrain', view: 'scenery', loop: false, course: hasNetwork(st.course) ? st.course : 'island',
      route: hasNetwork(st.course) ? st.route : DEFAULT_ROUTE };
    fillRoutes();
    strengthInput.value = String(savedStrength(getUser()));
    strengthOut.textContent = `${strengthInput.value} %`;
    sync();
  }
  startSelect.addEventListener('change', () => { st = { ...st, start: startSelect.value, route: defaultRouteOf(st.course, startSelect.value) }; fillRoutes(); sync(); save(); });      // H16a
  routeSelect.addEventListener('change', () => { st = { ...st, route: routeSelect.value }; sync(); save(); });
  loopBox.addEventListener('change', () => { st = { ...st, loop: loopBox.checked }; sync(); save(); });
  loopKm.addEventListener('change', () => { const v = Number(loopKm.value); if (Number.isFinite(v) && v > 0) st = { ...st, loop_km: v }; sync(); save(); });
  strengthInput.addEventListener('input', () => { strengthOut.textContent = `${strengthInput.value} %`; });
  strengthInput.addEventListener('change', () => store(strengthKey(getUser()), strengthInput.value));
  api.courses3d().then((res) => {
    catalogState = 'ready';
    generators = res.generators || [];
    routesByIsland = {};
    for (const [key, island] of Object.entries(ISLANDS)) {
      routesByIsland[key] = ((res.courses || []).find((c) => c.id === island.id) || {}).routes || [];
    }
    for (const a of res.archipelagos || []) for (const i of a.islands || []) archRoutes[Object.keys(ISLANDS).find((k) => ISLANDS[k].id === i.island) || 'island'] = i.archipelago_routes || [];      // H16a
    fillRoutes();
    sync();
    onCatalog();
  }).catch(() => { catalogState = 'error'; generators = null; sync(); onCatalog(); });
  sync();
  return {
    box, restore,
    snapshot() { return { state: { v: 2, ...st }, strength: Number(strengthInput.value) }; },
    applySnapshot(value) {
      if (!value || typeof value !== 'object') return;
      st = restoreState(value.state, '');
      if (walk) st = { ...st, incline: 'terrain', view: 'scenery', loop: false, course: hasNetwork(st.course) ? st.course : 'island' };
      const strength = Number(value.strength);
      if (Number.isFinite(strength) && strength >= 0 && strength <= 100) strengthInput.value = String(strength);
      strengthOut.textContent = `${strengthInput.value} %`;
      fillRoutes(); sync();
    },
    unavailableReason() {
      if (hasNetwork(st.course) && st.route !== defaultRouteOf(st.course, st.start)) {
        if (catalogState === 'pending') return 'Streckenkatalog wird geladen …';
        if (catalogState === 'error') return 'Streckenkatalog nicht erreichbar. Bitte Seite erneut laden oder die Standardroute wählen.';
        if (!routesOf(st.course, st.start).some((route) => route.id === st.route)) return 'Die gespeicherte Route ist nicht verfügbar. Bitte eine andere Route wählen.';
      }
      if (st.course === 'workout' && st.loop && !supportsLoop()) {
        return catalogState === 'pending' ? 'Streckenkatalog wird geladen …' : 'Die gespeicherte Runde ist nicht verfügbar. Bitte die Runde abwählen oder eine andere Strecke wählen.';
      }
      return '';
    },
    choice() {
      const effective = !walk && isBike() ? { ...st, incline: 'workout', view: 'scenery' } : st;
      return stateToChoice(effective, Number(strengthInput.value));
    },
    refreshSport: () => sync(),
  };
}
