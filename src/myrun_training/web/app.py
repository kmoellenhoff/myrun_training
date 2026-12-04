# SPDX-License-Identifier: EUPL-1.2
"""FastAPI-Anwendung: REST (/api), WebSocket (/ws), statische Oberfläche (/).

Kein Zugriffsschutz (Entscheidung 28.11.2026): nur im vertrauenswürdigen Heimnetz betreiben."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config import Config, normalize_origin
from ..errors import (CommandNotAllowed, CommandRejected, InclineNotAllowed, MyRunError, NotConnected,
                      StartNotAllowed)
from ..engine import EngineError
from .. import sdnotify
from .api import router, sim_router
from .strava_api import router as strava_router
from .devsim import router as devsim_router     # VORÜBERGEHEND (Entwicklung) – wird entfernt
from .trainer_api import router as trainer_router, sim_router as trainer_sim_router
from .state import TICK_S, AppState, put_drop_oldest

log = logging.getLogger("myrun_training.web")

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATE_ERRORS = (EngineError, NotConnected, StartNotAllowed, InclineNotAllowed, CommandNotAllowed, CommandRejected)
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
WS_SEND_TIMEOUT_S = 5.0


def error_status(e: MyRunError) -> int:
    if getattr(e, "http_status", None):
        return e.http_status
    if isinstance(e, STATE_ERRORS):
        return 409
    msg = str(e)
    if "nicht gefunden" in msg:
        return 404
    if "existiert bereits" in msg:
        return 409
    return 400


def same_origin(origin: str | None, host: str | None, allowed: frozenset[str] = frozenset()) -> bool:
    """True bei fehlendem Origin, gleicher Herkunft (Host-Header) oder exakt erlaubter Origin (normalisiert)."""
    if origin is None:
        return True         # curl, Skripte, gleiche Herkunft ohne Origin-Header
    if bool(host) and urlsplit(origin).netloc == host:
        return True
    return bool(allowed) and normalize_origin(origin) in allowed


def create_app(config: Config, sim: bool = False, time_scale: float | None = None,
               sim_running: bool = False) -> FastAPI:
    allowed_origins = frozenset(o for o in map(normalize_origin, config.web.allowed_origins) if o)
    state = AppState(config, sim=sim, time_scale=time_scale, sim_running=sim_running)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        state.startup()
        sdnotify.notify("READY=1")
        wd = asyncio.get_running_loop().create_task(sdnotify.watchdog_loop())
        try:
            yield
        finally:
            sdnotify.notify("STOPPING=1")
            await state.shutdown()
            wd.cancel()

    app = FastAPI(title="myrun_training", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.app_state = state

    # ---- Fehler (deutsche Meldungen als {"detail": ...})
    @app.exception_handler(MyRunError)
    async def _myrun_error(_r: Request, e: MyRunError):
        return JSONResponse({"detail": str(e)}, status_code=error_status(e))

    @app.exception_handler(RequestValidationError)
    async def _validation(_r: Request, e: RequestValidationError):
        return JSONResponse({"detail": "Ungültige Eingabe: " + "; ".join(
            f"{'.'.join(str(x) for x in er['loc'][1:])}: {er['msg']}" for er in e.errors())}, status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_r: Request, e: StarletteHTTPException):
        detail = e.detail if isinstance(e.detail, str) else "Fehler"
        if e.status_code == 404 and detail == "Not Found":
            detail = "Nicht gefunden"
        elif e.status_code == 405:
            detail = "Methode nicht erlaubt"
        return JSONResponse({"detail": detail}, status_code=e.status_code, headers=getattr(e, "headers", None))

    @app.exception_handler(Exception)
    async def _unexpected(_r: Request, e: Exception):
        log.exception("Unerwarteter Fehler in der API")
        return JSONResponse({"detail": f"Interner Fehler: {type(e).__name__}"}, status_code=500)

    # ---- Schutz gegen fremde Webseiten im Browser (Cross-Site-Anfragen); Not-STOP bleibt immer erlaubt
    @app.middleware("http")
    async def _origin_check(request: Request, call_next):
        if (request.method not in SAFE_METHODS and request.url.path != "/api/stop"
                and not same_origin(request.headers.get("origin"), request.headers.get("host"), allowed_origins)):
            return JSONResponse({"detail": "Anfrage von fremder Herkunft abgelehnt"}, status_code=403)
        return await call_next(request)

    # Antworten rund um Garmin und FIT nie zwischenspeichern (Token-Status, Anmeldung, Upload)
    @app.middleware("http")
    async def _no_store(request: Request, call_next):
        resp = await call_next(request)
        path = request.url.path
        if path.startswith("/api/") and ("/garmin" in path or "/strava" in path or path.endswith(("/upload", "/fit"))
                                         or path.endswith((".fit", ".png"))):
            resp.headers["Cache-Control"] = "no-store"
        elif not path.startswith("/api/") and "cache-control" not in resp.headers:
            # Oberfläche (HTML/JS/CSS/Bilder): immer beim Pi nachfragen (ETag → meist 304). Ohne diese Angabe hielten
            # Browser JS-Module nach einem Update heuristisch weiter für frisch – alte und neue Module gemischt
            # („does not provide an export named …“).
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    app.include_router(router)
    app.include_router(strava_router)
    app.include_router(trainer_router)
    app.include_router(devsim_router)       # VORÜBERGEHEND (Entwicklung) – wird entfernt
    if sim:
        app.include_router(sim_router)      # Test-Endpunkte nur im Simulator (sonst 404)
        app.include_router(trainer_sim_router)

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        if not same_origin(ws.headers.get("origin"), ws.headers.get("host"), allowed_origins):
            await ws.close(code=1008)
            return
        await ws.accept()
        q = state.add_client()
        try:
            await ws_session(ws, state, q)
        except (WebSocketDisconnect, RuntimeError, asyncio.TimeoutError):
            pass
        except Exception:       # noqa: BLE001
            log.debug("WebSocket beendet", exc_info=True)
        finally:
            state.remove_client(q)

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


async def ws_session(ws: WebSocket, state: AppState, q: asyncio.Queue) -> None:
    async def send(msg: dict) -> None:
        await asyncio.wait_for(ws.send_json(msg), WS_SEND_TIMEOUT_S)     # träge Clients werden getrennt

    async def receiver() -> None:
        while True:
            data = await ws.receive_json()
            if isinstance(data, dict) and data.get("type") == "ping":
                put_drop_oldest(q, {"type": "pong"})
            # alle anderen Nachrichten werden ignoriert: Befehle gibt es nur über REST

    await send({"type": "snapshot", "data": state.snapshot()})
    rx = asyncio.get_running_loop().create_task(receiver())
    try:
        while True:
            getter = asyncio.ensure_future(q.get())
            done, _ = await asyncio.wait({getter, rx}, timeout=TICK_S, return_when=asyncio.FIRST_COMPLETED)
            if rx in done:
                getter.cancel()
                rx.result()     # Trennen/Fehler weiterreichen
                return
            if getter in done:
                await send(getter.result())
            else:
                getter.cancel()
                await send({"type": "snapshot", "data": state.snapshot()})
    finally:
        rx.cancel()
