# SPDX-License-Identifier: EUPL-1.2
"""Virtuelle Kurse (fiktive Rundkurse auf Wasser, Vorbild Zwift): Laden, Position entlang der Strecke, GPX.

Die Kursdateien liegen unter `courses/<id>.json` im Paket (`name`, `description`, `notice`, `length_m`,
`points: [[lat, lon], ...]`; erster und letzter Punkt sind gleich). Dieses Modul kennt kein Netzwerk."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from .errors import MyRunError

EARTH_R = 6_371_008.8
COURSE_DIR = Path(__file__).resolve().parent / "courses"
COURSE_ID_RE = re.compile(r"^[a-z0-9_]{1,32}$")
DEFAULT_COURSE = "klaus_island"
MAX_OFFSET_M = 1_000_000.0


class CourseError(MyRunError):
    """Kurs unbekannt oder Kursdatei ungültig."""


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(min(1.0, x)))


@dataclass
class Course:
    id: str
    name: str
    description: str
    notice: str
    points: list[tuple[float, float]]
    cum: list[float] = field(default_factory=list, repr=False)     # Strecke vom Start bis zum Punkt i (m)

    def __post_init__(self) -> None:
        if len(self.points) < 4 or self.points[0] != self.points[-1]:
            raise CourseError(f"Kurs „{self.id}“: mindestens 4 Punkte, geschlossen (erster = letzter Punkt)")
        for lat, lon in self.points:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise CourseError(f"Kurs „{self.id}“: Koordinate außerhalb des Bereichs")
        acc, self.cum = 0.0, [0.0]
        for a, b in zip(self.points, self.points[1:]):
            acc += haversine_m(a, b)
            self.cum.append(acc)

    @property
    def length_m(self) -> float:
        return self.cum[-1]

    def position_at(self, distance_m: float) -> tuple[float, float]:
        """(lat, lon) bei `distance_m` entlang des Kurses; über die Länge hinaus beginnt eine neue Runde."""
        d = math.fmod(distance_m, self.length_m)
        if d < 0:
            d += self.length_m
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= d:
                lo = mid
            else:
                hi = mid
        seg = self.cum[hi] - self.cum[lo]
        f = (d - self.cum[lo]) / seg if seg > 0 else 0.0
        (la0, lo0), (la1, lo1) = self.points[lo], self.points[hi]
        return la0 + (la1 - la0) * f, lo0 + (lo1 - lo0) * f

    def info(self) -> dict:
        """Kurzinfo für die API (ohne Punkte)."""
        lats, lons = [p[0] for p in self.points], [p[1] for p in self.points]
        return {"id": self.id, "name": self.name, "description": self.description, "notice": self.notice,
                "length_m": round(self.length_m, 1), "n_points": len(self.points), "fictional": True,
                "center": [round((min(lats) + max(lats)) / 2, 5), round((min(lons) + max(lons)) / 2, 5)]}

    def detail(self) -> dict:
        return {**self.info(), "points": [[round(a, 6), round(b, 6)] for a, b in self.points]}

    def to_gpx(self) -> str:
        """GPX 1.1 mit einem Track (für Strava „Route importieren“ o. ä.)."""
        pts = "\n".join(f'      <trkpt lat="{la:.7f}" lon="{lo:.7f}"></trkpt>' for la, lo in self.points)
        desc = escape(f"{self.description} {self.notice}".strip())
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<gpx version="1.1" creator="myrun_training" xmlns="http://www.topografix.com/GPX/1/1">\n'
                f'  <metadata>\n    <name>{escape(self.name)}</name>\n    <desc>{desc}</desc>\n  </metadata>\n'
                f'  <trk>\n    <name>{escape(self.name)}</name>\n    <desc>{desc}</desc>\n'
                f'    <trkseg>\n{pts}\n    </trkseg>\n  </trk>\n</gpx>\n')


def course_ids() -> list[str]:
    return sorted(p.stem for p in COURSE_DIR.glob("*.json") if COURSE_ID_RE.match(p.stem))


def load_course(course_id: str) -> Course:
    if not isinstance(course_id, str) or not COURSE_ID_RE.match(course_id):
        raise CourseError(f"Ungültige Kurs-ID {course_id!r}")
    path = COURSE_DIR / f"{course_id}.json"
    if not path.is_file():
        raise CourseError(f"Kurs „{course_id}“ nicht gefunden (vorhanden: {', '.join(course_ids()) or 'keine'})")
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        pts = [(float(a), float(b)) for a, b in d["points"]]
        return Course(id=course_id, name=str(d["name"]), description=str(d.get("description", "")),
                      notice=str(d.get("notice", "")), points=pts)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise CourseError(f"Kursdatei {path.name} nicht lesbar: {e}") from e


def list_courses() -> list[Course]:
    return [load_course(i) for i in course_ids()]
