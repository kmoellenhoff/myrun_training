import { test } from 'node:test';
import assert from 'node:assert/strict';
import { sportWords, bikeBanter, banterPlaceholder } from '../src/myrun_training/web/static/sport-words.js';
import { coverageText } from '../src/myrun_training/web/static/3d/treasure.js';

test('Sportwörter unterscheiden Rad, Laufen und unbekannte Sportart', () => {
  assert.equal(sportWords('bike').companions, 'Mitfahrer');
  assert.equal(sportWords('run').companions, 'Mitläufer');
  assert.equal(sportWords('bike').best, 'Beste Fahrt');
  assert.equal(sportWords('bike').last, 'Letzte Fahrt');
  assert.equal(sportWords('bike').continue, 'Weiterfahren');
  assert.equal(sportWords('run').best, 'Bester Lauf');
  assert.equal(sportWords('run').continue, 'Weiter laufen');
  assert.equal(sportWords().saved, 'Das Training');
});

test('Schatzkarte bezeichnet zurückgelegte Wege nach Sportart', () => {
  assert.equal(coverageText({ coverage_pct: 12.5 }, 'bike'), '12,5 % des Wegenetzes gefahren');
  assert.equal(coverageText({ coverage_pct: 12.5 }), '12,5 % des Wegenetzes gelaufen');
});

test('Rad-Sprüche ersetzen feste Laufwörter und bewahren Groß- und Kleinschreibung', () => {
  assert.equal(bikeBanter('Gut gelaufen! 5 km gelaufen. Respekt, Läufer.'), 'Gut gefahren! 5 km gefahren. Respekt, Radfahrer.');
  assert.equal(bikeBanter('Langsam auslaufen und kräftig dehnen, Matrose.'), 'Langsam ausfahren und kräftig dehnen, Matrose.');
  assert.equal(bikeBanter('Der Horizont läuft nicht weg.'), 'Der Horizont läuft nicht weg.');
});

test('Spruch-Platzhalter folgt der Sportart und ist bei unbekannter Sportart neutral', () => {
  assert.equal(banterPlaceholder('bike'), 'Sprüche erscheinen beim Fahren.');
  assert.equal(banterPlaceholder('run'), 'Sprüche erscheinen beim Laufen.');
  assert.equal(banterPlaceholder(null), 'Sprüche erscheinen beim Training.');
  assert.equal(banterPlaceholder(undefined), 'Sprüche erscheinen beim Training.');
});
