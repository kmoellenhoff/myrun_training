# SPDX-License-Identifier: EUPL-1.2
"""Nutzerprofile (nur Profilwerte, keine Zugangsdaten) und ihre Ablage als JSON."""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .virtual_course import DEFAULT_COURSE, MAX_OFFSET_M, course_ids
from .errors import MyRunError

REFERENCE_KEYS = ("mile", "5k", "10k", "half", "marathon")
REFERENCE_NAMES = {"mile": "1 Meile", "5k": "5 km", "10k": "10 km", "half": "Halbmarathon",
                   "marathon": "Marathon"}

PACE_MIN_S, PACE_MAX_S = 120.0, 900.0          # 2:00 .. 15:00 min/km
SLUG_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
DEFAULT_AVATAR = "classic"      # ursprüngliche Klötzchenfigur (Entscheidung des Nutzers, 01.12.2026)
AVATAR_IDS = ("runner", "classic", "kenney-sailor", "kenney-navigator", "kenney-scout")
BOT_LEVELS = ("off", "few", "medium", "many")   # Mitläufer (Bots) in der 3D-Ansicht, reine Anzeige


class UserError(MyRunError):
    """Ungültiges oder fehlendes Nutzerprofil."""


def parse_pace(text: str) -> float:
    """„4:30“ oder „4:30 min/km“ -> 270,0 Sekunden pro km."""
    if not isinstance(text, str):
        raise UserError(f"Pace muss als Text wie „4:30“ angegeben werden, nicht {text!r}")
    t = text.strip().lower().replace("min/km", "").replace("/km", "").strip()
    m = re.fullmatch(r"(\d{1,2}):([0-5]\d)", t)
    if not m:
        raise UserError(f"Pace „{text}“ nicht lesbar - erwartet Minuten:Sekunden, z. B. 4:30 (min/km)")
    return float(int(m.group(1)) * 60 + int(m.group(2)))


def format_pace(s_per_km: float) -> str:
    total = int(round(s_per_km))
    return f"{total // 60}:{total % 60:02d}"


def pace_to_speed_kmh(s_per_km: float) -> float:
    if not s_per_km or s_per_km <= 0:
        raise UserError("Pace muss größer als 0 sein")
    return 3600.0 / s_per_km


def speed_to_pace(kmh: float) -> float:
    if not kmh or kmh <= 0:
        raise UserError("Tempo muss größer als 0 sein")
    return 3600.0 / kmh


SERIAL_MIN, SERIAL_MAX = 1_000_000_000, 4_294_967_295     # FIT uint32z, wie Fit File Faker es verlangt


@dataclass
class GarminSettings:
    """Nur Einstellungen - nie E-Mail, Passwort oder Token (die liegen unter <data_dir>/secrets/)."""
    upload_enabled: bool = False
    device: str = ""                 # Gerät für Fit File Faker: Produktnummer als Text (z. B. "4315") oder FIT-Name
    serial_number: int | None = None  # leer = stabile Nummer aus der Nutzer-ID
    upload_images: bool = True       # nach dem Upload Übersichts- und Diagrammbild an die Aktivität hängen


@dataclass
class StravaSettings:
    """Nur der Schalter - nie Client-Secret oder Tokens (die liegen unter <data_dir>/secrets/)."""
    post_enabled: bool = False       # nach dem Lauf Name/Beschreibung der per Garmin synchronisierten Aktivität nachbessern


@dataclass
class PhotoSettings:
    enabled: bool = True
    max_count: int = 12
    upload_garmin: bool = True


@dataclass
class HrSensorSettings:
    address: str = ""
    name: str = ""


@dataclass
class VirtualCourseSettings:
    """Virtueller Kurs für die FIT-Datei (GPS-Positionen auf einem fiktiven Rundkurs, sub_sport virtual_activity)."""
    enabled: bool = False
    course: str = DEFAULT_COURSE
    start_offset_m: float = 0.0       # Startpunkt auf dem Kurs: Strecke ab Kursanfang


