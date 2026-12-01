# SPDX-License-Identifier: EUPL-1.2
"""X4: Geisterfigur und Schild bei verschiedenen Kameraabständen."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest


def test_ghost_scaling_in_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    static = Path(__file__).resolve().parents[1] / "src/myrun_training/web/static"
    for name in ("3d/ghost.js", "3d/avatar.js", "3d/engine.js", "3d/noise.js", "3d/quality.js",
                 "vendor/three/three.module.min.js"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(static / name, target)
    (tmp_path / "package.json").write_text(json.dumps({"type": "module"}), encoding="utf-8")
    script = r"""
import assert from 'node:assert/strict';
import { THREE } from './3d/engine.js';
import { createGhost } from './3d/ghost.js';
globalThis.document = { createElement: () => ({ getContext: () => ({
  clearRect() {}, beginPath() {}, roundRect() {}, rect() {}, fill() {}, stroke() {}, fillText() {}
}) }) };
const engine = { scene: new THREE.Scene(), camera: new THREE.PerspectiveCamera() };
const ghost = createGhost(engine);
const path = { routed: false, closed: false, length: 1000,
  posAt: (d, out) => out.set(0, 0, d), tanAt: (d, out) => out.set(0, 0, 1) };
ghost.update({state: 'running', ghost: {gap_m: -10}, scene3d: {ghost_progress_m: 10}}, path);
const sign = ghost.group.children.find(child => child.isSprite);
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-8, `${a} != ${b}`);
for (const distance of [10, 14, 34, 54, 94, 200]) {
  engine.camera.position.set(0, 0, 10 + distance);
  ghost.tick(0, path);
  const scale = 1 + 1.5 * Math.min(1, Math.max(0, (distance - 14) / 80));
  const k = Math.min(7, Math.max(1, distance / 14));
  near(ghost.group.scale.x, scale);
  near(sign.scale.x * scale, 2.6 * k);
  near(sign.scale.y * scale, 0.65 * k);
  assert.ok(sign.position.y * scale - sign.scale.y * scale / 2 >= 2.1 * scale - 1e-8);
  if (distance <= 14) near(sign.position.y, 2.55);
  near(ghost.group.position.z, 10);
  assert.equal(ghost.group.visible, true);
}
ghost.update({state: 'idle'}, path);
ghost.tick(0, path);
assert.equal(ghost.group.visible, false);
ghost.dispose();
assert.equal(engine.scene.children.length, 0);
"""
    (tmp_path / "check.mjs").write_text(script, encoding="utf-8")
    result = subprocess.run([node, str(tmp_path / "check.mjs")], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
