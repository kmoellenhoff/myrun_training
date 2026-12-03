// C2: Kameraführung für Steg und Überfahrt (Fähre, Brücke, Nebelboot). Reine Funktionen ohne THREE und ohne Netzzugriff (Node-testbar).
// Die Kamera richtet sich an der GEZEICHNETEN Position der Figur aus (Weltkoordinaten), nicht an der Routendistanz: die Überfahrtkanten
// sind im Zeitraffer gezeichnet (display_scale 10), eine feste Routendistanz hinter der Figur läge dort 10-fach weiter weg.
// Phasen (aus ferry.js `shotInfo`): pier_out = Steg zum Anleger, out = Überfahrt hin, in = Überfahrt Ankunft, pier_in = Steg an der Zielinsel.

export const SHOTS = {
  // back/side: Abstand hinter bzw. rechts der Figur (m, Welt); up: Höhe über dem Fußpunkt; look: Blickpunkt vor der Figur; lookUp: Blickhöhe
  speedboat: { back: 3.6, side: 4.4, up: 2.7, look: 1.4, lookUp: 0.4, fov: 58, egoAhead: 3.0, egoUp: 1.75 },
  lantern: { back: 4.0, side: 3.1, up: 1.9, look: 2.8, lookUp: 1.0, fov: 56, egoAhead: 1.1, egoUp: 1.75 },
  bridge: { back: 5.2, side: 0.5, up: 2.2, look: 36, lookUp: 1.25, fov: 58, egoAhead: 0.3, egoUp: 1.62 },
};
const EGO_LOOK_M = 60;

const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// Anteil der Sonderkamera (0 = normale Kamera, 1 = Boots-/Brückenkamera) je Phase und Fortschritt (0–1) auf der Kante
export function shotWeight(kind, frac) {
  const f = Math.max(0, Math.min(1, frac));
  if (kind === 'pier_out') return smooth(0.1, 0.95, f);
  if (kind === 'pier_in') return 1 - smooth(0.05, 0.9, f);
  return kind === 'out' || kind === 'in' ? 1 : 0;
}

// Phase zur Kante (ferry = scenery.ferry mit edges.{steg_ab,steg_an,out,in}); null, wenn die Kante nicht zur Überfahrt gehört
export function ferryPhase(ferry, edgeId) {
  const e = ferry && ferry.edges;
  if (!e || !edgeId) return null;
  if (edgeId === e.steg_ab) return 'pier_out';
  if (edgeId === e.out) return 'out';
  if (edgeId === e.in) return 'in';
  if (edgeId === e.steg_an) return 'pier_in';
  // Beim Wenden vertauschen sich die Stegphasen: zurück an Land wird ausgeblendet,
  // auf dem Rückweg zum Anleger wird zur Überfahrt eingeblendet.
  if (edgeId === e.steg_ab + '~r') return 'pier_in';
  if (edgeId === e.steg_an + '~r') return 'pier_out';
  return null;
}

// Zielkamera: figure/dir in Weltkoordinaten ({x,y,z}, dir waagerecht und normiert). Liefert { pos, look, fov, weight }.
export function ferryShot({ style = 'speedboat', kind, frac = 0, figure, dir, ego = false }) {
  const S = SHOTS[style] || SHOTS.speedboat;
  const dx = dir.x, dz = dir.z, n = Math.hypot(dx, dz) || 1, ux = dx / n, uz = dz / n;
  const rx = -uz, rz = ux;       // rechts der Laufrichtung (Y oben)
  const weight = shotWeight(kind, frac);
  const sailsOut = kind === 'out' || kind === 'pier_out';
  if (ego) {
    // Ego: Blick vom Bug (Boot) bzw. über die Brücke; auf dem Boot hinter dem Bug, sonst knapp vor der Figur
    const ahead = sailsOut ? S.egoAhead * (kind === 'out' ? 1 : smooth(0.4, 1, frac)) : Math.min(S.egoAhead, 0.3);
    const pos = { x: figure.x + ux * ahead, y: figure.y + S.egoUp, z: figure.z + uz * ahead };
    const look = { x: pos.x + ux * EGO_LOOK_M, y: pos.y - 0.5, z: pos.z + uz * EGO_LOOK_M };
    return { pos, look, fov: 64, weight };
  }
  const lookAt = kind === 'in' && style !== 'bridge' ? -0.8 : S.look;       // Ankunft: Figur steht am Bug, das Boot liegt hinter ihr
  const pos = { x: figure.x - ux * S.back + rx * S.side, y: figure.y + S.up, z: figure.z - uz * S.back + rz * S.side };
  const look = { x: figure.x + ux * lookAt, y: figure.y + S.lookUp, z: figure.z + uz * lookAt };
  return { pos, look, fov: S.fov, weight };
}
