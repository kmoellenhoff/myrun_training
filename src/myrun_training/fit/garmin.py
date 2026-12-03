# SPDX-License-Identifier: EUPL-1.2
"""Fit File Faker (FIT auf ein Garmin-Gerät umschreiben), Garmin-Anmeldung und Upload.

Alles Garmin-Bezogene steckt hier; `fit_file_faker` und `garminconnect` werden erst bei Bedarf importiert
(beide verlangen Python >= 3.12, der übrige Code bleibt 3.11-kompatibel). Fehlt ein Paket, kommt eine klare
Meldung (`GarminUnavailable`).

ZUGANGSDATEN (verbindlich, siehe CLAUDE.md und docs/GARMIN.md):
  * Das Passwort wird nie gespeichert und nie geloggt. Es lebt nur im Speicher während der Anmeldung
    (inklusive MFA-Zwischenschritt, höchstens 10 Minuten, danach verworfen).
  * Gespeichert wird nur das Token von `garminconnect` (`garmin_tokens.json`) unter
    <data_dir>/secrets/<user_id>/garmin/ - Verzeichnisse 700, Dateien 600, Symlinks werden abgelehnt.
    Die E-Mail-Adresse wird nicht gespeichert.
  * Ein Log-Filter (`install_log_redaction`) ersetzt Passwort, E-Mail und Token-ähnliche Felder in jeder
    Logzeile, auch in Ausnahmetexten.
Der Upload läuft in einem eigenen Thread; Laufband und Engine bekommen davon nichts mit (die Inschrift
„inoffizielle Schnittstelle“ gilt: Garmin kann sie jederzeit ändern)."""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import secrets
import stat
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from ..errors import MyRunError
from ..history import FIT_NAME, GARMIN_FIT_NAME, IMAGE_NAMES, HistoryError, HistoryStore
from ..users import SLUG_RE, UserError, UserProfile, UserStore
from .export import SERIAL_MAX, SERIAL_MIN, derive_serial

log = logging.getLogger("myrun_training.garmin")

TOKEN_FILE = "garmin_tokens.json"           # festgelegt von garminconnect (client.tokens.token_file_path)
META_FILE = "garmin_meta.json"              # nur Zeitpunkt der Anmeldung und „neu anmelden“-Marke, keine Geheimnisse
MFA_TTL_S = 600.0                           # so lange darf der MFA-Zwischenschritt (mit Passwort im Speicher) warten
MFA_MAX_ATTEMPTS = 3
MAX_CREDENTIAL_LEN = 256
DEFAULT_DEVICE_ID = 4315                    # Forerunner 965 (steht in der Geräteliste von Fit File Faker)
AUTO_MIN_ELAPSED_S, AUTO_MIN_DISTANCE_M = 30.0, 20.0     # darunter wird nicht automatisch hochgeladen
FFF_CATEGORY_ORDER = {"multisport_watch": 0, "bike_computer": 1, "trainer": 2}
UPLOAD_STATES = ("pending", "ok", "duplicate", "failed", "skipped")
GARMIN_IMAGE_BUDGET = 10                    # eigener konservativer Deckel, kein Garmin-Limit
LOOKUP_ATTEMPTS = 5                         # Nachschlagen der Aktivität: Garmin verarbeitet Uploads asynchron (HTTP 202)
LOOKUP_INTERVAL_S = 4.0                     # Pause zwischen zwei Versuchen (im Test auf 0 gesetzt)
LOOKUP_LIMIT = 20                           # so viele jüngste Aktivitäten des Kontos werden je Versuch gelesen
LOOKUP_START_TOL_S = 120.0                  # Startzeit (GMT): FIT-Start liegt wenige Sekunden nach „start“ im Verlauf
LOOKUP_DURATION_TOL = (60.0, 0.10)          # Dauer: max(60 s, 10 %) - Garmin zählt Pausen evtl. anders als wir
LOOKUP_DISTANCE_TOL = (100.0, 0.05)         # Distanz: max(100 m, 5 %) - Rundung/Glättung auf Garmin-Seite
LOOKUP_AMBIGUOUS_GAP = 0.02                 # Abstand der besten zwei Bewertungen, darunter gilt es als nicht eindeutig
NO_ACTIVITY_MESSAGE = ("Garmin hat die Aktivität noch nicht bereitgestellt - später „Bilder erneut anhängen“ "
                       "(Bilder liegen lokal in der Historie)")
IMAGE_KINDS = ("overview", "charts")         # Reihenfolge beim Anhängen: erst die Übersicht, dann die Diagramme


# --------------------------------------------------------------------------- Fehler
class GarminError(MyRunError):
    """Fehler der Garmin-Anbindung; `http_status` steuert die Antwort der Web-API."""
    http_status = 400


class GarminUnavailable(GarminError):
    """Ein benötigtes Paket (Fit File Faker, garminconnect) fehlt oder läuft nicht auf dieser Python-Version."""
    http_status = 503


class GarminNotLinked(GarminError):
    """Kein Token vorhanden: erst anmelden."""
    http_status = 409


class GarminReloginNeeded(GarminError):
    """Das gespeicherte Token wurde abgelehnt: neu anmelden."""
    http_status = 409


class GarminBusy(GarminError):
    http_status = 409


class GarminRemoteError(GarminError):
    """Garmin nicht erreichbar, Rate-Limit oder unerwartete Antwort (inoffizielle Schnittstelle)."""
    http_status = 502


# --------------------------------------------------------------------------- Log-Schutz
_TOKENISH = re.compile(
    r"(?i)(pass(?:word|wd)?|pwd|secret|token|authorization|bearer|cookie|csrf|mfa[_-]?code|di_[a-z_]*)"
    r"(\"?\s*[:=]\s*\"?)([^\s\"',;}&]{3,})")
_SCHEME = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}(?:\.[A-Za-z0-9_-]*)?")
_STRAVA_CALLBACK = re.compile(r"(/strava/callback\?)[^\s\"']+")      # OAuth-Code und state im Access-Log
_secret_lock = threading.Lock()
_secret_values: dict[str, int] = {}          # Wert -> Zähler (Passwort/E-Mail laufender Anmeldungen)


def register_secret(*values: str | None) -> None:
    with _secret_lock:
        for v in values:
            if isinstance(v, str) and v:
                _secret_values[v] = _secret_values.get(v, 0) + 1


def unregister_secret(*values: str | None) -> None:
    with _secret_lock:
        for v in values:
            if isinstance(v, str) and v in _secret_values:
                _secret_values[v] -= 1
                if _secret_values[v] <= 0:
                    del _secret_values[v]


def redact(text: str) -> str:
    """Ersetzt registrierte Geheimnisse, JWT-artige Tokens und `passwort=…`-artige Felder durch ***."""
    if not isinstance(text, str) or not text:
        return text
    with _secret_lock:
        values = sorted(_secret_values, key=len, reverse=True)
    for v in values:
        text = text.replace(v, "***")
    text = _STRAVA_CALLBACK.sub(lambda m: m.group(1) + "***", text)
    text = _JWT.sub("***", text)
    text = _SCHEME.sub(lambda m: m.group(1) + " ***", text)
    return _TOKENISH.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)


