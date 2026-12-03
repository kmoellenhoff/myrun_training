# SPDX-License-Identifier: EUPL-1.2
"""Reine FTMS-Indoor-Bike-Codecs; keine Gerätekommunikation oder Sicherheitsregelung."""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from ..errors import CommandNotAllowed


def _uuid(short: int) -> str:
    return f"0000{short:04x}-0000-1000-8000-00805f9b34fb"


FTMS_SERVICE = _uuid(0x1826)
INDOOR_BIKE_DATA = _uuid(0x2AD2)
FITNESS_MACHINE_FEATURE = _uuid(0x2ACC)
SUPPORTED_POWER_RANGE = _uuid(0x2AD8)
SUPPORTED_INCLINATION_RANGE = _uuid(0x2AD5)
FTMS_CONTROL_POINT = _uuid(0x2AD9)
FITNESS_MACHINE_STATUS = _uuid(0x2ADA)

OP_REQUEST_CONTROL = 0x00
OP_TARGET_POWER = 0x05
OP_START = 0x07
OP_STOP_PAUSE = 0x08
OP_SIMULATION = 0x11
ALLOWED_OPCODES = frozenset({OP_REQUEST_CONTROL, OP_TARGET_POWER, OP_START, OP_STOP_PAUSE, OP_SIMULATION})


@dataclass(frozen=True)
class IndoorBikeData:
    flags: int
    speed_kmh: float | None = None
    average_speed_kmh: float | None = None
    cadence_rpm: float | None = None
    average_cadence_rpm: float | None = None
    distance_m: int | None = None
    resistance_level: int | None = None
    power_w: int | None = None
    average_power_w: int | None = None
    total_energy_kcal: int | None = None
    energy_per_hour_kcal: int | None = None
    energy_per_minute_kcal: int | None = None
    heart_rate_bpm: int | None = None
    metabolic_equivalent: float | None = None
    elapsed_time_s: int | None = None
    remaining_time_s: int | None = None


def parse_indoor_bike_data(data: bytes) -> IndoorBikeData:
    if len(data) < 2:
        raise ValueError("Indoor Bike Data: Flags fehlen")
    flags = int.from_bytes(data[:2], "little")
    if flags & 0xE000:
        raise ValueError("Indoor Bike Data: reservierte Flags gesetzt")
    pos = 2
    values: dict = {}

    def read(name: str, size: int, scale: float = 1, signed: bool = False) -> None:
        nonlocal pos
        if len(data) < pos + size:
            raise ValueError(f"Indoor Bike Data: {name} unvollständig")
        value = int.from_bytes(data[pos:pos + size], "little", signed=signed)
        values[name] = value if scale == 1 else value * scale
        pos += size

    if not flags & 1:
        read("speed_kmh", 2, .01)
    for bit, name, size, scale, signed in (
        (1, "average_speed_kmh", 2, .01, False),
        (2, "cadence_rpm", 2, .5, False),
        (3, "average_cadence_rpm", 2, .5, False),
        (4, "distance_m", 3, 1, False),
        (5, "resistance_level", 2, 1, True),
        (6, "power_w", 2, 1, True),
        (7, "average_power_w", 2, 1, True),
    ):
        if flags & (1 << bit):
            read(name, size, scale, signed)
    if flags & (1 << 8):
        read("total_energy_kcal", 2)
        read("energy_per_hour_kcal", 2)
        read("energy_per_minute_kcal", 1)
    for bit, name, size, scale in (
        (9, "heart_rate_bpm", 1, 1), (10, "metabolic_equivalent", 1, .1),
        (11, "elapsed_time_s", 2, 1), (12, "remaining_time_s", 2, 1),
    ):
        if flags & (1 << bit):
            read(name, size, scale)
    if pos != len(data):
        raise ValueError("Indoor Bike Data: unerwartete zusätzliche Bytes")
    return IndoorBikeData(flags=flags, **values)


