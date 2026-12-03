// Bibliothek: Liste, Datei-Import, Export, Löschen.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear, dur, km, store } from '../util.js';
import { sportLabel, sportShort } from '../bike-ui-model.js';

export async function mount(view) {
  let users = [], userId = store('myrun.user') || '', list = [];
  const R = { list: h('div'), warn: h('div'), userSel: h('select', { 'aria-label': 'Nutzer für Schätzung' }) };
  // Sportart-Filter (Liste) und Sportart für den Import (die Datei muss zur Sportart passen)
  const filterSel = h('select', { id: 'lib-sport-filter', 'aria-label': 'Sportart filtern' },
    h('option', { value: '' }, 'Alle Sportarten'), h('option', { value: 'run' }, 'Laufen'), h('option', { value: 'bike' }, 'Rad'));
  const importSel = h('select', { id: 'lib-import-sport', 'aria-label': 'Sportart der Importdatei' },
    h('option', { value: 'run' }, 'Import als Laufen'), h('option', { value: 'bike' }, 'Import als Rad'));
  filterSel.addEventListener('change', () => refresh());
  const file = h('input', { type: 'file', accept: '.zwo,.xml,.fit,.json', class: 'hidden', id: 'workoutfile' });
  file.addEventListener('change', async () => {
    const f = file.files[0];
    if (!f) return;
    await doImport(f, false);
    file.value = '';
  });
  view.append(h('h1', null, 'Bibliothek'),
    h('div', { class: 'row' },
      h('a', { class: 'btn primary', href: '#/editor' }, 'Neues Workout'),
      importSel,
      h('button', { type: 'button', class: 'btn', onclick: () => file.click() }, 'ZWO, FIT oder JSON importieren'), file),
    R.warn,
    h('label', null, 'Schätzung für Nutzer'), R.userSel, h('label', { for: 'lib-sport-filter' }, 'Sportart'), filterSel, R.list);

  async function doImport(f, overwrite) {
    try {
      const r = await api.importWorkout(f, overwrite, importSel.value);
      ctx.notify(`„${r.workout.name}“ importiert.`, 'ok');
      clear(R.warn);
      if (r.warnings && r.warnings.length) R.warn.append(h('div', { class: 'banner warn' }, h('strong', null, 'Hinweise zum Import:'), h('ul', null, r.warnings.map((w) => h('li', null, w)))));
      await refresh();
    } catch (e) {
      if (e.status === 409 && !overwrite && confirm(`${e.message}\n\nVorhandenes Workout überschreiben?`)) await doImport(f, true);
      else ctx.notify(e.message, 'error');
    }
  }

  async function refresh() {
    try { list = await api.workouts(userId || undefined); } catch (e) { ctx.notify(e.message, 'error'); list = []; }
    clear(R.list);
    const shown = list.filter((w) => !filterSel.value || w.error || (w.sport || 'run') === filterSel.value);
    if (!shown.length) R.list.append(h('p', { class: 'muted' }, list.length ? 'Keine Workouts für diese Sportart.' : 'Noch keine Workouts.'));
    for (const w of shown) {
      if (w.error) { R.list.append(h('div', { class: 'card' }, h('strong', null, w.name), h('p', { class: 'err' }, w.error))); continue; }
      const q = userId ? `&user=${encodeURIComponent(userId)}` : '';
      R.list.append(h('div', { class: 'card' },
        h('strong', { style: 'font-size:1.15rem' }, w.name), ' ', h('span', { class: `tag sport-tag ${w.sport === 'bike' ? 'bike' : 'run'}`, title: sportLabel(w.sport) }, sportShort(w.sport)),
        h('div', { class: 'muted num' }, `${w.segments} Segmente · ${w.blocks} Blöcke` + (w.est_duration_s != null ? ` · ca. ${dur(w.est_duration_s)} · ${km(w.est_distance_m)} km` : '')),
        h('div', null, (w.tags || []).map((t) => h('span', { class: 'tag' }, t))),
        h('div', { class: 'row' },
          h('a', { class: 'btn small primary', href: `#/start?workout=${encodeURIComponent(w.id)}${q}${w.sport === 'bike' ? '&sport=bike' : ''}` }, w.sport === 'bike' ? 'Fahren' : 'Laufen'),
          h('a', { class: 'btn small', href: `#/editor/${encodeURIComponent(w.id)}` }, 'Bearbeiten'),
          h('a', { class: 'btn small', href: api.exportUrl(w.id, userId), download: `${w.id}.zwo` }, 'Export ZWO'),
          h('button', { class: 'btn small danger', type: 'button', onclick: async () => {
            if (!confirm(`Workout „${w.name}“ endgültig löschen?`)) return;
            try { await api.workoutDelete(w.id); ctx.notify('Gelöscht.', 'ok'); await refresh(); } catch (e) { ctx.notify(e.message, 'error'); }
          } }, 'Löschen'))));
    }
  }

  try { users = await api.users(); } catch (e) { ctx.notify(e.message, 'error'); }
  R.userSel.append(h('option', { value: '' }, 'keine Schätzung'));
  for (const u of users) R.userSel.append(h('option', { value: u.id }, u.name));
  if (!users.some((u) => u.id === userId)) userId = users[0] ? users[0].id : '';
  R.userSel.value = userId;
  R.userSel.addEventListener('change', () => { userId = R.userSel.value; if (userId) store('myrun.user', userId); refresh(); });
  await refresh();
  return {};
}
