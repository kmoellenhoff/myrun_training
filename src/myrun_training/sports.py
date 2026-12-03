# SPDX-License-Identifier: EUPL-1.2
"""Sport capabilities exposed to API clients."""

BIKE_AVAILABLE = True


def sports():
    return [{"id": "run", "name": "Laufen", "device": "treadmill", "available": True},
            {"id": "bike", "name": "Radfahren", "device": "trainer", "available": BIKE_AVAILABLE}]
