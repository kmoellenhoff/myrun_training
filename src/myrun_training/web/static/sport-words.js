// Texte für bekannte Sportarten; unbekannte Sportart wird neutral bezeichnet.
export function sportWords(sport) {
  if (sport === 'bike') return {
    best: 'Beste Fahrt', last: 'Letzte Fahrt', covered: 'gefahren', ghost: 'Geist',
    companions: 'Mitfahrer', continue: 'Weiterfahren', saved: 'Die Fahrt',
    history: 'Fahrt in der Historie ansehen',
  };
  if (sport === 'run') return {
    best: 'Bester Lauf', last: 'Letzter Lauf', covered: 'gelaufen', ghost: 'Geister-Läufer',
    companions: 'Mitläufer', continue: 'Weiter laufen', saved: 'Der Lauf',
    history: 'Lauf in der Historie ansehen',
  };
  return {
    best: 'Beste Einheit', last: 'Letzte Einheit', covered: 'zurückgelegt', ghost: 'Geist',
    companions: 'Begleiter', continue: 'Weiter', saved: 'Das Training',
    history: 'Training in der Historie ansehen',
  };
}

// Nur Anzeigetexte der Sprüche; die Ereignislogik bleibt unverändert.
const BIKE_BANTER = [
  ['ruhig einlaufen', 'ruhig einfahren'],
  ['wird gelaufen', 'wird gefahren'],
  ['Gut gelaufen', 'Gut gefahren'],
  ['km gelaufen', 'km gefahren'],
  ['schöner Lauf', 'schöne Fahrt'],
  ['sauber gelaufen', 'sauber gefahren'],
  ['Läufer', 'Radfahrer'],
  ['und lauf!', 'und fahr!'],
  ['Lauf zu Ende', 'Fahr zu Ende'],
  ['läufst du', 'fährst du'],
  ['feiner Lauf', 'feine Fahrt'],
  ['Langsam auslaufen', 'Langsam ausfahren'],
  ['Das Band läuft wieder', 'Die Fahrt geht wieder los'],
  ['locker anlaufen', 'locker anfahren'],
  ['Einlauf ins Stadion', 'Einfahrt ins Stadion'],
  ['läuft der Held des Tages ein', 'fährt der Held des Tages ein'],
  ['fürs Weiterlaufen', 'fürs Weiterfahren'],
  ['läuft es sich prächtig', 'fährt es sich prächtig'],
  ['Laufschritt', 'Tritt'],
  ['Laufstrecke', 'Fahrstrecke'],
  ['Lauftakt', 'Tritt'],
];

export function bikeBanter(text) {
  return BIKE_BANTER.reduce((result, [from, to]) => result.replaceAll(from, to), text);
}

// Platzhalter für die Spruchzeile, bevor eine Nachricht vorliegt.
export function banterPlaceholder(sport) {
  if (sport === 'bike') return 'Sprüche erscheinen beim Fahren.';
  if (sport === 'run') return 'Sprüche erscheinen beim Laufen.';
  return 'Sprüche erscheinen beim Training.';
}
