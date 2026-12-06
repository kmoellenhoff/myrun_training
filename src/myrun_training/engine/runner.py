# SPDX-License-Identifier: EUPL-1.2
"""TrainingEngine: führt ein Workout über MyRunTreadmill aus (Zustandsautomat, Sicherheitsreaktionen).

Die Engine sendet nie selbst etwas an BLE: jeder Befehl geht über die Laufband-Schicht
(MyRunTreadmill: Whitelist, SafetyGuard, Steigung nur bei laufendem Band). Jede Fehler- und
Abbruchlage führt zu treadmill.stop() und zur gespeicherten Historie. Es gibt kein automatisches
Weiterlaufen nach Verbindungsverlust oder veraltetem Status. Der Not-Stopp-Schlüssel bleibt die
eigentliche Sicherung.

Verbindungsverlust (Entscheidung des Nutzers vom 29.11.2026, docs/SICHERHEIT.md): Nach der Wiederverbindung
läuft ein laufendes Band je nach Richtlinie `on_reconnect` weiter (kurze Trennung), wird nur beobachtet
(`listen_only`, keine Tempo-/Steigungsbefehle) oder gestoppt. Aufgestaute Befehle werden nie nachgeholt;
ein während der Trennung angeforderter STOP wird immer gesendet (Laufband-Schicht)."""

from __future__ import annotations

import asyncio
import bisect
import logging
import math
import time
from collections.abc import Callable
from dataclasses import asdict
from decimal import ROUND_HALF_UP, Decimal
from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from ..ble import protocol as P
from ..ble.treadmill import MyRunTreadmill, PrepareReport, TreadmillEvent
from ..courses.network import Network, RouteChoiceError, RouteTracker
from ..courses.terrain_incline import band_incline_pct, raw_slope_pct
from ..courses.scene3d import distance_position, interval_position, positioning_for, scene_state
from ..elevation import ascent_descent, relative_altitudes
from ..errors import (CommandNotAllowed, CommandRejected, InclineNotAllowed, LimitViolation, MyRunError,
                      NotConnected, StartNotAllowed)
from ..safety import SafetyGuard, de
from ..users import UserProfile, format_pace, speed_to_pace
from ..workouts.model import ResolvedStep, Workout, profile_points, resolve
from .recorder import ACTIVE_SAMPLE_STATES, Recorder, utc_now_iso
from .stats import LiveStats

if TYPE_CHECKING:
    from ..history import HistoryStore

log = logging.getLogger("myrun_training.engine")

BELT_UP_TIMEOUT_S = 20.0        # Echtzeit: so lange darf das Anlaufen nach START dauern
BELT_STOP_TIMEOUT_S = 30.0      # Trainingszeit: so lange wartet resume() auf den Stillstand
MAX_CMD_FAILURES = 3            # so viele abgelehnte Befehle in Folge, dann Abbruch
SPEED_EPS = 0.004               # Tempo-Unterschied (km/h), ab dem neu gesendet wird
INCLINE_EPS = 0.05
INCLINE_RAMP_MIN_DELTA = 0.1
TERRAIN_STEP_S = 5.0            # H11b: Engine-Zeit (mit time_scale) zwischen zwei Änderungen der Geländesteigung
TERRAIN_MIN_DELTA_PCT = 0.5     # H11b: kleinere Änderungen der Geländesteigung werden nicht gesendet
INCLINE_SOURCES = ("plan", "terrain")
ISLAND_MODES = ("scenery", "follow", "terrain")      # H11b: Kulisse | Weg folgt Band | Insel steuert Steigung
ISLAND_MODE_KINDS = {"scenery": "island_fixed", "follow": "island_follow", "terrain": "island_terrain"}
SNAPSHOT_PUSH_S = 1.0           # Echtzeit zwischen Schnappschüssen für Abonnenten
MAX_HINTS = 5
HR_LOSS_NOTICE_S = 10.0         # Trainingszeit ohne HF-Wert, ab der ein Hinweis erscheint
RESUMED_ALARM_S = 15.0          # Trainingszeit, nach der der Hinweis „Training läuft weiter“ verschwindet
LISTEN_IDLE_TICKS = 3           # so viele Ticks in Folge ohne laufendes Band: aus listen_only wird paused
OFFSET_SOURCES = ("App", "CLI", "Konsole")
GHOST_MODES = ("best", "last", "pace")      # H12: Geister-Tempomacher (bester/letzter Lauf, feste Pace); sonst aus
GHOST_PACE_MIN_S, GHOST_PACE_MAX_S = 150.0, 900.0      # 2:30 bis 15:00 min/km

# Strecke ablaufen (Konsole steuert Start, Stop und Tempo; die App nur die Steigung aus dem Gelände)
COURSE_WALK_ID = "strecke-ablaufen"
COURSE_WALK_STOP_TICKS = 3      # Ticks mit Ist-Tempo <= Schwelle (bei Zustand QSRunning*), dann gilt das Band als gestoppt
COURSE_WALK_GRACE_TICKS = 10    # nach unserem STOP: so viele Ticks darf das Band weiterlaufen, bevor die Pause endet
COURSE_WALK_CAP_TOL_KMH = 0.05  # Konsolen-Tempo über Grenze + Toleranz: Kappung (Anzeige des Geräts hat 0,1 km/h)
COURSE_WALK_CAP_RETRY_S = 3.0   # Engine-Zeit zwischen zwei Kappungsbefehlen
SPEED_PCT_MAX = 50.0            # Grenze des prozentualen Tempo-Versatzes (±)
COURSE_WALK_STEP_KMH = 0.5      # Tempo-Tasten in Strecke ablaufen (±)
COURSE_WALK_QUICK_KMH = (10.0, 12.0, 15.0)      # Schnellwahl in Strecke ablaufen (10 = 6:00, 12 = 5:00, 15 = 4:00 min/km)

HR_ZONE_LIMITS = (0.60, 0.70, 0.80, 0.90)      # Obergrenzen der Zonen 1-4 (Anteil von HFmax)


def hr_zone(bpm: int | None, hr_max: int | None) -> int | None:
    """Zone 1-5 aus HFmax: <60, 60-70, 70-80, 80-90, >=90 %; None ohne Wert oder HFmax."""
    if bpm is None or not hr_max:
        return None
    frac = bpm / hr_max
    for zone, upper in enumerate(HR_ZONE_LIMITS, start=1):
        if frac < upper:
            return zone
    return 5


def _sg(value: float, digits: int = 1) -> str:
    """Zahl mit Vorzeichen und deutschem Dezimalkomma (+0,4 / -0,2 / 0,0)."""
    return ("+" if round(value, digits) > 0 else "") + de(value, digits)


class GhostRunner:
    """H12: Geist-Läufer als reine Rechengröße (keine Befehle, keine Ein-/Ausgabe). Zeitbasis ist die eigene Trainingszeit
    ohne Pausen (`t`, vom Aufrufer nur im Zustand running erhöht). `pace`: feste Pace; sonst Zeitreihe [(t, d), ...]
    eines früheren Laufs (monoton, bei t = 0 beginnend), linear interpoliert, nach dem Ende bleibt der Geist stehen."""

    def __init__(self, mode: str, label: str, *, pace_s_per_km: float | None = None,
                 series: list | None = None, source_run_id: str | None = None) -> None:
        self.mode, self.label, self.source_run_id = mode, label, source_run_id
        self.pace_s_per_km = pace_s_per_km
        self.series: list[tuple[float, float]] = []
        if pace_s_per_km is None:
            pts: list[tuple[float, float]] = []
            for t, d in series or []:
                t, d = float(t), float(d)
                if not (math.isfinite(t) and math.isfinite(d)):
                    continue
                if pts and (t < pts[-1][0] or d < pts[-1][1]):
                    continue        # nur monotone Punkte
                pts.append((t, d))
            if len(pts) < 2 or pts[-1][1] <= 0:
                raise EngineError("Geist: Zeitreihe unbrauchbar")
            self.series = pts
            self._ts = [p[0] for p in pts]
            self._ds = [p[1] for p in pts]

    def distance_at(self, t: float) -> float:
        t = max(0.0, t)
        if self.pace_s_per_km is not None:
            return t * 1000.0 / self.pace_s_per_km
        if t >= self._ts[-1]:
            return self._ds[-1]
        i = bisect.bisect_right(self._ts, t)
        t0, t1, d0, d1 = self._ts[i - 1], self._ts[i], self._ds[i - 1], self._ds[i]
        return d0 if t1 <= t0 else d0 + (d1 - d0) * (t - t0) / (t1 - t0)

    def time_at(self, d: float) -> float | None:
        """Zeit, zu der der Geist bei Distanz `d` war bzw. sein wird; None jenseits seines Endpunkts."""
        d = max(0.0, d)
        if self.pace_s_per_km is not None:
            return d * self.pace_s_per_km / 1000.0
        if d > self._ds[-1]:
            return None
        i = bisect.bisect_left(self._ds, d)
        if i == 0:
            return self._ts[0]
        d0, d1, t0, t1 = self._ds[i - 1], self._ds[i], self._ts[i - 1], self._ts[i]
        return t1 if d1 <= d0 else t0 + (t1 - t0) * (d - d0) / (d1 - d0)

    def finished_at(self, t: float) -> bool:
        return self.pace_s_per_km is None and t >= self._ts[-1]


class EngineError(MyRunError):
    """Bedienung im aktuellen Zustand nicht möglich (deutsche Meldung für den Nutzer)."""


class ConfirmRequired(EngineError):
    """H11b: Der Wechsel des Insel-Modus ändert die Bandsteigung und braucht eine Bestätigung; `preview` zeigt sie."""

    def __init__(self, message: str, preview: dict) -> None:
        super().__init__(message)
        self.preview = preview


class EngineState(str, Enum):
    idle = "idle"
    ready = "ready"
    starting = "starting"
    running = "running"
    pausing = "pausing"
    paused = "paused"
    resuming = "resuming"
    connection_lost = "connection_lost"
    listen_only = "listen_only"
    finishing = "finishing"
    finished = "finished"
    aborted = "aborted"


S = EngineState
ACTIVE = frozenset({S.starting, S.running, S.pausing, S.paused, S.resuming, S.connection_lost, S.listen_only})
ENDED = frozenset({S.finishing, S.finished, S.aborted})
# Verbindungs-/Statusmeldungen, die im Leerlauf nur ruhig (Stufe info, kein Ton/Blinken) angezeigt werden
# (Entscheidung des Nutzers, 01.12.2026: laute Alarme nur im aktiven Training). Rein Darstellung.
QUIET_KINDS = {
    "status_stale": "Laufband meldet gerade keinen Status – Verbindung wird weiter geprüft.",
    "connection_lost": "Verbindung zum Laufband unterbrochen – Wiederverbindung läuft.",
    "reconnect_failed": "Wiederverbindung zum Laufband bisher ohne Erfolg – Versuche laufen weiter.",
    # Ohne App-Training (z. B. Training nur an der Konsole) ist der gezogene Schlüssel normal; ein Fehler bleibt sichtbar.
    "safety_key": "Sicherheitsschlüssel gezogen (kein Training in der App aktiv).",
    "fault": "Laufband meldet einen Hardwarefehler (kein Training in der App aktiv) – vor dem nächsten Training prüfen.",
}
LOADABLE = frozenset({S.idle, S.ready, S.finished, S.aborted})

STATE_TEXT = {
    S.idle: "Leerlauf", S.ready: "bereit", S.starting: "startet", S.running: "läuft",
    S.pausing: "pausiert gerade", S.paused: "pausiert", S.resuming: "setzt fort",
    S.connection_lost: "Verbindung verloren", S.listen_only: "nur beobachten", S.finishing: "beendet gerade", S.finished: "beendet",
    S.aborted: "abgebrochen",
}


