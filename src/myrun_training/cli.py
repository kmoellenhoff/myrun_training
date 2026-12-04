# SPDX-License-Identifier: EUPL-1.2
"""Kommandozeile: myrun-training scan | status | console | run | train | users | workouts | history | badges | fit | garmin | courses |
hr | stability | serve (auch mit --sim ohne Laufband).

Rückgabewerte:
  0    ok
  1    nicht bestätigt / abgebrochen vor dem START
  2    Argument-, Konfigurations- oder Verbindungsproblem (Gerät nicht gefunden)
  3    interner oder BLE-Fehler
  4    START nicht erlaubt (Gerät nicht in QSWaitForStart*)
  5    Hardwarefehler gemeldet oder Befehl abgelehnt
  6    STOP nicht bestätigt / Verbindung verloren und nicht wiederhergestellt - Band physisch prüfen!
  130  Abbruch durch Strg+C
Der Not-Stopp-Schlüssel ist die eigentliche Sicherung; ein Software-STOP ersetzt nie den physischen Stopp."""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import getpass
import logging
import select
import signal
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import __version__
from .ble import protocol as P
from .virtual_course import list_courses, load_course
from .ble.factory import build_hr_backend, build_treadmill
from .ble.heartrate import HrEvent
from .ble.treadmill import MyRunTreadmill, PrepareReport, Telemetry, TreadmillEvent
from .config import Config, load_config, resolve_paths, validate
from .engine import EngineError, EngineState, TrainingEngine
from .fit.garmin import GarminError, GarminService, install_log_redaction, list_devices
from .errors import (CommandNotAllowed, CommandRejected, ConfigError, InclineNotAllowed, LimitViolation,
                     MyRunError, NotConnected, StartNotAllowed)
from .history import HistoryStore
from .safety import SafetyGuard, de
from .overview import fmt_pace
from .users import (REFERENCE_KEYS, REFERENCE_NAMES, UserProfile, UserStore, format_pace, parse_pace,
                    speed_to_pace)
from .stability import StabilityTest, summary_text, write_results
from .workouts.library import WorkoutLibrary, default_examples_dir
from .workouts.model import resolve, summary

SPEED_PCT_STEP = 5.0         # Schrittweite der Tempo-Tasten im Training (Prozent, einheitlich mit dem Rad)
SPEED_STEP_KMH = 0.5        # Schrittweite der Tempo-Tasten (manuell und im Training), einheitlich mit der Weboberfläche

RC_OK, RC_DECLINED, RC_ARGS, RC_INTERNAL, RC_START, RC_FAULT, RC_STOP, RC_INT = 0, 1, 2, 3, 4, 5, 6, 130

UPLOAD_TEXT = {"pending": "läuft", "ok": "hochgeladen", "duplicate": "bereits vorhanden", "failed": "fehlgeschlagen",
               "skipped": "übersprungen"}

SAFETY_BANNER = """\
==================== SICHERHEITSHINWEIS ====================
 * Der Not-Stopp-Schlüssel ist die eigentliche Sicherung - in Reichweite halten.
 * Ein Software-STOP ersetzt nie den physischen Stopp.
 * Niemand steht ungesichert auf dem Band; Nutzer ist bereit (Schlüssel am Körper).
 * Steigungsänderungen nur bei laufendem Band.
=============================================================="""

STATE_TEXT = {
    "QSWaitForStart": "bereit (wartet auf START)", "QSWaitForStartRC": "bereit (wartet auf START)",
    "QSRunning": "läuft", "QSRunningRC": "läuft", "QSStopping": "stoppt", "QSStoppingRC": "stoppt",
    "QSHardwareFault": "HARDWAREFEHLER",
}


def out(msg: str = "") -> None:
    print(msg, flush=True)


def state_text(state: str | None) -> str:
    if state is None:
        return "unbekannt"
    return f"{STATE_TEXT.get(state, state)} [{state}]"


def fmt(v, digits: int = 1, unit: str = "") -> str:
    return "-" if v is None else de(v, digits) + (f" {unit}" if unit else "")


def format_telemetry(t: Telemetry) -> str:
    return (f"{'verbunden' if t.connected else 'GETRENNT'} | {state_text(t.state)} | "
            f"Soll {fmt(t.speed_set_kmh, 1, 'km/h')} | Ist {fmt(t.speed_meas_kmh, 1, 'km/h')} | "
            f"Steigung Soll {fmt(t.incline_set_pct, 1, '%')} Ist {fmt(t.incline_meas_pct, 1, '%')} | "
            f"Distanz {fmt(t.distance_m, 0, 'm')} | Gerätezeit {t.device_seconds if t.device_seconds is not None else '-'} s"
            + (" | FEHLER" if t.fault else ""))


def limits_text(guard: SafetyGuard) -> str:
    lim = guard.limits
    s = (f"Aktive Grenzen: Tempo {de(lim.min_speed_kmh)} bis {de(lim.max_speed_kmh)} km/h "
         f"(Grenze: {lim.speed_limit_source}), Steigung {de(lim.min_incline_pct)} bis {de(lim.max_incline_pct)} %")
    return s


# --------------------------------------------------------------------------- Sitzung
class StdinReader:
    """Liest Zeilen in einem Daemon-Thread (select-Polling, damit der Thread sauber endet)."""

    def __init__(self) -> None:
        self.q: asyncio.Queue = asyncio.Queue()
        self._stop = False

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        threading.Thread(target=self._run, args=(loop,), daemon=True).start()

    def _run(self, loop) -> None:
        while not self._stop:
            try:
                ready, _, _ = select.select([sys.stdin], [], [], 0.2)
            except (OSError, ValueError):
                ready = [None]
            if self._stop:
                return
            if ready:
                try:
                    line = sys.stdin.readline()
                except (OSError, ValueError):
                    line = ""
                try:
                    loop.call_soon_threadsafe(self.q.put_nowait, line if line else None)
                except RuntimeError:
                    return
                if not line:
                    return

    def stop(self) -> None:
        self._stop = True


class Session:
    """Verbindung zum Laufband (echt oder Simulator) mit Ereignisausgabe und sicherem Abschluss."""

    def __init__(self, args: argparse.Namespace, cfg: Config):
        self.args, self.cfg = args, cfg
        self.guard = SafetyGuard(cfg.limits)
        self.tm, self.sim, _ = build_treadmill(
            cfg, self.guard, sim=args.sim, time_scale=args.time_scale, byte_delay=args.byte_delay,
            address=getattr(args, "address", None))
        self.events: list[TreadmillEvent] = []
        self.interrupted = asyncio.Event()
        self.sigint_count = 0
        self.tm.add_listener(self._on_event)

    def _on_event(self, ev: TreadmillEvent) -> None:
        self.events.append(ev)
        if ev.kind == "limited":        # wird vom Befehl selbst ausgegeben
            return
        alarm = ev.kind in ("reconnect_failed", "status_stale", "fault", "connection_lost", "stop_failed")
        out(f"\n{'!!! ALARM' if alarm else '***'} {ev.kind.upper()}: {ev.message}")

    def has_event(self, *kinds: str) -> bool:
        return any(e.kind in kinds for e in self.events)

    def install_sigint(self) -> None:
        try:
            asyncio.get_running_loop().add_signal_handler(signal.SIGINT, self._on_sigint)
        except (NotImplementedError, RuntimeError):
            pass

    def _on_sigint(self) -> None:
        self.sigint_count += 1
        self.interrupted.set()

    async def open(self) -> PrepareReport:
        out(f"Verbinde mit dem {'simulierten ' if self.sim else ''}Laufband ...")
        await self.tm.connect()
        rep = await self.tm.prepare()
        return rep

    async def shutdown(self) -> bool:
        """Band stoppen (falls es laufen könnte), trennen. True, wenn kein offener STOP-Zweifel bleibt."""
        ok = True
        try:
            if self.tm.connected and self.tm.believed_running():
                out("Sende STOP ...")
                ok = await self.tm.stop()
                out("STOP bestätigt." if ok else "STOP NICHT bestätigt - Not-Stopp-Schlüssel ziehen!")
            elif not self.tm.connected and self.tm.telemetry.state and self.tm.believed_running():
                ok = await self._wait_reconnect_and_stop()      # (nie verbunden gewesen: nichts zu stoppen)
        except Exception as e:      # noqa: BLE001
            out(f"STOP fehlgeschlagen: {e}")
            ok = False
        try:
            await self.tm.disconnect()
        finally:
            if self.sim is not None:
                await self.sim.close()
        out("Band physisch prüfen (steht es?). Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.")
        return ok

    async def _wait_reconnect_and_stop(self) -> bool:
        """Ohne Verbindung und mit womöglich laufendem Band nicht aufgeben: Die Wiederverbindungsversuche der
        Laufband-Schicht laufen weiter; nach der Wiederverbindung wird gestoppt. Nur ein (weiteres) Strg+C beendet
        vorher - dann bleibt der Not-Stopp-Schlüssel."""
        needed = 2 if self.interrupted.is_set() else 1
        out("!!! Keine Verbindung - warte auf Wiederverbindung, um STOP zu senden. "
            "Strg+C erneut = trotzdem beenden (dann Not-Stopp-Schlüssel ziehen!)")
        while not self.tm.connected:
            if self.sigint_count >= needed:
                out("Beendet ohne Verbindung - STOP NICHT gesendet! Not-Stopp-Schlüssel ziehen, Band physisch prüfen!")
                return False
            await asyncio.sleep(0.1)
        out("Verbindung wieder da.")
        await asyncio.sleep(0.2)            # die Laufband-Schicht stoppt ein laufendes Band selbst
        if self.tm.believed_running():
            out("Sende STOP ...")
            ok = await self.tm.stop()
            out("STOP bestätigt." if ok else "STOP NICHT bestätigt - Not-Stopp-Schlüssel ziehen!")
            return ok
        out("Band steht (nach Wiederverbindung gestoppt).")
        return True

    async def sleep_or_interrupt(self, seconds: float) -> bool:
        """True, wenn Strg+C kam."""
        try:
            await asyncio.wait_for(self.interrupted.wait(), seconds)
            return True
        except asyncio.TimeoutError:
            return False


