import { strict as assert } from 'node:assert';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
const source = await readFile(new URL('../src/myrun_training/web/static/navigation-menu.js', import.meta.url), 'utf8');
const { navigationMenu, navigationRoute } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

test('Leerlauf zeigt Training und Historie, geladen zusätzlich Live und 3D', () => {
  for (const state of [undefined, '', 'idle']) {
    assert.deepEqual(navigationMenu(state, false).primary, ['start', 'historie']);
  }
  assert.deepEqual(navigationMenu('ready', false).primary, ['start', 'live', '3d', 'historie']);
  assert.deepEqual(navigationMenu('ready', false).more, ['bibliothek', 'kalender', 'karte', 'einstellungen']);
});
test('Aktives Training zeigt Live und 3D und verschiebt Training und Historie in Mehr', () => {
  const menu = navigationMenu('running', true);
  assert.deepEqual(menu.primary, ['live', '3d']);
  assert.deepEqual(menu.more, ['start', 'historie', 'bibliothek', 'kalender', 'karte', 'einstellungen']);
});
test('Editor markiert Bibliothek, andere Routen bleiben unverändert', () => {
  assert.equal(navigationRoute('editor'), 'bibliothek');
  assert.equal(navigationRoute('einstellungen'), 'einstellungen');
});
