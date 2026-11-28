// Nutzerverwaltung: anlegen, bearbeiten (Paces „m:ss“), löschen. Passwörter/Konten gibt es hier nicht.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear, parseNum } from '../util.js';

const REFS = [['mile', '1 Meile'], ['5k', '5 km'], ['10k', '10 km (Pflicht)'], ['half', 'Halbmarathon'], ['marathon', 'Marathon']];

export async function mount(view) {
  const list = h('div'), form = h('div');
  view.append(h('h1', null, 'Nutzer'), list, h('h2', null, 'Profil'), form);

  async function refresh() {
    let users = [];
    try { users = await api.users(); } catch (e) { ctx.notify(e.message, 'error'); }
    clear(list);
    if (!users.length) list.append(h('p', { class: 'muted' }, 'Noch kein Nutzer. Unten anlegen.'));
    for (const u of users) {
      const hrs = u.hr_sensor && u.hr_sensor.paired ? h('div', { class: 'muted' }, `HF-Gurt: ${u.hr_sensor.name || 'gekoppelt'}`) : null;
      list.append(h('div', { class: 'card' }, h('strong', null, u.name), h('span', { class: 'muted' }, `  (${u.id})`), h('br'),
        h('span', { class: 'num muted' }, Object.entries(u.ref_paces || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')), hrs,
        h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button', onclick: () => edit(u.id) }, 'Bearbeiten'),
          h('button', { class: 'btn small danger', type: 'button', onclick: async () => {
            if (!confirm(`Nutzer „${u.name}“ löschen? Die Historie bleibt auf dem Pi erhalten, wird aber nicht mehr angezeigt.`)) return;
            try { await api.userDelete(u.id); ctx.notify('Nutzer gelöscht.', 'ok'); await refresh(); } catch (e) { ctx.notify(e.message, 'error'); }
          } }, 'Löschen'))));
    }
    list.append(h('button', { class: 'btn primary', type: 'button', onclick: () => edit(null) }, 'Neuer Nutzer'));
  }

  async function edit(id) {
    let u = { id: '', name: '', ref_paces: {}, max_speed_kmh: null, max_incline_pct: null, hr_max: null };
    if (id) { try { u = await api.user(id); } catch (e) { ctx.notify(e.message, 'error'); return; } }
    const f = {
      id: h('input', { type: 'text', value: u.id, disabled: !!id, autocomplete: 'off', placeholder: 'kleinbuchstaben, z. B. laeufer-a' }),
      name: h('input', { type: 'text', value: u.name, autocomplete: 'off' }),
      maxv: h('input', { type: 'text', inputmode: 'decimal', value: u.max_speed_kmh == null ? '' : String(u.max_speed_kmh).replace('.', ','), placeholder: 'leer = globale Grenze' }),
      maxi: h('input', { type: 'text', inputmode: 'decimal', value: u.max_incline_pct == null ? '' : String(u.max_incline_pct).replace('.', ','), placeholder: 'leer = globale Grenze' }),
      hrmax: h('input', { type: 'text', inputmode: 'numeric', value: u.hr_max == null ? '' : String(u.hr_max), placeholder: 'optional' }),
    };
    const pf = {};
    for (const [k] of REFS) pf[k] = h('input', { type: 'text', inputmode: 'numeric', value: (u.ref_paces || {})[k] || '', placeholder: 'm:ss', autocomplete: 'off' });
    const L = (t, el) => h('div', null, h('label', null, t), el);
    const hrBox = id ? hrSection(u) : h('div', { class: 'card' }, h('h3', null, 'HF-Gurt'),
      h('p', { class: 'muted' }, 'Ein Brustgurt kann nach dem Speichern des Nutzers gekoppelt werden.'));
    clear(form);
    form.append(h('div', { class: 'card' },
      L('Kennung (a–z, 0–9, _ -)', f.id), L('Name', f.name),
      h('h3', null, 'Referenz-Paces (min/km, „m:ss“)'),
      h('div', { class: 'grid2' }, REFS.map(([k, t]) => L(t, pf[k]))),
      h('h3', null, 'Persönliche Grenzen (nur strenger als global)'),
      h('div', { class: 'grid2' }, L('Höchsttempo km/h', f.maxv), L('Höchststeigung %', f.maxi)),
      L('Maximalpuls (optional, für die Zonen)', f.hrmax),
      hrBox,
      h('div', { class: 'row' }, h('button', { class: 'btn go', type: 'button', onclick: save }, 'Speichern'),
        h('button', { class: 'btn', type: 'button', onclick: () => clear(form) }, 'Abbrechen'))));
    f.name.scrollIntoView?.({ block: 'center' });

    async function save() {
      const paces = {};
      for (const [k] of REFS) if (pf[k].value.trim()) paces[k] = pf[k].value.trim();
      const numOrNull = (el, what) => { const v = parseNum(el.value); if (Number.isNaN(v)) throw new Error(`${what}: Zahl erwartet`); return v; };
      try {
        const body = { ...u, id: id || f.id.value.trim(), name: f.name.value.trim(), ref_paces: paces,
          max_speed_kmh: numOrNull(f.maxv, 'Höchsttempo'), max_incline_pct: numOrNull(f.maxi, 'Höchststeigung'),
          hr_max: f.hrmax.value.trim() ? Math.round(numOrNull(f.hrmax, 'Maximalpuls')) : null };
        delete body.ref_paces_s_per_km; delete body.ref_speeds_kmh;
        if (id) await api.userSave(id, body); else await api.userCreate(body);
        ctx.notify('Nutzer gespeichert.', 'ok');
        clear(form);
        await refresh();
      } catch (e) { ctx.notify(e.message, 'error'); }
    }
  }

  await refresh();
  return {};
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