def print_report(rep: PrepareReport, tm: MyRunTreadmill) -> None:
    out(f"Firmware:       {rep.firmware or 'unbekannt'}")
    if rep.errorlog:
        out("Fehlerspeicher (neueste zuerst):")
        for code, date in rep.errorlog:
            out(f"  {code}  {date}")
    else:
        out("Fehlerspeicher: leer")
    out(f"Zustand:        {state_text(rep.state)}")
    st = tm.last_status
    if st is not None:
        out(f"Tempo Soll/Ist: {fmt(st.speed_set, 1, 'km/h')} / {fmt(st.meas_speed, 1, 'km/h')}   "
            f"Steigung: {fmt(st.gradient, 1, '%')}   Distanz: {fmt(st.distance_m, 0, 'm')}")
    for m in rep.messages:
        out(f"Hinweis: {m}")


# --------------------------------------------------------------------------- Unterbefehle
async def cmd_scan(args, cfg: Config) -> int:
    if args.sim:
        out("Simuliertes Gerät:\n  MyRun SIM   SIM-00-00-01   RSSI -40")
        return RC_OK
    try:
        from bleak import BleakScanner
    except ImportError:
        out("bleak ist nicht installiert.")
        return RC_ARGS
    out("Suche BLE-Geräte (10 s) ...")
    found = await BleakScanner.discover(timeout=10.0, return_adv=True)
    rows = sorted(found.values(), key=lambda x: -(x[1].rssi or -999))
    for dev, adv in rows:
        mark = "  <== MyRun?" if "myrun" in (dev.name or adv.local_name or "").lower() else ""
        out(f"  {(dev.name or adv.local_name or '-'):<28} {dev.address:<20} RSSI {adv.rssi}{mark}")
    out(f"{len(rows)} Geräte gefunden.")
    return RC_OK


async def cmd_status(args, cfg: Config) -> int:
    s = Session(args, cfg)
    try:
        rep = await s.open()
        print_report(rep, s.tm)
        out(limits_text(s.guard))
        return RC_FAULT if s.tm.fault else RC_OK
    finally:
        await s.tm.disconnect()
        if s.sim:
            await s.sim.close()


async def cmd_run(args, cfg: Config) -> int:
    s = Session(args, cfg)
    s.install_sigint()
    flags = {"started": False}
    try:
        rc = await _run_body(s, args, flags)
    except StartNotAllowed as e:
        out(f"START nicht erlaubt: {e}")
        rc = RC_START
    except (CommandRejected, CommandNotAllowed) as e:
        out(f"Befehl nicht ausgeführt: {e}")
        rc = RC_FAULT
    except (LimitViolation, InclineNotAllowed) as e:
        out(f"Nicht erlaubt: {e}")
        rc = RC_ARGS
    except NotConnected as e:
        out(f"Keine Verbindung: {e}")
        rc = RC_STOP if flags["started"] else RC_ARGS
    except BaseException:
        await s.shutdown()          # Ausnahme/Abbruch: immer STOP (falls Band läuft) und trennen
        raise
    ok = await s.shutdown()
    if rc == RC_OK and s.has_event("reconnect_failed"):
        rc = RC_STOP
    if flags["started"]:
        if s.tm.telemetry.distance_m is not None:
            out(f"Distanz laut Gerät: {fmt(s.tm.telemetry.distance_m, 0, 'm')}")
        if not ok:
            rc = RC_STOP
    return rc


async def _run_body(s: Session, args, flags: dict) -> int:
    # Eingaben vorab prüfen (nichts senden, bevor sie zulässig sind)
    try:
        g_speed = s.guard.check_speed(args.speed)
        g_inc = s.guard.check_incline(args.incline, True) if args.incline is not None else None
    except (LimitViolation, InclineNotAllowed) as e:
        out(f"Ungültige Eingabe: {e}")
        return RC_ARGS
    if args.duration is not None and args.duration <= 0:
        out("Ungültige Eingabe: --duration muss > 0 sein")
        return RC_ARGS
    rep = await s.open()
    print_report(rep, s.tm)
    out(limits_text(s.guard))
    for g in (g_speed, g_inc):
        if g is not None and g.clamped:
            out(f"Hinweis: {g.reason}")
    if s.tm.fault:
        out("Hardwarefehler gemeldet - kein START.")
        return RC_FAULT
    if not rep.ready:
        out("Gerät nicht startbereit - kein START.")
        return RC_START
    out(SAFETY_BANNER)
    out(f"Geplant: Tempo {de(g_speed.value, 1)} km/h"
        + (f", Steigung {de(g_inc.value)} %" if g_inc else "")
        + (f", Dauer {args.duration:g} s" if args.duration else ", bis Strg+C"))
    if not args.yes:
        ans = await asyncio.get_running_loop().run_in_executor(
            None, lambda: input('Zum Starten "ja" eingeben: '))
        if ans.strip().lower() != "ja":
            out("Nicht bestätigt - kein START.")
            return RC_DECLINED
    flags["started"] = True         # ab hier: im Zweifel STOP
    await s.tm.start()
    out("START gesendet - Band läuft mit ca. 1,2 km/h an.")
    if not await _wait_running(s, 20.0):
        out("Band läuft nicht an." if not s.interrupted.is_set() else "Strg+C - Abbruch.")
        if s.interrupted.is_set():
            return RC_INT
        return RC_FAULT if s.tm.fault else RC_STOP
    res = await s.tm.set_speed(args.speed)
    out(f"Tempo {de(res.value)} km/h gesetzt." + (f" ({res.reason})" if res.clamped else ""))
    if args.incline is not None:
        res = await s.tm.set_incline(args.incline)
        out(f"Steigung {de(res.value)} % gesetzt." + (f" ({res.reason})" if res.clamped else ""))
    elapsed = 0.0
    rc = RC_OK
    while not s.interrupted.is_set():
        out(f"[{elapsed:5.0f} s] {format_telemetry(s.tm.telemetry)}")
        if s.tm.fault:
            out("Hardwarefehler - Abbruch.")
            return RC_FAULT
        if args.duration is not None and elapsed >= args.duration:
            if s.tm.connected:
                out("Dauer erreicht.")
                break
            out("Dauer erreicht, aber keine Verbindung - warte auf Wiederverbindung "
                "(Strg+C beendet; Not-Stopp-Schlüssel bereithalten!)")
        if await s.sleep_or_interrupt(1.0):
            break
        elapsed += 1.0
    if s.interrupted.is_set():
        out("Strg+C - Abbruch.")
        rc = RC_INT
    return rc


async def _wait_running(s: Session, timeout: float) -> bool:
    """Wartet (Echtzeit), bis Zustand QSRunning* und MeasSpeed > 0,2 km/h gemeldet sind."""
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    q = s.tm.subscribe()
    try:
        while loop.time() < end and not s.interrupted.is_set():
            t = s.tm.telemetry
            if t.fault:
                return False
            if (t.state or "").startswith(P.RUNNING_STATE_PREFIX) and (t.speed_meas_kmh or 0) > P.BELT_THRESHOLD_KMH:
                return True
            try:
                await asyncio.wait_for(q.get(), 0.5)
            except asyncio.TimeoutError:
                pass
        return False
    finally:
        s.tm.unsubscribe(q)


CONSOLE_HELP = """\
Befehle:
  start          Band starten (mit Bestätigung)
  speed <km/h>   Tempo setzen (z. B. speed 2.5)
  incline <%>    Steigung setzen (nur bei laufendem Band)
  +  /  -        Tempo um 0,5 km/h erhöhen / senken
  stop           Band stoppen (Steigung zuerst auf 0)
  status         aktueller Stand (Telemetrie)
  errorlog       Fehlerspeicher lesen, neue Einträge anzeigen
  help           diese Hilfe
  quit           beenden (stoppt das Band, falls es läuft)
  Enter (leere Zeile) oder s: STOP sofort"""


def _parse_float(text: str) -> float | None:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


async def cmd_console(args, cfg: Config) -> int:
    s = Session(args, cfg)
    s.install_sigint()
    reader = StdinReader()
    reader.start(asyncio.get_running_loop())
    try:
        rc = await _console_body(s, reader)
    except NotConnected as e:
        out(f"Keine Verbindung: {e}")
        rc = RC_ARGS
    except BaseException:
        reader.stop()
        await s.shutdown()
        raise
    reader.stop()
    if not await s.shutdown() and rc == RC_OK:
        rc = RC_STOP
    return rc


async def _console_body(s: Session, reader: StdinReader) -> int:
    rc = RC_OK
    rep = await s.open()
    print_report(rep, s.tm)
    out(SAFETY_BANNER)
    out(limits_text(s.guard))
    out(CONSOLE_HELP)
    while True:
        line = await _read_line(s, reader, "myrun> ")
        if line is None:                      # EOF
            out("EOF - beende.")
            break
        if line == "\x03":                    # Strg+C
            out("Strg+C - beende.")
            rc = RC_INT
            break
        cmd = line.strip()
        try:
            if cmd in ("", "s", "stop"):
                ok = await s.tm.stop()
                out("STOP bestätigt (Band physisch prüfen)." if ok
                    else "STOP NICHT bestätigt - Not-Stopp-Schlüssel!")
                continue
            if cmd in ("quit", "exit", "q"):
                break
            await _console_command(s, reader, cmd)
        except StartNotAllowed as e:
            out(f"START nicht erlaubt: {e}")
        except (CommandRejected, CommandNotAllowed, LimitViolation, InclineNotAllowed) as e:
            out(f"Nicht ausgeführt: {e}")
        except NotConnected as e:
            out(f"Keine Verbindung: {e}")
        except (TimeoutError, MyRunError) as e:
            out(f"Fehler: {e}")
    return rc


async def _read_line(s: Session, reader: StdinReader, prompt: str) -> str | None:
    print(prompt, end="", flush=True)
    getter = asyncio.ensure_future(reader.q.get())
    intr = asyncio.ensure_future(s.interrupted.wait())
    try:
        done, _ = await asyncio.wait({getter, intr}, return_when=asyncio.FIRST_COMPLETED)
        if getter in done:
            return getter.result()
        return "\x03"
    finally:
        for t in (getter, intr):
            if not t.done():
                t.cancel()


