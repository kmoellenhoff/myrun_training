# SPDX-License-Identifier: EUPL-1.2
"""Verfügbare Sportarten für Startablauf und REST-API (/api/sports)."""

from __future__ import annotations

# Rad-Engine und Rollen-API sind fertig (codex/rad, über API/CLI/Simulator nutzbar). In der Oberfläche bleibt Radfahren
# „kommt bald“, bis die Rad-Oberfläche (Startablauf Schritt 3/4 für Rad, HUD, Live) gemergt ist; dann auf True stellen.
BIKE_AVAILABLE = False


def list_sports() -> list[dict]:
    """Liefert alle bekannten Sportarten im verbindlichen Format (docs/PLAN_CYCLING.md Abschnitt 5)."""
    return [
        {"id": "run", "name": "Laufen", "device": "treadmill", "available": True},
        {"id": "bike", "name": "Radfahren", "device": "trainer", "available": bool(BIKE_AVAILABLE)},
    ]
