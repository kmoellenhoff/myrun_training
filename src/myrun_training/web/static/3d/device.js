// Geräteerkennung für die 3D-Ansicht: Art (PC, Tablet, Smartphone), Ausrichtung, WebGL2, empfohlene Qualität.
// Reine Anzeigehilfe – steuert nichts am Laufband.

let webgl2Cache = null;

export function hasWebGL2() {
  if (webgl2Cache !== null) return webgl2Cache;
  webgl2Cache = probeWebGL2();
  return webgl2Cache;
}

function probeWebGL2() {
  try {
    const cv = document.createElement('canvas');
    const gl = cv.getContext('webgl2');
    if (!gl) return false;
    gl.getExtension('WEBGL_lose_context')?.loseContext();   // Kontext sofort wieder freigeben
    return true;
  } catch (e) {
    return false;
  }
}

function kindOf() {
  const ua = navigator.userAgent || '';
  const touchPoints = navigator.maxTouchPoints || 0;
  const touch = touchPoints > 0 || 'ontouchstart' in window;
  const short = Math.min(screen.width || 0, screen.height || 0) || Math.min(innerWidth, innerHeight);
  if (/iPhone|iPod/.test(ua) || (/Android/.test(ua) && /Mobile/.test(ua))) return 'phone';
  if (/iPad|Tablet/.test(ua) || /Android/.test(ua)) return 'tablet';
  if (/Macintosh/.test(ua) && touchPoints > 1) return 'tablet';     // iPadOS meldet sich als Mac
  if (touch && short > 0 && short < 500) return 'phone';
  return 'desktop';
}

const SUGGESTED = { phone: 'niedrig', tablet: 'mittel', desktop: 'hoch' };

export function detectDevice() {
  const kind = kindOf();
  const webgl2 = hasWebGL2();
  return {
    kind,
    landscape: innerWidth > innerHeight,
    webgl2,
    suggestedQuality: webgl2 ? SUGGESTED[kind] : 'niedrig',
  };
}
