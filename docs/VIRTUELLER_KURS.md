# Virtueller Kurs „Klaus Island“

Optionale Funktion je Nutzer (Standard: aus). Vorbild ist Zwift: Watopia liegt auf realen Koordinaten im Meer, die
Aktivitäten erscheinen als „Virtual Run“. Hier läuft man auf dem Laufband eine **fiktive Insel** von genau 10,0 km
Umfang ab. Die FIT-Datei bekommt dazu GPS-Positionen, damit Garmin Connect und Strava eine Karte zeigen.

Auftrag: [auftraege/KURS_UND_BILDER.md](auftraege/KURS_UND_BILDER.md) (Teil A).

![Gelaufene Strecke auf der Inselskizze](img/kurs_iphone.png)

## Einschalten

**Einstellungen → Nutzer → Bearbeiten → „Virtueller Kurs“**: Haken setzen, optional den Startpunkt auf dem Kurs (Meter ab
Kursanfang) eintragen, speichern. Die Vorschau zeigt die Inselskizze (SVG aus den Koordinaten, es wird kein Kartendienst
aus dem Internet geladen). Im Profil (`users/<id>.json`):

```json
"virtual_course": {"enabled": false, "course": "klaus_island", "start_offset_m": 0}
```

Die Einstellung wird beim Trainingsstart in `summary.json` des Laufs übernommen (`virtual_course`). Dadurch gilt für
jeden Lauf der Stand zum Startzeitpunkt, auch wenn das Profil später geändert wird; „FIT-Datei erzeugen“ in der
Historie baut die Datei mit denselben Einstellungen neu.

## Was in der FIT-Datei steht

- `record`: `position_lat`/`position_long` (Semicircles). Position = Punkt bei **(Distanz + Startpunkt) mod 10 000 m**
  entlang des Kurses, linear zwischen den Kurspunkten interpoliert. Nach 10 km beginnt die nächste Runde
  (12,5 km ergeben dieselbe Position wie 2,5 km).
- `lap` und `session`: `start_position_*` und `end_position_*`.
- **`sub_sport = virtual_activity`**, unabhängig von `[fit] sub_sport`. Das ist Pflicht: Strava und Garmin zeigen die
  Aktivität dann als „Virtual Run“ bzw. „Virtuelles Laufen“. Ohne diese Kennzeichnung würde ein Lauf auf einer
  GPS-Strecke wie ein Outdoor-Lauf behandelt: Bestzeiten auf Segmenten, Outdoor-Bestleistungen und Rekorde würden
  durch Laufbandläufe auf einer erfundenen Strecke verfälscht (und die Positionen im Meer fielen auf).
- **Höhe** kommt weiter aus der Laufbandsteigung × Strecke (siehe [GARMIN.md](GARMIN.md)), **nicht** aus dem Kurs: Die
  Insel ist eine Wasserfläche auf Meereshöhe, das Höhenprofil ist das des Trainings. Das gilt auch im Modus „Insel steuert
  Steigung“ (H11b): Das Gelände bestimmt dort die Bandsteigung, **in die FIT-Datei geht aber immer die tatsächliche
  Bandsteigung**, nie das Geländeprofil oder ein GPX-Höhenprofil.
- Ohne die Option bleibt alles unverändert: `sub_sport = treadmill` (bzw. nach Konfiguration), keine Positionen.

