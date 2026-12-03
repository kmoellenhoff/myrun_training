# SPDX-License-Identifier: EUPL-1.2
"""Explizite Geräteauswahl und Diagnose für die Rolle."""
import asyncio
import math
import re

from fastapi import APIRouter, HTTPException, Request

from .api import body_json

router = APIRouter(prefix="/api/trainer")
sim_router = APIRouter(prefix="/api/sim/trainer")
ADDRESS = re.compile(r"^[0-9A-Za-z:_.\-]{1,64}$")


def service(request):
    return request.app.state.app_state.trainer_service


@router.get("")
async def status(request: Request):
    return service(request).status()


@router.post("/scan")
async def scan(request: Request, timeout: float = 10):
    st = request.app.state.app_state
    svc = service(request)
    if st.engine_busy():
        raise HTTPException(409, "Während eines Trainings ist keine Suche möglich")
    if svc.scanning:
        raise HTTPException(409, "Suche läuft bereits")
    if not math.isfinite(timeout):
        raise HTTPException(400, "Ungültige Suchdauer")
    svc.scanning = True
    try:
        return await asyncio.wait_for(svc.scan(min(15, max(3, timeout))), 35)
    except Exception as e:
        raise HTTPException(503, f"Suche fehlgeschlagen: {e or type(e).__name__}") from e
    finally:
        svc.scanning = False


@router.put("/known")
async def known(request: Request):
    data = await body_json(request)
    address, name = data.get("address"), data.get("name", "")
    if not isinstance(address, str) or not ADDRESS.fullmatch(address) or not isinstance(name, str) or len(name) > 128:
        raise HTTPException(400, "Ungültige Adresse oder ungültiger Name")
    svc = service(request)
    async with svc._lock:
        if svc.trainer is not None and svc.trainer.connected:
            raise HTTPException(409, "Rolle zuerst trennen")
        svc.store.save(address, name)
        return svc.status()


@router.delete("/known")
async def forget(request: Request):
    svc = service(request)
    async with svc._lock:
        if svc.trainer is not None and svc.trainer.connected:
            raise HTTPException(409, "Rolle zuerst trennen")
        svc.store.forget()
        return svc.status()


@router.post("/connect")
async def connect(request: Request):
    st = request.app.state.app_state
    async with st.lock:
        if st.engine_busy() and getattr(st.engine, "sport", "run") != "bike":
            raise HTTPException(409, "Während eines Lauftrainings nicht verbinden")
        svc = service(request)
        try:
            await svc.connect()
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except Exception as e:
            raise HTTPException(503, f"Rolle nicht verbunden: {e or type(e).__name__}") from e
        svc.arm_prestart()
        return svc.status()


@router.post("/disconnect")
async def disconnect(request: Request):
    st = request.app.state.app_state
    if st.engine_busy() and getattr(st.engine, "sport", "run") == "bike":
        raise HTTPException(409, "Während eines Radtrainings nicht trennen")
    svc = service(request)
    await svc.disconnect()
    return svc.status()


@sim_router.post("/console")
async def console(request: Request):
    data = await body_json(request)
    values = {}
    for key, maximum in (("power_w", 3000), ("cadence_rpm", 300), ("speed_kmh", 150)):
        if key in data:
            value = data[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= maximum:
                raise HTTPException(400, f"Ungültiger Wert für {key}")
            values[key] = value
    service(request)._sim_device().set_measurements(**values)
    return service(request).status()
