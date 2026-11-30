// Lokale GLB-Modelle. Ein Ladefehler betrifft nur das jeweilige Modell.
import { getFigure } from './figures.js';

const TYPES = [
  'palm', 'palm-straight', 'palm-compact', 'tree', 'bush', 'bush-small', 'rock', 'rock-flat', 'rock-tall',
  'pier', 'lighthouse', 'wreck', 'boat', 'chest', 'gate', 'grandstand',
];
let pending;
const figureLoads = new Map();

async function loadModel(loader, type) {
  try {
    const { scene } = await loader.loadAsync(new URL(`./assets/${type}.glb`, import.meta.url).href);
    // Die statischen Modelle sind jeweils ein Netz mit Scheitelfarben im Koordinatensystem der Szene.
    const meshes = [];
    scene.traverse((object) => { if (object.isMesh) meshes.push(object); });
    if (meshes.length !== 1 || meshes[0].isSkinnedMesh || !meshes[0].geometry.hasAttribute('color')) return null;
    return meshes[0].geometry;
  } catch {
    return null;
  }
}

async function loadModels() {
  const { GLTFLoader } = await import('../vendor/three/loaders/GLTFLoader.js');
  const loader = new GLTFLoader();
  const entries = await Promise.all(TYPES.map(async (type) => [type, await loadModel(loader, type)]));
  return Object.fromEntries(entries);
}

// Alle Stufen teilen die Modelle. Die Szene regelt die Zahl der Instanzen und die Schatten.
export function loadAssets(_quality = 'mittel') {
  if (!pending) pending = loadModels().catch(() => ({}));
  return pending;
}

async function loadFigureModel(path) {
  const { GLTFLoader } = await import('../vendor/three/loaders/GLTFLoader.js');
  const { scene, animations } = await new GLTFLoader().loadAsync(new URL(path, import.meta.url).href);
  const idle = animations.find((clip) => clip.name === 'Idle' && clip.duration > 0);
  const run = animations.find((clip) => clip.name === 'Run' && clip.duration > 0);
  if (!idle || !run || !scene.getObjectByProperty('isSkinnedMesh', true)) return null;
  const { clone } = await import('../vendor/three/utils/SkeletonUtils.js');
  return { clone: () => clone(scene), idle, run };
}

// Figuren erst bei der Auswahl laden. Strecke, Geist und Vorschau teilen die Vorlage.
export function loadFigure(id) {
  const figure = getFigure(id);
  if (figure.id !== id || !figure.model) return Promise.resolve(null);
  if (!figureLoads.has(id)) figureLoads.set(id, loadFigureModel(figure.model).catch(() => null));
  return figureLoads.get(id);
}
