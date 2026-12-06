// Höhenausgleich bei „Weg folgt Band“ (follow_incline). Reine Anzeige, ohne Three.js, ohne Netz-/API-Zugriff; an Engine, BLE,
// Workout und Steigungsbefehle ändert sich nichts.
//
// Problem: Die dargestellte Weghöhe wird aus der Bandsteigung über die gelaufene Strecke aufsummiert (und überhöht, model.factor).
// Bei langen Bergauf-Workouts wüchse sie auf Hunderte Meter über die Insel hinaus. Lösung: Die Abweichung u = Weghöhe − Grundhöhe
// (Grundhöhe = model.baseY; in diesem Modus liegt das Gelände am Weg ohnehin auf dieser Höhe, die Insel schmiegt sich dem Weg an)
// zieht sich beim Laufen langsam zurück:
//   1. Aufsummieren: u += Höhenänderung des Bands (alt-Differenz × Überhöhung) – lokal sieht man also genau die Bandsteigung.
//   2. Relaxation: u klingt über die Strecke ab, exponentiell mit Abklinglänge LAMBDA_M. Die dadurch verfälschte Steigung ist auf
//      MAX_RELAX_RATE (1,5 Prozentpunkte der dargestellten Steigung) begrenzt – im Mittel über 100 m weicht die sichtbare Steigung
//      daher höchstens so viel vom Band ab, solange die weiche Obergrenze (3.) nicht greift.
//   3. Weiche Obergrenze: bis KNEE_M ist die dargestellte Abweichung d = u (Steigung unverfälscht), darüber läuft d mit tanh in
//      die harte Grenze CAP_M ein (die Steigung flacht dort allmählich ab; kein Knick, kein Sprung). u selbst ist auf ±U_MAX_M
//      begrenzt, damit der Weg nach einem sehr langen Anstieg wieder zügig Höhe abbauen kann.
// Bei 8 % Band und 3× Überhöhung (24 % dargestellt) ist die Obergrenze nach rund 300 m erreicht; danach bleibt der Weg nahe der
// Grenze und folgt Gefälle/Intervallen wieder sichtbar. Das ist der unvermeidbare Preis dafür, dass die Höhe begrenzt bleibt.
import { MAX_DISPLAY_RANGE_M } from './terrain.js';

export const LAMBDA_M = 600;                                // Abklinglänge der Relaxation (m), Richtwert 400–800 m
export const MAX_RELAX_RATE = 0.015;                        // größte Steigungsverfälschung durch die Relaxation (dargestellte Steigung, 1,5 Prozentpunkte)
export const CAP_M = 0.8 * MAX_DISPLAY_RANGE_M;             // harte Obergrenze für |d| (m dargestellt): 72 m
export const KNEE_M = 0.5 * MAX_DISPLAY_RANGE_M;            // bis hierher ist d = u (m): 45 m
export const U_MAX_M = 1.6 * MAX_DISPLAY_RANGE_M;           // Begrenzung des Zwischenwerts u (m): 144 m
// Anhaltende Steigung: Ein gleitendes Mittel der echten Bandsteigung (Abklinglänge GRADE_LAMBDA_M) steuert, wie stark überhöht wird. Kurze
// Hügel und Intervalle (bis ~100 m) bleiben voll überhöht, längere werden ab ~150 m schwächer überhöht (model.factor, ca. 3×). Hält eine Steigung
// oder ein Gefälle an, wächst das Mittel über GRADE_HI (bei 8 % nach ~200–300 m), und die Überhöhung geht stetig auf SUSTAINED_FACTOR (~1×, also fast die echte
// Bandsteigung) zurück – so bleibt ein langer Anstieg länger sichtbar, bevor die Obergrenze ihn abflacht. Nach dem Anstieg klingt das
// Mittel mit derselben Länge ab, die volle Überhöhung kehrt über einige hundert Meter zurück.
export const GRADE_LAMBDA_M = 120;                          // Abklinglänge des Mittels der Bandsteigung (m)
export const GRADE_LO = 0.03;                               // darunter volle Überhöhung (Mittel der echten Steigung, 3 %)
export const GRADE_HI = 0.06;                               // darüber SUSTAINED_FACTOR (6 %)
export const SUSTAINED_FACTOR = 1;                          // Überhöhung bei anhaltender Steigung
export const MAX_STEP_M = 200;                              // größere Streckensprünge (Neustart, Rundenwechsel) gelten nicht als gelaufene Strecke

