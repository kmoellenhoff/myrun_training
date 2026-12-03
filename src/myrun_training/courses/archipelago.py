# SPDX-License-Identifier: EUPL-1.2
"""H16a: Klaus-Archipel – Inseln, Fähranleger und Überfahrten (Speedboot) als Übergangskanten zwischen Inselnetzen.

Jede Insel bleibt ein eigener `course3d` (eigenes Gelände, Wegenetz und `geo`-Lage). Dieses Modul

- ergänzt je Insel die Fähre: **erweiterter Inselkurs** (`<id>_archipel`, aus dem Katalog) mit der Kreuzung „Fähre / Weiter auf der
  Küste“ (die Küstenkante am Steg wird geteilt: Knoten `n_faehre`), Stegkanten `steg_ab` (Küste → Anleger `n_anleger`) und `steg_an`
  (Anleger `n_anleger_an` → Küste) sowie zwei reinen Anzeigekanten `ueberfahrt_ab` / `ueberfahrt_an` (offenes Wasser im
  Zeitraffer, `display_scale`), die der Browser für die Bootsfahrt braucht;
- beschreibt die **Übergangskanten** (`TRANSFERS`: from_course/from_node → to_course/to_node, 20 m gelaufene Strecke, Stil
  `speedboat`; `bridge` ist als zweiter Stil vorbereitet);
- baut das **Archipel-Netz** (`merged_network`): beide Inselnetze mit Inselpräfix (`<insel>/<id>`) plus Übergangskanten, darauf
  läuft der `ArchipelagoTracker` (ein `RouteTracker`; nach außen sprechen Position, Kreuzung und Zusammenfassung die lokalen
  Kanten-IDs der Inseln und nennen die Insel je Kante).

Die Überfahrt unterbricht das Laufen nicht: sie ist eine Kante von 20 m gelaufener Strecke (die ersten `FIRST_M` m im Bild der
Abfahrtsinsel, der Rest im Bild der Zielinsel). Ohne Wahl an der Fähr-Kreuzung bleibt es auf der Insel (Vorgabe = Küste).
Reine Anzeige und Rechenlogik: keine Befehle ans Laufband.

Mehrere Verbindungen je Insel: jede Verbindung (`SITES[insel]`) ist eine „Stelle“ mit eigener Kreuzung, eigenem Steg und eigenen Anzeigekanten.
Die erste Stelle jeder Insel behält die ursprünglichen IDs (`n_faehre`, `steg_ab`, …); weitere tragen ein Suffix (`suffix`, z. B. `_atoll`:
`n_faehre_atoll`, `steg_ab_atoll`, …). Stil `speedboat` (Klaus Island – Vulkaninsel), `bridge` (Klaus Island – Lagunen-Atoll) oder `lantern` (Nebelboot, Klaus Island – Nebelinsel)."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass

from .network import Network, RouteChoiceError, RouteTracker, bidirectional_network

ARCHIPELAGO_ID = "klaus_archipel"
ARCHIPELAGO_NAME = "Klaus-Archipel"
SUFFIX = "_archipel"
ISLANDS = ("klaus_island", "vulkaninsel", "lagunen_atoll", "nebelinsel")
ISLAND_NAMES = {"klaus_island": "Klaus Island", "vulkaninsel": "Vulkaninsel", "lagunen_atoll": "Lagunen-Atoll", "nebelinsel": "Nebelinsel"}
TRANSFER_M = 20.0                   # gelaufene Strecke der Überfahrt (meterbasiert, ca. 7 s bei 10 km/h)
FIRST_M = 14.0                      # davon im Bild der Abfahrtsinsel (der Rest im Bild der Zielinsel)
LAPSE = 10.0                        # Zeitraffer: Bildstrecke = LAPSE × gelaufene Strecke
PIER_M = 36.0                       # Steglänge Küste → Anleger (2 m Abstand + 34 m Steg)
STYLES = ("speedboat", "bridge", "lantern")
DEFAULT_STYLE = "speedboat"
NEXT_TRANSFER_RANGE_M = 300.0       # so weit voraus meldet der Snapshot die nächste Überfahrt (Vorladen der Zielinsel)

# Verbindungen je Insel („Stellen“): geteilte Küstenkante, Abstand der Kreuzung vom Anfang dieser Kante (m Pfad), Zielinsel, Namen, Stil.
# `suffix` hängt an die IDs der Stelle (die erste Stelle jeder Insel hat keins); `second_id` = zweite Hälfte der geteilten Kante.
SITES = {
    "klaus_island": [
        {"suffix": "", "split_edge": "kueste_1b", "at_m": 70.0, "second_id": "kueste_1c", "other": "vulkaninsel",
         "dock_name": "Fähranleger Salzmuschelkai", "junction_name": "Weggabel Fähre", "style": "speedboat",
         "steg_name": "Fähre zur Vulkaninsel", "steg_back": "Vom Steg zurück zur Küste"},
        {"suffix": "_atoll", "split_edge": "kueste_6", "at_m": 640.0, "second_id": "kueste_6b", "other": "lagunen_atoll",
         "dock_name": "Brückenkopf Westdüne", "junction_name": "Weggabel Atollbrücke", "style": "bridge",
         "steg_name": "Brücke zum Lagunen-Atoll", "steg_back": "Von der Brücke zurück zur Küste"},
        {"suffix": "_nebel", "split_edge": "kueste_9", "at_m": 480.0, "second_id": "kueste_9b", "other": "nebelinsel",
         "dock_name": "Laternensteg Wrackstrand", "junction_name": "Weggabel Nebelboot", "style": "lantern",
         "steg_name": "Nebelboot zur Nebelinsel", "steg_back": "Vom Laternensteg zurück zur Küste"},
    ],
    "vulkaninsel": [
        {"suffix": "", "split_edge": "kueste_1", "at_m": 30.0, "second_id": "kueste_1b", "other": "klaus_island",
         "dock_name": "Fähranleger Aschenkai", "junction_name": "Weggabel Fähre", "style": "speedboat",
         "steg_name": "Fähre nach Klaus Island", "steg_back": "Vom Steg zurück zur Küste"},
    ],
    "lagunen_atoll": [
        {"suffix": "", "split_edge": "ring_1", "at_m": 30.0, "second_id": "ring_1b", "other": "klaus_island",
         "dock_name": "Brückenkopf Perlmuttkai", "junction_name": "Weggabel Brücke", "style": "bridge",
         "steg_name": "Brücke nach Klaus Island", "steg_back": "Von der Brücke zurück zum Ring"},
    ],
    "nebelinsel": [
        {"suffix": "", "split_edge": "kueste_1", "at_m": 30.0, "second_id": "kueste_1b", "other": "klaus_island",
         "dock_name": "Nebelboot-Anleger Laternenkai", "junction_name": "Weggabel Nebelboot", "style": "lantern",
         "steg_name": "Nebelboot nach Klaus Island", "steg_back": "Vom Steg zurück zur Küste"},
    ],
}
# Erste Stelle je Insel (Kurzform, wie vor dem Atoll; `badges.py` und Tests lesen `split_edge` daraus)
FERRY_SITES = {island: sites[0] for island, sites in SITES.items()}

# Übergangskanten (gerichtet): Abfahrtsinsel/-knoten -> Zielinsel/-knoten; `from_site`/`to_site` = Suffix der Stelle auf der jeweiligen Insel
TRANSFERS = (
    {"id": "faehre_klaus_island_vulkaninsel", "from_course": "klaus_island", "from_node": "n_anleger", "from_site": "",
     "to_course": "vulkaninsel", "to_node": "n_anleger_an", "to_site": "", "length_m": TRANSFER_M, "style": "speedboat",
     "name": "Überfahrt zur Vulkaninsel"},
    {"id": "faehre_vulkaninsel_klaus_island", "from_course": "vulkaninsel", "from_node": "n_anleger", "from_site": "",
     "to_course": "klaus_island", "to_node": "n_anleger_an", "to_site": "", "length_m": TRANSFER_M, "style": "speedboat",
     "name": "Überfahrt nach Klaus Island"},
    {"id": "bruecke_klaus_island_lagunen_atoll", "from_course": "klaus_island", "from_node": "n_anleger_atoll", "from_site": "_atoll",
     "to_course": "lagunen_atoll", "to_node": "n_anleger_an", "to_site": "", "length_m": TRANSFER_M, "style": "bridge",
     "name": "Brücke zum Lagunen-Atoll"},
    {"id": "bruecke_lagunen_atoll_klaus_island", "from_course": "lagunen_atoll", "from_node": "n_anleger", "from_site": "",
     "to_course": "klaus_island", "to_node": "n_anleger_an_atoll", "to_site": "_atoll", "length_m": TRANSFER_M, "style": "bridge",
     "name": "Brücke nach Klaus Island"},
    {"id": "nebelboot_klaus_island_nebelinsel", "from_course": "klaus_island", "from_node": "n_anleger_nebel", "from_site": "_nebel",
     "to_course": "nebelinsel", "to_node": "n_anleger_an", "to_site": "", "length_m": TRANSFER_M, "style": "lantern",
     "name": "Nebelboot zur Nebelinsel"},
    {"id": "nebelboot_nebelinsel_klaus_island", "from_course": "nebelinsel", "from_node": "n_anleger", "from_site": "",
     "to_course": "klaus_island", "to_node": "n_anleger_an_nebel", "to_site": "_nebel", "length_m": TRANSFER_M, "style": "lantern",
     "name": "Nebelboot nach Klaus Island"},
)
TRANSFER_BY_ID = {t["id"]: t for t in TRANSFERS}

# Archipel-Routen (Startinsel, Zielinsel, id, Name, mit Rückfahrt); Kantenfolgen entstehen aus den Inselnetzen (`archipelago_routes`)
ROUTE_DEFS = (
    ("klaus_island", "vulkaninsel", "faehre_vulkaninsel", "Fähre zur Vulkaninsel", False),
    ("klaus_island", "vulkaninsel", "inselhuepfer", "Inselhüpfer (Klaus Island – Vulkaninsel – zurück)", True),
    ("klaus_island", "lagunen_atoll", "bruecke_atoll", "Brücke zum Lagunen-Atoll", False),
    ("klaus_island", "lagunen_atoll", "atoll_huepfer", "Atoll-Hüpfer (Klaus Island – Lagunen-Atoll – zurück)", True),
    ("vulkaninsel", "klaus_island", "faehre_klaus_island", "Fähre nach Klaus Island", False),
    ("vulkaninsel", "klaus_island", "inselhuepfer_vulkan", "Inselhüpfer (Vulkaninsel – Klaus Island – zurück)", True),
    ("lagunen_atoll", "klaus_island", "bruecke_klaus_island", "Brücke nach Klaus Island", False),
    ("lagunen_atoll", "klaus_island", "atoll_huepfer_atoll", "Atoll-Hüpfer (Lagunen-Atoll – Klaus Island – zurück)", True),
    ("klaus_island", "nebelinsel", "nebelboot", "Nebelboot zur Nebelinsel", False),
    ("klaus_island", "nebelinsel", "nebel_huepfer", "Nebel-Hüpfer (Klaus Island – Nebelinsel – zurück)", True),
    ("nebelinsel", "klaus_island", "nebelboot_klaus_island", "Nebelboot nach Klaus Island", False),
    ("nebelinsel", "klaus_island", "nebel_huepfer_nebel", "Nebel-Hüpfer (Nebelinsel – Klaus Island – zurück)", True),
    # C3: Routen mit eigenem Startpunkt (6. Eintrag = Startknoten auf der Standardrunde der Startinsel statt Hafen): Start am Wrackstrand
    # (Knoten `n_riff_ab`), 480 m bis zur Weggabel Nebelboot
    ("klaus_island", "nebelinsel", "nebelboot_wrackstrand", "Nebelboot ab Wrackstrand", False, "n_riff_ab"),
    ("klaus_island", "nebelinsel", "nebel_huepfer_wrackstrand", "Nebel-Runde ab Wrackstrand (Klaus Island – Nebelinsel – zurück)", True,
     "n_riff_ab"),
)


# ------------------------------------------------------------------ IDs
def split_course_id(course_id: str | None) -> tuple[str | None, bool]:
    """(Basis-Kurs-ID, ist erweiterter Archipel-Kurs) – `klaus_island_follow_archipel` -> (`klaus_island_follow`, True)."""
    if isinstance(course_id, str) and course_id.endswith(SUFFIX):
        return course_id[:-len(SUFFIX)], True
    return course_id, False


def is_archipelago_course(course: dict | None) -> bool:
    return isinstance(course, dict) and isinstance(course.get("archipelago"), dict)


def extended_id(base_id: str) -> str:
    return base_id + SUFFIX


def mode_of_course(course: dict) -> str:
    """Insel-Modus der Kursart: scenery | follow | terrain (terrain nur über die Engine, hier scenery)."""
    return "follow" if course.get("kind") == "island_follow" else "scenery"


def other_island(island: str) -> str:
    return FERRY_SITES[island]["other"]


def transfer_from(island: str) -> dict:
    """Erste Übergangskante, die auf `island` beginnt (die Fähre bzw. die einzige Verbindung)."""
    return next(t for t in TRANSFERS if t["from_course"] == island)


def transfer_between(a: str, b: str) -> dict:
    return next(t for t in TRANSFERS if t["from_course"] == a and t["to_course"] == b)


def site_of(island: str, suffix: str) -> dict:
    return next(x for x in SITES[island] if x["suffix"] == suffix)


# ------------------------------------------------------------------ Erweiterter Inselkurs
def _r(v: float) -> float:
    return round(v, 3)


def _poly_len(pts: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _cut_path(path: list, at: float) -> tuple[list, list]:
    """Pfad bei der Pfadlänge `at` teilen (neuer Punkt, nie auf einem vorhandenen)."""
    acc = 0.0
    for i, (a, b) in enumerate(zip(path, path[1:])):
        seg = math.dist(a, b)
        if acc + seg > at:
            t = min(max((at - acc) / seg, 0.05), 0.95)
            p = [_r(a[0] + (b[0] - a[0]) * t), _r(a[1] + (b[1] - a[1]) * t)]
            return path[:i + 1] + [p], [p] + path[i + 1:]
        acc += seg
    raise ValueError("Teilung hinter dem Ende des Pfads")


def _height_at(profile: list, d: float) -> float:
    if d <= profile[0][0]:
        return float(profile[0][1])
    for (x0, y0), (x1, y1) in zip(profile, profile[1:]):
        if d <= x1:
            return float(y0 + (y1 - y0) * (d - x0) / (x1 - x0)) if x1 > x0 else float(y1)
    return float(profile[-1][1])


def _split_profile(profile: list, at_len: float, total: float) -> tuple[list, list]:
    h = _height_at(profile, at_len)
    first = [[_r(x), y] for x, y in profile if x < at_len - 1e-6] + [[_r(at_len), _r(h)]]
    second = [[0.0, _r(h)]] + [[_r(x - at_len), y] for x, y in profile if x > at_len + 1e-6]
    if second[-1][0] < _r(total - at_len) - 1e-6:
        second.append([_r(total - at_len), _r(_height_at(profile, total))])
    return first, second


def _line(a: tuple[float, float], b: tuple[float, float], step: float = 4.0) -> list[list[float]]:
    n = max(1, math.ceil(math.dist(a, b) / step))
    return [[_r(a[0] + (b[0] - a[0]) * i / n), _r(a[1] + (b[1] - a[1]) * i / n)] for i in range(n + 1)]


def _flat(length: float, h: float) -> list[list[float]]:
    return [[0.0, _r(h)], [_r(length), _r(h)]]


def _extend_site(net: dict, island: str, site: dict) -> dict:
    """Setzt eine Verbindung (Kreuzung, Steg, Anzeigekanten) in das Inselnetz `net` (wird verändert). Liefert die Fährdaten der Stelle."""
    sfx = site["suffix"]
    nodes, edges = net["nodes"], net["edges"]
    by_id = {e["id"]: e for e in edges}
    split = by_id[site["split_edge"]]
    path = [list(p) for p in split["path"]]
    poly = _poly_len(path)
    first_path, second_path = _cut_path(path, site["at_m"])
    scale = float(split["length_m"]) / poly
    len1 = _r(_poly_len(first_path) * scale)
    len2 = _r(float(split["length_m"]) - len1)
    el1, el2 = _split_profile(split["elevation"], len1, float(split["length_m"]))
    junction = tuple(second_path[0])
    h_j = el1[-1][1]
    second_id = site["second_id"]
    junction_id = "n_faehre" + sfx
    second = {"id": second_id, "from": junction_id, "to": split["to"], "name": "Weiter auf der Küste" if island != "lagunen_atoll"
              else "Weiter auf dem Ring", "length_m": len2, "path": second_path, "elevation": el2}
    split.update(to=junction_id, length_m=len1, path=first_path, elevation=el1)
    edges.insert(edges.index(split) + 1, second)
    nodes.append({"id": junction_id, "x": junction[0], "y": junction[1], "name": site["junction_name"], "default_edge": second_id})
    # alle Routen und die Standardroute führen über beide Hälften
    seqs = [net["default_route"]] + [r["edges"] for r in net.get("routes") or []]
    for seq in seqs:
        seq[:] = [x for e in seq for x in ((e, second_id) if e == split["id"] else (e,))]
    # Anleger: Klaus Island berechnet ihn (Steg seewärts, rechts der Laufrichtung), Vulkaninsel und Atoll haben ihn schon
    dock_id = "n_anleger" + sfx
    existing = next((n for n in nodes if n["id"] == dock_id), None)
    if existing is not None:
        dock = (existing["x"], existing["y"])
        d = math.dist(junction, dock)
        sea = ((dock[0] - junction[0]) / d, (dock[1] - junction[1]) / d)
    else:
        (ax, ay), (bx, by) = second_path[0], second_path[1]
        n = math.hypot(bx - ax, by - ay)
        tx, ty = (bx - ax) / n, (by - ay) / n
        sea = (ty, -tx)
        dock = (_r(junction[0] + sea[0] * PIER_M), _r(junction[1] + sea[1] * PIER_M))
        nodes.append({"id": dock_id, "x": dock[0], "y": dock[1], "name": site["dock_name"]})
    nodes.append({"id": "n_anleger_an" + sfx, "x": dock[0], "y": dock[1], "name": site["dock_name"] + " (Ankunft)"})
    s_out = (_r(dock[0] + sea[0] * FIRST_M * LAPSE), _r(dock[1] + sea[1] * FIRST_M * LAPSE))
    s_in = (_r(dock[0] + sea[0] * (TRANSFER_M - FIRST_M) * LAPSE), _r(dock[1] + sea[1] * (TRANSFER_M - FIRST_M) * LAPSE))
    nodes.append({"id": "n_see_ab" + sfx, "x": s_out[0], "y": s_out[1], "name": "Offenes Wasser"})
    nodes.append({"id": "n_see_an" + sfx, "x": s_in[0], "y": s_in[1], "name": "Offenes Wasser"})
    pier_path = _line(junction, dock)
    pier_len = _r(_poly_len(pier_path))
    ids = {k: k + sfx for k in ("steg_ab", "steg_an", "ueberfahrt_ab", "ueberfahrt_an")}
    edges.append({"id": ids["steg_ab"], "from": junction_id, "to": dock_id, "name": site["steg_name"], "length_m": pier_len, "path": pier_path,
                  "elevation": _flat(pier_len, h_j), "ferry": True})
    edges.append({"id": ids["steg_an"], "from": "n_anleger_an" + sfx, "to": junction_id, "name": site["steg_back"],
                  "length_m": pier_len, "path": pier_path[::-1], "elevation": _flat(pier_len, h_j), "ferry": True})
    out_path = _line(dock, s_out)
    in_path = _line(s_in, dock)
    edges.append({"id": ids["ueberfahrt_ab"], "from": dock_id, "to": "n_see_ab" + sfx, "name": "Überfahrt", "length_m": FIRST_M,
                  "display_scale": LAPSE, "path": out_path, "elevation": _flat(FIRST_M, h_j), "ferry": True, "display_only": True})
    edges.append({"id": ids["ueberfahrt_an"], "from": "n_see_an" + sfx, "to": "n_anleger_an" + sfx, "name": "Ankunft",
                  "length_m": _r(TRANSFER_M - FIRST_M), "display_scale": LAPSE, "path": in_path,
                  "elevation": _flat(TRANSFER_M - FIRST_M, h_j), "ferry": True, "display_only": True})
    return {"node": dock_id, "arrive_node": "n_anleger_an" + sfx, "junction": junction_id, "name": site["dock_name"],
            "x": dock[0], "y": dock[1], "sea": [round(sea[0], 5), round(sea[1], 5)], "pier_length_m": 34.0,
            "style": site["style"], "to_island": site["other"], "to_name": ISLAND_NAMES[site["other"]], "dock_height_m": _r(h_j),
            "suffix": sfx, "edges": {"steg_ab": ids["steg_ab"], "steg_an": ids["steg_an"], "out": ids["ueberfahrt_ab"], "in": ids["ueberfahrt_an"]}, "first_m": FIRST_M, "transfer_m": TRANSFER_M, "lapse": LAPSE,
            "split_edges": [split["id"], second_id]}


def _extend_network(base_net: dict, island: str) -> tuple[dict, list[dict]]:
    """Kopie des Inselnetzes mit allen Verbindungen der Insel (Kreuzung, Steg, Anzeigekanten). Liefert (Netz, Fährdaten je Stelle)."""
    net = copy.deepcopy(base_net)
    net["edges"] = [e for e in net["edges"] if not e.get("reverse_of")]
    ferries = [_extend_site(net, island, site) for site in SITES[island]]
    net = bidirectional_network(net)
    for ferry in ferries:
        # Ankunfts- und Abfahrtsanleger sind derselbe Ort: nach Wenden auf dem
        # Ankunftssteg kann von dort wieder eine Überfahrt begonnen werden.
        reverse_arrival = ferry["edges"]["steg_an"] + "~r"
        next(e for e in net["edges"] if e["id"] == reverse_arrival)["to"] = ferry["node"]
    return net, ferries


def extend_course(base: dict) -> dict:
    """Erweiterter Inselkurs `<id>_archipel` zu einem Basiskurs (Klaus Island/Vulkaninsel/Lagunen-Atoll, fest oder folgt Band). Der Basiskurs
    bleibt unverändert; Pfad, Land, Höhenprofil und Marken werden geteilt (nur lesen). `scenery.ferry` ist die erste Stelle,
    `scenery.ferries` alle."""
    from .course3d import validate_course3d
    from .catalog import island_of
    island = island_of(base["id"])
    if island not in SITES:
        raise ValueError(f"Keine Fähre auf {base['id']!r}")
    net, ferries = _extend_network(base["network"], island)
    scenery = dict(base["scenery"])
    objects = list(scenery.get("objects") or [])
    if island == "klaus_island":      # der Steg am Anleger (Stegmodell wie der Hafensteg); Vulkaninsel und Atoll haben ihren Anleger schon
        for ferry in ferries:
            j = next(n for n in net["nodes"] if n["id"] == ferry["junction"])
            objects.append({"type": "pier", "x": _r(j["x"] + ferry["sea"][0] * 6.0), "y": _r(j["y"] + ferry["sea"][1] * 6.0),
                            "rot": 0.0, "scale": 1.0,
                            "label": {"bridge": "Brückenkopf", "lantern": "Laternensteg"}.get(ferry["style"], "Fähranleger")})
            ferry["dock_model"] = {"bridge": "bridge", "lantern": "lantern"}.get(ferry["style"], "ferry")
            if ferry["style"] == "bridge":      # Torbogen am Anfang der Brücke (das Atoll hat ihn als Objekt `bridge_head` schon im Basiskurs)
                objects.append({"type": "bridge_head", "x": ferry["x"], "y": ferry["y"], "rot": 0.0, "scale": 1.0, "label": ferry["name"]})
    scenery["objects"] = objects
    scenery["ferry"] = ferries[0]
    scenery["ferries"] = ferries
    course = dict(base)
    course.update(id=extended_id(base["id"]), network=net, scenery=scenery,
                  archipelago={"id": ARCHIPELAGO_ID, "island": island, "name": ARCHIPELAGO_NAME,
                               "ferry": ferries[0], "ferries": ferries,
                               "transfers": [dict(t) for t in TRANSFERS if t["from_course"] == island]})
    validate_course3d(course)
    return course


# ------------------------------------------------------------------ Archipel-Netz (Server)
def _gid(island: str, local: str) -> str:
    return f"{island}/{local}"


def _default_nodes(net: dict) -> dict[str, str]:
    """Vorgabekante je Knoten mit mehreren Ausgängen (ausdrücklich, sonst nach der Standardroute der Insel)."""
    out_count: dict[str, int] = {}
    for e in net["edges"]:
        if not e.get("display_only"):
            out_count[e["from"]] = out_count.get(e["from"], 0) + 1
    explicit = {n["id"]: n["default_edge"] for n in net["nodes"] if n.get("default_edge")}
    by_id = {e["id"]: e for e in net["edges"]}
    for eid in net["default_route"]:
        node = by_id[eid]["from"]
        if out_count.get(node, 0) >= 2:
            explicit.setdefault(node, eid)
    return explicit


def _lap_from(net: dict, node: str) -> list[str]:
    """Kanten der Standardrunde der Insel von `node` einmal rund bis zurück zu `node`."""
    by_id = {e["id"]: e for e in net["edges"]}
    dr = list(net["default_route"])
    start = next(i for i, eid in enumerate(dr) if by_id[eid]["from"] == node)
    return dr[start:] + dr[:start]


def _edges_to(net: dict, node: str) -> list[str]:
    """Kanten der Standardrunde vom Anfang bis zu `node` (z. B. vom Hafen bis zur Fährkreuzung)."""
    by_id = {e["id"]: e for e in net["edges"]}
    out = []
    for eid in net["default_route"]:
        out.append(eid)
        if by_id[eid]["to"] == node:
            return out
    raise ValueError("Knoten nicht auf der Standardrunde")


def _edges_from_to(net: dict, start_node: str, node: str) -> list[str]:
    """Kanten der Standardrunde ab `start_node` (statt ab dem Hafen) bis zu `node`; die Runde wird dabei zyklisch gelesen."""
    by_id = {e["id"]: e for e in net["edges"]}
    dr = list(net["default_route"])
    first = next(i for i, eid in enumerate(dr) if by_id[eid]["from"] == start_node)
    out = []
    for eid in dr[first:] + dr[:first]:
        out.append(eid)
        if by_id[eid]["to"] == node:
            return out
    raise ValueError("Knoten nicht auf der Standardrunde")


def archipelago_routes(nets: dict[str, dict]) -> list[dict]:
    """Archipel-Routen (Kantenfolgen mit globalen IDs) aus den erweiterten Inselnetzen. Je Route: id, name, start (Insel), edges."""
    g = _gid
    out = []
    for start, other, rid, name, back, *rest in ROUTE_DEFS:
        there, return_ = transfer_between(start, other), transfer_between(other, start)
        s_from, s_to = there["from_site"], there["to_site"]
        lead = (_edges_from_to(nets[start], rest[0], "n_faehre" + s_from) if rest else _edges_to(nets[start], "n_faehre" + s_from))
        seq = [g(start, e) for e in lead] + [g(start, "steg_ab" + s_from), there["id"], g(other, "steg_an" + s_to)]
        if back:
            seq += [g(other, e) for e in _lap_from(nets[other], "n_faehre" + s_to)]
            seq += [g(other, "steg_ab" + s_to), return_["id"], g(start, "steg_an" + s_from)]
        out.append({"id": rid, "name": name, "start": start, "edges": seq, "sequence": True, "start_node": rest[0] if rest else None})
    return out


def merged_network(start_island: str, nets: dict[str, dict]) -> dict:
    """Archipel-Netz aus den erweiterten Inselnetzen (`nets[insel]` = `course["network"]`): Knoten und Kanten mit Inselpräfix, ohne
    reine Anzeigekanten, plus die Übergangskanten. Jede Kante/jeder Knoten trägt `island` und `local` (lokale ID)."""
    nodes, edges = [], []
    for island, net in nets.items():
        defaults = _default_nodes(net)
        for n in net["nodes"]:
            m = dict(n, id=_gid(island, n["id"]), island=island, local=n["id"])
            if n["id"] in defaults:
                m["default_edge"] = _gid(island, defaults[n["id"]])
            else:
                m.pop("default_edge", None)
            nodes.append(m)
        for e in net["edges"]:
            if e.get("display_only"):
                continue
            edges.append(dict(e, id=_gid(island, e["id"]), **{"from": _gid(island, e["from"]), "to": _gid(island, e["to"])},
                              island=island, local=e["id"], flat=bool(e.get("ferry") or e.get("deck")),
                              **({"reverse_of": _gid(island, e["reverse_of"])} if e.get("reverse_of") else {})))
    for t in TRANSFERS:
        a, b = t["from_course"], t["to_course"]
        if a not in nets or b not in nets:
            continue
        ea = next(e for e in nets[a]["edges"] if e["id"] == "ueberfahrt_ab" + t["from_site"])
        h = ea["elevation"][0][1]
        edges.append({"id": t["id"], "from": _gid(a, t["from_node"]), "to": _gid(b, t["to_node"]), "name": t["name"],
                      "length_m": float(t["length_m"]), "path": [list(p) for p in ea["path"]],
                      "elevation": _flat(t["length_m"], h), "island": None, "local": t["id"], "transfer": True,
                      "flat": True, "style": t["style"], "from_island": a, "to_island": b})
    base = nets[start_island]
    routes = []
    for r in base.get("routes") or []:
        routes.append({"id": r["id"], "name": r["name"], "edges": [_gid(start_island, e) for e in r["edges"]],
                       "length_m": r["length_m"]})
    by_global = {e["id"]: e for e in edges}
    for r in archipelago_routes(nets):
        if r["start"] == start_island:
            item = {"id": r["id"], "name": r["name"], "edges": r["edges"], "sequence": True,
                    "length_m": round(sum(by_global[e]["length_m"] for e in r["edges"]), 3), "archipelago": True}
            if r.get("start_node"):
                item["start_node"] = r["start_node"]         # C3: eigener Startpunkt (lokale Knoten-ID der Startinsel)
            routes.append(item)
    return {"nodes": nodes, "edges": edges, "default_route": [_gid(start_island, e) for e in base["default_route"]],
            "routes": routes}


def route_options(get_course: Callable[[str], dict]) -> list[dict]:
    """Wählbare Archipel-Routen je Startinsel für die Auswahl: [{island, routes: [{id, name, length_m}]}]."""
    nets = {i: get_course(extended_id(i))["network"] for i in ISLANDS}
    result = []
    for start in ISLANDS:
        merged = merged_network(start, nets)
        arch = [dict({"id": r["id"], "name": r["name"], "length_m": r["length_m"], "archipelago": True},
                     **({"start_node": r["start_node"]} if r.get("start_node") else {}))
                for r in merged["routes"] if r.get("archipelago")]
        plain = [{"id": r["id"], "name": r["name"], "length_m": r["length_m"]} for r in merged["routes"] if not r.get("archipelago")]
        result.append({"island": start, "name": ISLAND_NAMES[start], "routes": plain, "archipelago_routes": arch})
    return result


def local_ids(course: dict) -> set[str]:
    return {e["id"] for e in course["network"]["edges"]}


# ------------------------------------------------------------------ Tracker
class ArchipelagoTracker(RouteTracker):
    """`RouteTracker` auf dem Archipel-Netz. Intern globale IDs (`<insel>/<kante>`, Übergangskanten `faehre_…`), nach außen lokale
    Kanten-IDs der Inselkurse samt Inselkennung."""

    def __init__(self, network_data: dict, start_island: str, route_id: str | None = None) -> None:
        super().__init__(Network(network_data), route_id)
        self.start_island = start_island

    # ---- Übersetzung
    def _loc(self, global_id: str) -> tuple[str | None, str]:
        e = self.net.edges[global_id]
        return e.get("island"), e.get("local", global_id)

    def _node_loc(self, global_id: str) -> tuple[str | None, str]:
        n = self.net.nodes[global_id]
        return n.get("island"), n.get("local", global_id)

    def _to_global_edge(self, island: str | None, local: str) -> str:
        if local in self.net.edges:
            return local
        return _gid(island, local) if island else local

    def locate(self, distance_m: float) -> dict:
        """Wo die Figur ist: {island, edge_id (lokal), offset (m auf der Anzeigekante), transfer: None | {id, progress, from, to, style,
        half}}. Auf der Überfahrt gilt die erste Hälfte (`FIRST_M`) als Kante `ueberfahrt_ab` der Abfahrtsinsel, der Rest als
        `ueberfahrt_an` der Zielinsel (der Browser wechselt dazwischen die Insel)."""
        seg = self.segment_at(distance_m)
        edge = self.net.edges[seg.edge_id]
        off = seg.edge_offset_m + max(0.0, min(float(distance_m) - seg.start_m, seg.end_m - seg.start_m))
        if edge.get("transfer"):
            first = FIRST_M
            progress = off / float(edge["length_m"])
            tr = {"id": edge["id"], "progress": round(progress, 3), "from": edge["from_island"], "to": edge["to_island"],
                  "style": edge.get("style", DEFAULT_STYLE), "half": "out" if off < first else "in",
                  "length_m": float(edge["length_m"])}
            t = TRANSFER_BY_ID[edge["id"]]
            if off < first:
                return {"island": edge["from_island"], "edge_id": "ueberfahrt_ab" + t["from_site"], "offset": off, "transfer": tr}
            return {"island": edge["to_island"], "edge_id": "ueberfahrt_an" + t["to_site"], "offset": off - first, "transfer": tr}
        return {"island": edge["island"], "edge_id": edge["local"], "offset": off, "transfer": None}

    def position(self, distance_m: float) -> tuple[str, float]:
        loc = self.locate(distance_m)
        return loc["edge_id"], loc["offset"]

    def island_at(self, distance_m: float) -> str:
        return self.locate(distance_m)["island"]

    def next_transfer(self, distance_m: float, within_m: float = NEXT_TRANSFER_RANGE_M) -> dict | None:
        """Nächste Überfahrt auf der (gewählten bzw. vorgegebenen) Kantenfolge innerhalb von `within_m` voraus (zum Vorladen der
        Zielinsel): {to, from, distance_m} oder None; schon begonnene Überfahrten zählen nicht."""
        d = max(0.0, float(distance_m))
        for eid, start in self.edges_ahead(d, within_m):
            edge = self.net.edges[eid]
            if edge.get("transfer") and start >= d - 1e-9 and start - d <= within_m:
                return {"to": edge["to_island"], "from": edge["from_island"], "distance_m": round(start - d, 1)}
        return None

    def next_junction(self, distance_m: float, within_m: float = 200.0) -> dict | None:
        nj = super().next_junction(distance_m, within_m)
        if nj is None:
            return None
        island, local = self._node_loc(nj["node_id"])
        out = dict(nj, island=island, node_id=local, options=[])
        for o in nj["options"]:
            out["options"].append(dict(o, edge_id=self._loc(o["edge_id"])[1]))
        for key in ("default_edge_id", "chosen_edge_id"):
            if nj.get(key):
                out[key] = self._loc(nj[key])[1]
        return out

    def choose(self, distance_m: float, node_id: str, edge_id: str) -> dict:
        up = self.upcoming(distance_m)
        island = self._node_loc(up[0])[0] if up else None
        g_node = node_id if node_id in self.net.nodes else _gid(island, node_id)
        g_edge = edge_id if edge_id in self.net.edges else _gid(island, edge_id)
        res = super().choose(distance_m, g_node, g_edge)
        return dict(res, node_id=self._node_loc(g_node)[1], edge_id=self._loc(g_edge)[1], island=island)

    def turn(self, distance_m: float) -> dict:
        result = super().turn(distance_m)
        island, local = self._loc(result["edge_id"])
        return dict(result, edge_id=local, island=island)

    def summary(self, distance_m: float) -> dict:
        """Kantenfolge mit Insel je Kante (`island`, bei Überfahrten None; die Überfahrt trägt ihre Übergangs-ID)."""
        raw = super().summary(distance_m)
        edges = []
        for e in raw["edges"]:
            island, local = self._loc(e["edge_id"])
            edges.append(dict(e, edge_id=local, island=island))
        choices = []
        for c in raw["choices"]:
            node_island, node_local = self._node_loc(c["node_id"])
            choices.append(dict(c, node_id=node_local, edge_id=self._loc(c["edge_id"])[1], island=node_island))
        return dict(raw, edges=edges, choices=choices, archipelago=ARCHIPELAGO_ID)


@dataclass
class ArchipelagoRun:
    """Archipel-Lauf der Engine: Tracker plus Kursauflösung je Insel (Modus bleibt der gewählte)."""
    tracker: ArchipelagoTracker
    start_island: str
    mode: str                     # scenery | follow | terrain
    get_course: Callable[[str], dict]

    def course_id(self, island: str, mode: str | None = None) -> str:
        from .catalog import ISLANDS as CAT_ISLANDS
        return extended_id(CAT_ISLANDS[island][mode or self.mode])

    def course(self, island: str, mode: str | None = None) -> dict:
        return self.get_course(self.course_id(island, mode))


def build_run(start_course: dict, route_id: str | None, mode: str, get_course: Callable[[str], dict]) -> ArchipelagoRun:
    """Lauf auf dem Archipel zu einem erweiterten Startkurs (`archipelago` im Kurs)."""
    from .catalog import ISLANDS as CAT_ISLANDS
    start_island = start_course["archipelago"]["island"]
    nets = {}
    for island in ISLANDS:
        nets[island] = (start_course if island == start_island else get_course(extended_id(CAT_ISLANDS[island]["scenery"])))["network"]
    tracker = ArchipelagoTracker(merged_network(start_island, nets), start_island, route_id)
    return ArchipelagoRun(tracker, start_island, mode, get_course)


def warm(get_course: Callable[[str], dict], mode: str = "scenery") -> None:
    """Beide erweiterten Inselkurse im Zwischenspeicher bereitstellen (aus einem Thread; die Engine liest sie später nur)."""
    from .catalog import ISLANDS as CAT_ISLANDS
    for island in ISLANDS:
        get_course(extended_id(CAT_ISLANDS[island][mode]))


__all__ = ["ARCHIPELAGO_ID", "ArchipelagoTracker", "ArchipelagoRun", "build_run", "merged_network", "extend_course",
           "RouteChoiceError"]
