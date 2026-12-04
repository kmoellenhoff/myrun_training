# SPDX-License-Identifier: EUPL-1.2
"""Verfügbare Sportarten für Startablauf und REST-API (/api/sports)."""

from __future__ import annotations

# Rad-Engine, Rollen-API und Rad-Oberfläche (Startablauf, Rolle, 3D-HUD, Live, Historie, Radfigur) sind freigeschaltet.
BIKE_AVAILABLE = True


def list_sports() -> list[dict]:
    """Liefert alle bekannten Sportarten im verbindlichen Format (docs/PLAN_CYCLING.md Abschnitt 5)."""
    return [
        {"id": "run", "name": "Laufen", "device": "treadmill", "available": True},
        {"id": "bike", "name": "Radfahren", "device": "trainer", "available": bool(BIKE_AVAILABLE)},
    ]
