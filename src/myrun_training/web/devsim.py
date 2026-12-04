# SPDX-License-Identifier: EUPL-1.2
"""VORÜBERGEHEND (Entwicklung) – wird entfernt: Simulator-Schalter der Oberfläche.

Umschalten geschieht per Neustart des Dienstes: Die Merker-Datei `<data_dir>/dev-sim` (Rechte 600) lässt `serve`
im Simulator-Modus starten. Nach dem Schreiben der Antwort setzt der Dienst should_exit am uvicorn-Server (geordnetes
Herunterfahren über uvicorn/Lifespan), `cmd_serve` endet dann mit Exit-Code 75 und systemd (`Restart=on-failure`)
startet neu. Keine Änderung an Laufband-Befehlen, SafetyGuard oder Grenzen."""

from __future__ import annotations

import asyncio
import os
import signal
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse

from ..config import Config, resolve_paths
from .api import S, body_json, err

MARKER_NAME = "dev-sim"
RESTART_DELAY_S = 0.5
RC_RESTART = 75         # EX_TEMPFAIL: systemd (Restart=on-failure) startet den Dienst neu

router = APIRouter(prefix="/api")


def marker_path(data_dir: Path) -> Path:
    return Path(data_dir) / MARKER_NAME


def marker_exists(cfg: Config) -> bool:
    try:
        return marker_path(resolve_paths(cfg)["data"]).exists()
    except OSError:
        return False


def write_marker(data_dir: Path) -> None:
    """Atomar mit Rechten 600 schreiben."""
    path = marker_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("Simulator-Modus fuer den naechsten Start (VORUEBERGEHEND, Entwicklung)\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def remove_marker(data_dir: Path) -> None:
    marker_path(data_dir).unlink(missing_ok=True)


def request_shutdown(app) -> None:
    """Geordnetes Herunterfahren über uvicorn (should_exit); `cmd_serve` gibt danach 75 zurück. Kein SIGTERM: uvicorn
    löst das Signal nach dem Herunterfahren erneut aus, der Prozess endete mit 143 und systemd startete nicht neu."""
    server = getattr(app.state, "uvicorn_server", None)
    if server is not None:
        server.should_exit = True
    else:       # nicht über cmd_serve gestartet: Signal als Notbehelf
        os.kill(os.getpid(), signal.SIGTERM)


def _data_dir(st) -> Path:
    return resolve_paths(st.config)["data"]


def _block_reason(st) -> str | None:
    """Sperre nur bei aktivem Training mit echter Hardware (Entscheidung des Nutzers 04.12.2026). Den Simulator
    abschalten geht immer; ein laufendes Simulator-Training beendet der Neustart (STOP, Lauf wird gespeichert)."""
    if not st.sim and st.engine_busy():
        return "Ein Training mit echter Hardware ist aktiv: Umschalten erst nach dem Training"
    return None


def _warning(st) -> str | None:
    """Hinweis ohne Sperre: Band läuft (nur beobachtet) bzw. Zustand unbekannt, oder ein Simulator-Training läuft."""
    if st.sim:
        return "Ein laufendes Simulator-Training wird beendet (gespeichert)" if st.engine_busy() else None
    return st.band_observed_running()


def _status(request: Request) -> dict:
    st = S(request)
    forced = bool(getattr(request.app.state, "devsim_forced", False))
    reason = _block_reason(st)
    if reason is None and forced:
        reason = "per --sim erzwungen (systemd-Override)"
    return {"sim": bool(st.sim), "forced_by_cli": forced, "switchable": reason is None, "reason": reason,
            "warning": _warning(st)}


@router.get("/dev/sim")
async def dev_sim_get(request: Request):
    return _status(request)


@router.post("/dev/sim")
async def dev_sim_set(request: Request, background: BackgroundTasks):
    data = await body_json(request)
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        raise err(400, "enabled: true/false erwartet")
    if data.get("confirm") is not True:
        raise err(400, "Bestätigung fehlt (confirm: true)")
    st = S(request)
    forced = bool(getattr(request.app.state, "devsim_forced", False))
    if enabled == bool(st.sim):
        return {"restarting": False, "sim": bool(st.sim)}
    if forced:
        raise err(409, "Der Simulator ist per --sim erzwungen (systemd-Override) und kann hier nicht abgeschaltet werden")
    reason = _block_reason(st)
    if reason:
        raise err(409, reason)
    try:
        if enabled:
            write_marker(_data_dir(st))
        else:
            remove_marker(_data_dir(st))
    except OSError as e:
        raise err(500, f"Merker-Datei nicht änderbar: {type(e).__name__}") from e
    request.app.state.devsim_restart = True
    kill = getattr(request.app.state, "devsim_kill", None) or (lambda: request_shutdown(request.app))
    delay = float(getattr(request.app.state, "devsim_delay", RESTART_DELAY_S))

    async def _restart_later() -> None:
        await asyncio.sleep(delay)
        kill()

    background.add_task(_restart_later)
    return JSONResponse({"restarting": True, "sim": enabled}, status_code=202, background=background)