_redaction_installed = False


def install_log_redaction() -> None:
    """Setzt eine Log-Record-Fabrik, die Nachricht und Ausnahmetext jedes Records bereinigt (idempotent)."""
    global _redaction_installed
    if _redaction_installed:
        return
    _redaction_installed = True
    old = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        rec = old(*args, **kwargs)
        try:
            text = rec.getMessage()
            clean = redact(text)
            if clean != text:               # nur ändern, wenn nötig (uvicorn wertet rec.args des Access-Logs aus)
                rec.msg, rec.args = clean, ()
            if rec.exc_info and rec.exc_info[0] is not None:
                rec.exc_text = redact("".join(traceback.format_exception(*rec.exc_info)).rstrip("\n"))
        except Exception:       # noqa: BLE001 - Logging darf nie stören
            pass
        return rec

    logging.setLogRecordFactory(factory)


def _safe_msg(e: BaseException, limit: int = 200) -> str:
    """Ausnahmetext ohne Geheimnisse und gekürzt - nur für Meldungen an den Nutzer."""
    text = redact(str(e)).replace("\n", " ").strip()
    return text[:limit] + ("…" if len(text) > limit else "")


# --------------------------------------------------------------------------- Pakete laden
def _py_note() -> str:
    return f"Python {sys.version_info.major}.{sys.version_info.minor}"


def packages_status() -> dict:
    """Welche optionalen Pakete sind installierbar/vorhanden (ohne sie zu importieren)."""
    return {"fit_file_faker": importlib.util.find_spec("fit_file_faker") is not None,
            "garminconnect": importlib.util.find_spec("garminconnect") is not None,
            "python": f"{sys.version_info.major}.{sys.version_info.minor}",
            "python_ok": sys.version_info >= (3, 12)}


def _gc():
    """Das Paket `garminconnect` (Tests ersetzen diese Funktion durch eine Attrappe)."""
    try:
        import garminconnect
    except Exception as e:      # noqa: BLE001 - ImportError, aber auch SyntaxError auf zu altem Python
        raise GarminUnavailable(
            f"Das Paket „garminconnect“ ist nicht nutzbar ({_py_note()}; verlangt wird Python ≥ 3.12). "
            "Installation: pip install 'myrun_training[garmin]'") from e
    return garminconnect


_fff_lock = threading.Lock()
_fff_cache: SimpleNamespace | None = None


