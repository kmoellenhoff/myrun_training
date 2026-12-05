// Reine Auswahl der Navigation; der aktive Trainingszustand stammt aus ACTIVE_STATES.
export function navigationMenu(state, active) {
  const loaded = typeof state === 'string' && state !== '' && state !== 'idle';
  const primary = active ? ['live', '3d'] : ['start', ...(loaded ? ['live', '3d'] : []), 'historie'];
  const more = [...(active ? ['start', 'historie'] : []), 'bibliothek', 'kalender', 'karte', 'einstellungen'];
  return { primary, more };
}

export function navigationRoute(route) {
  return route === 'editor' ? 'bibliothek' : route;
}