> **3D-Strecken:** Wird ein Training mit einer 3D-Strecke gelaufen (Seite „Strecke 3D“), hat diese **Vorrang** vor der Option
> „Virtueller Kurs“: Die GPS-Spur folgt dann der gezeigten 3D-Position, siehe [3D.md](3D.md#h10--gps-für-3d-strecken).

## Der Kurs

Datei `src/myrun_training/courses/klaus_island.json` (`id`, `name`, `description`, `notice`, `fictional`, `length_m`,
`points: [[lat, lon], …]`; wird als Paketdaten mit installiert). 241 Punkte (240 plus Schlusspunkt gleich Startpunkt),
Haversine-Länge 10 000,0 m (±1 m, getestet). Die Form ist ein Kreis mit überlagerten Sinusanteilen (fester Seed), auf
10,0 km skaliert, ca. 3 km × 3 km groß. Erzeugt mit [`tools/make_klaus_island.py`](../tools/make_klaus_island.py)
(nur Standardbibliothek; mit denselben Parametern entsteht dieselbe Datei).

### Lage und Prüfergebnis

Westliches Mittelmeer, vor der **Westküste Sardiniens** innerhalb der **italienischen Hoheitsgewässer** (12 Seemeilen
≈ 22 km). Mittelpunkt **40,2000° N, 8,3301° O**. Abstand zur Küste: **ca. 9,5 km (nächster Kurspunkt) bis 12,5 km
(fernster)**; der Kurs liegt damit klar innerhalb der 22 km und weit über dem geforderten Mindestabstand von 3 km. Die
nächsten Inseln (z. B. Mal di Ventre, rund 25 km südlich) und alle Küsten sind weit entfernt; eine Überschneidung mit
realen Inseln besteht nicht, ebenso keine Nähe zu Zwift-Welten.

Prüfung offline mit [`tools/check_course_location.py`](../tools/check_course_location.py) (Pakete `global-land-mask`
und `timezonefinder`, nur für die Prüfung in einer eigenen venv, keine Projektabhängigkeit; ohne sie meldet das Skript
klar, was fehlt, Exit-Code 2). Ergebnis (29.11.2026, global-land-mask, timezonefinder 9.2.0):

```
Kurs klaus_island: 241 Punkte, Länge 10000.0 m
1. Wasser: 241 von 241 Punkten auf Wasser
2. Mindestabstand 3 km: kein Land im Umkreis aller Punkte
3. Küstenabstand (Ringe 0,5 km, 24 Richtungen): Mittelpunkt 40.2000, 8.3301: ~11 km; näheste Kurspunkte (jeder 6.): ~9.5 km
4. Zeitzone: {'Europe/Rome': 241} - alle Europe/Rome
Ergebnis: bestanden
```

- Punkt 2 prüft Ringe alle 0,5 km bis 3 km in 24 Richtungen um **jeden** Kurspunkt. Die Auflösung von
  global-land-mask beträgt rund 1 km; deshalb wurde der Kurs bewusst weit (rund 10 km) vor der Küste geplant, statt
  den Mindestabstand knapp auszureizen.
- Zeitzone: `Europe/Rome` entspricht der deutschen Zeit (MEZ/MESZ, Umstellung am selben Tag). Die Zeitstempel der
  FIT-Datei sind UTC; die lokale Zeit (`local_timestamp`) wird aus der Zeitzone des Pi gebildet und stimmt für
  Deutschland und den Kurs überein. Wäre der Kurs weiter westlich (ab ca. 8,05° O liegt das Meer laut
  timezonefinder in einer Etc/GMT-Zone), würde Garmin eine andere Ortszeit anzeigen; der Kurs liegt über 20 km östlich
  dieser Grenze.

## Kurs als GPX (Strava „Route importieren“)

- Weboberfläche: **Einstellungen → Nutzer → Bearbeiten** → „Kurs als GPX“.
- API: `GET /api/courses`, `GET /api/courses/klaus_island` (mit Punkten), `GET /api/courses/klaus_island.gpx`.
- CLI: `myrun-training courses list` und `myrun-training courses export klaus_island -o klaus_island.gpx`.

Die GPX-Datei (Version 1.1) enthält einen Track `<trk>` mit Namen und Beschreibung „fiktiver Kurs“.

### In Strava als Route importieren und eigene Segmente

Strava → Routen → „Route erstellen“ bzw. „Route importieren“ (Weboberfläche, je nach Version unter „Meine Routen“ →
Hochladen) → GPX-Datei wählen. Strava zeigt die Strecke im Wasser; für die Route macht das nichts. Ein **eigenes
Segment** lässt sich nur aus einer vorhandenen Aktivität auf der Karte anlegen. Da Läufe mit `virtual_activity` keine
Segmentwertung erhalten, ist das hier nur eine Spielerei (z. B. Teilstück des Kurses als Orientierungsmarke), keine
Bestenliste.

## Grenzen

- Die Insel gibt es nicht; die Koordinaten liegen auf offenem Wasser. Der Kurs ist fiktiv (Hinweis in der Datei, der
  Oberfläche und der GPX-Beschreibung).
- Die Position hängt nur von der Strecke ab, nicht von Tempo oder Steigung. Der Pi-Dienst fragt nichts bei Garmin oder
  Strava ab, die Option betrifft nur die erzeugte FIT-Datei (und Anzeige in der Historie).
- Weitere Kurse: JSON-Datei mit gleichem Aufbau unter `src/myrun_training/courses/` ablegen (Kennung aus a–z, 0–9, `_`).
