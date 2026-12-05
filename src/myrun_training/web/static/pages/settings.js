// Einstellungen: fasst Nutzerverwaltung und Geräte (Laufband, Update) unter einer Seite mit zwei Reitern zusammen.
import { h, clear } from '../util.js';

const TABS = [
  { id: 'nutzer', label: 'Nutzer', href: '#/einstellungen/nutzer', load: () => import('./users.js') },
  { id: 'geraete', label: 'Geräte', href: '#/einstellungen/geraete', load: () => import('./treadmill.js') },
];

export function mount(view, { args = [], query = new URLSearchParams() } = {}) {
  const activeId = args[0] === 'geraete' ? 'geraete' : 'nutzer';
  const activeTab = TABS.find((t) => t.id === activeId) || TABS[0];
  const fromStart = query.get('from') === 'start';

  const tabs = h('nav', { class: 'settings-tabs row', role: 'tablist', 'aria-label': 'Einstellungsbereiche' },
    TABS.map((t) => {
      const selected = t.id === activeTab.id;
      return h('a', {
        href: t.href + (fromStart ? '?from=start' : ''),
        role: 'tab',
        'aria-selected': selected ? 'true' : 'false',
        class: selected ? 'btn primary settings-tab active' : 'btn settings-tab',
      }, t.label);
    }),
  );

  const panel = h('div', { class: 'settings-panel', role: 'tabpanel' });
  if (fromStart) view.append(h('a', { href: '#/start', class: 'btn' }, '← Zurück zum Training'));
  view.append(h('h1', null, 'Einstellungen'), tabs, panel);

  let destroyed = false;
  let child = null;
  let devSim = null;

  (async () => {
    try {
      const mod = await activeTab.load();
      if (destroyed) return;
      const handle = (await mod.mount(panel, { args: args.slice(1), query })) || null;
      if (destroyed) {
        try { handle?.destroy?.(); } catch (e) { console.error(e); }
        return;
      }
      child = handle;
      if (activeTab.id === 'geraete') {      // VORÜBERGEHEND (Entwicklung) – wird entfernt: Simulator-Schalter
        const box = h('div', { class: 'card', id: 'devsim-card' });
        view.append(box);
        devSim = (await import('./devsim_panel.js')).mountDevSim(box);
        if (destroyed) devSim.destroy();
      }
    } catch (e) {
      if (destroyed) return;
      console.error(e);
      clear(panel);
      panel.append(h('div', { class: 'banner critical' }, `Bereich konnte nicht geladen werden: ${e.message}`));
    }
  })();

  return {
    destroy() {
      destroyed = true;
      if (devSim) { devSim.destroy(); devSim = null; }
      if (child) {
        const handle = child;
        child = null;
        try { handle.destroy?.(); } catch (e) { console.error(e); }
      }
    },
  };
}
