# SPDX-License-Identifier: EUPL-1.2
"""Übersichts- und Diagrammbild eines Laufs (PNG) mit Pillow und der mitgelieferten Schrift DejaVu Sans.

`render_overview(data, course=None, track=None)` -> Hochformat (1080 px breit, Höhe je nach Rundenzahl, mindestens 1350);
`render_charts(data)` -> Querformat 1600x900 mit Tempo/Pace, Herzfrequenz und Steigung/Höhe übereinander.
`data` kommt aus `overview.build_overview`. Gezeichnet wird mit doppelter Auflösung und verkleinert (Kantenglättung).
Kein matplotlib, kein Netzwerk, keine Daten außer denen aus `data` (Nutzername des Profils, Kennwerte)."""

from __future__ import annotations

import io
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .overview import fmt_pace

FONT_DIR = Path(__file__).resolve().parent / "fonts"
SS = 2                                          # Supersampling

BG, PANEL, PANEL2, LINE = "#0b0d10", "#151a20", "#1d242c", "#333d49"
TEXT, MUTED, ACCENT, WARN, OK, HR_COL = "#f4f7fa", "#aab4bf", "#4cc2ff", "#ffb000", "#35d07f", "#ff6b81"
ZONE_COLORS = ("#9ad7ff", "#35d07f", "#ffd23f", "#ff9f1c", "#ff5a5f")
MAX_LAP_ROWS = 24


class ImageError(RuntimeError):
    pass


@lru_cache(maxsize=32)
def _font(bold: bool, size: int) -> ImageFont.FreeTypeFont:
    path = FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
    try:
        return ImageFont.truetype(str(path), size)
    except OSError as e:
        raise ImageError(f"Schrift {path.name} nicht ladbar: {e}") from e


