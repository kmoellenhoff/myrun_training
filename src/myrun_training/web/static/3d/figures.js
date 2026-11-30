// Auswählbare Figuren für Profil, Vorschau und Strecke.
export const DEFAULT_FIGURE = 'runner';

function figure(id, label, model = null) {
  return Object.freeze({ id, label, model, thumbnail: new URL(`./assets/figures/${id}.webp`, import.meta.url).href });
}

const defaultFigure = figure(DEFAULT_FIGURE, 'Läufer (Quaternius)', './assets/runner.glb');

export const FIGURES = Object.freeze([
  defaultFigure,
  figure('classic', 'Klötzchenläufer'),
  figure('kenney-sailor', 'Matrose', './assets/figures/kenney-sailor.glb'),
  figure('kenney-navigator', 'Lotsin', './assets/figures/kenney-navigator.glb'),
  figure('kenney-scout', 'Kundschafterin', './assets/figures/kenney-scout.glb'),
]);

export const getFigure = (id) => FIGURES.find((figure) => figure.id === id) ?? defaultFigure;
