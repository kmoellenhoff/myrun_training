# SPDX-License-Identifier: EUPL-1.2
"""REST-Endpunkte der Strava-Nachbearbeitung (siehe docs/STRAVA.md). Nie Client-Secret oder Tokens in Antworten."""

from __future__ import annotations

import asyncio
import html
import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..config import normalize_origin
from ..strava import StravaError
from .api import S, body_json, err, user_busy

log = logging.getLogger("myrun_training.web")

router = APIRouter(prefix="/api")


def _page(status: int, text: str) -> HTMLResponse:
    """Kleine Seite für den Browser nach dem Strava-Callback (nur bei Fehlern; keine Skripte)."""
    body = ("<!doctype html><html lang=\"de\"><meta charset=\"utf-8\"><title>Strava</title>"
            f"<p>{html.escape(text)}</p><p><a href=\"/#/nutzer\">Zurück zur Oberfläche</a></p></html>")
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _origin_of(request: Request, data: dict) -> str:
    """Herkunft der Oberfläche für die Rücksprungadresse: aus dem Body, aber nur wenn sie zum Host-Header passt oder
    ausdrücklich erlaubt ist (kein beliebiger Weiterleitungsempfänger für den Code)."""
    raw = data.get("origin")
    origin = normalize_origin(raw) if isinstance(raw, str) else None
    if origin is None:
        raise err(400, "origin: Herkunft der Oberfläche erwartet (z. B. http://192.168.1.33:8080)")
    allowed = {o for o in map(normalize_origin, S(request).config.web.allowed_origins) if o}
    host = request.headers.get("host")
    if not ((host and urlsplit(origin).netloc == host) or origin in allowed):
        raise err(400, "origin passt nicht zur geöffneten Adresse")
    return origin


@router.get("/strava/app")
async def strava_app_get(request: Request):
    return await asyncio.to_thread(S(request).strava.app_status)


@router.put("/strava/app")
async def strava_app_put(request: Request):
    """Client-ID und Client-Secret der Strava-API-App ablegen. Antwort nur {configured, source}."""
    st = S(request)
    data = await body_json(request)
    cid, secret = data.get("client_id"), data.get("client_secret")
    del data
    return await asyncio.to_thread(st.strava.save_app, cid, secret)


@router.delete("/strava/app")
async def strava_app_delete(request: Request):
    return await asyncio.to_thread(S(request).strava.delete_app)


@router.get("/users/{user_id}/strava")
async def strava_get(request: Request, user_id: str):
    return await asyncio.to_thread(S(request).strava.status, user_id)


@router.put("/users/{user_id}/strava")
async def strava_put(request: Request, user_id: str):
    st = S(request)
    data = await body_json(request)
    u = st.users.get(user_id)
    if user_busy(st, user_id):
        raise err(409, "Das Profil kann während des Trainings nicht geändert werden")
    if "post_enabled" in data:
        if not isinstance(data["post_enabled"], bool):
            raise err(400, "post_enabled: true/false erwartet")
        u.strava.post_enabled = data["post_enabled"]
        st.users.save(u)
    return await asyncio.to_thread(st.strava.status, user_id)


@router.post("/users/{user_id}/strava/connect")
async def strava_connect(request: Request, user_id: str):
    """Autorisierungs-Adresse für „Mit Strava verbinden“ (Weiterleitung macht die Oberfläche)."""
    st = S(request)
    data = await body_json(request)
    origin = _origin_of(request, data)
    return await asyncio.to_thread(st.strava.begin_connect, user_id, origin)


@router.get("/strava/callback")
async def strava_callback(request: Request):
    """Ziel der Weiterleitung von Strava (GET). `state` wird streng geprüft (einmalig, ablaufend, an den Nutzer
    gebunden); bei Fehlern 400 ohne Details zum Code."""
    st = S(request)
    q = request.query_params
    state = q.get("state")
    try:
        if q.get("error"):
            await asyncio.to_thread(st.strava.cancel_connect, state)
            return RedirectResponse("/?strava=denied#/nutzer", status_code=302, headers={"Cache-Control": "no-store"})
        await asyncio.to_thread(st.strava.finish_connect, state, q.get("code"), q.get("scope"))
    except StravaError as e:
        status = e.http_status if e.http_status in (400, 429, 502) else 400
        return _page(status, str(e))
    return RedirectResponse("/?strava=ok#/nutzer", status_code=302,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.delete("/users/{user_id}/strava")
async def strava_disconnect(request: Request, user_id: str):
    st = S(request)
    await asyncio.to_thread(st.strava.disconnect, user_id)
    return await asyncio.to_thread(st.strava.status, user_id)


@router.post("/history/{user_id}/{run_id}/strava", status_code=202)
async def history_strava(request: Request, user_id: str, run_id: str):
    """„Bei Strava nachbessern“ (Hintergrund; Status in summary.json unter `strava`)."""
    st = S(request)
    return {"strava": await asyncio.to_thread(st.strava.schedule_post, user_id, run_id)}
