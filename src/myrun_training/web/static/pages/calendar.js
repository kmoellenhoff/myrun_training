// Wochenansicht für geplante Laufeinheiten aus Intervals.icu.
import { api } from '../api.js';
import { calendarSelection, dateKey, plannedRun } from '../calendar-runs.js';
import { workoutLaunch } from '../workout-launch.js';
import { clear, h, store } from '../util.js';
import { sportShort } from '../bike-ui-model.js';

const fullDate = new Intl.DateTimeFormat('de-DE', { dateStyle: 'long' });
const dayLabel = new Intl.DateTimeFormat('de-DE', { weekday: 'long', day: 'numeric', month: 'short' });

function shifted(day, offset) {
  const result = new Date(day);
  result.setDate(result.getDate() + offset);
  return result;
}

function monday(day = new Date()) {
  return shifted(day, -((day.getDay() + 6) % 7));
}

export function mount(view, { query }) {
  const linkedDay = query.get('day');
  const linkedDate = linkedDay && /^\d{4}-\d{2}-\d{2}$/.test(linkedDay) ? new Date(linkedDay + 'T12:00:00') : null;
  let week = linkedDate && dateKey(linkedDate) === linkedDay ? monday(linkedDate) : monday();
  let linkedEvent = query.get('event');
  let revision = 0, eventButton = null;
  const userSelect = h('select', { id: 'calendar-user' });
  const sportSelect = h('select', { id: 'calendar-sport', 'aria-label': 'Sportart' },
    h('option', { value: 'run' }, 'Laufen'), h('option', { value: 'bike' }, 'Rad'));
  sportSelect.value = query.get('sport') === 'bike' ? 'bike' : 'run';
  const sport = () => sportSelect.value;
  const weekLabel = h('strong');
  const status = h('div', { role: 'status' });
  const todayRuns = h('div');
  const days = h('div');
  const preview = h('div', { id: 'calendar-preview', role: 'status' });
  const loadBox = h('div');
  const ready = h('div');
  let userList = [];
  let userFtp = null;
  let ftpLoadedFor = '';
  const launch = workoutLaunch({ preview, loadBox, ready, getUser: () => userSelect.value, getSport: sport, getFtp: () => userFtp });
  const details = h('div', { class: 'workout-details' }, preview, launch.choices, loadBox, ready);
  const button = (label, action, className = 'btn small') => h('button', { type: 'button', class: className, onclick: action }, label);
  const previous = button('Vorige Woche', () => { week = shifted(week, -7); refresh(); });
  const today = button('Diese Woche', () => { week = monday(); refresh(); });
  const next = button('Nächste Woche', () => { week = shifted(week, 7); refresh(); });
  const reload = button('Aktualisieren', refresh);
  view.append(h('h1', null, 'Trainingskalender'),
    h('label', { for: 'calendar-user' }, 'Nutzer'), userSelect,
    h('label', { for: 'calendar-sport' }, 'Sportart'), sportSelect,
    h('p', { class: 'muted' }, 'Geplante Einheiten aus Intervals.icu, einschließlich synchronisierter Einheiten aus Pushing Limits.'),
    h('div', { class: 'row' }, previous, today, next, reload),
    h('p', null, weekLabel), status, todayRuns, days);
  for (const control of [userSelect, sportSelect, previous, today, next, reload]) control.disabled = true;

  userSelect.addEventListener('change', () => { store('myrun.user', userSelect.value); ftpLoadedFor = ''; userFtp = null; refresh(); });
  sportSelect.addEventListener('change', () => { linkedEvent = null; refresh(); });
  showStatus('Nutzer werden geladen …');
  const initial = revision;
  api.users().then((users) => {
    if (initial !== revision) return;
    if (!users.length) {
      showStatus('Es gibt noch keinen Nutzer.');
      status.append(h('a', { class: 'btn', href: '#/einstellungen/nutzer' }, 'Nutzer anlegen'));
      return;
    }
    userList = users;
    for (const user of users) userSelect.append(h('option', { value: user.id }, user.name));
    const saved = store('myrun.user');
    const requested = query.get('user') || saved;
    userSelect.value = users.some((user) => user.id === requested) ? requested : users[0].id;
    if (query.get('user') && userSelect.value !== query.get('user')) linkedEvent = null;
    for (const control of [userSelect, sportSelect, previous, today, next, reload]) control.disabled = false;
    refresh();
  }).catch((error) => { if (initial === revision) showStatus(error.message); });

  function showStatus(message) {
    clear(status).append(h('p', { class: 'muted' }, message));
  }

  async function ensureFtp(user) {
    if (sport() !== 'bike' || !user) return;
    const u = userList.find((item) => item.id === user);
    if (u && 'ftp_w' in u) { userFtp = u.ftp_w ?? null; ftpLoadedFor = user; return; }
    if (ftpLoadedFor === user) return;
    ftpLoadedFor = user;
    try {
      const full = await api.user(user);
      if (userSelect.value === user) userFtp = full?.ftp_w ?? null;
    } catch { userFtp = null; }
  }

  async function refresh() {
    const current = ++revision;
    const user = userSelect.value;
    const first = week;
    const last = shifted(first, 6);
    const todayKey = dateKey(new Date());
    const requestedEvent = linkedEvent;
    linkedEvent = null;
    eventButton = null;
    launch.select(null);
    details.remove();
    weekLabel.textContent = `${fullDate.format(first)} bis ${fullDate.format(last)}`;
    clear(todayRuns);
    clear(days);
    showStatus('Kalender wird geladen …');
    try {
      await ensureFtp(user);
      const { events } = await api.calendar(user, dateKey(first), dateKey(last), sport());
      if (current !== revision) return;
      clear(status);
      for (let offset = 0; offset < 7; offset++) {
        const day = shifted(first, offset);
        const dayKey = dateKey(day);
        const planned = events.filter((event) => event.date === dayKey);
        const isToday = dayKey === todayKey;
        const section = h('section', { class: isToday ? 'card today-runs' : 'card calendar-day' },
          isToday ? h('h2', null, 'Heute geplant') : h('h2', null, dayLabel.format(day)),
          isToday ? h('p', { class: 'muted' }, dayLabel.format(day)) : null);
        const parent = isToday ? todayRuns : days;
        parent.append(section);
        if (!planned.length) section.append(h('p', { class: 'muted' }, sport() === 'bike' ? (isToday ? 'Heute ist keine Fahrt geplant.' : 'Keine Fahrt geplant') : (isToday ? 'Heute ist kein Lauf geplant.' : 'Kein Lauf geplant')));
        for (const event of planned) {
          const open = requestedEvent === event.id && linkedDay === event.date;
          renderEvent(section, event, user, current, open);
        }
      }
      if (requestedEvent && !eventButton) showStatus('Die gewünschte Einheit steht an diesem Tag nicht mehr im Kalender.');
    } catch (error) {
      if (current === revision) showStatus(error.message);
    }
  }

  function renderEvent(section, event, user, current, open) {
    const outcome = h('div', { role: 'status' });
    const action = button('Training prüfen', selectEvent, 'btn small primary');
    action.setAttribute('aria-expanded', 'false');
    action.setAttribute('aria-controls', 'calendar-preview');
    const importButton = !event.workout_id && button('In Bibliothek übernehmen', async () => {
      importButton.disabled = true;
      clear(outcome).append(h('p', { class: 'muted' }, 'Workout wird importiert …'));
      try {
        const result = await api.importCalendarWorkout(user, event.id, event.date, sport());
        if (current !== revision) return;
        importButton.remove();
        clear(outcome).append(h('p', null, 'Workout in der Bibliothek gespeichert.'));
        if (result.warnings.length) outcome.append(h('ul', { class: 'banner warn workout-warnings' },
          result.warnings.map((warning) => h('li', null, warning))));
      } catch (error) {
        if (current === revision) clear(outcome).append(h('p', { class: 'banner warn' }, error.message));
      } finally { importButton.disabled = false; }
    });
    const row = plannedRun(event, action, importButton);
    row.querySelector('strong')?.after(h('span', { class: `tag sport-tag ${sport()}` }, sportShort(sport())));
    row.append(outcome);
    section.append(row);

    function selectEvent() {
      if (eventButton === action) return;
      eventButton?.setAttribute('aria-expanded', 'false');
      eventButton = action;
      action.setAttribute('aria-expanded', 'true');
      row.append(details);
      launch.select(calendarSelection(user, event, sport()));
    }

    if (open) selectEvent();
  }

  return { destroy() { revision++; launch.destroy(); } };
}