async def _console_command(s: Session, reader: StdinReader, cmd: str) -> bool:
    parts = cmd.split()
    name = parts[0].lower()
    tm = s.tm
    if name == "help":
        out(CONSOLE_HELP)
    elif name == "status":
        out(format_telemetry(tm.telemetry))
    elif name == "errorlog":
        entries = await tm.read_errorlog()
        new = tm.new_errorlog_entries(entries)
        for code, date in entries:
            out(f"  {code}  {date}" + ("   <== NEU seit Start" if (code, date) in new else ""))
        out("Keine neuen Einträge." if not new else f"{len(new)} neue(r) Eintrag/Einträge seit dem Start!")
    elif name == "start":
        out('Niemand ungesichert auf dem Band, Not-Stopp-Schlüssel in Reichweite? Zum Starten "ja" eingeben.')
        ans = await _read_line(s, reader, "ja? ")
        if ans is None or ans.strip().lower() != "ja":
            out("Nicht bestätigt - kein START.")
        else:
            await tm.start()
            out("START gesendet - Band läuft mit ca. 1,2 km/h an.")
    elif name == "speed" and len(parts) == 2:
        v = _parse_float(parts[1])
        if v is None:
            out("Zahl erwartet, z. B. speed 2.5")
        else:
            res = await tm.set_speed(v)
            out(f"Tempo {de(res.value)} km/h gesetzt." + (f" ({res.reason})" if res.clamped else ""))
    elif name == "incline" and len(parts) == 2:
        v = _parse_float(parts[1])
        if v is None:
            out("Zahl erwartet, z. B. incline 1.5")
        else:
            res = await tm.set_incline(v)
            out(f"Steigung {de(res.value)} % gesetzt." + (f" ({res.reason})" if res.clamped else ""))
    elif name in ("+", "-") and len(parts) == 1:
        cur = tm.telemetry.speed_set_kmh
        if cur is None or cur <= 0:
            out("Aktuelles Soll-Tempo unbekannt oder 0 - zuerst start/speed.")
        else:
            res = await tm.set_speed(round(cur + (SPEED_STEP_KMH if name == "+" else -SPEED_STEP_KMH), 2))
            out(f"Tempo {de(res.value)} km/h gesetzt." + (f" ({res.reason})" if res.clamped else ""))
    else:
        out("Unbekannter Befehl. 'help' zeigt die Befehle.")
    return True


