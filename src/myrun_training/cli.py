# SPDX-License-Identifier: EUPL-1.2
"""Kommandozeile: myrun-training scan | status | console | run (auch mit --sim ohne Laufband).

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
import logging
import select
import signal
import sys
import threading
from datetime import datetime

from . import __version__
from .ble import protocol as P
from .ble.sim_device import SimulatedMyRunDevice, sim_client_factory
from .ble.treadmill import MyRunTreadmill, PrepareReport, Telemetry, TreadmillEvent
from .config import Config, load_config, resolve_paths
from .errors import (CommandNotAllowed, CommandRejected, ConfigError, InclineNotAllowed, LimitViolation,
                     MyRunError, NotConnected, StartNotAllowed)
from .safety import SafetyGuard, de
from .users import (REFERENCE_KEYS, REFERENCE_NAMES, UserProfile, UserStore, format_pace, parse_pace,
                    speed_to_pace)
from .workouts.library import WorkoutLibrary
from .workouts.model import resolve, summary

RC_OK, RC_DECLINED, RC_ARGS, RC_INTERNAL, RC_START, RC_FAULT, RC_STOP, RC_INT = 0, 1, 2, 3, 4, 5, 6, 130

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
    if lim.phase0_locked:
        s += (f"\nPhase-0-Sperre AKTIV: Tempo höchstens {de(lim.max_speed_kmh)} km/h, "
              "bis der BLE-Abbruchtest ausgewertet ist.")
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
        self.sim: SimulatedMyRunDevice | None = None
        self.guard = SafetyGuard(cfg.limits)
        tcfg = dataclasses.replace(cfg.treadmill)
        if getattr(args, "address", None):
            tcfg.address = args.address
        time_scale = 1.0
        factory = None
        if args.sim:
            time_scale = args.time_scale if args.time_scale is not None else cfg.simulator.time_scale
            tcfg.byte_delay = args.byte_delay if args.byte_delay is not None else 0.0
            self.sim = SimulatedMyRunDevice(time_scale=time_scale)
            factory = sim_client_factory(self.sim)
        elif args.byte_delay is not None:
            tcfg.byte_delay = args.byte_delay
        self.tm = MyRunTreadmill(tcfg, self.guard, client_factory=factory, time_scale=time_scale)
        self.events: list[TreadmillEvent] = []
        self.interrupted = asyncio.Event()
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
            asyncio.get_running_loop().add_signal_handler(signal.SIGINT, self.interrupted.set)
        except (NotImplementedError, RuntimeError):
            pass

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
                out("Keine Verbindung - STOP nicht möglich!")
                ok = False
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
  +  /  -        Tempo um 0,1 km/h erhöhen / senken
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
            res = await tm.set_speed(round(cur + (0.1 if name == "+" else -0.1), 2))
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
    from pathlib import Path
    return Path(__file__).resolve().parents[2] / "workouts"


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
                               max_speed_kmh=args.max_speed, max_incline_pct=args.max_incline, hr_max=args.hr_max)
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
        out(f"Garmin-Upload: {'ein' if u.garmin.upload_enabled else 'aus'}"
            f"{' (Gerät ' + u.garmin.device + ')' if u.garmin.device else ''}")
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
                line += f" | ca. {fmt_duration(r['est_duration_s'])} min, {de(r['est_distance_m'] / 1000, 2)} km"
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
        w, warns = lib.import_zwo_file(args.file, overwrite=args.overwrite, allow_non_run=args.allow_non_run)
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
    ua.add_argument("--overwrite", action="store_true", help="vorhandenen Nutzer ersetzen")
    ush = usub.add_parser("show", help="Nutzer anzeigen")
    ush.add_argument("id")
    ud = usub.add_parser("delete", help="Nutzer löschen")
    ud.add_argument("id")
    ud.add_argument("--yes", action="store_true", help="ohne Rückfrage löschen")
    wk = sub.add_parser("workouts", help="Workouts (list, show, import, export)")
    wsub = wk.add_subparsers(dest="action", required=True)
    wl = wsub.add_parser("list", help="Bibliothek auflisten")
    wl.add_argument("--user", help="Nutzer-ID (für geschätzte Dauer/Distanz)")
    ws = wsub.add_parser("show", help="aufgelöste Schritte für einen Nutzer anzeigen")
    ws.add_argument("id")
    ws.add_argument("--user", required=True, help="Nutzer-ID")
    wi = wsub.add_parser("import", help="ZWO-Datei importieren")
    wi.add_argument("file")
    wi.add_argument("--overwrite", action="store_true", help="vorhandenes Workout ersetzen")
    wi.add_argument("--allow-non-run", action="store_true", help="auch Nicht-Lauf-Dateien (z. B. Rad) importieren")
    we = wsub.add_parser("export", help="als ZWO exportieren")
    we.add_argument("id")
    we.add_argument("--user", help="Nutzer-ID (nötig bei absoluten Tempi/Distanzsegmenten)")
    we.add_argument("-o", "--output", help="Zieldatei (sonst Standardausgabe)")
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
    if args.command in ("users", "workouts"):
        try:
            return {"users": cmd_users, "workouts": cmd_workouts}[args.command](args, cfg)
        except MyRunError as e:
            out(f"Fehler: {e}")
            return RC_ARGS
    handler = {"scan": cmd_scan, "status": cmd_status, "console": cmd_console, "run": cmd_run}[args.command]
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
