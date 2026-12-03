# SPDX-License-Identifier: EUPL-1.2
"""Software-Update aus der Weboberfläche: nur Dateien, keine Rechte.

Der Webdienst (Nutzer `myrun`, ProtectSystem=strict) legt höchstens die Anforderungsdatei
`<data_dir>/update-request` mit dem Inhalt `check` oder `update` an und liest `<data_dir>/update-status.json`.
Ausgeführt wird alles von der root-Unit `myrun-update.service` (ausgelöst durch `myrun-update.path`, siehe install/).
Es gibt hier keinen Shell-Aufruf, keine Parameter und keine URL aus dem Web.

Verfügbar ist die Funktion nur, wenn `install.sh` die Markierungsdatei `/etc/myrun_training/web-update-enabled`
geschrieben hat (der Webdienst kann /etc nicht beschreiben) und nicht im Simulator."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

MARKER_DEFAULT = "/etc/myrun_training/web-update-enabled"
ACTIONS = ("check", "update")
REQUEST_NAME = "update-request"
STATUS_NAME = "update-status.json"
STATUS_MAX_BYTES = 512_000
RUNNING_STALE_S = 30 * 60       # ein „laufender“ Status ohne Lebenszeichen so lange gilt als verwaist (Absturz, Neustart)
REQUEST_STUCK_S = 90.0          # Anforderung so lange unbearbeitet: die root-Unit reagiert offenbar nicht
MAX_COMMITS = 20
MAX_LOG_LINES = 50
MAX_TEXT = 400
STR_KEYS = ("action", "phase", "result", "message", "error", "started_at", "updated_at", "finished_at", "branch",
            "current_commit", "current_subject", "remote_commit", "before_commit", "after_commit")


def marker_path() -> Path:
    """Markierungsdatei von install.sh (per Umgebungsvariable nur für Tests überschreibbar)."""
    return Path(os.environ.get("MYRUN_WEB_UPDATE_MARKER", MARKER_DEFAULT))


def unavailable_reason(sim: bool) -> str | None:
    """None, wenn das Web-Update bereitsteht; sonst `not_installed`. Auch im Simulator verfügbar (Entscheidung des
    Nutzers 03.12.2026, Simulator-Schalter auf dem Pi); ohne install.sh-Markierung (Entwicklung) bleibt es gesperrt."""
    if not marker_path().is_file():
        return "not_installed"
    return None


REASON_TEXT = {
    "not_installed": "Das Web-Update ist nicht eingerichtet. Einmalig im Checkout „sudo install/install.sh“ erneut ausführen.",
}


def _text(v, limit: int = MAX_TEXT) -> str | None:
    return v[:limit] if isinstance(v, str) else None


def _num(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10**9 else None


def _age_s(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return max(0.0, time.time() - datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def read_status(data_dir: Path) -> tuple[dict | None, str | None]:
    """Liest die Statusdatei. (None, None) ohne Datei; (None, Meldung) bei kaputter Datei; sonst (Status, None).
    Es werden nur bekannte Felder mit begrenzter Länge weitergereicht."""
    p = data_dir / STATUS_NAME
    try:
        if p.is_symlink() or not p.is_file():
            return None, None
        if p.stat().st_size > STATUS_MAX_BYTES:
            return None, "Statusdatei zu groß"
        raw = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None, "Statusdatei nicht lesbar"
    except ValueError:
        return None, "Statusdatei ist kaputt (kein gültiges JSON)"
    if not isinstance(raw, dict):
        return None, "Statusdatei ist kaputt (kein Objekt)"
    out: dict = {k: _text(raw.get(k), MAX_TEXT) for k in STR_KEYS}
    out["running"] = raw.get("running") is True
    out["rolled_back"] = raw.get("rolled_back") is True
    out["commits_truncated"] = raw.get("commits_truncated") is True
    out["behind"], out["ahead"] = _num(raw.get("behind")), _num(raw.get("ahead"))
    commits = []
    for c in (raw.get("commits") if isinstance(raw.get("commits"), list) else [])[:MAX_COMMITS]:
        if isinstance(c, dict):
            commits.append({"sha": _text(c.get("sha"), 40) or "", "subject": _text(c.get("subject"), 200) or ""})
    out["commits"] = commits
    lines = raw.get("log") if isinstance(raw.get("log"), list) else []
    out["log"] = [_text(x, 500) or "" for x in lines[-MAX_LOG_LINES:]]
    out["stale"] = False
    if out["running"]:
        age = _age_s(out["updated_at"])
        if age is None or age > RUNNING_STALE_S:
            out["running"], out["stale"] = False, True      # Skript abgebrochen (Absturz/Neustart), nicht mehr „läuft“
    return out, None


def read_request(data_dir: Path) -> tuple[str | None, float | None]:
    """(Aktion, Alter in s) der noch unbearbeiteten Anforderung, sonst (None, None)."""
    p = data_dir / REQUEST_NAME
    try:
        if p.is_symlink() or not p.is_file():
            return None, None
        age = max(0.0, time.time() - p.stat().st_mtime)
        word = p.read_text(encoding="utf-8", errors="replace")[:16].strip()
    except OSError:
        return None, None
    return (word if word in ACTIONS else "?"), age


def clear_request(data_dir: Path) -> None:
    try:
        (data_dir / REQUEST_NAME).unlink()
    except OSError:
        pass


def write_request(data_dir: Path, action: str) -> None:
    """Legt die Anforderung atomar an (erst temporäre Datei, dann umbenennen), damit der Path-Unit nie eine halbe Datei sieht."""
    if action not in ACTIONS:
        raise ValueError(action)
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp = data_dir / f".{REQUEST_NAME}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(action + "\n")
        os.replace(tmp, data_dir / REQUEST_NAME)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def overview(data_dir: Path, sim: bool, training_active: bool, version: str) -> dict:
    """Antwort von GET /api/system/update."""
    reason = unavailable_reason(sim)
    status, status_error = read_status(data_dir)
    req_action, req_age = read_request(data_dir)
    stuck = req_action is not None and req_age is not None and req_age > REQUEST_STUCK_S
    return {"version": version, "available": reason is None, "unavailable_reason": reason,
            "unavailable_text": REASON_TEXT.get(reason) if reason else None,
            "request_pending": req_action is not None, "request_action": req_action, "request_stuck": stuck,
            "running": bool((status or {}).get("running")) or (req_action is not None and not stuck),
            "training_active": training_active, "status": status, "status_error": status_error}