// Weiche Begrenzung: Identität bis KNEE, danach tanh-Einlauf in CAP (stetig und stetig differenzierbar)
export function softCap(u, knee = KNEE_M, cap = CAP_M) {
  const a = Math.abs(u);
  if (a <= knee) return u;
  return Math.sign(u) * (knee + (cap - knee) * Math.tanh((a - knee) / (cap - knee)));
}
// Ableitung von softCap (Faktor, mit dem die Steigung dargestellt wird)
export function softCapSlope(u, knee = KNEE_M, cap = CAP_M) {
  const a = Math.abs(u);
  if (a <= knee) return 1;
  const t = Math.tanh((a - knee) / (cap - knee));
  return 1 - t * t;
}

// step(dist, rise): dist = Strecke entlang des Wegs (m), rise = dargestellte Höhe des Bands (Höhe = alt × Überhöhung, ohne Grundhöhe).
// Liefert die dargestellte Abweichung d von der Grundhöhe. Der erste Aufruf (und jeder Rücksprung) setzt nur den Bezug.
export function createHeightRelaxer({ factor = 3, gradeLambda = GRADE_LAMBDA_M, gradeLo = GRADE_LO, gradeHi = GRADE_HI, sustained = SUSTAINED_FACTOR, lambda = LAMBDA_M, maxRate = MAX_RELAX_RATE, knee = KNEE_M, cap = CAP_M, uMax = U_MAX_M } = {}) {
  let u = 0, lastDist = null, lastRise = 0, grade = 0;      // grade: gleitendes Mittel der echten Bandsteigung (Höhe je m)
  // Anteil der vollen Überhöhung, der noch dargestellt wird (1 bei kurzen Hügeln, sustained/factor bei anhaltender Steigung); stetig
  const t3 = (a, b, v) => { const t = Math.max(0, Math.min(1, (v - a) / (b - a))); return t * t * (3 - 2 * t); };
  const scale = () => (factor > sustained ? 1 - t3(gradeLo, gradeHi, Math.abs(grade)) * (1 - sustained / factor) : 1);
  const rate = () => Math.max(-maxRate, Math.min(maxRate, u / lambda));      // Relaxation je Meter (Steigung)
  function step(dist, rise) {
    if (!Number.isFinite(dist) || !Number.isFinite(rise)) return softCap(u, knee, cap);
    if (lastDist != null) {
      const ds = dist - lastDist;
      let dRise = rise - lastRise;
      if (ds > 0 && ds < MAX_STEP_M) {
        grade += (dRise / Math.max(factor, 1e-9) / ds - grade) * (1 - Math.exp(-ds / gradeLambda));
        dRise *= scale();
        const relax = Math.min(Math.abs(u) * (1 - Math.exp(-ds / lambda)), maxRate * ds) * Math.sign(u);
        u = Math.max(-uMax, Math.min(uMax, u - relax + dRise));
      } else if (ds > -MAX_STEP_M && ds <= 0) u = Math.max(-uMax, Math.min(uMax, u + dRise));      // Stehen/kleiner Rücksprung: nur die Höhe mitnehmen
      else { u = 0; grade = 0; }      // Neustart oder Sprung: Bezug neu setzen
    }
    lastDist = dist; lastRise = rise;
    return softCap(u, knee, cap);
  }
  // Dargestellte Steigung (Höhe je m) voraus, wenn das Band `perM` (dargestellt, Höhe je m) liefert
  const aheadSlope = (perM) => softCapSlope(u, knee, cap) * (perM * scale() - rate());
  // Setzt die Abweichung auf den dargestellten Wert d (z. B. nach festen Kanten wie Steg oder Stadionrunde, deren Höhe gilt)
  function rebase(d) {
    const a = Math.abs(d);
    u = a <= knee ? d : Math.sign(d) * Math.min(uMax, knee + (cap - knee) * Math.atanh(Math.min(0.999, (a - knee) / (cap - knee))));
  }
  return { step, aheadSlope, rebase, get u() { return u; }, get d() { return softCap(u, knee, cap); }, get scale() { return scale(); }, reset() { u = 0; lastDist = null; lastRise = 0; grade = 0; } };
}
