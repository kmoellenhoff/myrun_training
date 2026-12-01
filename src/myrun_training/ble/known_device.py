# SPDX-License-Identifier: EUPL-1.2
"""Gemerkte BLE-Adresse des Laufbands (`<data_dir>/treadmill.json`).

Wird das Laufband per Namen gefunden (keine Adresse in config.toml), merkt sich der Dienst dessen Adresse, damit
spätere Verbindungen schneller sind. Die Datei liegt im Datenverzeichnis (der Dienst darf /etc nicht schreiben),
nicht im Repo. Sie enthält die Adresse eines realen Geräts und bekommt deshalb Rechte 600.
Nur die Gerätesuche nutzt sie; Befehle an das Laufband ändert sie nicht."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

log = logging.getLogger("myrun_training.ble")

FILE_NAME = "treadmill.json"
FORMAT = "myrun_training.treadmill"
VERSION = 1


@dataclass(frozen=True)
class KnownTreadmill:
    address: str
    name: str = ""
    learned_at: str = ""

    def to_dict(self) -> dict:
        return {"address": self.address, "name": self.name, "learned_at": self.learned_at}


class KnownTreadmillStore:
    def __init__(self, data_dir: Path | str):
        self.path = Path(data_dir).expanduser() / FILE_NAME

    def load(self) -> KnownTreadmill | None:
        """Gemerktes Laufband oder None (keine Datei, kaputte Datei: dann mit Warnung ignoriert)."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as e:
            log.warning("%s nicht lesbar (%s) - ignoriert", self.path, e)
            return None
        try:
            d = json.loads(raw)
            if (not isinstance(d, dict) or d.get("format") != FORMAT or d.get("version") != VERSION
                    or not isinstance(d.get("address"), str) or not d["address"].strip()):
                raise ValueError("unbekanntes Format")
            name, learned = d.get("name", ""), d.get("learned_at", "")
            return KnownTreadmill(d["address"].strip(), name if isinstance(name, str) else "",
                                  learned if isinstance(learned, str) else "")
        except (ValueError, TypeError) as e:
            log.warning("%s ist unbrauchbar (%s) - ignoriert; es wird per Namen gesucht", self.path, e)
            return None

    def save(self, address: str, name: str = "") -> bool:
        """Atomar schreiben (Rechte 600). Fehler werden nur geloggt - die Verbindung darf daran nie scheitern."""
        data = {"format": FORMAT, "version": VERSION, "address": address, "name": name,
                "learned_at": datetime.now().astimezone().isoformat(timespec="seconds")}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".treadmill-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as e:
            log.warning("Laufband-Adresse konnte nicht gemerkt werden (%s): %s", self.path, e)
            return False
        log.info("Laufband gemerkt: %s (%s)", address, name)
        return True

    def forget(self) -> bool:
        """Löscht die Datei; True, wenn eine existierte."""
        try:
            self.path.unlink()
            return True
        except FileNotFoundError:
            return False
