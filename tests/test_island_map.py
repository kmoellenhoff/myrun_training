# SPDX-License-Identifier: EUPL-1.2
"""Inselkarte: PNG-Skript (tools/make_island_map.py) und statische Prüfung der Weboberfläche (#/karte)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from PIL import Image

from myrun_training.courses.island3d import klaus_island_course3d

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def _load_tool():
    spec = importlib.util.spec_from_file_location("make_island_map", ROOT / "tools" / "make_island_map.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_png_script_creates_image_of_expected_size(tmp_path):
    out = tmp_path / "karte.png"
    model = _load_tool().render(out, width=800)
    with Image.open(out) as im:
        assert im.size == (800, 600)
    from myrun_training.courses.island3d import klaus_island_course3d
    routes = klaus_island_course3d("island_fixed")["network"]["routes"]
    assert len(model["routes"]) == len(routes) and len(model["branches"]) >= 4     # wächst mit neuen Routen/Abzweigen


def test_page_is_wired_into_app():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "pages/karte.js" in app and "'Inselkarte'" in app
    for name in ("pages/karte.js", "karte.css", "karte-model.js", "3d/islandmap.js"):
        assert (STATIC / name).is_file(), name


def test_map_js_has_no_hardcoded_network_ids():
    """Routen, Kanten und Orte kommen zur Laufzeit aus dem Kurs; im JS stehen keine festen IDs und Routennamen."""
    net = klaus_island_course3d("island_fixed")["network"]
    forbidden = {r["id"] for r in net["routes"]} | {e["id"] for e in net["edges"]} | {n["id"] for n in net["nodes"]}
    forbidden |= {r["name"] for r in net["routes"]}
    for name in ("pages/karte.js", "karte-model.js", "3d/islandmap.js"):
        src = (STATIC / name).read_text(encoding="utf-8")
        for f in forbidden:
            assert f not in src, f"{name}: feste Kennung bzw. Routenname {f!r}"


def test_3d_module_has_no_network_access():
    src = (STATIC / "3d" / "islandmap.js").read_text(encoding="utf-8")
    assert not re.search(r"\bapi\.|fetch\(|WebSocket|XMLHttpRequest", src)
    model = (STATIC / "karte-model.js").read_text(encoding="utf-8")
    assert not re.search(r"\bapi\.|fetch\(|WebSocket|document\.", model)


def test_model_uses_physical_edges_and_keeps_directed_route_profiles():
    import copy
    from myrun_training.courses import catalog

    tool = _load_tool()
    course = copy.deepcopy(catalog.get_course("klaus_island"))
    original = copy.deepcopy(course)
    forward_only = copy.deepcopy(course)
    forward_only["network"]["edges"] = [e for e in forward_only["network"]["edges"] if not e.get("reverse_of")]
    plain = tool.build_model(forward_only)
    model = tool.build_model(course)
    assert model["edges"] == plain["edges"]
    assert model["branches"] == plain["branches"]
    assert model["samples"] == plain["samples"]
    assert model["junctions"] == plain["junctions"]
    assert course == original

    branch_id = plain["branches"][0]["edges"][0]
    reverse = next(e for e in course["network"]["edges"] if e.get("reverse_of") == branch_id)
    course["network"]["routes"].append({"id": "reverse_test", "name": "Zurück", "length_m": reverse["length_m"], "edges": [reverse["id"]]})
    reverse_route = tool.build_model(course)["routes"][-1]
    assert reverse_route["branches"][0]["edges"] == plain["branches"][0]["edges"]
    assert reverse_route["ascent"] == tool.ascent([reverse])
