# SPDX-License-Identifier: EUPL-1.2
"""Strava-Nachbearbeitung über die öffentliche Strava API v3 (kein eigener Upload, keine Fotos).

Die Läufe kommen über die Verbindung Garmin Connect -> Strava zu Strava. Dieses Modul sucht nach dem Garmin-Upload
die dort synchronisierte Aktivität und bessert Name, Beschreibung, Sportart (VirtualRun) und „Trainer“ nach.

ZUGANGSDATEN (verbindlich, siehe CLAUDE.md und docs/STRAVA.md):
  * App-Zugangsdaten (Client-ID, Client-Secret) je Installation: <data_dir>/secrets/.strava_app/app.json
  * OAuth-Tokens je Nutzer: <data_dir>/secrets/<user_id>/strava/tokens.json
  * Verzeichnisse 700, Dateien 600, atomar geschrieben, Symlinks werden abgelehnt.
  * Secret und Tokens werden nie geloggt und nie über die API zurückgegeben (nur „hinterlegt“); der Log-Schutz
    aus `fit.garmin` (`register_secret`, `redact`) maskiert sie zusätzlich in jeder Logzeile.
Netzwerk: ausschließlich https://www.strava.com (Timeouts, keine Weiterleitungen). HTTP 429 gilt als „später erneut“.
Alles läuft in eigenen Hintergrund-Threads; Laufband, Engine und SafetyGuard bekommen davon nichts mit."""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import stat
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .errors import MyRunError
from .fit.garmin import (AUTO_MIN_DISTANCE_M, AUTO_MIN_ELAPSED_S, GarminService, _is_link, _safe_msg,
                         _utc_now, install_log_redaction, register_secret, unregister_secret)
from .history import HistoryError, HistoryStore
from .users import SLUG_RE, UserError, UserStore

log = logging.getLogger("myrun_training.strava")

BASE_URL = "https://www.strava.com"
API_URL = BASE_URL + "/api/v3"
AUTHORIZE_URL = BASE_URL + "/oauth/authorize"
TOKEN_URL = BASE_URL + "/oauth/token"
DEAUTHORIZE_URL = BASE_URL + "/oauth/deauthorize"
CALLBACK_PATH = "/api/strava/callback"
SCOPE = "activity:read_all,activity:write"
REQUIRED_SCOPES = ("activity:write",)                    # Ohne Schreibrecht ist Nachbessern unmöglich
READ_SCOPES = ("activity:read_all", "activity:read")     # mindestens eines davon (read_all: auch private Aktivitäten)
STATE_TTL_S = 600.0                  # so lange gilt ein OAuth-`state` (einmalig verwendbar)
STATE_MAX = 20
HTTP_TIMEOUT_S = 15.0
REFRESH_MARGIN_S = 300.0             # Zugriffstoken so früh vor Ablauf erneuern
LOOKUP_ATTEMPTS = 10                 # Garmin -> Strava dauert oft 1-5 Minuten (im Test klein/0)
LOOKUP_INTERVAL_S = 60.0
LOOKUP_WINDOW_S = 600                # Suchfenster um die Startzeit (after/before)
LOOKUP_PER_PAGE = 30
MARKER = "— myrun_training —"        # Kopfzeile unseres Beschreibungsblocks (erlaubt späteres Ersetzen ohne Fremdtext)
NAME_MAX = 200
CLIENT_ID_RE = re.compile(r"^[0-9]{1,12}$")
CLIENT_SECRET_RE = re.compile(r"^[0-9A-Za-z_-]{8,128}$")
CODE_RE = re.compile(r"^[0-9A-Za-z_-]{1,256}$")
APP_FILE = "app.json"
TOKEN_FILE = "tokens.json"
STATES = ("pending", "ok", "skipped", "failed")


# --------------------------------------------------------------------------- Fehler
class StravaError(MyRunError):
    http_status = 400


class StravaNotConfigured(StravaError):
    """Client-ID/Client-Secret der Strava-API-App fehlen."""
    http_status = 409


class StravaNotLinked(StravaError):
    http_status = 409


class StravaReconnect(StravaError):
    """Token abgelehnt oder Berechtigung entzogen: neu verbinden."""
    http_status = 409


