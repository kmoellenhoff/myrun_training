// VORÜBERGEHEND (Entwicklung) – wird entfernt: reine Logik des Simulator-Schalters.
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.document = { createElement: () => ({}) };
const src = await import('node:fs').then((fs) => fs.readFileSync(new URL('../src/myrun_training/web/static/pages/devsim_panel.js', import.meta.url), 'utf8'));

test('Rückfragetexte und Moduswahl stehen im Quelltext', () => {
  assert.match(src, /Auf den Simulator umschalten\?/);
  assert.match(src, /Auf das echte Laufband umschalten\?/);
  assert.match(src, /POLL_MS = 1000/);
  assert.match(src, /POLL_MAX_MS = 60000/);
  assert.match(src, /Ohne systemd bitte manuell neu starten/);
  assert.match(src, /per --sim erzwungen \(systemd-Override\)/);
});
