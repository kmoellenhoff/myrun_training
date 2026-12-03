// Reine Zustandslogik für die ausblendbare 3D-Steuerleiste und die Sichtbarkeit der HUD-Statusbadges.
// Bewusst ohne DOM- oder Three.js-Abhängigkeit, damit alle Zeitregeln deterministisch prüfbar sind.

export const TOOLBAR_HIDE_MS = 5000;
export const STATUS_INITIAL_MS = 10000;
export const STATUS_CHANGE_MS = 5000;

const HOLD_KEYS = ['hovering', 'focused', 'menuOpen'];
const BEFORE_START_STATES = new Set(['idle', 'ready']);
const STARTED_STATES = new Set(['starting', 'running']);

// Zeitgeber für die 3D-Steuerleiste: nach Inaktivität ausblenden, solange kein Haltegrund aktiv ist.
export function createToolbarTimer({ hideDelayMs = TOOLBAR_HIDE_MS, now = () => Date.now() } = {}) {
  const delayMs = Math.max(0, hideDelayMs);
  const holds = { hovering: false, focused: false, menuOpen: false };
  let deadline = now() + delayMs;

  function isHeld() {
    return Boolean(holds.hovering || holds.focused || holds.menuOpen);
  }

  function evaluate(t = now()) {
    return isHeld() || t < deadline;
  }

  function activity(t = now()) {
    deadline = t + delayMs;
    return evaluate(t);
  }

  function setHold(patch, t = now()) {
    const wasHeld = isHeld();
    if (patch && typeof patch === 'object') {
      for (const key of HOLD_KEYS) {
        if (typeof patch[key] === 'boolean') holds[key] = patch[key];
      }
    }
    if (wasHeld && !isHeld()) {
      deadline = Math.max(deadline, t + delayMs);
    }
    return evaluate(t);
  }

  function remainingMs(t = now()) {
    return isHeld() ? Infinity : Math.max(0, deadline - t);
  }

  return { activity, setHold, isHeld, evaluate, remainingMs };
}

// Sichtbarkeitslogik für die drei Statusbadges im HUD (Pi, Band, ERG):
// Fehler- und Zwischenzustände bleiben dauerhaft sichtbar; grüne Zustände blenden nach dem Zeitfenster aus.
export function createStatusVisibility({
  initialMs = STATUS_INITIAL_MS,
  changeMs = STATUS_CHANGE_MS,
  activityMs = STATUS_CHANGE_MS,
  now = () => Date.now(),
} = {}) {
  const initialWindowMs = Math.max(0, initialMs);
  const changeWindowMs = Math.max(0, changeMs);
  const activityWindowMs = Math.max(0, activityMs);

  let revealUntil = now() + initialWindowMs;
  let initialized = false;
  let piState = 'unknown';
  let piText = '';
  let bandState = 'unknown';
  let bandText = '';
  let ergState = 'none';
  let loadId = null;
  let trainingState = '';

  function evaluate(t = now()) {
    const inWindow = t < revealUntil;
    // Band „idle“ (ohne Training nicht verbunden, verbindet beim Start) ist ein Normalzustand wie „up“: blendet aus.
    const bandCalm = bandState === 'up' || bandState === 'idle';
    const allGreen = piState === 'up' && bandCalm && (ergState === 'up' || ergState === 'none');
    return {
      pi: piState !== 'up' || inWindow,
      band: !bandCalm || inWindow,
      erg: ergState !== 'none' && (ergState !== 'up' || inWindow),
      allGreen,
      inWindow,
    };
  }

  function observe(info, t = now()) {
    const next = info ?? {};
    const nextPiState = next.piState ?? 'unknown';
    const nextPiText = next.piText ?? '';
    const nextBandState = next.bandState ?? 'unknown';
    const nextBandText = next.bandText ?? '';
    const nextErgState = next.ergState ?? 'none';
    const nextLoadId = next.loadId ?? null;
    const nextTrainingState = typeof next.trainingState === 'string' ? next.trainingState : '';

    if (initialized) {
      // Neues Training geladen oder Trainingsstart miterlebt: volles Anfangsfenster öffnen.
      const loadChanged = Boolean(nextLoadId) && nextLoadId !== loadId;
      const trainingStarted = BEFORE_START_STATES.has(trainingState) && STARTED_STATES.has(nextTrainingState);
      if (loadChanged || trainingStarted) {
        revealUntil = Math.max(revealUntil, t + initialWindowMs);
      }

      // Jede Statusänderung öffnet das kurze Änderungsfenster, ohne ein längeres Fenster zu verkürzen.
      const statusChanged = nextPiState !== piState
        || nextPiText !== piText
        || nextBandState !== bandState
        || nextBandText !== bandText
        || nextErgState !== ergState;
      if (statusChanged) {
        revealUntil = Math.max(revealUntil, t + changeWindowMs);
      }
    }

    piState = nextPiState;
    piText = nextPiText;
    bandState = nextBandState;
    bandText = nextBandText;
    ergState = nextErgState;
    loadId = nextLoadId;
    trainingState = nextTrainingState;
    initialized = true;

    return evaluate(t);
  }

  function poke(t = now()) {
    revealUntil = Math.max(revealUntil, t + activityWindowMs);
    return evaluate(t);
  }

  function nextChangeMs(t = now()) {
    if (t >= revealUntil) return null;
    const hasGreenBadge = piState === 'up' || bandState === 'up' || bandState === 'idle' || ergState === 'up';
    if (!hasGreenBadge) return null;
    return Math.max(0, revealUntil - t);
  }

  return { observe, poke, evaluate, nextChangeMs };
}