def _fff(data_dir: str | Path) -> SimpleNamespace:
    """`fit_file_faker.config` und `.fit_editor`. Beim Import legt Fit File Faker ein Konfigurationsverzeichnis
    an; deshalb zeigen XDG_CONFIG_HOME/XDG_DATA_HOME/XDG_CACHE_HOME dabei auf <data_dir>/fff/ (danach wieder
    zurückgesetzt). Die Anwendung nutzt dessen `config_manager` nie; es werden keine Zugangsdaten gespeichert."""
    global _fff_cache
    with _fff_lock:
        if _fff_cache is not None:
            return _fff_cache
        base = Path(data_dir) / "fff"
        names = {"XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "data", "XDG_CACHE_HOME": "cache"}
        saved = {k: os.environ.get(k) for k in names}
        try:
            for k, sub in names.items():
                d = base / sub
                d.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.environ[k] = str(d)
            try:
                import fit_file_faker.config as cfg
                import fit_file_faker.fit_editor as fed
            except Exception as e:      # noqa: BLE001
                raise GarminUnavailable(
                    f"Das Paket „fit-file-faker“ ist nicht nutzbar ({_py_note()}; verlangt wird Python ≥ 3.12). "
                    "Installation: pip install 'myrun_training[garmin]'") from e
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        _fff_cache = SimpleNamespace(config=cfg, editor=fed)
        return _fff_cache


def list_devices(data_dir: str | Path, show_all: bool = False) -> list[dict]:
    """Wählbare Geräte aus Fit File Faker (Registry mit Uhren und Radcomputern; Uhren zuerst).
    `id` ist die Produktnummer als Text; sie wird im Nutzerprofil gespeichert."""
    cfg = _fff(data_dir).config
    meta = {d.product_id: d for d in cfg.SUPPLEMENTAL_GARMIN_DEVICES}
    out: list[dict] = []
    for name, pid, desc in cfg.get_supported_garmin_devices(show_all=True):
        m = meta.get(pid)
        if m is None and not show_all:
            continue
        out.append({"id": str(pid), "name": name, "product_id": pid, "description": desc,
                    "category": m.category if m else "other", "year": m.year_released if m else None})
    out.sort(key=lambda d: (FFF_CATEGORY_ORDER.get(d["category"], 9), -(d["year"] or 0), d["name"]))
    return out


def resolve_device(data_dir: str | Path, setting: str) -> dict:
    """Gerät aus der Einstellung (Produktnummer als Text oder FIT-Name wie „FORERUNNER_265“; leer = Standard)."""
    fff = _fff(data_dir)
    cfg = fff.config
    meta = {d.product_id: d for d in cfg.SUPPLEMENTAL_GARMIN_DEVICES}
    from fit_file_faker.vendor.fit_tool.profile.profile_type import GarminProduct
    text = (setting or "").strip()
    if not text:
        pid = DEFAULT_DEVICE_ID
    elif text.isdigit():
        pid = int(text)
    else:
        try:
            pid = GarminProduct[text.upper()].value
        except KeyError:
            raise GarminError(f"Unbekanntes Garmin-Gerät „{text}“ (Liste: GET /api/garmin/devices)") from None
    m = meta.get(pid)
    if m is not None:
        name = m.name
    else:
        try:
            name = GarminProduct(pid).name.replace("_", " ").title()
        except ValueError:
            raise GarminError(f"Unbekannte Garmin-Produktnummer {pid}") from None
    return {"id": str(pid), "name": name, "product_id": pid,
            "software_version": m.software_version if m else None}


# --------------------------------------------------------------------------- Dateisystem (Geheimnisse)
def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_link(p: Path) -> bool:
    try:
        return stat.S_ISLNK(os.lstat(p).st_mode)
    except FileNotFoundError:
        return False


class _Pending:
    def __init__(self, user_id: str, client, state):
        self.user_id, self.client, self.state = user_id, client, state
        self.created = time.monotonic()
        self.attempts = 0
        self.secrets: tuple[str, ...] = ()      # Passwort/E-Mail: für den Log-Schutz registriert bis zum Verwerfen


class GarminService:
    """Anmeldung, Token-Verwaltung, FIT-Umschreiben und Upload (alles blockierend; aus der Web-API über
    `asyncio.to_thread` aufgerufen). Mehrere Nutzer sind getrennt (Token je Nutzer)."""

    def __init__(self, data_dir: str | Path, history: HistoryStore, users: UserStore, software_version: str = ""):
        install_log_redaction()
        self.data_dir = Path(data_dir)
        self.history = history
        self.users = users
        self.software_version = software_version
        self._lock = threading.RLock()
        self._pending: dict[str, _Pending] = {}         # mfa_id -> Zwischenstand der Anmeldung
        self._jobs: dict[tuple[str, str], threading.Thread] = {}
        self._info: dict[tuple[str, str], dict] = {}    # letzter Upload-Status je Lauf (Arbeitsspeicher)
        self._upload_lock = threading.Lock()            # ein Upload zur Zeit (schont die inoffizielle Schnittstelle)
        self._user_locks: dict[str, threading.Lock] = {}
        # Haken nach erfolgreichem Hintergrund-Upload (user_id, run_id): Strava-Nachbearbeitung (startet nur einen Thread)
        self.on_uploaded = None

    # ------------------------------------------------------------------ Pfade und Rechte
    @property
    def secrets_root(self) -> Path:
        return self.data_dir / "secrets"

    def _uid(self, user_id: str) -> str:
        if not isinstance(user_id, str) or not SLUG_RE.match(user_id):
            raise UserError("Nutzer-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        return user_id

    def token_dir(self, user_id: str) -> Path:
        return self.secrets_root / self._uid(user_id) / "garmin"

    def token_file(self, user_id: str) -> Path:
        return self.token_dir(user_id) / TOKEN_FILE

    def _user_lock(self, user_id: str) -> threading.Lock:
        with self._lock:
            return self._user_locks.setdefault(user_id, threading.Lock())

    def _ensure_dir(self, user_id: str) -> Path:
        """Legt secrets/<nutzer>/garmin/ mit 700 an. Symlinks (auch als Elternverzeichnis unterhalb von
        <data_dir>) werden abgelehnt."""
        d = self.token_dir(user_id)
        for p in (self.secrets_root, self.secrets_root / user_id, d):
            if _is_link(p):
                raise GarminError(f"Sicherheitsprüfung: {p.name} ist ein Symlink - abgelehnt")
            if not p.exists():
                p.mkdir(mode=0o700)
            if not p.is_dir():
                raise GarminError(f"Sicherheitsprüfung: {p.name} ist kein Verzeichnis")
            os.chmod(p, 0o700)
            if stat.S_IMODE(os.stat(p).st_mode) != 0o700:
                raise GarminError(f"Rechte von {p.name} lassen sich nicht auf 700 setzen")
        return d

    def _secure_files(self, user_id: str) -> None:
        """Verzeichnisse 700, Dateien 600 (nach jedem Schreiben aufrufen); Symlinks und Fremdtypen ablehnen."""
        d = self._ensure_dir(user_id)
        for name in os.listdir(d):
            p = d / name
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                raise GarminError(f"Sicherheitsprüfung: {name} ist keine normale Datei - abgelehnt")
            os.chmod(p, 0o600)
            if stat.S_IMODE(os.stat(p).st_mode) != 0o600:
                raise GarminError(f"Rechte von {name} lassen sich nicht auf 600 setzen")

    def _read_meta(self, user_id: str) -> dict:
        p = self.token_dir(user_id) / META_FILE
        try:
            if _is_link(p):
                return {}
            d = json.loads(p.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_meta(self, user_id: str, **fields) -> None:
        d = self._ensure_dir(user_id)
        meta = self._read_meta(user_id)
        meta.update(fields)
        tmp = d / (META_FILE + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(meta, ensure_ascii=False))
        os.replace(tmp, d / META_FILE)
        self._secure_files(user_id)

    def linked(self, user_id: str) -> bool:
        p = self.token_file(user_id)
        return p.is_file() and not _is_link(p)

    # ------------------------------------------------------------------ Status
    def status(self, user_id: str) -> dict:
        """Nur „hinterlegt“/„nicht hinterlegt“ und Zeitpunkte - nie Token-Inhalte."""
        profile = self.users.get(user_id)
        pk = packages_status()
        linked = self.linked(user_id)
        meta = self._read_meta(user_id) if linked else {}
        g = profile.garmin
        device = None
        if pk["fit_file_faker"] and pk["python_ok"]:
            try:
                device = resolve_device(self.data_dir, g.device)
            except GarminError:
                device = None
        return {"linked": linked, "needs_relogin": bool(linked and meta.get("needs_relogin")),
                "login_at": meta.get("login_at") if linked else None,
                "upload_enabled": g.upload_enabled, "upload_images": g.upload_images, "device": g.device,
                "device_name": device["name"] if device else None,
                "serial_number": g.serial_number, "effective_serial": g.serial_number or derive_serial(user_id),
                "mfa_pending": any(p.user_id == user_id for p in self._pending.values()),
                "packages": pk}

    # ------------------------------------------------------------------ Anmeldung
    def _purge_pending(self) -> None:
        now = time.monotonic()
        with self._lock:
            for mid in [m for m, p in self._pending.items() if now - p.created > MFA_TTL_S]:
                self._drop_pending(mid)

    def _drop_pending(self, mfa_id: str) -> None:
        p = self._pending.pop(mfa_id, None)
        if p is None:
            return
        for attr in ("password", "username"):
            try:
                setattr(p.client, attr, None)
            except Exception:       # noqa: BLE001
                pass
        unregister_secret(*p.secrets)
        p.secrets = ()
        p.state = None

    def _classify(self, gc, e: Exception, what: str) -> GarminError:
        """Bibliotheksfehler in eine deutsche, bereinigte Meldung übersetzen (Texte der Bibliothek nur gekürzt/bereinigt)."""
        if isinstance(e, GarminError):
            return e
        if isinstance(e, getattr(gc, "GarminConnectTooManyRequestsError", ())):
            err = GarminRemoteError(f"{what}: Garmin begrenzt die Anfragen - einige Minuten warten und erneut versuchen")
            err.http_status = 429
            return err
        if isinstance(e, getattr(gc, "GarminConnectAuthenticationError", ())):
            return GarminError(f"{what}: von Garmin abgelehnt (E-Mail/Passwort bzw. MFA-Code falsch, "
                               "Konto gesperrt oder Garmin hat den Ablauf geändert)")
        log.warning("%s fehlgeschlagen: %s: %s", what, type(e).__name__, _safe_msg(e))
        return GarminRemoteError(f"{what}: Garmin nicht erreichbar oder unerwartete Antwort "
                                 f"({type(e).__name__}) - später erneut versuchen")

    def login(self, user_id: str, email: str, password: str) -> dict:
        """Erster Schritt der Anmeldung. Liefert {"state": "ok"} oder {"state": "needs_mfa", "mfa_id": ...}."""
        self.users.get(user_id)
        if not isinstance(email, str) or not isinstance(password, str):
            raise GarminError("E-Mail und Passwort erforderlich")
        email = email.strip()
        if not email or not password or len(email) > MAX_CREDENTIAL_LEN or len(password) > MAX_CREDENTIAL_LEN:
            raise GarminError("E-Mail und Passwort erforderlich (höchstens 256 Zeichen)")
        if any(ord(c) < 32 for c in email + password):
            raise GarminError("Ungültige Zeichen in E-Mail oder Passwort")
        if os.environ.get("GARMINTOKENS"):
            raise GarminError("Die Umgebungsvariable GARMINTOKENS ist gesetzt - garminconnect würde sie statt "
                              "der Anmeldedaten verwenden. Bitte entfernen.")
        gc = _gc()
        self._purge_pending()
        register_secret(password, email)
        keep = False
        client = None
        try:
            try:
                client = gc.Garmin(email=email, password=password, return_on_mfa=True)
                status, state = client.login()
            except Exception as e:      # noqa: BLE001
                raise self._classify(gc, e, "Anmeldung") from None
            if status == "needs_mfa":
                mfa_id = secrets.token_urlsafe(16)
                with self._lock:
                    for mid in [m for m, p in self._pending.items() if p.user_id == user_id]:
                        self._drop_pending(mid)         # nur ein offener Vorgang je Nutzer
                    pend = _Pending(user_id, client, state)
                    pend.secrets = (password, email)    # bleiben bis zum Verwerfen für den Log-Schutz registriert
                    self._pending[mfa_id] = pend
                keep = True
                return {"state": "needs_mfa", "mfa_id": mfa_id}
            self._finish_login(user_id, client)
            return {"state": "ok"}
        finally:
            if not keep:
                if client is not None:
                    for attr in ("password", "username"):
                        try:
                            setattr(client, attr, None)
                        except Exception:       # noqa: BLE001
                            pass
                unregister_secret(password, email)

    def submit_mfa(self, user_id: str, mfa_id: str, code: str) -> dict:
        """Zweiter Schritt: MFA-Code. Ein falscher Code lässt den Vorgang offen (höchstens 3 Versuche)."""
        if not isinstance(code, str) or not re.fullmatch(r"\s*[0-9A-Za-z]{4,12}\s*", code or ""):
            raise GarminError("MFA-Code: 4 bis 12 Zeichen erwartet")
        self._purge_pending()
        with self._lock:
            pend = self._pending.get(mfa_id) if isinstance(mfa_id, str) else None
            if pend is None or pend.user_id != user_id:
                raise GarminError("Kein offener Anmeldevorgang (abgelaufen?) - bitte neu anmelden")
            pend.attempts += 1
        gc = _gc()
        try:
            try:
                pend.client.resume_login(pend.state, code.strip())
            except Exception as e:      # noqa: BLE001
                err = self._classify(gc, e, "MFA-Bestätigung")
                with self._lock:
                    if pend.attempts >= MFA_MAX_ATTEMPTS:
                        self._drop_pending(mfa_id)
                raise err from None
            self._finish_login(user_id, pend.client)
        except GarminError:
            raise
        with self._lock:
            self._drop_pending(mfa_id)
        return {"state": "ok"}

    def _finish_login(self, user_id: str, client) -> None:
        """Token (nur das) in secrets/ ablegen, Rechte prüfen, Passwort aus dem Client entfernen."""
        try:
            d = self._ensure_dir(user_id)
            with self._user_lock(user_id):
                client.client.dump(str(d))
                self._secure_files(user_id)
                self._write_meta(user_id, login_at=_utc_now(), needs_relogin=False)
        except GarminError:
            raise
        except Exception as e:      # noqa: BLE001
            raise GarminError(f"Token konnte nicht sicher gespeichert werden ({type(e).__name__})") from None
        finally:
            for attr in ("password", "username"):
                try:
                    setattr(client, attr, None)
                except Exception:       # noqa: BLE001
                    pass
        log.info("Garmin: Anmeldung für Nutzer %s gespeichert (nur Token)", user_id)

    def logout(self, user_id: str) -> None:
        """Token und Marken löschen; offene Anmeldevorgänge verwerfen."""
        self.users.get(user_id)
        with self._lock:
            for mid in [m for m, p in self._pending.items() if p.user_id == user_id]:
                self._drop_pending(mid)
        d = self.token_dir(user_id)
        if d.is_dir() and not _is_link(d):
            with self._user_lock(user_id):
                for name in os.listdir(d):
                    p = d / name
                    if stat.S_ISDIR(os.lstat(p).st_mode):
                        continue
                    p.unlink()
                try:
                    d.rmdir()
                    d.parent.rmdir()
                except OSError:
                    pass
        log.info("Garmin: Token für Nutzer %s gelöscht", user_id)

    def _token_client(self, user_id: str):
        """garminconnect-Client aus dem gespeicherten Token (ohne Passwort)."""
        gc = _gc()
        if not self.linked(user_id):
            raise GarminNotLinked("Garmin nicht angemeldet - zuerst anmelden")
        self._secure_files(user_id)
        try:
            client = gc.Garmin()
            client.login(tokenstore=str(self.token_dir(user_id)))
        except Exception as e:      # noqa: BLE001
            if isinstance(e, getattr(gc, "GarminConnectAuthenticationError", ())):
                try:
                    self._write_meta(user_id, needs_relogin=True)
                except Exception:       # noqa: BLE001
                    pass
                raise GarminReloginNeeded("Die Garmin-Anmeldung ist abgelaufen oder wurde abgelehnt - "
                                          "neu anmelden nötig") from None
            raise self._classify(gc, e, "Anmeldung mit gespeichertem Token") from None
        return client

    # ------------------------------------------------------------------ FIT
    def build_garmin_fit(self, user_id: str, run_id: str) -> Path:
        """activity_garmin.fit: activity.fit mit Fit File Faker auf das gewählte Garmin-Gerät umschreiben
        (manufacturer development -> garmin, Produkt und Seriennummer aus dem Nutzerprofil)."""
        profile = self.users.get(user_id)
        d = self.history.run_dir(user_id, run_id)
        src = d / FIT_NAME
        if not src.is_file():
            self.history.export_fit(user_id, run_id, serial_number=profile.garmin.serial_number,
                                    software_version=self.software_version)
        fff = _fff(self.data_dir)
        device = resolve_device(self.data_dir, profile.garmin.device)
        serial = profile.garmin.serial_number or derive_serial(user_id)
        if not SERIAL_MIN <= serial <= SERIAL_MAX:
            raise GarminError("Seriennummer außerhalb des gültigen Bereichs")
        cfg = fff.config
        from fit_file_faker.vendor.fit_tool.profile.profile_type import Manufacturer
        prof = cfg.Profile(name=f"myrun-{user_id}", app_type=cfg.AppType.CUSTOM, garmin_username="",
                           garmin_password="", fitfiles_path=self.data_dir,
                           manufacturer=Manufacturer.GARMIN.value, device=device["product_id"],
                           serial_number=serial, software_version=device["software_version"])
        out = d / GARMIN_FIT_NAME
        tmp = d / ".activity_garmin.fit.tmp"
        try:
            res = fff.editor.FitEditor(prof).edit_fit(src, output=tmp)
        except Exception as e:      # noqa: BLE001
            tmp.unlink(missing_ok=True)
            raise GarminError(f"Fit File Faker konnte die Datei nicht umschreiben ({type(e).__name__})") from None
        if res is None or not tmp.is_file():
            tmp.unlink(missing_ok=True)
            raise GarminError("Fit File Faker konnte die Datei nicht umschreiben (ungültige FIT-Datei?)")
        os.replace(tmp, out)
        return out

    # ------------------------------------------------------------------ Upload
    def upload_info(self, user_id: str, run_id: str) -> dict | None:
        with self._lock:
            info = self._info.get((user_id, run_id))
            return dict(info) if info else None

    def _set_upload(self, user_id: str, run_id: str, state: str, message: str = "", **extra) -> dict:
        """Status des Uploads setzen (`extra`: activity_id, images). Fehlende Zusatzfelder bleiben bei einem
        erneuten Upload nicht stehen (neuer Upload, neue Aktivität)."""
        info = {"state": state, "message": message, "t": _utc_now(), **extra}
        with self._lock:
            self._info[(user_id, run_id)] = info
            while len(self._info) > 50:
                self._info.pop(next(iter(self._info)))
        try:
            self.history.update_summary(user_id, run_id, {"upload": info})
        except HistoryError as e:
            log.warning("Upload-Status nicht in summary.json vermerkt: %s", e)
        return dict(info)

    def schedule_upload(self, user_id: str, run_id: str, auto: bool = False) -> dict:
        """Startet den Upload im Hintergrund und kehrt sofort zurück ({"state": "pending"}).
        Manuell (auto=False) werden fehlende Voraussetzungen sofort gemeldet; automatisch tragen sie sich als
        Status „übersprungen“ in den Lauf ein."""
        self._uid(user_id)
        self.history.run_dir(user_id, run_id)
        if not auto:
            pk = packages_status()
            if not (pk["fit_file_faker"] and pk["garminconnect"] and pk["python_ok"]):
                raise GarminUnavailable("Fit File Faker und garminconnect fehlen (Python ≥ 3.12, "
                                        "pip install 'myrun_training[garmin]')")
            if not self.linked(user_id):
                raise GarminNotLinked("Garmin nicht angemeldet - zuerst anmelden")
        with self._lock:
            job = self._jobs.get((user_id, run_id))
            if job is not None and job.is_alive():
                raise GarminBusy("Für diesen Lauf läuft bereits ein Upload")
            info = {"state": "pending", "message": "Upload wird vorbereitet", "t": _utc_now()}
            self._info[(user_id, run_id)] = info
            th = threading.Thread(target=self._run_job, args=(user_id, run_id, auto), daemon=True,
                                  name=f"garmin-upload-{user_id}")
            self._jobs[(user_id, run_id)] = th
            th.start()
        return dict(info)

    def _is_simulated(self, user_id: str, run_id: str) -> bool:
        """VORÜBERGEHEND (Entwicklung) – wird entfernt: Lauf im Simulator aufgezeichnet (summary.json „simulated“)."""
        try:
            return bool(self.history.get(user_id, run_id).get("simulated"))
        except Exception:       # noqa: BLE001
            return False

    def on_run_saved(self, profile: UserProfile, run_id: str) -> None:
        """Haken der Engine nach dem Speichern der Historie: bei aktivem Auto-Upload im Hintergrund hochladen.
        Wirft nie und blockiert nie (nur ein Thread-Start)."""
        try:
            if profile.garmin.upload_enabled:
                if self._is_simulated(profile.id, run_id):      # VORÜBERGEHEND (Entwicklung) – wird entfernt
                    log.info("Simulator-Lauf %s: kein automatischer Upload (manuell möglich)", run_id)
                    return
                self.schedule_upload(profile.id, run_id, auto=True)
        except Exception as e:      # noqa: BLE001
            log.warning("Auto-Upload nicht gestartet: %s", _safe_msg(e))

    def wait(self, timeout: float = 120.0) -> bool:
        """Wartet auf laufende Uploads (CLI/Beenden). True, wenn keiner mehr läuft."""
        end = time.monotonic() + timeout
        while True:
            with self._lock:
                alive = [t for t in self._jobs.values() if t.is_alive()]
            if not alive:
                return True
            left = end - time.monotonic()
            if left <= 0:
                return False
            alive[0].join(min(left, 0.5))

    def _run_job(self, user_id: str, run_id: str, auto: bool) -> None:
        result = None
        try:
            with self._upload_lock:
                result = self.upload_run(user_id, run_id, auto=auto)
        except Exception as e:      # noqa: BLE001 - der Thread darf nie unbehandelt enden
            log.warning("Garmin-Upload: unerwarteter Fehler: %s: %s", type(e).__name__, _safe_msg(e))
            self._set_upload(user_id, run_id, "failed", f"Unerwarteter Fehler ({type(e).__name__})")
        hook = self.on_uploaded
        if hook is not None and isinstance(result, dict) and result.get("state") == "ok":
            try:
                hook(user_id, run_id)
            except Exception as e:      # noqa: BLE001 - Nachbearbeitung darf den Upload nie stören
                log.warning("Hook nach Upload fehlgeschlagen: %s", _safe_msg(e))

    def upload_run(self, user_id: str, run_id: str, auto: bool = False) -> dict:
        """Blockierend: FIT erzeugen/umschreiben, anmelden (Token), hochladen. Setzt den Status im Lauf."""
        try:
            profile = self.users.get(user_id)
            summary = self.history.get(user_id, run_id)
        except (UserError, HistoryError) as e:
            return self._set_upload(user_id, run_id, "failed", str(e))
        if auto and summary.get("simulated"):       # VORÜBERGEHEND (Entwicklung) – wird entfernt
            return self._set_upload(user_id, run_id, "skipped", "Simulator-Lauf: kein automatischer Upload "
                                    "(manuell möglich)")
        if auto:
            t = summary.get("totals") or {}
            if (t.get("elapsed_s") or 0) < AUTO_MIN_ELAPSED_S or (t.get("distance_m") or 0) < AUTO_MIN_DISTANCE_M:
                return self._set_upload(user_id, run_id, "skipped", "Lauf zu kurz für den automatischen Upload "
                                        "(manuell möglich)")
            if not self.linked(user_id):
                return self._set_upload(user_id, run_id, "skipped", "Garmin nicht angemeldet")
        self._set_upload(user_id, run_id, "pending", "Datei wird vorbereitet")
        try:
            path = self.build_garmin_fit(user_id, run_id)
        except GarminError as e:
            return self._set_upload(user_id, run_id, "failed", str(e))
        except Exception as e:      # noqa: BLE001
            log.warning("FIT-Vorbereitung fehlgeschlagen: %s: %s", type(e).__name__, _safe_msg(e))
            return self._set_upload(user_id, run_id, "failed", f"FIT-Datei nicht erzeugbar ({type(e).__name__})")
        self._set_upload(user_id, run_id, "pending", "Upload zu Garmin Connect läuft")
        try:
            gc = _gc()
            client = self._token_client(user_id)
        except GarminError as e:
            return self._set_upload(user_id, run_id, "failed", str(e))
        try:
            resp = client.upload_activity(str(path))
        except Exception as e:      # noqa: BLE001
            return self._upload_error(gc, user_id, run_id, e)
        finally:
            self._persist_refreshed_token(user_id, client)
        state, message = self._interpret_response(resp)
        log.info("Garmin-Upload Nutzer %s Lauf %s: %s", user_id, run_id, state)
        if state != "ok":
            return self._set_upload(user_id, run_id, state, message)
        activity_id = self.extract_activity_id(resp)
        if not profile.garmin.upload_images:
            try:
                from ..photos import activity_photo_paths
                has_photos = (getattr(getattr(profile, "photos", None), "upload_garmin", False)
                              and bool(activity_photo_paths(self.history.run_dir(user_id, run_id))))
            except Exception as e:      # noqa: BLE001 - FIT-Upload ist bereits erfolgreich
                log.warning("Fotos nicht abrufbar: %s", type(e).__name__)
                return self._set_upload(user_id, run_id, "ok", message,
                                        **({"activity_id": activity_id} if activity_id else {}),
                                        images={"state": "failed", "message": "Fotos nicht abrufbar"})
            if not has_photos:
                return self._set_upload(user_id, run_id, state, message,
                                        **({"activity_id": activity_id} if activity_id else {}))
        self._set_upload(user_id, run_id, "ok", message, **({"activity_id": activity_id} if activity_id else {}),
                         images={"state": "pending", "message": "Bilder werden angehängt" if activity_id
                                 else "Aktivität bei Garmin wird gesucht"})
        try:
            if not activity_id:         # Garmin verarbeitet asynchron: ID in der Antwort noch leer -> nachschlagen
                activity_id = self.find_activity_id(client, summary)
                if activity_id:
                    self._set_upload(user_id, run_id, "ok", message, activity_id=activity_id,
                                     images={"state": "pending", "message": "Bilder werden angehängt"})
            images = self._attach_images(client, profile, user_id, run_id, activity_id)
        except Exception as e:      # noqa: BLE001 - der Upload selbst bleibt in jedem Fall „ok“
            log.warning("Garmin-Bilder: unerwarteter Fehler: %s: %s", type(e).__name__, _safe_msg(e))
            images = {"state": "failed", "message": f"Bilder nicht angehängt ({type(e).__name__})"}
        finally:
            self._persist_refreshed_token(user_id, client)
        return self._set_upload(user_id, run_id, "ok", message, **({"activity_id": activity_id} if activity_id else {}),
                                images={**images, "t": _utc_now()})

    # ------------------------------------------------------------------ Bilder
    @staticmethod
    def extract_activity_id(resp) -> int | None:
        """Aktivitäts-ID aus der Antwort von `upload_activity`: die Bibliothek (0.3.21) liefert das JSON als dict
        `{"detailedImportResult": {"successes": [{"internalId": 123, "externalId": ..}], "failures": []}}`.
        Zusätzlich werden Objekte mit `.json()` und einige Ersatzfelder (`activityId`) akzeptiert. None, wenn keine
        brauchbare ID in der Antwort steht (z. B. Garmin verarbeitet die Datei noch: `successes` leer)."""
        body = resp
        if not isinstance(body, dict) and hasattr(resp, "json"):
            try:
                body = resp.json()
            except Exception:       # noqa: BLE001
                return None
        if not isinstance(body, dict):
            return None

        def valid(v) -> int | None:
            if isinstance(v, bool):
                return None
            if isinstance(v, (int, float)) and float(v).is_integer() and v > 0:
                return int(v)
            if isinstance(v, str) and v.isdigit() and int(v) > 0:
                return int(v)
            return None
        res = body.get("detailedImportResult")
        if isinstance(res, dict):
            succ = res.get("successes")
            if isinstance(succ, list):
                for item in succ:
                    if isinstance(item, dict):
                        got = valid(item.get("internalId"))
                        if got:
                            return got
        return valid(body.get("activityId")) or valid(body.get("internalId"))

    @staticmethod
    def _parse_gmt(text) -> float | None:
        """„2026-11-28 10:00:03“ (Garmin: startTimeGMT, ohne Zeitzone = UTC) -> Unix-Sekunden."""
        if not isinstance(text, str) or not text:
            return None
        try:
            d = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return (d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d).timestamp()

    @staticmethod
    def _num(v) -> float | None:
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None

    @classmethod
    def match_activity(cls, activities, summary: dict) -> tuple[int | None, bool]:
        """Passende Aktivität in der Liste der letzten Aktivitäten suchen -> (activity_id, mehrdeutig).
        Pflicht: Startzeit (GMT) höchstens LOOKUP_START_TOL_S vom Start des Laufs entfernt UND mindestens Dauer
        oder Distanz innerhalb der Toleranz (ist keine Größe vergleichbar, gibt es keinen Treffer). Unter mehreren
        Kandidaten gewinnt die beste Bewertung (Startabweichung + Größenabweichung); liegen die besten zwei fast
        gleichauf, gilt das als mehrdeutig -> keine ID, damit nie eine falsche Aktivität Bilder bekommt.
        Startzeit ohne Zeitzone gilt wie im FIT-Export als UTC."""
        if isinstance(activities, dict):
            activities = activities.get("activities") or activities.get("activityList")
        if not isinstance(activities, list):
            return None, False
        start = cls._parse_gmt(summary.get("start"))
        if start is None:
            return None, False
        totals = summary.get("totals") or {}
        want_dur, want_dist = cls._num(totals.get("elapsed_s")), cls._num(totals.get("distance_m"))
        scored: list[tuple[float, int]] = []
        for a in activities:
            if not isinstance(a, dict):
                continue
            aid = a.get("activityId")
            if isinstance(aid, bool) or not isinstance(aid, int) or aid <= 0:
                continue
            st = cls._parse_gmt(a.get("startTimeGMT"))
            if st is None or abs(st - start) > LOOKUP_START_TOL_S:
                continue
            devs = []
            for want, got, (absol, rel) in ((want_dur, cls._num(a.get("duration")), LOOKUP_DURATION_TOL),
                                            (want_dist, cls._num(a.get("distance")), LOOKUP_DISTANCE_TOL)):
                if want is None or got is None:
                    continue
                tol = max(absol, rel * want)
                if abs(got - want) <= tol:
                    devs.append(abs(got - want) / tol)
            if not devs:
                continue
            scored.append((abs(st - start) / LOOKUP_START_TOL_S + min(devs), aid))
        if not scored:
            return None, False
        scored.sort()
        if len(scored) > 1 and scored[1][0] - scored[0][0] < LOOKUP_AMBIGUOUS_GAP:
            return None, True
        return scored[0][1], False

    def find_activity_id(self, client, summary: dict) -> int | None:
        """Blockierend (nur in Hintergrund-Threads aufrufen): die ID der hochgeladenen Aktivität über die Liste der
        letzten Aktivitäten des Kontos nachschlagen (`get_activities`, bis zu LOOKUP_ATTEMPTS Versuche im Abstand
        LOOKUP_INTERVAL_S). Die Bibliothek bietet keine Abfrage über die Upload-ID; eigene Endpunkte werden nicht gebaut.
        None, wenn nichts oder nichts Eindeutiges gefunden wird."""
        getter = getattr(client, "get_activities", None)
        if not callable(getter):
            return None
        for attempt in range(LOOKUP_ATTEMPTS):
            if attempt:
                time.sleep(LOOKUP_INTERVAL_S)
            try:
                found, ambiguous = self.match_activity(getter(0, LOOKUP_LIMIT), summary)
            except Exception as e:      # noqa: BLE001 - Netzwerkfehler: nächster Versuch
                log.info("Garmin-Aktivitätenliste nicht abrufbar: %s", type(e).__name__)
                continue
            if found:
                return found
            if ambiguous:
                log.info("Garmin-Aktivität nicht eindeutig zuzuordnen")
                return None
        return None

    def _store_activity_id(self, user_id: str, run_id: str, activity_id: int) -> None:
        with self._lock:
            base = self._info.get((user_id, run_id))
            if base is None:
                try:
                    base = dict(self.history.get(user_id, run_id).get("upload") or {})
                except HistoryError:
                    base = {}
            info = {**base, "activity_id": activity_id}
            self._info[(user_id, run_id)] = info
        try:
            self.history.update_summary(user_id, run_id, {"upload": info})
        except HistoryError as e:
            log.warning("Aktivitäts-ID nicht in summary.json vermerkt: %s", e)

    def _attach_images(self, client, profile: UserProfile, user_id: str, run_id: str,
                       activity_id: int | None, retained_ids: list[str] | None = None,
                       regenerate: bool = False) -> dict:
        """Hängt ausgewählte Bilder innerhalb des gemeinsamen Budgets an."""
        retained_ids = list(retained_ids or [])
        if not activity_id:
            return {"state": "skipped", "message": NO_ACTIVITY_MESSAGE, "ids": retained_ids}
        if not hasattr(client, "upload_activity_image"):
            return {"state": "skipped", "message": "garminconnect kann keine Bilder anhängen (Version zu alt)",
                    "ids": retained_ids}
        d = self.history.run_dir(user_id, run_id)
        paths = []
        render_error = False
        photo_error = False
        if profile.garmin.upload_images or regenerate:
            paths = [d / IMAGE_NAMES[k] for k in IMAGE_KINDS]
            if regenerate or not all(p.is_file() for p in paths):
                try:
                    self.history.make_images(user_id, run_id, profile.name, profile.hr_max)
                except Exception as e:      # noqa: BLE001
                    log.warning("Standardbilder nicht erzeugt: %s", type(e).__name__)
                    render_error = True
                    paths = []
        if getattr(getattr(profile, "photos", None), "upload_garmin", False):
            try:
                from ..photos import activity_photo_paths
                paths.extend(activity_photo_paths(d))
            except Exception as e:      # noqa: BLE001 - Standardbilder bleiben unabhängig
                log.warning("Aktivitätsfotos nicht abrufbar: %s", type(e).__name__)
                photo_error = True
        # Ohne die neuere Abfrage bleibt das bisherige Verhalten erhalten; bekannte,
        # nicht entfernte eigene Bilder werden aber ebenfalls gezählt.
        occupied = len(retained_ids)
        if callable(getattr(client, "get_activity_images", None)):
            try:
                existing = client.get_activity_images(activity_id)
                if not isinstance(existing, list):
                    raise ValueError("Ungültige Bildliste")
                existing_ids = {item["imageId"] for item in existing
                                if isinstance(item, dict) and isinstance(item.get("imageId"), str)
                                and item["imageId"]}
                anonymous = sum(not isinstance(item, dict) or not isinstance(item.get("imageId"), str)
                                or not item["imageId"] for item in existing)
                occupied = len(existing_ids | set(retained_ids)) + anonymous
            except Exception as e:      # noqa: BLE001
                log.warning("Garmin-Bildbestand nicht abrufbar: %s", type(e).__name__)
                return {"state": "failed", "message": "Garmin-Bildbestand nicht abrufbar - später erneut versuchen",
                        "ids": retained_ids}
        selected = paths[:max(0, GARMIN_IMAGE_BUDGET - occupied)]
        ids, errors = retained_ids, 0
        for p in selected:
            try:
                res = client.upload_activity_image(activity_id, str(p))
            except Exception as e:      # noqa: BLE001
                errors += 1
                status = getattr(getattr(e, "response", None), "status_code", None)
                log.warning("Garmin-Bild %s nicht angehängt: %s (Status %s): %s", p.name, type(e).__name__, status,
                            _safe_msg(e))
                continue
            if isinstance(res, dict) and isinstance(res.get("imageId"), str):
                ids.append(res["imageId"])
        ok = len(selected) - errors
        if render_error:
            return {"state": "failed", "message": f"Standardbilder nicht erzeugt; {ok} Fotos angehängt",
                    "count": ok, "ids": ids}
        if photo_error:
            return {"state": "failed", "message": f"Aktivitätsfotos nicht abrufbar; {ok} Bilder angehängt",
                    "count": ok, "ids": ids}
        if errors == 0:
            message = f"{ok} Bilder angehängt"
            if len(selected) < len(paths):
                message += " (Bildlimit erreicht)"
            return {"state": "ok", "message": message, "count": ok, "ids": ids}
        if ok == 0:
            return {"state": "failed", "message": "Bilder konnten nicht angehängt werden - später erneut versuchen",
                    "count": 0, "ids": ids}
        return {"state": "failed", "message": f"Nur {ok} von {len(selected)} Bildern angehängt - später erneut versuchen",
                "count": ok, "ids": ids}

    def schedule_images(self, user_id: str, run_id: str) -> dict:
        """„Bilder erneut anhängen“: im Hintergrund neu rendern und an die beim Upload ermittelte Aktivität hängen.
        Vorherige, von uns angehängte Bilder werden (soweit bekannt) zuvor entfernt."""
        self._uid(user_id)
        self.history.run_dir(user_id, run_id)
        pk = packages_status()
        if not (pk["garminconnect"] and pk["python_ok"]):
            raise GarminUnavailable("garminconnect fehlt (Python ≥ 3.12, pip install 'myrun_training[garmin]')")
        if not self.linked(user_id):
            raise GarminNotLinked("Garmin nicht angemeldet - zuerst anmelden")
        up = (self.history.get(user_id, run_id).get("upload") or {})
        if up.get("state") != "ok":         # fehlende activity_id ist erlaubt: wird im Job nachgeschlagen
            raise GarminError("Für diesen Lauf ist keine Garmin-Aktivität bekannt - zuerst hochladen")
        with self._lock:
            job = self._jobs.get((user_id, run_id))
            if job is not None and job.is_alive():
                raise GarminBusy("Für diesen Lauf läuft bereits ein Upload")
            info = {"state": "pending", "message": "Bilder werden angehängt"}
            self._set_images(user_id, run_id, info, locked=True)
            th = threading.Thread(target=self._run_images_job, args=(user_id, run_id), daemon=True,
                                  name=f"garmin-images-{user_id}")
            self._jobs[(user_id, run_id)] = th
            th.start()
        return info

    def _set_images(self, user_id: str, run_id: str, images: dict, locked: bool = False) -> None:
        """Bildstatus im Upload-Status ergänzen (übrige Felder bleiben)."""
        def merge() -> dict:
            base = self._info.get((user_id, run_id))
            if base is None:
                try:
                    base = dict(self.history.get(user_id, run_id).get("upload") or {})
                except HistoryError:
                    base = {}
            base = dict(base)
            keep = {"ids": (base.get("images") or {}).get("ids")} if images.get("state") == "pending" else {}
            base["images"] = {**images, **{k: v for k, v in keep.items() if v}, "t": _utc_now()}
            self._info[(user_id, run_id)] = base
            return base
        if locked:
            info = merge()
        else:
            with self._lock:
                info = merge()
        try:
            self.history.update_summary(user_id, run_id, {"upload": info})
        except HistoryError as e:
            log.warning("Bildstatus nicht in summary.json vermerkt: %s", e)

    def _run_images_job(self, user_id: str, run_id: str) -> None:
        try:
            with self._upload_lock:
                self.attach_images_run(user_id, run_id)
        except Exception as e:      # noqa: BLE001
            log.warning("Garmin-Bilder: unerwarteter Fehler: %s: %s", type(e).__name__, _safe_msg(e))
            self._set_images(user_id, run_id, {"state": "failed", "message": f"Bilder nicht angehängt ({type(e).__name__})"})

    def attach_images_run(self, user_id: str, run_id: str) -> dict:
        """Blockierend: Bilder neu erzeugen, alte entfernen, neue anhängen; setzt den Bildstatus."""
        def fail(msg: str) -> dict:
            info = {"state": "failed", "message": msg}
            self._set_images(user_id, run_id, info)
            return info
        try:
            profile = self.users.get(user_id)
            summary = self.history.get(user_id, run_id)
        except (UserError, HistoryError) as e:
            return fail(str(e))
        up = summary.get("upload") or {}
        activity_id = up.get("activity_id")
        if up.get("state") != "ok":
            return fail("Keine Garmin-Aktivität bekannt")
        try:
            client = self._token_client(user_id)
        except GarminError as e:
            return fail(str(e))
        retained_ids = []
        try:
            if not activity_id:         # Nachholen: Aktivität über die Liste der letzten Aktivitäten suchen
                activity_id = self.find_activity_id(client, summary)
                if not activity_id:
                    info = {"state": "skipped", "message": NO_ACTIVITY_MESSAGE, "ids": []}
                    self._set_images(user_id, run_id, info)
                    return info
                self._store_activity_id(user_id, run_id, activity_id)
            for image_id in (up.get("images") or {}).get("ids") or []:      # nur eigene frühere Bilder
                try:
                    client.delete_activity_image(activity_id, image_id)
                except Exception as e:      # noqa: BLE001
                    retained_ids.append(image_id)
                    log.info("Altes Garmin-Bild nicht entfernt: %s", type(e).__name__)
            info = self._attach_images(client, profile, user_id, run_id, activity_id, retained_ids, regenerate=True)
        except Exception as e:      # noqa: BLE001
            log.warning("Garmin-Bilder fehlgeschlagen: %s: %s", type(e).__name__, _safe_msg(e))
            info = {"state": "failed", "message": f"Bilder nicht angehängt ({type(e).__name__})",
                    "ids": retained_ids}
        finally:
            self._persist_refreshed_token(user_id, client)
        self._set_images(user_id, run_id, info)
        return info

    def _persist_refreshed_token(self, user_id: str, client) -> None:
        """Hat garminconnect das Token erneuert, liegt es (mit 600) schon in der Datei; Rechte nochmals sichern."""
        try:
            with self._user_lock(user_id):
                self._secure_files(user_id)
        except Exception as e:      # noqa: BLE001
            log.warning("Rechte der Token-Datei nicht prüfbar: %s", _safe_msg(e))

    def _upload_error(self, gc, user_id: str, run_id: str, e: Exception) -> dict:
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status == 409 or "duplicate" in str(e).lower() and status in (None, 409):
            return self._set_upload(user_id, run_id, "duplicate", "Aktivität ist bei Garmin bereits vorhanden")
        if isinstance(e, getattr(gc, "GarminConnectAuthenticationError", ())) or status in (401, 403):
            try:
                self._write_meta(user_id, needs_relogin=True)
            except Exception:       # noqa: BLE001
                pass
            return self._set_upload(user_id, run_id, "failed", "Anmeldung abgelaufen - neu anmelden nötig")
        if isinstance(e, getattr(gc, "GarminConnectTooManyRequestsError", ())) or status == 429:
            return self._set_upload(user_id, run_id, "failed",
                                    "Garmin begrenzt die Anfragen - später erneut hochladen")
        log.warning("Garmin-Upload fehlgeschlagen: %s (Status %s): %s", type(e).__name__, status, _safe_msg(e))
        return self._set_upload(user_id, run_id, "failed",
                                f"Upload fehlgeschlagen ({type(e).__name__}"
                                f"{', HTTP ' + str(status) if status else ''}) - später erneut versuchen")

    @staticmethod
    def _interpret_response(resp) -> tuple[str, str]:
        """Antwort des Uploads auswerten. Garmin meldet Duplikate teils als 202/409 mit failures-Liste."""
        code = getattr(resp, "status_code", None)
        body = None
        try:
            # garminconnect 0.3.21 liefert das geparste JSON (dict), ältere/andere Wege ein Response-Objekt
            body = resp if isinstance(resp, dict) else (resp.json() if hasattr(resp, "json") else None)
        except Exception:       # noqa: BLE001
            body = None
        if isinstance(body, dict):
            res = body.get("detailedImportResult") or {}
            failures = res.get("failures") if isinstance(res, dict) else None
            if failures:
                texts = json.dumps(failures, ensure_ascii=False).lower()
                if "duplicate" in texts:
                    return "duplicate", "Aktivität ist bei Garmin bereits vorhanden"
                return "failed", "Garmin hat die Datei abgelehnt"
        if code == 409:
            return "duplicate", "Aktivität ist bei Garmin bereits vorhanden"
        if code is not None and code >= 400:
            return "failed", f"Garmin antwortet mit HTTP {code}"
        return "ok", "Zu Garmin Connect hochgeladen (Verarbeitung dort kann etwas dauern)"