class Canvas:
    """Zeichenfläche in logischen Pixeln; intern SS-fach vergrößert."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w * SS, h * SS), BG)
        self.d = ImageDraw.Draw(self.img)

    @staticmethod
    def _p(v):
        return [round(x * SS) for x in v]

    def rect(self, box, fill=None, outline=None, radius=0, width=1):
        self.d.rounded_rectangle(self._p(box), radius=radius * SS, fill=fill, outline=outline, width=width * SS)

    def line(self, pts, fill, width=1):
        self.d.line(self._p([c for p in pts for c in p]), fill=fill, width=max(1, round(width * SS)), joint="curve")

    def poly(self, pts, fill):
        self.d.polygon(self._p([c for p in pts for c in p]), fill=fill)

    def ellipse(self, cx, cy, r, fill, outline=None, width=1):
        self.d.ellipse(self._p([cx - r, cy - r, cx + r, cy + r]), fill=fill, outline=outline, width=width * SS)

    def text(self, xy, s, size, fill=TEXT, bold=False, anchor="la", maxw=None):
        s = str(s)
        f = _font(bold, size * SS)
        if maxw is not None:
            while len(s) > 1 and f.getlength(s) > maxw * SS:
                s = s.rstrip("…")[:-1].rstrip() + "…"
        self.d.text((xy[0] * SS, xy[1] * SS), s, font=f, fill=fill, anchor=anchor)

    def width(self, s, size, bold=False) -> float:
        return _font(bold, size * SS).getlength(str(s)) / SS

    def png(self) -> bytes:
        out = self.img.resize((self.w, self.h), Image.LANCZOS)
        buf = io.BytesIO()
        out.save(buf, "PNG", optimize=True)
        return buf.getvalue()


# --------------------------------------------------------------------------- Diagramme
def _nice(lo: float, hi: float, n: int = 4) -> tuple[float, float, list[float]]:
    if not math.isfinite(lo) or not math.isfinite(hi):
        lo, hi = 0.0, 1.0
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    a, b = math.floor(lo / step) * step, math.ceil(hi / step) * step
    ticks, v = [], a
    while v <= b + step * 1e-6:
        ticks.append(round(v, 6))
        v += step
    return a, b, ticks


def _tfmt(t_s: float) -> str:
    m = int(round(t_s / 60))
    return f"{m // 60}:{m % 60:02d} h" if m >= 120 else f"{m} min"


def line_chart(cv: Canvas, box, xs, ys, color, *, title, unit="", ymin=None, ymax=None, tick_fmt=None, right_fmt=None,
               fill=True, step=False, marks=(), bands=None, size=22, y2=None, color2=None):
    """Linien-/Flächendiagramm in `box` (x0, y0, x1, y1). `ys` darf None enthalten (Lücke). `bands`: [(lo, hi, farbe)].
    `y2` (zweite Reihe, eigene Skala nicht angezeigt) wird als dünne Linie darübergelegt."""
    x0, y0, x1, y1 = box
    cv.rect(box, fill=PANEL, outline=LINE, radius=14)
    cv.text((x0 + 16, y0 + 10), title, size, MUTED, bold=True)
    if unit:
        cv.text((x1 - 16, y0 + 10), unit, size - 3, MUTED, anchor="ra")
    pl, pr, pt, pb = x0 + 62, x1 - (70 if right_fmt else 18), y0 + 18 + size, y1 - 34
    valid = [(x, y) for x, y in zip(xs, ys) if y is not None]
    if len(valid) < 2:
        cv.text(((x0 + x1) / 2, (y0 + y1) / 2), "Keine Messwerte", size, MUTED, anchor="mm")
        return
    vy = [y for _, y in valid]
    lo = min(vy) if ymin is None else ymin
    hi = max(vy) if ymax is None else ymax
    a, b, ticks = _nice(lo, hi, 3)
    if ymin is not None:
        a = ymin
    if ymax is not None:
        b = ymax
    ticks = [t for t in ticks if a - 1e-9 <= t <= b + 1e-9]
    xlo, xhi = xs[0], xs[-1] if xs[-1] > xs[0] else xs[0] + 1
    X = lambda x: pl + (x - xlo) / (xhi - xlo) * (pr - pl)         # noqa: E731
    Y = lambda y: pb - (min(max(y, a), b) - a) / ((b - a) or 1) * (pb - pt)   # noqa: E731
    for lo_b, hi_b, col in bands or []:
        ya, yb = Y(min(hi_b, b)), Y(max(lo_b, a))
        if yb > ya:
            cv.rect((pl, ya, pr, yb), fill=col)
    for t in ticks:
        cv.line([(pl, Y(t)), (pr, Y(t))], LINE, 1)
        cv.text((pl - 8, Y(t)), tick_fmt(t) if tick_fmt else f"{t:g}", size - 4, MUTED, anchor="rm")
        if right_fmt:
            cv.text((pr + 8, Y(t)), right_fmt(t), size - 4, MUTED, anchor="lm")
    for m in marks:
        if xlo < m < xhi:
            cv.line([(X(m), pt), (X(m), pb)], "#2a323c", 1)
    # Segmente ohne Lücken
    seg, segs = [], []
    for x, y in zip(xs, ys):
        if y is None:
            if len(seg) > 1:
                segs.append(seg)
            seg = []
        else:
            seg.append((x, y))
    if len(seg) > 1:
        segs.append(seg)
    for sg in segs:
        pts = []
        for i, (x, y) in enumerate(sg):
            if step and i:
                pts.append((X(x), Y(sg[i - 1][1])))
            pts.append((X(x), Y(y)))
        if fill:
            cv.poly([(pts[0][0], pb)] + pts + [(pts[-1][0], pb)], _blend(color, PANEL, 0.22))
        cv.line(pts, color, 3)
    if y2 is not None:
        v2 = [(x, y) for x, y in zip(xs, y2) if y is not None]
        if len(v2) > 1:
            lo2, hi2 = min(y for _, y in v2), max(y for _, y in v2)
            if hi2 - lo2 < 1e-9:
                hi2 = lo2 + 1
            Y2 = lambda y: pb - (y - lo2) / (hi2 - lo2) * (pb - pt) * 0.9 - 4        # noqa: E731
            cv.line([(X(x), Y2(y)) for x, y in v2], color2 or WARN, 2)
    for tx in (xlo, (xlo + xhi) / 2, xhi):
        cv.text((X(tx), pb + 6), _tfmt(tx), size - 6, MUTED, anchor="ma")


def _blend(fg: str, bg: str, a: float) -> str:
    f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * a + y * (1 - a)):02x}" for x, y in zip(f, b))


def _hr_bands(hr_max):
    if not hr_max:
        return None
    lim = [0.0, 0.6, 0.7, 0.8, 0.9, 1.3]
    return [(lim[i] * hr_max, lim[i + 1] * hr_max, _blend(ZONE_COLORS[i], PANEL, 0.12)) for i in range(5)]


def _series(data: dict):
    s = data["series"]
    xs = s["t_s"]
    speed = s["speed_kmh"]
    return xs, speed, s["hr_bpm"], s["incline_pct"], s["altitude_m"]


def _tempo_chart(cv, box, data, size=22):
    xs, speed, *_ = _series(data)
    vals = [v for v in speed if v is not None]
    top = (math.ceil(max(vals) + 0.5)) if vals else 10
    line_chart(cv, box, xs, speed, ACCENT, title="Tempo und Pace", unit="km/h  |  rechts: min/km", ymin=0, ymax=max(top, 4),
               tick_fmt=lambda v: f"{v:g}", right_fmt=lambda v: fmt_pace(v) if v > 0.3 else "", marks=data.get("lap_marks_s", ()),
               size=size)


def _hr_chart(cv, box, data, size=22):
    xs, _, hr, *_ = _series(data)
    vals = [v for v in hr if v is not None]
    if not vals:
        line_chart(cv, box, xs, [None] * len(xs), HR_COL, title="Herzfrequenz", size=size)
        cv.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + 26), "Kein Herzfrequenz-Gurt verbunden", size - 4, MUTED, anchor="mm")
        return
    hm = data.get("hr_max")
    lo, hi = min(vals) - 5, max(vals) + 5
    line_chart(cv, box, xs, hr, HR_COL, title="Herzfrequenz" + (" (Zonen nach Maximalpuls)" if hm else ""), unit="Schläge/min",
               ymin=max(0, math.floor(lo / 10) * 10), ymax=math.ceil(hi / 10) * 10, bands=_hr_bands(hm), fill=not hm,
               marks=data.get("lap_marks_s", ()), size=size)


def _incline_chart(cv, box, data, size=22):
    xs, _, _, inc, alt = _series(data)
    vals = [v for v in inc if v is not None]
    hi = max(vals) if vals else 1
    line_chart(cv, box, xs, inc, WARN, title="Steigung (orange, Fläche) und Höhe (grün, relativ)", unit="% Steigung",
               ymin=0, ymax=max(2, math.ceil(hi + 0.5)), step=True, marks=data.get("lap_marks_s", ()), size=size,
               y2=alt, color2=OK)


def render_charts(data: dict) -> bytes:
    """Querformat 1600x900: Tempo/Pace, Herzfrequenz, Steigung/Höhe übereinander."""
    W, H = 1600, 900
    cv = Canvas(W, H)
    cv.text((32, 18), f"{data['title']}  ·  {data['user_name']}", 30, TEXT, bold=True, maxw=W - 64)
    cv.text((32, 58), f"{data['start_text']}  ·  {data['outcome_text']}", 20, MUTED)
    top, gap = 96, 14
    h = (H - top - 20 - 2 * gap) // 3
    for i, fn in enumerate((_tempo_chart, _hr_chart, _incline_chart)):
        y = top + i * (h + gap)
        fn(cv, (24, y, W - 24, y + h), data, size=24)
    return cv.png()


# --------------------------------------------------------------------------- Inselskizze
def _course_sketch(cv: Canvas, box, course, track):
    x0, y0, x1, y1 = box
    cv.rect(box, fill="#0e2a3d", radius=14)
    pts = list(course.points)
    lat0 = sum(p[0] for p in pts) / len(pts)
    kx = math.cos(math.radians(lat0))
    xs, ys = [p[1] * kx for p in pts], [-p[0] for p in pts]
    mx0, mx1, my0, my1 = min(xs), max(xs), min(ys), max(ys)
    pad = 24
    sc = min((x1 - x0 - 2 * pad) / ((mx1 - mx0) or 1), (y1 - y0 - 2 * pad) / ((my1 - my0) or 1))
    ox = x0 + ((x1 - x0) - (mx1 - mx0) * sc) / 2
    oy = y0 + ((y1 - y0) - (my1 - my0) * sc) / 2
    P = lambda p: (ox + (p[1] * kx - mx0) * sc, oy + (-p[0] - my0) * sc)        # noqa: E731
    shape = [P(p) for p in pts]
    cv.poly(shape, "#2c4a36")
    cv.line(shape + [shape[0]], "#e8d9a8", 3)
    run = (track or {}).get("points") or []
    if len(run) > 1:
        rp = [P(p) for p in run]
        cv.line(rp, ACCENT, 6)
        cv.ellipse(*rp[0], 9, OK, BG, 3)
        cv.ellipse(*rp[-1], 9, WARN, BG, 3)
    cv.text((x1 - 14, y1 - 12), f"{course.name} (fiktiv)", 18, MUTED, anchor="rb")


# --------------------------------------------------------------------------- Übersicht
def render_overview(data: dict, course=None, track=None) -> bytes:
    """Hochformat 1080 px breit (mindestens 1350 hoch): Titel, Kennwerte, HF-Zonen, Diagramme, Kurs, Runden."""
    W, M = 1080, 36
    laps = data["laps"][:MAX_LAP_ROWS]
    more = len(data["laps"]) - len(laps)
    stats = data["stats"]
    rows_stats = math.ceil(len(stats) / 3)
    y_stats = 190
    y_zones = y_stats + rows_stats * 118 + 14
    zones = data.get("zones") or []
    y_charts = y_zones + (112 if zones else 0)
    chart_h = 190
    y_course = y_charts + 3 * (chart_h + 12) + 8
    course_h = 400 if course is not None else 0
    y_laps = y_course + (course_h + 16 if course is not None else 0)
    lap_h = 46
    H = max(1350, y_laps + 70 + (len(laps) + (1 if more > 0 else 0)) * lap_h + 54)
    cv = Canvas(W, H)

    # Kopf
    cv.rect((0, 0, W, 160), fill="#10151a")
    cv.text((M, 26), data["title"], 52, TEXT, bold=True, maxw=W - 2 * M)
    cv.text((M, 96), f"{data['user_name']}  ·  {data['start_text']}", 28, MUTED, maxw=W - 2 * M)
    oc = OK if data["outcome"] == "finished" else "#ff8a86"
    cv.text((M, 130), data["outcome_text"] + (f": {data['reason']}" if data["reason"] else ""), 22, oc, bold=True,
            maxw=W - 2 * M)

    # Kennwerte (3 Spalten)
    tw = (W - 2 * M - 2 * 14) / 3
    for i, st in enumerate(stats):
        cx, cy = M + (i % 3) * (tw + 14), y_stats + (i // 3) * 118
        cv.rect((cx, cy, cx + tw, cy + 106), fill=PANEL, outline=LINE, radius=14)
        cv.text((cx + 16, cy + 10), st["label"], 21, MUTED, bold=True, maxw=tw - 32)
        vw = cv.width(st["value"], 50, True)
        cv.text((cx + 16, cy + 36), st["value"], 50, TEXT, bold=True)
        if st.get("unit"):
            cv.text((cx + 22 + vw, cy + 70), st["unit"], 21, MUTED, maxw=tw - 40 - vw)

    # HF-Zonen
    if zones:
        cv.text((M, y_zones + 2), "Herzfrequenz-Zonen (Anteil der Trainingszeit)", 22, MUTED, bold=True)
        bx0, bx1, by = M, W - M, y_zones + 36
        x = bx0
        for z in zones:
            wz = (bx1 - bx0) * z["percent"] / 100
            if wz > 0.5:
                cv.rect((x, by, x + wz, by + 34), fill=ZONE_COLORS[z["zone"] - 1])
            x += wz
        cw = (bx1 - bx0) / 5
        for i, z in enumerate(zones):
            cv.rect((bx0 + i * cw, by + 46, bx0 + i * cw + 14, by + 60), fill=ZONE_COLORS[i], radius=3)
            cv.text((bx0 + i * cw + 20, by + 42), f"Z{z['zone']} {z['percent']:.0f} %".replace(".", ","), 19, TEXT, maxw=cw - 24)

    # Diagramme
    for i, fn in enumerate((_tempo_chart, _hr_chart, _incline_chart)):
        yy = y_charts + i * (chart_h + 12)
        fn(cv, (M, yy, W - M, yy + chart_h), data, size=21)

    # Kurs
    if course is not None:
        _course_sketch(cv, (M, y_course, W - M, y_course + course_h), course, track)

    # Runden
    cv.text((M, y_laps), "Runden", 30, TEXT, bold=True)
    ty = y_laps + 44
    cols = [(M, 0), (470, 0), (610, 0), (720, 0), (830, 0), (930, 0)]
    heads = data["lap_columns"]
    cv.rect((M, ty, W - M, ty + lap_h - 4), fill=PANEL2, radius=8)
    for (cx, _), hd in zip(cols, heads):
        cv.text((cx + 12, ty + 8), hd, 19, MUTED, bold=True)
    for r, lap in enumerate(laps):
        yy = ty + (r + 1) * lap_h
        cv.line([(M, yy + lap_h - 2), (W - M, yy + lap_h - 2)], LINE, 1)
        label = f"{lap['index']}  {lap['label']}"
        if lap["result"] and lap["result"] != "fertig":
            cv.text((cols[1][0] - 8, yy + 14), lap["result"], 16, WARN, anchor="ra")
            label_w = 470 - M - 120
        else:
            label_w = 470 - M - 20
        vals = [label, lap["duration"], lap["distance"], lap["pace"], lap["hr"], lap["incline"]]
        for c, ((cx, _), v) in enumerate(zip(cols, vals)):
            nxt = cols[c + 1][0] if c + 1 < len(cols) else W - M
            cv.text((cx + 12, yy + 9), v, 22, TEXT, maxw=label_w if c == 0 else nxt - cx - 20)
    if more > 0:
        cv.text((M + 12, ty + (len(laps) + 1) * lap_h + 8), f"… und {more} weitere Runden", 20, MUTED)
    cv.text((W - M, H - 14), "myrun_training", 16, "#59636e", anchor="rb")
    return cv.png()
