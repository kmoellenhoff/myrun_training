# SPDX-License-Identifier: EUPL-1.2
"""Konfiguration (TOML) mit Standardwerten und Plausibilitätsprüfung."""

from __future__ import annotations

import logging
import math
import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ConfigError

log = logging.getLogger("myrun_training.config")

ENV_VAR = "MYRUN_TRAINING_CONFIG"
SYSTEM_PATH = Path("/etc/myrun_training/config.toml")
USER_PATH = Path("~/.config/myrun_training/config.toml")


@dataclass
class TreadmillConfig:
    address: str = ""
    name: str = "MyRun"
    byte_delay: float = 0.04
    status_interval_s: float = 2.0
    connect_timeout_s: float = 20
    reconnect_timeout_s: float = 30
    # False (Standard, Entscheidung des Nutzers 03.12.2026): Das Band wird erst beim Druck auf „Start“ verbunden und
    # ca. `idle_disconnect_s` nach Trainingsende getrennt; auch nach einem Absturz verbindet der Dienst nicht von selbst.
    # True: altes Verhalten (beim Dienststart verbinden, sicheren Zustand herstellen, immer verbunden bleiben).
    connect_on_start: bool = False
    idle_disconnect_s: float = 30   # Sekunden nach Trainingsende bis zum Trennen (nur bei connect_on_start = false)
    # Sekunden nach dem Verbinden (Schritt „Gerät“ / Seite „Laufband“) bis zum Trennen, wenn kein Training startet
    prestart_disconnect_s: float = 300
    # Lange Pause trennt die Verbindung, sehr lange Pause beendet das Training (Entscheidung des Nutzers 06.12.2026; gilt für
    # Laufband und Rolle). 0 = aus. `pause_disconnect_s` wirkt beim Laufband nur mit connect_on_start = false.
    pause_disconnect_s: float = 600     # Sekunden Pause (Band steht) bis zum Trennen (60 bis 3600)
    pause_auto_finish_s: float = 1800   # Sekunden Pause bis zum automatischen Beenden und Speichern (300 bis 14400)
    # Verhalten nach einem Verbindungsverlust (Entscheidung des Nutzers vom 29.11.2026, docs/SICHERHEIT.md):
    # "resume_if_short" (Standard), "listen_only" oder "stop" (altes Verhalten: STOP nach Wiederverbindung).
    on_reconnect: str = "resume_if_short"
    resume_window_s: float = 10     # bis zu dieser Trennungsdauer läuft das Training bei resume_if_short weiter
    # Band läuft beim Dienststart (oder Zustand unlesbar): "observe" (Standard, nur beobachten + Popup) | "stop".
    on_service_start_running: str = "observe"
    # Status veraltet während des Trainings: "observe" (Standard, nur beobachten + Popup) | "stop" (Watchdog-STOP).
    on_status_stale: str = "observe"
    # Sekunden ohne gültigen Status bis `status_stale` (mindestens 3 × status_interval_s). Entscheidung 05.12.2026.
    status_stale_s: float = 15.0
    # Kommt der Status höchstens so viele Sekunden (Trainingszeit) nach dem Wechsel in „nur beobachten“ (Grund
    # status_stale) zurück, wird die Steuerung automatisch übernommen. 0 = aus (nur Knopf). Entscheidung 05.12.2026.
    stale_auto_resume_s: float = 15.0


ON_RECONNECT_POLICIES = ("resume_if_short", "listen_only", "stop")
OBSERVE_STOP_POLICIES = ("observe", "stop")


@dataclass
class LimitsConfig:
    max_speed_kmh: float = 20.0
    max_incline_pct: float = 12.0
    min_speed_kmh: float = 0.8
    min_incline_pct: float = 0.0


@dataclass
class TrainerConfig:
    min_grade_pct: float = -10.0
    max_grade_pct: float = 15.0
    bike_weight_kg: float = 9.0


@dataclass
class PathsConfig:
    data_dir: str = "~/.local/share/myrun_training"
    workouts_dir: str = ""      # leer -> <data_dir>/workouts


