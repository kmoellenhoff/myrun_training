// Wochenansicht für geplante Laufeinheiten aus Intervals.icu.
import { api } from '../api.js';
import { clear, h, store } from '../util.js';

const fullDate = new Intl.DateTimeFormat('de-DE', { dateStyle: 'long' });
const dayLabel = new Intl.DateTimeFormat('de-DE', { weekday: 'long', day: 'numeric', month: 'short' });

function shifted(day, offset) {
  const result = new Date(day);
  result.setDate(result.getDate() + offset);
  return result;
}

function monday() {
  const now = new Date();
  now.setHours(12, 0, 0, 0);
  return shifted(now, -((now.getDay() + 6) % 7));
}

function dateKey(day) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

export function mount(view) {
  let week = monday(), revision = 0;
  const userSelect = h('select', { id: 'calendar-user' });
  const weekLabel = h('strong');
  const status = h('div', { role: 'status' });
  const days = h('div');
  const button = (label, action) => h('button', { type: 'button', class: 'btn small', onclick: action }, label);
  const previous = button('Vorige Woche', () => { week = shifted(week, -7); refresh(); });
  const today = button('Diese Woche', () => { week = monday(); refresh(); });
  const next = button('Nächste Woche', () => { week = shifted(week, 7); refresh(); });
  const reload = button('Aktualisieren', refresh);
  view.append(h('h1', null, 'Trainingskalender'),
    h('label', { for: 'calendar-user' }, 'Nutzer'), userSelect,
    h('p', { class: 'muted' }, 'Geplante Läufe aus Intervals.icu, einschließlich synchronisierter Einheiten aus Pushing Limits.'),
    h('div', { class: 'row' }, previous, today, next, reload),
    h('p', null, weekLabel), status, days);
  for (const control of [userSelect, previous, today, next, reload]) control.disabled = true;

  userSelect.addEventListener('change', () => { store('myrun.user', userSelect.value); refresh(); });
  api.users().then((users) => {
    if (!users.length) {
      status.append(h('a', { class: 'btn', href: '#/nutzer' }, 'Nutzer anlegen'));
      return;
    }
    for (const user of users) userSelect.append(h('option', { value: user.id }, user.name));
    const saved = store('myrun.user');
    userSelect.value = users.some((user) => user.id === saved) ? saved : users[0].id;
    for (const control of [userSelect, previous, today, next, reload]) control.disabled = false;
    refresh();
  }).catch((error) => showStatus(error.message, 'warn'));

  function showStatus(message, kind = 'info') {
    clear(status).append(h('p', { class: `banner ${kind}` }, message));
  }

  async function refresh() {
    const current = ++revision;
    const user = userSelect.value;
    const last = shifted(week, 6);
    weekLabel.textContent = `${fullDate.format(week)} bis ${fullDate.format(last)}`;
    clear(days);
    showStatus('Kalender wird geladen …');
    try {
      const { events } = await api.calendar(user, dateKey(week), dateKey(last));
      if (current !== revision) return;
      clear(status);
      for (let offset = 0; offset < 7; offset++) {
        const day = shifted(week, offset);
        const planned = events.filter((event) => event.date === dateKey(day));
        days.append(h('section', { class: 'card' }, h('strong', null, dayLabel.format(day)),
          planned.length ? planned.map((event) => renderEvent(event, user, current)) : h('p', { class: 'muted' }, 'Kein Lauf geplant')));
      }
    } catch (error) {
      if (current === revision) showStatus(error.message, 'warn');
    }
  }

  function renderEvent(event, user, current) {
    const actions = h('div', { class: 'row' });
    const outcome = h('div', { role: 'status' });
    function preview(workout) {
      clear(actions).append(h('a', { class: 'btn small',
        href: `#/training?workout=${encodeURIComponent(workout)}&user=${encodeURIComponent(user)}` }, 'Training prüfen'));
    }
    if (event.workout_id) preview(event.workout_id);
    else {
      const importButton = button('Workout übernehmen', async () => {
        importButton.disabled = true;
        clear(outcome).append(h('p', { class: 'muted' }, 'Workout wird importiert …'));
        try {
          const result = await api.importCalendarWorkout(user, event.id, event.date);
          if (current !== revision) return;
          preview(result.workout.id);
          clear(outcome).append(h('p', null, 'Workout in der Bibliothek gespeichert.'));
          if (result.warnings.length) outcome.append(h('ul', { class: 'banner warn' },
            result.warnings.map((warning) => h('li', null, warning))));
        } catch (error) {
          if (current === revision) clear(outcome).append(h('p', { class: 'banner warn' }, error.message));
        } finally { importButton.disabled = false; }
      });
      actions.append(importButton);
    }
    return h('div', null, h('p', null, event.name), actions, outcome);
  }

  return { destroy: () => { revision++; } };
}