class StravaBusy(StravaError):
    http_status = 409


class StravaRateLimited(StravaError):
    http_status = 429


class StravaRemoteError(StravaError):
    http_status = 502


RATE_LIMIT_MESSAGE = "Strava begrenzt die Anfragen (HTTP 429) - später erneut versuchen"


# --------------------------------------------------------------------------- Texte
def _de_num(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def build_text(summary: dict) -> tuple[str, str]:
    """(Name, Beschreibungsblock) aus der Zusammenfassung des Laufs. Keine persönlichen Daten: nur Workout, Insel/Route,
    Distanz, Höhenmeter und neu erhaltene Abzeichen."""
    from .overview import _run_context          # verzögert: zieht Kurs-Kataloge nach
    workout = summary.get("workout") if isinstance(summary.get("workout"), dict) else {}
    base = str(workout.get("name") or workout.get("id") or "Laufband")
    try:
        badges, c3 = _run_context(summary)
    except Exception as e:      # noqa: BLE001 - Texte bleiben auch ohne Kurs-/Abzeichennamen möglich
        log.info("Kurs-/Abzeichennamen nicht ermittelbar: %s", type(e).__name__)
        badges, c3 = [], None
    island = (c3 or {}).get("name")
    route = (c3 or {}).get("route_name")
    part = route or island
    name = f"{base}: {part}" if part and part not in base else base
    lines = ["Laufband, virtuelle Strecke" if (c3 or summary.get("virtual_course")) else "Laufband"]
    if island:
        lines.append(f"Insel: {island}")
    if route:
        lines.append(f"Route: {route}")
    totals = summary.get("totals") if isinstance(summary.get("totals"), dict) else {}
    facts = []
    dist = totals.get("distance_m")
    if isinstance(dist, (int, float)) and not isinstance(dist, bool) and dist > 0:
        facts.append(f"Distanz: {_de_num(dist / 1000.0)} km")
    asc = totals.get("ascent_m")
    if isinstance(asc, (int, float)) and not isinstance(asc, bool):
        facts.append(f"Höhenmeter: {int(round(asc))} m")
    if facts:
        lines.append(" · ".join(facts))
    names = [b.get("name") for b in badges if isinstance(b, dict) and isinstance(b.get("name"), str)]
    if names:
        lines.append("Neue Abzeichen: " + ", ".join(names))
    return name[:NAME_MAX], MARKER + "\n" + "\n".join(lines)


def merge_description(existing, block: str) -> str:
    """Vorsichtig ergänzen statt überschreiben: Bestehender Text (vom Nutzer bei Strava geschrieben oder aus der
    Garmin-Synchronisierung) bleibt unverändert, unser Block folgt darunter. Ein früher von uns angehängter Block
    (erkennbar an MARKER) wird dabei ersetzt, sodass Wiederholen keine Dopplungen erzeugt. Garmin-Text lässt sich
    von Nutzertext nicht sicher unterscheiden - deshalb wird nie etwas Fremdes gelöscht."""
    text = existing.strip() if isinstance(existing, str) else ""
    if MARKER in text:
        text = text.split(MARKER, 1)[0].rstrip()
    return f"{text}\n\n{block}" if text else block


class StravaService:
    """App-Zugangsdaten, OAuth-Anmeldung je Nutzer und Nachbearbeitung (blockierend; Web-API ruft per
    `asyncio.to_thread`). `transport` (httpx) ist für Tests austauschbar; `config` ist `Config.strava` (optional)."""

    def __init__(self, data_dir: str | Path, history: HistoryStore, users: UserStore, config=None, transport=None):
        install_log_redaction()
        self.data_dir = Path(data_dir)
        self.history = history
        self.users = users
        self.config = config
        self.transport = transport
        self._lock = threading.RLock()
        self._states: dict[str, tuple[str, float, str]] = {}      # state -> (user_id, monotonisch, redirect_uri)
        self._jobs: dict[tuple[str, str], threading.Thread] = {}
        self._user_locks: dict[str, threading.Lock] = {}
        self._stop = threading.Event()
        self._now = time.time
        self._registered: set[str] = set()                        # dauerhaft maskierte App-Geheimnisse

    # ------------------------------------------------------------------ Dateisystem
    @property
    def secrets_root(self) -> Path:
        return self.data_dir / "secrets"

    def _uid(self, user_id: str) -> str:
        if not isinstance(user_id, str) or not SLUG_RE.match(user_id):
            raise UserError("Nutzer-ID: 1 bis 32 Zeichen aus a-z, 0-9, _ und - erlaubt")
        return user_id

    def _app_dir(self) -> Path:
        # Punkt am Anfang: kann keine Nutzer-ID sein (nur a-z, 0-9, _ und -), also keine Überschneidung mit secrets/<user>/
        return self.secrets_root / ".strava_app"

    def _token_dir(self, user_id: str) -> Path:
        return self.secrets_root / self._uid(user_id) / "strava"

    def _user_lock(self, user_id: str) -> threading.Lock:
        with self._lock:
            return self._user_locks.setdefault(user_id, threading.Lock())

    def _ensure_dir(self, target: Path) -> Path:
        """Legt `target` (unterhalb secrets/) mit 700 an; Symlinks als Teil des Pfads werden abgelehnt."""
        chain = [self.secrets_root]
        rel = target.relative_to(self.secrets_root)
        for part in rel.parts:
            chain.append(chain[-1] / part)
        for p in chain:
            if _is_link(p):
                raise StravaError(f"Sicherheitsprüfung: {p.name} ist ein Symlink - abgelehnt")
            if not p.exists():
                p.mkdir(mode=0o700, parents=(p == self.secrets_root))
            if not p.is_dir():
                raise StravaError(f"Sicherheitsprüfung: {p.name} ist kein Verzeichnis")
            os.chmod(p, 0o700)
            if stat.S_IMODE(os.stat(p).st_mode) != 0o700:
                raise StravaError(f"Rechte von {p.name} lassen sich nicht auf 700 setzen")
        return target

    def _write_secret(self, directory: Path, name: str, obj: dict) -> None:
        """Atomar mit 600 schreiben (O_NOFOLLOW, Symlinks als Ziel werden abgelehnt)."""
        self._ensure_dir(directory)
        dest, tmp = directory / name, directory / (name + ".tmp")
        if _is_link(dest):
            raise StravaError(f"Sicherheitsprüfung: {name} ist ein Symlink - abgelehnt")
        if _is_link(tmp):
            tmp.unlink()
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(obj, ensure_ascii=False))
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        os.replace(tmp, dest)
        os.chmod(dest, 0o600)
        if stat.S_IMODE(os.stat(dest).st_mode) != 0o600:
            raise StravaError(f"Rechte von {name} lassen sich nicht auf 600 setzen")

    @staticmethod
    def _read_secret(path: Path) -> dict | None:
        try:
            if _is_link(path) or not path.is_file():
                return None
            d = json.loads(path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    def _remove_dirs(self, directory: Path) -> None:
        for p in (directory, directory.parent):
            try:
                p.rmdir()
            except OSError:
                break

    # ------------------------------------------------------------------ App-Zugangsdaten (je Installation)
    def _creds(self) -> tuple[str, str, str]:
        """(client_id, client_secret, Quelle). Oberfläche (app.json) vor config.toml."""
        d = self._read_secret(self._app_dir() / APP_FILE)
        if d and isinstance(d.get("client_id"), str) and isinstance(d.get("client_secret"), str) \
                and d["client_id"] and d["client_secret"]:
            cid, sec, src = d["client_id"], d["client_secret"], "ui"
        else:
            cid = str(getattr(self.config, "client_id", "") or "")
            sec = str(getattr(self.config, "client_secret", "") or "")
            src = "config"
            if not cid or not sec:
                raise StravaNotConfigured("Strava-App nicht eingerichtet: Client-ID und Client-Secret fehlen "
                                          "(Nutzer bearbeiten -> Strava)")
        if sec not in self._registered:
            self._registered.add(sec)
            register_secret(sec)        # dauerhaft für den Log-Schutz (Prozesslaufzeit)
        return cid, sec, src

    def app_status(self) -> dict:
        """Nur „hinterlegt“ - nie Client-ID oder Secret."""
        try:
            _cid, _sec, src = self._creds()
            return {"configured": True, "source": src}
        except StravaNotConfigured:
            return {"configured": False, "source": None}

    def save_app(self, client_id, client_secret) -> dict:
        cid = str(client_id).strip() if isinstance(client_id, (str, int)) and not isinstance(client_id, bool) else ""
        sec = client_secret.strip() if isinstance(client_secret, str) else ""
        if not CLIENT_ID_RE.match(cid):
            raise StravaError("Client-ID: nur Ziffern erwartet (aus den Strava-API-Einstellungen)")
        if not CLIENT_SECRET_RE.match(sec):
            raise StravaError("Client-Secret: 8 bis 128 Zeichen (Buchstaben, Ziffern, - und _) erwartet")
        self._write_secret(self._app_dir(), APP_FILE, {"client_id": cid, "client_secret": sec})
        if sec not in self._registered:
            self._registered.add(sec)
            register_secret(sec)
        log.info("Strava: App-Zugangsdaten gespeichert")
        return self.app_status()

    def delete_app(self) -> dict:
        d = self._app_dir()
        if d.is_dir() and not _is_link(d):
            (d / APP_FILE).unlink(missing_ok=True)
            (d / (APP_FILE + ".tmp")).unlink(missing_ok=True)
            try:
                d.rmdir()
            except OSError:
                pass
        log.info("Strava: App-Zugangsdaten gelöscht")
        return self.app_status()

    # ------------------------------------------------------------------ HTTP
    def _request(self, method: str, url: str, *, headers: dict | None = None, params: dict | None = None,
                 data: dict | None = None, json_body: dict | None = None) -> httpx.Response:
        if not url.startswith(BASE_URL + "/"):
            raise StravaError("Nur www.strava.com ist erlaubt")
        try:
            with httpx.Client(transport=self.transport, timeout=HTTP_TIMEOUT_S, follow_redirects=False) as c:
                return c.request(method, url, headers=headers, params=params, data=data, json=json_body)
        except httpx.HTTPError as e:
            raise StravaRemoteError(f"Strava nicht erreichbar ({type(e).__name__}) - später erneut versuchen") from None

    @staticmethod
    def _error_detail(resp: httpx.Response) -> str:
        """Begründung aus Stravas Fehlerantwort (`message`, `errors[].resource/field/code`) - enthält keine Geheimnisse,
        hilft aber bei 401/403 (z. B. fehlende Berechtigung oder Einschränkung der API-App). Gekürzt, nur Druckbares."""
        try:
            body = resp.json()
        except ValueError:
            return ""
        if not isinstance(body, dict):
            return ""
        parts = []
        if isinstance(body.get("message"), str):
            parts.append(body["message"])
        for e in body.get("errors") or []:
            if isinstance(e, dict):
                bits = [str(e.get(k)) for k in ("resource", "field", "code") if isinstance(e.get(k), (str, int))]
                if bits:
                    parts.append("/".join(bits))
        text = "; ".join(parts)
        text = "".join(ch for ch in text if ch.isprintable())[:160]
        return f" – Strava: {text}" if text else ""

    @classmethod
    def _check(cls, resp: httpx.Response, what: str) -> None:
        code = resp.status_code
        if code == 429:
            raise StravaRateLimited(RATE_LIMIT_MESSAGE)
        detail = cls._error_detail(resp)
        if code == 403 and "Application" in detail and "Inactive" in detail:
            # Die API-App selbst ist bei Strava inaktiv (z. B. ohne App-Symbol oder ohne Strava-Mitgliedschaft);
            # neu verbinden hilft dann nicht.
            raise StravaRemoteError(f"{what}: Die Strava-API-App ist bei Strava inaktiv (HTTP 403){detail} - unter "
                                    "strava.com/settings/api prüfen (App-Symbol, Angaben, Mitgliedschaft); neu "
                                    "verbinden hilft nicht")
        if code in (401, 403):
            raise StravaReconnect(f"{what}: Strava verweigert den Zugriff (HTTP {code}){detail} - "
                                  "Berechtigungen prüfen, ggf. neu verbinden")
        if code >= 400:
            raise StravaRemoteError(f"{what}: Strava antwortet mit HTTP {code}{cls._error_detail(resp)}")

    @staticmethod
    def _json(resp: httpx.Response, what: str):
        try:
            return resp.json()
        except ValueError:
            raise StravaRemoteError(f"{what}: unerwartete Antwort von Strava") from None

    def _token_request(self, form: dict, what: str, secrets_in_flight: tuple[str, ...]) -> dict:
        """POST /oauth/token (Code-Tausch oder Erneuerung). Antwort wird auf die benötigten Felder geprüft."""
        register_secret(*secrets_in_flight)
        try:
            resp = self._request("POST", TOKEN_URL, data=form)
            if resp.status_code in (400, 401, 403):
                raise StravaReconnect(f"{what}: von Strava abgelehnt (HTTP {resp.status_code}) - "
                                      "Client-ID/Secret bzw. Verbindung prüfen")
            self._check(resp, what)
            body = self._json(resp, what)
        finally:
            unregister_secret(*secrets_in_flight)
        if not isinstance(body, dict):
            raise StravaRemoteError(f"{what}: unerwartete Antwort von Strava")
        acc, ref, exp = body.get("access_token"), body.get("refresh_token"), body.get("expires_at")
        if not isinstance(acc, str) or not acc or not isinstance(ref, str) or not ref \
                or isinstance(exp, bool) or not isinstance(exp, (int, float)):
            raise StravaRemoteError(f"{what}: unerwartete Antwort von Strava")
        return {"access_token": acc, "refresh_token": ref, "expires_at": int(exp)}

    # ------------------------------------------------------------------ OAuth
    def begin_connect(self, user_id: str, origin: str) -> dict:
        """Startet die Anmeldung: legt einen zufälligen, an den Nutzer gebundenen, kurzlebigen `state` an und liefert die
        Autorisierungs-Adresse. `origin` ist die Herkunft, unter der die Oberfläche gerade geöffnet ist."""
        self.users.get(self._uid(user_id))
        cid, _sec, _src = self._creds()
        redirect_uri = origin.rstrip("/") + CALLBACK_PATH
        state = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self._lock:
            for s in [s for s, (u, t, _r) in self._states.items() if now - t > STATE_TTL_S or u == user_id]:
                del self._states[s]
            while len(self._states) >= STATE_MAX:
                del self._states[next(iter(self._states))]
            self._states[state] = (user_id, now, redirect_uri)
        query = urlencode({"client_id": cid, "redirect_uri": redirect_uri, "response_type": "code",
                           "approval_prompt": "auto", "scope": SCOPE, "state": state}, safe=":,/")
        return {"authorize_url": f"{AUTHORIZE_URL}?{query}", "redirect_uri": redirect_uri}

    def _take_state(self, state) -> str:
        """`state` einmalig verbrauchen -> Nutzer-ID; sonst StravaError (400)."""
        with self._lock:
            entry = self._states.pop(state, None) if isinstance(state, str) and state else None
        if entry is None or time.monotonic() - entry[1] > STATE_TTL_S:
            raise StravaError("Ungültiger oder abgelaufener Anmeldevorgang (state) - bitte erneut verbinden")
        return entry[0]

    def cancel_connect(self, state) -> str:
        """Abbruch bei Strava (error=access_denied): `state` verbrauchen."""
        return self._take_state(state)

    def finish_connect(self, state, code, scope) -> str:
        """Callback: `state` streng prüfen (einmalig, ablaufend, an den Nutzer gebunden), Code gegen Tokens tauschen,
        Tokens mit 600 ablegen. Liefert die Nutzer-ID."""
        user_id = self._take_state(state)
        if not isinstance(code, str) or not CODE_RE.match(code):
            raise StravaError("Ungültiger Code von Strava - bitte erneut verbinden")
        cid, sec, _src = self._creds()
        tok = self._token_request({"client_id": cid, "client_secret": sec, "code": code,
                                   "grant_type": "authorization_code"}, "Anmeldung bei Strava", (code,))
        granted = sorted(set(re.split(r"[,\s]+", scope.strip()))) if isinstance(scope, str) and scope.strip() else []
        tok["scope"] = ",".join(granted)
        tok["connected_at"] = _utc_now()
        with self._user_lock(user_id):
            self._write_secret(self._token_dir(user_id), TOKEN_FILE, tok)
        log.info("Strava: Nutzer %s verbunden (nur Tokens gespeichert)", user_id)
        return user_id

    @staticmethod
    def _scope_ok(scope) -> bool:
        have = set(re.split(r"[,\s]+", scope)) if isinstance(scope, str) else set()
        return all(s in have for s in REQUIRED_SCOPES) and any(s in have for s in READ_SCOPES)

    def linked(self, user_id: str) -> bool:
        return self._read_secret(self._token_dir(user_id) / TOKEN_FILE) is not None

    def status(self, user_id: str) -> dict:
        """Nur „hinterlegt“ und Zeitpunkte - nie Token-Inhalte."""
        profile = self.users.get(user_id)
        tok = self._read_secret(self._token_dir(user_id) / TOKEN_FILE)
        return {"app": self.app_status(), "connected": tok is not None,
                "needs_reconnect": bool(tok and tok.get("needs_reconnect")),
                "scope_ok": bool(tok and self._scope_ok(tok.get("scope"))),
                "connected_at": tok.get("connected_at") if tok else None,
                "post_enabled": profile.strava.post_enabled}

    def _valid_token(self, user_id: str, force: bool = False) -> str:
        """Gültiges Zugriffstoken; erneuert es bei Bedarf (Refresh-Token) und speichert die neuen Tokens."""
        with self._user_lock(user_id):
            d = self._token_dir(user_id)
            tok = self._read_secret(d / TOKEN_FILE)
            if tok is None or not isinstance(tok.get("access_token"), str) or not isinstance(tok.get("refresh_token"), str):
                raise StravaNotLinked("Strava nicht verbunden - zuerst verbinden")
            if tok.get("needs_reconnect"):
                raise StravaReconnect("Die Strava-Verbindung wurde abgelehnt - neu verbinden")
            exp = tok.get("expires_at")
            if not force and isinstance(exp, (int, float)) and exp - self._now() > REFRESH_MARGIN_S:
                return tok["access_token"]
            cid, sec, _src = self._creds()
            try:
                new = self._token_request({"client_id": cid, "client_secret": sec, "grant_type": "refresh_token",
                                           "refresh_token": tok["refresh_token"]}, "Token-Erneuerung",
                                          (tok["refresh_token"],))
            except StravaReconnect:
                try:
                    self._write_secret(d, TOKEN_FILE, {**tok, "needs_reconnect": True})
                except StravaError:
                    pass
                raise
            self._write_secret(d, TOKEN_FILE, {**tok, **new, "needs_reconnect": False})
            return new["access_token"]

    def disconnect(self, user_id: str) -> None:
        """Verbindung trennen: bei Strava deautorisieren (best effort) und die lokalen Tokens löschen."""
        self.users.get(self._uid(user_id))
        d = self._token_dir(user_id)
        if self.linked(user_id):
            try:
                token = self._valid_token(user_id)
                register_secret(token)
                try:
                    self._request("POST", DEAUTHORIZE_URL, headers={"Authorization": f"Bearer {token}"})
                finally:
                    unregister_secret(token)
            except Exception as e:      # noqa: BLE001 - lokales Löschen hat Vorrang
                log.info("Strava-Deautorisierung nicht möglich: %s", type(e).__name__)
        if d.is_dir() and not _is_link(d):
            with self._user_lock(user_id):
                for name in (TOKEN_FILE, TOKEN_FILE + ".tmp"):
                    (d / name).unlink(missing_ok=True)
                self._remove_dirs(d)
        log.info("Strava: Verbindung für Nutzer %s getrennt", user_id)

    # ------------------------------------------------------------------ API-Aufrufe
    def _api(self, user_id: str, method: str, path: str, params: dict | None = None, json_body: dict | None = None):
        """Strava-API-Aufruf mit Zugriffstoken; bei 401 einmal Token erneuern und wiederholen."""
        used: list[str] = []
        try:
            for attempt in (0, 1):
                token = self._valid_token(user_id, force=attempt == 1)
                used.append(token)
                register_secret(token)
                resp = self._request(method, API_URL + path, headers={"Authorization": f"Bearer {token}"},
                                     params=params, json_body=json_body)
                if resp.status_code != 401 or attempt == 1:
                    break
            self._check(resp, f"Strava {method} {path.split('/')[1] if '/' in path else path}")
            return self._json(resp, "Strava")
        finally:
            unregister_secret(*used)

    # ------------------------------------------------------------------ Zuordnung
    @staticmethod
    def match_activity(activities, summary: dict) -> tuple[int | None, bool]:
        """Strava-Aktivität zum Lauf finden -> (activity_id, mehrdeutig). Gleiche Regeln wie bei Garmin
        (`GarminService.match_activity`): Startzeit ±120 s UND Dauer oder Distanz plausibel; bei zwei fast gleich guten
        Kandidaten gilt es als mehrdeutig (dann wird nichts geändert)."""
        if not isinstance(activities, list):
            return None, False
        mapped = [{"activityId": a.get("id"), "startTimeGMT": a.get("start_date"),
                   "duration": a.get("elapsed_time"), "distance": a.get("distance")}
                  for a in activities if isinstance(a, dict)
                  and (a.get("sport_type") or a.get("type")) in
                  (("Ride", "VirtualRide") if summary.get("sport") == "bike" else ("Run", "VirtualRun"))]
        return GarminService.match_activity(mapped, summary)

    # ------------------------------------------------------------------ Status je Lauf
    def _set(self, user_id: str, run_id: str, state: str, message: str = "", **extra) -> dict:
        info = {"state": state, "message": message, "t": _utc_now(), **extra}
        try:
            self.history.update_summary(user_id, run_id, {"strava": info})
        except HistoryError as e:
            log.warning("Strava-Status nicht in summary.json vermerkt: %s", e)
        return info

    # ------------------------------------------------------------------ Nachbearbeitung
    def on_garmin_uploaded(self, user_id: str, run_id: str) -> None:
        """Haken: nach erfolgreichem Garmin-Upload. Wirft nie, blockiert nie (nur ein Thread-Start)."""
        try:
            self.schedule_post(user_id, run_id, auto=True)
        except Exception as e:      # noqa: BLE001
            log.warning("Strava-Nachbearbeitung nicht gestartet: %s", _safe_msg(e))

    def schedule_post(self, user_id: str, run_id: str, auto: bool = False) -> dict | None:
        """Startet die Nachbearbeitung im Hintergrund ({"state": "pending"}). Automatisch (auto=True): Schalter aus ->
        nichts (None); fehlende Voraussetzungen werden als „übersprungen“ vermerkt. Manuell: Fehler sofort."""
        self._uid(user_id)
        self.history.run_dir(user_id, run_id)
        profile = self.users.get(user_id)
        if auto:
            if not profile.strava.post_enabled:
                return None
            summary = self.history.get(user_id, run_id)
            t = summary.get("totals") or {}
            if (t.get("elapsed_s") or 0) < AUTO_MIN_ELAPSED_S or (t.get("distance_m") or 0) < AUTO_MIN_DISTANCE_M:
                return self._set(user_id, run_id, "skipped", "Lauf zu kurz (manuell möglich)")
            try:
                self._creds()
            except StravaNotConfigured:
                return self._set(user_id, run_id, "skipped", "Strava-App nicht eingerichtet")
            if not self.linked(user_id):
                return self._set(user_id, run_id, "skipped", "Strava nicht verbunden")
        else:
            self._creds()                                   # 409, wenn nicht eingerichtet
            if not self.linked(user_id):
                raise StravaNotLinked("Strava nicht verbunden - zuerst im Profil verbinden")
        with self._lock:
            job = self._jobs.get((user_id, run_id))
            if job is not None and job.is_alive():
                raise StravaBusy("Für diesen Lauf läuft bereits die Strava-Nachbearbeitung")
            info = self._set(user_id, run_id, "pending", "Aktivität bei Strava wird gesucht")
            th = threading.Thread(target=self._run_job, args=(user_id, run_id), daemon=True,
                                  name=f"strava-post-{user_id}")
            self._jobs[(user_id, run_id)] = th
            th.start()
        return info

    def _run_job(self, user_id: str, run_id: str) -> None:
        try:
            self.post_run(user_id, run_id)
        except Exception as e:      # noqa: BLE001 - der Thread darf nie unbehandelt enden
            log.warning("Strava-Nachbearbeitung: unerwarteter Fehler: %s: %s", type(e).__name__, _safe_msg(e))
            self._set(user_id, run_id, "failed", f"Unerwarteter Fehler ({type(e).__name__})")

    def wait(self, timeout: float = 10.0) -> bool:
        """Wartet auf laufende Threads (Tests, Beenden). True, wenn keiner mehr läuft."""
        end = time.monotonic() + timeout
        while True:
            with self._lock:
                alive = [t for t in self._jobs.values() if t.is_alive()]
            if not alive:
                return True
            left = end - time.monotonic()
            if left <= 0:
                return False
            alive[0].join(min(left, 0.2))

    def shutdown(self) -> None:
        """Wartende Suchläufe abbrechen (Dienst beendet)."""
        self._stop.set()
        self.wait(2.0)

    def post_run(self, user_id: str, run_id: str) -> dict:
        """Blockierend: Aktivität suchen (mehrere Versuche), dann Name/Beschreibung/Sportart nachbessern."""
        try:
            summary = self.history.get(user_id, run_id)
        except HistoryError as e:
            return self._set(user_id, run_id, "failed", str(e))
        start = GarminService._parse_gmt(summary.get("start"))
        if start is None:
            return self._set(user_id, run_id, "failed", "Startzeit des Laufs fehlt")
        attempts = max(1, int(LOOKUP_ATTEMPTS))
        activity_id: int | None = None
        last_error = ""
        for attempt in range(attempts):
            if attempt and self._stop.wait(LOOKUP_INTERVAL_S):
                return self._set(user_id, run_id, "failed", "Dienst beendet - später „Bei Strava nachbessern“")
            self._set(user_id, run_id, "pending", f"Aktivität bei Strava wird gesucht (Versuch {attempt + 1} von {attempts})")
            try:
                acts = self._api(user_id, "GET", "/athlete/activities",
                                 params={"after": int(start - LOOKUP_WINDOW_S), "before": int(start + LOOKUP_WINDOW_S),
                                         "per_page": LOOKUP_PER_PAGE})
            except StravaRateLimited as e:
                return self._set(user_id, run_id, "failed", str(e))
            except (StravaReconnect, StravaNotLinked, StravaNotConfigured) as e:
                return self._set(user_id, run_id, "failed", str(e))
            except StravaError as e:
                last_error = str(e)
                log.info("Strava-Aktivitätenliste nicht abrufbar: %s", type(e).__name__)
                continue
            activity_id, ambiguous = self.match_activity(acts, summary)
            if ambiguous:
                return self._set(user_id, run_id, "skipped",
                                 "Mehrere passende Aktivitäten bei Strava - nicht eindeutig, nichts geändert")
            if activity_id:
                break
        if not activity_id:
            msg = ("Aktivität bei Strava nicht gefunden (Garmin -> Strava-Synchronisierung prüfen) - "
                   "später „Bei Strava nachbessern“")
            return self._set(user_id, run_id, "failed", f"{msg}; letzter Fehler: {last_error}" if last_error else msg)
        try:
            detail = self._api(user_id, "GET", f"/activities/{activity_id}")
            name, block = build_text(summary)
            body = {"name": name,
                    "description": merge_description(detail.get("description") if isinstance(detail, dict) else None, block),
                    "sport_type": "VirtualRide" if summary.get("sport") == "bike" else "VirtualRun", "trainer": True}
            self._api(user_id, "PUT", f"/activities/{activity_id}", json_body=body)
        except StravaError as e:
            return self._set(user_id, run_id, "failed", str(e), activity_id=activity_id)
        log.info("Strava: Aktivität für Nutzer %s Lauf %s nachgebessert", user_id, run_id)
        return self._set(user_id, run_id, "ok", "Name, Beschreibung und Sportart nachgebessert", activity_id=activity_id)
