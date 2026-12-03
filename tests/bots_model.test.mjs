import test from 'node:test';
import assert from 'node:assert/strict';
import {
  LEVELS, NAME_LISTS, FORBIDDEN_NAME_PARTS, botPlan, botGap, botRatio, roamDistance, createRoamWalk, gapText,
  namesFor, themeKeyFor, nearEdges, createFpsGuard, effectiveLevel, botCount,
} from '../src/myrun_training/web/static/3d/bots_model.js';

test('Anzahl je Stufe', () => {
  for (const [lv, n] of Object.entries({ off: 0, few: 3, medium: 6, many: 12 })) {
    assert.equal(botPlan(lv, 'x', 'classic').length, n, lv);
    assert.equal(botCount(lv), n);
  }
  assert.equal(botPlan('quatsch', 'x').length, 0);
  assert.equal(botPlan('many', 'x').filter((b) => b.kind === 'follow').length, LEVELS.many.follow);
});

test('deterministisch aus dem Seed', () => {
  assert.deepEqual(botPlan('many', 'load-1', 'runner', 'tropical'), botPlan('many', 'load-1', 'runner', 'tropical'));
  assert.notDeepEqual(botPlan('many', 'load-1'), botPlan('many', 'load-2'));
});

test('Tempoverhältnis bleibt in factor ± 0,10; Reihenfolge schneller/gleich/langsamer', () => {
  for (const lv of ['few', 'many']) for (const seed of ['a', 'b', 'c']) {
    for (const bot of botPlan(lv, seed)) {
      for (let D = 0; D < 30000; D += 37) {
        const r = botRatio(bot, D);
        assert.ok(r >= bot.factor - 0.1 - 1e-9 && r <= bot.factor + 0.1 + 1e-9, `${bot.id} r=${r}`);
      }
    }
  }
  const few = botPlan('few', 's').filter((b) => b.kind === 'follow');
  assert.ok(few[0].factor > few[1].factor && few[1].factor > few[2].factor);
  assert.deepEqual(few.map((b) => b.start_m), [-10, 12, 25]);
});

test('botGap(0) = start_m und Gap ist die Ableitung des Verhältnisses', () => {
  for (const bot of botPlan('many', 'g')) {
    assert.ok(Math.abs(botGap(bot, 0) - bot.start_m) < 1e-9);
    const D = 1234, d = 0.01;
    const num = (botGap(bot, D + d) - botGap(bot, D - d)) / (2 * d);
    assert.ok(Math.abs(num - (botRatio(bot, D) - 1)) < 1e-4);
    assert.ok(roamDistance(bot, 0) >= 0 || bot.kind === 'follow');
  }
});

test('Namen: eigene Listen, keine Doppelungen, nichts Verbotenes', () => {
  for (const [key, list] of Object.entries(NAME_LISTS)) {
    assert.ok(list.length >= 14, key);
    assert.equal(new Set(list).size, list.length, `Doppelung in ${key}`);
    for (const n of list) for (const bad of FORBIDDEN_NAME_PARTS) assert.ok(!n.toLowerCase().includes(bad), `${n} enthält ${bad}`);
  }
  for (const word of ['guybrush', 'lechuck', 'elaine', 'stan', 'murray', 'toothrot', 'sparrow', 'silver', 'blaubär', 'hook']) assert.ok(FORBIDDEN_NAME_PARTS.includes(word));
  const all = Object.values(NAME_LISTS).flat();
  assert.equal(new Set(all).size, all.length, 'Namen über Listen hinweg eindeutig');
  for (const k of Object.keys(NAME_LISTS)) {
    const n = namesFor(k, 'seed', 12);
    assert.equal(new Set(n).size, 12);
    assert.deepEqual(n, namesFor(k, 'seed', 12));
  }
  const plan = botPlan('many', 'q', 'classic', 'volcano');
  assert.equal(new Set(plan.map((b) => b.name)).size, 12);
  assert.ok(plan.every((b) => NAME_LISTS.volcano.includes(b.name)));
});

test('Insel aus Kurs-ID', () => {
  assert.equal(themeKeyFor('klaus_island_follow'), 'tropical');
  assert.equal(themeKeyFor('vulkaninsel'), 'volcano');
  assert.equal(themeKeyFor('lagunen_atoll_follow'), 'lagoon');
  assert.equal(themeKeyFor('nebelinsel'), 'nebel');
  assert.equal(themeKeyFor('track_400'), 'stadium');
  assert.equal(themeKeyFor('irgendwas'), 'default');
  assert.equal(themeKeyFor(null), 'default');
});

