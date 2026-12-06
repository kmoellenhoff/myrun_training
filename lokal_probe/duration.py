import re

def parse_duration_s(text: str) -> int:
    if not isinstance(text, str):
        raise TypeError
    
    text = text.strip()
    if not text:
        raise ValueError
    
    # Versuche Uhrform (m:ss oder h:mm:ss)
    match = re.match(r'^(\d+):(\d{2})(?::(\d{2}))?$', text)
    if match:
        hours = int(match.group(1))
        minutes = int(match.group(2))
        seconds = int(match.group(3)) if match.group(3) else 0
        if not (0 <= minutes <= 59 and 0 <= seconds <= 59):
            raise ValueError
        return hours * 3600 + minutes * 60 + seconds
    
    # Versuche Einheitenform (h, m, s)
    units = {'h': 3600, 'm': 60, 's': 1}
    total_seconds = 0
    used_units = set()
    
    # Finde alle Einheiten und ihre Werte
    pattern = r'(\d+)([hHmMsS])'
    matches = re.findall(pattern, text)
    
    if not matches:
        # Versuche reine Ganzzahl
        try:
            return int(text)
        except ValueError:
            raise ValueError
    
    # Überprüfe Reihenfolge und Duplikate
    last_unit = None
    for num_str, unit in matches:
        unit = unit.lower()
        if unit in used_units:
            raise ValueError
        if last_unit and units[unit] > units[last_unit]:
            raise ValueError
        last_unit = unit
        used_units.add(unit)
        total_seconds += int(num_str) * units[unit]
    
    # Prüfe, ob mindestens eine Einheit vorhanden ist
    if not used_units:
        raise ValueError
    
    return total_seconds
