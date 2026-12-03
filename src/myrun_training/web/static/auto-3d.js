// Automatisch zur 3D-Ansicht beim Trainingsstart (Nutzereinstellung `auto_3d_on_start`, Standard aus). Reine Anzeige.
// Regel: Der Wechsel passiert genau einmal je Training (load_id), und zwar beim Übergang bereit/Start -> Lauf, den dieser
// Browser selbst miterlebt (auch Start an der Konsole). Kein Wechsel nach Pause/Weiter, nach einem Neuladen mitten im Lauf,
// bei Trainings ohne 3D-Kurs (Snapshot ohne `scene3d`), wenn die 3D-Ansicht schon offen ist oder wenn gerade eine andere
// Seite bedient wird (Editor, Profil, Historie, Laufband …): nur auf „Live“, „Start“ und „Training“ wird gewechselt.

export const AUTO_3D_ROUTES = ['live', 'training', 'start'];
const BEFORE_RUN = ['ready', 'starting'];

export function createAuto3d({ route, go }) {
  let prev = null;          // letzter Zustand des Trainings dieser load_id
  let loadId = null;
  let done = false;         // für diese load_id entschieden (gewechselt oder bewusst nicht)
  return {
    update(snap) {
      if (!snap || !snap.load_id) { prev = null; loadId = null; done = false; return false; }
      if (snap.load_id !== loadId) { loadId = snap.load_id; prev = null; done = false; }
      const before = prev;
      prev = snap.state;
      if (done || snap.state !== 'running') return false;
      done = true;      // erster Lauf-Zustand dieser load_id: nie ein zweites Mal entscheiden
      if (!BEFORE_RUN.includes(before)) return false;
      if (snap.user?.auto_3d_on_start !== true || !snap.scene3d) return false;
      if (!AUTO_3D_ROUTES.includes(route())) return false;
      go();
      return true;
    },
  };
}
