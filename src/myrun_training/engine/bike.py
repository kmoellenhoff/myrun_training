# SPDX-License-Identifier: EUPL-1.2
"""Radtraining mit ausdrücklich verbundener FTMS-Rolle; keine Laufbandbefehle."""
from __future__ import annotations

import asyncio
import math
import logging
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from ..ble.treadmill import PrepareReport, Telemetry
from ..courses.terrain_incline import raw_slope_pct
from .cycling_physics import gear_factor, slew, step_speed
from .recorder import Recorder
from .runner import TrainingEngine, EngineError, EngineState as S, ACTIVE, ENDED


class _Display:
    """Reine Anzeige-Schnittstelle für gemeinsam genutzte Routen- und Snapshotlogik."""
    def __init__(self, trainer):
        self.trainer = trainer
        self.telemetry = Telemetry()
        self.fault = False
        self.status_is_stale = False
    @property
    def connected(self):
        return self.trainer.connected
    def add_listener(self, listener):
        pass
    def remove_listener(self, listener):
        pass


class _DisplayLimits:
    def __init__(self):
        self.limits = SimpleNamespace(min_speed_kmh=0.1, max_speed_kmh=100.0,
                                      min_incline_pct=-100.0, max_incline_pct=100.0,
                                      speed_limit_source='bike')
    def set_user_limits(self, *args):
        pass


class _TrainerProxy:
    def __init__(self, service):
        self.service = service
    @property
    def connected(self):
        return self.service.trainer is not None and self.service.trainer.connected
    async def connect(self):
        await self.service.connect()
    async def disconnect(self):
        await self.service.disconnect()
    def set_control_enabled(self, enabled):
        if self.service.trainer is not None:
            self.service.trainer.set_control_enabled(enabled)
    def __getattr__(self, name):
        if self.service.trainer is None and name in ('telemetry', 'power_sample', 'csc_sample', 'power_range', 'inclination_range'):
            return None
        return getattr(self.service.trainer, name)


