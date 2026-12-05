# SPDX-License-Identifier: EUPL-1.2
"""ZWO-Import/-Export (Zwift-Workout-Dateien, Laufvariante). Siehe docs/ZWO.md.

Power wird als Anteil der Referenzgeschwindigkeit gelesen (nicht offiziell belegt, Entscheidung des Nutzers)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET     # nur zum Schreiben; Lesen fremder Dateien über defusedxml

from defusedxml import ElementTree as DET
from defusedxml.common import DefusedXmlException

from ..users import UserProfile, pace_to_speed_kmh
from .model import (PACE_PCT_RANGE, POWER_PCT_RANGE, Message, Repeat, Segment, Workout, WorkoutError,
                    expanded_step_count, iter_segments, slugify)

MYRUN_PACE_START = "myrun_pace_s_per_km_start"
MYRUN_PACE_END = "myrun_pace_s_per_km_end"
MAX_BYTES = 1_000_000
PACE_INDEX = {0: "mile", 1: "5k", 2: "10k", 3: "half", 4: "marathon"}
PACE_INDEX_REV = {v: k for k, v in PACE_INDEX.items()}
POWER_MIN, POWER_MAX = PACE_PCT_RANGE[0] / 100.0, PACE_PCT_RANGE[1] / 100.0   # 0,3 .. 2,0


class ZwoError(WorkoutError):
    """ZWO-Datei nicht importierbar bzw. nicht exportierbar."""


def _lower(attrs) -> dict[str, str]:
    return {k.lower(): v for k, v in attrs.items()}


class _Ctx:
    def __init__(self):
        self.warnings: list[str] = []
        self.distance_mode = False
        self.sport = "run"

    def warn(self, msg: str):
        if msg not in self.warnings:
            self.warnings.append(msg)


def _float(attrs: dict, key: str, el: str, required: bool = True, default: float | None = None) -> float | None:
    if key not in attrs:
        if required:
            raise ZwoError(f"Element {el}: Attribut {key} fehlt")
        return default
    try:
        v = float(attrs[key].replace(",", "."))
    except ValueError:
        raise ZwoError(f"Element {el}: Attribut {key}=„{attrs[key]}“ ist keine Zahl") from None
    if v != v or v in (float("inf"), float("-inf")):
        raise ZwoError(f"Element {el}: Attribut {key} ist keine endliche Zahl")
    return v


def _power_pct(v: float, el: str, ctx: _Ctx) -> float:
    lo, hi = (POWER_MIN, POWER_MAX) if ctx.sport == "run" else (POWER_PCT_RANGE[0] / 100, POWER_PCT_RANGE[1] / 100)
    if v < lo or v > hi:
        ctx.warn(f"{el}: Power {v:g} außerhalb von {lo:g} bis {hi:g} - begrenzt")
        v = min(max(v, lo), hi)
    return round(v * 100.0, 4)


def _reference(attrs: dict, el: str, ctx: _Ctx) -> str:
    if "pace" not in attrs:
        return "10k"
    try:
        idx = int(float(attrs["pace"]))
    except ValueError:
        idx = -1
    if idx not in PACE_INDEX:
        ctx.warn(f"{el}: pace=„{attrs['pace']}“ unbekannt - 10-km-Referenz verwendet")
        return "10k"
    return PACE_INDEX[idx]


def _messages(node, ctx: _Ctx) -> list[Message]:
    out = []
    for child in node:
        if child.tag.lower() != "textevent":
            continue
        a = _lower(child.attrib)
        try:
            off = float(a.get("timeoffset", "0"))
        except ValueError:
            ctx.warn("textevent mit ungültigem timeoffset übersprungen")
            continue
        text = (a.get("message") or "").strip()
        if not text or off < 0:
            ctx.warn("textevent ohne Text oder mit negativem timeoffset übersprungen")
            continue
        out.append(Message(off, text[:200]))
    return out


def _warn_unknown(node, known: set[str], ctx: _Ctx, el: str):
    for k in node.attrib:
        if k.lower() not in known:
            ctx.warn(f"{el}: unbekanntes Attribut {k} ignoriert")
    for child in node:
        if child.tag.lower() != "textevent":
            ctx.warn(f"{el}: unbekanntes Unterelement {child.tag} ignoriert")


def _dur(seg_kw: dict, value: float, ctx: _Ctx) -> None:
    if ctx.distance_mode:
        seg_kw["distance_m"] = value
    else:
        seg_kw["duration_s"] = value


def _import_element(node, ctx: _Ctx) -> Segment | Repeat | None:
    el = node.tag
    name = el.lower()
    a = _lower(node.attrib)
    ref = _reference(a, el, ctx)
    msgs = _messages(node, ctx)
    base = {"reference": ref, "messages": msgs}

    def target(start, end):
        keys = (MYRUN_PACE_START, MYRUN_PACE_END)
        if any(k in a for k in keys):
            if ctx.sport != "run" or not all(k in a for k in keys):
                raise ZwoError(f"Element {el}: ungültige MyRun-Pace-Erweiterung")
            return {"speed_mode": "pace_absolute",
                    "pace_s_per_km_start": _float(a, MYRUN_PACE_START, el),
                    "pace_s_per_km_end": _float(a, MYRUN_PACE_END, el)}
        if ctx.sport == "bike":
            return {"speed_mode": "power_pct", "power_pct_start": start, "power_pct_end": end}
        return {"speed_mode": "pace_pct", "pace_pct_start": start, "pace_pct_end": end}
    if name in ("steadystate", "warmup", "cooldown", "ramp", "freeride", "maxeffort"):
        d = _float(a, "duration", el)
        if d <= 0:
            ctx.warn(f"{el}: Duration {d:g} ist nicht positiv - Element übersprungen")
            return None
        _dur(base, d, ctx)
    if name == "steadystate":
        _warn_unknown(node, {"duration", "power", "pace", MYRUN_PACE_START, MYRUN_PACE_END}, ctx, el)
        p = _power_pct(_float(a, "power", el), el, ctx)
        return Segment(label="Gleichmäßig", **target(p, p), **base)
    if name in ("warmup", "cooldown", "ramp"):
        _warn_unknown(node, {"duration", "powerlow", "powerhigh", "power", "pace", MYRUN_PACE_START, MYRUN_PACE_END}, ctx, el)
        if "powerlow" in a or "powerhigh" in a:
            lo = _float(a, "powerlow", el)
            hi = _float(a, "powerhigh", el)
        else:
            lo = hi = _float(a, "power", el)
        label = {"warmup": "Einlaufen", "cooldown": "Auslaufen", "ramp": "Rampe"}[name]
        return Segment(label=label, **target(_power_pct(lo, el, ctx), _power_pct(hi, el, ctx)), **base)
    if name in ("freeride", "maxeffort"):
        _warn_unknown(node, {"duration", "pace", "flatroad", "ftptest"}, ctx, el)
        ctx.warn(f"{el}: kein Sollwert - " + ("Leistung" if ctx.sport == "bike" else "Tempo") + " bleibt wie zuvor, bitte manuell steuern")
        return Segment(label="Frei" if name == "freeride" else "Maximal", speed_mode="hold", **base)
    if name == "intervalst":
        _warn_unknown(node, {"repeat", "onduration", "offduration", "onpower", "offpower", "pace",
                             "poweronlow", "poweronhigh", "powerofflow", "poweroffhigh"}, ctx, el)
        if any(k in a for k in ("poweronlow", "poweronhigh", "powerofflow", "poweroffhigh")):
            ctx.warn(f"{el}: PowerOnLow/PowerOnHigh/PowerOffLow/PowerOffHigh werden ignoriert")
        n = _float(a, "repeat", el)
        if n != int(n):
            raise ZwoError(f"Element {el}: Repeat muss ganzzahlig sein")
        on_d, off_d = _float(a, "onduration", el), _float(a, "offduration", el)
        if on_d <= 0 or off_d <= 0:
            raise ZwoError(f"Element {el}: OnDuration/OffDuration müssen positiv sein")
        on_p = _power_pct(_float(a, "onpower", el), el, ctx)
        off_p = _power_pct(_float(a, "offpower", el), el, ctx)
        on_kw: dict = {"reference": ref, "messages": msgs}
        off_kw: dict = {"reference": ref}
        _dur(on_kw, on_d, ctx)
        _dur(off_kw, off_d, ctx)
        return Repeat(count=int(n), segments=[
            Segment(label="An", **target(on_p, on_p), **on_kw),
            Segment(label="Aus", **target(off_p, off_p), **off_kw)])
    ctx.warn(f"Unbekanntes Element {el} übersprungen")
    return None


def import_zwo(data: bytes, filename: str = "", allow_non_run: bool = False) -> tuple[Workout, list[str]]:
    if isinstance(data, str):
        data = data.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ZwoError(f"ZWO-Datei zu groß ({len(data)} Bytes, höchstens {MAX_BYTES})")
    try:
        root = DET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as e:
        raise ZwoError(f"ZWO-Datei abgelehnt (DTD/Entities nicht erlaubt): {e}") from e
    except ET.ParseError as e:
        raise ZwoError(f"ZWO-Datei ist kein gültiges XML: {e}") from e
    ctx = _Ctx()
    if root.tag.lower() != "workout_file":
        raise ZwoError(f"Wurzelelement „{root.tag}“ statt workout_file - keine ZWO-Datei")
    meta: dict[str, str] = {}
    tags: list[str] = []
    workout_node = None
    for child in root:
        t = child.tag.lower()
        if t in ("author", "name", "description", "sporttype", "durationtype"):
            meta[t] = (child.text or "").strip()
        elif t == "tags":
            tags += [x.attrib.get("name", "").strip() for x in child if x.tag.lower() == "tag"
                     and x.attrib.get("name", "").strip()]
        elif t == "workout":
            workout_node = child
        else:
            ctx.warn(f"Unbekanntes Element {child.tag} übersprungen")
    sport = meta.get("sporttype", "")
    if not sport:
        ctx.warn("sportType fehlt - als Lauf angenommen")
    elif sport.lower() == "bike":
        ctx.sport = "bike"
    elif sport.lower() != "run":
        if not allow_non_run:
            raise ZwoError(f"sportType „{sport}\" ist kein Laufworkout (nur „run“ wird importiert)")
        ctx.warn(f"sportType „{sport}“ ist kein Lauf - trotzdem importiert")
    if meta.get("durationtype", "time").lower() == "distance":
        ctx.distance_mode = True
        ctx.warn("durationType=distance ist nicht belegt - Duration als Meter gelesen")
    elif meta.get("durationtype", "time").lower() not in ("time", ""):
        ctx.warn(f"durationType „{meta['durationtype']}“ unbekannt - Zeit in Sekunden angenommen")
    if workout_node is None:
        raise ZwoError("Element workout fehlt")
    blocks = []
    for node in workout_node:
        b = _import_element(node, ctx)
        if b is not None:
            blocks.append(b)
    if not blocks:
        raise ZwoError("Die Datei enthält keine importierbaren Workout-Elemente")
    stem = re.sub(r"\.zwo$", "", filename.replace("\\", "/").split("/")[-1], flags=re.I)
    name = meta.get("name") or stem or "Workout"
    w = Workout(id=slugify(stem or name), name=name, description=meta.get("description", ""),
                author=meta.get("author", ""), tags=tags, blocks=blocks, sport=ctx.sport,
                source=f"zwo:{filename.replace(chr(92), '/').split('/')[-1]}" if filename else "zwo")
    try:
        w.validate()
    except WorkoutError as e:
        raise ZwoError(f"Ungültige Werte in der ZWO-Datei - {e}") from e
    return w, ctx.warnings


# --------------------------------------------------------------------------- Export
def _ref_key(seg: Segment, user: UserProfile) -> str:
    return seg.reference if seg.reference in user.ref_paces_s_per_km else "10k"


def _pct_range(seg: Segment, user: UserProfile | None, what: str) -> tuple[float, float] | None:
    """Tempo des Segments als Prozent der Referenz (None bei hold)."""
    if seg.speed_mode == "hold":
        return None
    if seg.speed_mode == "pace_pct":
        return seg.pace_pct_start, seg.pace_pct_end
    if seg.speed_mode == "power_pct":
        return seg.power_pct_start, seg.power_pct_end
    if seg.speed_mode == "power_absolute":
        ftp = getattr(user, "ftp_w", None)
        if isinstance(ftp, bool) or not isinstance(ftp, (int, float)) or not 1 <= ftp <= 2000:
            raise ZwoError(f"{what}: Wattziel benötigt eine gültige FTP für den ZWO-Export")
        return seg.power_w_start / ftp * 100, seg.power_w_end / ftp * 100
    if user is None:
        raise ZwoError(f"{what}: absolutes Tempo lässt sich ohne Nutzer (Referenzpace) nicht als Power "
                       f"ausdrücken - bitte einen Nutzer angeben")
    ref = user.reference_speed_kmh(_ref_key(seg, user))
    if seg.speed_mode == "pace_absolute":
        seg.validate(what)
        return round(pace_to_speed_kmh(seg.pace_s_per_km_start), 1) / ref * 100.0, round(pace_to_speed_kmh(seg.pace_s_per_km_end), 1) / ref * 100.0
    return seg.speed_kmh_start / ref * 100.0, seg.speed_kmh_end / ref * 100.0


def _seconds(seg: Segment, user: UserProfile | None, what: str, warns: list[str]) -> int:
    if seg.duration_s is not None:
        return max(1, round(seg.duration_s))
    if user is None:
        raise ZwoError(f"{what}: Distanz lässt sich ohne Nutzer nicht in Zeit umrechnen - bitte Nutzer angeben")
    ref = user.reference_speed_kmh(_ref_key(seg, user))
    pr = _pct_range(seg, user, what)
    mean = ref if pr is None else ref * (pr[0] + pr[1]) / 200.0
    warns.append("Distanz in Zeit umgerechnet")
    return max(1, round(seg.distance_m / (mean / 3.6)))


def _p(v: float) -> str:
    return f"{v / 100.0:.4f}".rstrip("0").rstrip(".")


def _add_messages(el: ET.Element, seg: Segment):
    for m in seg.messages:
        ET.SubElement(el, "textevent", {"timeoffset": str(round(m.offset_s)), "message": m.text})


def export_zwo(workout: Workout, user: UserProfile | None = None) -> tuple[str, list[str]]:
    def has_nested(block):
        return isinstance(block, Repeat) and any(isinstance(child, Repeat) for child in block.segments)

    expanded_step_count(workout.blocks)
    nested = any(has_nested(block) for block in workout.blocks)
    if workout.sport == "bike" or nested:
        workout.validate()
    warns: list[str] = []
    root = ET.Element("workout_file")
    ET.SubElement(root, "author").text = workout.author
    ET.SubElement(root, "name").text = workout.name
    ET.SubElement(root, "description").text = workout.description
    ET.SubElement(root, "sportType").text = workout.sport
    ET.SubElement(root, "durationType").text = "time"
    tags = ET.SubElement(root, "tags")
    for t in workout.tags:
        ET.SubElement(tags, "tag", {"name": t})
    wo = ET.SubElement(root, "workout")

    def pace_attr(seg: Segment) -> dict:
        return {"pace": str(PACE_INDEX_REV[seg.reference])} if workout.sport == "run" else {}

    def emit(seg: Segment, what: str, first: bool, last: bool):
        dur = _seconds(seg, user, what, warns)
        pr = _pct_range(seg, user, what)
        if seg.distance_m is not None and seg.speed_mode == "hold":
            warns.append(f"{what}: Tempo unbekannt (hold) - Dauer über die Referenzpace geschätzt")
        if pr is None:
            warns.append(f"{what}: kein Sollwert (hold) - als FreeRide exportiert")
            el = ET.SubElement(wo, "FreeRide", {"Duration": str(dur), **pace_attr(seg)})
        elif abs(pr[0] - pr[1]) < 1e-9:
            el = ET.SubElement(wo, "SteadyState", {"Duration": str(dur), "Power": _p(pr[0]), **pace_attr(seg)})
        else:
            tag = "Ramp"
            if first and pr[1] > pr[0]:
                tag = "Warmup"
            elif last and pr[1] < pr[0]:
                tag = "Cooldown"
            el = ET.SubElement(wo, tag, {"Duration": str(dur), "PowerLow": _p(pr[0]), "PowerHigh": _p(pr[1]),
                                         **pace_attr(seg)})
        if seg.speed_mode == "pace_absolute":
            el.set(MYRUN_PACE_START, str(seg.pace_s_per_km_start))
            el.set(MYRUN_PACE_END, str(seg.pace_s_per_km_end))
            warns.append("Absolute Pace als relative Power exportiert; außerhalb von MyRun hängt das Tempo von der Referenzpace ab")
        _add_messages(el, seg)

    def constant(seg: Segment, what: str):
        pr = _pct_range(seg, user, what)
        return seg.speed_mode != "pace_absolute" and pr is not None and abs(pr[0] - pr[1]) < 1e-9 and not seg.messages

    n = len(workout.blocks)
    for bi, b in enumerate(workout.blocks, 1):
        what = f"Block {bi}"
        if isinstance(b, Repeat):
            segs = b.segments
            if has_nested(b):
                warns.append("Verschachtelte Wiederholungen für ZWO ausgerollt")

                def emit_nested(block):
                    if isinstance(block, Repeat):
                        for _ in range(block.count):
                            for child in block.segments:
                                emit_nested(child)
                    else:
                        emit(block, what, False, False)

                emit_nested(b)
            elif (len(segs) == 2 and all(constant(s, what) for s in segs) and segs[0].reference == segs[1].reference):
                on, off = segs
                ET.SubElement(wo, "IntervalsT", {
                    "Repeat": str(b.count), "OnDuration": str(_seconds(on, user, what, warns)),
                    "OffDuration": str(_seconds(off, user, what, warns)),
                    "OnPower": _p(_pct_range(on, user, what)[0]), "OffPower": _p(_pct_range(off, user, what)[0]),
                    **pace_attr(on)})
            else:
                for r in range(b.count):
                    for s in segs:
                        emit(s, f"{what} (Wdh. {r + 1})", False, False)
        else:
            emit(b, what, bi == 1, bi == n)
    allsegs = [s for b in workout.blocks for s in iter_segments(b)]
    if any(s.incline_pct_start != 0 or s.incline_pct_end != 0 for s in allsegs):
        warns.append("ZWO kennt keine Steigung - geht verloren")
    ET.indent(root)
    xml = ET.tostring(root, encoding="unicode")
    seen: list[str] = []
    for w in warns:
        if w not in seen:
            seen.append(w)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n", seen
