# SPDX-License-Identifier: EUPL-1.2
"""Geplante Laufeinheiten aus der dokumentierten Intervals.icu-Kalender-API lesen."""

from __future__ import annotations

import asyncio
import json
import stat
from datetime import date
from pathlib import Path

import httpx

EVENTS_URL = "https://intervals.icu/api/v1/athlete/0/events"
MAX_RESPONSE_BYTES = 2_000_000


class CalendarError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def read_api_key(path: Path) -> str:
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 512:
            raise CalendarError(503, "Intervals.icu-Schlüsseldatei benötigt Rechte 600.")
        key = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        raise CalendarError(503, "Für dieses Profil ist kein Intervals.icu-Schlüssel hinterlegt.") from None
    except (OSError, UnicodeError):
        raise CalendarError(503, "Intervals.icu-Schlüsseldatei ist nicht lesbar.") from None
    if not key or any(not 33 <= ord(char) <= 126 for char in key):
        raise CalendarError(503, "Intervals.icu-Schlüsseldatei enthält keinen gültigen Schlüssel.")
    return key


async def running_events(key: str, start: date, end: date, *, include_fit: bool = False, sport: str = "run") -> list[dict]:
    if sport not in ("run", "bike"):
        raise ValueError("sport muss run oder bike sein")
    types = ("Run", "TrailRun", "VirtualRun", "Treadmill") if sport == "run" else (
        "Ride", "VirtualRide", "EBikeRide", "MountainBikeRide", "GravelRide")
    params = {"category": "WORKOUT", "oldest": start.isoformat(), "newest": end.isoformat()}
    if include_fit:
        params.update(ext="fit", resolve="true")
    try:
        async with asyncio.timeout(10), httpx.AsyncClient(follow_redirects=False) as client:
            async with client.stream("GET", EVENTS_URL, params=params, auth=("API_KEY", key)) as response:
                if response.status_code in (401, 403):
                    raise CalendarError(502, "Intervals.icu hat den Zugriff abgelehnt. API-Schlüssel prüfen.")
                if response.status_code == 429:
                    raise CalendarError(503, "Intervals.icu meldet zu viele Anfragen. Bitte später erneut laden.")
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise CalendarError(502, "Die Kalenderantwort von Intervals.icu ist zu groß.")
                    data.extend(chunk)
        events = json.loads(data)
    except (httpx.HTTPError, TimeoutError):
        raise CalendarError(502, "Kalender bei Intervals.icu derzeit nicht abrufbar.") from None
    except (UnicodeError, ValueError, RecursionError):
        raise CalendarError(502, "Intervals.icu hat ungültige Kalenderdaten geliefert.") from None
    if not isinstance(events, list):
        raise CalendarError(502, "Intervals.icu hat eine unbekannte Kalenderantwort geliefert.")

    runs = []
    for event in events:
        if not isinstance(event, dict) or event.get("category") != "WORKOUT" or event.get("type") not in types:
            continue
        event_id, local_start = event.get("id"), event.get("start_date_local")
        if type(event_id) is not int or not 0 < event_id < 10**19 or not isinstance(local_start, str):
            continue
        try:
            day = date.fromisoformat(local_start[:10])
        except ValueError:
            continue
        if start <= day <= end:
            runs.append({**event, "date": day.isoformat()})
    return sorted(runs, key=lambda event: (event["start_date_local"], event["id"]))
