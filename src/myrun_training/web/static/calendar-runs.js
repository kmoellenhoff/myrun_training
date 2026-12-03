// Kalenderdaten verwenden den lokalen Tag der Oberfläche.
import { api } from './api.js';
import { h } from './util.js';

export function dateKey(day) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

export function todayRuns(user, day, sport = 'run') {
  return api.calendar(user, day, day, sport);
}

export function calendarSelection(user, event, sport = 'run') {
  return {
    preview: () => api.previewCalendarWorkout(user, event.id, event.date, sport),
    load: ({ revision }, choices) => api.loadCalendarWorkout(user, event.id, event.date, revision, choices, sport),
    refreshOnConflict: true,
  };
}

export function plannedRun(event, action, extra = null) {
  return h('div', { class: 'planned-run' },
    h('div', { class: 'planned-run-row' }, h('strong', null, event.name), h('div', { class: 'row' }, action, extra)));
}

export function calendarRunUrl(user, event) {
  return `#/kalender?${new URLSearchParams({ user, day: event.date, event: event.id })}`;
}
