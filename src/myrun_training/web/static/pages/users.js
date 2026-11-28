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
      list.append(h('div', { class: 'card' }, h('strong', null, u.name), h('span', { class: 'muted' }, `  (${u.id})`), h('br'),
        h('span', { class: 'num muted' }, Object.entries(u.ref_paces || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')),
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
    clear(form);
    form.append(h('div', { class: 'card' },
      L('Kennung (a–z, 0–9, _ -)', f.id), L('Name', f.name),
      h('h3', null, 'Referenz-Paces (min/km, „m:ss“)'),
      h('div', { class: 'grid2' }, REFS.map(([k, t]) => L(t, pf[k]))),
      h('h3', null, 'Persönliche Grenzen (nur strenger als global)'),
      h('div', { class: 'grid2' }, L('Höchsttempo km/h', f.maxv), L('Höchststeigung %', f.maxi)),
      L('Maximalpuls (optional)', f.hrmax),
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