# --------------------------------------------------------------------------- Nutzer und Workouts (ohne BLE)
def fmt_duration(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _stores(cfg: Config) -> tuple[UserStore, WorkoutLibrary]:
    paths = resolve_paths(cfg)
    return UserStore(paths["data"]), WorkoutLibrary(paths["workouts"])


def _examples_dir():
    return default_examples_dir()


def _user_text(u: UserProfile) -> str:
    paces = ", ".join(f"{REFERENCE_NAMES[k]} {format_pace(u.ref_paces_s_per_km[k])}"
                      for k in REFERENCE_KEYS if k in u.ref_paces_s_per_km)
    return f"{u.id}: {u.name} | Pace min/km: {paces}"


def cmd_users(args, cfg: Config) -> int:
    store, _ = _stores(cfg)
    if args.action == "list":
        users = store.list()
        if not users:
            out("Keine Nutzer angelegt.")
        for u in users:
            out(_user_text(u))
        return RC_OK
    if args.action == "add":
        paces = {}
        for key, val in (("mile", args.pace_mile), ("5k", args.pace_5k), ("10k", args.pace_10k),
                         ("half", args.pace_half), ("marathon", args.pace_marathon)):
            if val is not None:
                paces[key] = parse_pace(val)
        if not store.exists(args.id) or args.overwrite:
            prof = UserProfile(id=args.id, name=args.name, ref_paces_s_per_km=paces,
                               max_speed_kmh=args.max_speed, max_incline_pct=args.max_incline, hr_max=args.hr_max,
                               ftp_w=getattr(args, "ftp_w", None), weight_kg=getattr(args, "weight_kg", None))
            store.save(prof)
            out(f"Nutzer „{args.id}“ gespeichert.")
            return RC_OK
        out(f"Nutzer „{args.id}“ existiert bereits (--overwrite zum Ersetzen).")
        return RC_ARGS
    if args.action == "show":
        u = store.get(args.id)
        out(_user_text(u))
        out(f"Höchsttempo: {fmt(u.max_speed_kmh, 1, 'km/h')} | Höchststeigung: {fmt(u.max_incline_pct, 1, '%')} | "
            f"Maximalpuls: {u.hr_max if u.hr_max is not None else '-'}")
        if any(value is not None for value in (u.ftp_w, u.weight_kg)):
            out(f"FTP: {fmt(u.ftp_w, 0, 'W')} | Gewicht: {fmt(u.weight_kg, 1, 'kg')}'")
        out(f"Garmin-Upload: {'ein' if u.garmin.upload_enabled else 'aus'}"
            f"{' (Gerät ' + u.garmin.device + ')' if u.garmin.device else ''}")
        vc = u.virtual_course
        out(f"Virtueller Kurs: {'ein (' + vc.course + ', Start bei ' + format(vc.start_offset_m, 'g') + ' m)' if vc.enabled else 'aus'}")
        return RC_OK
    if args.action == "delete":
        store.get(args.id)
        if not args.yes:
            try:
                answer = input(f"Nutzer „{args.id}“ wirklich löschen? [j/N] ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in ("j", "ja"):
                out("Nicht gelöscht.")
                return RC_DECLINED
        store.delete(args.id)
        out(f"Nutzer „{args.id}“ gelöscht.")
        return RC_OK
    return RC_ARGS


def cmd_courses(args, cfg: Config) -> int:
    if args.action == "list":
        for c in list_courses():
            out(f"{c.id}: {c.name}, {c.length_m / 1000:.2f} km, {len(c.points)} Punkte - {c.notice}")
        return RC_OK
    if args.action == "export":
        course = load_course(args.id)
        gpx = course.to_gpx()
        if args.output:
            Path(args.output).write_text(gpx, encoding="utf-8")
            out(f"GPX geschrieben: {args.output}")
        else:
            sys.stdout.write(gpx)
        return RC_OK
    return RC_ARGS


def _print_warnings(warns: list[str]) -> None:
    for w in warns:
        out(f"Hinweis: {w}")


def cmd_workouts(args, cfg: Config) -> int:
    store, lib = _stores(cfg)
    if args.action == "list":
        lib.ensure_examples(_examples_dir())
        user = store.get(args.user) if args.user else None
        rows = lib.list(user)
        if not rows:
            out("Keine Workouts in der Bibliothek.")
        for r in rows:
            if "error" in r:
                out(f"{r['id']}: FEHLERHAFT - {r['error']}")
                continue
            line = f"{r['id']}: {r['name']}"
            if r["est_duration_s"] is not None:
                line += f" | ca. {fmt_duration(r['est_duration_s'])} min"
                if r["est_distance_m"] is not None:
                    line += f", {de(r['est_distance_m'] / 1000, 2)} km"
            else:
                line += f" | {r['segments']} Segmente"
            if r["tags"]:
                line += " | " + ", ".join(r["tags"])
            out(line)
        return RC_OK
    if args.action == "show":
        w = lib.get(args.id)
        user = store.get(args.user)
        steps = resolve(w, user)
        if w.sport == "bike":
            out(f"{w.name} ({w.id}) - Nutzer {user.name}, FTP {fmt(user.ftp_w, 0, 'W')}")
            for step in steps:
                duration = fmt_duration(step.duration_s) if step.duration_s is not None else "-"
                power = fmt(step.power_w_start, 0, "W")
                if step.power_w_end is not None and step.power_w_end != step.power_w_start:
                    power += f" bis {fmt(step.power_w_end, 0, 'W')}"
                out(f"{step.index:>3}  {step.label}  {duration} min  {power}")
            return RC_OK
        out(f"{w.name} ({w.id}) - Nutzer {user.name}, Referenz 10-km-Pace {format_pace(user.ref_paces_s_per_km['10k'])}")
        out(f"{'Nr':>3}  {'Label':<14} {'Dauer/Distanz':>14}  {'Tempo km/h':>12}  {'Pace min/km':>12}  {'Steigung %':>11}")
        for s in steps:
            dd = fmt_duration(s.duration_s) if s.duration_s is not None else f"{de(s.distance_m / 1000, 2)} km"
            if s.speed_start_kmh is None:
                sp, pc = "halten", "-"
            elif abs(s.speed_start_kmh - s.speed_end_kmh) < 1e-9:
                sp, pc = de(s.speed_start_kmh), format_pace(speed_to_pace(s.speed_start_kmh))
            else:
                sp = f"{de(s.speed_start_kmh)}-{de(s.speed_end_kmh)}"
                pc = f"{format_pace(speed_to_pace(s.speed_start_kmh))}-{format_pace(speed_to_pace(s.speed_end_kmh))}"
            inc = (de(s.incline_start_pct) if s.incline_start_pct == s.incline_end_pct
                   else f"{de(s.incline_start_pct)}-{de(s.incline_end_pct)}")
            out(f"{s.index:>3}  {s.label[:14]:<14} {dd:>14}  {sp:>12}  {pc:>12}  {inc:>11}")
            for n in s.notes:
                out(f"     Hinweis: {n}")
        sm = summary(steps)
        out(f"Gesamt (geschätzt): {fmt_duration(sm['total_est_duration_s'])} min, "
            f"{de(sm['total_est_distance_m'] / 1000, 2)} km, höchstes Tempo {fmt(sm['max_speed_kmh'], 1, 'km/h')}, "
            f"höchste Steigung {fmt(sm['max_incline_pct'], 1, '%')}")
        return RC_OK
    if args.action == "import":
        w, warns = lib.import_file(args.file, overwrite=args.overwrite, allow_non_run=args.allow_non_run)
        out(f"Workout „{w.id}“ ({w.name}) importiert.")
        _print_warnings(warns)
        return RC_OK
    if args.action == "export":
        user = store.get(args.user) if args.user else None
        xml, warns = lib.export_zwo(args.id, user)
        _print_warnings(warns)
        if args.output:
            from pathlib import Path
            Path(args.output).write_text(xml, encoding="utf-8")
            out(f"ZWO geschrieben: {args.output}")
        else:
            print(xml, end="")
        return RC_OK
    return RC_ARGS


# --------------------------------------------------------------------------- Training (Engine)
TRAIN_HELP = """\
Eingaben (Zeile + Enter):
  p        Pause (STOP) / Fortsetzen
  n        nächster Schritt
  + / -    Tempo +5 / -5 % (Versatz bis zum Trainingsende)
  u / d    Steigung +0,5 / -0,5 % (Versatz bis zum Trainingsende)
  r        Versatz zurücksetzen (Tempo und Steigung)
  e        ERG-Modus aus / an (aus: keine Tempo-/Steigungsbefehle, Steuerung über die Konsole; an mit Bestätigung „ja“)
  c        Steuerung übernehmen (nur im Zustand „nur beobachten“, mit Bestätigung „ja“)
  h        diese Hilfe
  s        STOP und Training beenden (leere Zeile ebenfalls)"""

ENGINE_ALARM_SKIP = {"fault", "connection_lost", "reconnect_failed", "status_stale", "safety_key",
                     "auto_stop", "stop_failed"}      # kommen schon als Laufband-Ereignis auf die Konsole


def _train_line(snap: dict) -> str:
    st = snap["state"]
    cur = snap["current_step"]
    t = snap["telemetry"]
    parts = [f"[{fmt_duration(snap['elapsed_s'])}] {snap['state_text']}"]
    if cur:
        rest = (f"Rest {fmt_duration(cur['remaining_s'])}" if cur["remaining_s"] is not None
                else f"Rest {fmt(cur['remaining_m'], 0, 'm')}")
        ts = cur["target_speed"]
        soll = fmt(ts["kmh"], 1, "km/h") + (f" ({ts['pace']}/km)" if ts["pace"] else "")
        parts += [f"Schritt {snap['step_index']}/{snap['step_count']} {cur['label'] or ''}".rstrip(), rest,
                  f"Soll {soll}", f"Ist {fmt(t['speed_meas_kmh'], 1, 'km/h')}",
                  f"Steigung {fmt(t['incline_set_pct'], 1, '%')}"]
    parts.append(f"Distanz {fmt(snap['distance_m'], 0, 'm')}")
    mo = snap.get("manual_offsets") or {}
    if mo.get("speed_pct") or mo.get("speed_kmh") or mo.get("incline_pct"):
        parts.append(f"Versatz Tempo {de(mo.get('speed_pct') or 0.0, 1)} % / {de(mo.get('speed_kmh') or 0.0, 2)} km/h, "
                     f"Steigung {de(mo.get('incline_pct') or 0.0, 1)} %")
    if snap.get("erg_enabled") is False:
        parts.append("ERG AUS (e = an)")
    if st == "listen_only":
        tk = snap.get("takeover") or {}
        parts.append(f"NUR BEOBACHTEN (c = Steuerung übernehmen auf {fmt((tk.get('speed') or {}).get('kmh'), 1, 'km/h')}, "
                     "s = STOP)")
    hr = snap.get("hr")
    if hr and hr.get("bpm") is not None:
        parts.append(f"HF {hr['bpm']}" + (f" (Z{hr['zone']})" if hr.get("zone") else ""))
    active = [a["kind"] for a in snap["alarms"] if a["active"]]
    if active:
        parts.append("ALARM: " + ", ".join(active))
    return " | ".join(parts)


async def _wait_input(reader: StdinReader | None, s: Session, timeout: float) -> tuple[str, str | None]:
    """Wartet höchstens `timeout` s auf eine Eingabezeile oder Strg+C. ('line', text) | ('eof', None) |
    ('int', None) | ('timeout', None)."""
    intr = asyncio.ensure_future(s.interrupted.wait())
    waits = {intr}
    getter = None
    if reader is not None:
        getter = asyncio.ensure_future(reader.q.get())
        waits.add(getter)
    try:
        done, _ = await asyncio.wait(waits, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        if intr in done:
            return "int", None
        if getter is not None and getter in done:
            line = getter.result()
            return ("eof", None) if line is None else ("line", line)
        return "timeout", None
    finally:
        for t in (intr, getter):
            if t is not None and not t.done():
                t.cancel()


async def _train_command(engine: TrainingEngine, cmd: str) -> None:
    c = cmd.strip().lower()
    st = engine.state
    if c == "p":
        if st == EngineState.paused:
            out("Setze fort (START) ...")
            await engine.resume()
        else:
            out("Pause (STOP) ...")
            await engine.pause()
    elif c == "n":
        await engine.skip()
    elif c in ("+", "-"):
        off = await engine.adjust_speed_pct(SPEED_PCT_STEP if c == "+" else -SPEED_PCT_STEP, "CLI")
        out(f"Tempo-Versatz {'+' if off > 0 else ''}{de(off, 1)} % (bis Trainingsende)")
    elif c in ("u", "d"):
        off = await engine.adjust_incline(0.5 if c == "u" else -0.5, "CLI")
        out(f"Steigungs-Versatz {de(off, 1)} % (bis Trainingsende)")
    elif c == "r":
        await engine.reset_offsets("all", "CLI")
        out("Versatz zurückgesetzt (Tempo und Steigung).")
    elif c in ("h", "help", "?"):
        out(TRAIN_HELP)
    else:
        out("Unbekannte Eingabe. 'h' zeigt die Befehle.")


async def _take_control_command(engine: TrainingEngine, reader: StdinReader | None, s: Session) -> None:
    """`c`: Steuerung übernehmen, nur im Zustand „nur beobachten“ und nach Bestätigung mit „ja“."""
    if engine.state != EngineState.listen_only:
        out("Steuerung übernehmen ist nur im Zustand „nur beobachten“ möglich.")
        return
    tk = engine.snapshot().get("takeover") or {}
    sp = (tk.get("speed") or {}).get("kmh")
    out(f"Steuerung übernehmen? Das Laufband wird auf {fmt(sp, 1, 'km/h')} und "
        f"{fmt(tk.get('incline_pct'), 1, '%')} Steigung gestellt. Niemand ungesichert auf dem Band? "
        'Zum Übernehmen "ja" eingeben (alles andere bricht ab).')
    kind, line = await _wait_input(reader, s, 30.0)
    if kind != "line" or (line or "").strip().lower() != "ja":
        out("Nicht bestätigt - Steuerung bleibt bei der Konsole.")
        return
    await engine.take_control()
    out("Steuerung übernommen.")


async def _erg_command(engine: TrainingEngine, reader: StdinReader | None, s: Session) -> None:
    """`e`: ERG aus (sofort) bzw. an (nach Bestätigung „ja“, das Band wird dann auf Plan + Versatz gestellt)."""
    if engine.snapshot().get("erg_enabled", True):
        await engine.set_erg(False)
        out("ERG aus: keine Tempo-/Steigungsbefehle mehr; Steuerung über die Konsole des Laufbands. "
            "Das Training wird weiter aufgezeichnet. 'e' schaltet ERG wieder ein.")
        return
    tk = engine.erg_preview() or {}
    sp = (tk.get("speed") or {}).get("kmh")
    out(f"ERG einschalten? Das Tempo wird auf {fmt(sp, 1, 'km/h')} und die Steigung auf "
        f"{fmt(tk.get('incline_pct'), 1, '%')} gesetzt. Niemand ungesichert auf dem Band? "
        'Zum Einschalten "ja" eingeben (alles andere bricht ab).')
    kind, line = await _wait_input(reader, s, 30.0)
    if kind != "line" or (line or "").strip().lower() != "ja":
        out("Nicht bestätigt - ERG bleibt aus.")
        return
    await engine.set_erg(True, confirm=True)
    out("ERG an.")


async def cmd_train(args, cfg: Config) -> int:
    paths = resolve_paths(cfg)
    store, lib = _stores(cfg)
    try:
        user = store.get(args.user)
        lib.ensure_examples(_examples_dir())
        workout = lib.get(args.workout)
        if workout.sport != "run":
            out("Fehler: Rad-Workouts mit `trainer ride --workout ...` starten")
            return RC_ARGS
        steps = resolve(workout, user)
    except MyRunError as e:
        out(f"Fehler: {e}")
        return RC_ARGS
    s = Session(args, cfg)
    s.install_sigint()
    backend = build_hr_backend(sim=args.sim, time_scale=s.tm.time_scale,
                               speed_source=lambda: s.tm.telemetry.speed_meas_kmh or 0.0)
    mon = None
    if user.hr_sensor.address:          # HF nur Anzeige/Aufzeichnung; Fehler stören das Training nie
        try:
            mon = backend.make_monitor(user.hr_sensor.address, user.hr_sensor.name)
            mon.start()
            out(f"HF-Gurt „{user.hr_sensor.name or 'ohne Namen'}“ wird im Hintergrund verbunden.")
        except Exception as e:      # noqa: BLE001
            out(f"HF-Gurt nicht verfügbar ({e}) - Training läuft ohne HF.")
            mon = None

    async def hr_cleanup() -> None:
        if mon is not None:
            await mon.stop()
        await backend.close()

    history = HistoryStore(paths["data"], fit_options=dataclasses.asdict(cfg.fit))
    garmin = GarminService(paths["data"], history, store, software_version=__version__)
    engine = TrainingEngine(s.tm, s.guard, time_scale=s.tm.time_scale,
                            history=history, software_version=__version__,
                            hr_source=(lambda: mon.bpm) if mon is not None else None,
                            hr_status=(lambda: {"connected": mon.connected, "state": mon.state})
                            if mon is not None else None,
                            on_saved=garmin.on_run_saved)
    engine.simulated = bool(args.sim)       # VORÜBERGEHEND (Entwicklung) – wird entfernt
    flags: dict = {"started": False, "user_stop": False}
    try:
        engine.load(workout, user)
        rc = await _train_body(s, engine, args, user, workout, steps, flags)
    except StartNotAllowed as e:
        out(f"START nicht erlaubt: {e}")
        rc = RC_START
    except (CommandRejected, CommandNotAllowed) as e:
        out(f"Befehl nicht ausgeführt: {e}")
        rc = RC_FAULT
    except (LimitViolation, InclineNotAllowed, EngineError) as e:
        out(f"Nicht erlaubt: {e}")
        rc = RC_ARGS
    except NotConnected as e:
        out(f"Keine Verbindung: {e}")
        rc = RC_STOP if flags["started"] else RC_ARGS
    except BaseException:
        await _train_cleanup(s, engine)         # Ausnahme/Abbruch: immer STOP, Historie, trennen
        await hr_cleanup()
        raise
    stop_ok = await _train_cleanup(s, engine)
    await hr_cleanup()
    if flags["started"]:
        rc = _train_rc(rc, engine, s, stop_ok, flags)
        out(f"Ergebnis: {'beendet' if engine.state == EngineState.finished else 'abgebrochen'}"
            f"{' - ' + engine._reason if engine._reason else ''}")
        if engine.run_id:
            out(f"Historie: {engine.run_id}  (myrun-training history show --user {user.id} {engine.run_id})")
            await _train_upload_report(garmin, history, user, engine.run_id)
    return rc


async def _train_upload_report(garmin: GarminService, history: HistoryStore, user: UserProfile, run_id: str) -> None:
    """FIT-Datei melden und einen angestoßenen Garmin-Upload abwarten (Laufband ist da längst gestoppt)."""
    try:
        sm = history.get(user.id, run_id)
    except MyRunError:
        return
    fit = sm.get("fit") or {}
    if fit.get("state") == "ok":
        out(f"FIT-Datei: {history.run_dir(user.id, run_id) / 'activity.fit'}")
    elif fit:
        out(f"FIT-Datei nicht erzeugt: {fit.get('message')}")
    if user.garmin.upload_enabled and fit.get("state") == "ok":
        out("Garmin-Upload läuft im Hintergrund ...")
        await asyncio.get_running_loop().run_in_executor(None, garmin.wait, 180.0)
        up = garmin.upload_info(user.id, run_id) or {}
        out(f"Garmin-Upload: {UPLOAD_TEXT.get(up.get('state'), up.get('state') or '-')}"
            f"{' - ' + up['message'] if up.get('message') else ''}")


def _train_rc(rc: int, engine: TrainingEngine, s: Session, stop_ok: bool, flags: dict) -> int:
    if rc != RC_OK:
        return rc
    if engine.state == EngineState.aborted and not flags["user_stop"]:
        rc = RC_FAULT
    if s.has_event("reconnect_failed") or not stop_ok:
        rc = RC_STOP
    return rc


async def _train_cleanup(s: Session, engine: TrainingEngine) -> bool:
    """Training beenden (STOP, Historie), dann Verbindung trennen. True, wenn kein STOP-Zweifel bleibt."""
    ok = True
    try:
        await engine.close()
        if engine._stop_confirmed is False:
            ok = False
    except Exception as e:      # noqa: BLE001
        out(f"Fehler beim Beenden: {e}")
        ok = False
    return (await s.shutdown()) and ok


async def _train_body(s: Session, engine: TrainingEngine, args, user: UserProfile, workout, steps,
                      flags: dict) -> int:
    sm = summary(steps)
    out(f"Workout „{workout.name}“ für {user.name}: {len(steps)} Schritte, ca. {fmt_duration(sm['total_est_duration_s'])} min, "
        f"{de(sm['total_est_distance_m'] / 1000, 2)} km, höchstes Tempo {fmt(sm['max_speed_kmh'], 1, 'km/h')}, "
        f"höchste Steigung {fmt(sm['max_incline_pct'], 1, '%')}")
    out(f"Verbinde mit dem {'simulierten ' if s.sim else ''}Laufband ...")
    await s.tm.connect()
    rep = await engine.prepare()
    print_report(rep, s.tm)
    out(limits_text(s.guard))
    if sm["max_speed_kmh"] is not None and sm["max_speed_kmh"] > s.guard.limits.max_speed_kmh + 1e-9:
        out(f"Hinweis: Das Workout verlangt bis {de(sm['max_speed_kmh'], 1)} km/h; Tempi werden auf "
            f"{de(s.guard.limits.max_speed_kmh, 1)} km/h begrenzt ({s.guard.limits.speed_limit_source}).")
    if s.tm.fault:
        out("Hardwarefehler gemeldet - kein START.")
        return RC_FAULT
    if engine.state != EngineState.ready:
        out("Gerät nicht startbereit - kein START.")
        return RC_START
    out(SAFETY_BANNER)
    if not args.yes:
        ans = await asyncio.get_running_loop().run_in_executor(
            None, lambda: input('Zum Starten "ja" eingeben: '))
        if ans.strip().lower() != "ja":
            out("Nicht bestätigt - kein START.")
            return RC_DECLINED
    interactive = sys.stdin is not None and sys.stdin.isatty()
    reader: StdinReader | None = StdinReader()
    reader.start(asyncio.get_running_loop())
    flags["started"] = True                 # ab hier: im Zweifel STOP
    try:
        await engine.start()
        out("START gesendet - Band läuft mit ca. 1,2 km/h an.")
        out(TRAIN_HELP)
        printed_alarms: set[tuple] = set()
        printed_hints: set[str] = set()
        while engine.state not in (EngineState.finished, EngineState.aborted):
            snap = engine.snapshot()
            for h in snap["hints"]:
                if h not in printed_hints:
                    printed_hints.add(h)
                    out(f"Hinweis: {h}")
            for a in snap["alarms"]:
                key = (a["kind"], a["message"])
                if a["active"] and a["kind"] not in ENGINE_ALARM_SKIP and key not in printed_alarms:
                    printed_alarms.add(key)
                    out(f"!!! ALARM {a['kind'].upper()}: {a['message']}")
            out(_train_line(snap))
            kind, line = await _wait_input(reader, s, 1.0)
            if kind == "int":
                out("Strg+C - STOP.")
                await engine.stop()
                return RC_INT
            if kind == "eof":
                reader = None
                if interactive:
                    out("EOF - STOP.")
                    await engine.stop()
                    return RC_INT
                continue                    # Skript/Pipe: keine weiteren Eingaben, Training läuft weiter
            if kind == "line":
                cmd = (line or "").strip().lower()
                try:
                    if cmd in ("", "s", "stop"):
                        flags["user_stop"] = True
                        out("STOP ...")
                        await engine.stop()
                        break
                    if cmd == "c":
                        await _take_control_command(engine, reader, s)
                        continue
                    if cmd == "e":
                        await _erg_command(engine, reader, s)
                        continue
                    await _train_command(engine, cmd)
                except (EngineError, MyRunError) as e:
                    out(f"Nicht ausgeführt: {e}")
        if engine.state in (EngineState.finished, EngineState.aborted):
            out(_train_line(engine.snapshot()))
    finally:
        if reader is not None:
            reader.stop()
    return RC_OK


# --------------------------------------------------------------------------- Historie
def _local(iso: str | None) -> str:
    if not iso:
        return "-"
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return iso


def cmd_history(args, cfg: Config) -> int:
    hs = HistoryStore(resolve_paths(cfg)["data"], fit_options=dataclasses.asdict(cfg.fit))
    if args.action == "list":
        rows = hs.list(args.user)
        if not rows:
            out("Keine Trainings in der Historie.")
        for r in rows:
            if "error" in r:
                out(f"{r['run_id']}: FEHLERHAFT - {r['error']}")
                continue
            res = "beendet" if r["outcome"] == "finished" else "abgebrochen"
            reason = f" ({r['reason']})" if r["outcome"] != "finished" and r.get("reason") else ""
            out(f"{r['run_id']} | {_local(r['start'])} | {r['workout_name']} | {res}{reason} | "
                f"{fmt_duration(r['elapsed_s'] or 0)} min | {de((r['distance_m'] or 0) / 1000, 2)} km")
        return RC_OK
    if args.action == "show":
        sm = hs.get(args.user, args.run_id)
        t = sm.get("totals", {})
        res = "beendet" if sm.get("outcome") == "finished" else "ABGEBROCHEN"
        out(f"{sm['workout']['name']} ({sm['workout']['id']}) - Nutzer {sm.get('user_id')}")
        out(f"Start {_local(sm.get('start'))}, Ende {_local(sm.get('end'))} | Ergebnis: {res}"
            f"{' - ' + sm['reason'] if sm.get('reason') else ''}")
        out(f"Trainingszeit {fmt_duration(t.get('elapsed_s', 0))} min, Pausen und Anlauf {fmt_duration(t.get('paused_s', 0))} min, "
            f"Distanz {de(t.get('distance_m', 0) / 1000, 2)} km, Durchschnitt {fmt(t.get('avg_speed_kmh'), 1, 'km/h')} ({fmt_pace(t.get('avg_speed_kmh'))} min/km)")
        if t.get("avg_hr_bpm") is not None:
            out(f"Herzfrequenz: Ø {fmt(t['avg_hr_bpm'], 0, 'bpm')}, max. {fmt(t.get('max_hr_bpm'), 0, 'bpm')}")
        out(f"STOP bestätigt: {'ja' if sm.get('stop_confirmed') else 'NEIN' if sm.get('stop_confirmed') is False else '-'} | "
            f"Software {sm.get('software_version') or '-'} | "
            f"Firmware {sm.get('firmware') or '-'}")
        out(f"{'Nr':>3}  {'Label':<14} {'Dauer':>8} {'Distanz m':>10} {'Ø km/h':>7} {'Ø Pace':>7}  Ergebnis")
        for lap in sm.get("laps", []):
            out(f"{lap['index']:>3}  {lap['label'][:14]:<14} {fmt_duration(lap['duration_s'] or 0):>8} "
                f"{fmt(lap['distance_m'], 0):>10} {fmt(lap['avg_speed_kmh'], 1):>7} {fmt_pace(lap['avg_speed_kmh']):>7}  {lap['result']}")
        for a in sm.get("alarms", []):
            out(f"Alarm {a['kind']} (bei {fmt_duration(a['t'])}): {a['message']}")
        if sm.get("errorlog_new"):
            out("Neue Fehlerspeicher-Einträge: " + ", ".join(f"{c} {d}" for c, d in sm["errorlog_new"]))
        return RC_OK
    return RC_ARGS



# --------------------------------------------------------------------------- FIT und Garmin
def _garmin_service(cfg: Config) -> tuple[GarminService, HistoryStore, UserStore]:
    paths = resolve_paths(cfg)
    hs, us = HistoryStore(paths["data"], fit_options=dataclasses.asdict(cfg.fit)), UserStore(paths["data"])
    return GarminService(paths["data"], hs, us, software_version=__version__), hs, us


def cmd_treadmill(args, cfg: Config) -> int:
    """Gemerktes Laufband (<data_dir>/treadmill.json): info | forget. Keine Verbindung, keine Befehle ans Laufband."""
    from .ble.known_device import KnownTreadmillStore
    store = KnownTreadmillStore(resolve_paths(cfg)["data"])
    if args.action == "forget":
        out("Gemerktes Laufband vergessen." if store.forget() else "Es war kein Laufband gemerkt.")
        return RC_OK
    k = store.load()
    out(f"Laufband gemerkt: {k.address} ({k.name or '?'}, seit {k.learned_at or '?'})" if k else "Noch kein Laufband gemerkt.")
    if cfg.treadmill.address:
        out("Hinweis: In der Konfiguration (config.toml) ist eine Adresse gesetzt - diese hat Vorrang.")
    return RC_OK


def cmd_badges(args, cfg: Config) -> int:
    """H14: Schatzkarte und Abzeichen (reine Auswertung der Historie, keine Befehle ans Laufband)."""
    from . import badges
    hs = HistoryStore(resolve_paths(cfg)["data"], fit_options=dataclasses.asdict(cfg.fit))
    if not UserStore(resolve_paths(cfg)["data"]).exists(args.user):
        out(f"Nutzer „{args.user}“ nicht gefunden.")
        return RC_ARGS
    if args.action == "rebuild":
        badges.rebuild(hs, args.user)
    elif args.action != "list":
        return RC_ARGS
    v = badges.view(hs, args.user)
    if args.action == "rebuild":
        out(f"Schatzkarte und Abzeichen aus {len(badges._run_ids(hs, args.user))} Läufen neu berechnet (Abzeichen nur hinzugefügt, nie entfernt).")
    for cid, c in v["courses"].items():
        out(f"{c['name']} ({cid}): {de(c['coverage_pct'], 1)} % des Wegenetzes gelaufen "
            f"({sum(1 for e in c['edges'].values() if e['count'] > 0)} Kanten)")
    got = [b for b in v["badges"] if b["earned"]]
    out(f"Abzeichen: {len(got)} von {len(v['badges'])}")
    for b in v["badges"]:
        mark = "x" if b["earned"] else " "
        extra = f" ({_local(b['date'])}, Lauf {b['run_id']}, {b['count']}x)" if b["earned"] else ""
        out(f"  [{mark}] {b['name']} - {b['description']}{extra}")
    return RC_OK


def cmd_fit(args, cfg: Config) -> int:
    garmin, hs, us = _garmin_service(cfg)
    if args.action == "export":
        serial = us.get(args.user).garmin.serial_number if us.exists(args.user) else None
        path = hs.export_fit(args.user, args.run_id, serial, __version__)
        out(f"FIT-Datei: {path}")
        if args.garmin:
            gpath = garmin.build_garmin_fit(args.user, args.run_id)
            out(f"Für Garmin umgeschrieben: {gpath}")
        return RC_OK
    return RC_ARGS


def cmd_garmin(args, cfg: Config) -> int:
    install_log_redaction()
    garmin, hs, us = _garmin_service(cfg)
    if args.action == "status":
        st = garmin.status(args.user)
        pk = st["packages"]
        out(f"Garmin-Konto: {'hinterlegt' if st['linked'] else 'nicht hinterlegt'}"
            f"{' (neu anmelden nötig)' if st['needs_relogin'] else ''}"
            f"{' seit ' + _local(st['login_at']) if st['login_at'] else ''}")
        out(f"Auto-Upload: {'an' if st['upload_enabled'] else 'aus'} | Gerät: {st['device_name'] or st['device'] or 'Standard'}"
            f" | Seriennummer: {st['effective_serial']}")
        out(f"Pakete: Fit File Faker {'ja' if pk['fit_file_faker'] else 'NEIN'}, garminconnect "
            f"{'ja' if pk['garminconnect'] else 'NEIN'} (Python {pk['python']}, benötigt ≥ 3.12)")
        return RC_OK
    if args.action == "devices":
        for d in list_devices(resolve_paths(cfg)["data"], args.all):
            out(f"{d['id']:>6}  {d['name']}  [{d['category']}]")
        return RC_OK
    if args.action == "logout":
        garmin.logout(args.user)
        out("Garmin-Token gelöscht.")
        return RC_OK
    if args.action == "upload":
        garmin.schedule_upload(args.user, args.run_id)
        out("Upload läuft ...")
        garmin.wait(300.0)
        up = garmin.upload_info(args.user, args.run_id) or {}
        out(f"Garmin-Upload: {UPLOAD_TEXT.get(up.get('state'), up.get('state') or '-')}"
            f"{' - ' + up['message'] if up.get('message') else ''}")
        return RC_OK if up.get("state") in ("ok", "duplicate") else RC_INTERNAL
    if args.action == "login":
        email = args.email or input("Garmin-E-Mail: ").strip()
        password = getpass.getpass("Garmin-Passwort (wird nicht angezeigt und nicht gespeichert): ")
        try:
            res = garmin.login(args.user, email, password)
        finally:
            del password
        while res["state"] == "needs_mfa":
            code = input("MFA-Code (leer = abbrechen): ").strip()
            if not code:
                out("Abgebrochen.")
                return RC_DECLINED
            try:
                res = garmin.submit_mfa(args.user, res["mfa_id"], code)
            except GarminError as e:
                out(f"Fehler: {e}")
                if "Kein offener" in str(e):
                    return RC_INTERNAL
        out("Angemeldet - nur das Token wurde gespeichert (nicht das Passwort).")
        return RC_OK
    return RC_ARGS


# --------------------------------------------------------------------------- serve
def cmd_serve(args, cfg: Config) -> int:
    """Weboberfläche und API (uvicorn). Kein Zugriffsschutz: nur im vertrauenswürdigen Heimnetz betreiben."""
    import uvicorn

    from .web.app import create_app
    host = args.host or cfg.web.host
    port = args.port if args.port is not None else cfg.web.port
    if getattr(args, "sim_running", False) and not args.sim:
        out("Fehler: --sim-running nur zusammen mit --sim")
        return RC_ARGS
    extra = list(getattr(args, "allow_origin", None) or [])
    if extra:
        cfg.web.allowed_origins = list(cfg.web.allowed_origins) + extra
        try:
            validate(cfg)
        except ConfigError as e:
            out(f"Fehler: --allow-origin: {e}")
            return RC_ARGS
    # VORÜBERGEHEND (Entwicklung) – wird entfernt: Merker-Datei <data_dir>/dev-sim startet im Simulator
    from .web import devsim
    forced_sim = bool(args.sim)
    sim = forced_sim or devsim.marker_exists(cfg)
    app = create_app(cfg, sim=sim, time_scale=args.time_scale,
                     sim_running=bool(getattr(args, "sim_running", False)))
    app.state.devsim_forced = forced_sim
    out(f"Weboberfläche auf http://{host}:{port}/ ({'Simulator' if sim else 'echtes Laufband'})")
    out("ACHTUNG: kein Zugriffsschutz - nur im vertrauenswürdigen Heimnetz betreiben. "
        "Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.")
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="info", timeout_graceful_shutdown=10))
    app.state.uvicorn_server = server       # VORÜBERGEHEND (Entwicklung) – wird entfernt: Neustart über should_exit
    server.run()
    if getattr(app.state, "devsim_restart", False):     # VORÜBERGEHEND (Entwicklung) – wird entfernt
        out("Neustart angefordert (Simulator-Schalter): Exit-Code 75, systemd startet neu")
        return devsim.RC_RESTART
    return RC_OK


# --------------------------------------------------------------------------- Herzfrequenz, Stabilitätstest
def _sim_scale(args, cfg: Config) -> float:
    return (args.time_scale if args.time_scale is not None else cfg.simulator.time_scale) if args.sim else 1.0


async def cmd_hr(args, cfg: Config) -> int:
    backend = build_hr_backend(sim=args.sim, time_scale=_sim_scale(args, cfg))
    try:
        if args.hr_command == "scan":
            out("Suche HF-Gurte (Heart Rate Service, 10 s) ..." if not args.sim else "Simulierter HF-Gurt:")
            rows = await backend.scan(10.0)
            for r in rows:
                out(f"  {(r['name'] or '-'):<28} {r['address']:<20} RSSI {r['rssi']}")
            out(f"{len(rows)} Gerät(e) gefunden." + ("" if rows else " Gurt anlegen/befeuchten, andere Apps trennen."))
            return RC_OK
        return await _hr_monitor(args, backend)
    finally:
        await backend.close()


async def _hr_monitor(args, backend) -> int:
    address = args.address or (backend.sim_device.address if backend.sim_device is not None else "")
    if not address:
        out("Fehler: --address ADR erforderlich (Adresse aus `hr scan`)")
        return RC_ARGS
    mon = backend.make_monitor(address)

    def on_event(ev: HrEvent) -> None:
        out(f"*** {ev.kind.upper()}: {ev.message}")
    mon.add_listener(on_event)
    mon.start()
    out(f"Verbinde mit dem HF-Gurt{' (Simulator)' if backend.sim_device is not None else ''} ... "
        "(Strg+C beendet)")
    t0, n_ok, n = time.monotonic(), 0, 0
    try:
        while args.seconds is None or n < args.seconds:
            await asyncio.sleep(1.0 / backend.time_scale)
            n += 1
            bpm, st = mon.bpm, mon.last_sample
            n_ok += bpm is not None
            contact = {None: "unbekannt", True: "ja", False: "NEIN"}[st.contact if st else None]
            out(f"[{n:4d} s] " + (f"{bpm} bpm  (Kontakt: {contact})" if bpm is not None
                               else f"kein Wert ({'verbunden' if mon.connected else mon.state})"))
    finally:
        await mon.stop()
    out(f"{n_ok} von {n} Sekunden mit gültigem Wert.")
    return RC_OK if n_ok else RC_ARGS


async def cmd_trainer(args, cfg: Config) -> int:
    """Rolle suchen, Messwerte anzeigen oder Radtraining starten."""
    if args.trainer_command == "ride":
        return await cmd_bike_ride(args, cfg)
    from .ble.trainer import Trainer, scan_trainer_devices
    from .ble.sim_trainer import SimulatedTrainerDevice, sim_scan_trainer_devices, sim_trainer_client_factory

    scale = _sim_scale(args, cfg)
    if scale <= 0:
        out("Fehler: --time-scale muss positiv sein")
        return RC_ARGS
    device = SimulatedTrainerDevice(time_scale=scale) if args.sim else None
    trainer = None
    try:
        if args.trainer_command == "scan":
            rows = await (sim_scan_trainer_devices(device) if device else scan_trainer_devices())
            for row in rows:
                out(f"  {row['name'] or '-'}  {row['address']}  RSSI {row['rssi']}  "
                    f"Dienste: {', '.join(row['services'])}")
            out(f"{len(rows)} Gerät(e) gefunden.")
            return RC_OK
        address = args.trainer_address or (device.address if device else None)
        if not address:
            out("Fehler: --address ADR erforderlich (Adresse aus `trainer scan`)")
            return RC_ARGS
        seconds = args.seconds if args.trainer_command == "monitor" else 1
        if seconds is not None and seconds <= 0:
            out("Fehler: --seconds muss positiv sein")
            return RC_ARGS
        factory = sim_trainer_client_factory(device) if device else None
        # Nur lesen: Steuerung bleibt deaktiviert; die Grenzen werden nicht angewandt.
        trainer = Trainer(address, min_grade_pct=0, max_grade_pct=0,
                          client_factory=factory)
        await trainer.connect()
        count = 0
        # Benachrichtigungen treffen asynchron ein; beim ersten Bild kurz darauf warten.
        for _ in range(30):
            if not trainer.connected or any((trainer.telemetry, trainer.power_sample, trainer.csc_sample)):
                break
            await asyncio.sleep(.1 / scale)
        while seconds is None or count < seconds:
            if count:
                await asyncio.sleep(1.0 / scale)
            if not trainer.connected:
                out("Rolle getrennt.")
                return RC_ARGS
            sample = trainer.telemetry
            power = sample.power_w if sample else None
            cadence = sample.cadence_rpm if sample else None
            speed = sample.speed_kmh if sample else None
            if power is None and trainer.power_sample is not None:
                power = trainer.power_sample.power_w
            if cadence is None and trainer.csc_sample is not None:
                cadence = trainer.csc_sample.cadence_rpm
            count += 1
            out(f"[{count:4d} s] Leistung {fmt(power, 0, 'W')} | "
                f"Trittfrequenz {fmt(cadence, 1, 'rpm')} | Tempo {fmt(speed, 1, 'km/h')}")
        return RC_OK
    finally:
        try:
            if trainer is not None:
                await trainer.disconnect()
        finally:
            if device is not None:
                await device.close()


async def cmd_bike_ride(args, cfg: Config) -> int:
    """Explizites, zeitlich begrenztes Radtraining ohne Laufbandverbindung."""
    from .engine.bike import BikeTrainingEngine
    from .web.trainer_state import TrainerService
    from .workouts.model import Workout, Segment

    if not args.yes:
        out("Fehler: Radtraining und Rollensteuerung mit --yes bestätigen")
        return RC_DECLINED
    scale = _sim_scale(args, cfg)
    if scale <= 0 or args.seconds <= 0 or args.watts < 0:
        out("Fehler: Dauer und Zeitskala müssen positiv, Leistung nichtnegativ sein")
        return RC_ARGS
    paths = resolve_paths(cfg)
    users, library = _stores(cfg)
    user = users.get(args.user)
    if args.workout:
        workout = library.get(args.workout)
        if workout.sport != "bike":
            out("Fehler: Workout ist kein Rad-Workout")
            return RC_ARGS
    else:
        workout = Workout(id="freie-radfahrt", name="Freie Radfahrt", sport="bike",
                          blocks=[Segment(label="Freie Fahrt", duration_s=1_000_000, speed_mode="hold")])
    workout.validate()
    resolve(workout, user)
    service = TrainerService(paths["data"], sim=args.sim, time_scale=scale, config=cfg)
    known = service.store.load()
    address = args.trainer_address or (service._sim_device().address if args.sim else
                                       (known or {}).get("address"))
    if not address:
        out("Fehler: --address oder eine gemerkte Rolle erforderlich")
        await service.close()
        return RC_ARGS
    # Die CLI-Auswahl gilt nur für diesen Aufruf und ändert kein gemerktes Gerät.
    service.store.load = lambda: {"address": address, "name": ""}
    history = HistoryStore(paths["data"], fit_options=dataclasses.asdict(cfg.fit))
    engine = BikeTrainingEngine(service, cfg.trainer, time_scale=scale, history=history,
                                software_version=__version__)
    engine.simulated = bool(args.sim)       # VORÜBERGEHEND (Entwicklung) – wird entfernt
    started = False
    try:
        engine.load(workout, user)
        mode = args.mode or ("sim" if args.free else "erg")
        await engine.set_bike_mode(mode)
        if args.free and mode == "erg":
            await engine.set_target_power(args.watts)
        await engine.prepare()
        await engine.start()
        started = True
        for second in range(args.seconds):
            await asyncio.sleep(1.0 / scale)
            snap = engine.snapshot()
            telemetry = snap["telemetry"]
            out(f"[{second + 1:4d} s] Leistung {fmt(telemetry.get('power_w'), 0, 'W')} | "
                f"Trittfrequenz {fmt(telemetry.get('cadence_rpm'), 1, 'rpm')} | "
                f"Tempo {fmt(telemetry.get('speed_kmh'), 1, 'km/h')}")
            if engine.state in (EngineState.finished, EngineState.aborted):
                break
            if engine.state == EngineState.connection_lost:
                out("Rolle getrennt oder Steuerung fehlgeschlagen.")
                return RC_FAULT
        return RC_OK
    finally:
        try:
            if started and engine.state not in (EngineState.finished, EngineState.aborted):
                await engine.stop()
                if engine.state in (EngineState.paused, EngineState.connection_lost):
                    await engine.finish()
        finally:
            try:
                await engine.close()
            finally:
                await service.close()


async def cmd_stability(args, cfg: Config) -> int:
    """Laufband (nur prepare, KEIN START) und HF-Gurt gleichzeitig; alle 2 s @STATUS#, Auswertung am Ende."""
    s = Session(args, cfg)
    s.install_sigint()
    scale = s.tm.time_scale
    backend = build_hr_backend(sim=args.sim, time_scale=scale,
                               speed_source=lambda: s.tm.telemetry.speed_meas_kmh or 0.0)
    mon = None
    result = None
    try:
        rep = await s.open()
        print_report(rep, s.tm)
        out("Das Band bleibt stehen: kein START, keine Tempo-/Steigungsbefehle.")
        address = args.hr_address or (backend.sim_device.address if backend.sim_device is not None else "")
        if address:
            mon = backend.make_monitor(address)
            mon.start()
            out(f"HF-Gurt wird verbunden ({'Simulator' if args.sim else 'Adresse aus --hr-address'}) ...")
        else:
            out("Ohne --hr-address wird nur das Laufband geprüft.")
        out(f"Test läuft {args.minutes:g} min (Strg+C beendet vorzeitig und wertet aus) ...")
        test = StabilityTest(s.tm, mon, minutes=args.minutes, interval_s=args.interval, time_scale=scale,
                             interrupted=s.interrupted.is_set, log=out)
        result = await test.run()
    finally:
        if mon is not None:
            await mon.stop()
        await backend.close()
        await s.shutdown()
    out("")
    out(summary_text(result))
    out_dir = Path(args.output_dir).expanduser() if args.output_dir else resolve_paths(cfg)["data"] / "stability"
    csv_p, json_p, txt_p = write_results(result, test.rows, out_dir)
    out(f"Dateien: {csv_p}\n         {json_p}\n         {txt_p}")
    return RC_INT if s.interrupted.is_set() else RC_OK


# --------------------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="myrun-training",
        description="Trainingssteuerung für ein Technogym MyRun (BLE). Der Not-Stopp-Schlüssel ist die "
                    "eigentliche Sicherung.")
    ap.add_argument("--version", action="version", version=f"myrun-training {__version__}")
    ap.add_argument("--config", help="Konfigurationsdatei (TOML)")
    ap.add_argument("--sim", action="store_true", help="simuliertes Laufband statt echter BLE-Verbindung")
    ap.add_argument("--address", help="BLE-Adresse des Laufbands (überschreibt die Konfiguration)")
    ap.add_argument("--time-scale", type=float, default=None, help="Zeitraffer des Simulators (nur mit --sim)")
    ap.add_argument("--byte-delay", type=float, default=None,
                    help="Pause zwischen Textkanal-Bytes in s (Simulator: Standard 0)")
    ap.add_argument("-v", "--verbose", action="count", default=0, help="ausführlichere Logs (-v, -vv)")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("scan", help="BLE-Geräte suchen (10 s)")
    sub.add_parser("status", help="verbinden, Zustand/Firmware/Fehlerspeicher anzeigen (kein START)")
    sub.add_parser("console", help="interaktive Steuerung (start, speed, incline, stop, ...)")
    r = sub.add_parser("run", help="Band starten, Tempo/Steigung setzen, nach Dauer stoppen")
    r.add_argument("--speed", type=float, required=True, help="Tempo in km/h")
    r.add_argument("--incline", type=float, help="Steigung in %% (nach dem Anlauf)")
    r.add_argument("--duration", type=float, help="Dauer in Sekunden (ohne Angabe bis Strg+C)")
    r.add_argument("--yes", action="store_true", help="Bestätigungsabfrage überspringen (nur für Tests/Skripte)")
    u = sub.add_parser("users", help="Nutzerprofile verwalten (list, add, show, delete)")
    usub = u.add_subparsers(dest="action", required=True)
    usub.add_parser("list", help="Nutzer auflisten")
    ua = usub.add_parser("add", help="Nutzer anlegen")
    ua.add_argument("--id", required=True)
    ua.add_argument("--name", required=True)
    ua.add_argument("--pace-10k", required=True, help="10-km-Pace, z. B. 5:00 (min/km)")
    ua.add_argument("--pace-mile", help="Pace 1 Meile (min/km)")
    ua.add_argument("--pace-5k", help="Pace 5 km (min/km)")
    ua.add_argument("--pace-half", help="Pace Halbmarathon (min/km)")
    ua.add_argument("--pace-marathon", help="Pace Marathon (min/km)")
    ua.add_argument("--max-speed", type=float, help="Höchsttempo in km/h")
    ua.add_argument("--max-incline", type=float, help="Höchststeigung in %%")
    ua.add_argument("--hr-max", type=int, help="Maximalpuls")
    ua.add_argument("--ftp-w", type=float, help="FTP in Watt")
    ua.add_argument("--weight-kg", type=float, help="Körpergewicht in kg")
    ua.add_argument("--overwrite", action="store_true", help="vorhandenen Nutzer ersetzen")
    ush = usub.add_parser("show", help="Nutzer anzeigen")
    ush.add_argument("id")
    ud = usub.add_parser("delete", help="Nutzer löschen")
    ud.add_argument("id")
    ud.add_argument("--yes", action="store_true", help="ohne Rückfrage löschen")
    tm_ = sub.add_parser("treadmill", help="gemerktes Laufband (info, forget)")
    tmsub = tm_.add_subparsers(dest="action", required=True)
    tmsub.add_parser("info", help="gemerkte BLE-Adresse anzeigen")
    tmsub.add_parser("forget", help="gemerkte BLE-Adresse löschen (z. B. nach Austausch des Bands)")
    cs = sub.add_parser("courses", help="virtuelle Kurse (list, export als GPX)")
    csub = cs.add_subparsers(dest="action", required=True)
    csub.add_parser("list", help="Kurse auflisten")
    ce = csub.add_parser("export", help="Kurs als GPX 1.1 ausgeben (z. B. für Strava „Route importieren“)")
    ce.add_argument("id", help="Kurs-ID, z. B. klaus_island")
    ce.add_argument("-o", "--output", help="Zieldatei (ohne Angabe: Standardausgabe)")
    wk = sub.add_parser("workouts", help="Workouts (list, show, import, export)")
    wsub = wk.add_subparsers(dest="action", required=True)
    wl = wsub.add_parser("list", help="Bibliothek auflisten")
    wl.add_argument("--user", help="Nutzer-ID (für geschätzte Dauer/Distanz)")
    ws = wsub.add_parser("show", help="aufgelöste Schritte für einen Nutzer anzeigen")
    ws.add_argument("id")
    ws.add_argument("--user", required=True, help="Nutzer-ID")
    wi = wsub.add_parser("import", help="ZWO-, FIT- oder MyRun-JSON-Datei importieren")
    wi.add_argument("file")
    wi.add_argument("--overwrite", action="store_true", help="vorhandenes Workout ersetzen")
    wi.add_argument("--allow-non-run", action="store_true", help="auch ZWO-Dateien anderer Sportarten importieren")
    we = wsub.add_parser("export", help="als ZWO exportieren")
    we.add_argument("id")
    we.add_argument("--user", help="Nutzer-ID (nötig bei absoluten Tempi/Distanzsegmenten)")
    we.add_argument("-o", "--output", help="Zieldatei (sonst Standardausgabe)")
    tr = sub.add_parser("train", help="Workout für einen Nutzer ausführen (TrainingEngine, Historie)")
    tr.add_argument("--user", required=True, help="Nutzer-ID")
    tr.add_argument("--workout", required=True, help="Workout-ID aus der Bibliothek")
    tr.add_argument("--yes", action="store_true", help="Bestätigungsabfrage überspringen (nur für Tests/Skripte)")
    hr = sub.add_parser("hr", help="HF-Gurt (BLE Heart Rate): scan, monitor")
    hsub_hr = hr.add_subparsers(dest="hr_command", required=True)
    hsub_hr.add_parser("scan", help="HF-Gurte suchen (Geräte mit Heart Rate Service)")
    hm = hsub_hr.add_parser("monitor", help="HF anzeigen (je Sekunde eine Zeile)")
    hm.add_argument("--address", help="BLE-Adresse des Gurts (aus `hr scan`); mit --sim optional")
    hm.add_argument("--seconds", type=int, help="Dauer in Sekunden (ohne Angabe bis Strg+C)")
    trainer = sub.add_parser("trainer", help="Rolle: scan, status, monitor und ride")
    trainer_sub = trainer.add_subparsers(dest="trainer_command", required=True)
    trainer_sub.add_parser("scan", help="Rollen und Radsensoren suchen")
    for name in ("status", "monitor"):
        tp = trainer_sub.add_parser(name, help="Rollen-Messwerte passiv anzeigen")
        tp.add_argument("--address", dest="trainer_address", help="BLE-Adresse aus trainer scan; bei --sim optional")
        if name == "monitor":
            tp.add_argument("--seconds", type=int, help="Dauer in Sekunden (ohne Angabe bis Strg+C)")
    ride = trainer_sub.add_parser("ride", help="zeitlich begrenztes Radtraining")
    ride.add_argument("--user", required=True, help="Nutzer-ID")
    selection = ride.add_mutually_exclusive_group(required=True)
    selection.add_argument("--workout", help="Rad-Workout-ID")
    selection.add_argument("--free", action="store_true", help="freie Fahrt")
    ride.add_argument("--mode", choices=("erg", "sim"), default=None, help="Standard: freie Fahrt = sim (Steigung), Workout = erg")
    ride.add_argument("--watts", type=int, default=100, help="Zielleistung der freien ERG-Fahrt (nur mit --mode erg)")
    ride.add_argument("--seconds", type=int, default=60, help="Dauer in Trainingssekunden")
    ride.add_argument("--address", dest="trainer_address", help="Rollenadresse; alternativ gemerktes Gerät")
    ride.add_argument("--yes", action="store_true", help="Radtraining und Rollensteuerung ausdrücklich bestätigen")
    st = sub.add_parser("stability", help="Stabilitätstest: Laufband (kein START) und HF-Gurt gleichzeitig verbunden")
    st.add_argument("--minutes", type=float, default=60.0, help="Dauer in Minuten (Standard 60)")
    st.add_argument("--hr-address", help="BLE-Adresse des HF-Gurts (ohne Angabe nur Laufband)")
    st.add_argument("--interval", type=float, default=2.0, help="Abstand der @STATUS#-Abfragen in Sekunden")
    st.add_argument("--output-dir", help="Ausgabeverzeichnis für CSV/JSON/Text (Standard: <data_dir>/stability)")
    sv = sub.add_parser("serve", help="Weboberfläche und API starten (FastAPI/uvicorn, kein Zugriffsschutz)")
    sv.add_argument("--host", help="Adresse (Standard: [web] host der Konfiguration)")
    sv.add_argument("--port", type=int, help="Port (Standard: [web] port der Konfiguration)")
    sv.add_argument("--sim", action="store_true", default=argparse.SUPPRESS,
                    help="simuliertes Laufband (wie die globale Option --sim)")
    sv.add_argument("--time-scale", type=float, default=argparse.SUPPRESS,
                    help="Zeitraffer des Simulators (wie die globale Option)")
    sv.add_argument("--allow-origin", action="append", metavar="URL",
                    help="zusätzlich erlaubte Origin für schreibende Browser-Anfragen, z. B. https://host.example "
                         "(mehrfach möglich; ergänzt [web] allowed_origins)")
    sv.add_argument("--sim-running", action="store_true",
                    help="nur mit --sim: das simulierte Band läuft beim Start (Test des sicheren Zustands)")
    hi = sub.add_parser("history", help="Historie (list, show)")
    hsub = hi.add_subparsers(dest="action", required=True)
    hl = hsub.add_parser("list", help="Trainings eines Nutzers auflisten (neueste zuerst)")
    hl.add_argument("--user", required=True, help="Nutzer-ID")
    hs_ = hsub.add_parser("show", help="ein Training im Detail anzeigen")
    hs_.add_argument("--user", required=True, help="Nutzer-ID")
    hs_.add_argument("run_id")
    bd = sub.add_parser("badges", help="Schatzkarte und Abzeichen (list, rebuild)")
    bsub = bd.add_subparsers(dest="action", required=True)
    bl = bsub.add_parser("list", help="Abdeckung der Wege und Abzeichen eines Nutzers anzeigen")
    bl.add_argument("--user", required=True, help="Nutzer-ID")
    br = bsub.add_parser("rebuild", help="Wege-Karte aus allen gespeicherten Läufen neu berechnen, Abzeichen nur hinzufügen (idempotent)")
    br.add_argument("--user", required=True, help="Nutzer-ID")
    ft = sub.add_parser("fit", help="FIT-Datei eines Laufs erzeugen (export)")
    fsub = ft.add_subparsers(dest="action", required=True)
    fe = fsub.add_parser("export", help="activity.fit (neu) aus der Historie erzeugen")
    fe.add_argument("--user", required=True, help="Nutzer-ID")
    fe.add_argument("--garmin", action="store_true", help="zusätzlich activity_garmin.fit (Fit File Faker)")
    fe.add_argument("run_id")

    ga = sub.add_parser("garmin", help="Garmin Connect: login, upload, status, logout, devices (inoffizielle Schnittstelle)")
    gsub = ga.add_subparsers(dest="action", required=True)
    gl = gsub.add_parser("login", help="anmelden (Passwort per Eingabe ohne Echo, MFA-Abfrage; nur das Token wird gespeichert)")
    gl.add_argument("--user", required=True, help="Nutzer-ID")
    gl.add_argument("--email", help="Garmin-E-Mail (sonst Abfrage; wird nicht gespeichert)")
    gu = gsub.add_parser("upload", help="einen Lauf zu Garmin Connect hochladen (wiederholbar)")
    gu.add_argument("--user", required=True, help="Nutzer-ID")
    gu.add_argument("run_id")
    gs = gsub.add_parser("status", help="Anmeldestatus und Einstellungen anzeigen")
    gs.add_argument("--user", required=True, help="Nutzer-ID")
    go = gsub.add_parser("logout", help="Token löschen")
    go.add_argument("--user", required=True, help="Nutzer-ID")
    gd = gsub.add_parser("devices", help="wählbare Geräte (aus Fit File Faker) auflisten")
    gd.add_argument("--all", action="store_true", help="alle, nicht nur Uhren und aktuelle Radcomputer")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=[logging.WARNING, logging.INFO, logging.DEBUG][min(args.verbose, 2)],
        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        out(f"Konfigurationsfehler: {e}")
        return RC_ARGS
    if args.command == "serve":
        try:
            return cmd_serve(args, cfg)
        except KeyboardInterrupt:
            return RC_OK
        except MyRunError as e:
            out(f"Fehler: {e}")
            return RC_INTERNAL
    if args.command in ("users", "workouts", "history", "fit", "garmin", "courses", "badges", "treadmill"):
        try:
            return {"treadmill": cmd_treadmill, "users": cmd_users, "workouts": cmd_workouts, "history": cmd_history, "fit": cmd_fit,
                    "garmin": cmd_garmin, "courses": cmd_courses, "badges": cmd_badges}[args.command](args, cfg)
        except MyRunError as e:
            out(f"Fehler: {e}")
            return RC_ARGS
    handler = {"scan": cmd_scan, "status": cmd_status, "console": cmd_console, "run": cmd_run,
               "train": cmd_train, "hr": cmd_hr, "trainer": cmd_trainer, "stability": cmd_stability}[args.command]
    try:
        rc = asyncio.run(handler(args, cfg))
    except KeyboardInterrupt:
        out("Abbruch durch Strg+C.")
        return RC_INT
    except ConfigError as e:
        out(f"Konfigurationsfehler: {e}")
        return RC_ARGS
    except NotConnected as e:
        out(f"Keine Verbindung: {e}")
        return RC_ARGS
    except MyRunError as e:
        out(f"Fehler: {e}")
        return RC_INTERNAL
    except Exception as e:          # noqa: BLE001
        logging.getLogger("myrun_training").debug("Details", exc_info=True)
        out(f"Fehler: {type(e).__name__}: {e}")
        return RC_INTERNAL
    return rc


if __name__ == "__main__":
    sys.exit(main())