@dataclass(frozen=True)
class FitnessMachineFeature:
    machine_features: int
    target_settings: int

    @property
    def target_power_supported(self) -> bool:
        return bool(self.target_settings & (1 << 3))

    @property
    def simulation_supported(self) -> bool:
        return bool(self.target_settings & (1 << 13))


def parse_feature(data: bytes) -> FitnessMachineFeature:
    if len(data) != 8:
        raise ValueError("Fitness Machine Feature muss acht Bytes enthalten")
    return FitnessMachineFeature(*struct.unpack("<II", data))


@dataclass(frozen=True)
class SupportedRange:
    minimum: float
    maximum: float
    increment: float


def _parse_range(data: bytes, scale: float) -> SupportedRange:
    if len(data) != 6:
        raise ValueError("Unterstützter Bereich muss sechs Bytes enthalten")
    minimum, maximum, increment = struct.unpack("<hhH", data)
    if minimum > maximum or increment == 0:
        raise ValueError("Ungültiger unterstützter Bereich")
    return SupportedRange(minimum * scale, maximum * scale, increment * scale)


def parse_power_range(data: bytes) -> SupportedRange:
    return _parse_range(data, 1)


def parse_inclination_range(data: bytes) -> SupportedRange:
    return _parse_range(data, .1)


def request_control_payload() -> bytes:
    return bytes([OP_REQUEST_CONTROL])


def start_payload() -> bytes:
    return bytes([OP_START])


def pause_payload() -> bytes:
    return bytes([OP_STOP_PAUSE, 0x02])


def target_power_payload(watts: int) -> bytes:
    if isinstance(watts, bool) or not isinstance(watts, int) or not 0 <= watts <= 32767:
        raise ValueError("Ungültige Zielleistung")
    return bytes([OP_TARGET_POWER]) + struct.pack("<h", watts)


def _scaled(value: float, factor: int, minimum: int, maximum: int) -> int:
    if not math.isfinite(value):
        raise ValueError("Nicht endlicher Simulationsparameter")
    raw = round(value * factor)
    if not minimum <= raw <= maximum:
        raise ValueError("Simulationsparameter außerhalb des FTMS-Bereichs")
    return raw


def simulation_payload(wind_speed_m_s: float, grade_pct: float,
                       rolling_resistance: float, wind_resistance: float) -> bytes:
    return bytes([OP_SIMULATION]) + struct.pack(
        "<hhBB", _scaled(wind_speed_m_s, 1000, -32768, 32767),
        _scaled(grade_pct, 100, -32768, 32767),
        _scaled(rolling_resistance, 10000, 0, 255),
        _scaled(wind_resistance, 100, 0, 255))


def check_control_point_payload(payload: bytes) -> bytes:
    p = bytes(payload)
    if p in (request_control_payload(), start_payload(), pause_payload()):
        return p
    if len(p) == 3 and p[0] == OP_TARGET_POWER and struct.unpack_from("<h", p, 1)[0] >= 0:
        return p
    if len(p) == 7 and p[0] == OP_SIMULATION:
        return p
    raise CommandNotAllowed(f"FTMS-Rollenbefehl nicht erlaubt: {p.hex(' ')}")


@dataclass(frozen=True)
class ControlPointResponse:
    request_opcode: int
    result_code: int

    @property
    def success(self) -> bool:
        return self.result_code == 1


def parse_control_point_response(data: bytes, expected_opcode: int) -> ControlPointResponse:
    if (expected_opcode not in ALLOWED_OPCODES or len(data) != 3 or data[0] != 0x80
            or data[1] != expected_opcode or data[2] not in range(1, 6)):
        raise ValueError("Ungültige oder nicht passende FTMS-Steuerpunktantwort")
    return ControlPointResponse(data[1], data[2])


@dataclass(frozen=True)
class MachineStatus:
    opcode: int
    parameters: bytes


def parse_machine_status(data: bytes) -> MachineStatus:
    if not data:
        raise ValueError("Machine Status ist leer")
    return MachineStatus(data[0], bytes(data[1:]))
