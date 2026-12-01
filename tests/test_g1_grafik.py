# SPDX-License-Identifier: EUPL-1.2
"""G1 (Grafik Stufe 1): vendorte three.js-Addons, Nachbearbeitung je Qualitätsstufe, keine Netz-/Internetzugriffe. Statische Prüfungen."""

import re

from myrun_training.web.app import STATIC_DIR

THREE = STATIC_DIR / "vendor/three"
ADDONS = ["postprocessing/EffectComposer.js", "postprocessing/Pass.js", "postprocessing/RenderPass.js", "postprocessing/ShaderPass.js",
          "postprocessing/MaskPass.js", "postprocessing/UnrealBloomPass.js", "postprocessing/OutputPass.js",
          "shaders/CopyShader.js", "shaders/LuminosityHighPassShader.js", "shaders/OutputShader.js", "shaders/FXAAShader.js",
          "objects/Sky.js", "objects/Water.js"]


def _read(p):
    return p.read_text(encoding="utf-8")


def test_addons_vendored_locally_without_external_urls():
    assert "MIT License" in _read(THREE / "LICENSE")
    for name in ADDONS:
        txt = _read(THREE / name)
        assert not re.search(r"https?://", txt), name
        # Importe zeigen auf das lokale Modul, nie auf den Modulnamen „three“ (keine Import-Map, keine CDN)
        assert "from 'three'" not in txt and 'from "three"' not in txt, name
        for imp in re.findall(r"from '(\.[^']+)'", txt):
            assert (THREE / name).parent.joinpath(imp).resolve().is_file(), (name, imp)


def test_quality_levels_define_passes():
    q = _read(STATIC_DIR / "3d/quality.js")
    # niedrig: ohne Composer (direkt, Tone Mapping des Renderers); mittel: Composer + Bloom (halbe Auflösung); hoch: alles
    low, mid, high = (re.search(rf"{n}: \{{.*?post: (\{{[^}}]*\}})", q, re.S).group(1) for n in ("niedrig", "mittel", "hoch"))
    assert "composer: false" in low and "fxaa: false" in low and "bloom: 0," in low and "env: false" in low and "water: 'basic'" in low
    assert "composer: true" in mid and "fxaa: false" in mid and "bloom: 0.25" in mid and "env: true" in mid and "water: 'normal'" in mid
    assert "composer: true" in high and "fxaa: true" in high and "bloom: 1," in high and "water: 'reflect'" in high and "env: true" in high


def test_engine_uses_postfx_and_resizes_composer():
    eng = _read(STATIC_DIR / "3d/engine.js")
    assert "createPostFx" in eng and "post.render(dt)" in eng and "post.setSize(" in eng and "post.setQuality(settings.post)" in eng
    assert "post.dispose()" in eng and "post.renderTo(" in eng
    fx = _read(STATIC_DIR / "3d/postfx.js")
    for token in ("ACESFilmicToneMapping", "EffectComposer", "RenderPass", "UnrealBloomPass", "OutputPass", "FXAAShader", "composer.setPixelRatio", "bloom.enabled"):
        assert token in fx, token
    # Reihenfolge: Rendern, Bloom, Tone Mapping/sRGB, Feinschliff, FXAA
    assert "renderer.render(scene, camera)" in fx and "post.composer !== false" in fx
    order = [fx.index(f"composer.addPass({n})") for n in ("renderPass", "bloom", "output", "grade", "fxaa")]
    assert order == sorted(order)


def test_every_theme_has_a_look_and_glow_is_hdr():
    theme = _read(STATIC_DIR / "3d/theme.js")
    assert len(re.findall(r"look: Object\.freeze\(\{ exposure: [\d.]+, bloom:", theme)) == 5
    for name in ("props", "volcano_props", "nebel_props", "lagoon_props", "stadium_props"):
        assert "color: new THREE.Color(3, 3, 3)" in _read(STATIC_DIR / f"3d/{name}.js"), name
    scenery = _read(STATIC_DIR / "3d/scenery.js")
    assert "PMREMGenerator" in scenery and "Water(" in scenery and "engine.post?.setLook(th.look)" in scenery


def test_new_modules_are_display_only():
    for name in ("postfx.js", "watertex.js", "scenery.js", "engine.js", "quality.js"):
        txt = _read(STATIC_DIR / f"3d/{name}")
        assert "api." not in txt and "fetch(" not in txt and "WebSocket" not in txt, name
        assert not re.search(r"https?://", txt), name