@dataclass
class WebConfig:
    host: str = "0.0.0.0"
    port: int = 8080
    # Zusätzlich erlaubte Herkunften (Origin) für schreibende Browser-Anfragen, exakt `https://host[:port]`.
    allowed_origins: list[str] = field(default_factory=list)


@dataclass
class FitConfig:
    # Das Laufband meldet keine Höhe: sie wird aus Steigung x Strecke aufsummiert, beginnend bei diesem Wert (m).
    base_altitude_m: float = 100.0
    # Garmin-Sportart: "treadmill" (Standard) | "indoor_running" | "virtual_activity" (zum Vergleichen der Anzeige).
    sub_sport: str = "treadmill"


FIT_SUB_SPORTS = ("treadmill", "indoor_running", "virtual_activity")


@dataclass
class StravaConfig:
    """Optional: Zugangsdaten der Strava-API-App (Datei liegt außerhalb des Repos). Hauptweg ist die Weboberfläche
    (`<data_dir>/secrets/.strava_app/app.json`); sie hat Vorrang vor diesen Werten."""
    client_id: str = ""
    client_secret: str = field(default="", repr=False)


@dataclass
class SimulatorConfig:
    time_scale: float = 1.0


@dataclass
class Config:
    treadmill: TreadmillConfig = field(default_factory=TreadmillConfig)
    limits: LimitsConfig = field(default_factory=LimitsConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    web: WebConfig = field(default_factory=WebConfig)
    simulator: SimulatorConfig = field(default_factory=SimulatorConfig)
    fit: FitConfig = field(default_factory=FitConfig)
    strava: StravaConfig = field(default_factory=StravaConfig)
    source: Path | None = None      # geladene Datei (None = Standardwerte)
    trainer: TrainerConfig = field(default_factory=TrainerConfig)

    @property
    def data_path(self) -> Path:
        return Path(self.paths.data_dir).expanduser()

    @property
    def workouts_path(self) -> Path:
        if self.paths.workouts_dir:
            return Path(self.paths.workouts_dir).expanduser()
        return self.data_path / "workouts"


_SECTIONS = {
    "treadmill": TreadmillConfig,
    "trainer": TrainerConfig,
    "limits": LimitsConfig,
    "paths": PathsConfig,
    "web": WebConfig,
    "simulator": SimulatorConfig,
    "fit": FitConfig,
    "strava": StravaConfig,
}

_NUMBER_TYPES = {"float": float, "int": int}


def _convert(section: str, key: str, value, default):
    """Prüft den Typ eines Werts anhand des Standardwerts und liefert ihn (ggf. int -> float)."""
    where = f"[{section}] {key}"
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ConfigError(f"{where}: erwartet true/false, gefunden {value!r}")
        return value
    if isinstance(default, list):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{where}: erwartet eine Liste von Texten, gefunden {value!r}")
        return list(value)
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ConfigError(f"{where}: erwartet Text in Anführungszeichen, gefunden {value!r}")
        return value
    if isinstance(default, int) and not isinstance(default, bool) and key == "port":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{where}: erwartet eine ganze Zahl, gefunden {value!r}")
        return value
    # Zahlen (float; int ist als float zulässig, bool nicht)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where}: erwartet eine Zahl, gefunden {value!r}")
    if not math.isfinite(value):
        raise ConfigError(f"{where}: Zahl muss endlich sein")
    return float(value)


# Entfernte Schlüssel (Phase-0-Sperre, auf Wunsch des Nutzers entfernt): älteren Dateien schaden sie nicht.
_REMOVED_KEYS = {("limits", "phase0_lock"), ("limits", "phase0_max_speed_kmh")}


def _build(section: str, cls, data: dict):
    obj = cls()
    known = {f.name for f in fields(cls)}
    removed = sorted(k for k in data if (section, k) in _REMOVED_KEYS)
    if removed:
        log.warning("Konfiguration: Phase-0-Sperre entfernt, Schlüssel %s wird ignoriert",
                    ", ".join(f"[{section}] {k}" for k in removed))
    for key, value in data.items():
        if (section, key) in _REMOVED_KEYS:
            continue
        if key not in known:
            log.warning("Konfiguration: unbekannter Schlüssel [%s] %s wird ignoriert", section, key)
            continue
        setattr(obj, key, _convert(section, key, value, getattr(obj, key)))
    return obj


def normalize_origin(origin: str) -> str | None:
    """Normalisiert eine Origin (`scheme://host[:port]`, Kleinschreibung, Standardport entfernt).

    Liefert None, wenn der Text keine gültige Origin ist (nur http/https, kein Pfad, keine Platzhalter)."""
    o = origin
    if not o or any(c in o for c in "*?#@ \t\n"):
        return None
    try:
        u = urlsplit(o)
        port = u.port
    except ValueError:
        return None
    if u.scheme.lower() not in ("http", "https") or not u.hostname or u.path or u.query or u.fragment \
            or u.username or u.password:
        return None
    scheme = u.scheme.lower()
    host = u.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if port is not None and port != (443 if scheme == "https" else 80):
        host = f"{host}:{port}"
    return f"{scheme}://{host}"


def validate(cfg: Config) -> None:
    """Plausibilitätsprüfung; wirft ConfigError mit deutscher Meldung."""
    t, lim, w, s = cfg.treadmill, cfg.limits, cfg.web, cfg.simulator

    def need(cond: bool, msg: str):
        if not cond:
            raise ConfigError(msg)

    need(0 <= t.byte_delay <= 1.0, "[treadmill] byte_delay muss zwischen 0 und 1 s liegen")
    need(0.5 <= t.status_interval_s <= 60, "[treadmill] status_interval_s muss zwischen 0,5 und 60 s liegen")
    need(t.connect_timeout_s > 0, "[treadmill] connect_timeout_s muss > 0 sein")
    need(t.reconnect_timeout_s >= 0, "[treadmill] reconnect_timeout_s darf nicht negativ sein")
    need(t.on_reconnect in ON_RECONNECT_POLICIES,
         f"[treadmill] on_reconnect muss \"resume_if_short\", \"listen_only\" oder \"stop\" sein (gefunden {t.on_reconnect!r})")
    need(t.on_service_start_running in OBSERVE_STOP_POLICIES,
         f"[treadmill] on_service_start_running muss \"observe\" oder \"stop\" sein (gefunden {t.on_service_start_running!r})")
    need(t.on_status_stale in OBSERVE_STOP_POLICIES,
         f"[treadmill] on_status_stale muss \"observe\" oder \"stop\" sein (gefunden {t.on_status_stale!r})")
    need(6 <= t.status_stale_s <= 60, "[treadmill] status_stale_s muss zwischen 6 und 60 s liegen")
    need(0 <= t.stale_auto_resume_s <= 60, "[treadmill] stale_auto_resume_s muss zwischen 0 und 60 s liegen (0 = aus)")
    need(5 <= t.idle_disconnect_s <= 600, "[treadmill] idle_disconnect_s muss zwischen 5 und 600 s liegen")
    need(30 <= t.prestart_disconnect_s <= 1800, "[treadmill] prestart_disconnect_s muss zwischen 30 und 1800 s liegen")
    need(t.pause_disconnect_s == 0 or 60 <= t.pause_disconnect_s <= 3600,
         "[treadmill] pause_disconnect_s muss 0 (aus) oder zwischen 60 und 3600 s liegen")
    need(t.pause_auto_finish_s == 0 or 300 <= t.pause_auto_finish_s <= 14400,
         "[treadmill] pause_auto_finish_s muss 0 (aus) oder zwischen 300 und 14400 s liegen")
    need(not (t.pause_disconnect_s > 0 and t.pause_auto_finish_s > 0 and t.pause_auto_finish_s <= t.pause_disconnect_s),
         "[treadmill] pause_auto_finish_s muss größer als pause_disconnect_s sein")
    need(1 <= t.resume_window_s <= 30, "[treadmill] resume_window_s muss zwischen 1 und 30 s liegen")
    need(0 < lim.max_speed_kmh <= 25, "[limits] max_speed_kmh muss > 0 und höchstens 25 sein")
    need(0 <= lim.max_incline_pct <= 15, "[limits] max_incline_pct muss zwischen 0 und 15 liegen")
    need(0 < lim.min_speed_kmh < lim.max_speed_kmh,
         "[limits] min_speed_kmh muss > 0 und kleiner als max_speed_kmh sein")
    need(0 <= lim.min_incline_pct <= lim.max_incline_pct,
         "[limits] min_incline_pct muss zwischen 0 und max_incline_pct liegen")
    trainer = cfg.trainer
    need(-30 <= trainer.min_grade_pct <= 0, "[trainer] min_grade_pct muss zwischen -30 und 0 liegen")
    need(0 <= trainer.max_grade_pct <= 30, "[trainer] max_grade_pct muss zwischen 0 und 30 liegen")
    need(1 <= trainer.bike_weight_kg <= 100, "[trainer] bike_weight_kg muss zwischen 1 und 100 liegen")
    need(0 < w.port < 65536, "[web] port muss zwischen 1 und 65535 liegen")
    need(len(w.allowed_origins) <= 10, "[web] allowed_origins darf höchstens 10 Einträge enthalten")
    for o in w.allowed_origins:
        need(normalize_origin(o) is not None,
             f"[web] allowed_origins: ungültiger Eintrag {o!r} (erwartet z. B. \"https://host.example\": "
             "nur http/https, kein Pfad, keine Platzhalter)")
    need(0 <= cfg.fit.base_altitude_m <= 5000, "[fit] base_altitude_m muss zwischen 0 und 5000 m liegen")
    need(cfg.fit.sub_sport in FIT_SUB_SPORTS,
         f"[fit] sub_sport muss \"treadmill\", \"indoor_running\" oder \"virtual_activity\" sein (gefunden {cfg.fit.sub_sport!r})")
    need(0 < s.time_scale <= 1000, "[simulator] time_scale muss > 0 und höchstens 1000 sein")


def _candidates(path: str | Path | None) -> list[Path]:
    if path is not None:
        return [Path(path).expanduser()]
    out = []
    env = os.environ.get(ENV_VAR)
    if env:
        out.append(Path(env).expanduser())
    out += [SYSTEM_PATH, USER_PATH.expanduser()]
    return out


def load_config(path: str | Path | None = None) -> Config:
    """Lädt die Konfiguration. Reihenfolge: path, $MYRUN_TRAINING_CONFIG, /etc/..., ~/.config/...

    Ein ausdrücklich angegebener Pfad (Argument oder Umgebungsvariable), der nicht existiert,
    ist ein Fehler. Wird nichts gefunden, gelten die Standardwerte."""
    explicit = path is not None
    chosen: Path | None = None
    for i, cand in enumerate(_candidates(path)):
        is_explicit = explicit or (i == 0 and os.environ.get(ENV_VAR))
        if cand.is_file():
            chosen = cand
            break
        if is_explicit:
            raise ConfigError(f"Konfigurationsdatei nicht gefunden: {cand}")
    cfg = Config()
    if chosen is None:
        validate(cfg)
        return cfg
    try:
        with open(chosen, "rb") as fh:
            raw = tomllib.load(fh)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"Konfigurationsdatei {chosen} ist kein gültiges TOML: {e}") from e
    except OSError as e:
        # Bewusst kein Rückfall auf Standardwerte: die Datei könnte strengere Grenzen enthalten.
        raise ConfigError(f"Konfigurationsdatei {chosen} nicht lesbar: {e}. Auf dem Pi gehört sie root:myrun "
                          "(640) – Befehl mit sudo ausführen oder eine eigene Datei mit --config angeben.") from e
    for name, data in raw.items():
        if name not in _SECTIONS:
            log.warning("Konfiguration: unbekannter Abschnitt [%s] wird ignoriert", name)
            continue
        if not isinstance(data, dict):
            raise ConfigError(f"[{name}] muss ein Abschnitt (Tabelle) sein")
        setattr(cfg, name, _build(name, _SECTIONS[name], data))
    cfg.source = chosen
    validate(cfg)
    return cfg


def resolve_paths(cfg: Config) -> dict[str, Path]:
    """Liefert die aufgelösten Verzeichnisse (data, workouts, users)."""
    return {"data": cfg.data_path, "workouts": cfg.workouts_path, "users": cfg.data_path / "users"}