class TrainingEngine:
    sport = 'run'
    simulated = False       # VORÜBERGEHEND (Entwicklung) – wird entfernt: Simulator-Lauf, summary.json "simulated": true

    def __init__(self, treadmill: MyRunTreadmill, guard: SafetyGuard,
                 clock: Callable[[], float] = time.monotonic, time_scale: float = 1.0,
                 ramp_step_s: float = 5.0, ramp_min_delta_kmh: float = 0.1, tick_s: float = 0.5,
                 history: "HistoryStore | None" = None, software_version: str = "",
                 hr_source: Callable[[], int | None] | None = None,
                 hr_status: Callable[[], dict] | None = None,
                 on_saved: Callable[[UserProfile, str], None] | None = None):
        self.tm = treadmill
        self.hr_source = hr_source          # liefert bpm oder None; nur Anzeige/Aufzeichnung
        self.hr_status = hr_status          # optional: Status des HF-Monitors ({connected, state, ...})
        self.guard = guard
        self._clock = clock
        self.time_scale = float(time_scale)
        self.ramp_step_s = float(ramp_step_s)
        self.ramp_min_delta_kmh = float(ramp_min_delta_kmh)
        self.tick_s = float(tick_s)
        self.history = history
        self.software_version = software_version
        self.on_saved = on_saved            # nach dem Speichern (z. B. Garmin-Upload anstoßen); darf nie blockieren

        self._state = S.idle
        self._subscribers: list[asyncio.Queue] = []
        self._loop_task: asyncio.Task | None = None
        self._end_task: asyncio.Task | None = None
        self._bg: set[asyncio.Task] = set()
        self._op_lock = asyncio.Lock()      # eine Bedienung (pause/resume/skip) zur Zeit
        self._cmd_lock = asyncio.Lock()     # Tempo-/Steigungsbefehle der Engine nacheinander
        self.workout: Workout | None = None
        self.user: UserProfile | None = None
        self.steps: list[ResolvedStep] = []
        self.course3d: dict | None = None   # gewählter 3D-Kurs (nur Anzeige) und Auswahl {kind, id, loop_km}
        self.course3d_choice: dict | None = None
        self._route: RouteTracker | None = None     # Wegenetz (H11): gewählte Kantenfolge, nur Anzeige
        self._arch = None                           # H16a: ArchipelagoRun (Tracker über mehrere Inseln), nur Anzeige
        self._alt_cache: tuple[int, float] | None = None
        self._reset_run()
        self.tm.add_listener(self._on_tm_event)

    # ------------------------------------------------------------------ Zustand
    def _reset_run(self) -> None:
        self.recorder = Recorder()
        self._live_stats = LiveStats(sport=self.sport)
        self.alarms: list[dict] = []
        self.hints: list[str] = []
        self.prepare_report: PrepareReport | None = None
        self.band_prepared = False          # Band ist verbunden und vorbereitet (False: Laden ohne Bandkontakt)
        self._errorlog_at_start: list = []
        self._errorlog_new: list = []
        self._outcome: str | None = None
        self._reason: str | None = None
        self._stop_confirmed: bool | None = None
        self.run_id: str | None = None
        self._t0: float | None = None
        self._started_wall: datetime | None = None
        self._ended_wall: datetime | None = None
        self._last_acct: float | None = None
        self._elapsed = 0.0                 # Trainingszeit (nur Zustand running)
        self._step_idx = 0
        self._gen = 0                       # zählt Schrittwechsel (Abbruch laufender Sendevorgänge)
        self._step_elapsed = 0.0
        self._step_dist0 = 0.0
        self._msg_seen: set[int] = set()
        self._distance = 0.0                # monoton wachsende Anzeige
        self._dist_base = 0.0
        self._dist_integral = 0.0
        self._dev_prev: float | None = None
        self._off_speed = 0.0               # Handversatz Tempo in km/h (additiv; Konsole, km/h-Weg) bis zum Trainingsende
        self._off_speed_pct = 0.0           # Handversatz Tempo in Prozent (Faktor 1+pct/100; +/--Tasten), -50 ... +50
        self._off_incline = 0.0
        self._hold_base: float | None = None
        self._erg = True                    # ERG an: die Engine sendet Tempo/Steigung; aus: nur Konsole, Aufzeichnung läuft
        self._erg_off_since: float | None = None
        self._erg_off_periods: list[dict] = []
        self._incline_source = "plan"       # H11b: Quelle der Basissteigung: Plan oder Gelände („Insel steuert Steigung“)
        self._terrain_strength = 100.0      # H11b: Stärke der Geländesteigung in %
        self._terrain_raw: float | None = None      # Geländesteigung roh (Fenster voraus), nur Anzeige
        self._terrain_base: float | None = None     # gehaltene Basissteigung (Stärke, Stufung, Ratenbegrenzung)
        self._terrain_t = 0.0
        self._source_since: float | None = None
        self._source_periods: list[dict] = []
        self._force_speed = False           # nächster Tempo-Sollwert wird auch ohne Änderung gesendet (Grenze kappen)
        self._force_incline = False
        self._last_sent_speed: float | None = None
        self._last_sent_incline: float | None = None
        self._last_speed_cmd_t = 0.0
        self._last_incline_cmd_t = 0.0
        self._speed_sent_for_step = False
        self._incline_sent_for_step = False
        self._cmd_failures = 0
        self._last_push = 0.0
        self._end_task = None
        self._hr_sum_s = 0.0                # Integral HF * Zeit (bpm * s)
        self._hr_time_s = 0.0
        self._hr_max: int | None = None
        self._hr_seen = False               # überhaupt schon ein Wert in diesem Training
        self._hr_missing_s = 0.0            # Dauer ohne gültigen Wert seit dem letzten Wert
        self._hr_alerted = False
        # Lange Pause (Entscheidung des Nutzers 06.12.2026): Beginn der aktuellen Pause (time.monotonic, echte Sekunden) und
        # Zähler der Pausen; `link_released` = die Verbindung zum Gerät wurde in der Pause GEWOLLT getrennt (kein
        # Verbindungsverlust, keine Wiederverbindung; gesetzt/gelöscht nur vom Dienst, siehe web/state.py).
        self.paused_since: float | None = None
        self.pause_episode = 0
        self.link_released = False
        self._skip_stop = False             # Ende ohne STOP-Befehl (Band stand nachweislich, Verbindung gewollt getrennt)
        self._lost_prev: EngineState | None = None     # Zustand vor connection_lost
        self._lost_acc = 0.0                # Zeit in connection_lost (wird nur bei Weiterlaufen gutgeschrieben)
        self._reconnect: dict | None = None
        self._listen_idle = 0
        self._listen_reason: str | None = None      # reconnect_long | status_stale
        self._stale_since: float | None = None      # Uhr beim Wechsel in listen_only mit Grund status_stale
        self._resumed_at: float | None = None
        self._last_turn_time: float | None = None
        self._route_turn: dict | None = None
        self._ghost: GhostRunner | None = None     # H12: wird mit load() verworfen, danach `set_ghost()`
        self._ghost_segments: list[dict] | None = None
        self._ghost_t = 0.0                 # H12: Geist-Zeit = Trainingszeit nur im Zustand running
        self._course_walk = False           # Strecke ablaufen (siehe Abschnitt am Ende der Bedienung)
        self._cw_idle = 0
        self._cw_run_ticks = 0
        self._cw_seen_stopped = True
        self._cw_cap_t: float | None = None
        self._cw_last_stop_ok: bool | None = None
        self._cw_cmds_off = False           # Steigungsbefehle wiederholt abgelehnt: nicht mehr senden

    @property
    def state(self) -> EngineState:
        return self._state

    def _set_state(self, new: EngineState) -> None:
        if new == self._state:
            return
        self._account()                     # Zeit bis zum Wechsel noch dem alten Zustand zurechnen
        log.info("Engine: %s -> %s", self._state.value, new.value)
        old = self._state
        if new == S.connection_lost:
            self._lost_prev, self._lost_acc = old, 0.0
        if new != S.listen_only:
            self._clear_alarm("listen_only")
        if new == S.paused:
            self.paused_since, self.pause_episode = time.monotonic(), self.pause_episode + 1
        elif old == S.paused:
            self.paused_since, self.link_released = None, False     # jeder Wechsel aus der Pause setzt zurück
        self._state = new
        if new == S.paused and self._course_walk:       # Strecke ablaufen: Weiter erst, wenn das Band einmal stand
            self._cw_seen_stopped, self._cw_run_ticks = not self._belt_running_now(), 0
        if self._t0 is not None:
            self.recorder.event("state", f"Zustand {STATE_TEXT[new]} ({new.value})", self._elapsed)
        self._push_snapshot()

    def _real(self, training_s: float) -> float:
        """Trainingszeit -> Echtzeit (Zeitraffer), mit kleiner Untergrenze."""
        return max(0.005, training_s / self.time_scale)

    def _engine_t(self) -> float:
        return 0.0 if self._t0 is None else (self._clock() - self._t0) * self.time_scale

    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)
        return t

    # ------------------------------------------------------------------ Alarme und Hinweise
    def _alarm(self, kind: str, message: str, level: str = "warning") -> None:
        log.warning("Alarm %s: %s", kind, message)
        quiet = kind in QUIET_KINDS and self._state in LOADABLE      # nur Darstellung, s. `_presented_alarm`
        for a in self.alarms:
            if a["kind"] == kind and a["active"]:
                a["message"] = message
                a["quiet"] = bool(a.get("quiet")) and quiet     # einmal im Training laut, bleibt laut
                break
        else:
            self.alarms.append({"kind": kind, "message": message, "level": level, "quiet": quiet,
                                "t": round(self._elapsed, 1), "wallclock": utc_now_iso(), "active": True})
        if self._t0 is not None:
            self.recorder.event("alarm", f"{kind}: {message}", self._elapsed)
        self._push_snapshot()

    def _presented_alarm(self, a: dict) -> dict:
        """Alarm für den Snapshot. Im Leerlauf (idle/ready/finished/aborted) angezeigte Verbindungs-/Statusmeldungen, die
        auch im Leerlauf ausgelöst wurden, erscheinen ruhig (info, sachlicher Text). Mit Trainingsstart (ACTIVE) gilt
        wieder die gespeicherte Stufe. Gespeichert/aufgezeichnet wird unverändert."""
        out = dict(a)
        if out.pop("quiet", False) and self._state in LOADABLE and out["kind"] in QUIET_KINDS:
            out["level"] = "info"
            out["message"] = QUIET_KINDS[out["kind"]]
        return out

    def _clear_alarm(self, *kinds: str) -> None:
        for a in self.alarms:
            if a["kind"] in kinds:
                a["active"] = False

    def _hint(self, text: str) -> None:
        if text not in self.hints:
            self.hints.append(text)
            del self.hints[:-MAX_HINTS]

    # ------------------------------------------------------------------ Laden und Vorbereiten
    def load(self, workout: Workout, user: UserProfile) -> None:
        """Workout für den Nutzer auflösen; Nutzergrenzen gehen in den SafetyGuard."""
        if self._state not in LOADABLE:
            raise EngineError(f"Workout kann im Zustand „{STATE_TEXT[self._state]}“ nicht geladen werden")
        if workout.sport != self.sport:
            raise EngineError("Workout und Sportart der Engine passen nicht zusammen")
        steps = resolve(workout, user)
        if not steps:
            raise EngineError("Das Workout enthält keine Schritte")
        self.guard.set_user_limits(user.max_speed_kmh, user.max_incline_pct)
        self._reset_run()
        self.course3d = self.course3d_choice = self._alt_cache = self._route = self._arch = None
        self.workout, self.user, self.steps = workout, user, steps
        for s in steps:
            for n in s.notes:
                self._hint(n)
        self._state = S.idle
        self._push_snapshot()

    def set_course3d(self, course: dict, choice: dict, *, incline_source: str = "plan",
                     terrain_strength_pct: float = 100.0) -> None:
        """3D-Kurs zum geladenen Training. Nach `load()` aufrufen. Ohne `incline_source="terrain"` reine Anzeige ohne
        Wirkung auf die Steuerung; mit „terrain“ (H11b) kommt die Basissteigung aus dem Gelände des Wegenetzes."""
        if incline_source not in INCLINE_SOURCES:
            raise EngineError("Steigungsquelle: plan oder terrain erwartet")
        if incline_source == "terrain" and not isinstance(course.get("network"), dict):
            raise EngineError("Der Modus „Insel steuert Steigung“ braucht einen Kurs mit Wegenetz")
        # Geometrie-Angaben für den späteren FIT-/Historien-Nachbau (H10), ohne den Kurs selbst zu speichern
        info = self._info_of(course)
        self.course3d, self.course3d_choice, self._alt_cache = course, {**choice, **info}, None
        self._route = self._arch = None
        if isinstance(course.get("archipelago"), dict):       # H16a: Archipel (Inseln über Fähren verbunden)
            from ..courses import archipelago, catalog
            try:
                mode = "terrain" if incline_source == "terrain" else archipelago.mode_of_course(course)
                self._arch = archipelago.build_run(course, choice.get("route_id"), mode, catalog.get_course)
                self._route = self._arch.tracker
            except Exception:       # noqa: BLE001
                log.exception("Archipel-Netz nicht nutzbar")
        elif isinstance(course.get("network"), dict):
            try:
                self._route = RouteTracker(Network(course["network"]), choice.get("route_id"))
            except Exception:       # noqa: BLE001 - ohne gültiges Wegenetz bleibt die Strecke eine einfache Runde
                log.exception("Wegenetz des 3D-Kurses nicht nutzbar")
        if incline_source == "terrain":
            if self._route is None:
                raise EngineError("Das Wegenetz des Kurses ist nicht nutzbar")
            self._terrain_strength = self._clean_strength(terrain_strength_pct)
            self._set_incline_source("terrain")

    def _follow_altitude(self) -> float:
        """Aus der echten Steigung aufsummierte Höhe (wie in summary/FIT, inkl. Ausreißerfilter), je Probenzahl gemerkt."""
        rows = [r for r in self.recorder.samples if r.get("state") in ACTIVE_SAMPLE_STATES]
        if self._alt_cache is not None and self._alt_cache[0] == len(rows):
            return self._alt_cache[1]
        alts = relative_altitudes(
            [(r.get("distance_m"), r["incline_meas_pct"] if r.get("incline_meas_pct") is not None
              else r.get("incline_set_pct")) for r in rows],
            [r.get("elapsed_s") or 0.0 for r in rows])
        alt = alts[-1] if alts else 0.0
        self._alt_cache = (len(rows), alt)
        return alt

    def _course_position(self) -> tuple[str, float]:
        """(Positionierung, Lage in m auf dem 3D-Kurs): intervallgenau bzw. distanzgenau (nur mit gewähltem Kurs)."""
        c = self.course3d
        positioning = positioning_for(c["kind"])
        if positioning == "interval" and len(c.get("steps") or []) == len(self.steps) and self.steps:
            done = self._state == S.finished and self._outcome == "finished"
            return positioning, interval_position(c, self._step_idx, self._progress(self._step()), finished=done)
        return "distance", distance_position(c, self._distance)

    def _course_progress_m(self) -> float | None:
        """Lage auf dem 3D-Kurs für die Aufzeichnung (Spalte `course_progress_m`); None ohne Kurs."""
        self._sync_island()
        if self.course3d is None:
            return None
        try:
            return round(self._course_position()[1], 1)
        except Exception:       # noqa: BLE001 - die Aufzeichnung darf nie an der Anzeige scheitern
            log.exception("course_progress_m konnte nicht berechnet werden")
            return None

    def _sync_island(self) -> None:
        """H16a: Auf dem Archipel gehört `course3d` zur Insel unter der Figur (Wechsel in der Mitte der Überfahrt)."""
        arch = self._arch
        if arch is None or self.course3d is None:
            return
        try:
            island = arch.tracker.island_at(self._distance)
            if island != (self.course3d.get("archipelago") or {}).get("island"):
                self.course3d, self._alt_cache = arch.course(island), None
        except Exception:       # noqa: BLE001 - die Anzeige darf das Training nie stören
            log.exception("Inselwechsel konnte nicht berechnet werden")

    def _scene3d(self) -> dict | None:
        self._sync_island()
        c = self.course3d
        if c is None:
            return None
        try:
            positioning, pos = self._course_position()
            follow = self._follow_altitude() if (c.get("elevation") or {}).get("mode") == "follow_incline" else None
            out = scene_state(c, positioning=positioning, progress_m=pos, follow_altitude_m=follow)
        except Exception:       # noqa: BLE001 - die Anzeige darf das Training nie stören
            log.exception("scene3d konnte nicht berechnet werden")
            return None
        try:        # H12: Geist auf dem Kurs; Fehler lassen nur diese Felder weg
            out.update(self._ghost_scene(c, positioning))
        except Exception:       # noqa: BLE001
            log.exception("Geist konnte nicht auf dem Kurs platziert werden")
        rt = self._route
        if rt is not None:
            try:        # Wegenetz (H11): Fehler lassen nur diese Felder weg
                if self._arch is not None:      # H16a: Insel, Überfahrt (Fortschritt 0-1) und nächste Überfahrt zum Vorladen
                    loc = rt.locate(self._distance)
                    edge_id, offset = loc["edge_id"], loc["offset"]
                    out.update(island=loc["island"], transfer=loc["transfer"],
                               archipelago=c["archipelago"]["id"])
                    nxt = rt.next_transfer(self._distance)
                    if nxt is not None:
                        out["next_island"] = {**nxt, "course_id": self._arch.course_id(nxt["to"])}
                else:
                    edge_id, offset = rt.position(self._distance)
                out.update(edge_id=edge_id, edge_offset_m=round(offset, 1), route_distance_m=round(self._distance, 1))
                out["can_turn"] = (self._state in (S.running, S.paused) and rt.can_turn(self._distance)
                                   and (self._last_turn_time is None or time.monotonic() - self._last_turn_time >= 0.8))
                if self._route_turn is not None:
                    out["route_turn"] = self._route_turn
                if self._route_turn is not None or rt.deviates:
                    out["route_segments"] = self._display_route_segments()
                junction = rt.next_junction(self._distance)
                display_edge = edge_id.removesuffix("~r")
                if self._arch is not None and (out.get("transfer") or (
                        not edge_id.endswith("~r") and display_edge.startswith(("steg_ab", "ueberfahrt_ab")))):
                    junction = None             # H16a: auf dem Steg und während der Überfahrt keine Kreuzungswahl einblenden
                if junction is not None:
                    out["next_junction"] = junction
                rp = rt.route_progress(self._distance)
                if rp is not None:
                    out["route_progress"] = rp
                if (c.get("elevation") or {}).get("mode") != "follow_incline":
                    prof = rt.route_profile(self._distance)
                    if prof:
                        out["route_profile"] = prof
            except Exception:       # noqa: BLE001
                log.exception("Wegenetz konnte nicht ausgewertet werden")
        return out

    def _display_route_segments(self) -> list[dict]:
        """Tatsächlich gelaufene Abschnitte für die Wiedergabe in der aktuellen Inselansicht."""
        rt = self._route
        if rt is None:
            return []
        rt.advance(self._distance)
        island = rt.island_at(self._distance) if self._arch is not None else None
        rows = []
        for seg in rt.segments:
            if seg.end_m < self._distance - 1500 or seg.start_m > self._distance:
                continue
            pieces = [(seg.start_m, seg.end_m)]
            if self._arch is not None and rt.net.edges[seg.edge_id].get("transfer"):
                from ..courses.archipelago import FIRST_M
                split = seg.start_m + FIRST_M - seg.edge_offset_m
                if seg.start_m < split < seg.end_m:
                    pieces = [(seg.start_m, split), (split, seg.end_m)]
            for start, end in pieces:
                offset = seg.edge_offset_m + start - seg.start_m
                edge_id = seg.edge_id
                if self._arch is not None:
                    loc = rt.locate(start)
                    if loc["island"] != island:
                        continue
                    edge_id, offset = loc["edge_id"], loc["offset"]
                row = {"edge_id": edge_id, "start_m": start, "length_m": end - start}
                if offset:
                    row["edge_offset_m"] = offset
                if island is not None:
                    row["island"] = island
                rows.append(row)
        return rows

    def _course_edge_id(self) -> str | None:
        """Kante des Wegenetzes unter der Figur für die Aufzeichnung (Spalte `course_edge_id`); None ohne Netz."""
        if self._route is None:
            return None
        try:
            return self._route.position(self._distance)[0]
        except Exception:       # noqa: BLE001 - die Aufzeichnung darf nie an der Anzeige scheitern
            log.exception("course_edge_id konnte nicht berechnet werden")
            return None

    # ------------------------------------------------------------------ Geist (H12)
    def set_ghost(self, spec: dict | None) -> None:
        """Geister-Tempomacher setzen (nach `load()`); nur Anzeige, sendet nie etwas ans Laufband. `spec`:
        {mode: best|last|pace, label, pace_s_per_km (nur pace), series: [(t, d), ...] (best/last), source_run_id?}.
        None schaltet den Geist aus. Die Zeitreihe wird hier übergeben, während des Laufs werden keine Dateien gelesen."""
        if spec is None:
            self._ghost = None
            self._ghost_segments = None
            return
        mode = spec.get("mode")
        if mode not in GHOST_MODES:
            raise EngineError("Geist: Modus best, last oder pace erwartet")
        if mode == "pace":
            pace = spec.get("pace_s_per_km")
            if (isinstance(pace, bool) or not isinstance(pace, (int, float)) or not math.isfinite(pace)
                    or not GHOST_PACE_MIN_S <= pace <= GHOST_PACE_MAX_S):
                raise EngineError("Geist: Pace von 2:30 bis 15:00 min/km erwartet")
            self._ghost = GhostRunner(mode, str(spec.get("label") or f"Pace {format_pace(float(pace))} min/km"),
                                      pace_s_per_km=float(pace))
        else:
            self._ghost = GhostRunner(mode, str(spec.get("label") or "Früherer Lauf"), series=spec.get("series"),
                                      source_run_id=spec.get("source_run_id"))
        self._ghost_segments = None
        raw_segments = spec.get("route_segments") if mode != "pace" else None
        if isinstance(raw_segments, list):
            try:
                rows = []
                for row in raw_segments:
                    if not isinstance(row, dict) or not isinstance(row.get("edge_id"), str):
                        raise ValueError("ungültige Kante")
                    start = float(row["start_m"])
                    length = float(row["length_m"])
                    offset = float(row.get("edge_offset_m", 0))
                    if (not all(math.isfinite(x) for x in (start, length, offset)) or start < 0 or length < 0
                            or offset < 0 or (rows and start < rows[-1]["start_m"])):
                        raise ValueError("ungültiger Abschnitt")
                    rows.append({**row, "start_m": start, "length_m": length, "edge_offset_m": offset})
                self._ghost_segments = rows or None
            except (TypeError, ValueError, KeyError, OverflowError):
                log.warning("Geist: ungültige aufgezeichnete Routenfolge")
        self._ghost_t = 0.0

    def _ghost_matches_route(self) -> bool:
        if self._ghost is None or self._ghost.mode == "pace" or self._route is None:
            return True
        if not self._ghost_segments:
            return not self._route.deviates
        actual = self._route.summary(self._distance)["edges"]
        expected = self._ghost_segments
        # Ein Wendepunkt ist nicht metergenau reproduzierbar. Bis 10 m Unterschied
        # gelten dieselben Abschnitte als vergleichbar; abweichende Wege nicht.
        # Abweichende Abzweigungen sofort erkennen; nur eine Wendung auf derselben
        # Kante erhält die Toleranz für geringfügig unterschiedliche Wendepunkte.
        def current(rows):
            return next((r for r in reversed(rows) if r["start_m"] <= self._distance), None)
        x, y = current(actual), current(expected)
        if x and y and (x.get("island"), x.get("edge_id")) != (y.get("island"), y.get("edge_id")):
            base = lambda eid: eid[:-2] if eid.endswith("~r") else eid
            if x.get("island") != y.get("island") or base(x["edge_id"]) != base(y["edge_id"]):
                return False
        limit = max(0.0, self._distance - 10.0)
        a = [r for r in actual if float(r.get("start_m", 0)) <= limit]
        b = [r for r in expected if float(r.get("start_m", 0)) <= limit]
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if (x.get("island"), x.get("edge_id")) != (y.get("island"), y.get("edge_id")):
                return False
            if abs(float(x.get("start_m", 0)) - float(y.get("start_m", 0))) > 10:
                return False
            if abs(float(x.get("edge_offset_m", 0)) - float(y.get("edge_offset_m", 0))) > 10:
                return False
        return True

    def _ghost_state(self) -> dict | None:
        g = self._ghost
        if g is None or not self._ghost_matches_route():
            return None
        t = self._ghost_t
        gd = g.distance_at(t)
        tg = g.time_at(self._distance)
        return {"mode": g.mode, "label": g.label, "distance_m": round(gd, 1),
                "gap_m": round(self._distance - gd, 1),
                "gap_s": None if tg is None else round(tg - t, 1),      # positiv: du bist vorn (Geist braucht noch so lange)
                "finished": g.finished_at(t)}

    def _ghost_course_position(self, c: dict, positioning: str, gd: float) -> float:
        """Lage des Geists auf dem 3D-Kurs. Distanzgenau wie die eigene Figur; bei intervallgenauer Positionierung wird
        die Geist-Distanz über die geplanten Schrittdistanzen den Kursabschnitten zugeordnet (wie bei der eigenen Figur)."""
        if positioning == "interval" and len(c.get("steps") or []) == len(self.steps) and self.steps:
            cum = 0.0
            for k, st in enumerate(self.steps):
                dist = st.est_distance_m if st.est_distance_m is not None else (st.distance_m or 0.0)
                if dist > 0 and gd < cum + dist:
                    return interval_position(c, k, (gd - cum) / dist, finished=False)
                cum += dist
            return interval_position(c, 0, 0.0, finished=True)
        return distance_position(c, gd)

    def _ghost_scene(self, c: dict, positioning: str) -> dict:
        g = self._ghost
        if g is None or not self._ghost_matches_route():
            return {}
        gd = g.distance_at(self._ghost_t)
        out = {"ghost_progress_m": round(self._ghost_course_position(c, positioning, gd), 1)}
        if self._route is not None:
            out["ghost_route_distance_m"] = round(gd, 1)
            if self._ghost_segments:
                island = self._route.island_at(self._distance) if self._arch is not None else None
                out["ghost_route_segments"] = self._ghost_display_segments(island)
        return out

    def _ghost_display_segments(self, island: str | None) -> list[dict]:
        if island is None:
            gd = self._ghost.distance_at(self._ghost_t) if self._ghost else 0.0
            return [r for r in self._ghost_segments or []
                    if r["start_m"] + r["length_m"] >= gd - 1500 and r["start_m"] <= gd + 3000]
        from ..courses.archipelago import FIRST_M, TRANSFER_BY_ID
        rows = []
        ghost_distance = self._ghost.distance_at(self._ghost_t) if self._ghost else 0.0
        for row in self._ghost_segments or []:
            if row["start_m"] + row["length_m"] < ghost_distance - 1500 or row["start_m"] > ghost_distance + 3000:
                continue
            if row.get("island") == island:
                rows.append(row)
                continue
            transfer = TRANSFER_BY_ID.get(row.get("edge_id")) if row.get("island") is None else None
            if not transfer:
                continue
            start, length = float(row["start_m"]), float(row["length_m"])
            offset = float(row.get("edge_offset_m", 0))
            for lo, hi, course, edge in (
                (0.0, FIRST_M, transfer["from_course"], "ueberfahrt_ab" + transfer["from_site"]),
                (FIRST_M, float(transfer["length_m"]), transfer["to_course"], "ueberfahrt_an" + transfer["to_site"]),
            ):
                a, b = max(offset, lo), min(offset + length, hi)
                if course == island and b > a:
                    part = {"edge_id": edge, "start_m": start + a - offset, "length_m": b - a, "island": island}
                    if a > lo:
                        part["edge_offset_m"] = a - lo
                    rows.append(part)
        return rows

    # ------------------------------------------------------------------ Insel-Modus (H11b)
    def _island_mode(self) -> str | None:
        c = self.course3d
        if c is None or self._route is None or c.get("kind") not in ("island_fixed", "island_follow"):
            return None
        if c["kind"] == "island_follow":
            return "follow"
        return "terrain" if self._incline_source == "terrain" else "scenery"

    def _island_state(self) -> dict:
        active = self._terrain_active()
        return {"island_mode": self._island_mode(), "incline_source": self._incline_source,
                "terrain_strength_pct": self._terrain_strength,
                "terrain_raw_pct": self._terrain_raw if active else None,
                "terrain_incline_pct": self._terrain_base if active else None,
                "terrain_sent_pct": self._last_sent_incline if active else None}

    def _plan_incline_base(self, step: ResolvedStep) -> float:
        return step.incline_start_pct + (step.incline_end_pct - step.incline_start_pct) * self._progress(step)

    def _guarded_incline(self, base: float) -> float:
        v = round(base + self._off_incline, 1)
        try:
            return self.guard.check_incline(v, True).value
        except (LimitViolation, InclineNotAllowed):
            return v

    def island_mode_preview(self, mode: str, strength: float | None = None) -> dict:
        """Steigung, die beim Wechsel in `mode` (mit `strength`) gesetzt würde, im Vergleich zur jetzigen
        (`incline_pct`, `current_pct`, `changes` ab 0,5 %). Ändert nichts."""
        step = self._step()
        if mode == "terrain":
            st = self._terrain_strength if strength is None else self._clean_strength(strength)
            new = self._guarded_incline(band_incline_pct(raw_slope_pct(self._route, self._distance), st))
        else:
            new = self._guarded_incline(self._plan_incline_base(step))
        cur = self._guarded_incline(self._incline_base(step))
        return {"incline_pct": new, "current_pct": cur, "changes": abs(new - cur) >= TERRAIN_MIN_DELTA_PCT - 1e-9}

    async def set_island_mode(self, mode: str, course: dict, *, strength: float | None = None,
                              confirm: bool = False) -> dict:
        """Insel-Modus wechseln (Kulisse | Weg folgt Band | Insel steuert Steigung), auch während des Trainings. Der
        `RouteTracker` (Position, Wahlen) bleibt erhalten; `course` ist der Kurs des neuen Modus (gleiches Wegenetz).
        Ändert der Wechsel die Bandsteigung bei laufendem Training mit ERG an, braucht er `confirm` (sonst
        `ConfirmRequired` mit Vorschau). Die Steigung geht nur über `_apply_targets` ans Band."""
        if mode not in ISLAND_MODES:
            raise EngineError("Insel-Modus: scenery, follow oder terrain erwartet")
        if self.workout is None or self._state not in (S.ready, S.running, S.paused):
            raise EngineError(f"Insel-Modus im Zustand „{STATE_TEXT[self._state]}“ nicht umschaltbar")
        current = self._island_mode()
        if current is None or self.course3d_choice is None:
            raise EngineError("Kein Insel-Kurs mit Wegenetz geladen")
        if self._course_walk and mode != "terrain":
            raise EngineError("Strecke ablaufen: Die Steigung kommt immer aus dem Gelände (nur die Stärke ist änderbar)")
        new_strength = self._terrain_strength if strength is None else self._clean_strength(strength)
        if mode == current and (mode != "terrain" or new_strength == self._terrain_strength):
            return self.island_mode_preview(mode)
        want_kind = ISLAND_MODE_KINDS[mode]
        want_course_kind = "island_follow" if mode == "follow" else "island_fixed"
        if course.get("kind") != want_course_kind or not isinstance(course.get("network"), dict):
            raise EngineError("Der Kurs passt nicht zum Insel-Modus")
        if self._arch is not None:      # H16a: der Kurs ist der erweiterte Kurs der aktuellen Insel im neuen Modus
            island = self._arch.tracker.island_at(self._distance)
            if course.get("id") != self._arch.course_id(island, mode):
                raise EngineError("Der Kurs passt nicht zur Insel unter der Figur")
        elif set(Network(course["network"]).edges) != set(self._route.net.edges):
            raise EngineError("Das Wegenetz des neuen Kurses passt nicht zum laufenden Training")
        preview = self.island_mode_preview(mode, new_strength)
        if not confirm and self._erg and self._state == S.running and preview["changes"]:
            raise ConfirmRequired(f"Die Steigung wird auf {de(preview['incline_pct'])} % gesetzt - bitte bestätigen",
                                  preview)
        async with self._cmd_lock:
            self.course3d, self._alt_cache = course, None
            if self._arch is not None:      # Startkurs der Auswahl im neuen Modus (stabile Kurs-ID für Geist und Historie)
                self._arch.mode = mode
                start = self._arch.course(self._arch.start_island, mode)
                self.course3d_choice = {**self.course3d_choice, "kind": want_kind, "id": start["id"], **self._info_of(start)}
            else:
                self.course3d_choice = {**self.course3d_choice, "kind": want_kind, "id": course["id"],
                                        **self._info_of(course)}
            if self._incline_source == "terrain":
                self._set_incline_source("plan")        # schließt den Zeitraum mit der bisherigen Stärke ab
            if mode == "terrain":
                self._terrain_strength = new_strength
            self._set_incline_source("terrain" if mode == "terrain" else "plan")
            self._terrain_reset()
            if self._erg:
                self._force_incline = True
            text = {"scenery": "Insel-Modus: Kulisse (Steigung aus dem Plan)",
                    "follow": "Insel-Modus: Weg folgt Band (Steigung aus dem Plan)",
                    "terrain": f"Insel-Modus: Insel steuert Steigung (Gelände, Stärke {de(self._terrain_strength, 0)} %)"
                    }[mode]
            if not self._erg:
                text += " - ERG aus, keine Steigungsbefehle"
            self._event(text)
            self.recorder.event("incline_source", text, self._elapsed)
            self._push_snapshot()
        if self._state == S.running and self._erg:
            await self._apply_targets()
        return preview

    @staticmethod
    def _info_of(course: dict) -> dict:
        return {"name": course.get("name"), "length_m": course.get("length_m"), "closed": bool(course.get("closed")),
                "seed": (course.get("scenery") or {}).get("seed")}

    def route_choice(self, node_id: str, edge_id: str) -> dict:
        """Wahl für die nächste Kreuzung des Wegenetzes (nur Anzeige und Aufzeichnung, keine Wirkung auf das Band).
        `EngineError` ohne Wegenetz bzw. nach Trainingsende, sonst `RouteChoiceError` (siehe network.RouteTracker.choose)."""
        if self._route is None:
            raise EngineError("Der gewählte Kurs hat kein Wegenetz")
        if self._state in (S.finished, S.aborted):
            raise EngineError("Das Training ist beendet")
        return self._route.choose(self._distance, node_id, edge_id)

    def turn_around(self) -> dict:
        """Richtung auf dem Wegenetz ändern, ohne einen Laufbandbefehl auszulösen."""
        if self._route is None:
            raise EngineError("Der gewählte Kurs hat kein Wegenetz")
        if self._state not in (S.running, S.paused):
            raise EngineError("Wenden ist nur im laufenden oder pausierten Training möglich")
        now = time.monotonic()
        if self._last_turn_time is not None and now - self._last_turn_time < 0.8:
            raise EngineError("Bitte vor dem nächsten Wenden kurz warten")
        if not self._route.can_turn(self._distance):
            raise EngineError("Wenden ist auf diesem Abschnitt nicht möglich")
        result = self._route.turn(self._distance)
        self._last_turn_time = now
        self._route_turn = result
        self._push_snapshot()
        return result

    async def prepare(self, *, defer_band: bool = False) -> PrepareReport:
        """Verbinden (falls nötig), Laufband vorbereiten. Nicht bereit: Meldung, Zustand bleibt idle.

        `defer_band`: Ist das Band nicht verbunden, wird es hier NICHT verbunden (Entscheidung des Nutzers, 03.12.2026:
        Verbindung erst beim Start). Zustand wird „bereit“; die Vorbereitung des Bandes folgt beim Start über
        `prepare_band()`. Ist das Band schon verbunden, läuft die Vorbereitung wie immer."""
        if self.workout is None:
            raise EngineError("Zuerst Workout und Nutzer laden")
        if self._state not in (S.idle, S.ready):
            raise EngineError(f"Vorbereiten im Zustand „{STATE_TEXT[self._state]}“ nicht möglich")
        if defer_band and not self.tm.connected:
            self.band_prepared = False
            self._set_state(S.ready)
            self._cw_watch_start()          # Strecke ablaufen: Start folgt über „Start“ (verbindet dann)
            return PrepareReport(ready=True)
        if not self.tm.connected:
            await self.tm.connect()
        rep = await self.tm.prepare()
        self._apply_prepare_report(rep)
        if rep.ready and not self.tm.fault:
            self.band_prepared = True
            self._set_state(S.ready)
            self._cw_watch_start()          # Strecke ablaufen: auf den Start an der Konsole warten
        else:
            self._set_state(S.idle)
            if not rep.messages:
                self._hint("Laufband nicht startbereit")
        return rep

    def _apply_prepare_report(self, rep: PrepareReport) -> None:
        self.prepare_report = rep
        self._errorlog_at_start = list(rep.errorlog)
        for m in rep.messages:
            self._hint(m)

    async def prepare_band(self) -> PrepareReport:
        """Vorbereitung des (inzwischen verbundenen) Bandes nachholen: beim Start nach einem Laden ohne Bandkontakt
        (`prepare(defer_band=True)`). Der Zustand bleibt „bereit“; `band_prepared` sagt, ob START möglich ist.

        Auch in der Pause (nach gewolltem Trennen, „Fortsetzen“ verbindet neu): dieselbe Vorbereitung (FTMS-Init, Status),
        der Zustand bleibt „pausiert“, die Fehlerspeicher-Basis des Trainings bleibt erhalten."""
        if self._state == S.paused:
            baseline = list(self.tm.errorlog_at_start or [])
            rep = await self.tm.prepare()
            self.tm.errorlog_at_start = baseline
            for m in rep.messages:
                self._hint(m)
            self.band_prepared = bool(rep.ready and not self.tm.fault)
            return rep
        if self._state != S.ready:
            raise EngineError(f"Vorbereiten im Zustand „{STATE_TEXT[self._state]}“ nicht möglich")
        rep = await self.tm.prepare()
        self._apply_prepare_report(rep)
        self.band_prepared = bool(rep.ready and not self.tm.fault)
        return rep

    # ------------------------------------------------------------------ Start
    async def start(self) -> None:
        if self._course_walk and self._state in (S.starting, S.running):
            return                          # Strecke ablaufen: läuft schon (Doppelklick / Start an der Konsole erkannt)
        if self._course_walk and self._state == S.ready and self._belt_running_now():
            return                          # Band läuft schon (Start an der Konsole): `_cw_loop` beginnt, kein zweiter START
        if self._state != S.ready:
            raise EngineError(f"Start nur im Zustand „bereit“ möglich (aktuell: {STATE_TEXT[self._state]})")
        self._t0 = self._clock()
        self._started_wall = datetime.now(timezone.utc)
        self._set_state(S.starting)
        try:
            await self.tm.start()
        except (StartNotAllowed, CommandNotAllowed):
            if self._state != S.starting:   # STOP kam während START: Ende läuft/ist erfolgt
                await self._safe_stop()
                return
            self._t0 = None                 # nichts gesendet: zurück auf bereit
            self._set_state(S.ready)
            if self._course_walk and (self.tm.telemetry.state or "").startswith(P.RUNNING_STATE_PREFIX):
                return                      # Start an der Konsole kam zuvor: `_cw_loop` beginnt, kein zweiter START
            raise
        except Exception as e:      # noqa: BLE001 - unklar, ob START ankam: STOP und Historie
            self._alarm("start_failed", f"START fehlgeschlagen: {e}", "critical")
            await self._end("aborted", f"START fehlgeschlagen: {e}")
            raise
        if self._state != S.starting:       # STOP/Ende während START: Band nicht laufen lassen
            await self._safe_stop()
            return
        self._loop_task = asyncio.get_running_loop().create_task(self._run_loop())
        if self._course_walk:
            if self.CW_START_HINT in self.hints:
                self.hints.remove(self.CW_START_HINT)
            self._hint(self.CW_TEMPO_HINT)  # Das Band läuft mit dem Starttempo des Geräts: kein Tempo-Befehl der App

    async def _wait_belt_running(self, timeout_s: float, state: EngineState) -> bool:
        """Wartet (Echtzeit), bis das Band läuft. False bei Zeitüberschreitung, Fehler oder Zustandswechsel."""
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            if self._state != state:
                return False
            t = self.tm.telemetry
            if t.fault or self.tm.fault:
                return False
            if (t.state or "").startswith(P.RUNNING_STATE_PREFIX) and (t.speed_meas_kmh or 0) > P.BELT_THRESHOLD_KMH:
                return True
            await asyncio.sleep(0.02)
        return False

    # ------------------------------------------------------------------ Hauptschleife
    async def _run_loop(self) -> None:
        try:
            if not await self._wait_belt_running(BELT_UP_TIMEOUT_S, S.starting):
                if self._state == S.starting:
                    await self._end("aborted", "Band lief nach START nicht an")
                return
            self._last_acct = self._clock()
            self._last_sent_speed = None
            self._last_sent_incline = None
            self._set_state(S.running)
            self._last_acct = self._clock()
            self._begin_step(0)
            self._event("Training gestartet")
            while self._state not in ENDED:
                await asyncio.sleep(self._real(self.tick_s))
                await self._tick()
        except asyncio.CancelledError:
            raise
        except Exception as e:      # noqa: BLE001
            log.exception("Fehler in der Engine-Schleife")
            self._alarm("internal_error", f"Interner Fehler: {type(e).__name__}: {e}", "critical")
            await self._end("aborted", f"Interner Fehler: {type(e).__name__}: {e}")

    def _event(self, message: str) -> None:
        self.recorder.event("info", message, self._elapsed)

    # ------------------------------------------------------------------ Herzfrequenz (nur Anzeige/Aufzeichnung)
    def _hr_bpm(self) -> int | None:
        """Aktueller Wert der HF-Quelle; jeder Fehler der Quelle ergibt None (stört nie das Training)."""
        if self.hr_source is None:
            return None
        try:
            v = self.hr_source()
            return int(round(v)) if v is not None else None
        except Exception:       # noqa: BLE001
            log.debug("HF-Quelle liefert einen Fehler", exc_info=True)
            return None

    def _hr_info(self) -> dict | None:
        if self.hr_source is None:
            return None
        bpm = self._hr_bpm()
        status: dict = {}
        if self.hr_status is not None:
            try:
                status = dict(self.hr_status() or {})
            except Exception:       # noqa: BLE001
                status = {}
        hr_max = self.user.hr_max if self.user else None
        return {"bpm": bpm, "connected": bool(status.get("connected", bpm is not None)),
                "state": status.get("state", "connected" if bpm is not None else "none"),
                "zone": hr_zone(bpm, hr_max), "hr_max": hr_max}

    def _hr_track(self, dt: float, bpm: int | None) -> None:
        """Mittel/Maximum und Hinweis bei Ausfall (nur Hinweis, keine Alarmreaktion)."""
        if bpm is not None:
            self._hr_sum_s += bpm * dt
            self._hr_time_s += dt
            self._hr_max = bpm if self._hr_max is None else max(self._hr_max, bpm)
            if self._hr_alerted:
                self._hr_alerted = False
                self._event("Herzfrequenz: Signal wieder da")
            self._hr_seen = True
            self._hr_missing_s = 0.0
        elif self._hr_seen:
            self._hr_missing_s += dt
            if self._hr_missing_s >= HR_LOSS_NOTICE_S and not self._hr_alerted:
                self._hr_alerted = True
                self._hint("Herzfrequenz: kein Signal (Gurt prüfen) - das Training läuft normal weiter")
                self._event("Herzfrequenz: Signal verloren")

    def _live_power_w(self) -> float | None:
        """Aktuelle Leistung in Watt für Live-Durchschnitte (nur Radtraining)."""
        return None

    def _account(self) -> None:
        """Rechnet die seit dem letzten Aufruf vergangene Zeit dem Training zu - nur im Zustand running."""
        now = self._clock()
        if self._state == S.running and self._last_acct is not None:
            dt = (now - self._last_acct) * self.time_scale
            dist_before = self._distance
            speed = 0.0
            bpm: int | None = None
            if dt > 0:
                speed = self.tm.telemetry.speed_meas_kmh or 0.0
                bpm = self._hr_bpm()
                self._hr_track(dt, bpm)
                self._elapsed += dt
                self._step_elapsed += dt
                self._ghost_t += dt         # H12: Geist läuft nur mit dem eigenen Lauf (nicht in listen_only/Pause)
                self._dist_integral += speed / 3.6 * dt
                self.recorder.accumulate(dt, speed, bpm)
            self._update_distance()
            if dt > 0:
                dd = max(0.0, self._distance - dist_before)
                self._live_stats.add(dt, dd, speed_kmh=speed, hr_bpm=bpm,
                                     power_w=self._live_power_w(), in_segment=True)
            self._maybe_auto_lap()
        elif self._state == S.listen_only and self._last_acct is not None:
            dt = (now - self._last_acct) * self.time_scale
            if dt > 0:
                self._credit(dt, self.tm.telemetry.speed_meas_kmh or 0.0, self._hr_bpm(), step=False)
                self._maybe_auto_lap()
        elif self._state == S.connection_lost and self._last_acct is not None:
            self._lost_acc += max(0.0, (now - self._last_acct) * self.time_scale)
        self._last_acct = now

    def _credit(self, dt: float, speed: float, bpm: int | None, step: bool) -> None:
        """Schreibt Zeit der Trainingszeit gut. step=False (listen_only): Schrittfortschritt bleibt eingefroren."""
        self._hr_track(dt, bpm)
        self._elapsed += dt
        if step:
            self._step_elapsed += dt
        self._dist_integral += speed / 3.6 * dt
        self.recorder.accumulate(dt, speed, bpm)
        before = self._distance
        self._update_distance()
        dd = max(0.0, self._distance - before)
        self._live_stats.add(dt, dd, speed_kmh=speed, hr_bpm=bpm,
                             power_w=self._live_power_w(), in_segment=step)
        if not step:
            self._step_dist0 += self._distance - before

    def _auto_lap_m(self) -> float | None:
        """Auto-Lap-Abstand in m, nur im freien Training (Strecke ablaufen / Freies Fahren) und bei aktivem Profilschalter."""
        al = self.user.auto_lap if self.user is not None else None
        if not self._course_walk or al is None or not al.enabled:
            return None
        return (al.bike_km if self.sport == "bike" else al.run_km) * 1000.0

    def _maybe_auto_lap(self) -> None:
        """Auto-Lap: schließt die offene Runde nach dem Abstand und beginnt sofort die nächste (gleicher Schritt-Index).
        Reine Aufzeichnung - kein Schrittwechsel, keine Befehle an Band oder Rolle. Höchstens eine Runde je Aufruf."""
        every_m = self._auto_lap_m()
        lap = self.recorder.open_lap
        if every_m is None or lap is None or self._state not in (S.running, S.listen_only):
            return
        if self._distance - lap.start_distance_m < every_m - 1e-6:
            return
        done = self.recorder.end_lap("Auto-Lap", self._elapsed, self._distance)
        if done is None or not done.distance_m:
            return
        n = len(self.recorder.laps) + 1
        self.recorder.begin_lap(lap.index, f"Runde {n}", self._elapsed, self._distance)
        pace = (f", {format_pace(3600.0 / done.avg_speed_kmh)}" if done.avg_speed_kmh and self.sport != "bike"
                else f", {done.avg_speed_kmh:.1f} km/h" if done.avg_speed_kmh else "")
        self._event(f"Auto-Lap: Runde {n - 1} ({done.distance_m / 1000:.2f} km, "
                    f"{int(done.duration_s // 60)}:{int(done.duration_s % 60):02d}{pace})".replace(".", ","))

    def _update_distance(self) -> None:
        """Distanz = Integral des Ist-Tempos, bei jedem neuen Gerätewert auf dessen Zuwachs korrigiert."""
        d = self.tm.telemetry.distance_m
        if d is not None:
            if self._dev_prev is None or d < self._dev_prev:    # Neubeginn (START setzt das Gerät zurück)
                self._dev_prev = d
            elif d > self._dev_prev:
                self._dist_base += d - self._dev_prev
                self._dist_integral = 0.0
                self._dev_prev = d
        self._distance = max(self._distance, self._dist_base + self._dist_integral)

    # ------------------------------------------------------------------ Schritte
    def _step(self) -> ResolvedStep:
        return self.steps[self._step_idx]

    def _begin_step(self, idx: int, carry_s: float = 0.0, hold_base: float | None = None) -> None:
        self._step_idx = idx
        self._gen += 1
        self._step_elapsed = carry_s
        self._step_dist0 = self._distance
        self._live_stats.reset_segment()
        self._msg_seen = set()
        # Der Handversatz bleibt über Schrittwechsel erhalten. hold: Plantempo des Vorgängers (ohne Versatz)
        self._hold_base = hold_base
        self._speed_sent_for_step = self._incline_sent_for_step = False
        s = self.steps[idx]
        label = "Runde 1" if self._auto_lap_m() is not None else s.label
        self.recorder.begin_lap(s.index, label, self._elapsed, self._distance)
        self._event(f"Schritt {idx + 1}/{len(self.steps)}: {s.label or '-'}")
        self._push_snapshot()

    def _close_lap(self, result: str) -> None:
        self.recorder.end_lap(result, self._elapsed, self._distance)

    def _advance(self, result: str, carry_s: float = 0.0) -> None:
        self._close_lap(result)
        self._begin_step(self._step_idx + 1, carry_s, self._speed_base(self._step()))

    def _progress(self, step: ResolvedStep) -> float:
        if step.duration_s is not None:
            return min(1.0, self._step_elapsed / step.duration_s)
        return min(1.0, max(0.0, self._distance - self._step_dist0) / step.distance_m)

    def _speed_base(self, step: ResolvedStep) -> float | None:
        if step.speed_start_kmh is None:
            return self._hold_base
        p = self._progress(step)
        return step.speed_start_kmh + (step.speed_end_kmh - step.speed_start_kmh) * p

    def _target_speed(self, base: float) -> float:
        """Soll-Tempo inkl. Handversatz: min(Plan, Grenze) x (1 + Prozent/100) + km/h-Versatz. Der Versatz bezieht sich
        auf das durch die Grenzen gekappte Plantempo. Ohne Versatz wird das ungekappte Plantempo gesendet, damit die
        Laufband-Schicht die Begrenzung meldet."""
        if not self._off_speed and not self._off_speed_pct:
            return round(base, 2)
        return round(min(base, self.guard.limits.max_speed_kmh) * (1.0 + self._off_speed_pct / 100.0)
                     + self._off_speed, 2)

    # ------------------------------------------------------------------ Gelände als Steigungsquelle (H11b)
    @staticmethod
    def _clean_strength(value: float) -> float:
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise EngineError("Stärke: Zahl von 0 bis 100 erwartet") from None
        if not math.isfinite(v) or not 0.0 <= v <= 100.0:
            raise EngineError("Stärke: Zahl von 0 bis 100 erwartet")
        return round(v, 1)

    def _terrain_active(self) -> bool:
        return self._incline_source == "terrain" and self._route is not None

    def _terrain_compute(self, strength: float | None = None) -> tuple[float, float]:
        """(Geländesteigung roh, Basissteigung) an der aktuellen Distanz; ohne Wirkung auf den Zustand."""
        raw = raw_slope_pct(self._route, self._distance)
        return raw, band_incline_pct(raw, self._terrain_strength if strength is None else strength)

    def _terrain_refresh(self) -> None:
        """Pro Tick (Zustand running): Basissteigung nachführen. Erster Wert sofort; danach höchstens alle
        `TERRAIN_STEP_S` Engine-Sekunden und nur bei einer Änderung ab `TERRAIN_MIN_DELTA_PCT`."""
        if not self._terrain_active():
            return
        try:
            raw, base = self._terrain_compute()
        except Exception:       # noqa: BLE001 - Fehler im Gelände: Basis bleibt auf dem letzten Wert
            log.exception("Geländesteigung konnte nicht berechnet werden")
            return
        self._terrain_raw = round(raw, 2)
        now = self._clock()
        if self._terrain_base is None:
            self._terrain_base, self._terrain_t = base, now
        elif ((now - self._terrain_t) * self.time_scale >= TERRAIN_STEP_S
              and abs(base - self._terrain_base) >= TERRAIN_MIN_DELTA_PCT - 1e-9):
            self._terrain_base, self._terrain_t = base, now

    def _terrain_reset(self) -> None:
        """Nächster Wert wird sofort neu berechnet (Umschalten, Stärke, ERG an)."""
        self._terrain_base = self._terrain_raw = None

    def _set_incline_source(self, source: str) -> None:
        if source == self._incline_source:
            return
        if self._incline_source == "terrain" and self._source_since is not None:
            self._source_periods.append({"source": "terrain", "strength_pct": self._terrain_strength,
                                         "from_s": round(self._source_since, 1), "to_s": round(self._elapsed, 1)})
        self._source_since = self._elapsed if source == "terrain" else None
        self._incline_source = source
        self._terrain_reset()

    def _source_periods_final(self) -> list[dict]:
        out = list(self._source_periods)
        if self._incline_source == "terrain" and self._source_since is not None:
            out.append({"source": "terrain", "strength_pct": self._terrain_strength,
                        "from_s": round(self._source_since, 1), "to_s": round(self._elapsed, 1)})
        return out

    def _incline_base(self, step: ResolvedStep) -> float:
        if self._terrain_active():
            if self._terrain_base is None:
                try:
                    self._terrain_raw, self._terrain_base = self._terrain_compute()
                    self._terrain_t = self._clock()
                except Exception:       # noqa: BLE001
                    log.exception("Geländesteigung konnte nicht berechnet werden")
                    return 0.0
            return self._terrain_base
        return step.incline_start_pct + (step.incline_end_pct - step.incline_start_pct) * self._progress(step)

    def _step_done(self, step: ResolvedStep) -> bool:
        if step.duration_s is not None:
            return self._step_elapsed >= step.duration_s
        return self._distance - self._step_dist0 >= step.distance_m

    # ------------------------------------------------------------------ Tick
    async def _tick(self) -> None:
        self._account()
        self._sample()
        now = time.monotonic()
        if now - self._last_push >= SNAPSHOT_PUSH_S:
            self._push_snapshot()
        if self._state == S.listen_only:
            self._check_listen_only()
        if self._course_walk:
            self._cw_follow()               # Strecke ablaufen: Start/Stop folgt der Konsole (keine Befehle)
        if self._resumed_at is not None and self._elapsed - self._resumed_at >= RESUMED_ALARM_S:
            self._resumed_at = None
            self._clear_alarm("resumed_after_reconnect")
        if self._state != S.running:
            return
        step = self._step()
        for i, m in enumerate(step.messages):
            if i not in self._msg_seen and self._step_elapsed >= m.offset_s:
                self._msg_seen.add(i)
                self._event(f"Meldung: {m.text}")
        for _ in range(len(self.steps) + 1):
            step = self._step()
            if self._course_walk or not self._step_done(step):      # Strecke ablaufen: nie ein Ende nach Schritt/Route
                break
            carry = max(0.0, self._step_elapsed - step.duration_s) if step.duration_s is not None else 0.0
            if self._step_idx + 1 >= len(self.steps):
                self._close_lap("fertig")
                await self._end("finished", "Workout abgeschlossen")
                return
            self._advance("fertig", carry)
        self._terrain_refresh()
        await self._apply_targets()

    def _sample(self) -> None:
        if self._t0 is None or self._state in (S.idle, S.ready):
            return
        t = self.tm.telemetry
        self.recorder.maybe_sample(
            self._engine_t(), elapsed_s=round(self._elapsed, 1), state=self._state.value,
            step_index=self._step_idx + 1 if self._state in ACTIVE else None,
            speed_set_kmh=t.speed_set_kmh, speed_meas_kmh=t.speed_meas_kmh,
            incline_set_pct=t.incline_set_pct, incline_meas_pct=t.incline_meas_pct,
            distance_m=round(self._distance, 1), hr_bpm=self._hr_bpm(), connected=self.tm.connected,
            course_progress_m=self._course_progress_m(), course_edge_id=self._course_edge_id())

    # ------------------------------------------------------------------ Sollwerte senden (nur über das Laufband)
    def _effective_speed(self, v: float) -> tuple[float, float]:
        """(zu sendender Wert, vom Guard begrenzter Wert). Unter dem Mindesttempo: Mindesttempo."""
        try:
            return v, self.guard.check_speed(v).value
        except LimitViolation:
            m = self.guard.limits.min_speed_kmh
            return m, m

    @property
    def course_walk(self) -> bool:
        return self._course_walk

    def belt_running_now(self) -> bool:
        return self._belt_running_now()

    def _belt_running_now(self) -> bool:
        t = self.tm.telemetry
        return bool((t.state or "").startswith(P.RUNNING_STATE_PREFIX)
                    and (t.speed_meas_kmh or 0) > P.BELT_THRESHOLD_KMH)

    async def _apply_targets(self) -> None:
        async with self._cmd_lock:
            if self._state != S.running:
                return
            if not self._erg:
                await self._cap_only()      # ERG aus: sonst nichts senden, nur das Tempo über der Grenze zurücksetzen
                return
            gen = self._gen
            step = self._step()
            try:
                await self._apply_speed(step)
                if gen == self._gen and self._state == S.running:
                    await self._apply_incline(self._step())
                self._cmd_failures = 0
            except NotConnected:
                self._on_not_connected()
            except (InclineNotAllowed, TimeoutError) as e:
                log.info("Sollwert vorerst nicht gesendet (%s): nächster Versuch im nächsten Tick", e)
            except CommandRejected as e:
                if self._course_walk:       # Strecke ablaufen: nie ein Abbruch durch abgelehnte Befehle
                    self._cw_rejected(e)
                    return
                self._cmd_failures += 1
                self._alarm("command_rejected", f"Laufband lehnt Befehl ab: {e}")
                if self._cmd_failures >= MAX_CMD_FAILURES:
                    await self._end("aborted", f"Laufband lehnt Befehle wiederholt ab: {e}")
            except CommandNotAllowed as e:
                self._alarm("command_not_allowed", f"Befehl nicht zulässig: {e}", "critical")
                await self._end("aborted", f"Befehl nicht zulässig: {e}")

    async def _cap_only(self) -> None:
        """ERG aus (Entscheidung des Nutzers, 01.12.2026): einzige Ausnahme vom „es wird nichts gesendet“ ist die
        Kappung eines Konsolen-Tempos über der wirksamen Grenze (Nutzer, global) per 0x02."""
        try:
            await self._cap_speed()
        except NotConnected:
            self._on_not_connected()
        except (CommandRejected, CommandNotAllowed, TimeoutError) as e:
            log.info("Kappung bei ERG aus vorerst nicht gesendet (%s): nächster Versuch nach der Wartezeit", e)

    def _on_not_connected(self) -> None:
        if self._state == S.running and not self.tm.connected:
            self._set_state(S.connection_lost)
            self._alarm("connection_lost", "Verbindung zum Laufband verloren", "critical")

    async def _apply_speed(self, step: ResolvedStep) -> None:
        if self._course_walk:               # Strecke ablaufen: nur Kappung über der Grenze, sonst kein Tempo-Befehl
            await self._cap_speed()
            return
        base = self._speed_base(step)
        first = not self._speed_sent_for_step
        self._speed_sent_for_step = True
        if base is None:
            return
        send_v, eff = self._effective_speed(self._target_speed(base))
        last = self._last_sent_speed
        ramp = step.speed_start_kmh != step.speed_end_kmh
        if last is None:
            send = True
        elif abs(eff - last) < SPEED_EPS:
            send = False
        elif first or self._force_speed:
            send = True
        elif ramp:
            due = (self._clock() - self._last_speed_cmd_t) * self.time_scale >= self.ramp_step_s
            send = due and abs(eff - last) >= self.ramp_min_delta_kmh - 1e-9
        else:
            send = False
        if send:
            self._force_speed = False
            g = await self.tm.set_speed(send_v)
            self._last_sent_speed = g.value
            self._last_speed_cmd_t = self._clock()

    async def _apply_incline(self, step: ResolvedStep) -> None:
        first = not self._incline_sent_for_step
        if not self._belt_running_now() or self._cw_cmds_off:
            return                          # Steigung erst, wenn das Band läuft; nächster Tick versucht neu
        self._incline_sent_for_step = True
        v = round(self._incline_base(step) + self._off_incline, 1)
        try:
            eff = self.guard.check_incline(v, True).value
        except (LimitViolation, InclineNotAllowed):
            return
        last = self._last_sent_incline
        ramp = step.incline_start_pct != step.incline_end_pct
        if last is None:
            send = True
        elif abs(eff - last) < INCLINE_EPS:
            send = False
        elif first or self._force_incline:
            send = True
        elif self._terrain_active():
            send = True                     # Basis ist schon ratenbegrenzt (_terrain_refresh), Änderungen sofort senden
        elif ramp:
            due = (self._clock() - self._last_incline_cmd_t) * self.time_scale >= self.ramp_step_s
            send = due and abs(eff - last) >= INCLINE_RAMP_MIN_DELTA - 1e-9
        else:
            send = False
        if send:
            self._force_incline = False
            g = await self.tm.set_incline(v)
            self._last_sent_incline = g.value
            self._last_incline_cmd_t = self._clock()

    # ------------------------------------------------------------------ Bedienung
    def _require_state(self, what: str, *allowed: EngineState) -> None:
        if self._state not in allowed:
            raise EngineError(f"{what} im Zustand „{STATE_TEXT[self._state]}“ nicht möglich")

    def _begin_op(self) -> None:
        if self._op_lock.locked():
            raise EngineError("Eine andere Bedienung läuft gerade - bitte kurz warten")

    async def pause(self) -> None:
        """Pause = STOP (FTMS 08 01): nur dieser Befehl ist belegt (kein FTMS-Pause 08 02)."""
        self._require_state("Pause", S.running, S.listen_only)
        self._begin_op()
        async with self._op_lock:
            self._set_state(S.pausing)
            self._event("Pause (STOP)")
            try:
                ok = await self.tm.stop()
            except Exception as e:      # noqa: BLE001
                log.error("STOP bei Pause fehlgeschlagen: %s", e)
                ok = False
            if self._state != S.pausing:
                return                  # ein Ereignis (Verbindungsverlust, Fehler, STOP) hat übernommen
            self._cw_last_stop_ok = bool(ok)
            if not ok and self._course_walk:    # Strecke ablaufen: kein automatisches Ende, Alarm bleibt
                self._alarm("stop_unconfirmed", "STOP bei Pause nicht bestätigt - Band physisch prüfen, "
                            "Not-Stopp-Schlüssel!", "critical")
                self._set_state(S.paused)
                return
            if not ok:
                self._alarm("stop_unconfirmed", "STOP bei Pause nicht bestätigt - Band physisch prüfen, "
                            "Not-Stopp-Schlüssel!", "critical")
                await self._end("aborted", "STOP bei Pause nicht bestätigt")
                raise EngineError("STOP nicht bestätigt - Training abgebrochen. Band physisch prüfen!")
            self._set_state(S.paused)

    async def _wait_belt_stopped(self) -> bool:
        t0 = self._clock()
        while (self._clock() - t0) * self.time_scale < BELT_STOP_TIMEOUT_S:
            if self._state != S.resuming:
                return False
            t = self.tm.telemetry
            if t.state in P.SAFE_START_STATES and (t.speed_meas_kmh or 0) <= P.BELT_THRESHOLD_KMH:
                return True
            await asyncio.sleep(self._real(0.5))
        return False

    async def resume(self) -> None:
        """Fortsetzen: warten, bis das Band steht (QSWaitForStart*), dann START und Sollwerte neu setzen."""
        self._require_state("Fortsetzen", S.paused)
        self._begin_op()
        async with self._op_lock:
            if self.tm.fault:
                raise EngineError("Hardwarefehler gemeldet - Fortsetzen nicht möglich")
            self._set_state(S.resuming)
            try:
                if not await self._wait_belt_stopped():
                    if self._state == S.resuming:
                        self._set_state(S.paused)
                        raise EngineError("Das Band steht nicht (nicht in QSWaitForStart*) - "
                                          "Fortsetzen nicht möglich; Band physisch prüfen")
                    return
                if self._state != S.resuming:
                    return
                await self.tm.start()
            except EngineError:
                raise
            except (StartNotAllowed, CommandNotAllowed, CommandRejected, NotConnected, TimeoutError) as e:
                if self._state != S.resuming and isinstance(e, StartNotAllowed):
                    await self._safe_stop()     # STOP kam während START
                    return
                if self._state == S.resuming:
                    self._set_state(S.paused)
                raise EngineError(f"Fortsetzen nicht möglich: {e}") from e
            if self._state != S.resuming:
                await self._safe_stop()     # Ereignis/STOP während START: Band sicher gestoppt halten
                return
            if not await self._wait_belt_running(BELT_UP_TIMEOUT_S, S.resuming):
                if self._state == S.resuming:
                    await self._safe_stop()
                    self._set_state(S.paused)
                    raise EngineError("Das Band lief nicht an - gestoppt, weiter pausiert")
                return
            self._last_sent_speed = None
            self._last_sent_incline = None
            self._dev_prev = None
            self._speed_sent_for_step = self._incline_sent_for_step = False
            self._last_acct = self._clock()
            self._set_state(S.running)
            self._last_acct = self._clock()
            self._event("Fortgesetzt (START)")
            if self._course_walk:           # kein automatisches Wiederherstellen des letzten Tempos (Sicherheit)
                for h in [h for h in self.hints if h.startswith("Band gestoppt (Pause)")]:
                    self.hints.remove(h)
                self._hint(self.CW_TEMPO_HINT)
        await self._apply_targets()

    # ------------------------------------------------------------------ nur beobachten (listen_only)
    def _enter_listen_only(self, disconnected_s: float, reason: str = "reconnect_long") -> None:
        """Band läuft, Steuerung bleibt bei der Konsole: keine Tempo-/Steigungsbefehle, Aufzeichnung läuft weiter,
        Schrittfortschritt eingefroren. Keine eigene Runde (Entscheidung des Nutzers 05.12.2026): die laufende Runde
        läuft weiter."""
        lost = self._lost_acc
        self._set_state(S.listen_only)
        lost, self._lost_acc = max(lost, self._lost_acc), 0.0
        if lost > 0:                        # die Band lief während der Trennung weiter
            self._credit(lost, self.tm.telemetry.speed_meas_kmh or 0.0, None, step=False)
        self._last_acct = self._clock()
        self._listen_idle = 0
        self._listen_reason = reason
        self._stale_since = self._clock() if reason == "status_stale" else None
        if reason == "status_stale":
            self._event("Nur beobachten: Status veraltet, keine Steuerung")
            self._alarm("listen_only", "Das Laufband antwortet nicht auf Statusabfragen – es wird nicht mehr "
                        "gesteuert. Das Band läuft womöglich weiter; Steuerung über die Konsole des Laufbands. "
                        "„Steuerung übernehmen“ (sobald wieder ein Status vorliegt) oder STOP.", "critical")
            return
        self._event(f"Nur beobachten: Verbindung war {disconnected_s:.0f} s unterbrochen, keine Steuerung")
        self._alarm("listen_only",
                    f"Verbindung war {disconnected_s:.0f} s unterbrochen. Das Band läuft weiter und wird nur "
                    "beobachtet – Steuerung über die Konsole des Laufbands. „Steuerung übernehmen“ oder STOP.",
                    "critical")

    def _check_listen_only(self) -> None:
        """Läuft das Band aus (Läufer abgestiegen, Konsole gestoppt), wird aus „nur beobachten“ „pausiert“."""
        t = self.tm.telemetry
        st = t.state or ""
        if st and not st.startswith(P.RUNNING_STATE_PREFIX):
            self._listen_idle = LISTEN_IDLE_TICKS
        elif self._belt_running_now():
            self._listen_idle = 0
        else:
            self._listen_idle += 1
        if self._listen_idle >= LISTEN_IDLE_TICKS:
            self._hint("Das Band ist ausgelaufen (Konsole oder Läufer abgestiegen). Training pausiert; "
                       "Fortsetzen über START.")
            self._event("Band steht während „nur beobachten“: pausiert")
            self._set_state(S.paused)

    def _step_targets(self) -> dict | None:
        """Soll-Werte des eingefrorenen Schritts (Guard-begrenzt), wie sie bei „Steuerung übernehmen“ gesetzt würden."""
        if not self.steps:
            return None
        s = self._step()
        base = self._speed_base(s)
        speed = None if base is None else self._effective_speed(self._target_speed(base))[1]
        inc = self.guard.check_incline(round(self._incline_base(s) + self._off_incline, 1), True).value
        return {"speed": self._speed_info(speed), "incline_pct": inc}

    async def take_control(self) -> None:
        """„Steuerung übernehmen“ (nur aus listen_only): Band muss laufen; Schritt setzt am eingefrorenen Punkt fort,
        Soll-Werte werden gesendet. Steht das Band, wird pausiert."""
        self._require_state("Steuerung übernehmen", S.listen_only)
        self._begin_op()
        async with self._op_lock:
            if self._state != S.listen_only:
                raise EngineError("Steuerung übernehmen im Zustand „"
                                  f"{STATE_TEXT[self._state]}“ nicht möglich")
            if self.tm.fault:
                raise EngineError("Hardwarefehler gemeldet - Steuerung übernehmen nicht möglich")
            if self._listen_reason == "status_stale" and self.tm.status_is_stale:
                raise EngineError("Das Laufband antwortet nicht auf Statusabfragen - Steuerung erst möglich, "
                                  "wenn wieder ein frischer Status vorliegt")
            try:
                info = await self.tm.refresh_status()           # frischer Status (@STATUS#)
            except (NotConnected, TimeoutError, MyRunError) as e:
                raise EngineError(f"Status nicht lesbar - Steuerung nicht übernommen: {e}") from e
            if self._state != S.listen_only:
                raise EngineError("Der Zustand hat sich geändert - Steuerung nicht übernommen")
            if info.fault:
                raise EngineError("Hardwarefehler gemeldet - Steuerung übernehmen nicht möglich")
            if not (info.running or (info.meas_speed or 0.0) > P.BELT_THRESHOLD_KMH):
                self._hint("Das Band steht: Steuerung nicht übernommen, Training pausiert (Fortsetzen über START).")
                self._set_state(S.paused)
                raise EngineError("Das Band steht - Training pausiert; Fortsetzen über START")
            self._set_state(S.running)          # Schrittfortschritt läuft wieder
            self._last_acct = self._clock()
            if not self._erg:
                self._erg_on()                  # „Steuerung übernehmen“ schaltet ERG an
            self._last_sent_speed = None
            self._last_sent_incline = None
            self._speed_sent_for_step = self._incline_sent_for_step = False
            self._event("Steuerung übernommen")
        await self._apply_targets()

    async def _safe_stop(self) -> bool:
        try:
            return await self.tm.stop()
        except Exception as e:      # noqa: BLE001
            log.error("STOP fehlgeschlagen: %s: %s", type(e).__name__, e)
            return False

    async def skip(self) -> None:
        if self._course_walk:
            raise EngineError("Strecke ablaufen: Überspringen gibt es nicht (kein Workout, kein automatisches Ende)")
        self._require_state("Überspringen", S.running, S.paused)
        self._begin_op()
        async with self._op_lock:
            self._account()
            if self._step_idx + 1 >= len(self.steps):
                self._close_lap("übersprungen")
                await self._end("finished", "Workout beendet (letzter Schritt übersprungen)")
            else:
                self._advance("übersprungen")

    def _require_erg(self, what: str) -> None:
        if not self._erg:
            raise EngineError(f"{what} bei ERG aus nicht möglich - Steuerung über die Konsole des Laufbands "
                              "(oder ERG wieder einschalten)")

    def _offset_event(self, text: str, source: str) -> None:
        self.recorder.event("offset", f"{text} (Quelle: {source})", self._elapsed)
        self._push_snapshot()

    def _offset_text(self) -> str:
        return (f"Versatz Tempo {_sg(self._off_speed_pct, 1)} % {_sg(self._off_speed, 2)} km/h, "
                f"Steigung {_sg(self._off_incline, 1)} %")

    async def adjust_speed(self, delta_kmh: float, source: str = "App") -> float:
        """Handversatz Tempo in km/h (additiv, gilt bis zum Trainingsende, auch über Schrittwechsel). Liefert den
        neuen km/h-Versatz."""
        await self._adjust_speed(float(delta_kmh), None, source)
        return self._off_speed

    async def adjust_speed_pct(self, delta_pct: float, source: str = "App") -> float:
        """Handversatz Tempo in Prozent (typisch ±5; Gesamtversatz ±50 %), wirkt als Faktor auf das Plantempo, gilt bis
        zum Trainingsende, auch über Schrittwechsel. Liefert den neuen Prozentversatz."""
        await self._adjust_speed(None, float(delta_pct), source)
        return self._off_speed_pct

    async def _adjust_speed(self, delta_kmh: float | None, delta_pct: float | None, source: str) -> None:
        if self._course_walk:
            raise EngineError("Strecke ablaufen: Das Tempo wird mit set_walk_speed oder an der Konsole eingestellt")
        self._require_state("Tempo ändern", S.running)
        self._require_erg("Tempo ändern")
        async with self._cmd_lock:
            if self._state != S.running:
                raise EngineError("Tempo ändern nur bei laufendem Training möglich")
            base = self._speed_base(self._step())
            if base is None:
                raise EngineError("Aktuelles Soll-Tempo unbekannt - Tempo kann nicht verstellt werden")
            capped = min(base, self.guard.limits.max_speed_kmh)
            new_pct, new_kmh = self._off_speed_pct, self._off_speed
            if delta_pct is not None:
                if capped <= 0:
                    raise EngineError("Plan-Tempo ist 0 - Tempo kann nicht prozentual verstellt werden")
                new_pct = max(-SPEED_PCT_MAX, min(SPEED_PCT_MAX, new_pct + delta_pct))
            else:
                new_kmh = self._off_speed + delta_kmh
            want = round(capped * (1.0 + new_pct / 100.0) + new_kmh, 2)
            try:
                g = await self.tm.set_speed(want)
            except (LimitViolation, CommandNotAllowed, CommandRejected, NotConnected, TimeoutError) as e:
                if isinstance(e, NotConnected):
                    self._on_not_connected()
                raise EngineError(f"Tempo nicht geändert: {e}") from e
            # Verstellten Versatz aus dem gesendeten Wert zurückrechnen: km/h immer (wie bisher), Prozent nur bei
            # Kappung an einer Grenze – reine Rundung soll +5 % nicht zu +4,99 % machen (sonst führt +/− nicht auf 0).
            if delta_pct is not None:
                if g.clamped and abs(g.value - want) > 1e-9:
                    new_pct = max(-SPEED_PCT_MAX, min(SPEED_PCT_MAX, ((g.value - new_kmh) / capped - 1.0) * 100.0))
            else:
                new_kmh = g.value - capped * (1.0 + new_pct / 100.0)
            self._off_speed_pct = round(new_pct, 4)
            self._off_speed = round(new_kmh, 2)
            self._last_sent_speed = g.value
            self._last_speed_cmd_t = self._clock()
            self._speed_sent_for_step = True
            self._offset_event(f"Tempo manuell {de(g.value, 2)} km/h - {self._offset_text()}", source)
            if g.clamped:
                self._hint(g.reason or "Tempo begrenzt")

    async def set_walk_speed(self, speed_kmh: float | None = None, delta_kmh: float | None = None,
                             source: str = "App", delta_pct: float | None = None) -> float:
        """Strecke ablaufen: Tempo über die App. Entweder `speed_kmh` aus der Schnellwahl (10, 12, 15) oder `delta_kmh`
        = ±0,5 gegen das aktuelle Soll am Band oder `delta_pct` (z. B. ±5 %, mindestens 0,1 km/h Änderung, auf 0,1 km/h gerundet) (Konsole und App gleichberechtigt, der letzte Wert gilt). Gesendet wird
        nur 0x02 über `tm.set_speed` (SafetyGuard: Grenzen kappen mit Hinweis), nur im Zustand
        running, bei laufendem Band und ERG an. Liefert das gesendete Tempo (km/h)."""
        if not self._course_walk:
            raise EngineError("Tempo per App gibt es nur im Modus Strecke ablaufen")
        if sum(x is not None for x in (speed_kmh, delta_kmh, delta_pct)) != 1:
            raise EngineError("Entweder Schnellwahl-Tempo, Schritt ±0,5 km/h oder Schritt in Prozent angeben")
        if delta_pct is not None and (not math.isfinite(float(delta_pct)) or float(delta_pct) == 0.0
                                      or abs(float(delta_pct)) > 20.0):
            raise EngineError("Tempo-Schritt in Prozent: Betrag größer 0 und höchstens 20 %")
        if speed_kmh is not None and not any(abs(float(speed_kmh) - q) < 1e-9 for q in COURSE_WALK_QUICK_KMH):
            raise EngineError("Tempo nur aus der Schnellwahl (10, 12, 15 km/h) oder in Schritten von 0,5 km/h")
        if delta_kmh is not None and not any(abs(float(delta_kmh) - d) < 1e-9
                                             for d in (COURSE_WALK_STEP_KMH, -COURSE_WALK_STEP_KMH)):
            raise EngineError("Tempo nur aus der Schnellwahl (10, 12, 15 km/h) oder in Schritten von 0,5 km/h")
        self._require_state("Tempo ändern", S.running)
        self._require_erg("Tempo ändern")
        async with self._cmd_lock:
            if self._state != S.running:
                raise EngineError("Tempo ändern nur bei laufendem Training möglich")
            if not self._belt_running_now():
                raise EngineError("Tempo ändern nur bei laufendem Band möglich")
            if speed_kmh is not None:
                target = float(speed_kmh)
            else:
                cur = self.tm.telemetry.speed_set_kmh
                if cur is None:
                    cur = self._last_sent_speed
                if cur is None:
                    raise EngineError("Aktuelles Soll-Tempo unbekannt - Tempo kann nicht verstellt werden")
                if delta_kmh is not None:
                    target = round(float(cur) + float(delta_kmh), 2)
                else:
                    cur = float(cur)
                    up = float(delta_pct) > 0
                    target = float(Decimal(repr(round(cur * (1.0 + float(delta_pct) / 100.0), 6)))
                                   .quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    if up and target < round(cur + 0.1, 2) - 1e-9:
                        target = round(cur + 0.1, 1)
                    elif not up and target > round(cur - 0.1, 2) + 1e-9:
                        target = round(cur - 0.1, 1)
            try:
                g = await self.tm.set_speed(round(target, 2))
            except (LimitViolation, CommandNotAllowed, CommandRejected, NotConnected, TimeoutError) as e:
                if isinstance(e, NotConnected):
                    self._on_not_connected()
                raise EngineError(f"Tempo nicht geändert: {e}") from e
            self._last_sent_speed = g.value
            self._last_speed_cmd_t = self._clock()
            self._cw_cap_t = self._clock()      # keine zweite Kappung direkt hinterher
            self._offset_event(f"Tempo per App {de(g.value, 2)} km/h", source)
            if g.clamped:
                self._hint(g.reason or "Tempo begrenzt")
            return g.value

    async def adjust_incline(self, delta_pct: float, source: str = "App") -> float:
        """Handversatz Steigung (gilt bis zum Trainingsende). Liefert den neuen Versatz (%)."""
        self._require_state("Steigung ändern", S.running)
        self._require_erg("Steigung ändern")
        async with self._cmd_lock:
            if self._state != S.running:
                raise EngineError("Steigung ändern nur bei laufendem Training möglich")
            base = self._incline_base(self._step())
            try:
                g = await self.tm.set_incline(round(base + self._off_incline + float(delta_pct), 1))
            except (LimitViolation, InclineNotAllowed, CommandNotAllowed, CommandRejected, NotConnected,
                    TimeoutError) as e:
                if isinstance(e, NotConnected):
                    self._on_not_connected()
                raise EngineError(f"Steigung nicht geändert: {e}") from e
            self._off_incline = round(g.value - base, 1)
            self._last_sent_incline = g.value
            self._last_incline_cmd_t = self._clock()
            self._incline_sent_for_step = True
            self._offset_event(f"Steigung manuell {de(g.value)} % - {self._offset_text()}", source)
            if g.clamped:
                self._hint(g.reason or "Steigung begrenzt")
            return self._off_incline

    async def reset_offsets(self, which: str = "all", source: str = "App") -> None:
        """Versatz zurücksetzen: "speed", "incline" oder "all". Bei ERG an wird der Plan-Sollwert sofort gesendet."""
        if which not in ("speed", "incline", "all"):
            raise EngineError("Zurücksetzen: speed, incline oder all erwartet")
        self._require_state("Versatz zurücksetzen", *ACTIVE)
        async with self._cmd_lock:
            if which in ("speed", "all") and (self._off_speed or self._off_speed_pct):
                self._off_speed = 0.0
                self._off_speed_pct = 0.0
                self._speed_sent_for_step = False
                self._force_speed = True
            if which in ("incline", "all") and self._off_incline:
                self._off_incline = 0.0
                self._incline_sent_for_step = False
                self._force_incline = True
            self._offset_event(f"Versatz zurückgesetzt ({which}) - {self._offset_text()}", source)
        if self._state == S.running and self._erg:
            await self._apply_targets()

    # ------------------------------------------------------------------ ERG an/aus
    def erg_preview(self) -> dict | None:
        """Sollwerte, die beim Einschalten von ERG gesendet würden (Plan + Versatz, begrenzt)."""
        if not self.steps or self._state not in ACTIVE:
            return None
        return self._step_targets()

    async def set_erg(self, enabled: bool, *, confirm: bool = False) -> None:
        """ERG-Modus: aus = keine Tempo-/Steigungsbefehle mehr (Plan läuft weiter, Aufzeichnung läuft, Steuerung über
        die Konsole). An (nur mit confirm) = Plan + Versatz des aktuellen Schritts wird sofort gesendet."""
        if self.workout is None or self._state not in (S.ready, S.running, S.paused):
            raise EngineError(f"ERG-Modus im Zustand „{STATE_TEXT[self._state]}“ nicht umschaltbar")
        if enabled == self._erg:
            return
        if not enabled:
            self._erg = False
            self._erg_off_since = self._elapsed
            self._event("ERG aus: keine Tempo-/Steigungsbefehle mehr, Steuerung über die Konsole")
            self.recorder.event("erg", "ERG aus", self._elapsed)
            self._push_snapshot()
            return
        if not confirm:
            raise EngineError("ERG einschalten braucht eine Bestätigung (das Tempo wird am Band gesetzt)")
        self._erg_on()
        if self._state == S.running:
            await self._apply_targets()

    def _erg_on(self) -> None:
        self._erg = True
        if self._erg_off_since is not None:
            self._erg_off_periods.append({"from_s": round(self._erg_off_since, 1), "to_s": round(self._elapsed, 1)})
            self._erg_off_since = None
        self._last_sent_speed = None
        self._last_sent_incline = None
        self._speed_sent_for_step = self._incline_sent_for_step = False
        self._terrain_reset()
        self._event("ERG an")
        self.recorder.event("erg", "ERG an", self._elapsed)
        self._push_snapshot()

    # ------------------------------------------------------------------ Konsole des Laufbands
    def _on_console_setpoint(self, d: dict) -> None:
        """Sollwert, der nicht von uns stammt (Tasten am Gerät): wird zum Versatz bis zum Trainingsende.
        Nur im Zustand running mit ERG an; sonst wird nur aufgezeichnet (Samples)."""
        if self._state != S.running or not self._erg or not self.steps:
            return
        step = self._step()
        what, v = d["what"], float(d["value"])
        lim = self.guard.limits
        if what == "speed":
            if self._course_walk:           # Strecke ablaufen: Tempo ist kein Versatz (letzter Wert gilt, Kappung im Tick)
                return
            base = self._speed_base(step)
            if base is None or v <= 0.0 or self._last_sent_speed is None:
                return
            cap_base = min(base, lim.max_speed_kmh)
            over = v > lim.max_speed_kmh + 1e-9
            # km/h-Versatz so, dass das Konsolen-Tempo exakt das Soll ist (auch bei aktivem %-Versatz)
            self._off_speed = round(min(v, lim.max_speed_kmh) - cap_base * (1.0 + self._off_speed_pct / 100.0), 2)
            self._last_sent_speed = v
            self._last_speed_cmd_t = self._clock()
            self._speed_sent_for_step = True
            text = (f"Konsole: Tempo {de(v, 2)} km/h → Versatz {_sg(self._off_speed, 2)} km/h "
                    "bis Trainingsende")
            if over:
                self._force_speed = True
                text += f" (über der Grenze {de(lim.max_speed_kmh, 1)} km/h: wird begrenzt)"
        else:
            if self._last_sent_incline is None:
                return
            base = self._incline_base(step)
            over = v > lim.max_incline_pct + 1e-9
            eff = max(lim.min_incline_pct, min(v, lim.max_incline_pct))
            self._off_incline = round(eff - base, 1)
            self._last_sent_incline = v
            self._last_incline_cmd_t = self._clock()
            self._incline_sent_for_step = True
            text = (f"Konsole: Steigung {de(v, 1)} % → Versatz {_sg(self._off_incline, 1)} % "
                    "bis Trainingsende")
            if over:
                self._force_incline = True
                text += f" (über der Grenze {de(lim.max_incline_pct, 1)} %: wird begrenzt)"
        if text in self.hints:
            self.hints.remove(text)
        self._hint(text)
        self._offset_event(text, "Konsole")
        if self._force_speed or self._force_incline:
            self._spawn(self._apply_targets())

    # ---- Strecke ablaufen
    # Modus „Strecke ablaufen“ (Entscheidung des Nutzers, 01.12.2026, docs/auftraege/STRECKE_ABLAUFEN.md): Start per App
    # (siehe Nachtrag unten), Stop an App oder Konsole, Tempo per App oder Konsole, die Steigung aus dem Gelände der gewählten Route (H11b-Pfad). Intern ist
    # das ein einziges offenes Workout (ein Schritt, kein Tempo, 1000 km Distanz als Platzhalter), das nie endet; die Engine
    # läuft im Modus `_course_walk` und folgt dem Band. Befehle der App in diesem Modus:
    #   - START (0x07) nur durch `start()`/`resume()` (wie Workouts), danach kein Tempo-Befehl - Ausnahme: Kappung (0x02) auf die wirksame Grenze, wenn das Konsolen-Tempo
    #     darüber liegt (Nutzergrenze, global; nur bei ERG an);
    #   - Steigung nur über `_apply_targets` -> `_apply_incline` -> `tm.set_incline` (SafetyGuard, nur bei laufendem Band);
    #   - STOP (08 01) nur durch den STOP-Knopf/Pause-Knopf, nach Verbindungsverlust und beim Ende (`finish`).
    # Zustände folgen dem Band: ready (wartet) -> running (Band läuft) <-> paused (Band steht); Ende nur durch `finish()`.
    # Nachtrag (Nutzer, 01.12.2026, Gerätetest): Nach dem FTMS-Init (App = Fernsteuerung, Zustand QSWaitForStartRC) ignoriert
    # die Konsole die Starttaste. Daher startet die App das Band selbst (`start()`/`resume()`, derselbe Pfad wie bei
    # Workouts: START 0x07 über SafetyGuard). Danach kein Tempo-Befehl und kein Wiederherstellen des letzten Tempos (das Band
    # läuft mit dem Starttempo des Geräts; Tempo per App oder Konsole). Fallback: erkennt die Engine bereit/Pause ein
    # laufendes Band (Start an der Konsole, falls ein Gerät das erlaubt), beginnt/fortsetzt das Training wie zuvor.
    CW_START_HINT = ("Strecke ablaufen: mit „Start“ das Band starten. Tempo per App oder Konsole, Steigung aus dem "
                     "Gelände.")
    CW_TEMPO_HINT = "Strecke ablaufen: Tempo per App oder Konsole einstellen."

    def set_course_walk(self) -> None:
        """Modus „Strecke ablaufen“ einschalten (nach `load()` und `set_course3d(..., incline_source="terrain")`)."""
        if self._incline_source != "terrain" or self._route is None or self.workout is None:
            raise EngineError("Strecke ablaufen braucht einen Insel-Kurs mit Wegenetz und Steigung aus dem Gelände")
        self._course_walk = True
        self._push_snapshot()

    def _can_finish(self) -> bool:
        """„Training beenden“ möglich: in der Pause bei stehendem Band – oder bei verlorener Verbindung (sonst Sackgasse)."""
        return self._state == S.connection_lost or (self._state == S.paused and not self._belt_running_now())

    def _cw_info(self) -> dict | None:
        if not self._course_walk:
            return None
        st = self._state
        phase = {S.ready: "wait_start", S.running: "running", S.paused: "paused"}.get(st, st.value)
        lim = self.guard.limits
        return {"phase": phase, "can_finish": self._can_finish(),
                "speed_limit_kmh": lim.max_speed_kmh, "speed_limit_source": lim.speed_limit_source,
                "name": self.workout.name if self.workout else None}

    def _cw_watch_start(self) -> None:
        """Nach `prepare()` (bereit): auf den Start an der Konsole warten."""
        if not self._course_walk or self._state != S.ready:
            return
        self._hint(self.CW_START_HINT)
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.get_running_loop().create_task(self._cw_loop())

    def _cw_rejected(self, e: Exception) -> None:
        """Abgelehnter Steigungs- oder Kappungsbefehl: Steht das Band inzwischen (Stopp an der Konsole, Telemetrie hinkte),
        ist das erwartbar und still. Sonst Warnung; nach drei Ablehnungen in Folge keine Steigungsbefehle mehr (die
        Steigung bleibt wie an der Konsole eingestellt), das Training läuft weiter - es endet nie von selbst."""
        if self._state != S.running or not self._belt_running_now():
            return
        self._cmd_failures += 1
        self._alarm("command_rejected", f"Laufband lehnt Befehl ab: {e}")
        if self._cmd_failures >= MAX_CMD_FAILURES and not self._cw_cmds_off:
            self._cw_cmds_off = True
            self._hint("Das Laufband nimmt keine Steigungsbefehle an (Band an der Konsole gestartet?). Steigung an der "
                       "Konsole einstellen; das Training läuft weiter.")
            self._event("Steigungsbefehle wiederholt abgelehnt: keine weiteren Steigungsbefehle")

    def _cw_live(self) -> bool:
        return self.tm.connected and not self.tm.fault and not self.tm.status_is_stale

    async def _cw_loop(self) -> None:
        try:
            began = False
            while self._state in (S.ready, S.starting):     # `starting`: Start per App, dann übernimmt `_run_loop`
                await asyncio.sleep(self._real(self.tick_s))
                if self._state == S.ready and self._cw_live() and self._belt_running_now():
                    self._cw_begin()
                    began = True
            if not began or self._state != S.running:
                return
            while self._state not in ENDED:
                await asyncio.sleep(self._real(self.tick_s))
                await self._tick()
        except asyncio.CancelledError:
            raise
        except Exception as e:      # noqa: BLE001
            log.exception("Fehler in der Engine-Schleife")
            self._alarm("internal_error", f"Interner Fehler: {type(e).__name__}: {e}", "critical")
            await self._end("aborted", f"Interner Fehler: {type(e).__name__}: {e}")

    def _cw_begin(self) -> None:
        """Das Band läuft (Start an der Konsole): Training beginnt, ohne dass die App etwas sendet."""
        self._t0 = self._clock()
        self._started_wall = datetime.now(timezone.utc)
        self._last_sent_speed = self._last_sent_incline = None
        self._last_acct = self._clock()
        self._set_state(S.running)
        self._last_acct = self._clock()
        if self.CW_START_HINT in self.hints:
            self.hints.remove(self.CW_START_HINT)
        self._begin_step(0)
        self._event("Training gestartet (Start an der Konsole, die App sendet keinen START)")

    def _cw_follow(self) -> None:
        """Pro Tick: Pause und Weiter folgen dem Band an der Konsole (rein beobachtend, keine Befehle)."""
        st = self._state
        if st not in (S.running, S.paused):
            return
        dev = self.tm.telemetry.state or ""
        if st == S.running:
            if dev and not dev.startswith(P.RUNNING_STATE_PREFIX):
                self._cw_idle = COURSE_WALK_STOP_TICKS
            elif self._belt_running_now():
                self._cw_idle = 0
            else:
                self._cw_idle += 1
            if self._cw_idle >= COURSE_WALK_STOP_TICKS and self.tm.connected:
                self._cw_idle = 0
                self._event("Pause: Band an der Konsole gestoppt")
                self._hint("Band gestoppt (Pause). Weiter: Knopf „Weiter“ (oder Start an der Konsole, falls das Gerät es "
                           "erlaubt). Ende: „Training beenden“.")
                self._set_state(S.paused)
            return
        # paused: Weiter, sobald das Band (nach einem Stillstand) wieder läuft
        if not self._belt_running_now():
            self._cw_run_ticks = 0
            standing = bool(dev) and not dev.startswith(P.RUNNING_STATE_PREFIX)
            if standing or (self.tm.telemetry.speed_meas_kmh or 0.0) <= P.BELT_THRESHOLD_KMH:
                self._cw_seen_stopped = True
            return
        self._cw_run_ticks += 1
        if (self._cw_seen_stopped or self._cw_run_ticks >= COURSE_WALK_GRACE_TICKS) and self._cw_live() \
                and not self._op_lock.locked():
            self._cw_resume()

    def _cw_resume(self) -> None:
        self._last_sent_speed = self._last_sent_incline = None
        self._dev_prev = None
        self._speed_sent_for_step = self._incline_sent_for_step = False
        self._cw_idle = self._cw_run_ticks = 0
        self._last_acct = self._clock()
        self._set_state(S.running)
        self._last_acct = self._clock()
        for h in [h for h in self.hints if h.startswith("Band gestoppt (Pause)")]:
            self.hints.remove(h)
        self._event("Fortgesetzt (Start an der Konsole, die App sendet keinen START)")

    async def _cap_speed(self) -> None:
        """Tempo-Kappung: Das Konsolen-Tempo liegt über der wirksamen Grenze (Nutzer, global): per 0x02
        auf die Grenze zurücksetzen. Aufgerufen aus `_apply_targets` (Zustand running): in Strecke ablaufen (ERG an) und
        in allen Modi bei ERG aus (`_cap_only`). Nur bei laufendem Band, Wiederholung frühestens nach der Wartezeit."""
        lim = self.guard.limits
        v = self.tm.telemetry.speed_set_kmh
        if v is None or v <= lim.max_speed_kmh + COURSE_WALK_CAP_TOL_KMH or not self._belt_running_now():
            return
        now = self._clock()
        if self._cw_cap_t is not None and (now - self._cw_cap_t) * self.time_scale < COURSE_WALK_CAP_RETRY_S:
            return
        self._cw_cap_t = now
        g = await self.tm.set_speed(lim.max_speed_kmh)      # SafetyGuard: der Wert liegt genau auf der Grenze
        self._last_sent_speed = g.value
        self._last_speed_cmd_t = now
        text = (f"Konsole: Tempo {de(v, 2)} km/h liegt über der Grenze {de(lim.max_speed_kmh, 1)} km/h "
                f"({lim.speed_limit_source}) - auf {de(g.value, 1)} km/h begrenzt")
        if text in self.hints:
            self.hints.remove(text)
        self._hint(text)
        self.recorder.event("info", text, self._elapsed)
        self._push_snapshot()

    async def _stop_to_pause(self) -> bool:
        """STOP-Knopf bei aktivem Training (Entscheidung des Nutzers, 01.12.2026): STOP (08 01) geht sofort raus, das Training
        geht danach in Pause statt ins Ende. Sicherheitsabbrüche bleiben Abbrüche (nicht bestätigter STOP bei laufendem
        Training = `pause()` beendet als „abgebrochen“). Verbindungsverlust: STOP wird gemerkt und nach der Wiederverbindung
        gesendet (Zustand bleibt, danach Pause); `starting` bleibt ein Abbruch (START/STOP-Rennen)."""
        st = self._state
        if st in (S.running, S.listen_only):
            if not self._op_lock.locked():
                try:
                    await self.pause()
                except EngineError:
                    pass                    # nicht bestätigt (-> Abbruch) oder Zustand hat gewechselt: Ergebnis unten
                if self._state == S.finishing and self._end_task is not None:
                    return await asyncio.shield(self._end_task)
                if self._state in ENDED:
                    return bool(self._stop_confirmed)
                return bool(self._cw_last_stop_ok)
            self._set_state(S.paused)       # laufende Bedienung (z. B. Steuerung übernehmen) bricht damit ab
            self._event("STOP / Pause")
        elif st == S.resuming:
            self._set_state(S.paused)       # `resume()` sieht den Wechsel und hält das Band gestoppt
            self._event("STOP / Pause (beim Fortsetzen)")
        ok = await self._safe_stop()        # Pause, Pausieren, Verbindungsverlust, laufende Bedienung: STOP geht immer raus
        if not ok:
            self._alarm("stop_unconfirmed", "STOP nicht bestätigt - Band physisch prüfen, Not-Stopp-Schlüssel!",
                        "critical")
            if not self._course_walk and self._state == S.paused and st in (S.running, S.listen_only):
                return await self._end("aborted", "STOP nicht bestätigt")
        return ok

    AUTO_FINISH_REASON = "automatisch nach langer Pause beendet"

    async def finish(self, *, auto: bool = False) -> bool:
        """„Training beenden“ (nur in der Pause bei stehendem Band; die Rückfrage macht die Oberfläche, die API verlangt
        `confirm`). Strecke ablaufen: Ende „beendet“ (gespeichert). Normales Workout: Ende „abgebrochen“ (vom Nutzer
        beendet, wie früher der STOP-Knopf), ebenfalls gespeichert.

        `auto`: derselbe Weg nach sehr langer Pause (Entscheidung des Nutzers 06.12.2026), Grund im Lauf „automatisch nach
        langer Pause beendet“. Wurde die Verbindung in der Pause gewollt getrennt (`link_released`), wird nichts mehr
        gesendet (das Band stand nachweislich, nichts verbindet nur zum Beenden); das Training wird nur gespeichert."""
        if self._state == S.connection_lost:
            # Verbindung weg (z. B. kommt nie zurück): Beenden mit Bestätigung muss möglich bleiben, sonst lässt sich der
            # Lauf nie abschließen/speichern. Ein gemerkter STOP wird wie bisher gesendet, falls die Verbindung zurückkommt;
            # das Band physisch prüfen (Not-Stopp-Schlüssel).
            return await self._end("aborted", "vom Nutzer beendet (Verbindung verloren, Band physisch prüfen)")
        if self._state != S.paused:
            raise EngineError(f"Beenden nur in der Pause möglich (aktuell: {STATE_TEXT[self._state]}) - "
                              "bei laufendem Band zuerst STOP / Pause")
        if self._belt_running_now() and self.tm.connected:
            raise EngineError("Das Band läuft noch - zuerst STOP / Pause, dann beenden")
        self._skip_stop = bool(self.link_released and not self.tm.connected)
        if self._course_walk:
            return await self._end("finished", self.AUTO_FINISH_REASON if auto
                                   else "Strecke ablaufen beendet (vom Nutzer bestätigt)")
        return await self._end("aborted", self.AUTO_FINISH_REASON if auto else "vom Nutzer beendet")

    async def stop(self) -> bool:
        """Nutzer-STOP, jederzeit; sendet sofort STOP. Aktives Training: danach Pause, nie das Ende (das gibt es nur über
        `finish()`); Ausnahmen siehe `_stop_to_pause`. Liefert, ob STOP bestätigt wurde."""
        if self._state == S.starting:
            return await self._end("aborted", "vom Nutzer beendet")     # START/STOP-Rennen: wie bisher
        if self._state in ACTIVE:
            return await self._stop_to_pause()
        if self._state == S.finishing and self._end_task is not None:
            return await asyncio.shield(self._end_task)
        if self._state in (S.idle, S.ready):
            return await self._safe_stop()      # nichts läuft: ein zusätzlicher STOP schadet nie
        return bool(self._stop_confirmed)

    # ------------------------------------------------------------------ Ereignisse des Laufbands
    def _on_tm_event(self, ev: TreadmillEvent) -> None:
        k, st = ev.kind, self._state
        active = st in ACTIVE
        if k == "limited":
            self._hint(ev.message)
        elif k == "fault":
            self._alarm("fault", f"Hardwarefehler: {ev.message}", "critical")
            if active:
                self._spawn(self._end("aborted", "Hardwarefehler gemeldet"))
        elif k == "safety_key":
            self._alarm("safety_key", "Sicherheitsschlüssel gezogen", "critical")
            if active:
                self._spawn(self._end("aborted", "Sicherheitsschlüssel gezogen"))
        elif k == "connection_lost":
            if st == S.starting:
                self._alarm("connection_lost", ev.message, "critical")
                self._spawn(self._end("aborted", "Verbindung beim Start verloren"))
            elif st in (S.running, S.pausing, S.resuming, S.paused, S.listen_only):
                self._set_state(S.connection_lost)
                self._alarm("connection_lost", ev.message, "critical")
            else:
                self._alarm("connection_lost", ev.message, "critical")
        elif k == "reconnected":
            self._clear_alarm("connection_lost", "reconnect_failed")
            if st == S.connection_lost:
                self._on_reconnected(ev.data)
        elif k == "reconnect_failed":
            self._alarm("reconnect_failed", ev.message, "critical")
        elif k == "auto_stop":
            self._alarm("auto_stop", ev.message, "info")
        elif k == "stop_failed":
            self._alarm("stop_failed", ev.message, "critical")
        elif k == "status_stale":
            self._alarm("status_stale", ev.message, "critical")
            if st == S.running and self.tm.config.on_status_stale == "observe":
                self._enter_listen_only(0.0, "status_stale")      # kein STOP, keine Befehle mehr
            elif st in (S.running, S.resuming):
                self._spawn(self._watchdog_stop())
        elif k == "console_setpoint":
            self._on_console_setpoint(ev.data)
        elif k == "status_ok":
            self._clear_alarm("status_stale")
            self._push_snapshot()           # „Steuerung übernehmen“ ist wieder möglich
            self._maybe_auto_resume_after_stale()

    def _maybe_auto_resume_after_stale(self) -> None:
        """Status kam höchstens `stale_auto_resume_s` (Trainingszeit) nach dem Wechsel in „nur beobachten“ zurück:
        Steuerung automatisch übernehmen (Entscheidung des Nutzers 05.12.2026). Genau die Logik von `take_control`."""
        since, self._stale_since = self._stale_since, None      # nur ein Versuch je Episode
        window = float(self.tm.config.stale_auto_resume_s)
        if (since is None or window <= 0 or self._state != S.listen_only
                or self._listen_reason != "status_stale"):
            return
        gap = (self._clock() - since) * self.time_scale
        if gap > window:
            return
        self._spawn(self._auto_take_control(gap))

    async def _auto_take_control(self, gap_s: float) -> None:
        try:
            await self.take_control()
        except Exception as e:      # noqa: BLE001  (bleibt „nur beobachten“ bzw. pausiert, Knopf wie bisher)
            log.warning("Automatisches Übernehmen nach veraltetem Status nicht möglich: %s: %s", type(e).__name__, e)
            return
        self._event(f"Status nach {gap_s:.0f} s wieder da – Steuerung automatisch übernommen")
        self._hint(f"Status nach {gap_s:.0f} s wieder da – Steuerung automatisch übernommen.")

    def _on_reconnected(self, d: dict) -> None:
        """Entscheidung nach der Wiederverbindung (Richtlinie `on_reconnect`, docs/ENGINE.md)."""
        cfg = self.tm.config
        disc = float(d.get("disconnected_s") or 0.0)
        belt = bool(d.get("belt_running"))
        policy, window = cfg.on_reconnect, float(cfg.resume_window_s)
        self._reconnect = {"disconnected_s": round(disc, 1), "policy": policy, "window_s": window}
        if d.get("fault") or self.tm.fault:
            return                          # Hardwarefehler: Abbruch läuft (Ereignis `fault`), wie bisher
        prev = self._lost_prev
        if d.get("stop_pending_sent") or policy == "stop":
            if d.get("stop_pending_sent"):
                self._clear_alarm("stop_unconfirmed")       # der gemerkte STOP ist jetzt gesendet
            self._set_state(S.paused)
            self._hint("Verbindung wiederhergestellt. Das Band wurde gestoppt; Fortsetzen mit „p“ (Pause/Fortsetzen).")
        elif not belt:
            self._set_state(S.paused)
            self._hint(f"Verbindung nach {disc:.0f} s wiederhergestellt. Das Band steht; "
                       "Fortsetzen mit „p“ (Pause/Fortsetzen).")
        elif policy == "resume_if_short" and disc <= window and prev == S.running:
            self._resume_after_reconnect(disc)
        else:
            self._enter_listen_only(disc)

    def _resume_after_reconnect(self, disc: float) -> None:
        """Kurze Trennung, Band läuft: Training läuft weiter. Die Trennungsdauer zählt zur Trainingszeit,
        die aktuellen Soll-Werte werden neu gesendet (keine aufgestauten Befehle)."""
        self._set_state(S.running)
        lost, self._lost_acc = self._lost_acc, 0.0
        if lost > 0:
            self._credit(lost, self.tm.telemetry.speed_meas_kmh or 0.0, None, step=True)
        self._last_acct = self._clock()
        self._last_sent_speed = None
        self._last_sent_incline = None
        self._speed_sent_for_step = self._incline_sent_for_step = False
        self._resumed_at = self._elapsed
        self._event(f"Verbindung nach {disc:.0f} s wiederhergestellt - Training läuft weiter")
        self._alarm("resumed_after_reconnect",
                    f"Verbindung nach {disc:.0f} s wiederhergestellt – Training läuft weiter", "warning")
        self._spawn(self._apply_targets())

    async def _watchdog_stop(self) -> None:
        """Veralteter Status: Zeit anhalten, STOP versuchen (FTMS arbeitet unabhängig vom Textkanal), pausieren."""
        if self._state not in (S.running, S.resuming):
            return
        self._set_state(S.pausing)
        self._event("Watchdog: Status veraltet - STOP")
        ok = await self._safe_stop()
        if not ok:
            self._alarm("stop_unconfirmed", "STOP nach veraltetem Status nicht bestätigt - Band physisch prüfen, "
                        "Not-Stopp-Schlüssel!", "critical")
        if self._state == S.pausing:
            self._set_state(S.paused)

    # ------------------------------------------------------------------ Ende
    async def _end(self, outcome: str, reason: str) -> bool:
        """Beendet das Training (nur einmal): STOP, Fehlerspeicher lesen, Historie speichern."""
        if self._end_task is None:
            self._end_task = asyncio.get_running_loop().create_task(self._do_end(outcome, reason))
        return await asyncio.shield(self._end_task)

    async def _do_end(self, outcome: str, reason: str) -> bool:
        self._account()
        self._outcome, self._reason = outcome, reason
        self._set_state(S.finishing)
        self._event(f"Ende: {reason}")
        ok = False
        try:
            if self.recorder.open_lap is not None:
                self._close_lap("fertig" if outcome == "finished" else "abgebrochen")
            if self._skip_stop:             # gewollt getrennt, Band stand vorher nachweislich: kein STOP, kein Alarm
                ok = True
            else:
                ok = await self._safe_stop()
            self._stop_confirmed = ok
            if not ok:
                self._alarm("stop_unconfirmed",
                            "STOP nicht bestätigt - Band physisch prüfen, Not-Stopp-Schlüssel!", "critical")
            await self._read_new_errors()
            self._ended_wall = datetime.now(timezone.utc)
            self._update_distance()
            self._final_sample()
            await self._save_history()
        except Exception:       # noqa: BLE001 - das Ende muss immer einen Endzustand erreichen
            log.exception("Fehler beim Beenden des Trainings")
        finally:
            if self._stop_confirmed is None:
                self._stop_confirmed = False
            self._set_state(S.finished if outcome == "finished" else S.aborted)
        return ok

    async def _read_new_errors(self) -> None:
        tm = self.tm
        age = tm.status_age_s
        if not tm.connected or (age is not None and age > tm.status_stale_after_s):
            return                          # Textkanal nicht verfügbar bzw. hängt: nicht warten
        try:
            current = await asyncio.wait_for(tm.read_errorlog(), 8.0)
            self._errorlog_new = tm.new_errorlog_entries(current)
        except Exception as e:      # noqa: BLE001
            log.warning("Fehlerspeicher am Ende nicht lesbar: %s", e)
            return
        if self._errorlog_new:
            self._alarm("errorlog_new", f"{len(self._errorlog_new)} neue(r) Eintrag/Einträge im "
                        "Fehlerspeicher des Laufbands", "warning")

    def _final_sample(self) -> None:
        t = self.tm.telemetry
        self.recorder.add_sample(
            elapsed_s=round(self._elapsed, 1), state=self._state.value, step_index=self._step_idx + 1,
            speed_set_kmh=t.speed_set_kmh, speed_meas_kmh=t.speed_meas_kmh, incline_set_pct=t.incline_set_pct,
            incline_meas_pct=t.incline_meas_pct, distance_m=round(self._distance, 1), hr_bpm=self._hr_bpm(),
            connected=self.tm.connected, course_progress_m=self._course_progress_m(),
            course_edge_id=self._course_edge_id())

    def build_summary(self) -> dict:
        lim = self.guard.limits
        wall = self._engine_t() if self._ended_wall is None else \
            (self._ended_wall - self._started_wall).total_seconds() * self.time_scale
        rep = self.prepare_report
        rows = [r for r in self.recorder.samples if r.get("state") in ACTIVE_SAMPLE_STATES]
        up, down = ascent_descent(relative_altitudes(
            [(r.get("distance_m"), r["incline_meas_pct"] if r.get("incline_meas_pct") is not None
              else r.get("incline_set_pct")) for r in rows],
            [r.get("elapsed_s") or 0.0 for r in rows]))
        out = {
            "format": "myrun_training.run", "version": 1,
            "workout": self.workout.to_dict() if self.workout else None,
            "user_id": self.user.id if self.user else None,
            "steps": [asdict(s) for s in self.steps],
            "start": self._started_wall.isoformat(timespec="seconds") if self._started_wall else None,
            "end": self._ended_wall.isoformat(timespec="seconds") if self._ended_wall else None,
            "outcome": self._outcome, "reason": self._reason, "stop_confirmed": self._stop_confirmed,
            "totals": {"elapsed_s": round(self._elapsed, 1), "total_s": round(wall, 1),
                       "paused_s": round(max(0.0, wall - self._elapsed), 1),
                       "distance_m": round(self._distance, 1),
                       "avg_speed_kmh": round(self._distance / self._elapsed * 3.6, 2) if self._elapsed > 0 else None,
                       "avg_hr_bpm": round(self._hr_sum_s / self._hr_time_s, 1) if self._hr_time_s > 0 else None,
                       "max_hr_bpm": self._hr_max,
                       "ascent_m": int(round(up)), "descent_m": int(round(down))},
            "laps": [lap.to_dict() for lap in self.recorder.laps],
            "events": list(self.recorder.events), "alarms": list(self.alarms),
            "errorlog_at_start": [list(e) for e in self._errorlog_at_start],
            "errorlog_new": [list(e) for e in self._errorlog_new],
            "firmware": rep.firmware if rep else None,
            "software_version": self.software_version, "time_scale": self.time_scale,
            "limits": {"max_speed_kmh": lim.max_speed_kmh, "min_speed_kmh": lim.min_speed_kmh,
                       "max_incline_pct": lim.max_incline_pct, "min_incline_pct": lim.min_incline_pct,
                       "speed_limit_source": lim.speed_limit_source},
            "hints": list(self.hints),
            "erg_off_periods": self._erg_periods_final(),
            "incline_source_periods": self._source_periods_final(),
        }
        if self._course_walk:
            out["course_walk"] = True       # Strecke ablaufen: Start/Stop/Tempo kamen von der Konsole
        if self.simulated:          # VORÜBERGEHEND (Entwicklung) – wird entfernt
            out["simulated"] = True
        ghost = self._ghost_state()
        if ghost is not None:       # H12: Endstand gegen den Geist
            out["ghost"] = {"mode": ghost["mode"], "label": ghost["label"], "final_gap_m": ghost["gap_m"],
                            "final_gap_s": ghost["gap_s"]}
            if self._ghost.source_run_id:
                out["ghost"]["source_run_id"] = self._ghost.source_run_id
        vc = self.user.virtual_course if self.user is not None else None
        if vc is not None and vc.enabled:
            out["virtual_course"] = {"course": vc.course, "start_offset_m": vc.start_offset_m}
        if self.course3d_choice is not None:
            out["course3d"] = dict(self.course3d_choice)
            if self._route is not None:     # gewählte Kantenfolge mit Startdistanz je Kante (H11)
                try:
                    out["course3d"]["route"] = self._route.summary(self._distance)
                except Exception:       # noqa: BLE001 - die Zusammenfassung darf nie an der Anzeige scheitern
                    log.exception("Kantenfolge konnte nicht gespeichert werden")
        return out

    def _erg_periods_final(self) -> list[dict]:
        out = list(self._erg_off_periods)
        if self._erg_off_since is not None:
            out.append({"from_s": round(self._erg_off_since, 1), "to_s": round(self._elapsed, 1)})
        return out

    async def _save_history(self) -> None:
        if self.history is None or self.user is None or self.workout is None or self._started_wall is None:
            return
        try:
            summary = self.build_summary()
            self.run_id = await asyncio.to_thread(
                self.history.save, self.user.id, self.workout.id, self._started_wall, summary,
                list(self.recorder.samples))
            self._event(f"Historie gespeichert: {self.run_id}")
            if getattr(self.history, "last_award_error", None):      # H14: Abzeichen nicht ausgewertet, Lauf bleibt gespeichert
                self._hint(f"Abzeichen konnten nicht ausgewertet werden: {self.history.last_award_error}")
        except Exception as e:      # noqa: BLE001
            log.exception("Historie konnte nicht gespeichert werden")
            self._alarm("history_failed", f"Historie konnte nicht gespeichert werden: {e}", "warning")
            return
        # Übersichts- und Diagrammbild: Fehler vermerkt make_images in summary.json, der Lauf bleibt gespeichert
        try:
            await asyncio.to_thread(self.history.make_images, self.user.id, self.run_id, self.user.name,
                                    self.user.hr_max)
            self._event("Übersichts- und Diagrammbild erzeugt")
        except Exception as e:      # noqa: BLE001
            log.warning("Bilder nicht erzeugt: %s", e)
            self._hint(f"Übersichtsbild konnte nicht erzeugt werden: {e}")
        # FIT-Datei: Fehler vermerkt export_fit in summary.json; der gespeicherte Lauf bleibt in jedem Fall erhalten
        try:
            await asyncio.to_thread(self.history.export_fit, self.user.id, self.run_id,
                                    self.user.garmin.serial_number, self.software_version)
            self._event("FIT-Datei erzeugt")
        except Exception as e:      # noqa: BLE001
            log.warning("FIT-Export fehlgeschlagen: %s", e)
            self._hint(f"FIT-Datei konnte nicht erzeugt werden: {e}")
            return
        if self.on_saved is not None:
            try:
                self.on_saved(self.user, self.run_id)
            except Exception:       # noqa: BLE001 - nachgelagerte Aktionen dürfen das Ende nie stören
                log.exception("on_saved fehlgeschlagen")

    async def close(self) -> None:
        """Aufräumen: ein noch aktives Training wird mit STOP abgebrochen."""
        if self._state in ACTIVE:
            self._skip_stop = bool(self.link_released and not self.tm.connected and self._state == S.paused)
            await self._end("aborted", "Engine beendet")
        elif self._end_task is not None:
            try:
                await asyncio.shield(self._end_task)
            except Exception:       # noqa: BLE001
                pass
        for t in [self._loop_task, *self._bg]:
            if t is not None and t is not asyncio.current_task() and not t.done():
                t.cancel()
        for t in [self._loop_task, *self._bg]:
            if t is not None and t is not asyncio.current_task():
                try:
                    await t
                except (asyncio.CancelledError, Exception):     # noqa: BLE001
                    pass
        self._loop_task = None
        self.tm.remove_listener(self._on_tm_event)

    # ------------------------------------------------------------------ Schnappschuss
    def _push_snapshot(self) -> None:
        if not self._subscribers:
            return
        self._last_push = time.monotonic()
        snap = self.snapshot()
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(snap)

    def subscribe(self) -> asyncio.Queue:
        """Queue mit Schnappschüssen (ca. 1/s und bei Zustandswechsel; bei Überlauf fallen alte weg)."""
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        self._subscribers.append(q)
        q.put_nowait(self.snapshot())
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self._subscribers:
            self._subscribers.remove(q)

    @staticmethod
    def _speed_info(v: float | None) -> dict:
        if v is None or v <= 0:
            return {"kmh": v, "pace": None}
        return {"kmh": round(v, 2), "pace": format_pace(speed_to_pace(v))}

    def _step_brief(self, s: ResolvedStep) -> dict:
        out = {"index": s.index, "label": s.label, "duration_s": s.duration_s, "distance_m": s.distance_m,
               "speed_start_kmh": s.speed_start_kmh, "speed_end_kmh": s.speed_end_kmh,
               "incline_start_pct": s.incline_start_pct, "incline_end_pct": s.incline_end_pct}
        if self.sport == "bike":
            out.update(power_w_start=s.power_w_start, power_w_end=s.power_w_end)
        if s.repeat_index is not None and s.repeat_count is not None:
            out["repeat_index"] = s.repeat_index
            out["repeat_count"] = s.repeat_count
        if len(s.repeat_path) > 1:
            out["repeat_path"] = s.repeat_path
        return out

    def _step_fallback_speed(self, step: ResolvedStep) -> float:
        """Fallback-Tempo für Distanzschritte ohne eigenes oder geerbtes Plantempo (reine Anzeige)."""
        if self.user is not None and step.reference in self.user.ref_paces_s_per_km:
            return self.user.reference_speed_kmh(step.reference)
        return self.guard.limits.min_speed_kmh

    def _dist_step_duration(self, distance_m: float, v_start: float, v_end: float) -> float:
        """Dauer (s) eines Distanzschritts aus dem auf wirksame Grenzen gekappten Plantempo (reine Anzeige)."""
        if distance_m <= 0.0:
            return 0.0
        c0 = self._effective_speed(v_start)[1]
        c1 = self._effective_speed(v_end)[1]
        v_mean = (c0 + c1) / 2.0
        return distance_m / (v_mean / 3.6)

    def _workout_remaining(self) -> tuple[dict | None, float | None]:
        """Gesamt-Restdauer des Workouts und geschätzte Restzeit (reine Anzeige, ohne Seiteneffekte)."""
        if not self.steps or self._state not in ACTIVE or self._course_walk:
            return None, None
        has_time = any(x.duration_s is not None for x in self.steps)
        has_dist = any(x.distance_m is not None for x in self.steps)
        basis = "mixed" if (has_time and has_dist) else ("time" if has_time else "distance")

        s = self._step()
        tail = self.steps[self._step_idx + 1:]

        # Restzeit (für "time", "mixed" und rückwärtskompatibles remaining_est_s)
        s_now = self._speed_base(s)
        if s.duration_s is not None:
            rem_s = max(0.0, s.duration_s - self._step_elapsed)
            prev_speed = s.speed_end_kmh if s.speed_end_kmh is not None else s_now
        else:
            rem_cur_m = max(0.0, s.distance_m - (self._distance - self._step_dist0))
            if s_now is None:
                s_now = self._step_fallback_speed(s)
            s_end = s.speed_end_kmh if s.speed_end_kmh is not None else s_now
            rem_s = self._dist_step_duration(rem_cur_m, s_now, s_end)
            prev_speed = s_end

        for x in tail:
            if x.duration_s is not None:
                rem_s += x.duration_s
                if x.speed_end_kmh is not None:
                    prev_speed = x.speed_end_kmh
            else:
                s0 = x.speed_start_kmh if x.speed_start_kmh is not None else (
                    prev_speed if prev_speed is not None else self._step_fallback_speed(x)
                )
                s1 = x.speed_end_kmh if x.speed_end_kmh is not None else s0
                rem_s += self._dist_step_duration(x.distance_m, s0, s1)
                prev_speed = s1

        est_s = round(rem_s, 1)
        if basis == "distance":
            rem_m = (max(0.0, s.distance_m - (self._distance - self._step_dist0))
                     + sum(x.distance_m for x in tail))
            return {"s": None, "m": round(rem_m, 1), "basis": "distance", "approx": False}, est_s
        if basis == "time":
            return {"s": est_s, "m": None, "basis": "time", "approx": False}, est_s
        rem_has_dist = any(x.distance_m is not None for x in self.steps[self._step_idx:])
        return {"s": est_s, "m": None, "basis": "mixed", "approx": rem_has_dist}, est_s

    def snapshot(self) -> dict:
        """JSON-fähiger Zustand für UI/WebSocket."""
        cur = nxt = None
        upcoming: list[dict] = []
        workout_remaining, remaining_est_s = self._workout_remaining()
        if self.steps and self._state in ACTIVE:
            s = self._step()
            p = self._progress(s)
            base = self._speed_base(s)
            tgt = None if base is None else self._target_speed(base)
            inc = round(self._incline_base(s) + self._off_incline, 1)
            cur = {**self._step_brief(s), "target_speed": self._speed_info(tgt), "target_incline_pct": inc,
                   "progress": round(p, 3),
                   "remaining_s": (max(0.0, s.duration_s - self._step_elapsed) if s.duration_s is not None else None),
                   "remaining_m": (max(0.0, s.distance_m - (self._distance - self._step_dist0))
                                   if s.distance_m is not None else None),
                   "messages": [{"offset_s": m.offset_s, "text": m.text, "reached": i in self._msg_seen}
                                for i, m in enumerate(s.messages)]}
            if self._course_walk:           # offenes Workout: keine Platzhalter-Restdistanz, kein Folgeschritt
                cur.update(distance_m=None, remaining_m=None, remaining_s=None, open=True)
            else:
                upcoming = [self._step_brief(x) for x in self.steps[self._step_idx + 1 : self._step_idx + 4]]
                if upcoming:
                    nxt = dict(upcoming[0])
        out = {
            "state": self._state.value, "state_text": STATE_TEXT[self._state],
            "user": ({"id": self.user.id, "name": self.user.name, "avatar": self.user.avatar,
                     "auto_3d_on_start": self.user.auto_3d_on_start,
                     "bots": getattr(self.user, "bots", "off")} if self.user else None),
            "workout": {"id": self.workout.id, "name": self.workout.name} if self.workout else None,
            "step_index": (self._step_idx + 1) if (self.steps and self._state in ACTIVE) else 0,
            "step_count": len(self.steps),
            "current_step": cur, "next_step": nxt, "upcoming_steps": upcoming,
            "elapsed_s": round(self._elapsed, 1),
            "remaining_est_s": remaining_est_s,
            "distance_m": round(self._distance, 1),
            "telemetry": self.tm.telemetry.to_dict(),
            "hr": self._hr_info(),
            "alarms": [self._presented_alarm(a) for a in self.alarms],
            "hints": list(self.hints),
            "profile": [list(p) for p in profile_points(self.steps, sport=self.sport)] if self.steps else [],
            "manual_offsets": {"speed_kmh": self._off_speed, "speed_pct": round(self._off_speed_pct, 1),
                               "incline_pct": self._off_incline},
            "erg_enabled": self._erg,
            "erg_resume": None if self._erg else self.erg_preview(),
            **self._island_state(),
            "outcome": self._outcome, "reason": self._reason, "run_id": self.run_id,
            "reconnect": dict(self._reconnect) if self._reconnect else None,
            "listen_reason": self._listen_reason if self._state == S.listen_only else None,
            "can_take_control": (self._state == S.listen_only and not self.tm.fault
                                 and not (self._listen_reason == "status_stale" and self.tm.status_is_stale)),
            "takeover": self._step_targets() if self._state == S.listen_only else None,
            "course_walk": self._cw_info(),
            "can_finish": self._can_finish(),     # „Training beenden“ (alle Modi; auch bei verlorener Verbindung)
        }
        if self.sport != "bike" or self.recorder.live_ascent.has_grade:
            out["ascent_m"] = int(round(self.recorder.live_ascent.ascent))
        stats_window = "segment" if (self.steps and not self._course_walk) else "km"
        out["stats"] = self._live_stats.snapshot(window=stats_window)
        if workout_remaining is not None:
            out["workout_remaining"] = workout_remaining
        ghost = self._ghost_state()
        if ghost is not None:
            out["ghost"] = ghost
        scene = self._scene3d()
        if scene is not None:
            out["scene3d"] = scene
        return out
