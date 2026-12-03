# SPDX-License-Identifier: EUPL-1.2
"""Katalog der festen 3D-Kurse (Klaus Island, Vulkaninsel, Lagunen-Atoll, Nebelinsel, 400-m-Bahn, Beispielkurse).

Teure Erzeugung (Klaus Island) geschieht höchstens einmal je Prozess; die zurückgegebenen Kurse sind
gemeinsam genutzt und dürfen nicht verändert werden."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable
from importlib import resources

from .course3d import Course3DError, validate_course3d
from .island3d import klaus_island_course3d
from .lagoon_island import lagoon_island_course3d
from .nebel_island import nebel_island_course3d
from .track400 import generate_track400
from .volcano_island import volcano_island_course3d

ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")
_EXAMPLE_DIR = "examples3d"

# H16b: Inseln mit Wegenetz. Je Insel die Kurs-ID für jeden Insel-Modus (Kulisse | Weg folgt Band | Gelände); die Auswahl
# im Training nennt die Insel (`island`), der Modus-Wechsel im Lauf bleibt auf derselben Insel. Klaus Island ist die Vorgabe.
DEFAULT_ISLAND = "klaus_island"
ISLANDS: dict[str, dict[str, str]] = {
    "klaus_island": {"scenery": "klaus_island", "follow": "klaus_island_follow", "terrain": "klaus_island"},
    "vulkaninsel": {"scenery": "vulkaninsel", "follow": "vulkaninsel_follow", "terrain": "vulkaninsel"},
    "lagunen_atoll": {"scenery": "lagunen_atoll", "follow": "lagunen_atoll_follow", "terrain": "lagunen_atoll"},
    "nebelinsel": {"scenery": "nebelinsel", "follow": "nebelinsel_follow", "terrain": "nebelinsel"},
}


def island_of(course_id: str | None) -> str | None:
    """Insel zu einer Kurs-ID (auch der `_follow`-Variante); None für Kurse, die keine Insel sind."""
    for island, modes in ISLANDS.items():
        if course_id in modes.values():
            return island
    return None


_lock = threading.Lock()
_cache: dict[str, dict] = {}


def _example_files() -> dict[str, str]:
    """id (aus dem Dateinamen) -> Dateiname der Beispielkurse."""
    out: dict[str, str] = {}
    for entry in resources.files(__package__).joinpath(_EXAMPLE_DIR).iterdir():
        if entry.name.endswith(".json"):
            out[entry.name[:-5]] = entry.name
    return out


def _load_example(name: str) -> dict:
    text = resources.files(__package__).joinpath(_EXAMPLE_DIR, name).read_text(encoding="utf-8")
    return json.loads(text)


def _builders() -> dict[str, Callable[[], dict]]:
    b: dict[str, Callable[[], dict]] = {
        "klaus_island": lambda: klaus_island_course3d("island_fixed"),
        "klaus_island_follow": lambda: klaus_island_course3d("island_follow"),
        "vulkaninsel": lambda: volcano_island_course3d("island_fixed"),
        "vulkaninsel_follow": lambda: volcano_island_course3d("island_follow"),
        "lagunen_atoll": lambda: lagoon_island_course3d("island_fixed"),
        "lagunen_atoll_follow": lambda: lagoon_island_course3d("island_follow"),
        "nebelinsel": lambda: nebel_island_course3d("island_fixed"),
        "nebelinsel_follow": lambda: nebel_island_course3d("island_follow"),
        "track_400": generate_track400,
    }
    return b


def _example_ids() -> dict[str, str]:
    """Kurs-id (aus dem Inhalt) -> Dateiname; liest die kleinen Dateien einmalig."""
    key = "__examples__"
    with _lock:
        if key not in _cache:
            _cache[key] = {}
            for fname in sorted(_example_files().values()):
                d = _load_example(fname)
                _cache[key][d["id"]] = fname
        return _cache[key]


def course_ids() -> list[str]:
    return list(_builders()) + sorted(i for i in _example_ids() if i not in _builders())


def get_course(course_id: str) -> dict:
    """Kurs zur id; `Course3DError`, wenn unbekannt. Ergebnis ist zwischengespeichert (nicht verändern)."""
    if not isinstance(course_id, str) or not ID_RE.fullmatch(course_id):
        raise Course3DError("Unbekannter 3D-Kurs")
    with _lock:
        hit = _cache.get(course_id)
    if hit is not None:
        return hit
    builders = _builders()
    if course_id.endswith("_archipel"):       # H16a: Inselkurs mit Fähre (nicht in der Kursliste)
        from .archipelago import extend_course
        base = course_id[:-len("_archipel")]
        if island_of(base) is None:
            raise Course3DError("Unbekannter 3D-Kurs")
        course = extend_course(get_course(base))
        with _lock:
            return _cache.setdefault(course_id, course)
    if course_id in builders:
        course = builders[course_id]()
    elif course_id in _example_ids():
        course = _load_example(_example_ids()[course_id])
    else:
        raise Course3DError("Unbekannter 3D-Kurs")
    if island_of(course_id) and course.get("network"):
        from .network import bidirectional_network
        course["network"] = bidirectional_network(course["network"])
    validate_course3d(course)
    with _lock:
        return _cache.setdefault(course_id, course)


def list_courses() -> list[dict]:
    """Kurzliste: id, name, kind, length_m und ggf. routes (erzeugt Klaus Island beim ersten Aufruf)."""
    out = []
    for cid in course_ids():
        c = get_course(cid)
        item = {"id": c["id"], "name": c["name"], "kind": c["kind"], "length_m": c["length_m"]}
        routes = (c.get("network") or {}).get("routes")
        if routes:      # H11b: wählbare Routen des Wegenetzes (ohne den ganzen Kurs zu laden)
            item["routes"] = [{"id": r["id"], "name": r["name"], "length_m": r["length_m"]} for r in routes]
        out.append(item)
    return out
