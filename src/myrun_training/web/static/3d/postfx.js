// G1: Nachbearbeitung (EffectComposer aus den lokal abgelegten three.js-Addons, vendor/three/postprocessing/).
// Reihenfolge: RenderPass (HDR, Halbfloat) → Bloom (mittel/hoch) → OutputPass (ACES-Tone-Mapping + sRGB) → Feinschliff (hoch) → FXAA (hoch).
// Stufe „niedrig“ nutzt den Composer gar nicht: direkt rendern, Tone Mapping über renderer.toneMapping.
// Reine Darstellung, keine Netzkommunikation. Fehlt die Halbfloat-Unterstützung, rendert die Engine direkt (Tone Mapping des Renderers).
import * as THREE from '../vendor/three/three.module.min.js';
import { EffectComposer } from '../vendor/three/postprocessing/EffectComposer.js';
import { RenderPass } from '../vendor/three/postprocessing/RenderPass.js';
import { UnrealBloomPass } from '../vendor/three/postprocessing/UnrealBloomPass.js';
import { OutputPass } from '../vendor/three/postprocessing/OutputPass.js';
import { ShaderPass } from '../vendor/three/postprocessing/ShaderPass.js';
import { FXAAShader } from '../vendor/three/shaders/FXAAShader.js';

export const DEFAULT_LOOK = Object.freeze({ exposure: 1.0, bloom: Object.freeze({ strength: 0.35, radius: 0.5, threshold: 1.6, soft: 0.6 }) });

// Farbfeinschliff nur in „hoch“ (nach dem Tone Mapping, in sRGB): leichte Sättigung, Kontrast und Vignette.
const GradeShader = {
  name: 'GradeShader',
  uniforms: { tDiffuse: { value: null }, sat: { value: 1.18 }, contrast: { value: 1.05 }, vignette: { value: 0.3 } },
  vertexShader: 'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
  fragmentShader: `uniform sampler2D tDiffuse; uniform float sat; uniform float contrast; uniform float vignette; varying vec2 vUv;
    void main(){ vec4 c=texture2D(tDiffuse,vUv); vec3 col=c.rgb;
      col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,sat);
      col=(col-.5)*contrast+.5;
      vec2 q=vUv-.5; col*=1.-vignette*dot(q,q)*2.2;
      gl_FragColor=vec4(clamp(col,0.,1.),c.a); }`,
};

export function postFxSupported(renderer) {
  const ext = renderer.extensions;
  return ext.has('EXT_color_buffer_float') || ext.has('EXT_color_buffer_half_float');
}

export function createPostFx(renderer, scene, camera) {
  const supported = postFxSupported(renderer);
  const fx = { supported, passes: [], look: DEFAULT_LOOK };
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = DEFAULT_LOOK.exposure;
  if (!supported) {
    // Rückfall: direkt in den Canvas, Tone Mapping übernimmt der Renderer (kein FXAA, kein Bloom).
    fx.render = () => renderer.render(scene, camera);
    fx.setSize = () => {}; fx.setQuality = () => {}; fx.setLook = (look) => { renderer.toneMappingExposure = look.exposure ?? 1; };
    fx.renderTo = (target, cam) => { renderer.setRenderTarget(target); renderer.render(scene, cam); };
    fx.dispose = () => {};
    fx.enabledPasses = () => [];
    return fx;
  }

  const composer = new EffectComposer(renderer);
  const renderPass = new RenderPass(scene, camera);
  const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), DEFAULT_LOOK.bloom.strength, DEFAULT_LOOK.bloom.radius, DEFAULT_LOOK.bloom.threshold);
  const output = new OutputPass();
  const grade = new ShaderPass(GradeShader);
  grade.enabled = false;
  const fxaa = new ShaderPass(FXAAShader);
  let bloomScale = 1;
  const bloomSetSize = bloom.setSize.bind(bloom);
  bloom.setSize = (w, h) => bloomSetSize(Math.max(2, Math.round(w * bloomScale)), Math.max(2, Math.round(h * bloomScale)));
  bloom.enabled = false;
  composer.addPass(renderPass); composer.addPass(bloom); composer.addPass(output); composer.addPass(grade); composer.addPass(fxaa);
  fx.composer = composer; fx.bloom = bloom;

  let w = 1, h = 1, ratio = 1, active = true;
  function updateFxaa() { fxaa.material.uniforms.resolution.value.set(1 / (w * ratio), 1 / (h * ratio)); }
  fx.setSize = (width, height, pixelRatio) => {
    w = width; h = height; ratio = pixelRatio;
    if (!active) return;      // ohne Composer (niedrig) keine Zwischenpuffer anlegen
    composer.setPixelRatio(pixelRatio);
    composer.setSize(width, height);
    updateFxaa();
  };
  // post = QUALITY_SETTINGS[...].post
  fx.setQuality = (post) => {
    const wasActive = active;
    active = post.composer !== false;
    if (active && !wasActive) { composer.setPixelRatio(ratio); composer.setSize(w, h); updateFxaa(); }
    if (!active && wasActive) { composer.renderTarget1.setSize(1, 1); composer.renderTarget2.setSize(1, 1); }      // Speicher freigeben
    fxaa.enabled = !!post.fxaa;
    grade.enabled = !!post.grade;
    bloom.enabled = post.bloom > 0;
    const scale = post.bloom > 0 ? post.bloom : 1;
    if (scale !== bloomScale) { bloomScale = scale; if (active) bloom.setSize(w * ratio, h * ratio); }
  };
  // look = {exposure, bloom: {strength, radius, threshold, soft}} je Thema (theme.js)
  fx.setLook = (look = DEFAULT_LOOK) => {
    const b = { ...DEFAULT_LOOK.bloom, ...(look.bloom || {}) };
    fx.look = look;
    renderer.toneMappingExposure = look.exposure ?? DEFAULT_LOOK.exposure;
    bloom.strength = b.strength; bloom.radius = b.radius; bloom.threshold = b.threshold;
    bloom.highPassUniforms.luminosityThreshold.value = b.threshold;
    bloom.highPassUniforms.smoothWidth.value = b.soft;
  };
  fx.setLook(DEFAULT_LOOK);
  fx.enabledPasses = () => (!active ? [] : composer.passes.filter((p) => p.enabled).map((p) => (p === renderPass ? 'render' : p === bloom ? 'bloom' : p === output ? 'output' : p === grade ? 'grade' : 'fxaa')));
  fx.render = (dt) => { if (active) composer.render(dt); else renderer.render(scene, camera); };      // niedrig: direkt, Tone Mapping über den Renderer
  // Einmaliges Bild in ein Renderziel (Aktivitätsfotos): Szene in Halbfloat, danach Tone Mapping + sRGB, ohne Bloom und FXAA.
  fx.renderTo = (target, cam) => {
    const hdr = new THREE.WebGLRenderTarget(target.width, target.height, { type: THREE.HalfFloatType });
    try {
      renderer.setRenderTarget(hdr);
      renderer.clear();
      renderer.render(scene, cam);
      output.renderToScreen = false;
      output.render(renderer, target, hdr);
    } finally { hdr.dispose(); }
  };
  fx.dispose = () => {
    composer.renderTarget1.dispose(); composer.renderTarget2.dispose();
    bloom.dispose(); output.dispose(); fxaa.dispose(); renderPass.dispose?.(); composer.copyPass?.dispose?.();
  };
  return fx;
}
