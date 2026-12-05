# SPDX-License-Identifier: EUPL-1.2
"""Workout-Modell (eigenes JSON-Format) und Auflösung in konkrete Schritte für einen Nutzer.

Die echten Tempo-/Steigungsgrenzen erzwingt später der SafetyGuard; die Prüfungen hier sind nur
Plausibilitätsgrenzen des Modells."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..errors import MyRunError
from ..users import REFERENCE_KEYS, REFERENCE_NAMES, SLUG_RE, UserProfile, format_pace, pace_to_speed_kmh

FORMAT = "myrun_training.workout"
VERSION = 1

SPEED_MODES = ("pace_pct", "pace_absolute", "absolute", "hold", "power_pct", "power_absolute")
POWER_PCT_RANGE = (0.0, 1000.0)
PACE_PCT_RANGE = (30.0, 200.0)
SPEED_RANGE = (0.8, 25.0)
INCLINE_RANGE = (-3.0, 15.0)
REPEAT_RANGE = (1, 100)
MAX_REPEAT_DEPTH = 3
MAX_EXPANDED_STEPS = 1000


class WorkoutError(MyRunError):
    """Ungültiges Workout."""


def slugify(text: str, fallback: str = "workout") -> str:
    t = text.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9_-]+", "-", t).strip("-_")[:32].strip("-_")
    return t or fallback


@dataclass
class Message:
    offset_s: float
    text: str


@dataclass
class Segment:
    label: str = ""
    duration_s: float | None = None
    distance_m: float | None = None
    speed_mode: str = "pace_pct"
    pace_pct_start: float | None = None
    pace_pct_end: float | None = None
    speed_kmh_start: float | None = None
    speed_kmh_end: float | None = None
    incline_pct_start: float = 0.0
    incline_pct_end: float = 0.0
    reference: str = "10k"
    messages: list[Message] = field(default_factory=list)

    power_pct_start: float | None = None
    power_pct_end: float | None = None
    power_w_start: float | None = None
    power_w_end: float | None = None

    pace_s_per_km_start: float | None = None
    pace_s_per_km_end: float | None = None

    def __post_init__(self):
        if self.pace_pct_end is None:
            self.pace_pct_end = self.pace_pct_start
        if self.pace_s_per_km_end is None:
            self.pace_s_per_km_end = self.pace_s_per_km_start
        if self.speed_kmh_end is None:
            self.speed_kmh_end = self.speed_kmh_start
        if self.power_pct_end is None:
            self.power_pct_end = self.power_pct_start
        if self.power_w_end is None:
            self.power_w_end = self.power_w_start

    def validate(self, where: str = "Segment") -> None:
        def bad(msg: str):
            raise WorkoutError(f"{where}: {msg}")

        def num(v, name, lo=None, hi=None, unit=""):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                bad(f"{name} muss eine Zahl sein")
            if lo is not None and not lo <= v <= hi:
                bad(f"{name} ({v:g}) muss zwischen {lo:g} und {hi:g}{unit} liegen")

        if not isinstance(self.label, str):
            bad("label muss Text sein")
        if (self.duration_s is None) == (self.distance_m is None):
            bad("duration_s oder distance_m angeben (genau eines von beiden)")
        if self.duration_s is not None:
            num(self.duration_s, "duration_s")
            if self.duration_s <= 0:
                bad("duration_s muss größer als 0 sein")
        if self.distance_m is not None:
            num(self.distance_m, "distance_m")
            if self.distance_m <= 0:
                bad("distance_m muss größer als 0 sein")
        if self.speed_mode not in SPEED_MODES:
            bad(f"speed_mode „{self.speed_mode}“ unbekannt (erlaubt: {', '.join(SPEED_MODES)})")
        if self.speed_mode == "pace_pct":
            if self.pace_pct_start is None:
                bad("pace_pct_start fehlt")
            if self.pace_pct_end is None:
                self.pace_pct_end = self.pace_pct_start
            num(self.pace_pct_start, "pace_pct_start", *PACE_PCT_RANGE, unit=" %")
            num(self.pace_pct_end, "pace_pct_end", *PACE_PCT_RANGE, unit=" %")
        elif self.speed_mode == "pace_absolute":
            if self.pace_s_per_km_start is None:
                bad("pace_s_per_km_start fehlt")
            for name in ("pace_s_per_km_start", "pace_s_per_km_end"):
                pace = getattr(self, name)
                num(pace, name)
                if pace % 1:
                    bad(f"{name} muss aus ganzen Sekunden bestehen (min:ss)")
                if pace <= 0:
                    bad(f"{name} muss größer als 0 sein")
                speed = pace_to_speed_kmh(pace)
                if not math.isfinite(speed) or not SPEED_RANGE[0] <= speed <= SPEED_RANGE[1]:
                    bad(f"{name} ({format_pace(pace)} min/km; {speed:g} km/h) außerhalb des erlaubten Tempobereichs "
                        f"{SPEED_RANGE[0]:g}–{SPEED_RANGE[1]:g} km/h")
        elif self.speed_mode == "absolute":
            if self.speed_kmh_start is None:
                bad("speed_kmh_start fehlt")
            if self.speed_kmh_end is None:
                self.speed_kmh_end = self.speed_kmh_start
            num(self.speed_kmh_start, "speed_kmh_start", *SPEED_RANGE, unit=" km/h")
            num(self.speed_kmh_end, "speed_kmh_end", *SPEED_RANGE, unit=" km/h")
        elif self.speed_mode == "power_pct":
            if self.power_pct_start is None:
                bad("power_pct_start fehlt")
            num(self.power_pct_start, "power_pct_start", *POWER_PCT_RANGE, unit=" % FTP")
            num(self.power_pct_end, "power_pct_end", *POWER_PCT_RANGE, unit=" % FTP")
        elif self.speed_mode == "power_absolute":
            if self.power_w_start is None:
                bad("power_w_start fehlt")
            num(self.power_w_start, "power_w_start", 0, 2000, unit=" W")
            num(self.power_w_end, "power_w_end", 0, 2000, unit=" W")
        num(self.incline_pct_start, "incline_pct_start", *INCLINE_RANGE, unit=" %")
        num(self.incline_pct_end, "incline_pct_end", *INCLINE_RANGE, unit=" %")
        if self.reference not in REFERENCE_KEYS:
            bad(f"reference „{self.reference}“ unbekannt (erlaubt: {', '.join(REFERENCE_KEYS)})")
        for i, m in enumerate(self.messages, 1):
            if isinstance(m.offset_s, bool) or not isinstance(m.offset_s, (int, float)) or m.offset_s < 0:
                bad(f"Meldung {i}: offset_s muss eine Zahl >= 0 sein")
            if not isinstance(m.text, str) or not m.text.strip() or len(m.text) > 200:
                bad(f"Meldung {i}: text muss ein nichtleerer Text (höchstens 200 Zeichen) sein")

    def to_dict(self) -> dict:
        d: dict = {"type": "segment", "label": self.label}
        if self.duration_s is not None:
            d["duration_s"] = self.duration_s
        if self.distance_m is not None:
            d["distance_m"] = self.distance_m
        d["speed_mode"] = self.speed_mode
        if self.speed_mode == "pace_pct":
            d["pace_pct_start"], d["pace_pct_end"] = self.pace_pct_start, self.pace_pct_end
        elif self.speed_mode == "pace_absolute":
            d["pace_s_per_km_start"], d["pace_s_per_km_end"] = self.pace_s_per_km_start, self.pace_s_per_km_end
        elif self.speed_mode == "absolute":
            d["speed_kmh_start"], d["speed_kmh_end"] = self.speed_kmh_start, self.speed_kmh_end
        elif self.speed_mode == "power_pct":
            d["power_pct_start"], d["power_pct_end"] = self.power_pct_start, self.power_pct_end
        elif self.speed_mode == "power_absolute":
            d["power_w_start"], d["power_w_end"] = self.power_w_start, self.power_w_end
        d["incline_pct_start"], d["incline_pct_end"] = self.incline_pct_start, self.incline_pct_end
        d["reference"] = self.reference
        d["messages"] = [{"offset_s": m.offset_s, "text": m.text} for m in self.messages]
        return d

    @classmethod
    def from_dict(cls, d: dict, where: str = "Segment") -> "Segment":
        if not isinstance(d, dict):
            raise WorkoutError(f"{where}: Objekt erwartet")
        msgs = []
        raw = d.get("messages") or []
        if not isinstance(raw, list):
            raise WorkoutError(f"{where}: messages muss eine Liste sein")
        for i, m in enumerate(raw, 1):
            if not isinstance(m, dict):
                raise WorkoutError(f"{where}: Meldung {i} muss ein Objekt sein")
            msgs.append(Message(m.get("offset_s", 0), m.get("text", "")))
        inc_s = d.get("incline_pct_start", 0.0)
        seg = cls(label=d.get("label", ""), duration_s=d.get("duration_s"), distance_m=d.get("distance_m"),
                  speed_mode=d.get("speed_mode", "pace_pct"),
                  pace_pct_start=d.get("pace_pct_start"), pace_pct_end=d.get("pace_pct_end"),
                  pace_s_per_km_start=d.get("pace_s_per_km_start"), pace_s_per_km_end=d.get("pace_s_per_km_end"),
                  speed_kmh_start=d.get("speed_kmh_start"), speed_kmh_end=d.get("speed_kmh_end"),
                  power_pct_start=d.get("power_pct_start"), power_pct_end=d.get("power_pct_end"),
                  power_w_start=d.get("power_w_start"), power_w_end=d.get("power_w_end"),
                  incline_pct_start=inc_s, incline_pct_end=d.get("incline_pct_end", inc_s),
                  reference=d.get("reference", "10k"), messages=msgs)
        seg.validate(where)
        return seg


@dataclass
class Repeat:
    count: int
    segments: list[Segment | Repeat] = field(default_factory=list)

    def validate(self, where: str = "Wiederholung", depth: int = 1) -> None:
        if depth > MAX_REPEAT_DEPTH:
            raise WorkoutError(f"{where}: höchstens {MAX_REPEAT_DEPTH} Ebenen von Wiederholungen erlaubt")
        if isinstance(self.count, bool) or not isinstance(self.count, int) or not REPEAT_RANGE[0] <= self.count <= REPEAT_RANGE[1]:
            raise WorkoutError(f"{where}: count muss eine ganze Zahl zwischen 1 und 100 sein")
        if not isinstance(self.segments, list) or not self.segments:
            raise WorkoutError(f"{where}: mindestens ein Segment erforderlich")
        for j, s in enumerate(self.segments, 1):
            child_where = f"{where}, Segment {j}"
            if isinstance(s, Repeat):
                s.validate(child_where, depth + 1)
            elif isinstance(s, Segment):
                s.validate(child_where)
            else:
                raise WorkoutError(f"{child_where}: Segment oder Wiederholung erwartet")

    def to_dict(self) -> dict:
        return {"type": "repeat", "count": self.count, "segments": [s.to_dict() for s in self.segments]}


Block = Segment | Repeat


def iter_segments(block: Block):
    """Liefert enthaltene Segmente einmal, ohne Wiederholungen auszurollen."""
    if isinstance(block, Repeat):
        for child in block.segments:
            yield from iter_segments(child)
    else:
        yield block


def expanded_step_count(blocks: list[Block]) -> int:
    """Prüft Struktur und Obergrenze vor dem Ausrollen, auch bei direktem resolve()."""
    def count(block: Block, depth: int) -> int:
        if isinstance(block, Segment):
            return 1
        if not isinstance(block, Repeat):
            raise WorkoutError("Segment oder Wiederholung erwartet")
        if depth > MAX_REPEAT_DEPTH:
            raise WorkoutError(f"Höchstens {MAX_REPEAT_DEPTH} Ebenen von Wiederholungen erlaubt")
        if isinstance(block.count, bool) or not isinstance(block.count, int) or not REPEAT_RANGE[0] <= block.count <= REPEAT_RANGE[1]:
            raise WorkoutError("count muss eine ganze Zahl zwischen 1 und 100 sein")
        if not isinstance(block.segments, list) or not block.segments:
            raise WorkoutError("Wiederholung: mindestens ein Segment erforderlich")
        total = 0
        for child in block.segments:
            total += count(child, depth + 1)
            if total * block.count > MAX_EXPANDED_STEPS:
                raise WorkoutError(f"Workout enthält mehr als {MAX_EXPANDED_STEPS} aufgelöste Schritte")
        return total * block.count

    total = 0
    for block in blocks:
        total += count(block, 1)
        if total > MAX_EXPANDED_STEPS:
            raise WorkoutError(f"Workout enthält mehr als {MAX_EXPANDED_STEPS} aufgelöste Schritte")
    return total


@dataclass
class Workout:
    id: str
    name: str
    description: str = ""
    author: str = ""
    tags: list[str] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    source: str = "editor"
    sport: str = "run"

    def validate(self) -> None:
        if not isinstance(self.id, str) or not SLUG_RE.match(self.id):
            raise WorkoutError("Workout-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        if not isinstance(self.name, str) or not self.name.strip():
            raise WorkoutError("Name darf nicht leer sein")
        if not isinstance(self.tags, list) or not all(isinstance(t, str) for t in self.tags):
            raise WorkoutError("tags muss eine Liste von Texten sein")
        if self.sport not in ("run", "bike"):
            raise WorkoutError("sport muss run oder bike sein")
        if not isinstance(self.blocks, list) or not self.blocks:
            raise WorkoutError("Das Workout enthält keine Blöcke")
        expanded_step_count(self.blocks)
        for i, b in enumerate(self.blocks, 1):
            if not isinstance(b, (Segment, Repeat)):
                raise WorkoutError(f"Block {i}: Segment oder Wiederholung erwartet")
            b.validate(f"Block {i}")
            for seg in iter_segments(b):
                if self.sport == "run" and seg.speed_mode in ("power_pct", "power_absolute"):
                    raise WorkoutError(f"Block {i}: power_pct ist nur für Radworkouts erlaubt")
                if self.sport == "bike":
                    if seg.speed_mode not in ("power_pct", "power_absolute", "hold"):
                        raise WorkoutError(f"Block {i}: Radworkouts erlauben nur power_pct, power_absolute oder hold")
                    if any(v is not None for v in (seg.pace_pct_start, seg.pace_pct_end, seg.speed_kmh_start, seg.speed_kmh_end, seg.pace_s_per_km_start, seg.pace_s_per_km_end)):
                        raise WorkoutError(f"Block {i}: Tempovorgaben sind für Radworkouts nicht erlaubt")
                    if seg.speed_mode == "hold" and (seg.power_pct_start is not None or seg.power_pct_end is not None):
                        raise WorkoutError(f"Block {i}: hold darf keine Leistungsvorgabe enthalten")
                    if seg.speed_mode == "power_absolute" and (seg.power_pct_start is not None or seg.power_pct_end is not None):
                        raise WorkoutError(f"Block {i}: Watt und FTP-Prozent dürfen nicht gemischt werden")
                    if seg.speed_mode != "power_absolute" and (seg.power_w_start is not None or seg.power_w_end is not None):
                        raise WorkoutError(f"Block {i}: Wattvorgaben passen nicht zum Modus")
                    if seg.distance_m is not None:
                        raise WorkoutError(f"Block {i}: Radworkouts benötigen duration_s")
                    if seg.incline_pct_start != 0 or seg.incline_pct_end != 0:
                        raise WorkoutError(f"Block {i}: Steigung ist für Radworkouts nicht erlaubt")

    def to_dict(self) -> dict:
        d = {"format": FORMAT, "version": VERSION, "id": self.id, "name": self.name,
             "description": self.description, "author": self.author, "tags": list(self.tags),
             "source": self.source, "blocks": [b.to_dict() for b in self.blocks]}
        if self.sport != "run":
            d["sport"] = self.sport
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Workout":
        if not isinstance(d, dict):
            raise WorkoutError("Workout muss ein JSON-Objekt sein")
        if d.get("format") != FORMAT:
            raise WorkoutError(f"Kein Workout-Format (erwartet \"format\": \"{FORMAT}\")")
        if d.get("version") != VERSION:
            raise WorkoutError(f"Workout-Version {d.get('version')!r} nicht unterstützt (erwartet {VERSION})")
        raw_blocks = d.get("blocks")
        if not isinstance(raw_blocks, list) or not raw_blocks:
            raise WorkoutError("blocks muss eine nichtleere Liste sein")
        def parse_block(b: dict, where: str, depth: int = 1) -> Block:
            if not isinstance(b, dict):
                raise WorkoutError(f"{where}: Objekt erwartet")
            kind = b.get("type") or ("repeat" if "segments" in b else "segment")
            if kind == "repeat":
                if depth > MAX_REPEAT_DEPTH:
                    raise WorkoutError(f"{where}: höchstens {MAX_REPEAT_DEPTH} Ebenen von Wiederholungen erlaubt")
                children = b.get("segments")
                if not isinstance(children, list):
                    raise WorkoutError(f"{where}: segments muss eine Liste sein")
                return Repeat(count=b.get("count", 1), segments=[
                    parse_block(child, f"{where}, Segment {j}", depth + 1)
                    for j, child in enumerate(children, 1)])
            if kind == "segment":
                return Segment.from_dict(b, where)
            raise WorkoutError(f"{where}: unbekannter Typ „{kind}“")

        blocks = [parse_block(b, f"Block {i}") for i, b in enumerate(raw_blocks, 1)]
        w = cls(id=d.get("id", ""), name=d.get("name", ""), description=str(d.get("description", "")),
                author=str(d.get("author", "")), tags=d.get("tags") or [], blocks=blocks,
                source=str(d.get("source", "editor")), sport=d.get("sport", "run"))
        w.validate()
        return w


# --------------------------------------------------------------------------- Auflösung
@dataclass
class ResolvedStep:
    index: int
    label: str
    block_index: int
    repeat_index: int | None
    repeat_count: int | None
    duration_s: float | None
    distance_m: float | None
    speed_start_kmh: float | None
    speed_end_kmh: float | None
    incline_start_pct: float
    incline_end_pct: float
    messages: list[Message]
    est_duration_s: float
    est_distance_m: float | None
    reference: str = "10k"
    notes: list[str] = field(default_factory=list)
    power_w_start: float | None = None
    power_w_end: float | None = None
    repeat_path: list[dict[str, int]] = field(default_factory=list)


def resolve(workout: Workout, user: UserProfile, use_reference_keys: bool = False) -> list[ResolvedStep]:
    """Rollt Wiederholungen aus und rechnet Tempi für den Nutzer in km/h um."""
    steps: list[ResolvedStep] = []
    expanded_step_count(workout.blocks)
    if workout.sport == "bike":
        workout.validate()
        segments = [s for b in workout.blocks for s in iter_segments(b)]
        if any(s.speed_mode == "power_pct" for s in segments):
            ftp = getattr(user, "ftp_w", None)
            if isinstance(ftp, bool) or not isinstance(ftp, (int, float)) or not math.isfinite(ftp) or not 1 <= ftp <= 2000:
                raise WorkoutError("Für Radworkouts mit Leistungsziel muss FTP (ftp_w) im Profil gültig angegeben sein")

    def one(seg: Segment, block_i: int, path: list[dict[str, int]]) -> None:
        rep_i = path[-1]["index"] if path else None
        rep_n = path[-1]["count"] if path else None
        notes: list[str] = []
        if workout.sport == "bike":
            ftp = getattr(user, "ftp_w", None)
            p0 = float(ftp * seg.power_pct_start / 100) if seg.speed_mode == "power_pct" else None
            p1 = float(ftp * seg.power_pct_end / 100) if seg.speed_mode == "power_pct" else None
            if seg.speed_mode == "power_absolute":
                p0, p1 = float(seg.power_w_start), float(seg.power_w_end)
            steps.append(ResolvedStep(index=len(steps) + 1, label=seg.label, block_index=block_i,
                repeat_index=rep_i, repeat_count=rep_n, duration_s=seg.duration_s, distance_m=None,
                speed_start_kmh=None, speed_end_kmh=None, incline_start_pct=0.0, incline_end_pct=0.0,
                messages=list(seg.messages), est_duration_s=seg.duration_s, est_distance_m=None,
                power_w_start=p0, power_w_end=p1, repeat_path=list(path)))
            return
        key = seg.reference if use_reference_keys else "10k"
        if key not in user.ref_paces_s_per_km:
            notes.append(f"Referenz {REFERENCE_NAMES[key]} fehlt im Profil - 10-km-Pace verwendet")
            key = "10k"
        ref = user.reference_speed_kmh(key)
        if seg.speed_mode == "pace_pct":
            s0, s1 = ref * seg.pace_pct_start / 100.0, ref * seg.pace_pct_end / 100.0
        elif seg.speed_mode == "pace_absolute":
            seg.validate()
            s0, s1 = round(pace_to_speed_kmh(seg.pace_s_per_km_start), 1), round(pace_to_speed_kmh(seg.pace_s_per_km_end), 1)
        elif seg.speed_mode == "absolute":
            s0, s1 = seg.speed_kmh_start, seg.speed_kmh_end
        else:
            s0 = s1 = None
        mean = (s0 + s1) / 2.0 if s0 is not None else ref
        if seg.duration_s is not None:
            est_t = seg.duration_s
            est_d = mean * seg.duration_s / 3.6 if s0 is not None else None
        else:
            est_d = seg.distance_m
            est_t = seg.distance_m / (mean / 3.6)
        steps.append(ResolvedStep(
            index=len(steps) + 1, label=seg.label, block_index=block_i, repeat_index=rep_i, repeat_count=rep_n,
            duration_s=seg.duration_s, distance_m=seg.distance_m, speed_start_kmh=s0, speed_end_kmh=s1,
            incline_start_pct=seg.incline_pct_start, incline_end_pct=seg.incline_pct_end,
            messages=list(seg.messages), est_duration_s=est_t, est_distance_m=est_d, reference=key,
            notes=notes, repeat_path=list(path)))

    def expand(block: Block, block_i: int, path: list[dict[str, int]]) -> None:
        if isinstance(block, Repeat):
            for i in range(1, block.count + 1):
                for child in block.segments:
                    expand(child, block_i, path + [{"index": i, "count": block.count}])
        else:
            one(block, block_i, path)

    for bi, b in enumerate(workout.blocks, 1):
        expand(b, bi, [])
    return steps


def summary(steps: list[ResolvedStep]) -> dict:
    speeds = [v for s in steps for v in (s.speed_start_kmh, s.speed_end_kmh) if v is not None]
    inclines = [v for s in steps for v in (s.incline_start_pct, s.incline_end_pct)]
    return {"total_est_duration_s": sum(s.est_duration_s for s in steps),
            "total_est_distance_m": sum(s.est_distance_m or 0.0 for s in steps),
            "max_speed_kmh": max(speeds) if speeds else None,
            "max_incline_pct": max(inclines) if inclines else None}


def profile_points(steps: list[ResolvedStep], *, sport: str = "run") -> list[tuple]:
    """(t_start, t_end, speed_start, speed_end, incline_start, incline_end) je Schritt.

    Bei hold-Segmenten bleibt das zuletzt bekannte Tempo (None, falls noch keines bekannt).
    Für Rad folgen zwei Werte: aufgelöste Watt am Anfang und Ende (None bei hold)."""
    pts, t, last = [], 0.0, None
    for s in steps:
        s0 = s.speed_start_kmh if s.speed_start_kmh is not None else last
        s1 = s.speed_end_kmh if s.speed_end_kmh is not None else s0
        point = (t, t + s.est_duration_s, s0, s1, s.incline_start_pct, s.incline_end_pct)
        if sport == "bike":
            point += (s.power_w_start, s.power_w_end)
        pts.append(point)
        t += s.est_duration_s
        last = s1
    return pts


def power_at(step: ResolvedStep, progress: float) -> float | None:
    """Linearer Watt-Sollwert für einen Schritt; hold hat keinen Sollwert."""
    if step.power_w_start is None:
        return None
    p = max(0.0, min(1.0, progress))
    return step.power_w_start + (step.power_w_end - step.power_w_start) * p
