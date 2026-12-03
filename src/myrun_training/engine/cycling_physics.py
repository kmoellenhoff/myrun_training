"""Reine, begrenzte Fahrphysik für die virtuelle Radgeschwindigkeit.

Alle Geschwindigkeiten sind in m/s, Steigungen in Prozent und Zeiten in Sekunden.
Die Funktionen senden keine Gerätebefehle und halten keinen Zustand.
"""

import math

GRAVITY = 9.81
AIR_DENSITY = 1.225
CDA = 0.32
CRR = 0.004
MAX_SPEED_MPS = 35.0
_MAX_STEP_S = 0.1


def _number(name: str, value: float, lower: float, upper: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} muss eine endliche Zahl sein")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} muss eine endliche Zahl sein") from exc
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"{name} außerhalb des gültigen Bereichs [{lower}, {upper}]")
    return value


def step_speed(speed_mps: float, power_w: float, dt_s: float,
               mass_kg: float, grade_pct: float) -> float:
    """Geschwindigkeit nach dt: Leistung, Luft-, Roll- und Hangkraft mit Trägheit.

    Bereiche: Tempo 0–35 m/s, Leistung 0–2500 W, Zeit 0–3600 s,
    Gesamtmasse 20–400 kg und Steigung −30 bis +30 %. Große Zeitschritte
    werden intern in höchstens 0,1 s lange Schritte zerlegt. Am Stand wird
    die Antriebskraft bei 1 m/s begrenzt; Rückwärtsfahren ist ausgeschlossen.
    """
    speed = _number("speed_mps", speed_mps, 0, MAX_SPEED_MPS)
    power = _number("power_w", power_w, 0, 2500)
    dt = _number("dt_s", dt_s, 0, 3600)
    mass = _number("mass_kg", mass_kg, 20, 400)
    grade = _number("grade_pct", grade_pct, -30, 30)
    if dt == 0:
        return speed
    angle = math.atan(grade / 100.0)
    slope_force = mass * GRAVITY * math.sin(angle)
    rolling_force = mass * GRAVITY * CRR * math.cos(angle)
    count = math.ceil(dt / _MAX_STEP_S)
    step = dt / count
    for _ in range(count):
        drive = power / max(speed, 1.0)
        drag = 0.5 * AIR_DENSITY * CDA * speed * speed
        acceleration = (drive - drag - rolling_force - slope_force) / mass
        speed = min(MAX_SPEED_MPS, max(0.0, speed + acceleration * step))
    return speed


def gear_factor(gear: int = 12) -> float:
    """Monotoner Übersetzungsfaktor für 24 Gänge; Gang 12 entspricht 1."""
    if isinstance(gear, bool) or not isinstance(gear, int) or not 1 <= gear <= 24:
        raise ValueError("gear muss eine ganze Zahl von 1 bis 24 sein")
    return 2.0 ** ((gear - 12) / 12.0)


def slew(current: float, target: float, dt_s: float, rate: float) -> float:
    """Nähert current dem Ziel mit höchstens rate Einheiten je Sekunde an."""
    current = _number("current", current, -1e12, 1e12)
    target = _number("target", target, -1e12, 1e12)
    dt = _number("dt_s", dt_s, 0, 3600)
    rate = _number("rate", rate, 0, 1e12)
    delta = target - current
    change = min(abs(delta), rate * dt)
    return current + math.copysign(change, delta)
