# SPDX-License-Identifier: EUPL-1.2
"""BLE-Koordinator: eine gemeinsame Sperre für Scan- und Verbindungsaufbau-Vorgänge.

BlueZ verträgt Scannen und Verbinden gleichzeitig schlecht (Raspberry Pi mit einem Adapter, zwei Geräte:
Laufband und HF-Gurt). Wer scannt oder eine Verbindung aufbaut, hält dafür die Sperre; normale
Lese-/Schreibvorgänge auf bestehenden Verbindungen laufen unabhängig davon und nehmen sie nie.

Standardmäßig hat das Laufband Vorrang (`priority=True`): Wartet ein Vorrang-Vorgang, werden laufende
Nicht-Vorrang-Vorgänge (HF-Scan/-Verbindungsaufbau) abgebrochen (`OperationPreempted`), und neue
Nicht-Vorrang-Vorgänge warten, bis kein Vorrang-Vorgang mehr wartet oder läuft. Vorrang-Vorgänge laufen
untereinander der Reihe nach. Außerdem merkt sich der Koordinator, ob das Vorrang-Gerät gerade getrennt ist
(`priority_offline`): dann starten Nicht-Vorrang-Geräte keine Versuche. Eine explizite
Trainer-Vorrangübergabe lässt Laufband-Vorgänge bis zur Freigabe warten."""

from __future__ import annotations

import asyncio
import logging
import weakref
from contextlib import asynccontextmanager
from dataclasses import dataclass

from ..errors import MyRunError

log = logging.getLogger("myrun_training.ble")


class OperationPreempted(MyRunError):
    """Ein Nicht-Vorrang-Vorgang wurde für ein Trainingsgerät abgebrochen."""


@dataclass
class _Op:
    what: str
    task: asyncio.Task
    preempted: bool = False


class _LoopState:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.clear = asyncio.Event()        # gesetzt: kein Vorrang-Vorgang wartet/läuft
        self.clear.set()
        self.trainer_lock = asyncio.Lock()
        self.treadmill_allowed = asyncio.Event()
        self.treadmill_allowed.set()
        self.trainer_owner: object | None = None


class BleCoordinator:
    def __init__(self) -> None:
        # Zustand je Ereignisschleife (die globale Instanz überlebt mehrere Schleifen, z. B. in Tests)
        self._states: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopState]" = weakref.WeakKeyDictionary()
        self.current: str | None = None         # Beschreibung des laufenden Vorgangs (Diagnose)
        self.waiting = 0                        # Anzahl wartender Vorgänge
        self.priority_offline = False           # Vorrang-Gerät (Laufband) getrennt/verbindet sich neu
        self._prio = 0                          # wartende + laufende Vorrang-Vorgänge
        self._running: list[_Op] = []           # laufende Nicht-Vorrang-Vorgänge

    def _state(self) -> _LoopState:
        loop = asyncio.get_running_loop()
        st = self._states.get(loop)
        if st is None:
            st = self._states[loop] = _LoopState()
        return st

    @property
    def lock(self) -> asyncio.Lock:
        return self._state().lock

    @property
    def busy(self) -> bool:
        return self.current is not None

    def set_priority_offline(self, offline: bool) -> None:
        self.priority_offline = bool(offline)

    @asynccontextmanager
    async def trainer_priority(self):
        """Exklusive, explizite Vorrangübergabe für Gerät-Auswahl und Radtraining.

        Der zurückgegebene Schlüssel gilt nur bis zum Verlassen des Kontexts und nur
        in dieser Ereignisschleife. Laufende Laufband-Vorgänge dürfen fertig werden;
        neue warten, bis der Kontext auch bei Abbruch wieder freigegeben wird.
        """
        st = self._state()
        async with st.trainer_lock:
            owner = object()
            st.trainer_owner = owner
            st.treadmill_allowed.clear()
            try:
                yield owner
            finally:
                st.trainer_owner = None
                st.treadmill_allowed.set()

    @asynccontextmanager
    async def operation(self, what: str = "BLE-Vorgang", priority: bool = False, *, owner: object | None = None):
        """`async with coordinator.operation("Scan"): ...` - ein Vorgang nach dem anderen.
        Mit `priority=True` verdrängt der Vorgang laufende Nicht-Vorrang-Vorgänge."""
        st = self._state()
        if owner is not None and (not priority or owner is not st.trainer_owner):
            raise ValueError("Ungültiger oder abgelaufener Trainer-Vorrang")
        if priority:
            if owner is None:
                while True:
                    await st.treadmill_allowed.wait()
                    if st.trainer_owner is None:
                        break
            async with self._priority(st, what):
                yield
        else:
            async with self._normal(st, what):
                yield

    @asynccontextmanager
    async def _normal(self, st: _LoopState, what: str):
        self.waiting += 1
        try:
            while True:
                await st.clear.wait()
                await st.lock.acquire()
                if self._prio == 0:
                    break
                st.lock.release()           # ein Vorrang-Vorgang ist inzwischen dazugekommen
        finally:
            self.waiting -= 1
        op = _Op(what, asyncio.current_task())
        self._running.append(op)
        self.current = what
        try:
            yield
        except asyncio.CancelledError:
            if op.preempted and op.task.uncancel() == 0:
                raise OperationPreempted(f"{what} abgebrochen (Laufband hat Vorrang)") from None
            raise
        finally:
            self._running.remove(op)
            self.current = None
            st.lock.release()

    @asynccontextmanager
    async def _priority(self, st: _LoopState, what: str):
        self._prio += 1
        st.clear.clear()
        for op in list(self._running):
            op.preempted = True
            op.task.cancel()
        self.waiting += 1
        try:
            await st.lock.acquire()
        except BaseException:
            self._prio_done(st)
            raise
        finally:
            self.waiting -= 1
        self.current = what
        try:
            yield
        finally:
            self.current = None
            st.lock.release()
            self._prio_done(st)

    def _prio_done(self, st: _LoopState) -> None:
        self._prio -= 1
        if self._prio <= 0:
            self._prio = 0
            st.clear.set()


_GLOBAL = BleCoordinator()


def get_coordinator() -> BleCoordinator:
    """Globale Instanz (Standard für Laufband und HF-Monitor)."""
    return _GLOBAL
