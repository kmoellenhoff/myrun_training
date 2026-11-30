# SPDX-License-Identifier: EUPL-1.2
"""H16b: Wegenetz der Vulkaninsel – Küstenrunde (7 km, Standardroute) plus Abzweige zum Kraterrand und durch das Lavafeld.

Alles ist deterministisch (feste Kontrollpunkte, `SEED`). Netz:

- Küste: Knoten Aschenkai (Start/Hafen), Weggabel Serpentinen, Schlackenhang-Fuß, Weggabel Lavafeld, Lavafeld-Ausgang, Rußbucht
- Serpentinen (`serp_up`): von der Weggabel in vier Kehren zur Kraterkante (Knoten Kraterrand, 201 m), mittleres Gefälle
  ca. 8 %, Abschnitte von 6 bis knapp 10 %; Länge ca. 2,5 km
- Kraterkante: zwei Kanten vom Knoten Kraterrand zur Abstiegsgabel: `rim_kurz` (ca. 0,3 km) und `rim_voll` (ganz um den Krater, ca. 1,2 km)
- Abstieg (`abstieg`): in vier Kehren zum Schlackenhang-Fuß an der Küste
- Lavafeld (`lava_a`, `lava_b`): Weg durch das Lavafeld Schwarzfurt auf dem unteren Hang, wellig bis ca. 25 m

Der Anleger (`n_anleger`, Ort am Ende des Hafenstegs) ist ein Knoten ohne Kanten: die Fähre (H16a) schließt ihn später an."""

from __future__ import annotations

import math
import random

from .island_network import STEP_M, _catmull, _height_at, _r, _resample
from .network import polyline_length
from .volcano_model import BASE_H, RIM_H, RIM_R, Volcano, _smoothstep

SEED = 1612
PROFILE_STEP_M = 20.0
SERP_GRADE = 0.08               # mittleres Gefälle der Serpentinen (Gestaltungsvorgabe für die Spur)
SERP_WAVE = 0.2                 # Schwankung des Gefälles um das Mittel (±20 %: 6,4 % bis 9,6 %)
MAX_ROAD_GRADE = 0.10           # kein Wegabschnitt über 10 % (geprüft im Test)
RIM_NODE_H = 201.0              # Höhe der Wege auf der Kraterkante (Knoten Kraterrand und Abstiegsgabel)
TURNS = 4                       # Kehren je Serpentine
SMOOTH_HALF, SMOOTH_PASSES = 8, 4       # Rundung der Kehren (Fenster ±8 Punkte zu je 2 m)

# Knoten der Küstenrunde: (id, Index im 4-m-Pfad, Name)
COAST_NODES = (
    ("n_hafen", 0, "Aschenkai"),
    ("n_serp_ab", 275, "Weggabel Serpentinen"),
    ("n_serp_an", 675, "Schlackenhang-Fuß"),
    ("n_lava_ab", 875, "Weggabel Lavafeld"),
    ("n_lava_an", 1275, "Lavafeld-Ausgang"),
    ("n_bucht", 1475, "Rußbucht"),
)
PLACES = {"rim_a": "n_kraterrand", "rim_b": "n_abstiegsgabel", "lava": "n_lava", "dock": "n_anleger"}
NAMES = {"n_kraterrand": "Kraterrand", "n_abstiegsgabel": "Abstiegsgabel am Krater", "n_lava": "Lavafeld Schwarzfurt",
         "n_anleger": "Fähranleger Aschenkai"}

ROUTES = (
    ("aschenkueste", "Aschenküste 7 km", ()),
    ("lavafeldweg", "Lavafeldweg", ("lava",)),
    ("serpentinen", "Serpentinen zum Gipfel", ("berg_kurz",)),
    ("kraterrunde", "Kraterrunde", ("berg_voll",)),
    ("grosse_vulkanrunde", "Große Vulkanrunde", ("lava", "berg_voll")),
)
DEFAULT_ROUTE_ID = ROUTES[0][0]
PIER_LENGTH_M = 34.0
PIER_AT_M = 30.0                # Steg am Weg bei Streckenmeter 30


def _tri(x: float) -> float:
    """Dreieckswelle mit Periode 4, Spitzen ±1 bei x = 1, 3, …, Nullstellen bei x = 0, 2, …"""
    return 2 / math.pi * math.asin(math.sin(math.pi * x / 2))


