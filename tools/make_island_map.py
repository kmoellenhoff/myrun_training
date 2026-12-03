#!/usr/bin/env python3
# SPDX-License-Identifier: EUPL-1.2
"""Erzeugt die 2D-Übersichtskarte einer Insel mit Wegenetz (PNG, nur Pillow): Klaus Island oder die Vulkaninsel.

    python tools/make_island_map.py [--course klaus_island] [--out docs/img/klaus_island_karte_2d.png] [--width 2400]
    python tools/make_island_map.py --course vulkaninsel          # H16b -> docs/img/vulkaninsel_karte_2d.png
    python tools/make_island_map.py --course lagunen_atoll        # -> docs/img/lagunen_atoll_karte_2d.png
    python tools/make_island_map.py --course nebelinsel           # -> docs/img/nebelinsel_karte_2d.png

Daten kommen aus `courses/island3d.py` (Kurs `island_fixed`) und dem Wegenetz darin (`course3d.network`): Land,
Höhen (aus den Wegeprofilen interpoliert), Küstenrunde mit km-Marken, Abzweige, Kreuzungen, Orte, Wahrzeichen und
alle Routen (Legende plus je eine Mini-Karte). Nichts ist auf feste Routen-IDs festgelegt. Schrift: DejaVu aus dem
Repo (`src/myrun_training/fonts`). Die Weboberfläche zeigt dieselbe Karte live unter „Inselkarte“ (`#/karte`)."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

try:
    import myrun_training  # noqa: F401
except ImportError:      # direkt aus dem Repo gestartet, ohne Installation
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PIL import Image, ImageDraw, ImageFont

import myrun_training
from myrun_training.courses import catalog
from myrun_training.courses.network import base_edge_id

REPO = Path(__file__).resolve().parent.parent
FONT_DIR = Path(myrun_training.__file__).resolve().parent / "fonts"
PALETTE = ["#ff5a5f", "#ffd23f", "#3ddc97", "#b388ff", "#ff9f1c", "#00c2ff", "#f06292", "#9ccc65", "#ffffff", "#a1887f"]
COAST = (244, 227, 193)
SEA = (28, 111, 138)
FOOTNOTE = ("Fiktive Insel, GPS-Lage im Mittelmeer vor Sardinien (nur für Virtual Run). "
            "Workout-Strecken liegen nicht auf der Insel.")
SKIP_TYPES = {"palm", "rock", "bush", "tree", "chest", "duck", "dead_tree", "ash_bush", "basalt", "post", "stilt_hut", "fir", "birch", "fern"}  # Gummiente bleibt versteckt (Easter Egg)
OBJECT_NAMES = {"lighthouse": "Leuchtturm", "bar": "Bar „Zum Laufenden Fass“", "wreck": "Wrack", "pier": "Steg",
                "duck": "Gummiente", "monkey_statue_5": "Affenstatue mit fünf Köpfen", "chest": "Schatztruhe (km-Marke)",
                "brewery": "Grog-Brauerei am Krater", "ferry_dock": "Fähranleger", "bridge_head": "Brückenkopf", "chapel": "Mooskapelle", "beacon": "Leuchtfeuer", "ghost_ship": "Geisterschiff"}
RAMP = [(0, (88, 148, 84)), (0.35, (150, 176, 92)), (0.65, (205, 170, 96)), (0.85, (160, 110, 74)), (1, (240, 236, 228))]


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


RAMP_VOLCANO = [(0, (62, 58, 56)), (0.35, (96, 88, 82)), (0.65, (128, 92, 72)), (0.85, (150, 70, 44)), (1, (236, 112, 52))]
RAMP_LAGOON = [(0, (58, 168, 160)), (0.35, (140, 210, 186)), (0.65, (236, 226, 176)), (0.85, (226, 200, 134)), (1, (255, 250, 236))]
RAMP_FOG = [(0, (44, 78, 82)), (0.35, (66, 110, 96)), (0.65, (112, 136, 130)), (0.85, (160, 172, 190)), (1, (228, 234, 248))]      # Nebelinsel
RAMPS = {"tropical": RAMP, "volcano": RAMP_VOLCANO, "lagoon": RAMP_LAGOON, "nebel": RAMP_FOG}      # Lagunen-Atoll: türkis → Sand
_ramp_theme = ["tropical"]       # gesetzt in render() je Kurs (Vulkan: Basalt → Glut)


def ramp(t):
    R = RAMPS.get(_ramp_theme[0], RAMP)
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(R, R[1:]):
        if t <= t1:
            f = (t - t0) / (t1 - t0)
            return tuple(round(a + (b - a) * f) for a, b in zip(c0, c1))
    return R[-1][1]


def fmt_len(m):
    return f"{m / 1000:.2f}".replace(".", ",") + " km" if m >= 1000 else f"{round(m)} m"


# ------------------------------------------------------------------ Daten
def profile_at(profile, d):
    if d <= profile[0][0]:
        return profile[0][1]
    for (d0, h0), (d1, h1) in zip(profile, profile[1:]):
        if d <= d1:
            return h0 + (h1 - h0) * (d - d0) / (d1 - d0) if d1 > d0 else h1
    return profile[-1][1]


def ascent(edges):
    return sum(max(0.0, b[1] - a[1]) for e in edges for a, b in zip(e["elevation"], e["elevation"][1:]))


def build_model(course):
    """Abzweige (zusammenhängende Kanten abseits der Standardroute), Farben, Routen, Kreuzungen, Höhenstützpunkte."""
    net = course["network"]
    nodes = {n["id"]: n for n in net["nodes"]}
    edges = {e["id"]: e for e in net["edges"]}
    physical = [dict(e) for e in net["edges"] if not e.get("reverse_of")]
    default = list(net["default_route"])
    default_physical = {base_edge_id(i) for i in default}
    coast_nodes = {n for i in default for n in (edges[i]["from"], edges[i]["to"])}
    others = [e for e in physical if e["id"] not in default_physical]
    parent = {e["id"]: e["id"] for e in others}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_node = {}
    for e in others:
        for n in (e["from"], e["to"]):
            if n not in coast_nodes:
                by_node.setdefault(n, []).append(e["id"])
    for ids in by_node.values():
        for i in ids[1:]:
            parent[find(i)] = find(ids[0])
    groups = {}
    for e in others:
        groups.setdefault(find(e["id"]), []).append(e)
    branches, branch_of = [], {}
    for i, lst in enumerate(groups.values()):
        inland = next((n for e in lst for n in (e["from"], e["to"]) if n not in coast_nodes), None)
        b = {"name": nodes[inland]["name"] if inland else lst[0]["name"], "color": PALETTE[i % len(PALETTE)],
             "edges": [e["id"] for e in lst], "length": sum(e["length_m"] for e in lst)}
        branches.append(b)
        for e in lst:
            branch_of[e["id"]] = b
    routes = []
    for r in net["routes"]:
        lst = [edges[i] for i in r["edges"]]
        used = []
        for e in lst:
            b = branch_of.get(base_edge_id(e["id"]))
            if b and b not in used:
                used.append(b)
        routes.append({"id": r["id"], "name": r["name"], "length": r["length_m"], "edges": r["edges"], "branches": used,
                       "ascent": ascent(lst)})
    out_n, in_n = {}, {}
    for e in physical:
        out_n[e["from"]] = out_n.get(e["from"], 0) + 1
        in_n[e["to"]] = in_n.get(e["to"], 0) + 1
    junctions = [{**n, "coast": n["id"] in coast_nodes, "junction": out_n.get(n["id"], 0) > 1 or in_n.get(n["id"], 0) > 1}
                 for n in net["nodes"]]
    samples = []
    for e in physical:
        P = e["path"]
        cum = [0.0]
        for a, b in zip(P, P[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        total, n, k = cum[-1] or 1.0, max(1, round(e["length_m"] / 35)), 1
        for s in range(n + 1):
            d = s / n * total
            while k < len(cum) - 1 and cum[k] < d:
                k += 1
            f = (d - cum[k - 1]) / (cum[k] - cum[k - 1]) if cum[k] > cum[k - 1] else 0.0
            a, b = P[k - 1], P[k]
            samples.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, profile_at(e["elevation"], d / total * e["length_m"])))
    for e in physical:
        e["_coast"] = e["id"] in default_physical
        e["_color"] = COAST if e["_coast"] else hexrgb(branch_of[e["id"]]["color"])
        e["_branch"] = branch_of.get(e["id"])
    return {"nodes": nodes, "edges": physical, "branches": branches, "routes": routes, "junctions": junctions,
            "samples": samples, "default": default}


def height_grid(samples, bbox, w):
    x0, x1, y0, y1 = bbox
    h = max(2, round(w * (y1 - y0) / (x1 - x0)))
    base = sum(s[2] for s in samples) / len(samples) * 0.6
    w0 = 1 / (500 ** 2 + 900) ** 1.4
    data = []
    for j in range(h):
        y = y1 - (j + 0.5) / h * (y1 - y0)
        for i in range(w):
            x = x0 + (i + 0.5) / w * (x1 - x0)
            sw, sv = w0, w0 * base
            for sx, sy, v in samples:
                g = 1 / ((sx - x) ** 2 + (sy - y) ** 2 + 900) ** 1.4
                sw += g
                sv += g * v
            data.append(sv / sw)
    return w, h, data


# ------------------------------------------------------------------ Zeichnen
class Painter:
    """Zeichnet mit Überabtastung (SS) und rechnet die Maße der 2400-px-Vorlage auf die gewählte Breite um."""

    def __init__(self, width):
        self.f = width / 2400
        self.ss = 2
        self.W, self.H = round(width), round(width * 0.75)
        self.img = Image.new("RGB", (self.W * self.ss, self.H * self.ss), (14, 22, 32))
        self.d = ImageDraw.Draw(self.img)
        self._fonts = {}

    def px(self, v):          # Vorlage (2400 breit) → Pixel des Überabtastungsbilds
        return v * self.f * self.ss

    def font(self, size, bold=False):
        key = (round(size * self.f * self.ss), bold)
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(str(FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), key[0])
        return self._fonts[key]

    def text_size(self, text, size, bold=False):
        b = self.d.textbbox((0, 0), text, font=self.font(size, bold))
        return (b[2] - b[0]) / (self.f * self.ss), (b[3] - b[1]) / (self.f * self.ss)

    def text(self, xy, text, size, fill=(255, 255, 255), bold=False, anchor="la", outline=None, ow=3):
        kw = {"stroke_width": round(self.px(ow)), "stroke_fill": outline} if outline else {}
        self.d.text((self.px(xy[0]), self.px(xy[1])), text, font=self.font(size, bold), fill=fill, anchor=anchor, **kw)

    def line(self, pts, color, width, joint=True):
        P = [(self.px(x), self.px(y)) for x, y in pts]
        w = max(1, round(self.px(width)))
        self.d.line(P, fill=color, width=w, joint="curve" if joint else None)
        r = w / 2
        for x, y in (P[0], P[-1]):
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=color)

    def poly(self, pts, fill=None, outline=None, width=1):
        P = [(self.px(x), self.px(y)) for x, y in pts]
        if fill:
            self.d.polygon(P, fill=fill)
        if outline:
            self.d.line(P + [P[0]], fill=outline, width=max(1, round(self.px(width))), joint="curve")

    def circle(self, c, r, fill=None, outline=None, width=1):
        x, y = self.px(c[0]), self.px(c[1])
        R = self.px(r)
        self.d.ellipse([x - R, y - R, x + R, y + R], fill=fill, outline=outline, width=max(1, round(self.px(width))))

    def rect(self, box, fill=None, outline=None, width=1, radius=0):
        b = [self.px(v) for v in box]
        if radius:
            self.d.rounded_rectangle(b, radius=self.px(radius), fill=fill, outline=outline, width=max(1, round(self.px(width))))
        else:
            self.d.rectangle(b, fill=fill, outline=outline, width=max(1, round(self.px(width))))

    def paste(self, im, xy, mask=None):
        self.img.paste(im, (round(self.px(xy[0])), round(self.px(xy[1]))), mask)

    def finish(self):
        return self.img.resize((self.W, self.H), Image.LANCZOS)


def symbol(p, kind, x, y, s=1.0):
    """Wahrzeichen-Symbole (Maße in Vorlagen-Pixeln um (x, y))."""
    k = s * 1.5
    def P(pts):
        return [(x + a * k, y + b * k) for a, b in pts]
    if kind == "lighthouse":
        p.poly(P([(-4, 9), (-2.5, -4), (2.5, -4), (4, 9)]), (255, 255, 255), (30, 30, 30), 1.5)
        p.poly(P([(-4, -4), (0, -10), (4, -4)]), (214, 40, 40), (30, 30, 30), 1.5)
    elif kind == "bar":
        p.circle((x, y), 7.5 * k, (141, 85, 36), (43, 26, 12), 2)
        p.line([(x - 7.5 * k, y - 3 * k), (x + 7.5 * k, y - 3 * k)], (43, 26, 12), 1.8)
        p.line([(x - 7.5 * k, y + 3 * k), (x + 7.5 * k, y + 3 * k)], (43, 26, 12), 1.8)
    elif kind == "wreck":
        p.poly(P([(-9, 0), (9, 0), (5, 7), (-5, 7)]), (109, 76, 65), (20, 20, 20), 1.5)
        p.line(P([(0, 0), (0, -9)]), (20, 20, 20), 2)
        p.line(P([(0, -8), (6, -4)]), (20, 20, 20), 2)
    elif kind == "chapel":
        p.poly(P([(-7, 7), (-7, -2), (0, -8), (7, -2), (7, 7)]), (138, 147, 160), (20, 20, 20), 1.5)
        p.line(P([(0, -9), (0, -13)]), (20, 20, 20), 2)
    elif kind == "beacon":
        p.poly(P([(-4, 7), (-2.5, -4), (2.5, -4), (4, 7)]), (154, 163, 176), (20, 20, 20), 1.5)
        p.circle((x, y - 7 * k), 3 * k, (255, 154, 46), (160, 56, 0), 1.5)
    elif kind == "ghost_ship":
        p.poly(P([(-9, 3), (9, 3), (6, 8), (-6, 8)]), (169, 196, 222), (74, 106, 138), 1.5)
        p.poly(P([(0, 3), (0, -9), (7, 0)]), (232, 244, 255), (74, 106, 138), 1.2)
    elif kind == "pier":
        p.poly(P([(-9, -2), (9, -2), (9, 2), (-9, 2)]), (198, 156, 109), (20, 20, 20), 1.5)
    elif kind == "duck":
        p.circle((x, y), 6 * k, (255, 214, 10), (20, 20, 20), 1.5)
        p.poly(P([(5, -1), (10, 1), (5, 3)]), (255, 140, 0))
    elif kind == "monkey_statue_5":
        p.poly(P([(0, -9), (8.5, -3), (5.2, 7), (-5.2, 7), (-8.5, -3)]), (158, 158, 158), (20, 20, 20), 1.5)
        p.circle((x, y - 1 * k), 2 * k, (60, 60, 60))
    elif kind == "chest":
        p.rect([x - 6 * k, y - 4 * k, x + 6 * k, y + 4 * k], (103, 61, 39), (218, 167, 85), 2, radius=2)
    elif kind == "brewery":          # H16b: Haus mit Kupferkessel
        p.poly(P([(-8, 7), (-8, -1), (0, -8), (8, -1), (8, 7)]), (140, 106, 70), (30, 30, 30), 1.5)
        p.circle((x, y + 1 * k), 3 * k, (196, 122, 70), (30, 30, 30), 1.5)
    elif kind == "ferry_dock":       # H16b: Landesteg mit Pfosten
        p.poly(P([(-9, -3), (9, -3), (9, 3), (-9, 3)]), (138, 106, 69), (20, 20, 20), 1.5)
        p.line(P([(-5, -3), (-5, -8)]), (20, 20, 20), 2)
        p.line(P([(5, -3), (5, -8)]), (20, 20, 20), 2)
    else:
        p.circle((x, y), 5 * k, (255, 255, 255), (20, 20, 20), 1.5)


def place_labels(p, items, rects, bounds):
    """Beschriftungen nach Priorität setzen: vier Positionen ausprobieren, bei Überlappung weglassen."""
    for it in sorted(items, key=lambda i: -i["prio"]):
        w, h = p.text_size(it["text"], it["size"], it.get("bold", False))
        x, y, r = it["x"], it["y"], it.get("r", 12)
        for dx, dy, anchor in ((0, -r - 6, "ms"), (0, r + 6, "mt"), (r + 8, h / 2 - 2, "lm"), (-r - 8, h / 2 - 2, "rm")):
            if anchor == "ms":
                box = (x - w / 2, y + dy - h, x + w / 2, y + dy)
            elif anchor == "mt":
                box = (x - w / 2, y + dy, x + w / 2, y + dy + h)
            elif anchor == "lm":
                box = (x + dx, y - h / 2, x + dx + w, y + h / 2)
            else:
                box = (x + dx - w, y - h / 2, x + dx, y + h / 2)
            box = (box[0] - 6, box[1] - 5, box[2] + 6, box[3] + 5)
            if box[0] < bounds[0] + 6 or box[2] > bounds[2] - 6 or box[1] < bounds[1] + 6 or box[3] > bounds[3] - 6:
                continue
            if any(box[0] < q[2] and box[2] > q[0] and box[1] < q[3] and box[3] > q[1] for q in rects):
                continue
            rects.append(box)
            ax = {"ms": (x, y + dy), "mt": (x, y + dy), "lm": (x + dx, y), "rm": (x + dx, y)}[anchor]
            p.text(ax, it["text"], it["size"], it.get("fill", (255, 255, 255)), it.get("bold", False), anchor=anchor, outline=(10, 20, 30))
            break


def point_at(path, dist, length):
    n = len(path)
    f = (dist % length) / length * n
    i = int(f) % n
    j = (i + 1) % n
    t = f - int(f)
    return path[i][0] + (path[j][0] - path[i][0]) * t, path[i][1] + (path[j][1] - path[i][1]) * t


def lagoon_outline(course, lag):
    """Innenrand des Atollrings (lokale Meter): die Lagune als Fläche innerhalb des Landrings."""
    path = course["path"]
    inner = []
    for i in range(0, len(path), 10):
        a, b = path[i - 1], path[(i + 1) % len(path)]
        n = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        inner.append((path[i][0] - (b[1] - a[1]) / n * lag["in_half_m"], path[i][1] + (b[0] - a[0]) / n * lag["in_half_m"]))
    return inner


def lagoon_bars(lag, T):
    """Sandbänke und Flachstellen als Polygone in Kartenpixeln (Abbildung T): [(Punkte, Datensatz)]."""
    out = []
    for bar in lag["sandbars"] + lag["shoals"]:
        pts = []
        for k in range(36):
            t_ = 2 * math.pi * k / 36
            u, v = bar["rx"] * math.cos(t_), bar["ry"] * math.sin(t_)
            pts.append(T(bar["x"] + u * math.cos(bar["rot"]) - v * math.sin(bar["rot"]), bar["y"] + u * math.sin(bar["rot"]) + v * math.cos(bar["rot"])))
        out.append((pts, bar))
    return out


def render(out, width=2400, course_id="klaus_island"):
    course = catalog.get_course(course_id)
    kms = sum(1 for mk in course["markers"] if mk["type"] == "km")
    m = build_model(course)
    _ramp_theme[0] = course["scenery"].get("theme", "tropical")
    land = course["scenery"]["land"]
    xs = [q[0] for q in land] + [s[0] for s in m["samples"]]
    ys = [q[1] for q in land] + [s[1] for s in m["samples"]]
    bbox = (min(xs), max(xs), min(ys), max(ys))
    p = Painter(width)

    # ---- Kartenfläche links
    MAP = (30, 100, 1590, 1720)            # x0, y0, x1, y1 (Vorlage)
    mw, mh = MAP[2] - MAP[0], MAP[3] - MAP[1]
    ext_w, ext_h = bbox[1] - bbox[0] + 360, bbox[3] - bbox[2] + 360
    sc = min(mw / ext_w, mh / ext_h)       # Pixel je Meter
    cx, cy = (bbox[0] + bbox[1]) / 2, (bbox[2] + bbox[3]) / 2
    mcx, mcy = (MAP[0] + MAP[2]) / 2, (MAP[1] + MAP[3]) / 2

    def T(x, y):
        return mcx + (x - cx) * sc, mcy - (y - cy) * sc

    p.rect(MAP, SEA, (240, 240, 240), 2, radius=14)
    land_px = [T(*q) for q in land]
    p.d.line([(p.px(x), p.px(y)) for x, y in land_px + [land_px[0]]], fill=(52, 140, 156), width=round(p.px(120 * sc)), joint="curve")
    p.d.line([(p.px(x), p.px(y)) for x, y in land_px + [land_px[0]]], fill=(88, 172, 178), width=round(p.px(56 * sc)), joint="curve")
    p.poly(land_px, fill=(227, 200, 143))
    # Höhenfärbung: Raster (Inverse-Distanz aus den Wegepunkten) bikubisch vergrößert, mit der Landfläche maskiert
    gw, gh, data = height_grid(m["samples"], bbox, 130)
    hmin, hmax = min(0.0, min(s[2] for s in m["samples"])), max(s[2] for s in m["samples"])
    lut = Image.new("RGB", (gw, gh))
    lut.putdata([ramp((v - hmin) / (hmax - hmin)) for v in data])
    bw, bh = round(p.px((bbox[1] - bbox[0]) * sc)), round(p.px((bbox[3] - bbox[2]) * sc))
    lut = lut.resize((bw, bh), Image.BICUBIC)
    mask = Image.new("L", p.img.size, 0)
    ImageDraw.Draw(mask).polygon([(p.px(x), p.px(y)) for x, y in land_px], fill=255)
    layer = Image.new("RGB", p.img.size, (0, 0, 0))
    ox, oy = T(bbox[0], bbox[3])
    layer.paste(lut, (round(p.px(ox)), round(p.px(oy))))
    p.img.paste(layer, (0, 0), mask)
    p.poly(land_px, outline=(247, 236, 208), width=3)
    lag = course["scenery"].get("lagoon")
    if lag:          # Lagunen-Atoll: türkise Lagune innerhalb des Rings, darin Sandbänke und Flachstellen
        p.poly([T(*q) for q in lagoon_outline(course, lag)], fill=(96, 206, 196), outline=(247, 236, 208), width=3)
        for pts, bar in lagoon_bars(lag, T):
            p.poly(pts, fill=(240, 228, 186) if bar["h_m"] > 0.5 else (150, 222, 205), outline=(247, 236, 208) if bar["walk"] else None, width=2)

    # ---- Wege (Küste zuerst), Rand dunkel
    for e in sorted(m["edges"], key=lambda e: not e["_coast"]):
        pts = [T(*q) for q in e["path"]]
        p.line(pts, (20, 20, 20), 12 if e["_coast"] else 11)
        p.line(pts, e["_color"], 8.5 if e["_coast"] else 7.5)

    # ---- Symbole
    rects, labels = [], []
    for n in m["junctions"]:
        x, y = T(n["x"], n["y"])
        if n["coast"] and not n["junction"]:
            continue
        inland = not n["coast"]
        p.circle((x, y), 11 if inland else 9, (255, 255, 255) if inland else (30, 30, 30), (30, 30, 30) if inland else (255, 255, 255), 3)
        rects.append((x - 14, y - 14, x + 14, y + 14))
        labels.append({"text": n["name"], "x": x, "y": y, "size": 30 if inland else 22, "bold": inland, "prio": 9 if inland else 3,
                       "fill": (255, 244, 184) if inland else (255, 255, 255)})
    for o in course["scenery"]["objects"]:
        if o["type"] in SKIP_TYPES or not o.get("label"):
            continue
        x, y = T(o["x"], o["y"])
        symbol(p, o["type"], x, y)
        rects.append((x - 20, y - 20, x + 20, y + 20))
        labels.append({"text": o["label"], "x": x, "y": y, "size": 24, "prio": 6, "r": 20, "fill": (255, 225, 225)})
    for mk in course["markers"]:
        x, y = T(*point_at(course["path"], mk["dist_m"], course["length_m"]))
        if mk["type"] == "km":
            p.circle((x, y), 15, (218, 167, 85), (103, 61, 39), 3)
            p.text((x, y), "".join(ch for ch in mk["label"] if ch.isdigit()), 22, (50, 25, 10), True, anchor="mm")
            rects.append((x - 17, y - 17, x + 17, y + 17))
        elif mk["type"] == "start":
            p.line([(x, y + 16), (x, y - 22)], (20, 20, 20), 4)
            p.poly([(x, y - 22), (x + 24, y - 14), (x, y - 6)], (229, 32, 27), (20, 20, 20), 2)
            rects.append((x - 6, y - 26, x + 28, y + 18))
            labels.append({"text": "Start / Ziel", "x": x, "y": y, "size": 26, "bold": True, "prio": 10, "r": 22, "fill": (255, 208, 204)})
    # Nordpfeil, Maßstab und Höhenlegende freihalten
    rects += [(MAP[2] - 110, MAP[1] + 20, MAP[2] - 20, MAP[1] + 190), (MAP[0] + 20, MAP[3] - 160, MAP[0] + 330, MAP[3] - 10), (MAP[0] + 20, MAP[3] - 90, MAP[0] + 1 * 1000 * sc + 260, MAP[3] - 10)]
    place_labels(p, labels, rects, MAP)

    # ---- Nordpfeil, Maßstab
    nx, ny = MAP[2] - 70, MAP[1] + 110
    p.line([(nx, ny + 52), (nx, ny - 40)], (255, 255, 255), 5)
    p.poly([(nx - 16, ny - 28), (nx, ny - 64), (nx + 16, ny - 28)], fill=(255, 255, 255))
    p.text((nx, ny + 58), "N", 34, (255, 255, 255), True, anchor="mt", outline=(10, 20, 30))
    L = 1000 * sc
    bx, by = MAP[0] + 40, MAP[3] - 50
    p.line([(bx, by), (bx + L, by)], (255, 255, 255), 6, joint=False)
    for k in (0, 0.5, 1):
        p.line([(bx + L * k, by - 14), (bx + L * k, by + 3)], (255, 255, 255), 5, joint=False)
    p.text((bx, by - 22), "0", 22, (255, 255, 255), anchor="ms", outline=(10, 20, 30))
    p.text((bx + L / 2, by + 10), "lokale Meter", 20, (255, 255, 255), anchor="mt", outline=(10, 20, 30))
    p.text((bx + L, by - 22), "1 km", 22, (255, 255, 255), anchor="ms", outline=(10, 20, 30))
    # Höhenlegende
    hx, hy = MAP[0] + 40, MAP[3] - 130
    for i in range(240):
        p.rect([hx + i * 1.0, hy, hx + i * 1.0 + 1.5, hy + 22], ramp(i / 239))
    p.text((hx, hy - 6), f"{round(hmin)} m", 22, (255, 255, 255), anchor="ls", outline=(10, 20, 30))
    p.text((hx + 240, hy - 6), f"{round(hmax)} m Höhe", 22, (255, 255, 255), anchor="rs", outline=(10, 20, 30))

    # ---- Titel
    p.text((30, 50), f"{course['name']} – Übersichtskarte", 54, (255, 255, 255), True, anchor="lm")
    p.text((2380, 50), f"Küstenrunde {course['length_m'] / 1000:g} km mit Abzweigen und {len(m['routes'])} Routen", 30, (200, 214, 226), anchor="rm")

    def fit(text, size, maxw, bold=False, smallest=14):
        """Schriftgröße so weit verkleinern, dass der Text in maxw (Vorlagen-Pixel) passt."""
        while size > smallest and p.text_size(text, size, bold)[0] > maxw:
            size -= 1
        return size

    # ---- Rechte Spalte: Routentabelle
    RX, RW = 1630, 750
    p.text((RX, 112), "Routen", 38, (255, 255, 255), True, anchor="lm")
    y = 150
    p.rect([RX, y, RX + RW, y + 34], (36, 48, 62))
    for xx, t_ in ((RX + 10, "Route"), (RX + 295, "Länge"), (RX + 410, "Anstieg"), (RX + 520, "Verlauf (Abzweige)")):
        p.text((xx, y + 17), t_, 22, (170, 190, 205), True, anchor="lm")
    y += 34
    for i, r in enumerate(m["routes"]):
        rh = max(60, 16 + 30 * len(r["branches"]))
        p.rect([RX, y, RX + RW, y + rh], (22, 32, 44) if i % 2 == 0 else (28, 40, 54))
        p.text((RX + 10, y + rh / 2), r["name"], fit(r["name"], 23, 275, True), (255, 255, 255), True, anchor="lm")
        p.text((RX + 295, y + rh / 2), fmt_len(r["length"]), 23, anchor="lm")
        p.text((RX + 410, y + rh / 2), f"{round(r['ascent'])} m", 23, anchor="lm")
        if not r["branches"]:
            p.text((RX + 520, y + rh / 2), "nur Küstenweg", 21, (200, 214, 226), anchor="lm")
        for k, b in enumerate(r["branches"]):
            yy = y + rh / 2 + (k - (len(r["branches"]) - 1) / 2) * 30
            p.circle((RX + 530, yy), 8, hexrgb(b["color"]), (10, 10, 10), 2)
            p.text((RX + 545, yy), b["name"], fit(b["name"], 19, RW - 555), anchor="lm")
        y += rh
    # ---- Mini-Karten
    y += 26
    p.text((RX, y + 10), "Routen im Überblick", 34, (255, 255, 255), True, anchor="lm")
    y += 44
    cols = 3 if len(m["routes"]) <= 6 else 4           # mehr Routen: kleinere Mini-Karten, Legende bleibt im Bild
    cw = RW / cols
    chh = 250 if cols == 3 else 200
    rows = -(-len(m["routes"]) // cols)
    for i, r in enumerate(m["routes"]):
        col, row = i % cols, i // cols
        bx0, by0 = RX + col * cw, y + row * (chh + 8)
        p.rect([bx0 + 4, by0, bx0 + cw - 4, by0 + chh], SEA, (200, 210, 220), 1.5, radius=8)
        msc = min((cw - 56) / ext_w, (chh - 96) / ext_h)
        mx, my = bx0 + cw / 2, by0 + 14 + (chh - 96) / 2 + 10
        def Tm(x_, y_, mx=mx, my=my, msc=msc):
            return mx + (x_ - cx) * msc, my - (y_ - cy) * msc
        p.poly([Tm(*q) for q in land], fill={"volcano": (88, 80, 76), "lagoon": (232, 222, 176), "nebel": (74, 104, 98)}.get(_ramp_theme[0], (125, 160, 100)), outline=(240, 230, 200), width=1.5)
        if lag:          # C3: die Lagune ist Wasser (nicht Land), die Sandbänke bleiben Land
            p.poly([Tm(*q) for q in lagoon_outline(course, lag)], fill=(84, 176, 184), outline=(240, 230, 200), width=1.2)
            for pts, bar in lagoon_bars(lag, Tm):
                if bar["h_m"] > 0.5:
                    p.poly(pts, fill=(232, 222, 176), outline=(240, 230, 200) if bar["walk"] else None, width=1)
        used = {base_edge_id(edge_id) for edge_id in r["edges"]}
        for e in m["edges"]:
            if e["id"] not in used:
                p.line([Tm(*q) for q in e["path"]], (190, 200, 205) if e["_coast"] else (160, 190, 170), 2.2)
        for e in m["edges"]:
            if e["id"] in used:
                pts = [Tm(*q) for q in e["path"]]
                p.line(pts, (15, 15, 15), 8)
                p.line(pts, e["_color"], 5.5)
        p.text((bx0 + cw / 2, by0 + chh - 40), r["name"], fit(r["name"], 19, cw - 16, True), (255, 255, 255), True, anchor="mm")
        p.text((bx0 + cw / 2, by0 + chh - 17), fmt_len(r["length"]), 18, (200, 214, 226), anchor="mm")
    y += rows * (chh + 8) + 24

    # ---- Legende
    p.text((RX, y + 8), "Legende", 34, (255, 255, 255), True, anchor="lm")
    y += 44
    items = [("line", COAST, "Küstenweg (Standardroute)")]
    items += [("line", hexrgb(b["color"]), f"Abzweig {b['name']} ({fmt_len(b['length'])})") for b in m["branches"]]
    types = []
    for o in course["scenery"]["objects"]:
        if o.get("label") and o["type"] not in SKIP_TYPES and o["type"] not in types:
            types.append(o["type"])
    items += [("sym", t, OBJECT_NAMES.get(t, t)) for t in types]
    items += [("sym", "chest", f"Schatztruhe an jedem Kilometer (1–{kms})"), ("node", None, "Kreuzung bzw. Ort (mit Namen)")]
    for i, (kind, val, text) in enumerate(items):
        lx, ly = RX, y + i * 34
        if kind == "line":
            p.line([(lx + 6, ly + 16), (lx + 42, ly + 16)], (20, 20, 20), 12)
            p.line([(lx + 6, ly + 16), (lx + 42, ly + 16)], val, 8)
        elif kind == "sym":
            symbol(p, val, lx + 24, ly + 16, 0.9)
        else:
            p.circle((lx + 24, ly + 16), 9, (255, 255, 255), (30, 30, 30), 3)
        p.text((lx + 56, ly + 16), text, 20, anchor="lm")

    # ---- Fußnote
    p.rect([0, 1738, 2400, 1800], (10, 16, 24))
    words, lines_, cur = FOOTNOTE.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if p.text_size(t, 24)[0] > 2340:
            lines_.append(cur)
            cur = wd
        else:
            cur = t
    lines_.append(cur)
    for i, ln in enumerate(lines_):
        p.text((30, 1752 + i * 30), ln, 24, (190, 204, 216))
    img = p.finish()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    return m


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--course", default="klaus_island", help="Insel mit Wegenetz aus dem Katalog (klaus_island, vulkaninsel oder lagunen_atoll)")
    ap.add_argument("--out", default=None, help="Ausgabedatei (Standard: docs/img/<insel>_karte_2d.png)")
    ap.add_argument("--width", type=int, default=2400, help="Bildbreite in Pixeln (Höhe = 3/4)")
    a = ap.parse_args(argv)
    out = a.out or str(REPO / "docs" / "img" / f"{a.course}_karte_2d.png")
    m = render(out, a.width, a.course)
    for r in m["routes"]:
        print(f"{r['name']}: {fmt_len(r['length'])}, Anstieg {round(r['ascent'])} m, Abzweige: {', '.join(b['name'] for b in r['branches']) or '-'}")
    print(out)


if __name__ == "__main__":
    main()
