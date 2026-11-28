# SPDX-License-Identifier: EUPL-1.2
"""BLE-Koordinator: eine gemeinsame Sperre für Scan- und Verbindungsaufbau-Vorgänge.

BlueZ verträgt Scannen und Verbinden gleichzeitig schlecht (Raspberry Pi mit einem Adapter, zwei Geräte:
Laufband und HF-Gurt). Wer scannt oder eine Verbindung aufbaut, hält dafür die Sperre; normale
Lese-/Schreibvorgänge auf bestehenden Verbindungen laufen unabhängig davon und nehmen sie nie."""

from __future__ import annotations

import asyncio
import logging
import weakref
from contextlib import asynccontextmanager

log = logging.getLogger("myrun_training.ble")


class BleCoordinator:
    def __init__(self) -> None:
        # eine Sperre je Ereignisschleife (die globale Instanz überlebt mehrere Schleifen, z. B. in Tests)
        self._locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = weakref.WeakKeyDictionary()
        self.current: str | None = None         # Beschreibung des laufenden Vorgangs (Diagnose)
        self.waiting = 0                        # Anzahl wartender Vorgänge

    @property
    def lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lk = self._locks.get(loop)
        if lk is None:
            lk = self._locks[loop] = asyncio.Lock()
        return lk

    @property
    def busy(self) -> bool:
        return self.current is not None

    @asynccontextmanager
    async def operation(self, what: str = "BLE-Vorgang"):
        """`async with coordinator.operation("Scan"): ...` - ein Vorgang nach dem anderen."""
        lk = self.lock
        self.waiting += 1
        try:
            await lk.acquire()
        finally:
            self.waiting -= 1
        self.current = what
        try:
            yield
        finally:
            self.current = None
            lk.release()


_GLOBAL = BleCoordinator()


def get_coordinator() -> BleCoordinator:
    """Globale Instanz (Standard für Laufband und HF-Monitor)."""
    return _GLOBAL