// gerichteter Ring A→B→C→A, Abzweig C→D (Sackgasse), Fähr-Kante B→F
function fakeNet() {
  const E = (id, from, to, data = {}) => [id, { id, from, to, len: 100, data }];
  const edges = new Map([E('ab', 'A', 'B'), E('bc', 'B', 'C'), E('ca', 'C', 'A'), E('cd', 'C', 'D'), E('bf', 'B', 'F', { ferry: true })]);
  const out = new Map([['A', ['ab']], ['B', ['bc', 'bf']], ['C', ['ca', 'cd']], ['D', []], ['F', []]]);
  return { edges, out };
}
test('Zufallsweg: meidet Fähre, stetig, Neustart bei Sackgasse', () => {
  const net = fakeNet();
  let restarts = 0;
  for (const seed of ['s1', 's2', 's3', 's4']) {
    const w = createRoamWalk(net, seed), w2 = createRoamWalk(net, seed);
    let prev = null;
    for (let u = 0; u < 20000; u += 1) {
      const a = w.at(u);
      assert.notEqual(a.edge_id, 'bf');
      assert.deepEqual(a, w2.at(u));
      assert.ok(a.offset >= 0 && a.offset <= 100);
      if (a.restarted) restarts++;
      if (prev && !a.restarted) {
        if (a.edge_id === prev.edge_id) assert.ok(Math.abs(a.offset - prev.offset - 1) < 1e-6);
        else { assert.ok(a.offset < 2); assert.ok(prev.offset > 98); assert.ok(net.out.get(net.edges.get(prev.edge_id).to).includes(a.edge_id)); }
      }
      prev = a;
    }
    assert.ok(w.segmentCount < 10, 'alte Segmente werden verworfen');
  }
  assert.ok(restarts > 0, 'Sackgasse führt zum Neustart');
});

test('gapText', () => {
  assert.equal(gapText(12.4), '+12 m');
  assert.equal(gapText(-8), '−8 m');
  assert.equal(gapText(0.3), 'gleichauf');
  assert.equal(gapText(1500), '+1,5 km');
});

test('Leistungsschutz: Entscheidungslogik', () => {
  const g = createFpsGuard({ lowFps: 24, holdS: 8 });
  g.observe('many', 'L1');
  assert.equal(g.sample(0, 20, 12), false);
  assert.equal(g.sample(7, 20, 12), false);
  assert.equal(g.sample(8.1, 20, 12), true);
  assert.ok(g.reduced);
  assert.equal(effectiveLevel('many', g.reduced), 'few');
  assert.equal(effectiveLevel('few', true), 'few');
  assert.equal(effectiveLevel('off', true), 'off');
  g.observe('many', 'L1'); assert.ok(g.reduced, 'gleiche Stufe und Training: bleibt reduziert');
  g.observe('medium', 'L1'); assert.ok(!g.reduced, 'neue Stufe hebt auf');
  // kurze Einbrüche, Qualitätswechsel und wenige Bots lösen nichts aus
  assert.equal(g.sample(100, 20, 6), false);
  assert.equal(g.sample(105, 30, 6), false);
  assert.equal(g.sample(106, 20, 6), false);
  g.noteQualityChange();
  assert.equal(g.sample(112, 20, 6), false, 'Wartezeit nach Qualitätswechsel');
  assert.equal(g.sample(120.5, 20, 6), true);
  g.observe('many', 'L2'); assert.ok(!g.reduced, 'neues Training hebt auf');
  assert.equal(createFpsGuard().sample(0, 5, 3), false, 'bei 3 Bots nie');
  assert.equal(createFpsGuard().sample(0, 0, 12), false, 'unbekannte Bildrate ignorieren');
});

test('Streuner starten nahe dem angegebenen Bereich', () => {
  const net = fakeNet();
  const near = nearEdges(net, 'ab', 150);
  assert.ok(near.includes('ab') && near.includes('bc') && !near.includes('cd'));
  for (const seed of ['a', 'b', 'c', 'd']) assert.ok(near.includes(createRoamWalk(net, seed, { near }).at(0).edge_id));
});

test('Streuner wenden an Kreuzungen nicht still auf die Gegenkante', () => {
  const edges = new Map([
    ['ab', { id: 'ab', from: 'a', to: 'b', len: 100 }],
    ['ab~r', { id: 'ab~r', from: 'b', to: 'a', len: 100, data: { reverse_of: 'ab' } }],
    ['bc', { id: 'bc', from: 'b', to: 'c', len: 100 }],
    ['ad', { id: 'ad', from: 'a', to: 'd', len: 100 }],
  ]);
  const net = { edges, out: new Map([['b', ['ab~r', 'bc']], ['a', ['ab', 'ad']]]) };
  for (let i = 0; i < 30; i++) {
    const walk = createRoamWalk(net, String(i), { near: ['ab'] });
    assert.equal(walk.at(101).edge_id, 'bc');
    const back = createRoamWalk(net, String(i), { near: ['ab~r'] });
    assert.equal(back.at(101).edge_id, 'ad');
  }
});
