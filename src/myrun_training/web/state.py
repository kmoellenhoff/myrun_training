# SPDX-License-Identifier: EUPL-1.2
"""AppState: Laufband, Stores, aktuelle TrainingEngine und Verteiler für WebSocket-Clients.

Eine Sperre (`lock`) schützt die Lebenszyklus-Befehle (Verbinden, Trennen, Laden, Start). Der
Not-STOP (`emergency_stop`) nimmt diese Sperre nie und wartet auf keinen anderen Befehl."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import time
from datetime import datetime, timezone
from uuid import uuid4

from .. import __version__
from ..ble.known_device import KnownTreadmillStore
from ..ble.factory import build_hr_backend, build_treadmill
from ..ble.heartrate import HeartRateMonitor, HrEvent
from ..ble.treadmill import MyRunTreadmill, TreadmillEvent
from ..config import Config, resolve_paths
from ..engine import EngineState, TrainingEngine
from ..engine.runner import ACTIVE, hr_zone
from ..fit.garmin import GarminService
from ..strava import StravaService
from ..history import HistoryStore
from ..photos import PhotoSession, _atomic_json, read_manifest
from ..ble import protocol as P
from ..safety import EffectiveLimits, SafetyGuard, de
from ..users import UserProfile, UserStore
from ..workouts.library import WorkoutLibrary, default_examples_dir
from .trainer_state import TrainerService

log = logging.getLogger("myrun_training.web")

CLIENT_QUEUE_MAX = 50
TICK_S = 1.0
SAFE_START_RETRY_S = 5.0        # Pause zwischen Verbindungsversuchen nach dem Dienststart
TREASURE_WAIT_S = 5.0           # C4: Abstand der Prüfung, ob ein laufendes Training gespeichert ist
OBSERVE_POLL_S = 1.0            # Abstand der Prüfung, ob das beobachtete Band steht


class AppState:
    def __init__(self, config: Config, sim: bool = False, time_scale: float | None = None,
                 sim_running: bool = False):
        self.config = config
        self.sim = sim
        paths = resolve_paths(config)
        self.guard = SafetyGuard(config.limits)
        self.tm: MyRunTreadmill
        self.tm, self.sim_device, self.time_scale = build_treadmill(
            config, self.guard, sim=sim, time_scale=time_scale, sim_running=sim_running)
        # Gemerkte Laufband-Adresse (nur echtes Band; der Simulator merkt nichts)
        self.known_treadmill = None if sim else KnownTreadmillStore(paths["data"])
        self.users = UserStore(paths["data"])
        self.library = WorkoutLibrary(paths["workouts"])
        self.history = HistoryStore(paths["data"], fit_options=dataclasses.asdict(config.fit))
        # FIT-Umschreiben, Garmin-Anmeldung und Upload (Hintergrund-Threads, ohne Einfluss auf Laufband/Engine)
        self.garmin = GarminService(paths["data"], self.history, self.users, software_version=__version__)
        # Strava-Nachbearbeitung nach dem Garmin-Upload (Hintergrund-Threads, nur www.strava.com, ohne Einfluss aufs Band)
        self.strava = StravaService(paths["data"], self.history, self.users, config=config.strava)
        self.garmin.on_uploaded = self.strava.on_garmin_uploaded
        self.engine: TrainingEngine | None = None
        self.trainer_service = TrainerService(paths["data"], sim=sim, time_scale=self.time_scale,
                                              prestart_s=config.treadmill.prestart_disconnect_s,
                                              idle_s=config.treadmill.idle_disconnect_s,
                                              busy=self.engine_busy, config=config)
        self.load_id: str | None = None
        self.require_load_id = False
        self.photo_session = None
        self._photo_tasks = set()
        self._photo_sessions = set()
        self.lock = asyncio.Lock()          # Lebenszyklus; NIE für STOP
        # Herzfrequenz (nur Anzeige/Aufzeichnung): Backend (echt/Simulator) und Monitor des aktuellen Nutzers
        self.hr = build_hr_backend(sim=sim, time_scale=self.time_scale,
                                   speed_source=self._hr_speed)
        self.hr_monitor: HeartRateMonitor | None = None
        self.hr_user: str | None = None
        self.hr_max: int | None = None
        self.hr_lock = asyncio.Lock()
        self.hr_scanning = False
        self._pump: asyncio.Task | None = None
        self._pump_q: asyncio.Queue | None = None
        self._clients: set[asyncio.Queue] = set()
        self.service_alarms: list[dict] = []        # Alarme des Dienstes (nicht des Trainings), im Snapshot
        self.safe_start_retry_s = SAFE_START_RETRY_S
        self.safe_start_done = False
        self._safe_task: asyncio.Task | None = None
        # Beobachtungszustand ohne Training (Dienststart bei laufendem Band / Zustand unlesbar):
        # {"reason": "service_start" | "state_unknown", "speed_kmh": float | None}; kein automatischer STOP.
        self.service_observe: dict | None = None
        self._observe_task: asyncio.Task | None = None
        # Verbindung erst beim Start (connect_on_start = false): gemeinsamer Verbindungsaufbau (Start, STOP, Seite
        # „Laufband“) und Trennen nach Trainingsende
        self._connect_task: asyncio.Task | None = None
        self._idle_task: asyncio.Task | None = None
        self._idle_engine: TrainingEngine | None = None
        self.idle_disconnect_s = float(config.treadmill.idle_disconnect_s)
        # Trennen ohne Start: nach Verbinden im Schritt „Gerät“ (oder Seite „Laufband“) ohne folgendes Training
        self._prestart_task: asyncio.Task | None = None
        self.prestart_disconnect_s = float(config.treadmill.prestart_disconnect_s)
        # Lange Pause trennt, sehr lange Pause beendet (Entscheidung des Nutzers 06.12.2026; Laufband und Rolle)
        self.pause_disconnect_s = float(config.treadmill.pause_disconnect_s)
        self.pause_auto_finish_s = float(config.treadmill.pause_auto_finish_s)
        self.pause_recheck_s = 300.0        # erneute Prüfung, wenn das Band beim Trennen/Beenden läuft oder unbekannt ist
        self._pause_task: asyncio.Task | None = None
        self._pause_ctx: dict | None = None
        self._pause_bg: set[asyncio.Task] = set()
        self._resume_busy = 0
        self._treasure_task: asyncio.Task | None = None     # C4: additive Neuberechnung der Schatzkarte beim Start
        self.treasure_wait_s = TREASURE_WAIT_S
        self.tm.add_listener(self._on_tm_event)

    # ------------------------------------------------------------------ Start/Ende
    def startup(self) -> None:
        try:
            n = self.library.ensure_examples(default_examples_dir())
            if n:
                log.info("%d Beispiel-Workouts angelegt", n)
        except Exception:       # noqa: BLE001
            log.warning("Beispiel-Workouts konnten nicht angelegt werden", exc_info=True)
        self._treasure_task = asyncio.get_running_loop().create_task(self._treasure_catchup())
        if self.config.treadmill.connect_on_start:
            self._safe_task = asyncio.get_running_loop().create_task(self._safe_start())
        else:
            log.info("connect_on_start = false: Das Laufband wird erst beim Start eines Trainings verbunden "
                     "(auch nach einem Neustart des Dienstes nicht von selbst)")

    # ------------------------------------------------------------------ Schatzkarte beim Dienststart (C4)
    async def _treasure_catchup(self) -> None:
        """Rechnet im Hintergrund für alle Nutzer die Wege-Karte aus allen Läufen nach und fügt Abzeichen nach den heutigen
        Regeln hinzu (nie entfernen). Läuft ein Training, wird bis zu dessen Speicherung gewartet. Fehler nur protokolliert;
        weder Oberfläche noch STOP warten darauf (eigener Task, Berechnung in einem Thread)."""
        from .. import badges
        try:
            users = [u.id for u in self.users.list()]
            for user_id in users:
                while self.engine_busy():
                    await asyncio.sleep(self.treasure_wait_s)
                try:
                    if await asyncio.to_thread(badges._run_ids, self.history, user_id):
                        await asyncio.to_thread(badges.rebuild, self.history, user_id)
                except Exception:       # noqa: BLE001
                    log.warning("Schatzkarte beim Start für einen Nutzer nicht nachgerechnet", exc_info=True)
        except asyncio.CancelledError:
            raise
        except Exception:       # noqa: BLE001
            log.warning("Schatzkarte beim Start nicht nachgerechnet", exc_info=True)

    # ------------------------------------------------------------------ sicherer Zustand beim Dienststart
    def _service_alarm(self, kind: str, message: str, level: str, calm_message: str | None = None) -> None:
        """`calm_message`: ohne aktives Training (nicht engine_busy) wird der Alarm nur ruhig (info, dieser Text) angezeigt;
        mit Trainingsstart gilt wieder `level`/`message` (Entscheidung des Nutzers, 01.12.2026). Nur Darstellung."""
        for a in self.service_alarms:
            if a["kind"] == kind and a["active"]:
                a["message"] = message
                a["calm_message"] = calm_message
                break
        else:
            self.service_alarms.append({"kind": kind, "message": message, "level": level, "t": 0.0,
                                        "wallclock": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                        "active": True, "calm_message": calm_message})
        log.warning("Dienst-Alarm %s: %s", kind, message)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.broadcast({"type": "event", "data": {"kind": kind, "message": message, "t": now}})
        self.broadcast({"type": "snapshot", "data": self.snapshot()})

    def _presented_service_alarm(self, a: dict) -> dict:
        out = dict(a)
        calm = out.pop("calm_message", None)
        if calm and not self.engine_busy():
            out["level"] = "info"
            out["message"] = calm
        return out

    def _clear_service_alarm(self, *kinds: str) -> None:
        changed = False
        for a in self.service_alarms:
            if a["kind"] in kinds and a["active"]:
                a["active"] = False
                changed = True
        if changed:
            self.broadcast({"type": "snapshot", "data": self.snapshot()})

    async def _safe_start(self) -> None:
        """Nach dem Dienststart: Band verbinden, Zustand lesen, laufendes Band stoppen (nur erlaubte Befehle:
        Init, Setup, Lesebefehle, STOP; nie START). Läuft im Hintergrund, Versuche wiederholen sich."""
        tm = self.tm
        failed_once = False
        while True:
            try:
                async with self.lock:
                    if not tm.connected:
                        await tm.connect()
                    await tm.prepare()
                    if self.engine_busy():
                        log.info("Dienststart: Training bereits aktiv, keine Prüfung des Bandzustands")
                    elif tm.believed_running():
                        if self.config.treadmill.on_service_start_running == "stop":
                            ok = await tm.stop()
                            if ok:
                                self._service_alarm("restart_band_stopped", "Dienst neu gestartet – Band lief und "
                                                    "wurde gestoppt. Band physisch prüfen.", "warning",
                                                    calm_message="Dienst neu gestartet – Band lief und wurde gestoppt.")
                            else:
                                self._service_alarm("restart_stop_failed", "Dienst neu gestartet – Band lief, STOP "
                                                    "wurde NICHT bestätigt! Band physisch prüfen, "
                                                    "Not-Stopp-Schlüssel ziehen!", "critical",
                                                    calm_message="Dienst neu gestartet – Band lief, STOP wurde nicht "
                                                    "bestätigt. Band prüfen (STOP unten erneut senden).")
                                raise RuntimeError("STOP nach Dienststart nicht bestätigt")
                        else:
                            self._begin_observe("service_start", tm.telemetry.speed_meas_kmh)
                    else:
                        log.info("Dienststart: Band steht, sicherer Zustand bestätigt")
                self._clear_service_alarm("no_connection_on_start", "restart_stop_failed")
                if self.service_observe is not None and self.service_observe["reason"] == "state_unknown":
                    self._end_observe()
                self.safe_start_done = True
                return
            except asyncio.CancelledError:
                raise
            except Exception as e:      # noqa: BLE001
                log.warning("Dienststart: Prüfung des Bandes fehlgeschlagen (%s: %s), neuer Versuch",
                            type(e).__name__, e)
                if not failed_once and not tm.connected:
                    failed_once = True
                    self._service_alarm("no_connection_on_start", "Keine Verbindung zum Laufband nach "
                                        "Dienststart – Band physisch prüfen. Versuche laufen weiter.", "critical",
                                        calm_message="Laufband noch nicht verbunden – Verbindungsversuche laufen.")
                if tm.connected and not self.engine_busy():
                    if self.config.treadmill.on_service_start_running == "stop":
                        # altes Verhalten: Zustand unklar, vorsichtshalber STOP – schadet nie.
                        try:
                            await tm.stop()
                        except Exception:   # noqa: BLE001
                            log.debug("STOP nach Fehlversuch fehlgeschlagen", exc_info=True)
                    elif self.service_observe is None:
                        self._begin_observe("state_unknown", None)
                try:
                    await tm.disconnect()
                except Exception:       # noqa: BLE001
                    log.debug("Trennen nach Fehlversuch fehlgeschlagen", exc_info=True)
                await asyncio.sleep(self.safe_start_retry_s)

    # ------------------------------------------------------------------ Verbindung nur beim Training
    def band_connect_mode(self) -> str:
        """„on_start“: Band verbindet erst beim Start (Standard); „always“: wie früher beim Dienststart."""
        return "always" if self.config.treadmill.connect_on_start else "on_start"

    async def connect_band(self) -> None:
        """Band verbinden (Zeitlimit `connect_timeout_s`); gleichzeitige Aufrufe (Start, STOP, Seite „Laufband“) teilen
        sich einen Verbindungsaufbau. Wirft bei Misserfolg. Nur durch eine Nutzeraktion aufrufen, nie automatisch."""
        if self.tm.connected:
            return
        t = self._connect_task
        if t is None or t.done():
            t = self._connect_task = asyncio.get_running_loop().create_task(self._connect_now())
        await asyncio.shield(t)
        e = self.engine
        if e is not None and getattr(e, "sport", "run") != "bike":
            e.link_released = False         # wieder verbunden: das gewollte Trennen der Pause ist aufgehoben

    async def _connect_now(self) -> None:
        await asyncio.wait_for(self.tm.connect(), float(self.config.treadmill.connect_timeout_s) + 5.0)

    async def drop_band(self) -> None:
        """Verbindung sauber trennen (ohne STOP; Aufrufer entscheiden vorher, ob gestoppt werden muss). Wirft nie."""
        try:
            await self.tm.disconnect()
        except Exception:       # noqa: BLE001
            log.debug("Trennen fehlgeschlagen", exc_info=True)
        self.broadcast({"type": "snapshot", "data": self.snapshot()})

    def arm_idle_disconnect(self, engine: TrainingEngine | None) -> None:
        """Nach Trainingsende (oder einem STOP ohne Training): nach `idle_disconnect_s` trennen, falls bis dahin kein neues
        Training geladen/gestartet wurde und das Band steht. Mehrfaches Aufrufen für dieselbe Engine ist harmlos."""
        if engine is not None and getattr(engine, "sport", "run") == "bike":
            self.trainer_service.arm_idle()
            return
        if self.config.treadmill.connect_on_start:
            return
        t = self._idle_task
        if t is not None and not t.done():
            if self._idle_engine is engine:
                return
            t.cancel()
        self._idle_engine = engine
        self._idle_task = asyncio.get_running_loop().create_task(self._idle_disconnect(engine))

    async def _idle_disconnect(self, engine: TrainingEngine | None) -> None:
        """Trennt (ohne STOP) nur, wenn keine Engine aktiv ist, keine neue Engine geladen wurde und das Band steht. Läuft
        das Band noch (z. B. Bedienung an der Konsole), bleibt die Verbindung und es wird später erneut geprüft."""
        await self._disconnect_when_standing(self.idle_disconnect_s, engine, True, "Training beendet")

    def arm_prestart_disconnect(self) -> None:
        """Nach dem Verbinden ohne Training (Schritt „Gerät“, Seite „Laufband“): nach `prestart_disconnect_s` trennen, falls
        bis dahin kein Training gestartet wurde und das Band steht. Erneutes Aufrufen startet die Frist neu. Ein anderes
        geladenes Training ändert nichts (die Frist läuft weiter); ein Start oder ein Trainingsende ersetzt sie."""
        if self.config.treadmill.connect_on_start:
            return
        self.cancel_prestart_disconnect()
        self._prestart_task = asyncio.get_running_loop().create_task(
            self._disconnect_when_standing(self.prestart_disconnect_s, None, False, "Kein Training gestartet"))

    def cancel_prestart_disconnect(self) -> None:
        t, self._prestart_task = self._prestart_task, None
        if t is not None and not t.done() and t is not asyncio.current_task():
            t.cancel()

    async def _disconnect_when_standing(self, delay_s: float, engine: TrainingEngine | None, same_engine: bool,
                                        reason: str) -> None:
        """Gemeinsame Schleife für „Trennen nach Trainingsende“ und „Trennen ohne Start“: nach `delay_s` trennen (ohne
        STOP), sofern keine Engine aktiv ist (und bei `same_engine` keine neue geladen wurde) und das Band steht;
        sonst bleibt die Verbindung und es wird nach `delay_s` erneut geprüft."""
        try:
            while True:
                await asyncio.sleep(delay_s)
                if not self.tm.connected:
                    return
                if (same_engine and self.engine is not engine) or self.engine_busy():
                    return
                if self.tm.telemetry.state is None or self.tm.status_is_stale:
                    try:
                        await asyncio.wait_for(self.tm.refresh_status(), 5.0)
                    except Exception:       # noqa: BLE001
                        log.debug("Status vor dem Trennen nicht lesbar", exc_info=True)
                async with self.lock:
                    if not self.tm.connected or (same_engine and self.engine is not engine) or self.engine_busy():
                        return
                    if not self._belt_standing():
                        log.info("Band läuft oder Zustand unbekannt: bleibt verbunden, neue Prüfung in %.0f s", delay_s)
                        continue
                    log.info("%s: Verbindung zum Laufband wird getrennt", reason)
                    await self.drop_band()
                    return
        except asyncio.CancelledError:
            raise
        except Exception:       # noqa: BLE001
            log.warning("Trennen (%s) fehlgeschlagen", reason, exc_info=True)

    # ------------------------------------------------------------------ Lange Pause: trennen, später beenden
    # Entscheidung des Nutzers 06.12.2026: Der STOP-Knopf schickt ein Training in die Pause. Wird es nicht beendet (z. B.
    # Browser zu), bliebe das Gerät stundenlang verbunden. Daher: nach `pause_disconnect_s` Pause trennen (ohne STOP;
    # „Fortsetzen“ verbindet neu), nach `pause_auto_finish_s` Pause das Training wie „Training beenden“ beenden und speichern.
    # Das gewollte Trennen ist KEIN Verbindungsverlust: `engine.link_released` kennzeichnet es, `tm.disconnect()` setzt
    # `_closing` (kein `connection_lost`, keine Wiederverbindung); die Oberfläche zeigt nur einen ruhigen Hinweis.
    def _pause_current(self, engine, episode: int) -> bool:
        return (engine is self.engine and engine.state == EngineState.paused and engine.pause_episode == episode)

    def _sync_pause_watch(self, engine) -> None:
        """Pro Schnappschuss: bei „pausiert“ eine Überwachung je Pause starten, bei jedem anderen Zustand beenden."""
        if engine is not self.engine:
            return
        ctx, t = self._pause_ctx, self._pause_task
        if engine.state == EngineState.paused and engine.paused_since is not None:
            if ctx is not None and ctx["engine"] is engine and ctx["episode"] == engine.pause_episode \
                    and t is not None and not t.done():
                return
            self._cancel_pause_watch()
            bike = getattr(engine, "sport", "run") == "bike"
            dc = self.pause_disconnect_s if (self.pause_disconnect_s > 0 and
                                             (bike or not self.config.treadmill.connect_on_start)) else 0.0
            fin = self.pause_auto_finish_s
            if dc <= 0 and fin <= 0:
                return
            since = engine.paused_since
            self._pause_ctx = {"engine": engine, "episode": engine.pause_episode, "bike": bike,
                               "disconnect_at": since + dc if dc > 0 else None,
                               "finish_at": since + fin if fin > 0 else None}
            self._pause_task = asyncio.get_running_loop().create_task(self._pause_watch(self._pause_ctx))
        elif ctx is not None:
            self._cancel_pause_watch()

    def _cancel_pause_watch(self) -> None:
        t, self._pause_task = self._pause_task, None
        self._pause_ctx = None
        if t is not None and not t.done() and t is not asyncio.current_task():
            t.cancel()

    async def _pause_watch(self, ctx: dict) -> None:
        engine, episode = ctx["engine"], ctx["episode"]
        try:
            while self._pause_current(engine, episode):
                due = [x for x in (ctx["disconnect_at"], ctx["finish_at"]) if x is not None]
                if not due:
                    return
                await asyncio.sleep(max(0.0, min(due) - time.monotonic()))
                if not self._pause_current(engine, episode):
                    return
                now = time.monotonic()
                if ctx["disconnect_at"] is not None and now >= ctx["disconnect_at"]:
                    await self._pause_try_disconnect(engine, episode)
                    # Verbindung später (z. B. für STOP) neu aufgebaut: nach derselben Zeit wieder trennen; bleibt sie
                    # (Band läuft/unbekannt), wird nach derselben Zeit erneut geprüft.
                    ctx["disconnect_at"] = time.monotonic() + self.pause_disconnect_s
                if ctx["finish_at"] is not None and time.monotonic() >= ctx["finish_at"]:
                    if await self._pause_try_finish(engine, episode):
                        return
                    ctx["finish_at"] = time.monotonic() + max(1.0, min(self.pause_recheck_s, self.pause_auto_finish_s))
        except asyncio.CancelledError:
            raise
        except Exception:       # noqa: BLE001
            log.warning("Überwachung der Pause fehlgeschlagen", exc_info=True)

    async def _fresh_belt_standing(self) -> bool:
        if self.tm.telemetry.state is None or self.tm.status_is_stale:
            try:
                await asyncio.wait_for(self.tm.refresh_status(), 5.0)
            except Exception:       # noqa: BLE001
                log.debug("Status in der Pause nicht lesbar", exc_info=True)
        return self._belt_standing()

    async def release_link(self, engine) -> None:
        """Verbindung in der Pause GEWOLLT trennen (ohne STOP): zuerst kennzeichnen, dann trennen."""
        engine.link_released = True
        if getattr(engine, "sport", "run") == "bike":
            await self.trainer_service.disconnect()
            self.broadcast({"type": "snapshot", "data": self.snapshot()})
        else:
            await self.drop_band()

    def _link_up(self, engine) -> bool:
        if getattr(engine, "sport", "run") == "bike":
            return bool(self.trainer_service.status()["connected"])
        return self.tm.connected

    async def _pause_try_disconnect(self, engine, episode: int) -> None:
        bike = getattr(engine, "sport", "run") == "bike"
        if not self._link_up(engine) or self._resume_busy:
            return
        if not bike and not await self._fresh_belt_standing():
            log.info("Pause: Band läuft oder Zustand unbekannt, bleibt verbunden")
            return
        async with self.lock:
            if not self._pause_current(engine, episode) or not self._link_up(engine) or self._resume_busy:
                return
            if not bike and not self._belt_standing():
                return
            log.info("Lange Pause: Verbindung zum %s wird getrennt (kein STOP, kein Verbindungsverlust)",
                     "Rolle" if bike else "Laufband")
            await self.release_link(engine)

    async def _pause_try_finish(self, engine, episode: int) -> bool:
        """Beendet ein sehr lange pausiertes Training (genau der Weg von „Training beenden“). Läuft das Band oder ist es
        unbekannt, wird nicht beendet. True, wenn das Ende ausgelöst wurde."""
        bike = getattr(engine, "sport", "run") == "bike"
        if self._resume_busy:
            return False
        if not bike:
            if self.tm.connected:
                if not await self._fresh_belt_standing():
                    log.info("Pause: Band läuft oder Zustand unbekannt, Training wird nicht automatisch beendet")
                    return False
            elif not engine.link_released:
                return False
        if not self._pause_current(engine, episode):
            return False
        log.info("Sehr lange Pause: Training wird automatisch beendet und gespeichert")
        task = asyncio.get_running_loop().create_task(engine.finish(auto=True))
        self._pause_bg.add(task)
        task.add_done_callback(self._pause_bg.discard)
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            raise
        except Exception as e:      # noqa: BLE001
            log.warning("Automatisches Beenden nicht möglich: %s: %s", type(e).__name__, e)
            return False
        return True

    def pause_info(self) -> dict | None:
        """Zustand der langen Pause für Snapshot und Oberfläche (None, wenn nicht pausiert oder nichts geplant)."""
        e, ctx = self.engine, self._pause_ctx
        if e is None or ctx is None or ctx["engine"] is not e or not self._pause_current(e, ctx["episode"]):
            return None
        up = self._link_up(e)
        now = time.monotonic()
        left = lambda t: None if t is None else max(0, int(round(t - now)))     # noqa: E731
        return {"disconnected": bool(e.link_released and not up),
                "disconnect_in_s": left(ctx["disconnect_at"]) if up else None,
                "finish_in_s": left(ctx["finish_at"])}

    def _pause_alarm(self, info: dict, bike: bool) -> dict | None:
        what = "Rolle" if bike else "Laufband"
        if info["disconnected"]:
            msg = f"{what} getrennt (lange Pause). „Fortsetzen“ verbindet neu."
            if info["finish_in_s"] is not None and info["finish_in_s"] <= 300:
                msg += f" Das Training wird in {max(1, -(-info['finish_in_s'] // 60))} min automatisch beendet."
        elif info["disconnect_in_s"] is not None:
            msg = f"{what} trennt in {max(1, -(-info['disconnect_in_s'] // 60))} min (lange Pause)."
        elif info["finish_in_s"] is not None and info["finish_in_s"] <= 300:
            msg = f"Das Training wird in {max(1, -(-info['finish_in_s'] // 60))} min automatisch beendet (lange Pause)."
        else:
            return None
        return {"kind": "pause_disconnect", "message": msg, "level": "info", "t": 0.0, "active": True,
                "wallclock": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    # ------------------------------------------------------------------ Beobachtungszustand (kein Training)
    def _begin_observe(self, reason: str, speed_kmh: float | None) -> None:
        """Band läuft (oder Zustand unbekannt) und niemand steuert es: nur beobachten, Popup mit STOP in der
        Oberfläche. Es wird nie automatisch gestoppt (Entscheidung des Nutzers, 29.11.2026)."""
        self.service_observe = {"reason": reason, "speed_kmh": speed_kmh}
        if reason == "service_start":
            v = "" if speed_kmh is None else f" (Ist {de(speed_kmh, 1)} km/h)"
            self._service_alarm("service_observe", f"Dienst neu gestartet – das Band läuft{v} und wird nur "
                                "beobachtet. Bedienung über die Konsole des Laufbands.", "critical",
                                calm_message=f"Band läuft{v} (Bedienung an der Konsole) – die App beobachtet nur.")
        else:
            self._service_alarm("service_observe", "Zustand des Bandes unbekannt – Band physisch prüfen.",
                                "critical", calm_message="Zustand des Bandes noch unbekannt (keine Verbindung). "
                                "Vor dem Training Band prüfen.")
        if self._observe_task is None or self._observe_task.done():
            self._observe_task = asyncio.get_running_loop().create_task(self._observe_loop())

    def _end_observe(self) -> None:
        self.service_observe = None
        self._clear_service_alarm("service_observe")

    def _belt_standing(self) -> bool:
        t = self.tm.telemetry
        return bool(t.connected and t.state and not t.state.startswith(P.RUNNING_STATE_PREFIX)
                    and (t.speed_meas_kmh or 0.0) <= P.BELT_THRESHOLD_KMH)

    async def _observe_loop(self) -> None:
        """Liest weiter den Status (der Status-Zyklus des Laufbands läuft); steht das Band, verschwindet der Alarm."""
        while self.service_observe is not None:
            await asyncio.sleep(OBSERVE_POLL_S)
            ob = self.service_observe
            if ob is None or ob["reason"] != "service_start":
                continue
            if self._belt_standing():
                log.info("Beobachtetes Band steht: Alarm gelöscht")
                self._end_observe()
            else:
                ob["speed_kmh"] = self.tm.telemetry.speed_meas_kmh

    def band_observed_running(self) -> str | None:
        """Meldung, wenn ein Training nicht geladen werden darf, weil das Band im Beobachtungszustand läuft."""
        ob = self.service_observe
        if ob is None:
            return None
        if ob["reason"] == "service_start" and self._belt_standing():
            self._end_observe()
            return None
        if ob["reason"] == "service_start":
            return "Das Band läuft (nur beobachtet): erst stoppen (STOP) bzw. auslaufen lassen"
        return "Der Zustand des Bandes ist unbekannt: Band physisch prüfen, ggf. STOP"

    async def _wait_connected(self, timeout_s: float) -> bool:
        end = time.monotonic() + timeout_s
        while not self.tm.connected and time.monotonic() < end:
            await asyncio.sleep(0.05)
        return self.tm.connected

    async def shutdown(self) -> None:
        """Laufendes Training mit STOP beenden (Historie wird gespeichert), danach trennen."""
        tm, engine = self.tm, self.engine
        o, self._observe_task = self._observe_task, None
        if o is not None:
            o.cancel()
        it, self._idle_task = self._idle_task, None
        if it is not None:
            it.cancel()
        self.cancel_prestart_disconnect()
        self._cancel_pause_watch()
        tt, self._treasure_task = self._treasure_task, None
        if tt is not None:
            tt.cancel()
        t, self._safe_task = self._safe_task, None
        if t is not None:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):     # noqa: BLE001
                pass
        deadline = time.monotonic() + float(self.config.treadmill.reconnect_timeout_s)
        try:
            if (engine is not None and getattr(engine, "sport", "run") != "bike"
                    and engine.state in ACTIVE and not tm.connected and not engine.link_released):
                log.warning("Beenden ohne Verbindung zum Laufband: warte bis zu %.0f s auf Wiederverbindung "
                            "für STOP", self.config.treadmill.reconnect_timeout_s)
                await self._wait_connected(max(0.0, deadline - time.monotonic()))
            if engine is not None:
                await engine.close()
            if self._photo_tasks:
                await asyncio.gather(*self._photo_tasks, return_exceptions=True)
            await asyncio.to_thread(self.garmin.wait, 10.0)       # laufenden Upload kurz abwarten (nie das Band)
            await asyncio.to_thread(self.strava.shutdown)         # wartende Strava-Suchläufe abbrechen
            await self.hr_stop()
            await self._stop_pump()
            if not tm.connected and tm.telemetry.state and tm.believed_running():
                log.warning("Keine Verbindung, Band läuft womöglich: warte auf Wiederverbindung für STOP")
                await self._wait_connected(max(0.0, deadline - time.monotonic()))
            if tm.connected and tm.believed_running():
                ok = await tm.stop()
                if not ok:
                    log.error("STOP beim Beenden nicht bestätigt - Band physisch prüfen, Not-Stopp-Schlüssel!")
            elif not tm.connected and tm.telemetry.state and tm.believed_running():
                log.error("Beendet ohne Verbindung - STOP NICHT gesendet! Band physisch prüfen, "
                          "Not-Stopp-Schlüssel ziehen!")
        except Exception:       # noqa: BLE001
            log.exception("Fehler beim Beenden")
        finally:
            try:
                await tm.disconnect()
            finally:
                if self.sim_device is not None:
                    await self.sim_device.close()
                await self.hr.close()
                await self.trainer_service.close()

    # ------------------------------------------------------------------ Herzfrequenz
    def _hr_speed(self) -> float:
        e = self.engine
        if e is not None and getattr(e, "sport", "run") == "bike":
            return e.tm.telemetry.speed_meas_kmh or 0.0
        return self.tm.telemetry.speed_meas_kmh or 0.0

    def hr_bpm(self) -> int | None:
        m = self.hr_monitor
        return m.bpm if m is not None else None

    def hr_brief(self) -> dict:
        m = self.hr_monitor
        if m is None:
            return {"connected": False, "state": "none"}
        return {"connected": m.connected, "state": m.state}

    def hr_info(self) -> dict:
        """HF-Teil des Snapshots (ohne Engine)."""
        bpm = self.hr_bpm()
        return {"bpm": bpm, **self.hr_brief(), "zone": hr_zone(bpm, self.hr_max), "hr_max": self.hr_max}

    def hr_status(self) -> dict:
        m = self.hr_monitor
        d = m.status() if m is not None else {"address": "", "name": "", "state": "none", "connected": False,
                                              "bpm": None, "contact": None, "age_s": None, "error": None}
        d.pop("address", None)          # Adressen verlassen den Pi nicht unnötig
        d["user"] = self.hr_user
        d["scanning"] = self.hr_scanning
        d["simulated"] = self.hr.sim_device is not None
        return d

    def _on_hr_event(self, ev: HrEvent) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.broadcast({"type": "event", "data": {"kind": ev.kind, "message": ev.message, "t": now}})

    async def hr_start(self, user: UserProfile) -> None:
        """HF-Monitor für den Sensor des Nutzers starten (Nutzerwechsel schaltet um). Wirft nie."""
        try:
            async with self.hr_lock:
                sensor = user.hr_sensor
                self.hr_max = user.hr_max
                m = self.hr_monitor
                if m is not None and (not sensor.address or m.address != sensor.address):
                    await self._hr_stop_locked()
                    m = None
                self.hr_user = user.id if sensor.address else None
                if not sensor.address:
                    return
                if m is None:
                    m = self.hr.make_monitor(sensor.address, sensor.name)
                    m.priority_offline = lambda: (
                        m._coordinator.priority_offline
                        and getattr(self.engine, "sport", "run") != "bike")
                    m.add_listener(self._on_hr_event)
                    self.hr_monitor = m
                m.name = sensor.name
                m.start()
        except Exception:       # noqa: BLE001 - HF darf nie stören
            log.exception("HF-Monitor konnte nicht gestartet werden")

    async def _hr_stop_locked(self) -> None:
        m, self.hr_monitor = self.hr_monitor, None
        self.hr_user = None
        if m is not None:
            try:
                await m.stop()
            except Exception:       # noqa: BLE001
                log.exception("HF-Monitor konnte nicht gestoppt werden")

    async def hr_stop(self) -> None:
        async with self.hr_lock:
            await self._hr_stop_locked()

    # ------------------------------------------------------------------ Engine
    async def replace_engine(self, *, require_load_id: bool = False, sport: str = "run") -> TrainingEngine:
        """Neue Engine anlegen (nur unter `lock`, nur wenn die alte nicht aktiv ist)."""
        if sport == "run":
            self._clear_service_alarm("restart_band_stopped")
            self._end_observe()
        self._cancel_pause_watch()
        if self.engine is not None:
            previous_session = self.photo_session
            await self._stop_pump()
            await self.engine.close()
            # Eine nie gestartete Ladung hat keinen gespeicherten Lauf und darf
            # weder Bilder noch eine Session dauerhaft im Speicher behalten.
            if previous_session is not None and not previous_session.finish_started:
                await asyncio.to_thread(previous_session.close)
                self._photo_sessions.discard(previous_session)
        if sport == "bike":
            from ..engine.bike import BikeTrainingEngine
            eng = BikeTrainingEngine(self.trainer_service, self.config.trainer, time_scale=self.time_scale,
                                     history=self.history, software_version=__version__, hr_source=self.hr_bpm,
                                     hr_status=self.hr_brief,
                                     on_saved=lambda profile, run_id: self._photo_on_saved(eng, profile, run_id))
        else:
            eng = TrainingEngine(self.tm, self.guard, time_scale=self.time_scale, history=self.history,
                                 software_version=__version__, hr_source=self.hr_bpm, hr_status=self.hr_brief,
                                 on_saved=lambda profile, run_id: self._photo_on_saved(eng, profile, run_id))
        eng.simulated = bool(self.sim)      # VORÜBERGEHEND (Entwicklung) – wird entfernt
        self.engine = eng
        self.photo_session = None
        self.load_id = uuid4().hex
        self.require_load_id = require_load_id
        self._pump_q = eng.subscribe()
        self._pump = asyncio.get_running_loop().create_task(self._pump_loop(eng, self._pump_q))
        return eng

    async def _stop_pump(self) -> None:
        t, self._pump = self._pump, None
        if t is not None:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):     # noqa: BLE001
                pass
        if self.engine is not None and self._pump_q is not None:
            self.engine.unsubscribe(self._pump_q)
        self._pump_q = None

    async def _pump_loop(self, engine: TrainingEngine, q: asyncio.Queue) -> None:
        while True:
            snap = await q.get()
            self._sync_pause_watch(engine)
            if snap.get("state") in ("finishing", "finished", "aborted"):
                self._photo_begin_finish(engine)
            if snap.get("state") in ("finished", "aborted"):
                self.arm_idle_disconnect(engine)
            self.broadcast({"type": "snapshot", "data": self._decorate(snap)})

    def configure_photos(self, engine, user) -> None:
        settings = getattr(user, "photos", None)
        if settings is not None and settings.enabled and engine.course3d is not None:
            session = PhotoSession(settings.max_count)
            session.engine = engine
            session.profile = user
            session.saved = False
            session.finish_started = False
            session.terminal_at = None
            session.finish_event = asyncio.Event()
            session.done = asyncio.Event()
            self.photo_session = session
            self._photo_sessions.add(session)

    def _photo_on_saved(self, engine, profile, run_id) -> None:
        session = self.photo_session
        if session is None or session.engine is not engine:
            self.garmin.on_run_saved(profile, run_id)
            return
        session.saved = True
        self._photo_begin_finish(engine)

    def _photo_begin_finish(self, engine) -> None:
        session = self.photo_session
        if session is None or session.engine is not engine or session.finish_started:
            return
        session.finish_started = True
        task = asyncio.create_task(self._finish_photos(session))
        self._photo_tasks.add(task)
        task.add_done_callback(self._photo_tasks.discard)

    async def _finish_photos(self, session) -> None:
        engine = session.engine
        try:
            while engine.state == EngineState.finishing:
                await asyncio.sleep(0.1)
            session.terminal_at = time.monotonic()
            if engine.run_id:
                run_dir = self.history.run_dir(session.profile.id, engine.run_id)
                await asyncio.to_thread(session.attach, run_dir)
                if engine.state == EngineState.finished and not any(p[0]["kind"] == "finish" for p in session.items):
                    try:
                        await asyncio.wait_for(session.finish_event.wait(), timeout=5.0)
                    except asyncio.TimeoutError:
                        pass
                await asyncio.to_thread(session.close)
                if session.items:
                    await asyncio.to_thread(self._photo_map, session, engine.run_id)
        except Exception:
            log.exception("Aktivitätsfotos konnten nicht abgeschlossen werden")
        finally:
            await asyncio.to_thread(session.close)
            session.done.set()
            self._photo_sessions.discard(session)
            if session.saved and engine.run_id:
                self.garmin.on_run_saved(session.profile, engine.run_id)

    async def wait_photos(self, user_id: str, run_id: str) -> None:
        session = next((s for s in self._photo_sessions if s.profile.id == user_id and s.engine.run_id == run_id), None)
        if session:
            await session.done.wait()

    def _photo_map(self, session, run_id) -> None:
        from ..photo_map import render_photo_map, position_at_distance
        from ..photos import _atomic_json, read_manifest
        run_dir = self.history.run_dir(session.profile.id, run_id)
        track = self.history.track(session.profile.id, run_id, include_distances=True)
        manifest = read_manifest(run_dir)
        geo = self.history._course3d_geo(self.history.get(session.profile.id, run_id))
        for photo in manifest["photos"]:
            distance = photo.get("distance_m")
            position = position_at_distance(track, distance) if distance is not None else None
            if position is None:
                continue
            if track and track.get("coords") == "local":
                photo["position"] = position
                if geo is not None:
                    if hasattr(geo, "local_to_geo"):
                        photo["gps"] = list(geo.local_to_geo(*position))
                    elif hasattr(geo, "origin"):
                        from ..courses.island3d import local_to_geo
                        photo["gps"] = list(local_to_geo(*position, *geo.origin))
            else:
                photo["gps"] = position
        data = render_photo_map(track, manifest["photos"])
        folder = run_dir / "photos"
        folder.mkdir(exist_ok=True)
        tmp = folder / ".map.png.tmp"
        try:
            tmp.write_bytes(data)
            tmp.replace(folder / "map.png")
        finally:
            tmp.unlink(missing_ok=True)
        manifest["map"] = {"id": "map", "filename": "map.png", "content_type": "image/png"}
        _atomic_json(run_dir / "photos.json", manifest)

    def engine_busy(self) -> bool:
        e = self.engine
        return e is not None and (e.state in ACTIVE or e.state == EngineState.finishing)

    # ------------------------------------------------------------------ Not-STOP
    async def connect_for_stop(self) -> None:
        """Bewusste Nutzeraktion „STOP“ ohne Verbindung: verbindet bei Bedarf (kein automatisches Verbinden) und trennt
        später wieder (Leerlauf-Trennen). Scheitert es, folgt die übliche Meldung „STOP NICHT bestätigt“. Wirft nie."""
        if self.tm.connected or self.tm.link_recovering or self.config.treadmill.connect_on_start:
            return
        try:
            await self.connect_band()
            self.arm_idle_disconnect(self.engine)
        except Exception as ex:     # noqa: BLE001
            log.error("Verbinden für STOP fehlgeschlagen: %s: %s", type(ex).__name__, ex)

    async def emergency_stop(self) -> dict:
        """STOP, immer. Keine Sperre, kein 409. Liefert {stop_confirmed, message}."""
        e = self.engine
        try:
            if e is not None and getattr(e, "sport", "run") == "bike":
                ok = await e.stop()
                return {"stop_confirmed": bool(ok), "message": "Radtraining gestoppt." if ok else "Radtraining nicht bestätigt."}
            await self.connect_for_stop()
            if e is not None and self.engine_busy():
                ok = await e.stop()
            else:
                ok = await self.tm.stop()
        except Exception as ex:     # noqa: BLE001 - nie einen Fehler statt einer Antwort
            log.exception("Not-STOP fehlgeschlagen")
            return {"stop_confirmed": False,
                    "message": f"STOP fehlgeschlagen ({type(ex).__name__}) - Not-Stopp-Schlüssel ziehen!"}
        msg = ("STOP bestätigt. Band physisch prüfen." if ok else
               "STOP NICHT bestätigt (keine Verbindung oder Gerät antwortet nicht) - "
               "Band physisch prüfen, Not-Stopp-Schlüssel ziehen!")
        if e is not None and e.state == EngineState.paused:
            msg += " Training pausiert: Fortsetzen oder „Training beenden“ auf der Seite „Live“."
        return {"stop_confirmed": bool(ok), "message": msg}

    # ------------------------------------------------------------------ Schnappschüsse / WebSocket
    def _decorate(self, snap: dict) -> dict:
        snap = dict(snap)
        snap["load_id"] = self.load_id
        e = self.engine
        if e and e.user:
            settings = getattr(e.user, "photos", None)
            snap["photo_settings"] = dataclasses.asdict(settings) if settings is not None else {"enabled": False}
            snap["photo_route_id"] = (e.course3d_choice or {}).get("route_id")
        is_bike = e is not None and getattr(e, "sport", "run") == "bike"
        snap["sport"] = "bike" if is_bike else "run"
        snap["connected"] = bool(self.trainer_service.status()["connected"]) if is_bike else self.tm.connected
        # Band für das geladene Training verbunden und vorbereitet (Schritt „Gerät“ erfüllt; START ohne weiteres Verbinden)
        snap["band_ready"] = (bool(snap["connected"] and e.band_prepared) if is_bike else
                              bool(e is not None and self.tm.connected and e.band_prepared and not self.tm.fault))
        snap["band_connect"] = self.band_connect_mode()
        snap["service_observe"] = dict(self.service_observe) if self.service_observe else None
        if self.service_alarms:
            snap["alarms"] = [self._presented_service_alarm(a) for a in self.service_alarms] + list(snap.get("alarms") or [])
        pause = self.pause_info() if e is not None else None
        if pause is not None:
            snap["pause"] = pause
            alarm = self._pause_alarm(pause, is_bike)
            if alarm is not None:
                snap["alarms"] = list(snap.get("alarms") or []) + [alarm]
        snap["limits"] = limits_dict(self.guard.limits)
        if snap.get("hr") is None:
            snap["hr"] = self.hr_info()
        u, rid = snap.get("user"), snap.get("run_id")
        if u and rid and snap.get("state") in ("finished", "aborted"):
            info = self.garmin.upload_info(u["id"], rid)
            if info is not None:
                snap["upload"] = info
        return snap

    def snapshot(self) -> dict:
        if self.engine is not None:
            return self._decorate(self.engine.snapshot())
        return self._decorate({"state": "idle", "state_text": "Leerlauf", "telemetry": self.tm.telemetry.to_dict()})

    def add_client(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=CLIENT_QUEUE_MAX)
        self._clients.add(q)
        return q

    def remove_client(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)

    def broadcast(self, msg: dict) -> None:
        """An alle Clients; volle Queues verlieren die ältesten Nachrichten (nie blockieren)."""
        for q in list(self._clients):
            put_drop_oldest(q, msg)

    def _on_tm_event(self, ev: TreadmillEvent) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.broadcast({"type": "event", "data": {"kind": ev.kind, "message": ev.message, "t": now}})
        self.broadcast({"type": "snapshot", "data": self.snapshot()})
        if (ev.kind == "connection_lost" and not self.config.treadmill.connect_on_start
                and not self.engine_busy() and not self.tm.stop_pending):
            # Ohne aktives Training verbindet nichts automatisch: die Wiederverbindungsschleife wird beendet.
            asyncio.get_running_loop().create_task(self.drop_band())


def put_drop_oldest(q: asyncio.Queue, msg) -> None:
    while True:
        try:
            q.put_nowait(msg)
            return
        except asyncio.QueueFull:
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass


def limits_dict(lim: EffectiveLimits) -> dict:
    return {"max_speed_kmh": lim.max_speed_kmh, "min_speed_kmh": lim.min_speed_kmh,
            "max_incline_pct": lim.max_incline_pct, "min_incline_pct": lim.min_incline_pct,
            "speed_limit_source": lim.speed_limit_source}
