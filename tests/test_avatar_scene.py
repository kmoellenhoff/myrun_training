# SPDX-License-Identifier: EUPL-1.2
"""Lokaler Figurenkatalog für Nutzerprofil, Vorschau und Strecke."""

import json
import re
import struct

import pytest
from PIL import Image
from test_web_ui import client  # noqa: F401

from myrun_training.users import UserProfile
from myrun_training.web.app import STATIC_DIR

SCENE_ROOT = STATIC_DIR / "3d"
MODELS = {
    "runner": "./assets/runner.glb",
    "classic": None,
    "kenney-sailor": "./assets/figures/kenney-sailor.glb",
    "kenney-navigator": "./assets/figures/kenney-navigator.glb",
    "kenney-scout": "./assets/figures/kenney-scout.glb",
}


@pytest.mark.parametrize(("asset", "content_type"), [
    ("figures.js", "javascript"),
    ("figure-preview.js", "javascript"),
    ("figure-preview.css", "text/css"),
])
def test_figure_modules_are_served_locally(client, asset, content_type):
    response = client.get(f"/3d/{asset}")
    assert response.status_code == 200
    assert content_type in response.headers["content-type"]
    assert not re.search(r"https?://|fetch\(|\bapi\.|WebSocket", response.text)


def test_figure_catalog_matches_profiles():
    catalog = (SCENE_ROOT / "figures.js").read_text(encoding="utf-8")
    default = re.search(r"\bDEFAULT_FIGURE\s*=\s*'([^']+)'", catalog).group(1)
    entries = re.findall(
        r"\bfigure\((DEFAULT_FIGURE|'[^']+'),\s*'[^']+'(?:,\s*'([^']+)')?\)", catalog
    )
    models = {
        default if key == "DEFAULT_FIGURE" else key.strip("'"): url or None for key, url in entries
    }
    assert models == MODELS
    profile = {"id": "laeufer-a", "name": "Läufer A", "ref_paces_s_per_km": {"10k": 360}}
    assert UserProfile.from_dict(profile).avatar == default == "classic"      # ursprüngliche Figur ist Standard
    for avatar in models:
        assert UserProfile.from_dict({**profile, "avatar": avatar}).avatar == avatar


@pytest.mark.parametrize("avatar", MODELS)
def test_figure_thumbnail_is_local_webp(avatar):
    with Image.open(SCENE_ROOT / "assets" / "figures" / f"{avatar}.webp") as image:
        assert image.format == "WEBP"
        image.verify()


@pytest.mark.parametrize("model", [model for model in MODELS.values() if model is not None])
def test_figure_glb_is_small_self_contained_and_animated(model):
    data = (SCENE_ROOT / model).read_bytes()
    magic, version, size, json_size, chunk = struct.unpack_from("<4sIII4s", data)
    assert (magic, version, size, chunk) == (b"glTF", 2, len(data), b"JSON")
    assert len(data) <= 600_000
    gltf = json.loads(data[20:20 + json_size])
    assert gltf["skins"]
    assert {"Idle", "Run"} <= {animation["name"] for animation in gltf["animations"]}
    assert all("uri" not in item for item in gltf["buffers"])
    assert all("bufferView" in image and "uri" not in image for image in gltf.get("images", []))