def _smooth(points: list[tuple[float, float]], half: int = SMOOTH_HALF, passes: int = SMOOTH_PASSES) -> list[tuple[float, float]]:
    """Gleitendes Mittel mit zum Rand hin kleiner werdendem Fenster (Anfang und Ende bleiben unverändert)."""
    pts = list(points)
    n = len(pts)
    for _ in range(passes):
        out = [pts[0]]
        for i in range(1, n - 1):
            k = min(half, i, n - 1 - i)
            seg = pts[i - k:i + k + 1]
            out.append((sum(p[0] for p in seg) / len(seg), sum(p[1] for p in seg) / len(seg)))
        out.append(pts[-1])
        pts = out
    return pts


def _edge(edge_id: str, nid_from: str, nid_to: str, name: str, pts: list[tuple[float, float]],
          elevation: list[list[float]]) -> dict:
    return {"id": edge_id, "from": nid_from, "to": nid_to, "name": name, "length_m": _r(polyline_length(pts)),
            "path": [[x, y] for x, y in pts], "elevation": elevation}


def _sampled(length: float, height) -> list[list[float]]:
    """Höhenprofil [[dist, h], …] alle 20 m (letzter Punkt bei `length`) aus der Funktion height(dist)."""
    dists = [round(i * PROFILE_STEP_M, 3) for i in range(int(length // PROFILE_STEP_M) + 1)
             if i * PROFILE_STEP_M < length - 1e-6]
    dists.append(round(length, 3))
    return [[d, round(float(height(d)), 3)] for d in dists]


def _trace_serpentine(vol: Volcano, theta0: float, r_start: float, r_end: float, rng: random.Random
                      ) -> list[tuple[float, float]]:
    """Spur der Serpentine als Punktfolge (grob, vor dem Glätten): vom Radius `r_start` (unterer Hang) zum Radius `r_end`
    (Kraterkante) um den Winkel `theta0`. Der Radius folgt dem Kegel (Höhe in gleichen Schritten), die seitliche
    Bewegung ergibt sich aus dem vorgegebenen Gefälle; sie pendelt als Dreieckswelle (Kehren) um `theta0`."""
    h0, h1 = vol.cone_height(r_start, theta0), vol.cone_height(r_end, theta0)
    steps = 2400
    r_of = [vol.radius_at_height(h0 + (h1 - h0) * i / steps, theta0) for i in range(steps + 1)]
    r_of[0], r_of[-1] = r_start, r_end
    lateral_angle = [0.0]
    for i in range(steps):
        dh = (h1 - h0) / steps
        ds = dh / SERP_GRADE
        dr = r_of[i + 1] - r_of[i]
        lateral = math.sqrt(max(ds * ds - dr * dr, 0.0))
        lateral_angle.append(lateral_angle[-1] + lateral / (0.5 * (r_of[i] + r_of[i + 1])))
    amp = lateral_angle[-1] / (2 * TURNS)
    pts = []
    for i in range(steps + 1):
        theta = theta0 + amp * _tri(lateral_angle[i] / amp)
        pts.append(vol.point(theta, r_of[i]))
    return pts


def _serpentine_points(vol: Volcano, coast_pt: tuple[float, float], rim_pt: tuple[float, float], theta0: float,
                       rng: random.Random) -> list[tuple[float, float]]:
    """Weg von der Küste (`coast_pt`) zum Kraterrand (`rim_pt`): kurzes Stück landeinwärts, Serpentine, geglättet und im
    4-m-Abstand abgetastet. Anfang und Ende bleiben exakt auf den Knoten."""
    r_rim = math.dist(rim_pt, (vol.cx, vol.cy))
    r_coast = math.dist(coast_pt, (vol.cx, vol.cy))
    r_start = r_coast - 90.0
    for _ in range(3):      # der Startradius muss unter der Küste aller Winkel des Pendelbereichs liegen (Abstand ≥ 60 m)
        pts = _trace_serpentine(vol, theta0, r_start, r_rim, rng)
        angles = [vol.polar(*p)[1] for p in pts]
        low = min(vol.coast_radius(a) for a in angles)
        r_start = min(r_start, low - 110.0)
    dense = _resample([coast_pt, *pts], 2.0)
    dense = _smooth(dense)
    dense[0], dense[-1] = coast_pt, rim_pt
    return _resample(dense, STEP_M)


def _road_height(length: float, h0: float, h1: float, phase: float):
    """Höhe entlang einer Serpentine der Länge `length`: das Gefälle schwankt wellig um das Mittel (6,4–9,6 % bei 8 %)."""
    lam = 700.0

    def g(s: float) -> float:       # Stammfunktion der Gefälleform 1 + SERP_WAVE·sin(2π s/λ + φ)
        return s + SERP_WAVE * lam / (2 * math.pi) * (math.cos(phase) - math.cos(2 * math.pi * s / lam + phase))

    total = g(length)
    return lambda s: h0 + (h1 - h0) * g(max(0.0, min(length, s))) / total


def _limit_grade(profile: list[list[float]], max_grade: float, iterations: int = 400) -> list[list[float]]:
    """Begrenzt Höhenunterschiede zwischen aufeinanderfolgenden Profilpunkten auf `max_grade`; Anfang und Ende bleiben."""
    d = [p[0] for p in profile]
    h = [p[1] for p in profile]
    for _ in range(iterations):
        changed = False
        for i in range(1, len(h) - 1):
            lim_lo = max(h[i - 1] - max_grade * (d[i] - d[i - 1]), h[i + 1] - max_grade * (d[i + 1] - d[i]))
            lim_hi = min(h[i - 1] + max_grade * (d[i] - d[i - 1]), h[i + 1] + max_grade * (d[i + 1] - d[i]))
            new = min(max(h[i], lim_lo), lim_hi) if lim_lo <= lim_hi else 0.5 * (lim_lo + lim_hi)
            if abs(new - h[i]) > 1e-6:
                h[i] = new
                changed = True
        if not changed:
            break
    return [[d[i], round(h[i], 3)] for i in range(len(h))]


def rim_angles(vol: Volcano, point_a: tuple[float, float], point_b: tuple[float, float]) -> tuple[float, float]:
    return vol.polar(*point_a)[1], vol.polar(*point_b)[1]


def _rim_radius(theta: float) -> float:
    """Radius der Kraterkantenwege (leicht wellig, nahe der Kantenlinie des Kegels)."""
    return RIM_R + 5.0 * math.sin(3 * theta + 0.7) + 3.0 * math.sin(7 * theta + 2.1)


def _rim_edge(vol: Volcano, theta_from: float, theta_to: float) -> list[tuple[float, float]]:
    """Kantenweg auf dem Kraterrand von theta_from nach theta_to (Richtung = Vorzeichen des Unterschieds), 4-m-Punkte."""
    span = theta_to - theta_from
    approx = abs(span) * RIM_R
    count = max(2, math.ceil(approx / STEP_M))
    pts = [vol.point(theta_from + span * i / count, _rim_radius(theta_from + span * i / count)) for i in range(count + 1)]
    return _resample(pts, STEP_M)


def build_network(path: list[tuple[float, float]], profile: list[list[float]], frame, vol: Volcano) -> tuple[dict, dict]:
    """Wegenetz zur Küstenrunde `path` (4-m-Punkte, ohne Wiederholung des Starts), Höhenprofil `profile` und `frame`
    (island3d._Frame). Liefert (network, extras); extras: Lagen für die Kulisse (Kraterrand, Lavafeld, Anleger)."""
    rng = random.Random(SEED + 1)
    closed_path = list(path) + [path[0]]
    cum = [0.0]
    for a, b in zip(closed_path, closed_path[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    ids = [n[0] for n in COAST_NODES]
    index = {n[0]: n[1] for n in COAST_NODES}
    node_h = {nid: _height_at(profile, cum[index[nid]]) for nid in ids}
    point = {nid: (_r(closed_path[idx][0]), _r(closed_path[idx][1])) for nid, idx, _ in COAST_NODES}
    nodes = [{"id": nid, "x": point[nid][0], "y": point[nid][1], "name": name} for nid, _, name in COAST_NODES]
    edges: list[dict] = []
    default_ids: list[str] = []
    for k, nid in enumerate(ids):
        nxt = ids[(k + 1) % len(ids)]
        i0, i1 = index[nid], index[nxt] if k + 1 < len(ids) else len(path)
        pts = [(_r(x), _r(y)) for x, y in closed_path[i0:i1 + 1]]
        length = _r(polyline_length(pts))
        d0 = cum[i0]
        dist = sorted({round(min(length, i * PROFILE_STEP_M), 3) for i in range(int(length // PROFILE_STEP_M) + 1)} | {length})
        elev = [[d, round(_height_at(profile, d0 + d * (cum[i1] - cum[i0]) / length), 3)] for d in dist]
        edge_id = f"kueste_{k + 1}"
        edges.append({"id": edge_id, "from": nid, "to": nxt, "name": "Küstenweg", "length_m": length,
                      "path": [list(p) for p in pts], "elevation": elev})
        default_ids.append(edge_id)

    # ---- Serpentinen hinauf und Abstieg
    theta_a = vol.polar(*point["n_serp_ab"])[1]
    theta_b = vol.polar(*point["n_serp_an"])[1]
    rim_a = vol.point(theta_a, _rim_radius(theta_a))
    rim_b = vol.point(theta_b, _rim_radius(theta_b))
    rim_a, rim_b = (_r(rim_a[0]), _r(rim_a[1])), (_r(rim_b[0]), _r(rim_b[1]))
    nodes.append({"id": "n_kraterrand", "x": rim_a[0], "y": rim_a[1], "name": NAMES["n_kraterrand"],
                  "default_edge": "rim_kurz"})
    nodes.append({"id": "n_abstiegsgabel", "x": rim_b[0], "y": rim_b[1], "name": NAMES["n_abstiegsgabel"]})

    up_pts = [(_r(x), _r(y)) for x, y in _serpentine_points(vol, point["n_serp_ab"], rim_a, theta_a, rng)]
    up_pts[0], up_pts[-1] = point["n_serp_ab"], rim_a
    up_len = polyline_length(up_pts)
    up_h = _road_height(up_len, node_h["n_serp_ab"], RIM_NODE_H, rng.uniform(0, 2 * math.pi))
    edges.append(_edge("serp_up", "n_serp_ab", "n_kraterrand", "Serpentinen zum Kraterrand", up_pts,
                       _limit_grade(_sampled(_r(up_len), up_h), MAX_ROAD_GRADE)))

    down_pts = [(_r(x), _r(y)) for x, y in reversed(_serpentine_points(vol, point["n_serp_an"], rim_b, theta_b, rng))]
    down_pts[0], down_pts[-1] = rim_b, point["n_serp_an"]
    down_len = polyline_length(down_pts)
    down_up = _road_height(down_len, node_h["n_serp_an"], RIM_NODE_H, rng.uniform(0, 2 * math.pi))
    edges.append(_edge("abstieg", "n_abstiegsgabel", "n_serp_an", "Abstieg Schlackenhang", down_pts,
                       _limit_grade(_sampled(_r(down_len), lambda s: down_up(down_len - s)), MAX_ROAD_GRADE)))

    # ---- Kraterkante: kurz (gegen den Uhrzeigersinn, A -> B) und ganz herum (im Uhrzeigersinn, A -> B)
    span_short = (theta_b - theta_a) % (2 * math.pi)
    for edge_id, name, theta_to, phase_n in (("rim_kurz", "Kurz zur Abstiegsgabel", theta_a + span_short, 1),
                                             ("rim_voll", "Kraterrunde ganz herum", theta_a - (2 * math.pi - span_short), 3)):
        pts = [(_r(x), _r(y)) for x, y in _rim_edge(vol, theta_a, theta_to)]
        pts[0], pts[-1] = rim_a, rim_b
        length = polyline_length(pts)

        def rim_h(s: float, length=length, n=phase_n) -> float:
            return RIM_NODE_H + 1.8 * math.sin(2 * math.pi * n * s / length)
        edges.append(_edge(edge_id, "n_kraterrand", "n_abstiegsgabel", name, pts, _sampled(_r(length), rim_h)))

    # ---- Lavafeld: Weg über den unteren Hang zwischen den beiden Küstenknoten
    ang_a, ang_b = vol.polar(*point["n_lava_ab"])[1], vol.polar(*point["n_lava_an"])[1]
    span = (ang_b - ang_a) % (2 * math.pi)
    controls = []
    for f in (0.12, 0.27, 0.40, 0.50, 0.62, 0.76, 0.90):
        th = ang_a + span * f
        inland = 70.0 + 120.0 * math.sin(math.pi * f) ** 0.9 + rng.uniform(-14.0, 14.0)
        controls.append(vol.point(th, vol.coast_radius(th) - inland))
    full = [point["n_lava_ab"], *[(_r(x), _r(y)) for x, y in controls], point["n_lava_an"]]
    place_i = 4                                   # Ortsknoten in der Mitte (Kontrollpunkt f = 0.50)
    place_pt = full[place_i]
    dense = _catmull(full, 24)
    cut = place_i * 24
    raw_pts = [_resample(dense[:cut + 1], STEP_M), _resample(dense[cut:], STEP_M)]
    lava_raw = []
    for pts in raw_pts:
        pts[0], pts[-1] = (point["n_lava_ab"] if pts is raw_pts[0] else place_pt), (place_pt if pts is raw_pts[0] else point["n_lava_an"])
        lava_raw.append([(_r(x), _r(y)) for x, y in pts])
    lava_all = lava_raw[0] + lava_raw[1][1:]
    lava_cum = [0.0]
    for a, b in zip(lava_all, lava_all[1:]):
        lava_cum.append(lava_cum[-1] + math.dist(a, b))
    total = lava_cum[-1]
    ph1, ph2 = rng.uniform(0, 6.28), rng.uniform(0, 6.28)

    def raw_h(i: int) -> float:
        s = lava_cum[i]
        x, y = lava_all[i]
        return 0.62 * vol.height(x, y) + 1.4 * math.sin(2 * math.pi * s / 310.0 + ph1) + 0.8 * math.sin(2 * math.pi * s / 130.0 + ph2)

    raw0, raw1 = raw_h(0), raw_h(len(lava_all) - 1)
    h_a, h_b = node_h["n_lava_ab"], node_h["n_lava_an"]

    def lava_h(i: int) -> float:
        s = lava_cum[i]
        return (raw_h(i) + (h_a - raw0) * (1 - _smoothstep(0, 220, s)) + (h_b - raw1) * (1 - _smoothstep(0, 220, total - s)))

    mid_i = len(lava_raw[0]) - 1
    heights = [lava_h(i) for i in range(len(lava_all))]
    limited = _limit_grade([[lava_cum[i], heights[i]] for i in range(len(lava_all))], 0.085)
    heights = [p[1] for p in limited]
    nodes.append({"id": "n_lava", "x": place_pt[0], "y": place_pt[1], "name": NAMES["n_lava"]})
    for edge_id, nid_from, nid_to, name, pts, lo, hi in (
            ("lava_a", "n_lava_ab", "n_lava", "Lavafeld Schwarzfurt", lava_raw[0], 0, mid_i),
            ("lava_b", "n_lava", "n_lava_an", "Weg zurück zur Küste", lava_raw[1], mid_i, len(lava_all) - 1)):
        length = polyline_length(pts)
        hs = heights[lo:hi + 1]
        cs = [lava_cum[i] - lava_cum[lo] for i in range(lo, hi + 1)]
        scale = length / cs[-1] if cs[-1] else 1.0
        hfun = _interp([c * scale for c in cs], hs)
        edges.append(_edge(edge_id, nid_from, nid_to, name, pts, _sampled(_r(length), hfun)))

    # ---- Anleger: Knoten am Ende des Hafenstegs, ohne Kanten (die Fähre H16a verbindet ihn später)
    px, py, nx, ny = frame.at(PIER_AT_M)
    dock = (_r(px - nx * (PIER_LENGTH_M + 2.0)), _r(py - ny * (PIER_LENGTH_M + 2.0)))
    nodes.append({"id": "n_anleger", "x": dock[0], "y": dock[1], "name": NAMES["n_anleger"]})

    by_id = {e["id"]: e for e in edges}
    branches = {
        "lava": ("n_lava_ab", "n_lava_an", ["lava_a", "lava_b"]),
        "berg_kurz": ("n_serp_ab", "n_serp_an", ["serp_up", "rim_kurz", "abstieg"]),
        "berg_voll": ("n_serp_ab", "n_serp_an", ["serp_up", "rim_voll", "abstieg"]),
    }
    routes = []
    for rid, name, keys in ROUTES:
        chosen = {branches[k][0]: branches[k] for k in keys}
        seq: list[str] = []
        skip_until: str | None = None
        for edge_id in default_ids:
            e = by_id[edge_id]
            if skip_until is not None:
                if e["from"] != skip_until:
                    continue
                skip_until = None
            if e["from"] in chosen:
                _, to, branch_edges = chosen[e["from"]]
                seq += branch_edges
                skip_until = to
                continue
            seq.append(edge_id)
        routes.append({"id": rid, "name": name, "edges": seq, "length_m": _r(sum(by_id[e]["length_m"] for e in seq))})
    network = {"nodes": nodes, "edges": edges, "default_route": default_ids, "routes": routes}
    extras = {"rim_a": rim_a, "rim_b": rim_b, "theta_a": theta_a, "theta_b": theta_b, "lava": place_pt, "dock": dock,
              "lava_angles": (ang_a, ang_b)}
    return network, extras


def _interp(xs: list[float], ys: list[float]):
    def f(x: float) -> float:
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]
        lo, hi = 0, len(xs) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if xs[mid] <= x:
                lo = mid
            else:
                hi = mid
        return ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo])
    return f
