# SPDX-License-Identifier: EUPL-1.2
"""REST-API unter /api. Alle Tempo-/Steigungsbefehle laufen über Engine, Laufband-Schicht und SafetyGuard."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import json
import logging
import math
import re
import time
from datetime import date
from hashlib import sha256
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

from .. import __version__, sports
from ..courses import archipelago as archipelago_mod
from ..courses import catalog as catalog3d
from ..courses.course3d import Course3DError
from ..courses.network import RouteChoiceError
from ..virtual_course import list_courses, load_course
from ..engine import EngineError
from ..engine.runner import (ACTIVE, COURSE_WALK_ID, GHOST_MODES, GHOST_PACE_MAX_S, GHOST_PACE_MIN_S, STATE_TEXT, ConfirmRequired, EngineState)
from ..fit.garmin import list_devices, packages_status, resolve_device
from ..history import RUN_ID_RE, ghost_course_key
from ..photos import PhotoError, MAX_PHOTO_BYTES, photo_path, read_manifest
from ..safety import effective_limits
from ..users import (BOT_LEVELS, REFERENCE_KEYS, GarminSettings, HrSensorSettings, UserError, UserProfile, format_pace,
                     parse_pace, pace_to_speed_kmh)
from ..workouts.fit import import_fit
from ..workouts.intervals import CalendarError, read_api_key, running_events
from ..workouts.library import parse_workout
from ..workouts.model import FORMAT, VERSION, Segment, Workout, WorkoutError, profile_points, resolve, slugify, summary
from ..workouts.zwo import MAX_BYTES
from . import sysupdate
from .state import AppState, limits_dict

log = logging.getLogger("myrun_training.web")

router = APIRouter(prefix="/api")

SAFETY_NOTICE = ("Der Not-Stopp-Schlüssel ist die eigentliche Sicherung - in Reichweite halten. Ein Software-STOP "
                 "ersetzt nie den physischen Stopp. Niemand steht ungesichert auf dem Band.")
MAX_JSON_BYTES = 1_000_000
MAX_DELTA_KMH = 5.0
MAX_DELTA_PCT = 5.0
MAX_SPEED_DELTA_PCT = 20.0
HR_ADDRESS_RE = re.compile(r"^[0-9A-Za-z:_.\-]{1,64}$")
HR_SCAN_MIN_S, HR_SCAN_MAX_S, HR_SCAN_DEFAULT_S = 3.0, 15.0, 10.0


def S(request: Request) -> AppState:
    return request.app.state.app_state


def err(status: int, detail: str) -> HTTPException:
    return HTTPException(status_code=status, detail=detail)


async def body_json(request: Request) -> dict:
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype != "application/json":
        raise err(400, "Content-Type application/json erforderlich")
    raw = await request.body()
    if len(raw) > MAX_JSON_BYTES:
        raise err(413, "Anfrage zu groß")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise err(400, f"Ungültiges JSON: {e}") from e
    if not isinstance(data, dict):
        raise err(400, "JSON-Objekt erwartet")
    return data


def finite(data: dict, key: str, limit: float) -> float | None:
    v = data.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise err(400, f"{key}: Zahl erwartet")
    if abs(v) > limit:
        raise err(400, f"{key}: höchstens ±{limit:g} je Befehl erlaubt")
    return float(v)


# --------------------------------------------------------------------------- Info
@router.get("/info")
async def info(request: Request):
    st = S(request)
    c = st.config.limits
    return {"version": __version__, "sim": st.sim, "time_scale": st.time_scale,
            "limits": limits_dict(st.guard.limits),
            "config_limits": {"max_speed_kmh": c.max_speed_kmh, "max_incline_pct": c.max_incline_pct},
            "safety_notice": SAFETY_NOTICE}


@router.get("/sports")
async def sports_list():
    return sports.list_sports()


# --------------------------------------------------------------------------- Software-Update
def update_overview(st: AppState) -> dict:
    return sysupdate.overview(st.config.data_path, st.sim, st.engine_busy(), __version__)


@router.get("/system/update")
async def system_update_get(request: Request):
    st = S(request)
    return await asyncio.to_thread(update_overview, st)


async def request_update(st: AppState, action: str) -> JSONResponse:
    """Legt die Anforderungsdatei an. Der Webdienst führt nichts aus: die root-Unit myrun-update.service entscheidet."""
    data_dir = st.config.data_path
    async with st.lock:
        reason = sysupdate.unavailable_reason(st.sim)
        if reason:
            raise err(409, sysupdate.REASON_TEXT[reason])
        if action == "update":
            if st.engine_busy():
                raise err(409, "Update nicht möglich: ein Training ist aktiv")
            if st.tm.connected and st.tm.believed_running():
                raise err(409, "Update nicht möglich: das Band läuft – erst stoppen")
        ov = await asyncio.to_thread(update_overview, st)
        if ov["running"]:
            raise err(409, "Es läuft bereits ein Update oder eine Prüfung")
        if ov["request_pending"]:
            await asyncio.to_thread(sysupdate.clear_request, data_dir)     # unbearbeitete, hängende Anforderung ersetzen
        try:
            await asyncio.to_thread(sysupdate.write_request, data_dir, action)
        except OSError as e:
            log.warning("Update-Anforderung nicht geschrieben: %s", e)
            raise err(500, "Anforderung konnte nicht geschrieben werden (Rechte im Datenverzeichnis?)") from e
    log.info("Software-Update angefordert: %s", action)
    return JSONResponse(await asyncio.to_thread(update_overview, st), status_code=202)


@router.post("/system/update/check")
async def system_update_check(request: Request):
    return await request_update(S(request), "check")


@router.post("/system/update")
async def system_update_run(request: Request):
    data = await body_json(request)
    if data.get("confirm") is not True:
        raise err(400, "Bestätigung fehlt: {\"confirm\": true} senden")
    return await request_update(S(request), "update")


# --------------------------------------------------------------------------- Nutzer
def user_json(u: UserProfile) -> dict:
    d = u.to_dict()
    d["ref_paces"] = {k: format_pace(v) for k, v in u.ref_paces_s_per_km.items()}
    d["ref_speeds_kmh"] = {k: round(pace_to_speed_kmh(v), 2) for k, v in u.ref_paces_s_per_km.items()}
    return d


def user_from_body(data: dict, user_id: str | None = None) -> UserProfile:
    d = dict(data)
    if user_id is not None:
        if d.get("id", user_id) != user_id:
            raise err(400, "Die ID im Body passt nicht zur ID in der URL")
        d["id"] = user_id
    paces: dict[str, float] = {}
    if "ref_paces" in d:
        txt = d.pop("ref_paces")
        if not isinstance(txt, dict):
            raise err(400, "ref_paces muss ein Objekt sein, z. B. {\"10k\": \"6:00\"}")
        for k, v in txt.items():
            paces[k] = parse_pace(v)
    nums = d.get("ref_paces_s_per_km")
    if nums is not None:
        if not isinstance(nums, dict):
            raise err(400, "ref_paces_s_per_km muss ein Objekt sein")
        for k, v in nums.items():
            paces.setdefault(k, v)
    d["ref_paces_s_per_km"] = paces
    for k in ("ref_speeds_kmh",):
        d.pop(k, None)
    return UserProfile.from_dict(d)


@router.get("/users")
async def users_list(request: Request):
    return [{"id": u.id, "name": u.name, "avatar": u.avatar,
             "ref_paces": {k: format_pace(v) for k, v in u.ref_paces_s_per_km.items()},
             "max_speed_kmh": u.max_speed_kmh, "max_incline_pct": u.max_incline_pct,
             "ftp_w": u.ftp_w, "weight_kg": u.weight_kg,
             "hr_sensor": {"paired": bool(u.hr_sensor.address), "name": u.hr_sensor.name}}
            for u in S(request).users.list()]


@router.post("/users", status_code=201)
async def users_create(request: Request):
    st = S(request)
    u = user_from_body(await body_json(request))
    if st.users.exists(u.id):
        raise err(409, f"Nutzer „{u.id}“ existiert bereits")
    st.users.save(u)
    return user_json(u)


@router.get("/users/{user_id}")
async def users_get(request: Request, user_id: str):
    return user_json(S(request).users.get(user_id))


@router.put("/users/{user_id}")
async def users_put(request: Request, user_id: str):
    st = S(request)
    data = await body_json(request)
    current = st.users.get(user_id)       # 404, wenn unbekannt
    data.setdefault("avatar", current.avatar)    # ältere Clients senden die Figur nicht
    data.setdefault("photos", current.to_dict()["photos"])  # ältere Clients senden keine Fotoeinstellungen
    data.setdefault("auto_3d_on_start", current.auto_3d_on_start)   # ältere Clients kennen die Einstellung nicht
    data.setdefault("bots", current.bots)                           # ältere Clients kennen die Einstellung nicht
    data.setdefault("auto_lap", current.to_dict()["auto_lap"])      # ältere Clients kennen Auto-Lap nicht
    data.setdefault("strava", current.to_dict()["strava"])          # ältere Clients kennen den Strava-Schalter nicht
    u = user_from_body(data, user_id)
    if st.engine_busy() and st.engine.user is not None and st.engine.user.id == user_id:
        raise err(409, "Das Profil kann während des Trainings nicht geändert werden")
    st.users.save(u)
    eng_user = st.engine.user if st.engine is not None else None
    if eng_user is not None and eng_user.id == user_id:
        # Reine Anzeige-Einstellung: gilt sofort auch für ein bereits geladenes Training (sonst erst beim nächsten Laden).
        eng_user.auto_3d_on_start = u.auto_3d_on_start
        eng_user.bots = u.bots
    return user_json(u)


@router.put("/users/{user_id}/bots")
async def users_put_bots(request: Request, user_id: str):
    """Mitläufer-Stufe ändern. Reine Anzeige (steuert nichts am Band), daher auch während des Trainings erlaubt."""
    st = S(request)
    data = await body_json(request)
    current = st.users.get(user_id)       # 404, wenn unbekannt
    level = data.get("level")
    if not isinstance(level, str) or level not in BOT_LEVELS:
        raise err(400, f"level: unbekannte Stufe (erlaubt: {', '.join(BOT_LEVELS)})")
    current.bots = level
    try:
        current.validate()
    except UserError as e:
        raise err(400, str(e))
    st.users.save(current)
    eng_user = st.engine.user if st.engine is not None else None
    if eng_user is not None and eng_user.id == user_id:
        eng_user.bots = level
    return {"id": user_id, "bots": level}


@router.delete("/users/{user_id}")
async def users_delete(request: Request, user_id: str):
    st = S(request)
    if st.engine_busy() and st.engine.user is not None and st.engine.user.id == user_id:
        raise err(409, "Der Nutzer trainiert gerade und kann nicht gelöscht werden")
    st.users.delete(user_id)
    return {"deleted": user_id}


# --------------------------------------------------------------------------- Virtuelle Kurse (fiktiv, offline)
@router.get("/courses")
async def courses_list():
    return [c.info() for c in list_courses()]


@router.get("/courses/{course_id}.gpx")
async def courses_gpx(course_id: str):
    c = load_course(course_id)
    return Response(c.to_gpx(), media_type="application/gpx+xml",
                    headers={"Content-Disposition": f'attachment; filename="{c.id}.gpx"'})


@router.get("/courses/{course_id}")
async def courses_get(course_id: str):
    return load_course(course_id).detail()


# --------------------------------------------------------------------------- 3D-Strecken (nur Daten, reine Anzeige)
COURSE3D_KINDS = ("island_fixed", "island_follow", "island_terrain", "workout_generated", "loop_adapted", "track_400")
KIND_COURSE_IDS = {"island_fixed": "klaus_island", "island_follow": "klaus_island_follow",
                   "island_terrain": "klaus_island", "track_400": "track_400"}
ISLAND_KINDS = ("island_fixed", "island_follow", "island_terrain")
ISLAND_MODE_COURSE_IDS = {"scenery": "klaus_island", "follow": "klaus_island_follow", "terrain": "klaus_island"}   # Klaus Island (Vorgabe)
# H16b: mehrere Inseln. Die Auswahl nennt optional `island` (Vorgabe Klaus Island: alte Auswahl und alte Läufe bleiben
# gültig); die Kurs-ID folgt aus Insel und Art (kind ~ Insel-Modus), siehe courses/catalog.py (ISLANDS).
KIND_ISLAND_MODES = {"island_fixed": "scenery", "island_follow": "follow", "island_terrain": "terrain"}


def island_course_id(kind: str, island: str | None = None, archipelago: bool = False) -> str:
    """Kurs-ID zu Insel (Vorgabe Klaus Island) und Art `island_fixed|island_follow|island_terrain`. H16a: mit `archipelago` der
    erweiterte Kurs mit Fähre (`<id>_archipel`)."""
    cid = catalog3d.ISLANDS[island or catalog3d.DEFAULT_ISLAND][KIND_ISLAND_MODES[kind]]
    return archipelago_mod.extended_id(cid) if archipelago else cid
LOOP_KM_MIN, LOOP_KM_MAX = 1.0, 50.0


def loop_generator():
    """Generator für `loop_adapted` (courses/adapt.py, Häppchen H3c) oder None, solange er fehlt."""
    try:
        from ..courses import adapt
    except ImportError:
        return None
    return getattr(adapt, "generate_adapted_course", None)


def generators_available() -> list[str]:
    return ["workout_generated"] + (["loop_adapted"] if loop_generator() is not None else [])


@router.get("/courses3d")
async def courses3d_list():
    try:
        courses = await asyncio.to_thread(catalog3d.list_courses)
    except Exception as e:      # noqa: BLE001
        log.exception("3D-Kurskatalog nicht verfügbar")
        raise err(500, f"3D-Kurse nicht verfügbar: {type(e).__name__}") from e
    try:        # H16a: Archipel (Startinseln mit Inselrouten und Archipel-Routen)
        archipelagos = [{"id": archipelago_mod.ARCHIPELAGO_ID, "name": archipelago_mod.ARCHIPELAGO_NAME,
                         "islands": await asyncio.to_thread(archipelago_mod.route_options, catalog3d.get_course)}]
    except Exception:       # noqa: BLE001 - ohne Archipel bleibt die Kursliste nutzbar
        log.exception("Archipel nicht verfügbar")
        archipelagos = []
    return {"courses": courses, "generators": generators_available(), "archipelagos": archipelagos}


@router.get("/courses3d/{course_id}")
async def courses3d_get(course_id: str):
    try:
        return await asyncio.to_thread(catalog3d.get_course, course_id)
    except Course3DError as e:
        raise err(404, "Unbekannter 3D-Kurs") from e


@router.get("/training/course3d")
async def training_course3d(request: Request):
    eng = S(request).engine
    if eng is None or eng.course3d is None:
        raise err(404, "Kein 3D-Kurs gewählt")
    return eng.course3d


@router.post("/training/route_choice")
async def training_route_choice(request: Request):
    """H11: Wahl an der nächsten Kreuzung des Wegenetzes {node_id, edge_id} (reine Anzeige, kein Befehl ans Laufband).
    400 bei ungültigen Angaben, 409 ohne Training/Wegenetz oder wenn es nicht die nächste Kreuzung ist."""
    st = S(request)
    data = await body_json(request)
    node_id, edge_id = data.get("node_id"), data.get("edge_id")
    for name, value in (("node_id", node_id), ("edge_id", edge_id)):
        if not isinstance(value, str) or not value or len(value) > 64:
            raise err(400, f"{name}: nichtleerer Text erwartet")
    eng = st.engine
    if eng is None or eng.course3d is None:
        raise err(409, "Kein 3D-Kurs gewählt")
    try:
        choice = eng.route_choice(node_id, edge_id)
    except EngineError as e:
        raise err(409, str(e)) from e
    except RouteChoiceError as e:
        raise err(409 if e.kind == "conflict" else 400, str(e)) from e
    return {"ok": True, "choice": choice}



@router.post("/training/turn_around")
async def training_turn_around(request: Request):
    """Wendet die Route ohne Laufbandbefehl; unmögliche Wendungen ergeben 409."""
    eng = S(request).engine
    if eng is None:
        raise err(409, "Kein Training geladen")
    try:
        turn = eng.turn_around()
    except (EngineError, RouteChoiceError) as e:
        raise err(409, str(e)) from e
    return {"ok": True, "turn": turn}


def parse_course3d_choice(data: dict) -> dict | None:
    """Prüft `course3d` aus dem Ladevorgang: {kind, loop_km?, island?, route_id?, terrain_strength_pct?}; None = keine Auswahl.
    `island` (H16b: klaus_island|vulkaninsel, Vorgabe Klaus Island) und `route_id` nur bei Insel-Kursen (die Prüfung gegen die
    Routen des Netzes macht `build_course3d`),
    `terrain_strength_pct` (0-100) nur bei `island_terrain`."""
    raw = data.get("course3d")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise err(400, "course3d: Objekt {kind, loop_km?} erwartet")
    kind = raw.get("kind")
    if kind not in COURSE3D_KINDS:
        raise err(400, "course3d.kind: " + ", ".join(COURSE3D_KINDS) + " erwartet")
    route_id, strength, island = raw.get("route_id"), raw.get("terrain_strength_pct"), raw.get("island")
    archipelago = raw.get("archipelago")        # H16a: Archipel-ID (Fähre zwischen den Inseln), nur bei Inselstrecken
    if archipelago is not None:
        if kind not in ISLAND_KINDS:
            raise err(400, "course3d.archipelago: nur bei Inselstrecken möglich")
        if archipelago != archipelago_mod.ARCHIPELAGO_ID:
            raise err(400, f"course3d.archipelago: {archipelago_mod.ARCHIPELAGO_ID} erwartet")
        if island is not None and island not in archipelago_mod.ISLANDS:
            raise err(400, "course3d.island: " + ", ".join(archipelago_mod.ISLANDS) + " erwartet")
    if island is not None:
        if kind not in ISLAND_KINDS:
            raise err(400, "course3d.island: nur bei Inselstrecken möglich")
        if not isinstance(island, str) or island not in catalog3d.ISLANDS:
            raise err(400, "course3d.island: " + ", ".join(catalog3d.ISLANDS) + " erwartet")
    if route_id is not None:
        if kind not in ISLAND_KINDS:
            raise err(400, "course3d.route_id: nur bei Inselstrecken möglich")
        if not isinstance(route_id, str) or not route_id or len(route_id) > 64:
            raise err(400, "course3d.route_id: nichtleerer Text erwartet")
    if strength is not None:
        if kind != "island_terrain":
            raise err(400, "course3d.terrain_strength_pct: nur bei island_terrain möglich")
        if (isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength)
                or not 0 <= strength <= 100):
            raise err(400, "course3d.terrain_strength_pct: Zahl von 0 bis 100 erwartet")
    loop_km = raw.get("loop_km")
    if kind in ISLAND_KINDS:
        out = {"kind": kind, "loop_km": None, "route_id": route_id}
        if island is not None and island != catalog3d.DEFAULT_ISLAND:
            out["island"] = island          # Klaus Island bleibt ohne Angabe (wie vor H16b)
        if archipelago is not None:
            out["archipelago"] = archipelago
        if kind == "island_terrain":
            out["terrain_strength_pct"] = 100.0 if strength is None else float(strength)
        return out
    if kind == "loop_adapted":
        if (isinstance(loop_km, bool) or not isinstance(loop_km, (int, float)) or not math.isfinite(loop_km)
                or not LOOP_KM_MIN <= loop_km <= LOOP_KM_MAX):
            raise err(400, f"course3d.loop_km: Zahl von {LOOP_KM_MIN:g} bis {LOOP_KM_MAX:g} erwartet")
        return {"kind": kind, "loop_km": float(loop_km)}
    return {"kind": kind, "loop_km": None}


def parse_ghost(data: dict) -> dict | None:
    """Prüft `ghost` aus dem Ladevorgang: {mode: off|best|last|pace, pace_s_per_km?, run_id?}; None = aus (Standard)."""
    raw = data.get("ghost")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise err(400, "ghost: Objekt {mode, pace_s_per_km?, run_id?} erwartet")
    mode = raw.get("mode", "off")
    if mode != "off" and mode not in GHOST_MODES:
        raise err(400, "ghost.mode: off, " + ", ".join(GHOST_MODES) + " erwartet")
    pace, run_id = raw.get("pace_s_per_km"), raw.get("run_id")
    if mode == "pace":
        if (isinstance(pace, bool) or not isinstance(pace, (int, float)) or not math.isfinite(pace)
                or not GHOST_PACE_MIN_S <= pace <= GHOST_PACE_MAX_S):
            raise err(400, f"ghost.pace_s_per_km: Zahl von {GHOST_PACE_MIN_S:g} bis {GHOST_PACE_MAX_S:g} (Sekunden je km) "
                           "erwartet")
    elif pace is not None:
        raise err(400, "ghost.pace_s_per_km: nur bei mode pace möglich")
    if run_id is not None:
        if mode not in ("best", "last"):
            raise err(400, "ghost.run_id: nur bei best oder last möglich")
        if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
            raise err(400, "ghost.run_id: gültige Lauf-ID erwartet")
    if mode == "off":
        return None
    return {"mode": mode, "pace_s_per_km": float(pace) if mode == "pace" else None, "run_id": run_id}


def _ghost_label(mode: str, run: dict) -> str:
    when = str(run.get("start") or "")[:10]
    pace = run.get("pace_s_per_km")
    text = "Bester Lauf" if mode == "best" else "Letzter Lauf"
    if when:
        text += f" {when[8:10]}.{when[5:7]}.{when[0:4]}"
    return text + (f" ({format_pace(pace)} min/km)" if pace else "")


def resolve_ghost(st: AppState, user: UserProfile, workout: Workout, ghost: dict, course3d: dict | None,
                  course: dict | None) -> tuple[dict | None, str | None]:
    """Wählt den Geist (blockierend, im Thread aufrufen): (Vorgabe für `engine.set_ghost` oder None, Hinweis). Kein passender
    früherer Lauf ist kein Fehler: Geist aus mit Hinweis."""
    if ghost["mode"] == "pace":
        pace = ghost["pace_s_per_km"]
        return {"mode": "pace", "pace_s_per_km": pace, "label": f"Pace {format_pace(pace)} min/km"}, None
    if course3d is None or course is None:
        return None, "Ohne 3D-Strecke gibt es keinen Vergleichslauf (nur feste Pace). Geist aus."
    key = ghost_course_key({**course3d, "id": course["id"]}, workout.id, sport=getattr(workout, "sport", "run"))
    run = None
    if ghost.get("run_id"):
        run = next((r for r in (st.history.ghost_candidates(user.id, key) + st.history.ghost_variants(user.id, key))
                    if r["run_id"] == ghost["run_id"]), None)
    else:
        run = st.history.ghost_pick(user.id, key, ghost["mode"])
    if run is None:
        return None, "Noch kein früherer Lauf auf dieser Strecke. Geist aus."
    try:
        series = st.history.ghost_series(user.id, run["run_id"])
        if len(series) < 2:
            raise ValueError("zu wenige Daten")
    except Exception:       # noqa: BLE001 - ohne lesbare Daten bleibt der Geist aus, das Training läuft normal
        log.warning("Geist: Zeitreihe des Laufs %s nicht lesbar", run["run_id"])
        return None, "Der frühere Lauf ist nicht lesbar. Geist aus."
    return {"mode": ghost["mode"], "label": _ghost_label(ghost["mode"], run), "series": series,
            "source_run_id": run["run_id"], "route_segments": run.get("route_segments")}, None


def build_course3d(choice: dict, user: UserProfile, workout: Workout) -> dict:
    """Erzeugt den Kurs zur Auswahl (einmal beim Laden). 409 bei fehlendem Generator, 500 bei Fehlern."""
    kind = choice["kind"]
    try:
        if kind in KIND_COURSE_IDS:
            arch = bool(choice.get("archipelago"))
            if arch:        # H16a: Kurse beider Inseln vorab erzeugen (die Engine liest sie später nur noch aus dem Zwischenspeicher)
                archipelago_mod.warm(catalog3d.get_course, {"island_follow": "follow"}.get(kind, "scenery"))
            course = catalog3d.get_course(island_course_id(kind, choice.get("island"), arch) if kind in ISLAND_KINDS
                                          else KIND_COURSE_IDS[kind])
            route_id = choice.get("route_id")
            allowed = {r["id"] for r in (course.get("network") or {}).get("routes", [])}
            if arch:
                allowed |= {r["id"] for r in archipelago_mod.archipelago_routes(
                    {i: catalog3d.get_course(archipelago_mod.extended_id(catalog3d.ISLANDS[i]["scenery"]))["network"]
                     for i in archipelago_mod.ISLANDS}) if r["start"] == course["archipelago"]["island"]}
            if route_id is not None and route_id not in allowed:
                raise err(400, "course3d.route_id: unbekannte Route")
            if kind == "island_terrain" and not course.get("network"):
                raise err(400, "course3d: der Modus „Insel steuert Steigung“ braucht ein Wegenetz")
            return course
        if kind == "workout_generated":
            from ..courses.generate import generate_workout_course
            return generate_workout_course(workout, user)
        gen = loop_generator()
        if gen is None:
            raise err(409, "Die an das Workout angepasste Runde ist noch nicht verfügbar")
        return gen(workout, user, loop_km=choice["loop_km"])
    except HTTPException:
        raise
    except Course3DError as e:
        raise err(400, f"3D-Strecke nicht möglich: {e}") from e
    except Exception as e:      # noqa: BLE001
        log.exception("3D-Strecke konnte nicht erzeugt werden")
        raise err(500, f"3D-Strecke nicht möglich: {type(e).__name__}") from e


# --------------------------------------------------------------------------- Garmin (nur Status und Token, nie Passwörter)
def serial_from_body(v) -> int | None:
    if v is None or v == "":
        return None
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v.strip())
    if isinstance(v, bool) or not isinstance(v, int):
        raise err(400, "serial_number: ganze Zahl oder leer erwartet")
    return v


@router.get("/garmin/devices")
async def garmin_devices(request: Request, show_all: bool = Query(False, alias="all")):
    """Wählbare Geräte aus Fit File Faker (Uhren zuerst); 503, wenn das Paket fehlt."""
    st = S(request)
    pk = packages_status()
    devices = await asyncio.to_thread(list_devices, st.config.data_path, show_all)
    return {"devices": devices, "packages": pk}


@router.get("/users/{user_id}/garmin")
async def garmin_get(request: Request, user_id: str):
    return await asyncio.to_thread(S(request).garmin.status, user_id)


@router.put("/users/{user_id}/garmin")
async def garmin_put(request: Request, user_id: str):
    st = S(request)
    data = await body_json(request)
    u = st.users.get(user_id)
    if user_busy(st, user_id):
        raise err(409, "Das Profil kann während des Trainings nicht geändert werden")
    g = GarminSettings(u.garmin.upload_enabled, u.garmin.device, u.garmin.serial_number, u.garmin.upload_images)
    if "upload_images" in data:
        if not isinstance(data["upload_images"], bool):
            raise err(400, "upload_images: true/false erwartet")
        g.upload_images = data["upload_images"]
    if "upload_enabled" in data:
        if not isinstance(data["upload_enabled"], bool):
            raise err(400, "upload_enabled: true/false erwartet")
        g.upload_enabled = data["upload_enabled"]
    if "device" in data:
        dev = data["device"]
        if dev is None:
            dev = ""
        if not isinstance(dev, str) or len(dev) > 64:
            raise err(400, "device: Text mit höchstens 64 Zeichen erwartet")
        dev = dev.strip()
        if dev:
            pk = packages_status()
            if pk["fit_file_faker"] and pk["python_ok"]:
                await asyncio.to_thread(resolve_device, st.config.data_path, dev)    # 400, wenn unbekannt
        g.device = dev
    if "serial_number" in data:
        g.serial_number = serial_from_body(data["serial_number"])
    u.garmin = g
    st.users.save(u)            # prüft Bereich der Seriennummer
    return await asyncio.to_thread(st.garmin.status, user_id)


@router.post("/users/{user_id}/garmin/login")
async def garmin_login(request: Request, user_id: str):
    """Passwort nur für diesen Vorgang im Speicher; Antwort: {state: ok|needs_mfa, mfa_id}."""
    st = S(request)
    data = await body_json(request)
    email, password = data.get("email"), data.get("password")
    del data
    res = await asyncio.to_thread(st.garmin.login, user_id, email, password)
    return res


@router.post("/users/{user_id}/garmin/mfa")
async def garmin_mfa(request: Request, user_id: str):
    st = S(request)
    data = await body_json(request)
    return await asyncio.to_thread(st.garmin.submit_mfa, user_id, data.get("mfa_id"), data.get("code"))


@router.delete("/users/{user_id}/garmin/login")
async def garmin_logout(request: Request, user_id: str):
    st = S(request)
    await asyncio.to_thread(st.garmin.logout, user_id)
    return await asyncio.to_thread(st.garmin.status, user_id)


# --------------------------------------------------------------------------- Herzfrequenz (nur Anzeige)
def user_busy(st: AppState, user_id: str) -> bool:
    return st.engine_busy() and st.engine.user is not None and st.engine.user.id == user_id


@router.get("/hr/scan")
async def hr_scan(request: Request, timeout: float = HR_SCAN_DEFAULT_S):
    st = S(request)
    if st.engine_busy():
        raise err(409, "Während eines Trainings wird nicht nach HF-Gurten gesucht (die Suche könnte die "
                       "Verbindung zum Laufband stören). Nach dem Training erneut versuchen.")
    if st.hr_scanning:
        raise err(409, "Es läuft bereits eine Suche nach HF-Gurten")
    if not math.isfinite(timeout):
        raise err(400, "timeout: Zahl erwartet")
    timeout = min(HR_SCAN_MAX_S, max(HR_SCAN_MIN_S, timeout))
    st.hr_scanning = True
    try:
        rows = await asyncio.wait_for(st.hr.scan(timeout), timeout + 20.0)
    except (asyncio.TimeoutError, TimeoutError) as e:
        raise err(504, "Suche nach HF-Gurten nicht rechtzeitig beendet") from e
    except Exception as e:      # noqa: BLE001
        log.warning("HF-Scan fehlgeschlagen: %s", e)
        raise err(503, f"Suche nach HF-Gurten fehlgeschlagen: {e or type(e).__name__}") from e
    finally:
        st.hr_scanning = False
    return rows


@router.get("/hr")
async def hr_get(request: Request):
    return S(request).hr_status()


@router.put("/users/{user_id}/hr_sensor")
async def user_hr_sensor_put(request: Request, user_id: str):
    st = S(request)
    data = await body_json(request)
    address, name = data.get("address"), data.get("name", "")
    if not isinstance(address, str) or not HR_ADDRESS_RE.match(address.strip()):
        raise err(400, "address: Geräteadresse des Gurts erforderlich (nur Buchstaben, Ziffern, : _ . -)")
    if not isinstance(name, str) or len(name.strip()) > 64 or any(ord(c) < 32 for c in name):
        raise err(400, "name: Text mit höchstens 64 Zeichen erwartet")
    u = st.users.get(user_id)
    if user_busy(st, user_id):
        raise err(409, "Das Profil kann während des Trainings nicht geändert werden")
    u.hr_sensor = HrSensorSettings(address.strip(), name.strip())
    st.users.save(u)
    if st.hr_user == user_id:
        await st.hr_start(u)        # neuer Gurt: Monitor umschalten
    return user_json(u)


@router.delete("/users/{user_id}/hr_sensor")
async def user_hr_sensor_delete(request: Request, user_id: str):
    st = S(request)
    u = st.users.get(user_id)
    if user_busy(st, user_id):
        raise err(409, "Das Profil kann während des Trainings nicht geändert werden")
    u.hr_sensor = HrSensorSettings()
    st.users.save(u)
    if st.hr_user == user_id:
        await st.hr_stop()
    return user_json(u)


@router.post("/hr/connect")
async def hr_connect(request: Request):
    st = S(request)
    data = await body_json(request)
    user_id = data.get("user")
    if not isinstance(user_id, str):
        raise err(400, "user (Nutzer-ID) erforderlich")
    u = st.users.get(user_id)
    if not u.hr_sensor.address:
        raise err(409, f"Für „{u.name}“ ist kein HF-Gurt gekoppelt")
    m = st.hr_monitor
    same = m is not None and m.running and m.address == u.hr_sensor.address
    if st.engine_busy() and not same:
        raise err(409, "Während eines Trainings wird der HF-Gurt nicht neu verbunden")
    await st.hr_start(u)
    return st.hr_status()


@router.post("/hr/disconnect")
async def hr_disconnect(request: Request):
    st = S(request)
    await st.hr_stop()
    return st.hr_status()


# --------------------------------------------------------------------------- Workouts
def opt_user(st: AppState, user_id: str | None) -> UserProfile | None:
    return st.users.get(user_id) if user_id else None


def workout_from_body(data: dict, workout_id: str | None = None, draft: bool = False) -> Workout:
    d = dict(data)
    d.setdefault("format", FORMAT)
    d.setdefault("version", VERSION)
    if workout_id is not None:
        if d.get("id", workout_id) != workout_id:
            raise err(400, "Die ID im Body passt nicht zur ID in der URL")
        d["id"] = workout_id
    elif draft:
        d.setdefault("id", "entwurf")
        d.setdefault("name", "Entwurf")
    elif not d.get("id") and isinstance(d.get("name"), str):
        d["id"] = slugify(d["name"])
    d.setdefault("source", "editor")
    return Workout.from_dict(d)


def resolved_json(st: AppState, w: Workout, user: UserProfile) -> dict:
    steps = resolve(w, user)
    limits = effective_limits(st.config.limits, user.max_speed_kmh, user.max_incline_pct)
    return {"workout": {**w.to_dict(), "sport": w.sport}, "user": {"id": user.id, "name": user.name},
            "steps": [dataclasses.asdict(s) for s in steps], "summary": summary(steps),
            "profile_points": [list(p) for p in profile_points(steps)], "limits": limits_dict(limits)}


@router.get("/workouts")
async def workouts_list(request: Request, user: str | None = None):
    st = S(request)
    return st.library.list(opt_user(st, user))


@router.post("/workouts", status_code=201)
async def workouts_create(request: Request):
    st = S(request)
    w = workout_from_body(await body_json(request))
    if st.library.exists(w.id):
        raise err(409, f"Workout „{w.id}“ existiert bereits")
    st.library.save(w)
    return {**w.to_dict(), "sport": w.sport}


# feste Pfade vor den Pfaden mit {workout_id}
@router.post("/workouts/validate")
async def workouts_validate(request: Request, user: str | None = None):
    st = S(request)
    u = opt_user(st, user)
    try:
        w = workout_from_body(await body_json(request), draft=True)
        if u is None:
            return {"valid": True, "workout": {**w.to_dict(), "sport": w.sport}}
        return {"valid": True, **resolved_json(st, w, u)}
    except (WorkoutError, UserError) as e:
        return {"valid": False, "error": str(e)}


@router.post("/workouts/import", status_code=201)
async def workouts_import(request: Request, file: UploadFile = File(...), overwrite: bool = False,
                          sport: str = "run"):
    if sport not in ("run", "bike"):
        raise err(400, "sport: run oder bike erwartet")
    st = S(request)
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise err(413, f"Workout-Datei zu groß (höchstens {MAX_BYTES} Bytes)")
    w, warns = await asyncio.to_thread(parse_workout, data, file.filename or "", allow_non_run=sport == "bike")
    if w.sport != sport:
        raise err(400, "Workout und Sportart stimmen nicht überein")
    if st.library.exists(w.id) and not overwrite:
        raise err(409, f"Workout „{w.id}“ existiert bereits (überschreiben mit ?overwrite=true)")
    st.library.save(w, overwrite=True)
    return {"workout": {**w.to_dict(), "sport": w.sport}, "warnings": warns}


@router.get("/workouts/{workout_id}")
async def workouts_get(request: Request, workout_id: str):
    w = S(request).library.get(workout_id)
    return {**w.to_dict(), "sport": w.sport}


@router.put("/workouts/{workout_id}")
async def workouts_put(request: Request, workout_id: str):
    st = S(request)
    st.library.get(workout_id)      # 404, wenn unbekannt
    w = workout_from_body(await body_json(request), workout_id)
    st.library.save(w, overwrite=True)
    return {**w.to_dict(), "sport": w.sport}


@router.delete("/workouts/{workout_id}")
async def workouts_delete(request: Request, workout_id: str):
    S(request).library.delete(workout_id)
    return {"deleted": workout_id}


@router.get("/workouts/{workout_id}/resolved")
async def workouts_resolved(request: Request, workout_id: str, user: str | None = None):
    st = S(request)
    if not user:
        raise err(400, "Parameter user (Nutzer-ID) erforderlich")
    return resolved_json(st, st.library.get(workout_id), st.users.get(user))


@router.get("/workouts/{workout_id}/export.zwo")
async def workouts_export(request: Request, workout_id: str, user: str | None = None):
    st = S(request)
    xml, warns = st.library.export_zwo(workout_id, opt_user(st, user))
    return Response(xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{workout_id}.zwo"',
                             "X-Warnings": quote("\n".join(warns))})


# --------------------------------------------------------------------------- Kalender
async def calendar_events(st: AppState, user_id: str, start: date, end: date, *, include_fit: bool = False, sport: str = "run"):
    if sport not in ("run", "bike"):
        raise err(400, "sport: run oder bike erwartet")
    user = st.users.get(user_id)
    try:
        key = read_api_key(st.users.intervals_key_path(user.id))
        return await running_events(key, start, end, include_fit=include_fit, **({"sport": sport} if sport != "run" else {}))
    except CalendarError as e:
        raise err(e.status, str(e)) from None


@router.get("/calendar/{user_id}")
async def calendar_week(request: Request, user_id: str, start: date, end: date, sport: str = "run"):
    if not 0 <= (end - start).days <= 6:
        raise err(400, "Kalenderzeitraum muss zwischen einem und sieben Tagen liegen.")
    st = S(request)
    events = await calendar_events(st, user_id, start, end, sport=sport)
    rows = []
    for event in events:
        event_id = str(event["id"])
        workout_id = f"icu-{event_id}"
        name = event.get("name")
        try:
            imported = st.library.get(workout_id).source == "intervals.icu"
        except WorkoutError:
            imported = False
        rows.append({"id": event_id, "date": event["date"],
                     "name": name[:200] if isinstance(name, str) and name.strip() else "Geplanter Lauf",
                     "workout_id": workout_id if imported else None, "sport": sport})
    return {"events": rows}


async def calendar_event(st: AppState, user_id: str, event_id: int, day: date, sport: str = "run") -> dict:
    if not 0 < event_id < 10**19:
        raise err(400, "Ungültige Kalender-ID.")
    events = await calendar_events(st, user_id, day, day, include_fit=True, sport=sport)
    event = next((item for item in events if item["id"] == event_id), None)
    if event is None:
        raise err(404, "Die geplante Einheit ist an diesem Tag nicht mehr im Kalender.")
    return event


async def calendar_workout(event: dict, sport: str = "run") -> tuple[Workout, list[str]]:
    encoded = event.get("workout_file_base64")
    if not isinstance(encoded, str) or not encoded:
        raise err(422, "Intervals.icu liefert für diese Einheit keine FIT-Workout-Datei.")
    if len(encoded) > (MAX_BYTES + 2) // 3 * 4:
        raise err(413, "FIT-Datei ist zu groß.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise err(502, "Intervals.icu hat eine ungültige FIT-Datei geliefert.") from None
    if len(data) > MAX_BYTES:
        raise err(413, "FIT-Datei ist zu groß.")
    name = event.get("name")
    filename = f"{name}.fit" if isinstance(name, str) else ""
    workout, warnings = await asyncio.to_thread(import_fit, data, filename, workout_id=f"icu-{event['id']}")
    if workout.sport != sport:
        raise err(400, "Kalendereintrag und FIT-Workout haben unterschiedliche Sportarten")
    workout.source = "intervals.icu"
    return workout, warnings


@router.post("/calendar/{user_id}/{event_id}/import", status_code=201)
async def calendar_import(request: Request, user_id: str, event_id: int, day: date, sport: str = "run"):
    st = S(request)
    event = await calendar_event(st, user_id, event_id, day, sport)
    if st.library.exists(f"icu-{event_id}"):
        raise err(409, "Für diesen Kalendereintrag existiert bereits ein Workout.")
    workout, warnings = await calendar_workout(event, sport)
    st.library.save(workout)
    return {"workout": {**workout.to_dict(), "sport": workout.sport}, "warnings": warnings}


@router.get("/calendar/{user_id}/{event_id}/preview")
async def calendar_preview(request: Request, user_id: str, event_id: int, day: date, sport: str = "run"):
    st = S(request)
    event = await calendar_event(st, user_id, event_id, day, sport)
    workout, warnings = await calendar_workout(event, sport)
    return await asyncio.to_thread(calendar_preview_json, st, workout, st.users.get(user_id), warnings, day)


def calendar_preview_json(st: AppState, workout: Workout, user: UserProfile, warnings: list[str], day: date) -> dict:
    preview = {**resolved_json(st, workout, user), "warnings": warnings}
    canonical = json.dumps([day.isoformat(), preview], sort_keys=True, separators=(",", ":"))
    return {**preview, "revision": sha256(canonical.encode()).hexdigest()}


@router.post("/calendar/{user_id}/{event_id}/load")
async def calendar_load(request: Request, user_id: str, event_id: int, day: date, revision: str, sport: str = "run"):
    st = S(request)
    data = await body_json(request) if await request.body() else {}
    sport = data.get("sport", sport)
    choice = parse_course3d_choice(data)
    ghost = parse_ghost(data)
    # Kalenderabruf und FIT-Parsing laufen außerhalb der Lebenszyklus-Sperre.
    event = await calendar_event(st, user_id, event_id, day, sport)
    workout, warnings = await calendar_workout(event, sport)
    user = st.users.get(user_id)
    preview = await asyncio.to_thread(calendar_preview_json, st, workout, user, warnings, day)
    async with st.lock:
        if preview["revision"] != revision or user != st.users.get(user_id):
            raise err(409, "Die Kalender-Einheit hat sich geändert. Bitte die Vorschau erneut öffnen.")
        return await prepare_workout(st, user, workout, require_load_id=True, course3d=choice, ghost=ghost,
                                     sport=sport)


# --------------------------------------------------------------------------- Historie
@router.get("/history/{user_id}")
async def history_list(request: Request, user_id: str):
    return S(request).history.list(user_id)


@router.get("/history/{user_id}/ghost_candidates")
async def history_ghost_candidates(request: Request, user_id: str, kind: str, id: str | None = None,
                                   route_id: str | None = None, workout_id: str | None = None,
                                   loop_km: float | None = None, island: str | None = None, sport: str = "run"):
    """H12: bester und letzter frühere Lauf des Nutzers auf demselben Kurs (Schlüssel wie beim Laden mit `ghost`);
    `best`/`last` sind None ohne passenden Lauf (kein Fehler). `id` entfällt, wo sie aus `kind` folgt."""
    if sport not in ("run", "bike"):
        raise err(400, "sport: run oder bike erwartet")
    if kind not in COURSE3D_KINDS:
        raise err(400, "kind: " + ", ".join(COURSE3D_KINDS) + " erwartet")
    if loop_km is not None and not math.isfinite(loop_km):
        raise err(400, "loop_km: Zahl erwartet")
    if island is not None and island not in catalog3d.ISLANDS:
        raise err(400, "island: " + ", ".join(catalog3d.ISLANDS) + " erwartet")
    if id is None:      # Kurs-ID, wo sie aus der Auswahl folgt
        id = (island_course_id(kind, island) if kind in ISLAND_KINDS else None) or KIND_COURSE_IDS.get(kind) or (f"workout_{workout_id}" if kind == "workout_generated" and workout_id else None)
    if not id:
        raise err(400, "id: Kurs-ID erwartet")
    st = S(request)
    key = ghost_course_key({"kind": kind, "id": id, "route_id": route_id, "loop_km": loop_km}, workout_id, sport=sport)
    rows = await asyncio.to_thread(st.history.ghost_candidates, user_id, key)
    best = max(rows, key=lambda r: (r["avg_speed_kmh"], r["run_id"])) if rows else None
    variants = await asyncio.to_thread(st.history.ghost_variants, user_id, key)
    clean = lambda row: {k: v for k, v in row.items() if k != "route_segments"} if row else None
    result = {"count": len(rows), "best": clean(best), "last": clean(rows[0] if rows else None)}
    if variants:
        result["variants"] = [clean(row) for row in variants]
    return result


@router.get("/history/{user_id}/{run_id}/photos")
async def history_photos(request: Request, user_id: str, run_id: str):
    run_dir = await asyncio.to_thread(S(request).history.run_dir, user_id, run_id)
    try:
        result = await asyncio.to_thread(read_manifest, run_dir)
        result["pending"] = any(session.engine.run_id == run_id and session.profile.id == user_id and not session.done.is_set()
                                for session in S(request)._photo_sessions)
        return result
    except PhotoError as e:
        raise err(404, str(e)) from e


@router.get("/history/{user_id}/{run_id}/photos/{photo_id}")
async def history_photo(request: Request, user_id: str, run_id: str, photo_id: str, download: bool = False):
    run_dir = await asyncio.to_thread(S(request).history.run_dir, user_id, run_id)
    try:
        path = await asyncio.to_thread(photo_path, run_dir, photo_id)
    except PhotoError as e:
        raise err(404, str(e)) from e
    media = "image/jpeg" if path.suffix == ".jpg" else "image/png"
    return FileResponse(path, media_type=media, filename=path.name if download else None,
                        content_disposition_type="attachment" if download else "inline")


@router.get("/history/{user_id}/{run_id}/track")
async def history_track(request: Request, user_id: str, run_id: str):
    """Gelaufene Strecke auf dem virtuellen Kurs; `null`, wenn der Lauf ohne Kurs aufgezeichnet wurde."""
    return await asyncio.to_thread(S(request).history.track, user_id, run_id)


@router.get("/history/{user_id}/{run_id}/samples.csv")
async def history_samples(request: Request, user_id: str, run_id: str):
    path = S(request).history.samples_path(user_id, run_id)
    return FileResponse(path, media_type="text/csv", filename=f"{user_id}_{run_id}.csv")


@router.get("/history/{user_id}/{run_id}/activity.fit")
async def history_fit_file(request: Request, user_id: str, run_id: str):
    path = S(request).history.fit_path(user_id, run_id)
    return FileResponse(path, media_type="application/octet-stream", filename=f"{user_id}_{run_id}.fit")


@router.get("/history/{user_id}/{run_id}/activity_garmin.fit")
async def history_garmin_fit_file(request: Request, user_id: str, run_id: str):
    """Mit Fit File Faker umgeschriebene Datei; wird bei jedem Abruf frisch erzeugt (Gerät/Seriennummer aktuell)."""
    st = S(request)
    path = await asyncio.to_thread(st.garmin.build_garmin_fit, user_id, run_id)
    return FileResponse(path, media_type="application/octet-stream", filename=f"{user_id}_{run_id}_garmin.fit")


@router.post("/history/{user_id}/{run_id}/fit")
async def history_fit_make(request: Request, user_id: str, run_id: str):
    """activity.fit (neu) erzeugen, z. B. nach einem früheren Fehler."""
    st = S(request)
    serial = None
    if st.users.exists(user_id):
        serial = st.users.get(user_id).garmin.serial_number
    await asyncio.to_thread(st.history.export_fit, user_id, run_id, serial, __version__)
    return {"fit": st.history.get(user_id, run_id).get("fit"), "files": st.history.files(user_id, run_id)}


@router.post("/history/{user_id}/{run_id}/upload", status_code=202)
async def history_upload(request: Request, user_id: str, run_id: str):
    """Upload zu Garmin Connect im Hintergrund starten (wiederholbar); Status steht in der Lauf-Zusammenfassung."""
    st = S(request)
    await st.wait_photos(user_id, run_id)
    return {"upload": await asyncio.to_thread(st.garmin.schedule_upload, user_id, run_id)}


def run_user(st: AppState, user_id: str) -> tuple[str, int | None]:
    """Name und Maximalpuls des Profils (ist das Profil gelöscht, gilt die ID als Name)."""
    if st.users.exists(user_id):
        u = st.users.get(user_id)
        return u.name, u.hr_max
    return user_id, None


@router.get("/history/{user_id}/{run_id}/overview")
async def history_overview(request: Request, user_id: str, run_id: str):
    """Übersicht des Laufs (Kennwerte, Runden, HF-Zonen, Zeitreihen) als JSON - dieselben Texte wie im Übersichtsbild."""
    st = S(request)
    name, hr_max = run_user(st, user_id)
    return await asyncio.to_thread(st.history.overview, user_id, run_id, name, hr_max)


@router.get("/history/{user_id}/{run_id}/overview.png")
async def history_overview_png(request: Request, user_id: str, run_id: str):
    path = S(request).history.image_path(user_id, run_id, "overview")
    return FileResponse(path, media_type="image/png", filename=f"{user_id}_{run_id}_uebersicht.png",
                        content_disposition_type="inline")


@router.get("/history/{user_id}/{run_id}/charts.png")
async def history_charts_png(request: Request, user_id: str, run_id: str):
    path = S(request).history.image_path(user_id, run_id, "charts")
    return FileResponse(path, media_type="image/png", filename=f"{user_id}_{run_id}_diagramme.png",
                        content_disposition_type="inline")


@router.post("/history/{user_id}/{run_id}/images")
async def history_images_make(request: Request, user_id: str, run_id: str):
    """Übersichts- und Diagrammbild (neu) erzeugen, z. B. nach einem früheren Fehler oder für ältere Läufe."""
    st = S(request)
    name, hr_max = run_user(st, user_id)
    await asyncio.to_thread(st.history.make_images, user_id, run_id, name, hr_max)
    return {"images": st.history.get(user_id, run_id).get("images"), "files": st.history.files(user_id, run_id)}


@router.post("/history/{user_id}/{run_id}/garmin_images", status_code=202)
async def history_garmin_images(request: Request, user_id: str, run_id: str):
    """Bilder (erneut) an die Garmin-Aktivität anhängen (Hintergrund; Status unter upload.images)."""
    st = S(request)
    await st.wait_photos(user_id, run_id)
    return {"images": await asyncio.to_thread(st.garmin.schedule_images, user_id, run_id)}


@router.get("/history/{user_id}/{run_id}")
async def history_get(request: Request, user_id: str, run_id: str):
    st = S(request)
    s = st.history.get(user_id, run_id)
    s["files"] = st.history.files(user_id, run_id)
    live = st.garmin.upload_info(user_id, run_id)
    if live is not None:
        s["upload"] = live
    return s


@router.delete("/history/{user_id}/{run_id}")
async def history_delete(request: Request, user_id: str, run_id: str):
    # C4: Löschen rechnet die Schatzkarte neu – im Thread, damit Oberfläche und STOP nicht warten.
    await asyncio.to_thread(S(request).history.delete, user_id, run_id)
    return {"deleted": run_id}


# --------------------------------------------------------------------------- Schatzkarte und Abzeichen (H14)
@router.get("/users/{user_id}/treasure")
async def treasure_get(request: Request, user_id: str, sport: str = "run"):
    """H14: gelaufene Wege je Kurs mit Wegenetz (Passagen, Abdeckung in %), Orte, Abzeichen und die neuen des letzten Laufs.
    Reine Auswertung der Historie; die Gummiente erscheint erst nach dem Finden."""
    from .. import badges
    st = S(request)
    st.users.get(user_id)       # 404, wenn unbekannt
    if sport not in ("run", "bike"):
        raise err(400, "sport: run oder bike erwartet")
    return await asyncio.to_thread(badges.view, st.history, user_id, sport)


@router.post("/users/{user_id}/treasure/rebuild")
async def treasure_rebuild(request: Request, user_id: str, sport: str = "run"):
    """H14/C4: Wege-Karte aus allen gespeicherten Läufen neu berechnen (idempotent); Abzeichen nur hinzufügen, nie entfernen.
    In der Oberfläche gibt es dafür keinen Knopf mehr (die App rechnet beim Start und beim Löschen von selbst)."""
    from .. import badges
    st = S(request)
    st.users.get(user_id)
    if sport not in ("run", "bike"):
        raise err(400, "sport: run oder bike erwartet")
    await asyncio.to_thread(badges.rebuild, st.history, user_id, sport)
    return await asyncio.to_thread(badges.view, st.history, user_id, sport)


# --------------------------------------------------------------------------- Laufband
def telemetry_json(st: AppState) -> dict:
    tm = st.tm
    s = tm.last_status
    return {"connected": tm.connected, "fault": tm.fault, "sim": st.sim,
            "telemetry": tm.telemetry.to_dict(),
            "status": ({k: v for k, v in dataclasses.asdict(s).items() if k != "raw"} if s else None),
            "status_age_s": tm.status_age_s, "believed_running": tm.believed_running() if tm.connected else None}


@router.get("/treadmill")
async def treadmill_get(request: Request):
    return telemetry_json(S(request))


@router.post("/treadmill/connect")
async def treadmill_connect(request: Request):
    st = S(request)
    async with st.lock:
        if not st.tm.connected:
            try:
                await st.connect_band()
            except Exception as e:      # noqa: BLE001
                raise err(503, f"Verbindung zum Laufband fehlgeschlagen: {e or type(e).__name__}") from e
            st.arm_prestart_disconnect()      # ohne Training nach `prestart_disconnect_s` wieder trennen
        return telemetry_json(st)


@router.post("/treadmill/disconnect")
async def treadmill_disconnect(request: Request):
    st = S(request)
    async with st.lock:
        if st.engine_busy():
            raise err(409, "Trennen nicht möglich: ein Training ist aktiv")
        if st.tm.connected and st.tm.believed_running():
            await st.tm.stop()      # Band läuft womöglich: erst STOP
        await st.tm.disconnect()
        return telemetry_json(st)


def known_treadmill_json(st: AppState) -> dict:
    """Gemerkte Laufband-Adresse (Anzeige in der Oberfläche); `config_address`: config.toml setzt eine Adresse (hat Vorrang)."""
    k = st.known_treadmill.load() if st.known_treadmill is not None else None
    return {"sim": st.sim, "config_address": bool(st.config.treadmill.address),
            "remembered": k is not None, "address": k.address if k else None,
            "name": (k.name or None) if k else None, "learned_at": (k.learned_at or None) if k else None}


@router.get("/treadmill/known")
async def treadmill_known_get(request: Request):
    return known_treadmill_json(S(request))


@router.delete("/treadmill/known")
async def treadmill_known_forget(request: Request):
    """Gemerktes Laufband vergessen (löscht <data_dir>/treadmill.json); nicht während eines Trainings."""
    st = S(request)
    async with st.lock:
        if st.known_treadmill is None:
            raise err(409, "Der Simulator merkt sich kein Laufband")
        if st.engine_busy():
            raise err(409, "Vergessen nicht möglich: ein Training ist aktiv")
        await asyncio.to_thread(st.known_treadmill.forget)
        return known_treadmill_json(st)


@router.get("/treadmill/errorlog")
async def treadmill_errorlog(request: Request):
    st = S(request)
    if not st.tm.connected:
        raise err(409, "Keine Verbindung zum Laufband")
    try:
        entries = await asyncio.wait_for(st.tm.read_errorlog(), 10.0)
    except TimeoutError as e:
        raise err(504, "Fehlerspeicher nicht rechtzeitig gelesen") from e
    return [{"code": c, "time": t} for c, t in entries]


# --------------------------------------------------------------------------- Training
def need_engine(st: AppState):
    if st.engine is None:
        raise err(409, "Kein Training geladen")
    return st.engine


def snap(st: AppState) -> dict:
    return st.snapshot()


@router.get("/training")
async def training_get(request: Request):
    return snap(S(request))


# ===== Strecke ablaufen Anfang: Laden ohne Workout (Start, Stop und Tempo kommen von der Konsole des Laufbands) =====
def course_walk_route_name(course: dict, choice: dict) -> str:
    """Name der gewählten Route („Gipfelrunde“, ohne Längenangabe), sonst der Kursname."""
    rid = choice.get("route_id")
    routes = list((course.get("network") or {}).get("routes") or [])
    if rid is None and routes:
        rid = routes[0]["id"]               # Standardroute der Insel steht an erster Stelle
    found = next((r for r in routes if r.get("id") == rid), None)
    if found is None and choice.get("archipelago"):
        for isl in archipelago_mod.route_options(catalog3d.get_course):
            found = found or next((r for r in isl.get("archipelago_routes") or [] if r.get("id") == rid), None)
    name = (found or {}).get("name") or course.get("name") or "Insel"
    return re.sub(r"\s+\d+(,\d+)?\s*km$", "", name)


def course_walk_workout(course: dict, choice: dict, sport: str = "run") -> Workout:
    """Internes offenes „Workout“ für den Modus Strecke ablaufen: ein Schritt ohne Tempo-Vorgabe (hold) mit 1000 km
    Platzhalter-Distanz. Die Engine beendet es nie von selbst."""
    name = f"Strecke ablaufen: {course_walk_route_name(course, choice)}"
    seg = (Segment(label=name, duration_s=1_000_000.0, speed_mode="hold") if sport == "bike"
           else Segment(label=name, distance_m=1_000_000.0, speed_mode="hold"))
    wk = Workout(id=COURSE_WALK_ID, name=name, description="Start, Stop und Tempo an der Konsole, Steigung aus dem Gelände",
                 tags=["strecke-ablaufen"], blocks=[seg], source="strecke_ablaufen", sport=sport)
    wk.validate()
    return wk
# ===== Strecke ablaufen Ende =====


async def prepare_workout(st: AppState, user: UserProfile, workout: Workout | None, *, require_load_id: bool = False,
                          course3d: dict | None = None, ghost: dict | None = None, course_walk: bool = False,
                          sport: str = "run") -> dict:
    """Lädt und bereitet ein Training unter der Lebenszyklus-Sperre vor. `course3d`: geprüfte Auswahl oder None.
    `ghost`: geprüfte Geist-Vorgabe (H12) oder None; reine Anzeige. `course_walk`: Modus Strecke ablaufen (ohne Workout,
    mit Kurs `island_terrain`)."""
    if sport not in ("run", "bike"):
        raise err(400, "sport: run oder bike erwartet")
    if workout is not None and getattr(workout, "sport", "run") != sport:
        raise err(400, "Workout und Sportart stimmen nicht überein")
    if st.engine_busy():
        raise err(409, "Es läuft bereits ein Training - zuerst beenden")
    blocked = st.band_observed_running() if sport == "run" else None
    if blocked:
        raise err(409, blocked)
    course = None
    if course3d is not None:        # Kurs vor dem Austausch der Engine erzeugen: Fehler lassen das alte Training stehen
        course = await asyncio.to_thread(build_course3d, course3d, user, workout)
    if course_walk:                 # Strecke ablaufen: das offene Workout entsteht aus der gewählten Route
        workout = course_walk_workout(course, course3d, sport)
    ghost_spec = ghost_note = None
    if ghost is not None:           # H12: Zeitreihe vor dem Austausch der Engine lesen
        ghost_spec, ghost_note = await asyncio.to_thread(resolve_ghost, st, user, workout, ghost, course3d, course)
    eng = await st.replace_engine(require_load_id=require_load_id, sport=sport)
    eng.load(workout, user)
    if ghost_spec is not None:
        eng.set_ghost(ghost_spec)
    elif ghost_note:
        eng._hint(ghost_note)
    if course is not None:
        info = {"kind": course3d["kind"], "id": course["id"], "loop_km": course3d["loop_km"]}
        if course3d.get("archipelago"):
            info["archipelago"] = course3d["archipelago"]
            if course3d.get("island"):
                info["island"] = course3d["island"]
        if course3d.get("route_id") is not None:
            info["route_id"] = course3d["route_id"]
        if course3d["kind"] == "island_terrain":
            eng.set_course3d(course, info, incline_source="terrain",
                             terrain_strength_pct=course3d.get("terrain_strength_pct", 100.0))
        else:
            eng.set_course3d(course, info)
        if course_walk:
            eng.set_course_walk()
    st.configure_photos(eng, user)
    await st.hr_start(user)     # HF-Gurt des Nutzers verbinden (nur Anzeige; Fehler stören nie)
    try:
        rep = await eng.prepare(defer_band=(sport == "bike" or not st.config.treadmill.connect_on_start))
    except EngineError:
        raise
    except Exception as e:      # noqa: BLE001
        raise err(503, f"Laufband nicht erreichbar: {e or type(e).__name__}") from e
    out = {"snapshot": snap(st), "prepare": dataclasses.asdict(rep)}
    if ghost is not None:
        out["ghost"] = {"mode": ghost["mode"], "active": ghost_spec is not None, "note": ghost_note}
    return out


@router.post("/training/load")
async def training_load(request: Request):
    st = S(request)
    data = await body_json(request)
    user_id, workout_id = data.get("user"), data.get("workout")
    if not isinstance(user_id, str) or not isinstance(workout_id, str):
        raise err(400, "user und workout (IDs) erforderlich")
    choice = parse_course3d_choice(data)
    ghost = parse_ghost(data)
    async with st.lock:
        user, workout = st.users.get(user_id), st.library.get(workout_id)
        return await prepare_workout(st, user, workout, course3d=choice, ghost=ghost, sport=data.get("sport", "run"))


# ===== Strecke ablaufen Anfang =====
@router.post("/training/load_course")
async def training_load_course(request: Request):
    """Modus „Strecke ablaufen“ laden: `{"user", "course3d": {kind: island_terrain, ...}, "ghost"?}`. Es gibt kein Workout
    und keinen START der App: Start, Stop und Tempo kommen von der Konsole des Laufbands, die Steigung aus dem Gelände."""
    st = S(request)
    data = await body_json(request)
    user_id = data.get("user")
    if not isinstance(user_id, str):
        raise err(400, "user (ID) erforderlich")
    choice = parse_course3d_choice(data)
    if choice is None or choice["kind"] != "island_terrain":
        raise err(400, "course3d: Insel-Strecke mit Steigung aus dem Gelände (kind island_terrain) erforderlich")
    ghost = parse_ghost(data)
    async with st.lock:
        user = st.users.get(user_id)
        return await prepare_workout(st, user, None, course3d=choice, ghost=ghost, course_walk=True,
                                     sport=data.get("sport", "run"))


@router.post("/training/finish")
async def training_finish(request: Request):
    """„Training beenden“ (alle Modi; nur in der Pause bei stehendem Band; Bestätigung Pflicht, Rückfrage in der Oberfläche)."""
    st = S(request)
    data = await body_json(request)
    if data.get("confirm") is not True:
        raise err(400, "Bestätigung fehlt: {\"confirm\": true}")
    eng = need_engine(st)
    ok = await eng.finish()
    return {"stop_confirmed": bool(ok), "snapshot": snap(st)}
# ===== Strecke ablaufen Ende =====


@router.post("/training/photo")
async def training_photo(request: Request, load_id: str, kind: str, distance_m: float, elapsed_s: float,
                         label: str = "", run_id: str | None = None):
    st = S(request)
    session, eng = st.photo_session, st.engine
    if session is None or eng is None or session.engine is not eng or load_id != st.load_id:
        raise err(409, "Das geladene Training hat sich geändert oder Fotos sind ausgeschaltet")
    if run_id is not None and run_id != eng.run_id:
        raise err(409, "Lauf-ID passt nicht zum Training")
    state = eng.state
    outcome = eng.snapshot().get("outcome")
    terminal = state in (EngineState.finishing, EngineState.finished, EngineState.aborted)
    if session.closed or (session.terminal_at is not None and time.monotonic() - session.terminal_at > 5):
        raise err(409, "Fotoaufnahme ist beendet")
    if kind == "overview":
        valid = state == EngineState.ready or (state in ACTIVE and eng.snapshot()["elapsed_s"] <= 5)
    elif kind in ("start", "poi"):
        valid = state in ACTIVE or (terminal and outcome == "finished" and
                                     (session.terminal_at is None or time.monotonic() - session.terminal_at <= 5))
    elif kind == "finish":
        valid = terminal and outcome == "finished"
    else:
        valid = False
    if not valid:
        raise err(409, "Foto passt nicht zum Trainingszustand")
    if not math.isfinite(distance_m) or not math.isfinite(elapsed_s) or distance_m < 0 or elapsed_s < 0:
        raise err(400, "Distanz und Zeit müssen endliche positive Zahlen sein")
    snap = eng.snapshot()
    if distance_m > snap["distance_m"] + 5 or elapsed_s > snap["elapsed_s"] + 5:
        raise err(400, "Distanz oder Zeit liegt außerhalb des Trainings")
    if len(label) > 100 or any(ord(c) < 32 or ord(c) == 127 for c in label) or (kind != "poi" and label):
        raise err(400, "Ungültige Fotobeschriftung")
    if len(session.items) >= session.max_count or (kind != "poi" and any(p[0]["kind"] == kind for p in session.items)):
        raise err(409, "Fotolimit erreicht oder Foto bereits aufgenommen")
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in ("image/jpeg", "image/png"):
        raise err(400, "Nur JPEG und PNG sind erlaubt")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_PHOTO_BYTES:
            raise err(413, "Bild ist größer als 4 MiB")
    if st.photo_session is not session or st.load_id != load_id:
        raise err(409, "Das geladene Training hat sich geändert")
    try:
        meta = await asyncio.to_thread(session.add, bytes(data), content_type, kind, label, distance_m, elapsed_s)
    except PhotoError as e:
        raise err(400, str(e)) from e
    if kind == "finish":
        session.finish_event.set()
    return {"photo": meta}


async def ensure_band_for_start(st: AppState, eng) -> None:
    """Beim Druck auf „Start“ (Rückfall, wenn der Schritt „Gerät“ übersprungen wurde oder die Verbindung abriss): Ist das Band
    nicht verbunden oder nicht vorbereitet, verbinden und vorbereiten (siehe `ensure_band_ready`).
    Mit `connect_on_start = true` (altes Verhalten) entfällt das; `engine.start()` prüft wie bisher."""
    if getattr(eng, "sport", "run") == "bike":
        return
    if st.config.treadmill.connect_on_start or eng.state != EngineState.ready:
        return
    await ensure_band_ready(st, eng, for_start=True)


async def ensure_band_ready(st: AppState, eng, *, for_start: bool) -> None:
    """Gemeinsame Logik für „Start“ und `POST /api/training/connect` (Entscheidung des Nutzers, 03.12.2026): Ist das Band
    nicht verbunden oder nicht vorbereitet, unter der Lebenszyklus-Sperre (Aufrufer hält sie) verbinden und genau die
    Vorbereitung ausführen, die früher beim Laden geschah (FTMS-Init, Setup, Status). Misserfolg: 503/409, Verbindung sauber
    getrennt, kein START gesendet, Engine bleibt „bereit“. Ist alles schon bereit: sofort Erfolg.

    Erweiterung um einen zweiten Gerätetyp (Rolle für Radtrainings): hier nach Sportart verzweigen und für Rad die
    Rollen-Verbindung statt des Laufbands herstellen; Fehlerbehandlung und STOP-Erkennung bleiben gleich."""
    tm = st.tm
    if tm.connected and eng.band_prepared:
        return
    follow = "Es wurde nichts gestartet." if for_start else "Es wurde nichts verbunden."
    if tm.link_recovering:
        raise err(409, "Die Verbindung zum Laufband wird gerade wiederhergestellt - bitte kurz warten und erneut "
                       + ("starten" if for_start else "verbinden"))
    seq = tm.stop_seq
    connected_here = not tm.connected
    try:
        await st.connect_band()
        rep = await eng.prepare_band()
    except EngineError:
        raise
    except Exception as e:      # noqa: BLE001
        await st.drop_band()
        log.warning("%s: Verbindung/Vorbereitung des Laufbands fehlgeschlagen: %s: %s",
                    "Start" if for_start else "Verbinden", type(e).__name__, e)
        raise err(503, "Verbindung zum Laufband fehlgeschlagen "
                       f"({str(e) or type(e).__name__}). Ist das Band eingeschaltet und in Reichweite, und nutzt keine "
                       f"andere App die Bluetooth-Verbindung? {follow}") from e
    if tm.stop_seq != seq:
        if for_start:
            raise err(409, "STOP wurde während des Verbindens ausgelöst - Start abgebrochen. Zum Starten erneut „Start“ drücken")
        raise err(409, "STOP wurde während des Verbindens ausgelöst - Verbinden abgebrochen. Bitte erneut verbinden")
    belt_running_walk = eng.course_walk and not tm.fault and eng.belt_running_now()
    if not belt_running_walk and (tm.fault or not rep.ready):
        if connected_here:
            await st.drop_band()
        why = "Hardwarefehler gemeldet" if tm.fault else ("; ".join(rep.messages) or "Laufband nicht startbereit")
        raise err(409, f"Laufband nicht startbereit ({why}). {follow}")


@router.post("/training/connect")
async def training_connect(request: Request):
    """Schritt „Gerät“ vor dem Start: Band für das geladene Training verbinden und vorbereiten. Ohne anschließenden Start
    wird nach `prestart_disconnect_s` getrennt. Optional `{"load_id": "…"}` (Abweichung → 409)."""
    st = S(request)
    data = await body_json(request)
    async with st.lock:
        if "load_id" in data and data.get("load_id") != st.load_id:
            raise err(409, "Das geladene Training hat sich geändert. Bitte erneut laden.")
        eng = need_engine(st)
        if eng.state != EngineState.ready:
            raise err(409, f"Verbinden nur bei bereitem Training möglich (Zustand „{STATE_TEXT[eng.state]}“)")
        if getattr(eng, "sport", "run") == "bike":
            try:
                st.trainer_service.cancel_timer()
                rep = await eng.prepare_band()
                if not rep.ready:
                    raise err(409, "STOP wurde während des Verbindens ausgelöst")
            except HTTPException:
                raise
            except Exception as e:
                raise err(503, f"Rolle nicht verbunden: {e or type(e).__name__}") from e
            st.trainer_service.arm_prestart()
            return snap(st)
        await ensure_band_ready(st, eng, for_start=False)
        st.arm_prestart_disconnect()        # Frist (neu) starten; ein Start hebt sie auf
        return snap(st)


@router.post("/training/start")
async def training_start(request: Request):
    st = S(request)
    data = await body_json(request)
    if data.get("confirm") is not True:
        raise err(400, "Sicherheitsbestätigung fehlt: {\"confirm\": true} (Not-Stopp-Schlüssel in Reichweite, "
                       "Band frei)")
    async with st.lock:
        if (st.require_load_id or "load_id" in data) and data.get("load_id") != st.load_id:
            raise err(409, "Das geladene Training hat sich geändert. Bitte erneut prüfen und bestätigen.")
        eng = need_engine(st)
        await ensure_band_for_start(st, eng)
        if getattr(eng, "sport", "run") == "bike":
            st.trainer_service.cancel_timer()
        else:
            st.cancel_prestart_disconnect()
        await eng.start()
        return snap(st)


@router.post("/training/pause")
async def training_pause(request: Request):
    st = S(request)
    await need_engine(st).pause()
    return snap(st)


@router.post("/training/resume")
async def training_resume(request: Request):
    st = S(request)
    eng = need_engine(st)
    st._resume_busy += 1            # die Überwachung der langen Pause trennt währenddessen nicht
    try:
        await ensure_link_for_resume(st, eng)
        await eng.resume()
    finally:
        st._resume_busy -= 1
    return snap(st)


async def ensure_link_for_resume(st: AppState, eng) -> None:
    """„Fortsetzen“ nach gewolltem Trennen in der langen Pause (Entscheidung des Nutzers 06.12.2026): zuerst verbinden und
    vorbereiten (derselbe Weg wie beim Start: `connect_band()` + `prepare_band()` bzw. Rolle verbinden; die Rolle fordert beim
    Fortsetzen die Steuerung wieder an), danach das normale Fortsetzen. Scheitert das Verbinden, bleibt das Training
    pausiert (Verbindung sauber getrennt, nichts gesendet). Aufgestaute Befehle gibt es nicht."""
    if eng.state != EngineState.paused:
        return
    if getattr(eng, "sport", "run") == "bike":
        svc = st.trainer_service
        if svc.status()["connected"]:
            return
        try:
            await svc.connect()
        except Exception as e:      # noqa: BLE001
            await svc.disconnect()
            log.warning("Fortsetzen: Verbindung zur Rolle fehlgeschlagen: %s: %s", type(e).__name__, e)
            raise err(503, "Verbindung zur Rolle fehlgeschlagen "
                           f"({str(e) or type(e).__name__}). Ist die Rolle eingeschaltet und in Reichweite? "
                           "Das Training bleibt pausiert.") from e
        return
    tm = st.tm
    if tm.connected:
        return
    if tm.link_recovering:
        raise err(409, "Die Verbindung zum Laufband wird gerade wiederhergestellt - bitte kurz warten und erneut fortsetzen")
    seq = tm.stop_seq
    try:
        await st.connect_band()
        rep = await eng.prepare_band()
    except EngineError:
        raise
    except Exception as e:      # noqa: BLE001
        await st.release_link(eng)
        log.warning("Fortsetzen: Verbindung/Vorbereitung des Laufbands fehlgeschlagen: %s: %s", type(e).__name__, e)
        raise err(503, "Verbindung zum Laufband fehlgeschlagen "
                       f"({str(e) or type(e).__name__}). Ist das Band eingeschaltet und in Reichweite, und nutzt keine "
                       "andere App die Bluetooth-Verbindung? Das Training bleibt pausiert.") from e
    if tm.stop_seq != seq:
        raise err(409, "STOP wurde während des Verbindens ausgelöst - Fortsetzen abgebrochen. Zum Fortsetzen erneut drücken")
    if tm.fault or not rep.ready:
        why = "Hardwarefehler gemeldet" if tm.fault else ("; ".join(rep.messages) or "Laufband nicht startbereit")
        await st.release_link(eng)
        raise err(409, f"{why}. Das Training bleibt pausiert.")


@router.post("/training/skip")
async def training_skip(request: Request):
    st = S(request)
    await need_engine(st).skip()
    return snap(st)


@router.post("/training/adjust")
async def training_adjust(request: Request):
    """Handversatz bis zum Trainingsende: `speed_delta_pct` (Prozent, |x| <= 20) / `speed_delta_kmh` / `incline_delta_pct` (relativ) oder
    `{"reset": "speed"|"incline"|"all"}`."""
    st = S(request)
    data = await body_json(request)
    eng = need_engine(st)
    reset = data.get("reset")
    if reset is not None:
        if reset not in ("speed", "incline", "all"):
            raise err(400, "reset: \"speed\", \"incline\" oder \"all\" erwartet")
        await eng.reset_offsets(reset, "App")
        return snap(st)
    dv = finite(data, "speed_delta_kmh", MAX_DELTA_KMH)
    dp = finite(data, "speed_delta_pct", MAX_SPEED_DELTA_PCT)
    di = finite(data, "incline_delta_pct", MAX_DELTA_PCT)
    if dv is None and dp is None and di is None:
        raise err(400, "speed_delta_pct, speed_delta_kmh und/oder incline_delta_pct (oder reset) erforderlich")
    # Tempo und Steigung gehen ausschließlich durch die Engine (SafetyGuard, Steigungsregel)
    if dp:
        await eng.adjust_speed_pct(dp, "App")
    if dv:
        await eng.adjust_speed(dv, "App")
    if di:
        await eng.adjust_incline(di, "App")
    return snap(st)


@router.post("/training/set_speed")
async def training_set_speed(request: Request):
    """Nur Strecke ablaufen: Tempo über die App. `{"speed_kmh": 10|12|15}` (Schnellwahl) oder `{"delta_kmh": 0.5|-0.5}` oder `{"delta_pct": 5|-5}`
    (gegen das aktuelle Soll am Band). Alles Weitere prüft die Engine (SafetyGuard, Zustand, Band, ERG)."""
    st = S(request)
    data = await body_json(request)
    v = finite(data, "speed_kmh", 30.0)
    d = finite(data, "delta_kmh", 5.0)
    dp = finite(data, "delta_pct", MAX_SPEED_DELTA_PCT)
    if sum(x is not None for x in (v, d, dp)) != 1:
        raise err(400, "genau eines von speed_kmh (Schnellwahl), delta_kmh (±0,5) oder delta_pct (z. B. ±5) erforderlich")
    await need_engine(st).set_walk_speed(v, d, "App", delta_pct=dp)
    return snap(st)


@router.put("/training/erg")
@router.post("/training/erg")
async def training_erg(request: Request):
    """ERG-Modus: `{"enabled": false}` (keine Tempo-/Steigungsbefehle mehr) oder `{"enabled": true, "confirm": true}`
    (Plan + Versatz wird sofort gesendet)."""
    st = S(request)
    data = await body_json(request)
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        raise err(400, "enabled (true/false) erforderlich")
    if enabled and data.get("confirm") is not True:
        raise err(400, "Bestätigung fehlt: {\"confirm\": true} (das Tempo wird am Band gesetzt)")
    await need_engine(st).set_erg(enabled, confirm=data.get("confirm") is True)
    return snap(st)


def need_bike(st: AppState):
    eng = need_engine(st)
    if getattr(eng, "sport", "run") != "bike":
        raise err(409, "Kein Radtraining geladen")
    return eng


@router.put("/training/bike/mode")
async def training_bike_mode(request: Request):
    st = S(request)
    data = await body_json(request)
    if data.get("mode") not in ("erg", "sim"):
        raise err(400, "mode: erg oder sim erwartet")
    await need_bike(st).set_bike_mode(data["mode"])
    return snap(st)


@router.put("/training/bike/target_power")
async def training_bike_power(request: Request):
    st = S(request)
    data = await body_json(request)
    watts = finite(data, "watts", 10000)
    if watts is None or watts < 0:
        raise err(400, "watts: nichtnegative Zahl erwartet")
    await need_bike(st).set_target_power(watts)
    return snap(st)


@router.post("/training/bike/gear")
async def training_bike_gear(request: Request):
    st = S(request)
    data = await body_json(request)
    delta = data.get("delta")
    if type(delta) is not int or delta not in (-1, 1):
        raise err(400, "delta: -1 oder 1 erwartet")
    await need_bike(st).shift_gear(delta)
    return snap(st)


@router.post("/training/island_mode")
async def training_island_mode(request: Request):
    """H11b: Insel-Modus während des Trainings wechseln: `{"mode": "scenery"|"follow"|"terrain", "confirm": bool,
    "terrain_strength_pct"?: 0-100}`. Ändert der Wechsel die Bandsteigung (ERG an, Band läuft), antwortet der Server
    ohne `confirm` mit 409 und `preview` {incline_pct, current_pct}; mit `confirm: true` wird gewechselt. Die Steigung
    geht danach nur über den Engine-Pfad (SafetyGuard) ans Band; Tempo bleibt unverändert."""
    st = S(request)
    data = await body_json(request)
    mode, strength = data.get("mode"), data.get("terrain_strength_pct")
    if mode not in ISLAND_MODE_COURSE_IDS:
        raise err(400, "mode: scenery, follow oder terrain erwartet")
    if strength is not None and (isinstance(strength, bool) or not isinstance(strength, (int, float))
                                 or not math.isfinite(strength) or not 0 <= strength <= 100):
        raise err(400, "terrain_strength_pct: Zahl von 0 bis 100 erwartet")
    confirm = data.get("confirm")
    if confirm is not None and not isinstance(confirm, bool):
        raise err(400, "confirm: true oder false erwartet")
    eng = need_engine(st)
    chosen = getattr(eng, "course3d_choice", None) or {}
    island = catalog3d.island_of(archipelago_mod.split_course_id(chosen.get("id"))[0]) or catalog3d.DEFAULT_ISLAND      # H16b: der Wechsel bleibt auf derselben Insel
    arch = getattr(eng, "_arch", None)
    if arch is not None:        # H16a: auf dem Archipel gilt die Insel unter der Figur
        island = arch.tracker.island_at(eng._distance)
    try:
        cid = catalog3d.ISLANDS[island][mode]
        course = await asyncio.to_thread(catalog3d.get_course, archipelago_mod.extended_id(cid) if arch is not None else cid)
    except Course3DError as e:
        raise err(500, "Insel-Kurs nicht verfügbar") from e
    try:
        await eng.set_island_mode(mode, course, strength=strength, confirm=confirm is True)
    except ConfirmRequired as e:
        return JSONResponse({"detail": str(e), "needs_confirm": True, "preview": e.preview}, status_code=409)
    return snap(st)


@router.post("/training/take_control")
async def training_take_control(request: Request):
    """„Steuerung übernehmen“ aus dem Zustand „nur beobachten“ (Bestätigung Pflicht)."""
    st = S(request)
    data = await body_json(request)
    if data.get("confirm") is not True:
        raise err(400, "Bestätigung fehlt: {\"confirm\": true}")
    await need_engine(st).take_control()
    return snap(st)


@router.post("/training/stop")
async def training_stop(request: Request):
    st = S(request)
    eng = need_engine(st)
    if getattr(eng, "sport", "run") != "bike":
        await st.connect_for_stop()
    ok = await eng.stop()
    return {"stop_confirmed": bool(ok), "snapshot": snap(st)}


@router.post("/stop")
async def emergency_stop(request: Request):
    """Not-STOP: nie Sperre, nie 409, nie auf andere Befehle warten."""
    return JSONResponse(await S(request).emergency_stop())


# --------------------------------------------------------------------------- Nur Simulator
sim_router = APIRouter(prefix="/api/sim")
SIM_MAX_DISCONNECT_S = 120.0


@sim_router.post("/disconnect")
async def sim_disconnect(request: Request):
    """Nur mit `--sim` registriert (im echten Betrieb 404): simuliert einen Verbindungsabbruch der angegebenen
    Dauer (Sekunden Simulationszeit), danach darf die Wiederverbindung gelingen. Für Tests und Screenshots."""
    st = S(request)
    data = await body_json(request)
    seconds = finite(data, "seconds", SIM_MAX_DISCONNECT_S)
    if seconds is None or seconds <= 0:
        raise err(400, "seconds (> 0) erforderlich")
    dev = st.sim_device
    if dev is None:
        raise err(409, "Kein Simulator aktiv")
    dev.allow_reconnect = False
    dev.inject_disconnect()

    async def later() -> None:
        await asyncio.sleep(seconds / st.time_scale)
        dev.allow_reconnect = True

    st.sim_tasks = getattr(st, "sim_tasks", set())
    t = asyncio.get_running_loop().create_task(later())
    st.sim_tasks.add(t)
    t.add_done_callback(st.sim_tasks.discard)
    return {"disconnect_s": seconds}


@sim_router.post("/console")
async def sim_console(request: Request):
    """Nur mit `--sim`: Eingabe an der Konsole des simulierten Laufbands (`speed_kmh` und/oder `incline_pct`)."""
    st = S(request)
    data = await body_json(request)
    v = finite(data, "speed_kmh", 25.0)
    i = finite(data, "incline_pct", 20.0)
    if v is None and i is None:
        raise err(400, "speed_kmh und/oder incline_pct erforderlich")
    dev = st.sim_device
    if dev is None:
        raise err(409, "Kein Simulator aktiv")
    if (v is not None and not dev.console_set_speed(v)) or (i is not None and not dev.console_set_incline(i)):
        raise err(409, "Das Band läuft nicht")
    return {"speed_kmh": dev.speed_set, "incline_pct": dev.incline_set}


@sim_router.post("/console_belt")
async def sim_console_belt(request: Request):
    """Nur mit `--sim`: Start oder Stopp an der Konsole des simulierten Laufbands (`{"action": "start"|"stop",
    "speed_kmh"?, "works_after_init"?}`), ohne dass die App einen Befehl sendet. Wie am echten Gerät ignoriert der
    Simulator den Konsolenstart nach dem FTMS-Init der App (409); `works_after_init: true` schaltet das für den Fallback-Test
    ein (Start an der Konsole wird dann trotzdem angenommen)."""
    st = S(request)
    data = await body_json(request)
    action = data.get("action")
    if action not in ("start", "stop"):
        raise err(400, "action: start oder stop erwartet")
    v = finite(data, "speed_kmh", 25.0)
    dev = st.sim_device
    if dev is None:
        raise err(409, "Kein Simulator aktiv")
    if action == "start":
        if data.get("works_after_init") is True:
            dev.console_start_after_init = True
        if not dev.console_start(v):
            raise err(409, "Das Band steht nicht in QSWaitForStart* oder die Konsole ignoriert den Start "
                           "(Fernsteuerung durch die App aktiv)")
    elif not dev.console_stop():
        raise err(409, "Das Band läuft nicht")
    return {"state": dev.state, "speed_kmh": dev.speed_set}
