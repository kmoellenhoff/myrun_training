# SPDX-License-Identifier: EUPL-1.2
"""Begrenzte Aktivitätsfotos und ihre lokale, validierte Historienablage."""
from __future__ import annotations

import io
import json
import os
import re
import threading
import warnings
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from PIL import Image, UnidentifiedImageError

MAX_PHOTO_BYTES = 4 * 1024 * 1024
MAX_PHOTO_PIXELS = 16_000_000
MAX_SESSION_BYTES = 16 * 1024 * 1024
PHOTO_ID_RE = re.compile(r"^[0-9a-f]{32}$")
KINDS = {"overview", "start", "poi", "finish"}
LABELS = {"overview": "Inselübersicht", "start": "Start", "finish": "Ziel"}


class PhotoError(ValueError):
    """Ungültiges Foto oder ungültiger Fotozustand."""


def validate_image(data: bytes, content_type: str) -> tuple[str, str]:
    """Dekodiert das vollständige Bild; die Deklaration muss dem Format entsprechen."""
    formats = {"image/jpeg": ("JPEG", ".jpg"), "image/png": ("PNG", ".png")}
    if not data or len(data) > MAX_PHOTO_BYTES:
        raise PhotoError("Bild ist leer oder größer als 4 MiB")
    if content_type not in formats:
        raise PhotoError("Nur JPEG und PNG sind erlaubt")
    expected, suffix = formats[content_type]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as img:
                if img.format != expected or img.width * img.height > MAX_PHOTO_PIXELS:
                    raise PhotoError("Bildformat oder Bildgröße ungültig")
                img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        if isinstance(exc, PhotoError):
            raise
        raise PhotoError("Bilddatei ist beschädigt oder zu groß") from exc
    return content_type, suffix


def _atomic_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_manifest(run_dir: Path) -> dict:
    path = run_dir / "photos.json"
    if not path.is_file():
        return {"photos": [], "map": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("photos"), list):
            raise ValueError
        return {"photos": data["photos"], "map": data.get("map")}
    except (OSError, ValueError, TypeError) as exc:
        raise PhotoError("Fotoverzeichnis ist nicht lesbar") from exc


def photo_path(run_dir: Path, photo_id: str) -> Path:
    """Löst ausschließlich im Manifest eingetragene, reguläre Dateinamen auf."""
    manifest = read_manifest(run_dir)
    if photo_id == "map":
        entry = manifest.get("map")
        allowed = {"map.png"}
    elif PHOTO_ID_RE.fullmatch(photo_id):
        entry = next((p for p in manifest["photos"] if isinstance(p, dict) and p.get("id") == photo_id), None)
        allowed = {f"{photo_id}.jpg", f"{photo_id}.png"}
    else:
        raise PhotoError("Foto nicht gefunden")
    if not isinstance(entry, dict) or entry.get("id") != photo_id or entry.get("filename") not in allowed:
        raise PhotoError("Foto nicht gefunden")
    path = run_dir / "photos" / entry["filename"]
    if path.is_symlink() or not path.is_file():
        raise PhotoError("Foto nicht gefunden")
    return path


def activity_photo_paths(run_dir: Path) -> list[Path]:
    """Karte, Start, Ziel, Übersicht und weitere Fotos in Aufnahme-Reihenfolge."""
    manifest = read_manifest(run_dir)
    paths = []
    ids = (["map"] if manifest.get("map") else [])
    photos = [p for p in manifest["photos"] if isinstance(p, dict)]
    for kind in ("start", "finish", "overview", "poi"):
        ids.extend(p.get("id") for p in photos if p.get("kind") == kind)
    for photo_id in ids:
        if not isinstance(photo_id, str):
            continue
        try:
            paths.append(photo_path(run_dir, photo_id))
        except PhotoError:
            continue
    return paths


class PhotoSession:
    """Thread-sichere Zwischenablage einer Ladung; Übertragung kann mehrfach erfolgen."""
    def __init__(self, max_count: int):
        self.max_count = max_count
        self.lock = threading.RLock()
        self.items: list[tuple[dict, bytes]] = []
        self.run_dir: Path | None = None
        self.closed = False

    def add(self, data: bytes, content_type: str, kind: str, label: str,
            distance_m: float | None, elapsed_s: float | None) -> dict:
        content_type, suffix = validate_image(data, content_type)
        if kind not in KINDS:
            raise PhotoError("Unbekannte Fotoart")
        with self.lock:
            if self.closed:
                raise PhotoError("Fotoaufnahme ist beendet")
            if kind != "poi" and any(item[0]["kind"] == kind for item in self.items):
                raise PhotoError("Dieses Foto wurde bereits aufgenommen")
            # Plätze für die drei Schlüsselbilder freihalten, sofern das Limit dies erlaubt.
            reserved = sum(not any(item[0]["kind"] == k for item in self.items)
                           for k in ("overview", "start", "finish") if k != kind)
            if len(self.items) >= self.max_count or (kind == "poi" and len(self.items) + reserved >= self.max_count):
                raise PhotoError("Fotolimit erreicht")
            if sum(len(item[1]) for item in self.items) + len(data) > MAX_SESSION_BYTES:
                raise PhotoError("Speichergrenze für Fotos erreicht")
            photo_id = uuid4().hex
            meta = {"id": photo_id, "kind": kind, "label": label if kind == "poi" else LABELS[kind],
                    "distance_m": distance_m, "elapsed_s": elapsed_s,
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                    "filename": photo_id + suffix, "content_type": content_type}
            self.items.append((meta, data))
            if self.run_dir is not None:
                self._flush()
            return dict(meta)

    def attach(self, run_dir: Path) -> None:
        with self.lock:
            self.run_dir = run_dir
            self._flush()

    def _flush(self) -> None:
        assert self.run_dir is not None
        if not self.items:
            return
        folder = self.run_dir / "photos"
        folder.mkdir(exist_ok=True)
        for meta, data in self.items:
            target = folder / meta["filename"]
            if not target.exists():
                tmp = folder / f".{uuid4().hex}.tmp"
                try:
                    tmp.write_bytes(data)
                    os.replace(tmp, target)
                finally:
                    tmp.unlink(missing_ok=True)
        previous = read_manifest(self.run_dir)
        _atomic_json(self.run_dir / "photos.json", {"photos": [item[0] for item in self.items],
                                                     "map": previous["map"]})

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.items = [(meta, b"") for meta, _ in self.items]
