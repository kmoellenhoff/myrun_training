// Auswählbare Figuren für Profil, Vorschau und Strecke.
export const DEFAULT_FIGURE = 'classic';      // ursprüngliche Klötzchenfigur (Entscheidung des Nutzers, 01.12.2026)

function figure(id, label, model = null) {
  return Object.freeze({ id, label, model, thumbnail: new URL(`./assets/figures/${id}.webp`, import.meta.url).href });
}

const runnerFigure = figure('runner', 'Läufer (Quaternius)', './assets/runner.glb');

export const FIGURES = Object.freeze([
  figure('classic', 'Klötzchenläufer'),
  runnerFigure,
  figure('kenney-sailor', 'Matrose', './assets/figures/kenney-sailor.glb'),
  figure('kenney-navigator', 'Lotsin', './assets/figures/kenney-navigator.glb'),
  figure('kenney-scout', 'Kundschafterin', './assets/figures/kenney-scout.glb'),
]);

export const getFigure = (id) => FIGURES.find((figure) => figure.id === id) ?? FIGURES.find((figure) => figure.id === DEFAULT_FIGURE);