@dataclass
class AutoLapSettings:
    """Auto-Lap beim freien Training (Strecke ablaufen / Freies Fahren): nach jeweils so vielen km eine neue Runde.
    Reine Aufzeichnung, im Workout gelten die Workout-Schritte als Runden."""
    enabled: bool = False
    run_km: float = 1.0
    bike_km: float = 5.0


AUTO_LAP_RUN_KM = (0.2, 10.0)
AUTO_LAP_BIKE_KM = (1.0, 50.0)


def _num(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise UserError(f"{what}: Zahl erwartet, gefunden {value!r}")
    return float(value)


@dataclass
class UserProfile:
    id: str
    name: str
    ref_paces_s_per_km: dict[str, float] = field(default_factory=dict)
    max_speed_kmh: float | None = None
    max_incline_pct: float | None = None
    hr_max: int | None = None
    garmin: GarminSettings = field(default_factory=GarminSettings)
    strava: StravaSettings = field(default_factory=StravaSettings)
    hr_sensor: HrSensorSettings = field(default_factory=HrSensorSettings)
    virtual_course: VirtualCourseSettings = field(default_factory=VirtualCourseSettings)
    auto_lap: AutoLapSettings = field(default_factory=AutoLapSettings)
    avatar: str = DEFAULT_AVATAR
    photos: PhotoSettings = field(default_factory=PhotoSettings)
    bots: str = "off"                # Mitläufer (Bots) in der 3D-Ansicht: off/few/medium/many (reine Anzeige)
    auto_3d_on_start: bool = False   # Beim Trainingsstart automatisch zur 3D-Ansicht wechseln (reine Anzeige, Standard aus)
    ftp_w: float | None = None
    weight_kg: float | None = None

    def validate(self) -> None:
        if not isinstance(self.id, str) or not SLUG_RE.match(self.id):
            raise UserError("Nutzer-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        if not isinstance(self.name, str) or not self.name.strip():
            raise UserError("Name darf nicht leer sein")
        if not isinstance(self.avatar, str) or self.avatar not in AVATAR_IDS:
            raise UserError(f"avatar: unbekannte Läuferfigur (erlaubt: {', '.join(AVATAR_IDS)})")
        if "10k" not in self.ref_paces_s_per_km:
            raise UserError("Die 10-km-Pace ist Pflicht")
        for key, pace in self.ref_paces_s_per_km.items():
            if key not in REFERENCE_KEYS:
                raise UserError(f"Unbekannte Referenz „{key}“ (erlaubt: {', '.join(REFERENCE_KEYS)})")
            p = _num(pace, f"Pace {REFERENCE_NAMES[key]}")
            if not PACE_MIN_S <= p <= PACE_MAX_S:
                raise UserError(f"Pace {REFERENCE_NAMES[key]} ({format_pace(p)}) muss zwischen 2:00 und "
                                f"15:00 min/km liegen")
        if self.max_speed_kmh is not None and not 1 <= _num(self.max_speed_kmh, "Höchsttempo") <= 25:
            raise UserError("Höchsttempo muss zwischen 1 und 25 km/h liegen")
        if self.max_incline_pct is not None and not 0 <= _num(self.max_incline_pct, "Höchststeigung") <= 15:
            raise UserError("Höchststeigung muss zwischen 0 und 15 % liegen")
        for key, low, high in (("ftp_w", 1, 2000), ("weight_kg", 20, 300)):
            value = getattr(self, key)
            if value is not None and not low <= _num(value, key) <= high:
                raise UserError(f"{key} muss zwischen {low} und {high} liegen")
        if not isinstance(self.auto_3d_on_start, bool):
            raise UserError("auto_3d_on_start muss true/false sein")
        if not isinstance(self.bots, str) or self.bots not in BOT_LEVELS:
            raise UserError(f"bots: unbekannte Stufe (erlaubt: {', '.join(BOT_LEVELS)})")
        photos = self.photos
        if not isinstance(photos.enabled, bool) or not isinstance(photos.upload_garmin, bool):
            raise UserError("photos.enabled und photos.upload_garmin müssen true/false sein")
        if isinstance(photos.max_count, bool) or not isinstance(photos.max_count, int) or not 3 <= photos.max_count <= 30:
            raise UserError("photos.max_count muss eine ganze Zahl zwischen 3 und 30 sein")
        g = self.garmin
        if not isinstance(g.upload_enabled, bool):
            raise UserError("garmin.upload_enabled muss true/false sein")
        if not isinstance(g.upload_images, bool):
            raise UserError("garmin.upload_images muss true/false sein")
        if not isinstance(g.device, str) or len(g.device) > 64 or any(ord(c) < 32 for c in g.device):
            raise UserError("garmin.device: Text mit höchstens 64 Zeichen erwartet")
        if g.serial_number is not None and (isinstance(g.serial_number, bool) or not isinstance(g.serial_number, int)
                                            or not SERIAL_MIN <= g.serial_number <= SERIAL_MAX):
            raise UserError(f"garmin.serial_number: ganze Zahl zwischen {SERIAL_MIN} und {SERIAL_MAX} oder leer")
        if not isinstance(self.strava.post_enabled, bool):
            raise UserError("strava.post_enabled muss true/false sein")
        v = self.virtual_course
        if not isinstance(v.enabled, bool):
            raise UserError("virtual_course.enabled muss true/false sein")
        if not isinstance(v.course, str) or v.course not in course_ids():
            raise UserError(f"virtual_course.course: unbekannter Kurs {v.course!r} (vorhanden: {', '.join(course_ids())})")
        if not 0 <= _num(v.start_offset_m, "virtual_course.start_offset_m") <= MAX_OFFSET_M:
            raise UserError(f"virtual_course.start_offset_m muss zwischen 0 und {MAX_OFFSET_M:g} m liegen")
        al = self.auto_lap
        if not isinstance(al.enabled, bool):
            raise UserError("auto_lap.enabled muss true/false sein")
        for key, (low, high) in (("run_km", AUTO_LAP_RUN_KM), ("bike_km", AUTO_LAP_BIKE_KM)):
            if not low <= _num(getattr(al, key), f"auto_lap.{key}") <= high:
                raise UserError(f"auto_lap.{key} (Auto-Lap-Abstand) muss zwischen {low:g} und {high:g} km liegen")
        if self.hr_max is not None:
            if isinstance(self.hr_max, bool) or not isinstance(self.hr_max, int) or not 100 <= self.hr_max <= 230:
                raise UserError("Maximalpuls muss eine ganze Zahl zwischen 100 und 230 sein")

    def reference_speed_kmh(self, key: str = "10k") -> float:
        if key not in self.ref_paces_s_per_km:
            raise UserError(f"Keine Pace für {REFERENCE_NAMES.get(key, key)} hinterlegt")
        return pace_to_speed_kmh(self.ref_paces_s_per_km[key])

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name,
            "ref_paces_s_per_km": {k: self.ref_paces_s_per_km[k] for k in REFERENCE_KEYS
                                   if k in self.ref_paces_s_per_km},
            "max_speed_kmh": self.max_speed_kmh, "max_incline_pct": self.max_incline_pct,
            "hr_max": self.hr_max, "avatar": self.avatar, "auto_3d_on_start": self.auto_3d_on_start,
            "bots": self.bots,
            "ftp_w": self.ftp_w, "weight_kg": self.weight_kg,
            "garmin": {"upload_enabled": self.garmin.upload_enabled, "device": self.garmin.device,
                       "serial_number": self.garmin.serial_number, "upload_images": self.garmin.upload_images},
            "strava": {"post_enabled": self.strava.post_enabled},
            "photos": {"enabled": self.photos.enabled, "max_count": self.photos.max_count,
                       "upload_garmin": self.photos.upload_garmin},
            "hr_sensor": {"address": self.hr_sensor.address, "name": self.hr_sensor.name},
            "virtual_course": {"enabled": self.virtual_course.enabled, "course": self.virtual_course.course,
                               "start_offset_m": self.virtual_course.start_offset_m},
            "auto_lap": {"enabled": self.auto_lap.enabled, "run_km": self.auto_lap.run_km,
                         "bike_km": self.auto_lap.bike_km},
        }

    @classmethod
    def from_dict(cls, d: dict) -> "UserProfile":
        if not isinstance(d, dict):
            raise UserError("Nutzerprofil muss ein Objekt sein")
        g, h, vc = d.get("garmin") or {}, d.get("hr_sensor") or {}, d.get("virtual_course") or {}
        if not isinstance(g, dict) or not isinstance(h, dict) or not isinstance(vc, dict):
            raise UserError("garmin/hr_sensor/virtual_course müssen Objekte sein")
        al = d.get("auto_lap") or {}
        if not isinstance(al, dict):
            raise UserError("auto_lap muss ein Objekt sein")
        sv = d.get("strava") or {}
        if not isinstance(sv, dict):
            raise UserError("strava muss ein Objekt sein")
        photos = d.get("photos", {})
        if not isinstance(photos, dict):
            raise UserError("photos muss ein Objekt sein")
        p = cls(id=d.get("id", ""), name=d.get("name", ""),
                ref_paces_s_per_km=dict(d.get("ref_paces_s_per_km") or {}),
                max_speed_kmh=d.get("max_speed_kmh"), max_incline_pct=d.get("max_incline_pct"),
                ftp_w=d.get("ftp_w"), weight_kg=d.get("weight_kg"),
                hr_max=d.get("hr_max"), avatar=d.get("avatar", DEFAULT_AVATAR),
                bots=d.get("bots", "off"),                              # fehlend (ältere Profile) = aus
                auto_3d_on_start=d.get("auto_3d_on_start", False),      # fehlend (ältere Profile) = aus
                garmin=GarminSettings(bool(g.get("upload_enabled", False)), str(g.get("device", "")),
                                      g.get("serial_number"), g.get("upload_images", True)),
                strava=StravaSettings(sv.get("post_enabled", False)),
                photos=PhotoSettings(photos.get("enabled", True), photos.get("max_count", 12),
                                     photos.get("upload_garmin", True)),
                hr_sensor=HrSensorSettings(str(h.get("address", "")), str(h.get("name", ""))),
                virtual_course=VirtualCourseSettings(vc.get("enabled", False), vc.get("course", DEFAULT_COURSE),
                                                     vc.get("start_offset_m", 0.0)),
                auto_lap=AutoLapSettings(al.get("enabled", False), al.get("run_km", 1.0), al.get("bike_km", 5.0)))
        p.validate()
        return p


class UserStore:
    def __init__(self, data_dir: str | Path):
        self.dir = Path(data_dir) / "users"

    def _path(self, user_id: str) -> Path:
        if not isinstance(user_id, str) or not SLUG_RE.match(user_id):
            raise UserError("Nutzer-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        return self.dir / f"{user_id}.json"

    def exists(self, user_id: str) -> bool:
        return self._path(user_id).is_file()

    def get(self, user_id: str) -> UserProfile:
        path = self._path(user_id)
        if not path.is_file():
            raise UserError(f"Nutzer „{user_id}“ nicht gefunden")
        try:
            return UserProfile.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError) as e:
            raise UserError(f"Nutzerdatei {path.name} nicht lesbar: {e}") from e

    def list(self) -> list[UserProfile]:
        if not self.dir.is_dir():
            return []
        out = []
        for p in sorted(self.dir.glob("*.json")):
            if SLUG_RE.match(p.stem):
                out.append(self.get(p.stem))
        return out

    def save(self, profile: UserProfile) -> None:
        profile.validate()
        path = self._path(profile.id)
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(profile.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def delete(self, user_id: str) -> None:
        path = self._path(user_id)
        if not path.is_file():
            raise UserError(f"Nutzer „{user_id}“ nicht gefunden")
        self.intervals_key_path(user_id).unlink(missing_ok=True)
        path.unlink()

    def intervals_key_path(self, user_id: str) -> Path:
        return self.dir.parent / "secrets" / self._path(user_id).stem / "intervals-icu.key"
