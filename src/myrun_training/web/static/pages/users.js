// Nutzerverwaltung: anlegen, bearbeiten (Paces „m:ss“), löschen. Garmin: nur Einstellungen und Anmeldung (das Passwort
// wird nie gespeichert, hier nur kurz im Formular gehalten und nach dem Absenden sofort geleert).
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear, parseNum, dateTime } from '../util.js';
import { courseSketch } from '../course-map.js';
import { createFigurePreview } from '../3d/figure-preview.js';

const REFS = [['mile', '1 Meile'], ['5k', '5 km'], ['10k', '10 km (Pflicht)'], ['half', 'Halbmarathon'], ['marathon', 'Marathon']];

export function mount(view) {
  const list = h('div'), form = h('div');
  const styles = h('link', { rel: 'stylesheet', href: new URL('../3d/figure-preview.css', import.meta.url) });
  view.append(styles, h('h1', null, 'Nutzer'), list, h('h2', null, 'Profil'), form);
  let editToken = 0, editing = null, figurePreview = null;

  function closeForm() {
    ++editToken;
    editing = null;
    figurePreview?.destroy();
    figurePreview = null;
    clear(form);
  }

  async function refresh() {
    let users = [];
    try { users = await api.users(); } catch (e) { if (list.isConnected) ctx.notify(e.message, 'error'); }
    if (!list.isConnected) return;
    clear(list);
    if (!users.length) list.append(h('p', { class: 'muted' }, 'Noch kein Nutzer. Unten anlegen.'));
    for (const u of users) {
      const hrs = u.hr_sensor && u.hr_sensor.paired ? h('div', { class: 'muted' }, `HF-Gurt: ${u.hr_sensor.name || 'gekoppelt'}`) : null;
      list.append(h('div', { class: 'card' }, h('strong', null, u.name), h('span', { class: 'muted' }, `  (${u.id})`), h('br'),
        h('span', { class: 'num muted' }, Object.entries(u.ref_paces || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')), hrs,
        h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button', onclick: () => edit(u.id) }, 'Bearbeiten'),
          h('button', { class: 'btn small danger', type: 'button', onclick: async () => {
            if (!confirm(`Nutzer „${u.name}“ löschen? Die Historie bleibt auf dem Pi erhalten, wird aber nicht mehr angezeigt.`)) return;
            try {
              await api.userDelete(u.id);
              if (editing === u.id) closeForm();
              ctx.notify('Nutzer gelöscht.', 'ok');
              await refresh();
            } catch (e) { ctx.notify(e.message, 'error'); }
          } }, 'Löschen'))));
    }
    list.append(h('button', { class: 'btn primary', type: 'button', onclick: () => edit(null) }, 'Neuer Nutzer'));
  }

  async function edit(id) {
    closeForm();
    const token = editToken;
    editing = id;
    let u = { id: '', name: '', ref_paces: {}, max_speed_kmh: null, max_incline_pct: null, hr_max: null, ftp_w: null, weight_kg: null };
    if (id) {
      try { u = await api.user(id); }
      catch (e) { if (token === editToken && form.isConnected) ctx.notify(e.message, 'error'); return; }
    }
    if (token !== editToken || !form.isConnected) return;
    const f = {
      id: h('input', { type: 'text', value: u.id, disabled: !!id, autocomplete: 'off', placeholder: 'kleinbuchstaben, z. B. laeufer-a' }),
      name: h('input', { type: 'text', value: u.name, autocomplete: 'off' }),
      maxv: h('input', { type: 'text', inputmode: 'decimal', value: u.max_speed_kmh == null ? '' : String(u.max_speed_kmh).replace('.', ','), placeholder: 'leer = globale Grenze' }),
      maxi: h('input', { type: 'text', inputmode: 'decimal', value: u.max_incline_pct == null ? '' : String(u.max_incline_pct).replace('.', ','), placeholder: 'leer = globale Grenze' }),
      hrmax: h('input', { type: 'text', inputmode: 'numeric', value: u.hr_max == null ? '' : String(u.hr_max), placeholder: 'optional' }),
      ftp: h('input', { id: 'user-ftp-w', type: 'number', min: '1', max: '2000', step: '1', value: u.ftp_w == null ? '' : String(u.ftp_w), placeholder: 'leer = nicht gesetzt' }),
      weight: h('input', { id: 'user-weight-kg', type: 'number', min: '20', max: '300', step: '0.5', value: u.weight_kg == null ? '' : String(u.weight_kg), placeholder: 'leer = nicht gesetzt' }),
    };
    const pf = {};
    for (const [k] of REFS) pf[k] = h('input', { type: 'text', inputmode: 'numeric', value: (u.ref_paces || {})[k] || '', placeholder: 'm:ss', autocomplete: 'off' });
    const L = (t, el) => h('div', null, h('label', null, t), el);
    const bikeBox = h('div', { class: 'card' },
      h('h3', null, 'Radfahren (Rolle)'),
      h('div', null,
        h('label', { for: 'user-ftp-w' }, 'FTP (W)'), f.ftp,
        h('p', { class: 'muted' }, 'Schwellenleistung in Watt – Grundlage für Workouts in % FTP.')),
      h('div', null,
        h('label', { for: 'user-weight-kg' }, 'Gewicht (kg)'), f.weight,
        h('p', { class: 'muted' }, 'Fahrergewicht für die Berechnung der virtuellen Geschwindigkeit auf der Insel (Standard 75 kg).')));
    const hrBox = id ? hrSection(u) : h('div', { class: 'card' }, h('h3', null, 'HF-Gurt'),
      h('p', { class: 'muted' }, 'Ein Brustgurt kann nach dem Speichern des Nutzers gekoppelt werden.'));
    const garminBox = id ? garminSection(u) : h('div', { class: 'card' }, h('h3', null, 'Garmin Connect'),
      h('p', { class: 'muted' }, 'Garmin kann nach dem Speichern des Nutzers eingerichtet werden.'));
    const stravaBox = id ? stravaSection(u) : h('div', { class: 'card' }, h('h3', null, 'Strava'),
      h('p', { class: 'muted' }, 'Strava kann nach dem Speichern des Nutzers eingerichtet werden.'));
    const vc = u.virtual_course || { enabled: false, course: 'klaus_island', start_offset_m: 0 };
    const courseBox = courseSection(vc);
    const photoBox = photoSection(u.photos || { enabled: true, max_count: 12, upload_garmin: true });
    const auto3d = h('input', { type: 'checkbox', id: 'auto-3d-on-start', checked: u.auto_3d_on_start === true });
    const displayBox = h('div', { class: 'card' }, h('h3', null, 'Anzeige'),
      h('label', { class: 'switch', for: 'auto-3d-on-start' }, auto3d, h('span', null, 'Beim Trainingsstart automatisch zur 3D-Ansicht')),
      h('p', { class: 'muted' }, 'Sobald ein Training mit 3D-Kurs läuft, öffnet sich einmal die 3D-Ansicht (nicht nach einer Pause, nur auf der Live- bzw. Trainingsseite). Reine Anzeige; die STOP-Leiste bleibt sichtbar.'));
    const al = u.auto_lap || { enabled: false, run_km: 1, bike_km: 5 };
    const lapOn = h('input', { type: 'checkbox', id: 'auto-lap-enabled', checked: al.enabled === true });
    const lapRun = h('input', { type: 'number', id: 'auto-lap-run-km', min: '0.2', max: '10', step: '0.1', value: String(al.run_km ?? 1) });
    const lapBike = h('input', { type: 'number', id: 'auto-lap-bike-km', min: '1', max: '50', step: '0.1', value: String(al.bike_km ?? 5) });
    const lapBox = h('div', { class: 'card' }, h('h3', null, 'Auto-Lap'),
      h('label', { class: 'switch', for: 'auto-lap-enabled' }, lapOn, h('span', null, 'Auto-Lap beim freien Training')),
      h('div', { class: 'grid2' }, L('Laufen (km)', lapRun), L('Rad (km)', lapBike)),
      h('p', { class: 'muted' }, 'Gilt nur ohne Workout („Strecke ablaufen“ / „Freies Fahren“): nach jeweils so vielen Kilometern beginnt automatisch eine neue Runde (auch in der Garmin-Aktivität). Im Workout sind die Runden die Workout-Schritte.'));
    const preview = createFigurePreview(u.avatar);
    figurePreview = preview;
    form.append(h('div', { class: 'card' },
      L('Kennung (a–z, 0–9, _ -)', f.id), L('Name', f.name), preview.el,
      h('h3', null, 'Referenz-Paces (min/km, „m:ss“)'),
      h('div', { class: 'grid2' }, REFS.map(([k, t]) => L(t, pf[k]))),
      h('h3', null, 'Persönliche Grenzen (nur strenger als global)'),
      h('div', { class: 'grid2' }, L('Höchsttempo km/h', f.maxv), L('Höchststeigung %', f.maxi)),
      L('Maximalpuls (optional, für die Zonen)', f.hrmax),
      bikeBox,
      hrBox, garminBox, stravaBox, courseBox.el, photoBox.el, lapBox, displayBox,
      h('div', { class: 'row' }, h('button', { class: 'btn go', type: 'button', onclick: save }, 'Speichern'),
        h('button', { class: 'btn', type: 'button', onclick: closeForm }, 'Abbrechen'))));
    f.name.scrollIntoView?.({ block: 'center' });

    async function save() {
      const paces = {};
      for (const [k] of REFS) if (pf[k].value.trim()) paces[k] = pf[k].value.trim();
      const numOrNull = (el, what) => {
        if (el.validity?.badInput) throw new Error(`${what}: Zahl erwartet`);
        const v = parseNum(el.value);
        if (Number.isNaN(v)) throw new Error(`${what}: Zahl erwartet`);
        return v;
      };
      try {
        const body = { ...u, id: id || f.id.value.trim(), name: f.name.value.trim(), ref_paces: paces,
          max_speed_kmh: numOrNull(f.maxv, 'Höchsttempo'), max_incline_pct: numOrNull(f.maxi, 'Höchststeigung'),
          hr_max: f.hrmax.value.trim() ? Math.round(numOrNull(f.hrmax, 'Maximalpuls')) : null,
          ftp_w: numOrNull(f.ftp, 'FTP (W)'), weight_kg: numOrNull(f.weight, 'Gewicht (kg)'),
          virtual_course: courseBox.value(), photos: photoBox.value(), avatar: preview.value(), auto_3d_on_start: auto3d.checked,
          auto_lap: { enabled: lapOn.checked, run_km: numOrNull(lapRun, 'Auto-Lap Laufen'), bike_km: numOrNull(lapBike, 'Auto-Lap Rad') } };
        delete body.ref_paces_s_per_km; delete body.ref_speeds_kmh;
        if (id) await api.userSave(id, body); else await api.userCreate(body);
        ctx.notify('Nutzer gespeichert.', 'ok');
        if (token === editToken) closeForm();
        await refresh();
      } catch (e) { ctx.notify(e.message, 'error'); }
    }
  }

  // Rückkehr vom Strava-Callback: Hinweis anzeigen und die Adresse bereinigen
  try {
    const sp = new URLSearchParams(location.search).get('strava');
    if (sp) {
      ctx.notify(sp === 'ok' ? 'Mit Strava verbunden.' : 'Strava-Verbindung abgebrochen.', sp === 'ok' ? 'ok' : 'info');
      history.replaceState(null, '', location.pathname + location.hash);
    }
  } catch (e) { /* nur Hinweis */ }
  void refresh();
  return { destroy: closeForm };
}

// HF-Gurt koppeln: suchen -> Liste -> auswählen (wird am Profil gemerkt) oder entfernen. Nur Anzeige/Aufzeichnung.
// Während eines Trainings sucht der Pi nicht (die Suche könnte die Laufband-Verbindung stören): der Server antwortet dann mit 409.
function hrSection(u) {
  const box = h('div', { class: 'card hrbox' });
  let devices = null, scanning = false;

  async function scan() {
    scanning = true; devices = null; paint();
    try { devices = await api.hrScan(); } catch (e) { ctx.notify(e.message, 'error'); } finally { scanning = false; paint(); }
  }
  async function choose(d) {
    try {
      const r = await api.hrPair(u.id, { address: d.address, name: d.name || '' });
      u.hr_sensor = r.hr_sensor;      // das offene Formular behält den neuen Gurt beim Speichern
      devices = null;
      ctx.notify(`HF-Gurt „${d.name || 'ohne Namen'}“ gespeichert.`, 'ok');
    } catch (e) { ctx.notify(e.message, 'error'); }
    paint();
  }
  async function remove() {
    try { const r = await api.hrUnpair(u.id); u.hr_sensor = r.hr_sensor; ctx.notify('HF-Gurt entfernt.', 'ok'); } catch (e) { ctx.notify(e.message, 'error'); }
    paint();
  }

  function paint() {
    clear(box);
    const sensor = u.hr_sensor || {};
    box.append(h('h3', null, 'HF-Gurt'));
    if (sensor.address) {
      box.append(h('p', null, h('strong', null, sensor.name || 'Gurt ohne Namen'), ' – hinterlegt'),
        h('p', { class: 'muted' }, 'Der Gurt verbindet sich automatisch, sobald ein Training geladen wird.'));
    } else box.append(h('p', { class: 'muted' }, 'Kein Gurt gekoppelt.'));
    box.append(h('div', { class: 'row' },
      h('button', { class: 'btn primary', type: 'button', disabled: scanning, onclick: scan },
        scanning ? 'Suche läuft (ca. 10 s) …' : sensor.address ? 'Anderen Gurt suchen' : 'HF-Gurt koppeln'),
      sensor.address ? h('button', { class: 'btn danger', type: 'button', disabled: scanning, onclick: remove }, 'Entfernen') : null));
    if (scanning) box.append(h('p', { class: 'muted' }, 'Gurt anlegen bzw. die Kontaktflächen befeuchten, damit er sendet.'));
    if (devices) {
      if (!devices.length) box.append(h('p', { class: 'muted' }, 'Kein HF-Gurt gefunden. Gurt anlegen/befeuchten, andere Apps trennen, dann erneut suchen.'));
      for (const d of devices) {
        box.append(h('div', { class: 'row hrdev' },
          h('div', { class: 'grow' }, h('strong', null, d.name || 'Unbenanntes Gerät'), h('div', { class: 'muted num' }, `${d.address} · Signal ${d.rssi == null ? '–' : d.rssi + ' dBm'}`)),
          h('button', { class: 'btn go small', type: 'button', onclick: () => choose(d) }, 'Auswählen')));
      }
    }
  }
  paint();
  return box;
}

// Garmin Connect: Gerät und Auto-Upload einstellen, anmelden (E-Mail + Passwort, bei Bedarf MFA-Code), abmelden.
// Der Server speichert nur das Token. Passwort und E-Mail verbleiben nicht im Formular und nicht im Browser-Speicher.
const CATEGORY = { multisport_watch: 'Uhren', bike_computer: 'Radcomputer', trainer: 'Trainer-Apps', other: 'Weitere' };

function garminSection(u) {
  const box = h('div', { class: 'card garminbox' });
  const f = {
    email: h('input', { type: 'email', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', placeholder: 'E-Mail-Adresse', 'aria-label': 'Garmin-E-Mail' }),
    password: h('input', { type: 'password', autocomplete: 'new-password', placeholder: 'Passwort', 'aria-label': 'Garmin-Passwort' }),
    code: h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'one-time-code', placeholder: 'MFA-Code', 'aria-label': 'MFA-Code' }),
    device: h('select', { 'aria-label': 'Garmin-Gerät' }),
    serial: h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', placeholder: 'automatisch', 'aria-label': 'Seriennummer' }),
    auto: h('input', { type: 'checkbox', id: 'garmin-auto' }),
    images: h('input', { type: 'checkbox', id: 'garmin-images' }),
  };
  let st = null, devices = null, devErr = '', mfaId = null, busy = false;

  async function load() {
    try { st = await api.garmin(u.id); } catch (e) { ctx.notify(e.message, 'error'); }
    try { devices = (await api.garminDevices()).devices; devErr = ''; } catch (e) { devices = null; devErr = e.message; }
    if (st) { f.serial.value = st.serial_number == null ? '' : String(st.serial_number); f.auto.checked = !!st.upload_enabled; f.images.checked = st.upload_images !== false; }
    paint();
  }
  async function act(fn, ok) {
    if (busy) return;
    busy = true; paint();
    try { await fn(); if (ok) ctx.notify(ok, 'ok'); } catch (e) { ctx.notify(e.message, 'error'); } finally { busy = false; await load(); }
  }
  const save = () => act(async () => {
    const t = f.serial.value.trim();
    if (t && !/^\d{10}$/.test(t)) throw new Error('Seriennummer: 10 Ziffern (1000000000 bis 4294967295) oder leer');
    st = await api.garminSave(u.id, { upload_enabled: f.auto.checked, upload_images: f.images.checked, device: f.device.value, serial_number: t ? Number(t) : null });
  }, 'Garmin-Einstellungen gespeichert.');
  const login = () => act(async () => {
    const email = f.email.value.trim(), password = f.password.value;
    f.password.value = '';                       // sofort leeren: das Passwort bleibt nicht im Formular
    if (!email || !password) throw new Error('E-Mail und Passwort eingeben');
    const r = await api.garminLogin(u.id, { email, password });
    f.email.value = '';
    if (r.state === 'needs_mfa') { mfaId = r.mfa_id; ctx.notify('Garmin verlangt einen MFA-Code (E-Mail/App).', 'info'); } else { mfaId = null; }
  }, null);
  const mfa = () => act(async () => {
    const code = f.code.value.trim();
    f.code.value = '';
    await api.garminMfa(u.id, { mfa_id: mfaId, code });
    mfaId = null;
  }, 'Bei Garmin angemeldet (nur das Token wurde gespeichert).');
  const logout = () => act(async () => {
    if (!confirm('Garmin-Token löschen? Danach ist eine neue Anmeldung nötig.')) return;
    await api.garminLogout(u.id); mfaId = null;
  }, null);

  function deviceOptions() {
    clear(f.device);
    const cur = st ? st.device : '';
    const def = devices && devices.find((d) => d.id === '4315');
    f.device.append(h('option', { value: '' }, `Standard${def ? ' (' + def.name + ')' : ''}`));
    if (devices) {
      const groups = {};
      for (const d of devices) (groups[d.category] = groups[d.category] || []).push(d);
      for (const [cat, list] of Object.entries(groups)) {
        f.device.append(h('optgroup', { label: CATEGORY[cat] || cat }, list.map((d) => h('option', { value: d.id }, d.name))));
      }
      if (cur && !devices.some((d) => d.id === cur)) f.device.append(h('option', { value: cur }, cur));
    } else if (cur) f.device.append(h('option', { value: cur }, st.device_name || cur));
    f.device.value = cur || '';
    f.device.disabled = !devices;
  }

  function paint() {
    clear(box);
    box.append(h('h3', null, 'Garmin Connect (inoffizielle Schnittstelle)'));
    if (!st) { box.append(h('p', { class: 'muted' }, 'Status wird geladen …')); return; }
    const pk = st.packages || {};
    const stateText = !st.linked ? 'nicht hinterlegt' : st.needs_relogin ? 'abgelaufen – neu anmelden nötig' : 'hinterlegt';
    box.append(h('p', null, 'Konto: ', h('span', { class: 'state ' + (st.linked && !st.needs_relogin ? 'ok' : 'warn') }, stateText),
      st.linked && st.login_at ? h('span', { class: 'muted' }, ` · angemeldet ${dateTime(st.login_at)}`) : null));
    if (!pk.python_ok || !pk.fit_file_faker || !pk.garminconnect) {
      box.append(h('p', { class: 'banner warn', style: 'margin:8px 0' }, `Fit File Faker oder garminconnect fehlt (Python ${pk.python || '?'}, benötigt ≥ 3.12): pip install 'myrun_training[garmin]'`));
    }
    deviceOptions();
    box.append(h('label', null, 'Gerät, als das die Aktivität erscheint'), f.device);
    if (devErr) box.append(h('p', { class: 'muted' }, devErr));
    box.append(h('label', null, 'Seriennummer (10 Ziffern, optional)'), f.serial,
      h('label', { class: 'switch', for: 'garmin-auto' }, f.auto, h('span', null, 'Nach dem Training automatisch hochladen')),
      h('label', { class: 'switch', for: 'garmin-images' }, f.images, h('span', null, 'Übersichts- und Diagrammbild an die Aktivität anhängen')),
      h('p', { class: 'muted' }, 'Nach dem Upload werden zwei Bilder (Trainingsübersicht, Diagramme) als Fotos an die Garmin-Aktivität gehängt. Bei einem Duplikat oder fehlender Aktivitäts-ID gibt es keine Bilder.'),
      h('p', { class: 'muted' }, 'Aus ist der Standard. Der Upload läuft im Hintergrund und beeinflusst das Laufband nie; die FIT-Datei bleibt immer auf dem Pi.'),
      h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', disabled: busy, onclick: save }, 'Garmin-Einstellungen speichern')));

    const form = h('div', { class: 'loginform' });
    if (mfaId) {
      form.append(h('p', null, 'Garmin hat einen Bestätigungscode geschickt (E-Mail oder Authenticator-App).'), h('label', null, 'MFA-Code'), f.code,
        h('div', { class: 'row' }, h('button', { class: 'btn go', type: 'button', disabled: busy, onclick: mfa }, busy ? 'Prüfe …' : 'Bestätigen'),
          h('button', { class: 'btn', type: 'button', disabled: busy, onclick: () => { mfaId = null; paint(); } }, 'Abbrechen')));
    } else {
      form.append(h('p', { class: 'muted' }, st.linked && !st.needs_relogin
        ? 'Gespeichert ist nur ein Token, nicht das Passwort.'
        : 'Das Passwort wird nur für die Anmeldung verwendet und nie gespeichert; die E-Mail-Adresse ebenfalls nicht.'));
      if (!st.linked || st.needs_relogin) {
        form.append(h('label', null, 'Garmin-E-Mail'), f.email, h('label', null, 'Garmin-Passwort'), f.password,
          h('div', { class: 'row' }, h('button', { class: 'btn go', type: 'button', disabled: busy || !pk.garminconnect || !pk.python_ok, onclick: login }, busy ? 'Melde an …' : 'Anmelden')));
      }
      if (st.linked) form.append(h('div', { class: 'row' }, h('button', { class: 'btn danger', type: 'button', disabled: busy, onclick: logout }, 'Abmelden (Token löschen)')));
    }
    box.append(form);
  }
  paint();
  load();
  return box;
}

// Strava-Nachbearbeitung (kein Upload: die Läufe kommen über Garmin -> Strava). Zwei Teile: (1) Client-ID/-Secret der
// Strava-API-App, einmal je Installation (Zugangsdaten liegen nur auf dem Pi; hier nach dem Speichern nur „hinterlegt“);
// (2) Verbinden je Nutzer per OAuth und der Schalter. Hier im Profil, weil die Callback-Domain und der Verbinden-Knopf
// zusammengehören und die App-Daten nur für das erste Verbinden nötig sind.
function stravaSection(u) {
  const box = h('div', { class: 'card stravabox' });
  const f = {
    cid: h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', placeholder: 'Client-ID (Ziffern)', 'aria-label': 'Strava-Client-ID' }),
    secret: h('input', { type: 'password', autocomplete: 'new-password', placeholder: 'Client-Secret', 'aria-label': 'Strava-Client-Secret' }),
    post: h('input', { type: 'checkbox', id: 'strava-post' }),
  };
  let st = null, busy = false;
  const host = location.hostname;

  async function load() {
    try { st = await api.strava(u.id); } catch (e) { ctx.notify(e.message, 'error'); }
    if (st) f.post.checked = !!st.post_enabled;
    paint();
  }
  async function act(fn, ok) {
    if (busy) return;
    busy = true; paint();
    try { await fn(); if (ok) ctx.notify(ok, 'ok'); } catch (e) { ctx.notify(e.message, 'error'); } finally { busy = false; await load(); }
  }
  const saveApp = () => act(async () => {
    const cid = f.cid.value.trim(), secret = f.secret.value.trim();
    f.secret.value = '';                         // Secret sofort aus dem Formular entfernen
    if (!cid || !secret) throw new Error('Client-ID und Client-Secret eingeben');
    await api.stravaAppSave({ client_id: cid, client_secret: secret });
    f.cid.value = '';
  }, 'Strava-App-Zugangsdaten gespeichert.');
  const deleteApp = () => act(async () => {
    if (!confirm('Strava-App-Zugangsdaten löschen? Verbundene Nutzer müssen danach neu verbinden.')) return;
    await api.stravaAppDelete();
  }, null);
  const connect = () => act(async () => {
    const r = await api.stravaConnect(u.id, location.origin);
    location.assign(r.authorize_url);            // Weiterleitung zu strava.com; Rückkehr über /api/strava/callback
  }, null);
  const disconnect = () => act(async () => {
    if (!confirm('Strava-Verbindung trennen? Die Tokens auf dem Pi werden gelöscht.')) return;
    await api.stravaDisconnect(u.id);
  }, null);
  const savePost = () => act(async () => { await api.stravaSave(u.id, { post_enabled: f.post.checked }); }, 'Strava-Einstellung gespeichert.');

  function paint() {
    clear(box);
    box.append(h('h3', null, 'Strava (Nachbearbeitung)'));
    if (!st) { box.append(h('p', { class: 'muted' }, 'Status wird geladen …')); return; }
    const app = st.app || {};
    box.append(h('p', { class: 'muted' }, 'Kein eigener Upload: Die Aktivitäten kommen über die Verbindung Garmin → Strava. Nach dem Training werden Name, Beschreibung und Sportart der dort angekommenen Aktivität nachgebessert. Fotos sind über die öffentliche Strava-API nicht möglich.'));
    box.append(h('p', null, 'Strava-App: ', h('span', { class: 'state ' + (app.configured ? 'ok' : 'warn') }, app.configured ? 'hinterlegt' : 'nicht hinterlegt'),
      app.configured && app.source === 'config' ? h('span', { class: 'muted' }, ' (aus config.toml)') : null));
    if (!app.configured) {
      box.append(h('p', { class: 'muted' }, 'Einmalig je Installation (gilt für alle Nutzer): Auf strava.com/settings/api eine API-App anlegen und deren Client-ID und Client-Secret hier eintragen. Beides wird nur auf dem Pi gespeichert (nur für root/den Dienst lesbar) und nie wieder angezeigt.'),
        h('label', null, 'Client-ID'), f.cid, h('label', null, 'Client-Secret'), f.secret,
        h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', disabled: busy, onclick: saveApp }, 'App-Zugangsdaten speichern')));
    } else if (app.source === 'ui') {
      box.append(h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', disabled: busy, onclick: deleteApp }, 'App-Zugangsdaten löschen')));
    }
    const stateText = !st.connected ? 'nicht verbunden' : st.needs_reconnect ? 'abgelehnt – neu verbinden'
      : !st.scope_ok ? 'Berechtigungen fehlen – neu verbinden' : 'verbunden';
    box.append(h('p', null, 'Konto: ', h('span', { class: 'state ' + (st.connected && !st.needs_reconnect && st.scope_ok ? 'ok' : 'warn') }, stateText),
      st.connected && st.connected_at ? h('span', { class: 'muted' }, ` · verbunden ${dateTime(st.connected_at)}`) : null));
    box.append(h('p', { class: 'banner warn', style: 'margin:8px 0' }, `Callback-Domain: In den Strava-API-Einstellungen unter „Authorization Callback Domain“ muss genau „${host}“ stehen (der Name bzw. die IP, unter der diese Oberfläche geöffnet ist, ohne Port und ohne Protokoll).`));
    if (!st.connected || st.needs_reconnect || !st.scope_ok) {
      box.append(h('div', { class: 'row' }, h('button', { class: 'btn go', type: 'button', disabled: busy || !app.configured, onclick: connect }, busy ? 'Einen Moment …' : 'Mit Strava verbinden')),
        h('p', { class: 'muted' }, 'Auf der Strava-Seite beide Berechtigungen erlauben (Aktivitäten ansehen und ändern).'));
    }
    if (st.connected) {
      box.append(h('div', { class: 'row' }, h('button', { class: 'btn danger', type: 'button', disabled: busy, onclick: disconnect }, 'Trennen (Tokens löschen)')));
    }
    box.append(h('label', { class: 'switch', for: 'strava-post' }, f.post, h('span', null, 'Nach dem Training bei Strava nachbessern')),
      h('p', { class: 'muted' }, 'Aus ist der Standard. Greift nach einem erfolgreichen Garmin-Upload; die Aktivität erscheint bei Strava oft erst nach 1–5 Minuten, der Pi sucht sie im Hintergrund (bis zu 10 Minuten). Eine bereits vorhandene Beschreibung bleibt erhalten, unser Text wird darunter ergänzt. Manuell geht es in der Historie.'),
      h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', disabled: busy, onclick: savePost }, 'Strava-Einstellung speichern')));
  }
  paint();
  load();
  return box;
}

// Virtueller Kurs (Option je Nutzer, Standard aus): GPS-Positionen auf einem fiktiven Rundkurs in der FIT-Datei.
function courseSection(vc) {
  const f = {
    on: h('input', { type: 'checkbox', id: 'vc-on', checked: !!vc.enabled }),
    offset: h('input', { type: 'text', inputmode: 'decimal', value: String(vc.start_offset_m || 0).replace('.', ','), 'aria-label': 'Startpunkt auf dem Kurs in Metern' }),
  };
  const sketch = h('div');
  const info = h('p', { class: 'muted' }, 'Kurs wird geladen …');
  const course = { id: vc.course || 'klaus_island' };
  (async () => {
    try {
      const c = await api.course(course.id);
      info.textContent = `${c.name}: ${(c.length_m / 1000).toFixed(2).replace('.', ',')} km Rundkurs. ${c.notice}`;
      sketch.replaceChildren(courseSketch(c, null));
    } catch (e) { info.textContent = e.message; }
  })();
  const el = h('div', { class: 'card coursebox' }, h('h3', null, 'Virtueller Kurs „Klaus Island“'),
    h('p', { class: 'muted' }, 'Wie bei Zwift: Die FIT-Datei erhält GPS-Positionen auf einer fiktiven Insel im Mittelmeer und gilt als „Virtuelles Laufen“ (Garmin/Strava), nicht als Outdoor-Lauf. Höhe und Anstieg kommen weiter aus der Steigung des Laufbands. Aus ist der Standard.'),
    h('label', { class: 'switch', for: 'vc-on' }, f.on, h('span', null, 'Virtuellen Kurs für die FIT-Datei verwenden')),
    h('label', null, 'Startpunkt auf dem Kurs (m ab Kursanfang, 0 = Start)'), f.offset, info, sketch,
    h('a', { class: 'btn small', href: api.courseGpxUrl(course.id), download: `${course.id}.gpx` }, 'Kurs als GPX (z. B. für Strava „Route importieren“)'));
  return {
    el,
    value() {
      const v = parseNum(f.offset.value);
      if (Number.isNaN(v)) throw new Error('Startpunkt: Zahl erwartet');
      return { enabled: f.on.checked, course: course.id, start_offset_m: v == null ? 0 : v };
    },
  };
}

// Aktivitätsfotos werden nur bei geöffneter 3D-Ansicht aufgenommen.
function photoSection(photos) {
  const enabled = h('input', { type: 'checkbox', id: 'photos-enabled', checked: photos.enabled });
  const maxCount = h('input', { type: 'number', id: 'photos-max-count', min: '3', max: '30', step: '1', value: String(photos.max_count) });
  const garmin = h('input', { type: 'checkbox', id: 'photos-garmin', checked: photos.upload_garmin });
  return {
    el: h('div', { class: 'card' }, h('h3', null, 'Aktivitätsfotos'),
      h('label', { class: 'switch', for: 'photos-enabled' }, enabled, h('span', null, 'Fotos automatisch aufnehmen')),
      h('label', { for: 'photos-max-count' }, 'Höchstzahl der Fotos (3–30)'), maxCount,
      h('label', { class: 'switch', for: 'photos-garmin' }, garmin, h('span', null, 'Aktivitätsfotos an Garmin anhängen')),
      h('p', { class: 'muted' }, 'Fotos entstehen nur bei geöffneter 3D-Ansicht. Die Karte nach dem Ziel zählt nicht zur Höchstzahl. Der Garmin-Anhang setzt einen erfolgreichen Upload der Aktivität voraus.')),
    value() {
      const n = Number(maxCount.value);
      if (!maxCount.value || !Number.isInteger(n) || n < 3 || n > 30) throw new Error('Höchstzahl der Fotos: ganze Zahl zwischen 3 und 30 erwartet');
      return { enabled: enabled.checked, max_count: n, upload_garmin: garmin.checked };
    },
  };
}
