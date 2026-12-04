# SPDX-License-Identifier: EUPL-1.2
"""Statische Weboberfläche: Dateien werden ausgeliefert, keine externen Ressourcen, kein innerHTML."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrun_training.config import Config, LimitsConfig, PathsConfig
from myrun_training.web.app import STATIC_DIR, create_app

FILES = ["index.html", "app.js", "api.js", "ws.js", "style.css", "util.js", "chart.js", "sound.js", "ctx.js", "observe.js",
         "start-flow.js", "bike-ui-model.js", "bike-controls-ui.js", "plus-minus-model.js", "plus-minus-ui.js", "pages/start.js", "pages/settings.js",
         "pages/live.js", "pages/calendar.js", "pages/library.js", "pages/editor.js", "pages/history.js",
         "pages/users.js", "pages/treadmill.js", "pages/trainer_panel.js", "pages/update_panel.js", "pages/devsim_panel.js", "wake.js",
         "vendor/uplot/uPlot.iife.min.js", "vendor/uplot/uPlot.min.css", "vendor/uplot/LICENSE",
         "vendor/nosleep/NoSleep.min.js", "vendor/nosleep/LICENSE",
         "pages/scene3d.js", "3d/engine.js", "3d/device.js",
         "3d/props.js", "3d/terrain.js", "3d/scenery.js", "3d/avatar.js", "3d/cyclist.js", "3d/camera.js", "3d/motion.js", "3d/view.js", "3d/noise.js",
         "3d/junctions.js", "3d/junctions.css", "3d/route.js", "3d/signs.js", "3d/stadium_props.js", "3d/stadium_fun.js",
         "vendor/three/three.module.min.js", "vendor/three/LICENSE"]


@pytest.fixture
def client(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / "data")), limits=LimitsConfig())
    with TestClient(create_app(cfg, sim=True)) as c:
        yield c


def test_root_is_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert 'id="stop"' in r.text and "Not-Stopp-Schlüssel" in r.text


@pytest.mark.parametrize("name", FILES)
def test_static_files_served(client, name):
    r = client.get("/" + name)
    assert r.status_code == 200, name
    assert len(r.content) > 100


def test_index_has_no_external_urls():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://", html)
    for line in re.findall(r"""(?:src|href)=["']([^"']+)["']""", html):
        assert not line.startswith(("http:", "https:", "//")), line


def test_own_sources_load_nothing_from_internet():
    for p in list(STATIC_DIR.glob("*.js")) + list(STATIC_DIR.glob("pages/*.js")) + list(STATIC_DIR.glob("3d/*.js")) + [STATIC_DIR / "style.css"]:
        txt = p.read_text(encoding="utf-8")
        assert not re.search(r"https?://", txt), p.name
        assert "innerHTML" not in txt and "insertAdjacentHTML" not in txt and "document.write" not in txt, p.name


def test_license_present():
    assert "MIT License" in (Path(STATIC_DIR) / "vendor/uplot/LICENSE").read_text(encoding="utf-8")


def test_stop_and_start_confirmation_wired():
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    api_js = (STATIC_DIR / "api.js").read_text(encoding="utf-8")
    assert "/api/stop" in api_js and "confirm(" not in app_js         # STOP nie hinter einem Dialog
    assert "confirm: true" in api_js


def test_nosleep_vendored_locally_and_csp_minimal():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert 'src="vendor/nosleep/NoSleep.min.js"' in html
    assert "media-src 'self' data:" in html and "blob:" not in html
    assert "default-src 'self'" in html and "script-src 'self'" in html and "unsafe-eval" not in html
    lib = (STATIC_DIR / "vendor/nosleep/NoSleep.min.js").read_text(encoding="utf-8")
    assert "NoSleep.min.js v0.12.0" in lib
    # keine Ladeaufrufe ins Netz: einzige URL im Quelltext ist ein Kommentar-/Hinweistext der Bibliothek
    assert set(re.findall(r"https?://[^\"' )]+", lib)) <= {"https://github.com/richtr/NoSleep.js/issues/15"}
    assert "MIT License" in (STATIC_DIR / "vendor/nosleep/LICENSE").read_text(encoding="utf-8")
    wake = (STATIC_DIR / "wake.js").read_text(encoding="utf-8")
    assert "navigator.wakeLock" not in (STATIC_DIR / "app.js").read_text(encoding="utf-8")     # nicht doppelt
    assert "NoSleep" in wake


def test_wake_activation_only_from_user_gestures():
    api_js = (STATIC_DIR / "api.js").read_text(encoding="utf-8")
    for name in ("start:", "resume:", "takeControl:"):
        line = next(ln for ln in api_js.splitlines() if ln.strip().startswith(name))
        assert "gesture()" in line, name
    assert "gesture()" in next(ln for ln in api_js.splitlines() if ln.strip().startswith("erg:"))


def test_three_vendored_locally_and_3d_page_wired():
    lib = (STATIC_DIR / "vendor/three/three.module.min.js").read_text(encoding="utf-8")
    assert 'const t="170"' in lib and "SPDX-License-Identifier: MIT" in lib
    assert "MIT License" in (STATIC_DIR / "vendor/three/LICENSE").read_text(encoding="utf-8")
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert "unsafe-eval" not in html and "cdn" not in html
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "'3d': () => import('./pages/scene3d.js')" in app_js and "Strecke 3D" in app_js
    engine = (STATIC_DIR / "3d/engine.js").read_text(encoding="utf-8")
    assert "../vendor/three/three.module.min.js" in engine and "dispose" in engine and "__ready" in engine
    page = (STATIC_DIR / "pages/scene3d.js").read_text(encoding="utf-8")
    assert "quer halten" in page and "hoher Akkuverbrauch" in page and "engine.dispose()" in page
    # reine Anzeige: alle Module unter 3d/ greifen nicht auf Netz oder API zu
    for path in sorted(STATIC_DIR.glob("3d/*.js")):
        txt = path.read_text(encoding="utf-8")
        assert "api." not in txt and "fetch(" not in txt and "WebSocket" not in txt, path.name
    # die Seite darf nur den Kurs lesen (H5/H6) und die Wegwahl an der Kreuzung senden (H11, Anzeige), nie Befehle ans Band
    txt = page
    assert set(re.findall(r"\bapi\.(?!js)(\w+)", txt)) <= {"course3d", "course3dById", "routeChoice", "turnAround"}
    assert "fetch(" not in txt and "WebSocket" not in txt
    assert "createCourseView" in txt and "H5/H6" in txt and "stopCourseView" in txt


def test_h56_modules_wired_and_free_of_external_urls():
    view = (STATIC_DIR / "3d/view.js").read_text(encoding="utf-8")
    for mod in ("props.js", "scenery.js", "avatar.js", "camera.js", "motion.js"):
        assert f"./{mod}" in view
    assert "createCourseView" in view and "dispose" in view
    props = (STATIC_DIR / "3d/props.js").read_text(encoding="utf-8")
    for t in ("palm", "rock", "lighthouse", "pier", "wreck", "chest", "bar", "duck", "monkey_statue_5", "gate", "Zum Laufenden Fass"):
        assert t in props, t
    assert "createProps" in props and "instanced" in props and "InstancedMesh" in props
    scenery = (STATIC_DIR / "3d/scenery.js").read_text(encoding="utf-8")
    assert "buildCourse" in scenery and "theme.js" in scenery and "Intervall" in scenery
    motion = (STATIC_DIR / "3d/motion.js").read_text(encoding="utf-8")
    assert "course_progress_m" in motion and "createMotion" in motion


def test_ego_camera_hides_own_figure():
    """Ego-Ansicht: eigene Figur ausgeblendet, Kamera knapp davor und ohne Nachlauf (keine Figurteile im Bild)."""
    motion = (STATIC_DIR / "3d/motion.js").read_text(encoding="utf-8")
    assert "avatar.group.visible = camera.mode !== 'ego'" in motion
    camera = (STATIC_DIR / "3d/camera.js").read_text(encoding="utf-8")
    assert "EGO_AHEAD_M" in camera and "if (mode === 'ego') pos.copy(want)" in camera


def test_scene3d_fullscreen_keeps_stop_bar():
    """Vollbild der 3D-Ansicht blendet nur die Kopfzeile aus; die STOP-Leiste bleibt (kein Ausblenden von .stopbar)."""
    page = (STATIC_DIR / "pages/scene3d.js").read_text(encoding="utf-8")
    assert "startFullscreen(tools)" in page and "stopFullscreen()" in page and "requestFullscreen" in page
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    assert "body.s3d-full .top { display: none; }" in css
    assert not re.search(r"s3d-full[^{]*\.stop", css)


def test_quiet_alarms_have_no_sound_or_popup():
    """Stufe info: kein Ton, kein Blinken (nur critical füllt criticalKeys); Zustand unbekannt ohne Popup."""
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "if (crit) criticalKeys.add(" in app_js and "a.level === 'info' ? 'info'" in app_js
    assert "if (wasActive()) {" in app_js and "banner critical blink" in app_js and "banner warn" in app_js
    # ohne Training nicht verbunden = Normalzustand: kein Banner, nie rot (Entscheidung 03.12.2026)
    assert "ctx.snap.band_connect === 'on_start'" in app_js and "Laufband: verbindet beim Start" not in app_js
    obs = (STATIC_DIR / "observe.js").read_text(encoding="utf-8")
    assert "o.reason !== 'state_unknown'" in obs
