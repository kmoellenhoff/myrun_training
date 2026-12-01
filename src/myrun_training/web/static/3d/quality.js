// Einstellungen und automatische Absenkung der Darstellungsqualität.
export const QUALITIES = ['niedrig', 'mittel', 'hoch'];

export const QUALITY_SETTINGS = {
  niedrig: { pixelCap: 1, pixelScale: 0.75, shadowMap: 0, shadowExtent: 0, shadowIntervalMs: 0,
    fogNear: 70, fogFar: 320, far: 550, vegetationDensity: 0.5,
    // G1: Nachbearbeitung. niedrig = ohne Composer, direkt mit Tone Mapping des Renderers; mittel = Composer + Bloom ohne FXAA; bloom = Auflösungsfaktor (0 = aus); water: basic | normal | reflect; env = PMREM-Umgebungslicht; grade = Farbfeinschliff + Vignette (nur hoch)
    post: { composer: false, fxaa: false, bloom: 0, water: 'basic', env: false, grade: false } },
  mittel: { pixelCap: 1.25, pixelScale: 1, shadowMap: 512, shadowExtent: 32, shadowIntervalMs: 250,
    fogNear: 100, fogFar: 500, far: 780, vegetationDensity: 0.75,
    post: { composer: true, fxaa: false, bloom: 0.25, water: 'normal', env: true, grade: false } },
  hoch: { pixelCap: 1.75, pixelScale: 1, shadowMap: 1024, shadowExtent: 48, shadowIntervalMs: 125,
    fogNear: 140, fogFar: 800, far: 1200, vegetationDensity: 1,
    post: { composer: true, fxaa: true, bloom: 1, water: 'reflect', env: true, grade: true } },
};

export function normalizeQuality(quality) {
  return QUALITIES.includes(quality) ? quality : 'mittel';
}

export function createQualityMonitor() {
  let slowWindows = 0;
  return {
    reset() { slowWindows = 0; },
    // Drei aufeinanderfolgende FPS-Messfenster von je mindestens einer Sekunde.
    // Nach jedem Stufenwechsel beginnt die Messung neu. Automatisch geht es nur abwärts.
    sample(fps, quality) {
      const tier = QUALITIES.indexOf(quality);
      if (tier <= 0) return null;
      slowWindows = fps < 30 ? slowWindows + 1 : 0;
      return slowWindows >= 3 ? QUALITIES[tier - 1] : null;
    },
  };
}
