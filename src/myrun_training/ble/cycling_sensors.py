# SPDX-License-Identifier: EUPL-1.2
"""Lesende Cycling-Power- und Cycling-Speed-and-Cadence-Messungen.

Der Decoder besitzt pro Datenquelle eigenen Zustand. Ein Subscriber nutzt einen bereits
verbundenen Client; Lebensdauer und Verbindungsaufbau bleiben beim Aufrufer.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable

CYCLING_POWER_SERVICE = "00001818-0000-1000-8000-00805f9b34fb"
CYCLING_POWER_MEASUREMENT = "00002a63-0000-1000-8000-00805f9b34fb"
CSC_SERVICE = "00001816-0000-1000-8000-00805f9b34fb"
CSC_MEASUREMENT = "00002a5b-0000-1000-8000-00805f9b34fb"


@dataclass(frozen=True)
class CyclingSensorSample:
    power_w: int | None = None
    cadence_rpm: float | None = None
    speed_kmh: float | None = None


class CyclingSensorDecoder:
    """Dekodiert Messungen einer Quelle; erste Umdrehungswerte bilden die Basis.

    Zeitstempel und Kurbelzähler laufen bei 16 Bit über, Radzähler bei 32 Bit.
    Für Geschwindigkeit muss der Radumfang in Metern angegeben werden.
    """

    def __init__(self, wheel_circumference_m: float | None = None):
        if wheel_circumference_m is not None and wheel_circumference_m <= 0:
            raise ValueError("Radumfang muss positiv sein")
        self.wheel_circumference_m = wheel_circumference_m
        # Power und CSC können unterschiedliche Sensoren bzw. Zeitbasen enthalten.
        self._previous: dict[tuple[str, str], tuple[int, int]] = {}

    def reset(self) -> None:
        """Nach Verbindungsverlust aufrufen, damit alte Zähler nicht weiterverwendet werden."""
        self._previous.clear()

    def _rate(self, source: str, kind: str, revs: int, ticks: int, tick_hz: int) -> float | None:
        key = (source, kind)
        previous = self._previous.get(key)
        self._previous[key] = (revs, ticks)
        if previous is None:
            return None
        delta_ticks = (ticks - previous[1]) & 0xffff
        if not delta_ticks:
            return None
        bits = 32 if kind == "wheel" else 16
        delta_revs = (revs - previous[0]) & ((1 << bits) - 1)
        return delta_revs * tick_hz / delta_ticks

    def _sample(self, source: str, power: int | None, wheel, crank, wheel_hz: int) -> CyclingSensorSample:
        cadence = speed = None
        if wheel is not None:
            rate = self._rate(source, "wheel", *wheel, wheel_hz)
            if rate is not None and self.wheel_circumference_m is not None:
                speed = rate * self.wheel_circumference_m * 3.6
        if crank is not None:
            rate = self._rate(source, "crank", *crank, 1024)
            if rate is not None:
                cadence = rate * 60
        return CyclingSensorSample(power, cadence, speed)

    def feed_power(self, data) -> CyclingSensorSample | None:
        """Cycling Power Measurement (0x2A63), oder None bei verkürztem Paket."""
        try:
            data = bytes(data)
        except (TypeError, ValueError):
            return None
        if len(data) < 4:
            return None
        flags = int.from_bytes(data[:2], "little")
        power = int.from_bytes(data[2:4], "little", signed=True)
        pos = 4 + bool(flags & 1) + 2 * bool(flags & 4)
        wheel = crank = None
        if flags & 0x10:
            if len(data) < pos + 6:
                return None
            wheel = (int.from_bytes(data[pos:pos + 4], "little"), int.from_bytes(data[pos + 4:pos + 6], "little"))
            pos += 6
        if flags & 0x20:
            if len(data) < pos + 4:
                return None
            crank = (int.from_bytes(data[pos:pos + 2], "little"), int.from_bytes(data[pos + 2:pos + 4], "little"))
            pos += 4
        if len(data) < pos:
            return None
        return self._sample("power", power, wheel, crank, 2048)

    def feed_csc(self, data) -> CyclingSensorSample | None:
        """CSC Measurement (0x2A5B), oder None bei verkürztem Paket."""
        try:
            data = bytes(data)
        except (TypeError, ValueError):
            return None
        if not data:
            return None
        flags, pos = data[0], 1
        wheel = crank = None
        if flags & 1:
            if len(data) < pos + 6:
                return None
            wheel = (int.from_bytes(data[pos:pos + 4], "little"), int.from_bytes(data[pos + 4:pos + 6], "little"))
            pos += 6
        if flags & 2:
            if len(data) < pos + 4:
                return None
            crank = (int.from_bytes(data[pos:pos + 2], "little"), int.from_bytes(data[pos + 2:pos + 4], "little"))
        return self._sample("csc", None, wheel, crank, 1024)


class CyclingSensorSubscriber:
    """Abonniert ausgewählte Dienste an einem injizierten, verbundenen BLE-Client."""

    def __init__(self, client, callback: Callable[[CyclingSensorSample], None], *,
                 power: bool = True, csc: bool = True, wheel_circumference_m: float | None = None):
        self.client = client
        self.callback = callback
        self.decoder = CyclingSensorDecoder(wheel_circumference_m)
        self.characteristics = ([CYCLING_POWER_MEASUREMENT] if power else []) + ([CSC_MEASUREMENT] if csc else [])
        self._subscribed: list[str] = []

    def _power_notify(self, _sender, data) -> None:
        sample = self.decoder.feed_power(data)
        if sample is not None:
            self.callback(sample)

    def _csc_notify(self, _sender, data) -> None:
        sample = self.decoder.feed_csc(data)
        if sample is not None:
            self.callback(sample)

    async def start(self) -> None:
        try:
            for char in self.characteristics:
                if char not in self._subscribed:
                    await self.client.start_notify(char, self._power_notify if char == CYCLING_POWER_MEASUREMENT else self._csc_notify)
                    self._subscribed.append(char)
        except BaseException:
            await self.stop()
            raise

    async def stop(self) -> None:
        try:
            while self._subscribed:
                char = self._subscribed.pop()
                await self.client.stop_notify(char)
        finally:
            self.decoder.reset()