class BikeTrainingEngine(TrainingEngine):
    sport = 'bike'

    def __init__(self, trainer, trainer_config, *, clock=time.monotonic, time_scale=1.0,
                 tick_s=0.5, history=None, software_version='', hr_source=None,
                 hr_status=None, on_saved=None):
        self.trainer, self.trainer_config = _TrainerProxy(trainer), trainer_config
        super().__init__(_Display(self.trainer), _DisplayLimits(), clock=clock, time_scale=time_scale,
                         tick_s=tick_s, history=history, software_version=software_version,
                         hr_source=hr_source, hr_status=hr_status, on_saved=on_saved)
        self.mode, self.gear, self.target_power_w = 'erg', 12, 0.0
        self._bike_epoch = 0
        self._last_control_t = None
        self._sent_power = self._sent_grade = None
        self._speed_mps = 0.0
        self._switching_passive = False
        self.erg_offset_steps = 0          # Intensität im Workout-ERG: Schritte zu 5 %, -10…+10
        self._applied_mode = None          # zuletzt angewandter wirksamer Modus (für sanfte Übergänge)

    def load(self, workout, user):
        super().load(workout, user)
        self.recorder = Recorder(sport='bike')
        # Standardmodus nach Trainingsart: Workout mit Wattzielen = ERG, freies Fahren = Steigung (Widerstand folgt der Strecke).
        self.mode = 'erg' if self._workout_has_power() else 'sim'
        self.gear, self.target_power_w = 12, 0.0
        self._bike_epoch += 1
        self._last_control_t = self._sent_power = self._sent_grade = None
        self._speed_mps = 0.0
        self.erg_offset_steps = 0
        self._applied_mode = None

    def _free_section(self):
        """Rad-Workout mit Wattzielen, aber der aktuelle Schritt hat keins (z. B. ZWO-FreeRide)."""
        if self.mode != 'erg' or self._course_walk or not self._workout_has_power():
            return False
        try:
            return getattr(self._step(), 'power_w_start', None) is None
        except Exception:
            return False

    def _effective_mode(self):
        return 'sim' if self.mode == 'sim' or self._free_section() else 'erg'

    def _erg_factor(self):
        return 1 + 0.05 * self.erg_offset_steps

    def _workout_erg(self):
        """Wirksames ERG mit Workout-Wattzielen: Schalten verstellt die Intensität statt des Gangs."""
        return self._workout_has_power() and self._effective_mode() == 'erg'

    def _planned_power(self):
        """Sollleistung des Schritts ohne Intensitätsfaktor (None ohne Wattziel)."""
        step = self._step()
        a, b = getattr(step, 'power_w_start', None), getattr(step, 'power_w_end', None)
        if a is None:
            return None
        return a + ((b if b is not None else a) - a) * self._progress(step)

    def _workout_has_power(self):
        return bool(self.steps) and any(getattr(s, 'power_w_start', None) is not None for s in self.steps)

    async def prepare(self, *, defer_band=False):
        if self.workout is None or self.state not in (S.idle, S.ready):
            raise EngineError('Zuerst ein Radtraining laden')
        epoch = self._bike_epoch
        if not defer_band and not self.trainer.connected:
            await self.trainer.connect()
        if epoch != self._bike_epoch:
            if self.trainer.connected:
                await self.trainer.disconnect()
            return PrepareReport(ready=False)
        self.band_prepared = self.trainer.connected
        self._set_state(S.ready)
        return PrepareReport(ready=True)

    async def prepare_band(self):
        return await self.prepare()

    async def start(self):
        if self.state != S.ready:
            raise EngineError('Start nur im Zustand bereit möglich')
        epoch = self._bike_epoch
        self._set_state(S.starting)
        self._t0, self._started_wall = self._clock(), datetime.now(timezone.utc)
        try:
            if not self.trainer.connected:
                await self.trainer.connect()
            if epoch != self._bike_epoch or self.state != S.starting:
                if self.trainer.connected:
                    await self.trainer.disconnect()
                return
            self.band_prepared = True
            if self._erg:
                self.trainer.set_control_enabled(True)
                await self.trainer.start()
            if epoch != self._bike_epoch or self.state != S.starting:
                return
            self._last_acct = self._clock()
            self._set_state(S.running)
            self._begin_step(0)
            self._event('Radtraining gestartet')
            self._loop_task = asyncio.create_task(self._run_loop())
        except Exception:
            if self.state == S.starting:
                self.trainer.set_control_enabled(False)
                self._set_state(S.connection_lost)
                raise
            return

    async def _run_loop(self):
        try:
            while self.state not in ENDED:
                await asyncio.sleep(self._real(self.tick_s))
                await self._tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.trainer.set_control_enabled(False)
            self._alarm('trainer_error', f'Rolle: {exc}', 'warning')
            if self.state not in ENDED:
                self._set_state(S.connection_lost)

    def _measurements(self):
        if not self.trainer.connected:
            return None, None
        values = self.trainer.measurements()
        return values['power_w'], values['cadence_rpm']

    def _live_power_w(self) -> float | None:
        return self._measurements()[0]

    def _account(self):
        now = self._clock()
        if self.state == S.running and self._last_acct is not None:
            dt = max(0.0, (now - self._last_acct) * self.time_scale)
            p, _ = self._measurements()
            grade = max(-30.0, min(30.0, self._terrain_raw or 0.0))
            mass = min(400.0, max(20.0, (getattr(self.user, 'weight_kg', None) or 75.0) + self.trainer_config.bike_weight_kg))
            self._speed_mps = step_speed(self._speed_mps, min(2500.0, max(0.0, p or 0.0)), min(3600.0, dt), mass, grade)
            self.tm.telemetry.speed_meas_kmh = self._speed_mps * 3.6
        super()._account()

    def _terrain_refresh(self):
        if self._route is not None:
            self._terrain_raw = raw_slope_pct(self._route, self._distance)
            self._terrain_base = self._terrain_raw

    async def _tick(self):
        if (not self.trainer.connected and not self._switching_passive and self.state in (S.running, S.paused)
                and not (self.state == S.paused and self.link_released)):     # gewolltes Trennen in der Pause: kein Verlust
            self._account()
            self.trainer.set_control_enabled(False)
            self._bike_epoch += 1
            self._set_state(S.connection_lost)
            return
        self._account()
        self._sample()
        self._push_snapshot()
        if self.state != S.running:
            return
        self._terrain_refresh()
        if not self._course_walk and self._step_done(self._step()):
            if self._step_idx + 1 == len(self.steps):
                await self._end('finished', 'Workout abgeschlossen')
                return
            self._advance('fertig')
        try:
            await self._apply_targets()
        except Exception:
            if self._erg:
                raise
            # ERG aus entwertet einen eventuell laufenden Steuerauftrag.

    def _bounds(self):
        cfg = self.trainer_config
        cap = None   # keine Nutzer-/Konfig-Grenze; nur der gemeldete Gerätebereich begrenzt
        lo, hi = cfg.min_grade_pct, cfg.max_grade_pct
        limit = getattr(self.user, 'max_incline_pct', None)
        if limit is not None:
            lo, hi = max(lo, -limit), min(hi, limit)
        if self.trainer.power_range is not None:
            cap = self.trainer.power_range.maximum
        if self.trainer.inclination_range is not None:
            lo = max(lo, self.trainer.inclination_range.minimum)
            hi = min(hi, self.trainer.inclination_range.maximum)
        return cap, lo, hi

    async def _apply_targets(self):
        async with self._cmd_lock:
            await self._apply_bike_targets()

    async def _apply_bike_targets(self):
        if not self._erg or self.state != S.running or not self.trainer.connected:
            return
        cap, lo, hi = self._bounds()
        now = self._clock()
        dt = self.tick_s if self._last_control_t is None else max(0, (now - self._last_control_t) * self.time_scale)
        self._last_control_t = now
        eff = self._effective_mode()
        prev, self._applied_mode = self._applied_mode, eff
        changed = prev is not None and prev != eff
        if eff == 'erg':
            planned = self._planned_power()
            target = self.target_power_w if planned is None else planned * self._erg_factor()
            minimum = max(0, self.trainer.power_range.minimum) if self.trainer.power_range else 0
            target = max(minimum, target) if cap is None else min(cap, max(minimum, target))
            force = False
            if changed and prev == 'sim':
                # Übergang Steigung -> ERG: Leistungsrampe startet bei der gemessenen Leistung.
                measured = self._measurements()[0]
                if measured is not None and math.isfinite(measured) and measured >= 0:
                    start = max(minimum, round(measured))
                    self._sent_power = int(start if cap is None else min(cap, start))
                force = True
            current = self._sent_power if self._sent_power is not None else minimum
            value = max(minimum, round(slew(current, target, dt, 10.0)))
            value = int(value if cap is None else min(cap, value))
            if force or value != self._sent_power:
                await self.trainer.set_target_power(value, max_power_w=cap)
                self._sent_power = value
        else:
            if changed and prev == 'erg':
                self._sent_grade = None   # Übergang ERG -> Steigung: Rampe startet bei 0 %
            # FTMS überträgt Hundertstel-Prozent. Grenzen nach innen runden,
            # damit Rundung nie einen Wert außerhalb des erlaubten Bereichs sendet.
            lo_units = math.ceil(lo * 100 - 1e-9)
            hi_units = math.floor(hi * 100 + 1e-9)
            if lo_units > hi_units:
                raise EngineError('Kein darstellbarer Steigungswert innerhalb der Rollengrenzen')
            lo, hi = lo_units / 100, hi_units / 100
            target = min(hi, max(lo, (self._terrain_raw or 0.0) * gear_factor(self.gear)))
            current = self._sent_grade if self._sent_grade is not None else min(hi, max(lo, 0.0))
            units = round(slew(current, target, dt, 0.5) * 100)
            value = min(hi_units, max(lo_units, units)) / 100
            if value != self._sent_grade:
                await self.trainer.set_simulation(value, min_grade_pct=lo, max_grade_pct=hi)
                self._sent_grade = value

    def erg_preview(self):
        if self.user is None:
            return None
        cap, lo, hi = self._bounds()
        power = self.target_power_w
        if self.steps and not self._course_walk:
            planned = self._planned_power()
            if planned is not None:
                power = planned * self._erg_factor()
        return {'mode': self._effective_mode(), 'target_power_w': power if cap is None else min(cap, power),
                'grade_pct': min(hi, max(lo, (self._terrain_raw or 0.0) * gear_factor(self.gear)))}

    async def set_erg(self, enabled, *, confirm=False):
        if not isinstance(enabled, bool):
            raise EngineError('ERG muss an oder aus sein')
        if enabled and not self._erg and not confirm:
            raise EngineError('ERG einschalten braucht eine Bestätigung')
        if enabled == self._erg:
            return
        if not enabled:
            self._bike_epoch += 1
            self._erg = False
            self._applied_mode = None
            self.trainer.set_control_enabled(False)
            # FTMS has no allowed release operation. Explicitly drop the control
            # session, then reconnect passively for measurements only.
            if self.trainer.connected and self.state not in (S.starting, S.resuming):
                self._switching_passive = True
                epoch = self._bike_epoch
                try:
                    await self.trainer.disconnect()
                    await self.trainer.connect()
                    if epoch != self._bike_epoch:
                        await self.trainer.disconnect()
                except Exception:
                    if self.state in (S.running, S.paused):
                        self._set_state(S.connection_lost)
                    raise
                finally:
                    self._switching_passive = False
        elif self.trainer.connected:
            self.trainer.set_control_enabled(True)
            self._last_control_t = self._clock()
        self._erg = enabled
        self._push_snapshot()

    async def set_bike_mode(self, mode):
        if mode not in ('erg', 'sim'):
            raise EngineError('Modus muss erg oder sim sein')
        if mode == 'erg' and self.mode != 'erg' and not self._workout_has_power() and self.target_power_w <= 0:
            # Freies Fahren: Startziel = aktuell gemessene Leistung (auf 5 W gerundet), ohne Messwert 100 W.
            measured = self._measurements()[0]
            start = 5 * round(measured / 5) if measured is not None and math.isfinite(measured) and measured > 0 else 100
            cap = self._bounds()[0]
            self.target_power_w = float(start if cap is None else min(start, cap))
        self.mode = mode
        self._last_control_t = self._clock()
        self._push_snapshot()

    async def set_target_power(self, watts):
        if self.steps and any(s.power_w_start is not None for s in self.steps):
            raise EngineError('Zielleistung wird durch das Workout vorgegeben')
        try:
            watts = float(watts)
        except (ValueError, TypeError):
            raise EngineError('Ungültige Zielleistung') from None
        if not math.isfinite(watts) or watts < 0:
            raise EngineError('Ungültige Zielleistung')
        cap = self._bounds()[0]
        self.target_power_w = watts if cap is None else min(watts, cap)
        self._push_snapshot()
        return self.target_power_w

    async def shift_gear(self, delta):
        if isinstance(delta, bool) or delta not in (-1, 1):
            raise EngineError('Gangänderung muss -1 oder 1 sein')
        if self._effective_mode() == 'erg':
            if self._workout_has_power():
                self.erg_offset_steps = max(-10, min(10, self.erg_offset_steps + delta))
            else:
                # Freies Fahren in ERG: Zielleistung um 5 % (auf 5 W gerundet, mindestens 5 W).
                t = self.target_power_w
                new = 5 * round(t * (1.05 if delta > 0 else 0.95) / 5)
                new = max(new, t + 5) if delta > 0 else min(new, t - 5)
                await self.set_target_power(max(0.0, new))
            self._push_snapshot()
            return self.gear
        self.gear = max(1, min(24, self.gear + delta))
        self._push_snapshot()
        return self.gear

    async def pause(self):
        if self.state != S.running:
            raise EngineError('Pause nur während des Trainings möglich')
        self._account()
        self._set_state(S.paused)
        async with self._cmd_lock:
            if self._erg:
                if not self.trainer.connected:
                    self._set_state(S.connection_lost)
                    return False
                try:
                    await self.trainer.pause()
                except Exception:
                    self.trainer.set_control_enabled(False)
                    self._set_state(S.connection_lost)
                    return False
        return True

    async def resume(self):
        if self.state not in (S.paused, S.connection_lost):
            raise EngineError('Fortsetzen nur nach Pause oder Verbindungsverlust möglich')
        epoch = self._bike_epoch
        self._set_state(S.resuming)
        try:
            if not self.trainer.connected:
                await self.trainer.connect()
            if epoch != self._bike_epoch or self.state != S.resuming:
                if self.trainer.connected:
                    await self.trainer.disconnect()
                return
            if self._erg:
                self.trainer.set_control_enabled(True)
                await self.trainer.start()
            if epoch == self._bike_epoch and self.state == S.resuming:
                self._last_control_t = self._sent_power = self._sent_grade = None
                self._applied_mode = None
                self._last_acct = self._clock()
                self._set_state(S.running)
                if self._loop_task is None or self._loop_task.done():
                    self._loop_task = asyncio.create_task(self._run_loop())
        except Exception:
            if self.state == S.resuming:
                self.trainer.set_control_enabled(False)
                self._set_state(S.connection_lost)
                raise

    async def stop(self):
        self._bike_epoch += 1
        if self.state == S.running:
            return await self.pause()
        if self.state in (S.starting, S.resuming):
            self.trainer.set_control_enabled(False)
            self._set_state(S.connection_lost)
            if self.trainer.connected:
                await self.trainer.disconnect()
            return False
        if self.state == S.connection_lost:
            return False
        return True

    async def finish(self, *, auto=False):
        if self.state not in (S.paused, S.connection_lost):
            raise EngineError('Zuerst pausieren')
        return await self._end('finished' if self._course_walk else 'aborted',
                               self.AUTO_FINISH_REASON if auto else 'vom Nutzer beendet')

    async def _do_end(self, outcome, reason):
        self._bike_epoch += 1
        self._account()
        previous = self.state
        self._outcome, self._reason = outcome, reason
        self._set_state(S.finishing)
        ok = not self._erg or previous == S.paused
        try:
            if self.recorder.open_lap is not None:
                self._close_lap('fertig' if outcome == 'finished' else 'abgebrochen')
            if self._erg and previous != S.paused:
                if self.trainer.connected:
                    async with self._cmd_lock:
                        try:
                            await self.trainer.pause()
                            ok = True
                        except Exception:
                            ok = False
                else:
                    ok = False
            self.trainer.set_control_enabled(False)
            self._ended_wall = datetime.now(timezone.utc)
            self._stop_confirmed = ok
            self._final_sample()
            await self._save_history()
        except Exception:
            logging.getLogger(__name__).exception('Radtraining konnte nicht vollständig gespeichert werden')
        finally:
            self.trainer.set_control_enabled(False)
            self._stop_confirmed = ok
            self._set_state(S.finished if outcome == 'finished' else S.aborted)
        return ok

    def _sample_values(self):
        p, c = self._measurements()
        return dict(elapsed_s=round(self._elapsed, 1), state=self.state.value,
                    step_index=self._step_idx + 1, speed_meas_kmh=self.tm.telemetry.speed_meas_kmh,
                    incline_meas_pct=self._terrain_raw, distance_m=round(self._distance, 1),
                    hr_bpm=self._hr_bpm(), connected=self.trainer.connected,
                    course_progress_m=self._course_progress_m(), course_edge_id=self._course_edge_id(),
                    power_w=p, cadence_rpm=c)

    def _sample(self):
        if self._t0 is not None:
            self.recorder.maybe_sample(self._engine_t(), **self._sample_values())

    def _final_sample(self):
        self.recorder.add_sample(**self._sample_values())

    def build_summary(self):
        out = super().build_summary()
        out['sport'] = 'bike'
        running_samples = [row for row in self.recorder.samples if row.get('state') == 'running']

        def values(field):
            recorded = (row.get(field) for row in running_samples)
            return [value for value in recorded if isinstance(value, (int, float))
                    and not isinstance(value, bool) and math.isfinite(value) and value >= 0]

        power, cadence = values('power_w'), values('cadence_rpm')
        out['totals'].update(
            avg_power_w=sum(power) / len(power) if power else None,
            max_power_w=max(power) if power else None,
            avg_cadence_rpm=sum(cadence) / len(cadence) if cadence else None,
        )
        out['erg_offset_pct_final'] = self.erg_offset_steps * 5
        return out

    def _can_finish(self):
        return self.state in (S.paused, S.connection_lost)

    def snapshot(self):
        out = super().snapshot()
        p, c = self._measurements()
        out['sport'] = 'bike'
        out['telemetry'].update(power_w=p, cadence_rpm=c, speed_kmh=self.tm.telemetry.speed_meas_kmh or 0.0)
        target = self.target_power_w
        if self.steps and not self._course_walk:
            step = self._step()
            a, b = step.power_w_start, step.power_w_end
            if a is not None:
                target = (a + ((b if b is not None else a) - a) * self._progress(step)) * self._erg_factor()
        max_power_w = self._bounds()[0]   # nur Gerätebereich, sonst None
        target = min(max_power_w, target) if max_power_w is not None else target
        eff = self._effective_mode()
        out['bike'] = dict(mode=self.mode, effective_mode=eff, free_section=self._free_section(),
                           erg_offset_pct=self.erg_offset_steps * 5,
                           target_power_w=target if eff == 'erg' else None,
                           sent_power_w=self._sent_power,
                           max_power_w=max_power_w,
                           gear=self.gear, gears=24, grade_pct=self._terrain_raw,
                           ftp_w=getattr(self.user, 'ftp_w', None), trainer_connected=self.trainer.connected)
        return out
