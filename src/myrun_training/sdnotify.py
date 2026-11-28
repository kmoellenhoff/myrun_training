# SPDX-License-Identifier: EUPL-1.2
"""sd_notify ohne Abhängigkeit: Nachrichten an systemd über `$NOTIFY_SOCKET` (Unix-Datagram-Socket).

Ohne gesetzte Variable passiert nichts (Entwicklung, Tests, Simulator)."""

from __future__ import annotations

import asyncio
import logging
import os
import socket

log = logging.getLogger("myrun_training.sdnotify")

WATCHDOG_INTERVAL_S = 10.0      # bei WatchdogSec=30


def notify(message: str, env: dict | None = None) -> bool:
    """Sendet `message` (z. B. "READY=1") an systemd. False, wenn kein Socket gesetzt oder Senden fehlschlug."""
    addr = (os.environ if env is None else env).get("NOTIFY_SOCKET")
    if not addr or addr[0] not in ("/", "@"):
        return False
    if addr[0] == "@":
        addr = "\0" + addr[1:]          # abstrakter Namensraum
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as s:
            s.settimeout(1.0)
            s.sendto(message.encode("utf-8"), addr)
        return True
    except OSError as e:
        log.warning("sd_notify fehlgeschlagen: %s", e)
        return False


def watchdog_interval(env: dict | None = None) -> float:
    """Intervall für WATCHDOG=1: ein Drittel von $WATCHDOG_USEC, höchstens 10 s (Standard 10 s)."""
    raw = (os.environ if env is None else env).get("WATCHDOG_USEC")
    try:
        return max(0.5, min(WATCHDOG_INTERVAL_S, int(raw) / 3e6)) if raw else WATCHDOG_INTERVAL_S
    except ValueError:
        return WATCHDOG_INTERVAL_S


async def watchdog_loop(interval_s: float | None = None) -> None:
    """Task der Ereignisschleife: sendet regelmäßig WATCHDOG=1. Hängt die Schleife, bleibt es aus."""
    iv = watchdog_interval() if interval_s is None else interval_s
    while True:
        notify("WATCHDOG=1")
        await asyncio.sleep(iv)
