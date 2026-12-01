"""App-Symbol (Insel-Band, Entscheidung des Nutzers 01.12.2026): überall eingebunden und ausgeliefert."""
import json
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src/myrun_training/web/static"


def test_index_links_icons_and_manifest():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for needle in ('rel="icon" href="icons/icon.svg"', 'rel="apple-touch-icon" href="icons/apple-touch-icon.png"',
                   'rel="manifest" href="manifest.json"', 'class="brand-icon" src="icons/icon.svg"'):
        assert needle in html


def test_icon_files_and_manifest_are_consistent():
    from PIL import Image
    man = json.loads((STATIC / "manifest.json").read_text(encoding="utf-8"))
    assert man["short_name"] == "myrun" and man["display"] == "standalone"
    assert any(i.get("purpose") == "maskable" for i in man["icons"])
    for icon in man["icons"]:
        path = STATIC / icon["src"]
        assert path.is_file(), icon["src"]
        if icon["type"] == "image/png":
            w, h = (int(x) for x in icon["sizes"].split("x"))
            assert Image.open(path).size == (w, h)
    assert Image.open(STATIC / "icons/apple-touch-icon.png").size == (180, 180)
    assert (STATIC / "favicon.ico").is_file()
    assert (Path(__file__).resolve().parents[1] / "docs/img/app-icon-512.png").is_file()


def test_icon_svg_is_self_contained():
    for name in ("icon.svg", "icon-full.svg"):
        svg = (STATIC / "icons" / name).read_text(encoding="utf-8")
        assert "<svg" in svg and "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
        assert "<script" not in svg and "href=" not in svg
