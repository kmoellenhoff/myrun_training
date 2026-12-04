# Weboberfläche (Phase 3b)

Statisches Frontend ohne Build-Schritt in `src/myrun_training/web/static/` (ES-Module, Hash-Router,
Diagramme mit [uPlot](https://github.com/leeoniya/uPlot) lokal unter `vendor/uplot/`, MIT-Lizenz liegt bei).
Der Browser lädt seine Ressourcen vom Pi. Den Trainingskalender ruft der Pi bei Intervals.icu ab.
API: [WEB_API.md](WEB_API.md).

> **Nur im vertrauenswürdigen Heimnetz betreiben – es gibt keinen Zugriffsschutz.**
> Der Not-Stopp-Schlüssel ist die eigentliche Sicherung; ein Software-STOP ersetzt nie den physischen Stopp.

Start: `myrun-training serve --host 0.0.0.0 --port 8080` (Simulator: `--sim`), dann im Browser öffnen.

## Seiten

Im Menü stehen **Training** und **Historie**. **Live** und **Strecke 3D** erscheinen, sobald ein Training geladen ist oder läuft. Unter **⋮ Mehr** liegen **Bibliothek**, **Kalender**, **Inselkarte** und **Einstellungen**. Während eines aktiven Trainings stehen nur **Live**, **Strecke 3D** und **⋮ Mehr** direkt in der Leiste. Die übrigen Seiten bleiben über **Mehr** erreichbar. Eine dort ausgewählte Seite wird am Knopf markiert. Das Menü lässt sich mit der Tastatur bedienen und schließt bei Auswahl, Escape oder einem Klick daneben.

Auch auf dem Smartphone bleibt die Menüleiste einzeilig. Die STOP-Leiste bleibt auf jeder Seite sichtbar und bedienbar.

![Navigation am Desktop](img/navigation_desktop.png)
![Navigation am Smartphone](img/navigation_smartphone.png)

[Rückweg am Desktop](img/navigation_rueckweg_desktop.png) · [Rückweg am Smartphone](img/navigation_rueckweg_smartphone.png)

| Seite | Inhalt |
|---|---|
| **Training** (`#/start`) | Standardseite ohne Hash (außer ein Training läuft bereits, dann `#/live`). Geführter 5-Schritte-Startablauf (Nutzer → Sportart → Training → Gerät → Start, siehe [Ablauf eines Trainings](#ablauf-eines-trainings)); bei aktivem Training stattdessen „Training läuft“ mit Knöpfen „Zur 3D-Ansicht“ (`#/3d`) und „Live“ (`#/live`) |
| **Live** (`#/live`) | „Heute geplant“ vor dem Laden oder nach dem Ende eines Trainings; beim Laufen Tempo (km/h), Pace, Steigung, Restzeit im Intervall, Gesamt-Restdauer und nächste 2–3 Schritte, Distanz, Herzfrequenz, Profil mit Positionsmarke, Geist-Abstand, Pause/Fortsetzen, Überspringen, Tempo ±0,5, Steigung ±0,5 (Versatz), ERG-Schalter und Hinweise; beim Radfahren zusätzlich Leistung (W), Trittfrequenz (U/min), virtuelle Geschwindigkeit, Gang · Steigung und Rad-Bedienleiste (`bike-controls-ui.js`: ERG ↔ Steigung, Gang −/+, Ziel-Watt im freien Fahren) |
| **Strecke 3D** (`#/3d`) | Reine Anzeige ([3D.md](3D.md#h1--grundgerüst)): eigene Figur, Bots und Geist erscheinen je nach Sportart als Läufer oder Radfahrer (`3d/cyclist.js`, [3D.md](3D.md#radfahrerfigur-und-rad-ansicht)). Die STOP-Leiste bleibt sichtbar. Die Intervall-Kachel zeigt aktuellen Schritt, Gesamt-Restdauer und nächste Schritte (auf Smartphone quer kompakt); beim Radfahren stehen im HUD Leistung, Trittfrequenz, virtuelle Geschwindigkeit und Gang · Steigung, dazu in `.s3d-tools` die Rad-Bedienleiste. **Kreuzungen (H11):** Auf Klaus Island erscheint rund 200 m vor einer Kreuzung unten mittig eine Auswahl (Antippen oder Pfeiltasten ← ↑ →, [3D.md](3D.md#h11--wegenetz)). **H11b:** Vorab gewählte Route („Vorgabe“) und „Insel-Modus“ in der Werkzeugleiste ([3D.md](3D.md#h11b--route-vorab-wählen-wegenetz-bei-weg-folgt-band-insel-steuert-steigung)). **H12:** Durchscheinende Geistfigur mit Schild und Abstandsanzeige ([3D.md](3D.md#h12--geister-tempomacher)). **Bedienleiste und Minikarte:** halbtransparente HUD-Kacheln, nach 5 s ausblendende Werkzeugleiste, dynamische Statusanzeigen und runde Minikarte unten rechts ([3D.md](3D.md#bedienleiste-statusanzeigen-erg-knopf-und-minikarte)) |
| **Historie** (`#/historie`) | Läufe und Radfahrten je Nutzer (Sportart-Filter & -Badge, Garmin-/Strava-Upload-Status), Details mit Diagramm (beim Laufen Tempo Ist/Soll & Steigung; beim Radfahren Leistung, Trittfrequenz & Geschwindigkeit sowie `Ø Leistung`, `Max. Leistung`, `Ø Trittfrequenz` ohne Lauf-Pace), Runden, Alarme, **FIT-Download**, CSV-Download, Löschen; bei 3D-Kurs die gelaufene bzw. gefahrene Strecke auf der Inselskizze |
| **Kalender** (`#/kalender`) | Woche, Nutzer und Sportart (`Laufen`/`Rad`, übernimmt Nutzer-FTP) wählen, geplante Einheiten aus Intervals.icu anzeigen, direkt prüfen, laden und starten; optional in die Bibliothek übernehmen |
| **Bibliothek** (`#/bibliothek`) | Liste mit Sportart-Filter (`Alle` / `Laufen` / `Rad`), Import von ZWO, FIT-Workouts und MyRun-JSON mit Sportartwahl und Warnungen, ZWO-Export, Löschen, Schätzung für einen Nutzer; Zugang zum **Editor** (`#/editor`) |
| **Inselkarte** (`#/karte`) | Schatzkarte je Nutzer (nach Sportart wählbar, Standard Laufen, `?sport=bike` für Rad: bisher befahrene/gelaufene Wege, Abdeckung, Truhen), Abzeichen sowie Insel- und Archipel-Übersicht |
| **Einstellungen** (`#/einstellungen/nutzer`, `#/einstellungen/geraete`) | Zwei Reiter (`pages/settings.js`): **Nutzer** (`pages/users.js`: anlegen/bearbeiten, Referenz-Paces, Rad-Profilfelder **FTP**, **Gewicht**, persönliche Grenzen, Maximalpuls, Läuferfigur, Anzeige-Optionen, **HF-Gurt koppeln**, **Garmin Connect**, **Strava**, **Virtueller Kurs**, siehe [VIRTUELLER_KURS.md](VIRTUELLER_KURS.md)) und **Geräte** (`pages/treadmill.js` für Laufband verbinden/trennen/Fehlerspeicher/Ereignisse, `pages/trainer_panel.js` für **Rolle (Indoor Cycling)** suchen/merken/verbinden/trennen/vergessen/Messwerte sowie **Software-Update**) |
| **Editor** (`#/editor`) | Erreichbar über Bibliothek oder „Sonstiges“ im Startablauf: Blöcke und Segmente anlegen, verschieben, löschen; Wiederholungsblöcke; Dauer (mm:ss) oder Distanz (m); Tempo als % der Pace, km/h oder „halten“ (mit Rampe); Steigung; Vorschau mit Fehlermeldung an der Stelle; Speichern |

**Standardseite und Weiterleitungen (`start-flow.js`, `app.js`):** Ohne Hash öffnet die App `#/start` (bei bereits aktivem
Training `#/live`). Alte Links leiten automatisch weiter (Query- und Suchparameter bleiben erhalten): `#/training` → `#/start`
(das frühere `pages/training.js` wurde entfernt und vollständig durch `pages/start.js` ersetzt),
`#/nutzer` → `#/einstellungen/nutzer`, `#/laufband` → `#/einstellungen/geraete`.

Die Menüflächen sind mindestens 48 px hoch. In der 3D-Ansicht im Smartphone-Querformat ist die Leiste kompakter. Die Navigation bleibt ohne horizontale Scrollleiste erreichbar.

## App-Symbol

Eigenes Motiv „Insel-Band“ (Insel mit Palme im Sonnenuntergang, oranges Laufband als Weg um die Insel; Entscheidung des
Nutzers 01.12.2026, überall verwendet): `static/icons/icon.svg` (Quelle, abgerundet) und `icon-full.svg` (randlos für
iOS und „maskable“), daraus PNGs 32/192/512, `apple-touch-icon.png` (180), `icon-maskable-512.png` und `static/favicon.ico`.
`manifest.json` macht die Oberfläche auf dem Handy als Web-App installierbar („Zum Startbildschirm hinzufügen“, Name
„myrun“, startet auf „Live“). Kopfzeile zeigt das Symbol neben „myrun“. Für Strava/Readme: `docs/img/app-icon-512.png`.

## Automatisch zur 3D-Ansicht (Nutzereinstellung)

Profilfeld `auto_3d_on_start` (**Einstellungen → Nutzer**, Abschnitt „Anzeige“, Standard aus; `auto-3d.js`, eingebunden in `app.js`). Der Snapshot
liefert `user.auto_3d_on_start`. Beim Übergang bereit/Start → läuft, den dieser Browser miterlebt (auch Start an der Konsole), wechselt
die Oberfläche einmal je Training (`load_id`) zu `#/3d` – nur wenn `scene3d` im Snapshot vorhanden ist (Training mit 3D-Kurs) und
gerade `#/live` oder `#/start` (bzw. nach Weiterleitung von `#/training`) offen ist. Kein Wechsel nach Pause/Weiter, nach Neuladen mitten im Lauf, aus anderen Seiten
(Editor, Einstellungen, Historie, Kalender, Bibliothek, Inselkarte) oder wenn die 3D-Ansicht schon offen ist; es wird auch nicht
nachgeholt. Reine Anzeige, die STOP-Leiste bleibt. Test: `tests/auto3d.test.mjs`, `tests/test_auto3d.py`.

## Strecke ablaufen

Startablauf (`#/start`, Schritt 3 **Training**): Wahl **„Freies Training“** („Strecke ablaufen“, `course-walk-launch.js`, nutzt `course-choice-ui.js` mit
`courseWalk` und der Geist-Auswahl). Schritt 4 (**Gerät**) lädt das Training und verbindet das Laufband (`POST /api/training/connect`); Schritt 5 (**Start**) zeigt Häkchen „Das Band ist frei …“ und Knopf **„START“** (`api.start`, danach direkt `#/3d` bzw. `#/live`; Start bleibt auch auf der Live-Seite möglich; die Konsole ignoriert die Starttaste im Fernsteuer-Modus), in der Pause **„Weiter“** (`api.resume`, kein
Wiederherstellen des Tempos) und „Training beenden“. Live-Seite (Abschnitt „Strecke ablaufen“ in `pages/live.js`): Hinweis „Strecke
ablaufen: mit „Start“ das Band starten. Tempo per App oder Konsole, Steigung aus dem Gelände.“, Tempo ±5 % über das große + / − (`plus-minus-ui.js`, `api.setWalkSpeed({delta_pct})`, siehe unten) und Schnellwahl 10/12/15 km/h mit Pace (`walk-speed-ui.js`, `api.setWalkSpeed`;
in der 3D-Ansicht als einklappbare Tafel (Knopf „Tempo“; sie steht links neben der +/−-Spalte über der Minikarte, verdeckt weder Kreuzungsauswahl noch HUD noch die Mitte des Wegs; Block „Strecke ablaufen“ von `pages/scene3d.js`); über der wirksamen Grenze deaktiviert mit Hinweis), kein Überspringen, „Pause (STOP)“, statt der Restdistanz „offen“ (auch in der 3D-Einblendung), in der Pause „Training beenden“ mit Rückfrage
(`api.finish`). Bilder: `img/strecke_ablaufen_*.png`. Details: [BEDIENUNG.md](BEDIENUNG.md), [ENGINE.md](ENGINE.md).
Pace (min/km) steht neben Tempo und Ø-Tempo in Live-Seite, 3D-Einblendung (Pace-Kachel), Historie, Einstellungen → Geräte, Beobachten und Übersicht.
Screenshots: `img/strecke_ablaufen_tempo*.png`.
STOP / Pause (01.12.2026): Screenshots `img/stop_pause_*.png` (Lauf, Pause mit „Fortsetzen“, Rückfrage „Training beenden“, Ende, ERG aus mit gekappter Konsolen-Tempo, Strecke ablaufen live und in 3D mit ausklappbarer Tempo-Tafel neben der Kreuzungsauswahl).

## Workout-Schritte und Restdauer

Auf der **Live-Seite** (`stepbox` in `pages/live.js`) und in der **3D-Ansicht** (Intervall-Kachel in `3d/hud.js`)
erscheinen während eines Workouts der aktuelle Schritt (Name, Restdauer bzw. Rest-m, Fortschritt), die
**Gesamt-Restdauer** (`noch mm:ss` bei reinen Zeit-Workouts, `noch X,X km` bzw. `noch X m` bei reinen
Distanz-Workouts, `noch ca. mm:ss` bei gemischten Workouts mit offenen Distanzschritten) sowie die nächsten
2–3 Schritte (Name inkl. Wiederholung, Dauer/Distanz, Tempo/Pace und Steigung laut Plan). Auf dem Smartphone
im Querformat zeigt die 3D-Ansicht kompakt nur den nächsten Schritt. Bei „Strecke ablaufen“ werden
Gesamt-Restdauer und Schrittvorschau ausgeblendet. Beide Ansichten nutzen die gemeinsame Formatierung in
`workout-steps.js` (reine Anzeige, keine Befehle ans Laufband). Screenshots:
[Live](img/workout_rest_live.png), [3D Desktop](img/workout_rest_3d_desktop.png),
[3D Smartphone quer](img/workout_rest_3d_phone.png).

## Herzfrequenz

- **Koppeln**: **Einstellungen → Nutzer → Bearbeiten** → „HF-Gurt koppeln“ → Suche (ca. 10 s, Gurt vorher anlegen/befeuchten) → „Auswählen“.
  Danach steht „hinterlegt“ am Profil. „Entfernen“ löscht die Kopplung. Während eines Trainings sucht der Pi nicht
  (Meldung „Während eines Trainings wird nicht nach HF-Gurten gesucht …“).
- **Live**: Kachel „Herzfrequenz“ mit Wert, Zone (Farbe **und** Text, z. B. „Zone 2 · 60–70 %“) und Status
  („Gurt wird verbunden …“, „Gurt getrennt – verbinde neu …“, „kein Gurt verbunden“). Ohne Maximalpuls keine Zone.
- **Historie**: HF-Linie im Diagramm, Ø/Max. HF und Ø/max. HF je Runde.
- Screenshots: [hf_koppeln_iphone.png](img/hf_koppeln_iphone.png), [live_iphone.png](img/live_iphone.png).
  Ein HF-Ausfall erzeugt nur einen Hinweis; das Training läuft unverändert weiter. Mehr: [HF.md](HF.md).

## Garmin und FIT (Phase 5)

- **Einstellungen → Nutzer → Bearbeiten → „Garmin Connect (inoffizielle Schnittstelle)“**: Status „nicht hinterlegt“ / „hinterlegt“
  (mit Zeitpunkt) / „abgelaufen – neu anmelden nötig“, Gerät (Liste aus Fit File Faker, Uhren zuerst; Standard
  Forerunner 965), Seriennummer (leer = automatisch), Schalter „Nach dem Training automatisch hochladen“
  (Standard aus), „Garmin-Einstellungen speichern“ (wirkt sofort am Profil). Darunter die Anmeldung: E-Mail und
  Passwort → „Anmelden“; fragt Garmin nach einem MFA-Code, erscheint ein Feld „MFA-Code“ mit „Bestätigen“. Das
  Passwortfeld wird beim Absenden **sofort geleert**, E-Mail und Passwort landen weder im Browser-Speicher noch
  auf dem Pi; danach steht dort nur „hinterlegt“ und „Abmelden (Token löschen)“. Fehlen Fit File Faker oder
  garminconnect (Python < 3.12), zeigt der Abschnitt einen Hinweis und sperrt „Anmelden“.
- **Historie → Lauf**: Abschnitt „FIT und Garmin“ mit Downloads „FIT herunterladen“ und „FIT für Garmin“, dem
  Upload-Status (läuft / hochgeladen / bereits bei Garmin vorhanden / fehlgeschlagen / übersprungen, mit
  Meldung) und „Zu Garmin hochladen“ bzw. „Erneut hochladen“. Läuft ein Upload, fragt die Seite alle 2 s nach.
  Fehlt die FIT-Datei oder schlug der Export fehl, steht der Grund da und „FIT-Datei erzeugen“.
- **Bilder:** Im Nutzerprofil der Schalter „Übersichts- und Diagrammbild an die Aktivität anhängen“ (Standard an).
  Historie → Lauf: „Runden“ (auf dem Smartphone verdichtet: Schritt, Zeit, Pace, HF; Strecke und Steigung erscheinen
  ab 600 px Breite), Herzfrequenz-Zonen, „Übersichtsbild“ mit den beiden Bildern, „Übersicht laden“, „Diagramme laden“,
  „Teilen“ (Teilen-Dialog des Telefons, sonst neues Fenster), „Bilder (neu) erzeugen“ und – nach erfolgreichem
  Upload – „Bilder erneut anhängen“ mit Status „Garmin-Bilder“.
- **Aktivitätsfotos:** Im Nutzerprofil sind Aufnahme (Standard an), Höchstzahl 3–30 (Standard 12) und
  Garmin-Anhang (Standard an) getrennt einstellbar. Bei sichtbarer 3D-Strecke entstehen Übersicht, Start,
  ausgewählte Orte und Ziel; die Historie zeigt eine Galerie samt separater Karte und lokalen Downloads.
  Die Standardbilder behalten ihre eigene Garmin-Einstellung. [Galerie im Simulator](img/fotos_galerie.png) ·
  [Details](3D.md#aktivitätsfotos)
- **Live** (nach dem Ende): Abschnitt „Übersicht“ mit allen Kennwerten, Zonen, Rundentabelle und dem Bild zum Ansehen,
  Herunterladen und Teilen (die Seite wartet kurz, bis das Bild erzeugt ist). Dazu Hinweis „Garmin-Upload: …“ unter dem Ergebnis, solange ein Upload angestoßen wurde.
- Screenshots (Simulator, Nutzer „Läufer A“; Anmeldung im Browser abgefangen, ohne Garmin-Zugriff):
  [garmin_iphone.png](img/garmin_iphone.png), [garmin_iphone_mfa.png](img/garmin_iphone_mfa.png),
  [historie_fit_iphone.png](img/historie_fit_iphone.png). Übersicht am Trainingsende:
  [uebersicht_iphone.png](img/uebersicht_iphone.png), verdichtete Rundentabelle in der Historie:
  [historie_runden_iphone.png](img/historie_runden_iphone.png), das erzeugte Übersichtsbild selbst (Simulator,
  „Läufer A“, aktiver Kurs Klaus Island): [overview_beispiel.png](img/overview_beispiel.png). Hintergrund und Sicherheit: [GARMIN.md](GARMIN.md).

## Ablauf eines Trainings

Die Seite **Training** (`#/start`, `pages/start.js`) führt in fünf Schritten mit großen Touch-Karten zum Trainingsstart.
Oben zeigt die Schrittanzeige `1 Nutzer · 2 Sportart · 3 Training · 4 Gerät · 5 Start`; über „Zurück“ oder einen früheren
Eintrag in der Leiste lässt sich jeder vorige Schritt wieder öffnen, wobei die getroffene Wahl erhalten bleibt. Läuft
bereits ein Training, zeigt `#/start` stattdessen die Karte **„Training läuft“** mit den Knöpfen **„Zur 3D-Ansicht“** (`#/3d`)
und **„Live“** (`#/live`).

Der Startablauf merkt sich pro Browser-Tab den zuletzt offenen Schritt und die Auswahl von Nutzer, Sportart und Trainingsart. Dazu gehören Workout oder freies Training, Insel, Route, Modus, Geist und Startoptionen aus Schritt 3. Ohne gespeicherten Stand gelten die üblichen Vorgaben, darunter Laufen als Sportart und bei nur einem Nutzer dessen automatische Auswahl. Ist der Sitzungsspeicher nicht verfügbar, funktioniert der Ablauf ohne diese Wiederherstellung. Es wird nur die Nutzer-ID als personenbezogene Angabe gespeichert.

Links aus dem Ablauf in die Einstellungen bieten dort **„← Zurück zum Training“**. Die Rückkehr öffnet den gemerkten Schritt mit seiner Auswahl. Ist eine Auswahl inzwischen ungültig, etwa weil ein Nutzer oder Workout gelöscht wurde oder eine Sportart nicht mehr verfügbar ist, erscheint ein Hinweis und der Ablauf fällt auf den ersten betroffenen Schritt zurück. **„Neu beginnen“** setzt den Ablauf auf Schritt 1 zurück. Nach einem erkannten Trainingsende oder Abbruch verfällt der gemerkte Stand. Lädt ein anderes Fenster oder Gerät ein anderes Training, wird dessen aktueller Snapshot übernommen.

Die Wiederherstellung füllt nur die Auswahl vor und lädt, verbindet oder startet nichts selbst. Beim bewussten Betreten von Schritt 4 wird wie bisher geladen und verbunden. Bei Rückkehr zu Schritt 4 oder 5 kann ein bereits bereites Training mit gleicher `load_id` wiederverwendet werden. Ist die Bereitschaft abgelaufen, braucht es eine ausdrückliche Aktion. Das Sicherheits-Häkchen in Schritt 5 wird nie gespeichert und muss erneut gesetzt werden.

1. **Nutzer:** Auswahl aus den angelegten Profilen (zuletzt gewählter Nutzer wird unter `myrun.user` gemerkt). Gibt es
   nur einen Nutzer, wird er automatisch übernommen und Schritt 1 übersprungen; ohne Nutzer führt ein Link direkt zu
   `#/einstellungen/nutzer`.
2. **Sportart:** Liste aus `GET /api/sports`. **Laufen** ist vorausgewählt; **Radfahren** ist direkt auswählbar
   (`available: true`). Der Schritt wird auch bei nur einer verfügbaren Sportart angezeigt.
3. **Training:** vier Bereiche unter Wiederverwendung der bestehenden Bausteine: **Heute geplant** (`calendar-runs.js`),
   **Workout aus der Bibliothek** (`workout-launch.js`), **Freies Training** („Strecke ablaufen“ bzw. beim Radfahren
   „Freies Fahren – ohne Workout, ohne FTP“ mit Insel-/Routenwahl und Geist, `course-walk-launch.js`) sowie **Sonstiges**
   (Links zu Editor bzw. direktem ZWO-Import, Bibliothek und Kalender).
   Bei Workouts stehen Schritte (beim Radfahren mit Watt/`% FTP`), Profil (`profileChart` bzw. `powerProfileChart`),
   Grenzen und FIT-Hinweise in der Vorschau; fehlt bei einem `% FTP`-Rad-Workout die FTP im Nutzerprofil, zeigt ein
   Hinweis den Direktlink zu `#/einstellungen/nutzer` und sperrt „Weiter“ für dieses Workout. Darunter wählt **3D-Strecke**
   die Kulisse für „Strecke 3D“ in drei Fragen (Karten mit je einer Erklärzeile):
   **Strecke** (Klaus Island mit Route – Küstenrunde als Standard, Dorf-, Leuchtturm-, Gipfel-, Wrackstrand-, Große Inselrunde,
   Stadion (400-m-Bahn) –, weitere Inseln/Archipel, Workout-Strecke mit Häkchen „als Runde von x km“ (nur wählbar, wenn der Server den Generator hat) oder keine
   3D-Strecke), **Steigung** (beim Laufen auf Inseln: aus dem Workout oder aus dem Gelände der Insel mit Regler) und
   **Darstellung** (beim Laufen: feste Kulisse oder Weg folgt Band, nur bei Steigung aus dem Workout). Die Wahl gilt je Nutzer
   und bleibt im Browser gespeichert; die Abbildung auf die API steht in [3D.md](3D.md#h11c--klare-streckenauswahl-stadion-als-ort-auf-klaus-island)
   ([Desktop](img/3d_h11c_auswahl_desktop.png), [Handy](img/3d_h11c_auswahl_handy.png)).
   Es ist nur eine Anzeige; die Steuerung von Laufband oder Rolle ändert sich dadurch nicht.
4. **Gerät:** zeigt beim Laufen das gemerkte Laufband (`GET /api/treadmill/known`) und den HF-Gurt aus dem Profil, beim
   Radfahren die gemerkte Rolle (`GET /api/trainer` samt direkter Rollensuche/`Merken und verbinden` vor Ort) und vor
   Trainingsstart gepollte Live-Leistung/Trittfrequenz. Beim Betreten lädt die Seite das gewählte Training und ruft
   `POST /api/training/connect` auf; der Status bleibt sichtbar („verbindet …“, „Laufband bereit“ bzw. „Rolle bereit“
   oder Fehler mit „Erneut versuchen“). **„Weiter zum Start“** wird erst aktiv, wenn `band_ready` im Snapshot wahr ist
   (und bei Radfahren `bike.trainer_connected === true`). Es gibt keinen eigenen Trenn-Timer im Browser – ohne Start trennt
   der Server nach `prestart_disconnect_s` (Standard 5 min) selbst.
5. **Start:** Zusammenfassung und Sicherheitsbestätigung. **START bleibt gesperrt**, bis beim Laufen
   „Band frei, niemand steht darauf, Not-Stopp-Schlüssel befestigt“ bzw. beim Radfahren
   „Rad sicher in der Rolle eingespannt, Umfeld frei.“ angehakt ist. Die Oberfläche sendet
   `POST /api/training/start` mit `confirm: true` und der `load_id` des vorbereiteten Trainings und wechselt danach direkt
   zu **`#/3d`** – oder zu **`#/live`**, wenn kein 3D-Kurs gewählt wurde bzw. 3D auf dem Gerät nicht verfügbar ist (z. B.
   ohne WebGL 2 oder Smartphone hochkant, Regeln wie in `pages/scene3d.js`).

Während des Trainings erfolgt die Bedienung auf **Strecke 3D** (`#/3d`) oder **Live** (`#/live`) (beim Radfahren über
`bike-controls-ui.js`: ERG ↔ Steigung und gemeinsamer ERG-Schalter; Gang, Intensität und Zielleistung über das große + / −, siehe unten).
„Fortsetzen“ kann beim Laufband bis ca. 20 s dauern – der Knopf ist dann gesperrt und zeigt „Band läuft an …“. Nach dem
Ende erscheint ein Link zum Training in der Historie (die FIT-Datei ist dann erzeugt; bei aktivem Auto-Upload zeigt die
Seite den Upload-Status).

Die Tagesvorschläge verwenden das lokale Datum des Browsers. Auf **Live** öffnet **Im Kalender prüfen**
den jeweiligen Termin direkt im Wochenkalender. [Kalender einrichten](BEDIENUNG.md#trainingskalender-mit-pushing-limits)

## Sicherheitsverhalten

- **STOP / Pause**: roter Knopf (Beschriftung „STOP / Pause“) fest am unteren Rand **jeder** Seite, ruft `POST /api/stop`; das Band hält an, ein aktives Training geht in Pause (Live-Seite: „Fortsetzen“ oder „Training beenden“ mit Rückfrage, Bereich `walkbox`). Nie hinter einer Rückfrage,
  nie gesperrt (auch wiederholtes Drücken ist möglich). Das Ergebnis erscheint groß über der Leiste: grün
  „STOP bestätigt. Band physisch prüfen.“ (verschwindet nach 8 s) oder rot „STOP NICHT bestätigt“ bzw.
  „STOP konnte nicht gesendet werden“ (bleibt, bis geschlossen) mit dem Hinweis, den Not-Stopp-Schlüssel zu ziehen.
- **Dauerhafter Hinweis** „Der Not-Stopp-Schlüssel ist die eigentliche Sicherung“ und die **aktiven Grenzen**
  (Tempo max., Steigung, Quelle) im Kopf jeder Seite.
  Die Grenzen erzwingt der Server; die Oberfläche zeigt sie nur an (Vorschau warnt, wenn Schritte darüber liegen;
  „Soll“ auf der Live-Seite wird auf die Grenze gekappt angezeigt).
- **Alarme** aus dem Snapshot (`alarms`, nur aktive) erscheinen als Banner: kritisch rot und blinkend
  (bei „reduzierte Bewegung“ ohne Blinken), Warnung gelb, Hinweis blau.
- **Warnton** (Web Audio): Der Browser erlaubt Ton erst nach der ersten Berührung – bis dahin zeigt ein Banner
  „Warnton noch nicht freigeschaltet“. Bei jedem neuen kritischen Alarm ertönt ein Signal, solange ein kritischer
  Alarm aktiv ist alle 2 s erneut. Schalter „Ton an/aus“ im Kopf (wird im Browser gemerkt).
- **Verbindung zum Pi weg** (WebSocket ohne Nachricht > 5 s oder getrennt): rotes blinkendes Banner
  „Verbindung zum Pi unterbrochen – verbinde neu …“ mit dem Hinweis, dass **das Training auf dem Pi weiterläuft**
  und die angezeigten Werte nicht aktuell sind; Warnton wie bei kritischem Alarm, wenn zuvor ein Training aktiv war.
  Wiederverbindung automatisch (Abstand 0,5 bis 3 s). Meldet der Pi, dass die Verbindung zum Laufband fehlt,
  erscheint ein eigenes Banner.
- **Popup „nur beobachten“** (`observe.js`): modal, die rote STOP-Leiste bleibt darunter bedienbar. Im Zustand
  `listen_only` (lange Trennung oder veralteter Status) zeigt es den Text, das gemessene **Ist-Tempo**, **Zieltempo
  und -steigung** und die Knöpfe **„Steuerung übernehmen (X km/h, Y %)“** und **„STOP / Pause (Training pausieren)“**; bei
  veraltetem Status ist „Steuerung übernehmen“ gesperrt (mit Hinweis), bis wieder ein Status vorliegt. Beim
  Dienststart mit laufendem Band (und bei unlesbarem Zustand) zeigt es **„Band stoppen (STOP)“** und **„Weiter
  beobachten“** (schließt nur das Popup; der Alarm bleibt, bis das Band steht). Warnton wie bei jedem kritischen
  Alarm. Die Live-Seite zeigt „nur beobachten“ als Zustand. Die Warnung `resumed_after_reconnect` („Verbindung nach
  X s wiederhergestellt – Training läuft weiter“) erscheint als gelbes Banner mit einem kurzen Ton.
  Screenshot: [beobachten_iphone.png](img/beobachten_iphone.png).
- **Fehler der API** (`detail`) werden als Meldung über der STOP-Leiste angezeigt.
- **XSS**: Texte aus Dateien und Eingaben (Namen, Workout-Titel, Labels) werden nur als Textknoten eingefügt,
  nirgends als HTML (ein Test prüft, dass kein `innerHTML` vorkommt). Zusätzlich beschränkt eine
  Content-Security-Policy in `index.html` alles auf die eigene Herkunft.
- **Bildschirm bleibt an** (`wake.js`, NoSleep.js 0.12.0, MIT, lokal unter `static/vendor/nosleep/`): Die
  Oberfläche wird meist über `http://<IP>:8080` geöffnet – kein sicherer Kontext, dort fehlt
  `navigator.wakeLock`. NoSleep nutzt die Wake Lock API, wo sie vorhanden ist (https, localhost), sonst ein
  stummes, verstecktes Endlos-Video (Daten-URI; dafür erlaubt die CSP `media-src 'self' data:`). Aktiviert wird nur
  aus einer Benutzergeste: START, „Fortsetzen“, „Steuerung übernehmen“, ERG an und die erste Berührung bei
  aktivem Training (z. B. nach dem Neuladen). Abgeschaltet wird bei Trainingsende bzw. ohne aktives Training; beim
  Zurückkehren in den Tab wird erneut angefordert (iOS gibt die Sperre sonst frei). Die Live-Seite zeigt
  „Bildschirm bleibt an“ bzw. „Bildschirm kann ausgehen – einmal tippen“. Grenzen: Der Energiespar-/Akkusparmodus
  des Telefons kann es trotzdem verhindern; Alternative: Bildschirm-Timeout am Telefon verlängern. Auf iOS < 10
  nutzt NoSleep einen Seiten-Neuladetrick, der hier nicht unterstützt wird. Die Bibliothek ist unverändert
  eingebunden (nur ansehen, nicht nachladen).
- **Großes + / − (Laufen und Rad, Entscheidung 04.12.2026)**: `plus-minus-ui.js` (Komponente, Tasten, Verwerfen schneller Drücke) mit der
  reinen Logik in `plus-minus-model.js` (Lage aus dem Snapshot, Beschriftung, Wert, Endpunkt, Anordnung; Node-Tests `tests/plus_minus.test.mjs`)
  ersetzt alle Knöpfe mit ±-Angaben für Tempo, Leistung und Gang. Es sendet nur bestehende Endpunkte: Laufen im Workout
  `POST /api/training/adjust {speed_delta_pct: ±5}`, „Strecke ablaufen“ `POST /api/training/set_speed {delta_pct: ±5}`, Rad
  `POST /api/training/bike/gear {delta: ±1}` (der Server entscheidet: Gang, Intensität ±5 % oder Zielleistung ±5 %). Sichtbar nur bei laufendem
  Training mit ERG und Verbindung (beim Laufen zusätzlich laufendes Band und Soll-Tempo), sonst ausgeblendet. Live: Reihe (− Wert +) direkt unter den
  großen Ziffern (`.pm-live`); Strecke 3D: Spalte am rechten Rand, senkrecht mittig zwischen HUD-Kacheln und Werkzeugleiste (`.pm-s3d`, Lage
  per `plusMinusPlace` aus den gemessenen Rechtecken; Minikarte und Tempo-Tafel weichen aus), auf dem Smartphone quer eine Reihe in der HUD-Lücke.
  Tasten `+`/`=`/Bild↑ und `-`/Bild↓, keine Pfeiltasten, keine Wiederholung (`event.repeat`), nichts in Eingabefeldern. Prüfungen:
  `tests/rad_ui_check.mjs` (Rad) und `tests/plusminus_check.mjs` (Laufen), jeweils mit Überdeckungsprüfung.
- **Live-Bedienung**: Das Tempo stellt das große + / − (±5 %) als **Versatz bis zum Trainingsende** ein; Steigung ±0,5 ist ebenfalls ein Versatz (Anzeige „Versatz
  Tempo +5,0 % · Steigung +1,0 % (bis Trainingsende)“, Knopf „Versatz zurücksetzen“). Der Schalter
  **ERG-Modus: an/aus** schaltet das Senden von Tempo/Steigung ab (Abzeichen „ERG aus“); beim Einschalten erscheint
  zuerst „Tempo wird auf X km/h gesetzt …“ mit Bestätigung. Änderungen an der Konsole erscheinen als Hinweis
  „Konsole: Tempo … → Versatz … bis Trainingsende“. Die Historie zeigt Höhenmeter (↑/↓) sowie Versatz- und
  ERG-Wechsel mit Zeit und Quelle.

## Screenshots (Simulator, Testnutzer)

| | |
|---|---|
| ![Live iPhone](img/live_iphone.png) | ![Training wählen](img/training_waehlen_iphone.png) |
| ![Live iPad quer](img/live_ipad_quer.png) | ![Editor](img/editor_iphone.png) |
| ![Bibliothek](img/bibliothek_laptop.png) | ![Historie](img/historie_laptop.png) |
| ![Trainingskalender am Laptop](img/kalender_laptop.png) | ![Heutige Läufe am iPhone](img/training_heute_iphone.png) |
| ![Startfreigabe aus dem Kalender am iPhone](img/kalender_start_iphone.png) | ![Popup „nur beobachten“ am iPhone](img/beobachten_iphone.png) |
| ![Startablauf Schritt 1 Nutzer am Tablet](img/startablauf_tablet_nutzer.png) | ![Startablauf Schritt 2 Sportart am Tablet](img/startablauf_tablet_sportart.png) |
| ![Startablauf Schritt 3 Freies Training am Tablet](img/startablauf_tablet_training.png) | ![Startablauf Schritt 4 Gerät am Tablet](img/startablauf_tablet_geraet.png) |
| ![Startablauf Schritt 5 Start am Tablet](img/startablauf_tablet_start.png) | ![Einstellungen Geräte am Tablet](img/startablauf_tablet_einstellungen.png) |
| ![Startablauf Schritt 2 Sportart Smartphone quer](img/startablauf_phone_sportart.png) | ![Startablauf Schritt 3 Training Smartphone quer](img/startablauf_phone_training.png) |
| ![Rad-Profilfelder FTP, Gewicht](img/rad_profil.png) | ![Einstellungen Rolle am Tablet](img/rad_einstellungen_rolle.png) |
| ![Rad-Startablauf Schritt 2 Sportart](img/rad_start_sportart.png) | ![Rad-Startablauf Schritt 3 Training (% FTP)](img/rad_start_training.png) |
| ![Rad-Startablauf Schritt 4 Rolle](img/rad_start_rolle.png) | ![Rad-Startablauf Schritt 5 Start](img/rad_start_start.png) |
| ![Radtraining 3D im ERG-Modus](img/rad_3d_erg.png) | ![Radtraining 3D im Steigungsmodus](img/rad_3d_sim.png) |
| ![Radtraining Live-Seite](img/rad_live.png) | ![Radtraining Sportart Smartphone quer](img/rad_phone_start.png) |
| ![Radtraining 3D Smartphone quer](img/rad_phone_3d.png) | |

## Prüfung

- `tests/test_web_ui.py`, `tests/test_rad_ui.py`: Dateien werden ausgeliefert, keine externen URLs, kein `innerHTML`, STOP ohne Dialog, Verdrahtung und Startablauf.
- `tests/rad_ui.test.mjs`, `tests/cyclist.test.mjs`: reine UI-, Rad-Steuer-, Diagramm- und Radfahrerfigur-Logik (Node).
- Die Node-Tests prüfen Ablaufdaten und Menüzustände. Die Browserprüfung deckt die Menüeinträge, die Tastaturbedienung
  und den STOP-Knopf am Desktop sowie am Smartphone hoch und quer ab.
  [Ablaufdaten](../tests/start-flow-resume.test.mjs) · [Menüzustände](../tests/navigation-menu.test.mjs) · [Menü im Browser](../tests/navigation_check.mjs)
- Ende-zu-Ende mit Playwright gegen `serve --sim` (Laufen: `tests/startablauf_check.mjs`, `tests/leiste3d_check.mjs`, `tests/workout_rest_check.mjs`, `tests/routenrest_check.mjs`; Radfahren komplett: `tests/rad_ui_check.mjs`); die Screenshots stammen aus diesen Abläufen.
- Der Kalenderablauf wurde im Browser mit nachgebildeter Intervals.icu-API geprüft, vom Tagesvorschlag auf
  **Live** über die FIT-Vorschau bis zum direkten Laden, START und STOP im Simulator.
