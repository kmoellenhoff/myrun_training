# Bedienung

Erste Schritte in der Weboberfläche, vom ersten Öffnen bis zur Historie. Installation:
[INSTALLATION.md](INSTALLATION.md). Zurück zur [README](../README.md).

> **Vor dem ersten Training:** Der Not-Stopp-Schlüssel muss am Körper oder in sicherer Reichweite stecken.
> Er ist die eigentliche Sicherung; die STOP-Knöpfe der Software ersetzen ihn nie.
> Die frühere Phase-0-Sperre (3 km/h) ist entfernt; bis zum BLE-Abbruchtest empfiehlt sich eine vorsichtige Nutzergrenze im Profil. Siehe [SICHERHEIT.md](SICHERHEIT.md).

## Die Oberfläche öffnen

Im Browser `http://<hostname>.local:<port>` öffnen (Standard `http://myrun.local:8080`, je nach Hostname und
Port). Funktioniert `.local` nicht, nimm die IP-Adresse des Pi (im Router nachsehen). Das geht am iPhone, iPad,
Laptop und Handy; die Seite lässt sich auch als Lesezeichen oder „Zum Home-Bildschirm“ ablegen.

Oben stehen **Training** und **Historie**. **Live** und **Strecke 3D** erscheinen, sobald ein Training geladen ist oder läuft. Unter **⋮ Mehr** findest du **Bibliothek**, **Kalender**, **Inselkarte** und **Einstellungen**. Während eines aktiven Trainings zeigt die Leiste direkt nur **Live**, **Strecke 3D** und **⋮ Mehr**. Die anderen Seiten erreichst du dann über **Mehr**. Die dort gewählte Seite wird am Knopf markiert. Das Menü lässt sich auch mit der Tastatur bedienen und schließt bei Auswahl, Escape oder einem Klick daneben.

Am Smartphone bleibt die Leiste einzeilig. Darunter stehen der Hinweis zum Not-Stopp-Schlüssel und die **aktiven Grenzen** für Tempo und Steigung. Beim Öffnen ohne aktive Einheit startet die App auf **Training**, bei laufendem Training auf **Live**. Unter **Einstellungen** liegen die Reiter **Nutzer** und **Geräte**. Am unteren Rand jeder Seite bleibt die **STOP-Leiste** mit dem roten Knopf „STOP / Pause“ sichtbar und bedienbar. Der Knopf ist nie hinter einer Rückfrage und nie gesperrt.

![Navigation am Desktop](img/navigation_desktop.png)
![Navigation am Smartphone](img/navigation_smartphone.png)

## 1. Laufband verbinden

Laufband einschalten und warten, bis es startbereit ist. Alle anderen Apps vom Band trennen: Das MyRun nimmt
nur **eine** Verbindung an. Zum manuellen Prüfen öffnest du **Einstellungen → Geräte → Verbinden**. Angezeigt werden Status, Zustand (z. B.
`QSWaitForStart…`), Firmware und letzte Ereignisse; „Fehlerspeicher lesen“ zeigt gespeicherte Gerätefehler.
Im Normalbetrieb musst du das nicht tun: Der Dienst verbindet das Band **im Schritt „Gerät“ vor dem Start** (sonst
spätestens beim Druck auf „Start“), trennt es nach 5 min ohne Start wieder und ca. 30 s nach Trainingsende. Ohne Training steht dort neutral „nicht verbunden – verbindet beim Start“ (kein
Alarm). „Verbinden“ von Hand bleibt möglich (zum Ansehen von Status und Fehlerspeicher) und hält die Verbindung bis zum
Trennen, höchstens `prestart_disconnect_s` (5 min), wenn kein Training startet. Der **STOP-Knopf** verbindet bei Bedarf und sendet STOP.
Nach dem ersten Fund merkt er sich die Adresse des Bands (Karte „Laufband gemerkt: …“ unter **Einstellungen → Geräte**); so
verbindet er künftig schneller. Bei einem **neuen Band** dort **Vergessen** drücken (nur ohne aktives Training, mit
Rückfrage). Steht in `config.toml` eine Adresse, ist diese aktiv und es wird nichts gemerkt. Hilfe bei Problemen: [FEHLERSUCHE.md](FEHLERSUCHE.md).

### Software-Update

Unten unter **Einstellungen → Geräte** steht der Bereich **Software-Update**: Version und aktueller Commit,
**Auf Updates prüfen** (holt die neuen Commits und listet ihre Titel) und **Aktualisieren**. Letzteres fragt nach,
ist erst nach einer Prüfung mit neuen Commits freigegeben und **während eines Trainings gesperrt**. Beim
Aktualisieren startet der Dienst neu (ein noch laufendes Band wird gestoppt); die Seite verbindet sich von selbst
wieder und zeigt das Ergebnis: „Update erfolgreich“, „Zurückgerollt“ (der neue Stand wurde nicht gesund, der alte läuft
wieder, mit Log-Auszug) oder einen Fehler. Steht dort „Web-Update nicht eingerichtet“, einmal am Pi
`sudo install/install.sh` erneut ausführen. Einzelheiten und Abschalten: [INSTALLATION.md](INSTALLATION.md#web-update).
Eine Seite, die vor dem Update geladen wurde, bitte neu laden.

## 2. Nutzer anlegen

**Einstellungen → Nutzer → Neuer Nutzer.**

- **ID:** kurz, nur a–z, 0–9, `_` und `-` (z. B. `anna`). **Name:** frei.
- **Referenz-Paces** als `m:ss` (Minuten pro Kilometer, z. B. `6:00`). Pflicht ist die **10-km-Pace**;
  1 Meile, 5 km, Halbmarathon und Marathon sind optional. Workouts geben das Tempo meist als Prozent der Pace
  an: 110 % bedeutet 10 % schneller als die Referenzgeschwindigkeit. Aus der Pace rechnet die Software das Tempo
  in km/h aus.
- **Persönliche Grenzen** (optional): Höchsttempo und Höchststeigung. Es gilt immer die strengste Grenze aus
  globaler Konfiguration und Nutzer.
- **Maximalpuls** (optional, 100–230): nötig für die Herzfrequenz-Zonen.
- **Läuferfigur** für „Strecke 3D“ und Geister-Läufer. In der Vorschau zwischen **Stand** und **Lauf**
  umschalten und per Ziehen, Wischen oder Pfeiltasten drehen. Ohne WebGL 2 lässt sich die Figur über
  die Bildliste wählen. Die Auswahl gilt beim nächsten Laden eines Trainings. [Figurenvergleich](3D_FIGUREN.md)

- **Anzeige → „Beim Trainingsstart automatisch zur 3D-Ansicht“** (Standard aus): Sobald ein Training mit 3D-Kurs wirklich läuft
  (Workout mit Insel-/3D-Kurs oder „Strecke ablaufen“, auch bei Start an der Konsole), wechselt die Oberfläche **einmal** zur
  3D-Ansicht. Nicht nach Pause/Weiter, nicht bei Trainings ohne 3D-Kurs, nicht nach einem Neuladen mitten im Lauf und nur, wenn
  gerade **Live** oder **Training** offen ist (wer in dem Moment Editor, Einstellungen, Historie usw. bedient, wird nicht
  weggeschaltet). Reine Anzeige; die STOP-Leiste bleibt sichtbar.

- **Auto-Lap → „Auto-Lap beim freien Training“** (Standard aus, Opt-in) mit den Abständen **Laufen (km)** (Standard 1, erlaubt 0,2–10)
  und **Rad (km)** (Standard 5, erlaubt 1–50): Nur beim freien Training ohne Workout („Strecke ablaufen“ bzw. „Freies Fahren“)
  beginnt nach jeweils so vielen Kilometern automatisch eine neue Runde („Runde 1“, „Runde 2“ …; Ereignis „Auto-Lap: Runde 3 (1,00 km, 5:42)“).
  Die Runden erscheinen in Historie, Zusammenfassung und in der FIT-Datei bzw. bei Garmin Connect als Runden. Reine Aufzeichnung:
  Tempo, Steigung und Leistung bleiben unberührt. Im Workout sind die Runden wie bisher die Workout-Schritte. Das Profil lässt sich
  während des Trainings nicht ändern; die Einstellung gilt ab dem nächsten Training.

Nach dem Speichern erscheinen die Abschnitte für den Brustgurt und für Garmin.

## 3. Herzfrequenz-Gurt koppeln (optional)

Gurt anlegen bzw. die Kontaktflächen befeuchten, andere Apps vom Gurt trennen. Dann **Einstellungen → Nutzer → Bearbeiten →
„HF-Gurt koppeln“**: Die Suche dauert ca. 10 Sekunden, den Gurt in der Liste „Auswählen“. Danach steht „hinterlegt“
am Profil; die Adresse bleibt auf dem Pi. „Entfernen“ löst die Kopplung. **Während eines Trainings wird nicht
gesucht**, damit die Laufband-Verbindung nicht gestört wird – also vorher koppeln. Der Gurt zeigt nur an und
zeichnet auf; fällt er aus, läuft das Training unverändert weiter. Mehr: [HF.md](HF.md).

## 4. Workout wählen, importieren oder erstellen

Unter **Bibliothek** liegen die Workouts. Beispiele sind schon vorhanden (z. B. „Einlaufen 20 min“, „Intervalle
5×3 min“, „Distanz-Test 3 km“).

- **Importieren:** „ZWO, FIT oder JSON importieren“ lädt eine Datei in die Bibliothek. ZWO übernimmt Zwift-Laufworkouts
  einschließlich relativer Tempovorgaben. FIT übernimmt geplante Laufeinheiten mit Zeit, Distanz und
  Wiederholungen, auch verschachtelte. Einen konkreten Tempobereich übernimmt der Import als mittleres Tempo. Bei Herzfrequenz- oder
  Steigungszielen und unbekannten Tempozonen meldet der Import, welche Ziele das Laufband nicht übernehmen kann.
  MyRun-JSON (`format: myrun_training.workout`, `version: 1`) übernimmt auch die Steigung in Prozent und Rampen.
  Siehe [ZWO.md](ZWO.md) und [Beispiel für MyRun-JSON](../src/myrun_training/examples/workouts/intervalle_5x3min.json).
- **Selbst erstellen:** „Neues Workout“ öffnet den **Editor**. Wähle zunächst Laufen oder Radfahren; bei einem
  bestehenden Workout lässt sich die Sportart nicht ändern. Ein Wechsel bei einem neuen Workout ersetzt nach
  Bestätigung den bisherigen Ablauf. Segmente und Wiederholungen lassen sich anlegen, verschieben, löschen und
  **duplizieren**; die Kopie steht direkt darunter. Wiederholungen können weitere Wiederholungen enthalten.
- **Bausteine:** Wähle einen Vorschlag für die gewählte Sportart und klicke auf „Baustein einfügen“. Es gibt
  beispielsweise Einlaufen und Intervalle fürs Laufen oder Sweet Spot und VO2max fürs Radfahren. Die eingefügten
  Abschnitte kannst du frei bearbeiten. Laufbausteine verwenden Prozent der Referenz-Pace, Radbausteine Prozent FTP.
- **Ziele und Vorschau:** Beim Laufen sind Dauer (`mm:ss`) oder Distanz sowie Tempo als Prozent der Pace, km/h oder
  „halten“ und Steigung einstellbar. Mit „Pace (min/km)“ lässt sich die Laufpace direkt als `min:ss` eingeben,
  zum Beispiel `5:30`. Der erlaubte Bereich ist `2:24` bis `75:00` min/km. Start und Ende können für eine Rampe
  unterschiedlich sein. Die Pace wird zur Ausführung in km/h umgerechnet und auf 0,1 km/h gerundet.
  Radabschnitte haben eine Dauer und Leistung als Prozent FTP, Watt oder „halten“.
  Für Prozent FTP braucht das ausgewählte Nutzerprofil einen FTP-Wert. Start- und Endwerte erlauben Rampen. Wähle
  einen Nutzer für die Vorschau: Sie zeigt beim Laufen Tempo und Steigung, beim Radfahren Leistung in Watt sowie
  Dauer und Fehlermeldungen. Danach „Speichern“.
- **Exportieren:** „Export ZWO“ lädt das Workout als Datei herunter.

Wiederholungen dürfen höchstens drei Ebenen tief verschachtelt sein. Ein Workout darf nach dem Auflösen
höchstens 1000 Schritte enthalten; bei Überschreitung zeigt die Prüfung einen Fehler. Im MyRun-JSON bleibt das
Format Version 1: Ein Wiederholungsblock enthält unter `segments` Segmente oder weitere Wiederholungsblöcke.
Bestehende Dateien müssen nicht umgewandelt werden. Ein Laufsegment mit direkter Pace verwendet
`speed_mode: "pace_absolute"` und `pace_s_per_km_start`/`pace_s_per_km_end` in Sekunden pro Kilometer.
Fehlt der Endwert, gilt der Startwert. Diese Tempo-Art ist nur für Laufworkouts verfügbar.

Hinweis: Die Steigung wird erst gesendet, wenn das Band wirklich läuft.

### Trainingskalender mit Pushing Limits

1. In Pushing Limits unter **Einstellungen → Verbindungen** Intervals.icu verbinden. Geplante Läufe sollten
   dort im Kalender erscheinen. Pushing Limits überträgt je nach Dienst nur die nächsten Tage.
   [Verbindungen und Übertragungszeitraum bei Pushing Limits](https://pushinglimits.club/de/features/device-sync)
2. In Intervals.icu unter **Settings → Developer Settings** einen persönlichen API-Schlüssel erstellen.
   Auf dem Pi den Schlüssel als einzelne Zeile unter `<data_dir>/secrets/<nutzer-id>/intervals-icu.key` speichern,
   mit Dateirechten `600` und dem Dienstnutzer `myrun` als Eigentümer. Standard für `data_dir` ist
   `/var/lib/myrun_training`. Bei lokalem Start muss der Nutzer, der den Webserver startet, die Datei lesen können.
   [Intervals.icu API-Schlüssel](https://forum.intervals.icu/t/api-access-to-intervals-icu/609)
3. In MyRun **Kalender** öffnen, den Nutzer und die Woche wählen. **Aktualisieren** liest die Termine erneut.
   Mit **Training prüfen** öffnest du die Vorschau mit Intervallen und Importhinweisen. Dort kannst du
   eine **3D-Strecke** und einen **Geister-Läufer** wählen. Die zuletzt verwendete Auswahl gilt je Nutzer
   im Kalender und in der Bibliothek. Klicke auf **Laden und Laufband vorbereiten**, bestätige die
   Sicherheitsabfrage und drücke **START**.
   Das Training lässt sich direkt aus dem Kalender laden. **In Bibliothek übernehmen** speichert bei Bedarf
   eine lokale Kopie, die du später bearbeiten kannst.

Unter **Heute geplant** findest du die Läufe für den heutigen Tag im Startablauf (**Training**, Schritt 3 „Training“) sowie in **Live** vor dem
Laden oder nach dem Ende eines Trainings. Auf **Live** führt **Im Kalender prüfen** direkt zur Vorschau des
Termins. Auf **Training** öffnest du die Vorschau direkt im Schritt „Training“.

In dieser Ansicht stehen geplante Läufe aus dem verbundenen Intervals.icu-Kalender. Pushing Limits und
Intervals.icu bleiben für die Planung zuständig. Wenn Intervals.icu für eine Einheit keine FIT-Datei liefert,
kannst du die `.fit`- oder `.zwo`-Datei direkt aus Pushing Limits herunterladen und in der Bibliothek importieren.
Für TrainingPeaks stehen der [Dateiimport und das Kalenderabo](TRAININGPEAKS.md) zur Verfügung.

## 5. Training starten

**Training** führt dich in fünf Schritten durch den Startablauf. Über „Zurück“ und die Schrittanzeige oben kannst du zu einem früheren Schritt springen, ohne deine Wahl zu verlieren. Läuft bereits ein Training, zeigt die Seite „Training läuft“ mit Knöpfen für **Zur 3D-Ansicht** und **Live**.

Der Ablauf merkt sich im jeweiligen Browser-Tab den zuletzt offenen Schritt sowie Nutzer, Sportart, Trainingsart und deine Auswahl von Workout oder freiem Training, Insel, Route, Modus, Geist und Startoptionen. Ohne gespeicherten Stand gelten die üblichen Vorgaben. Laufen ist vorausgewählt und ein einzelner Nutzer wird automatisch übernommen. Ist der Sitzungsspeicher nicht verfügbar, läuft die Bedienung ohne Wiederherstellung weiter.

Führt dich ein Link aus dem Ablauf in die Einstellungen, bringt dich **„← Zurück zum Training“** mit deiner Auswahl zum gemerkten Schritt zurück. Ist eine Auswahl inzwischen ungültig, zum Beispiel weil ein Nutzer oder Workout gelöscht wurde oder eine Sportart nicht mehr verfügbar ist, zeigt die App einen Hinweis und öffnet den ersten betroffenen Schritt. Kehrst du in Schritt 4 zurück, verbindet die App nicht von selbst: Du drückst **„Verbinden“**. Das Sicherheits-Häkchen in Schritt 5 wird nie gemerkt. Mit **„Neu beginnen“** setzt du den Ablauf auf Schritt 1 zurück. Nach einem erkannten Ende oder Abbruch verfällt der Stand. Hat ein anderes Fenster oder Gerät ein anderes Training geladen, übernimmt die App dessen aktuellen Zustand.

Die Wiederherstellung füllt nur deine Auswahl vor. Sie lädt, verbindet oder startet nichts selbst. Wenn du Schritt 4 bewusst betrittst, lädt und verbindet die App wie gewohnt. Bei der Rückkehr zu Schritt 4 oder 5 kann ein bereits bereites Training mit derselben Ladekennung weiterverwendet werden. Ist die Bereitschaft abgelaufen, ist eine ausdrückliche Aktion nötig. Das Sicherheits-Häkchen in Schritt 5 wird nie gemerkt und muss erneut gesetzt werden.

[Rückweg am Desktop](img/navigation_rueckweg_desktop.png) · [Rückweg am Smartphone](img/navigation_rueckweg_smartphone.png)

1. **Nutzer:** Nutzer wählen (gibt es nur einen Nutzer, wird er automatisch genommen und der Schritt übersprungen; die
   letzte Wahl wird gemerkt).
2. **Sportart:** Auswahl zwischen **Laufen** (Laufband, Standard) und **Radfahren** (Rolle / Indoor Cycling).
3. **Training:** **Heute geplant** (aus dem Kalender), **Workout aus der Bibliothek**, **Freies Training** („Strecke
   ablaufen“ bzw. beim Radfahren „Freies Fahren“ auf einer Insel mit Routen- und Geistwahl) oder **Sonstiges**
   (Links zu Editor, Bibliothek/Import und Kalender). Bei Workouts zeigt die Vorschau Schritte, Dauer, Profil,
   3D-Strecke, Geist und warnt, wenn Sollwerte über der gültigen Grenze liegen (sie werden auf die Grenze gekappt).
   Benötigt ein Rad-Workout eine FTP (`% FTP`) und sie fehlt im Profil, erscheint ein Link zum Profil, solange kann
   dieses Workout nicht gestartet werden.
4. **Gerät:** Zeigt beim Laufen das gemerkte Laufband und den HF-Gurt aus dem Profil, beim Radfahren die gemerkte
   Rolle (oder bietet direkt vor Ort **Rolle suchen** und **Merken und verbinden** an). Beim Betreten lädt die
   Software das Training und **verbindet das Gerät** (`POST /api/training/connect`), initialisiert es und liest den
   Status (dauert einige Sekunden; Status „verbindet …“, „Laufband bereit“ bzw. „Rolle bereit“ oder Fehlermeldung
   mit „Erneut versuchen“). **„Weiter zum Start“** wird erst frei, wenn das Gerät bereit ist. Gelingt das Verbinden
   nicht, wird nichts gestartet: Gerät einschalten, andere Apps trennen, „Erneut versuchen“ drücken. Startest du
   danach kein Training, trennt der Dienst das Gerät nach 5 Minuten automatisch wieder.
5. **Start:** Zusammenfassung prüfen, beim Laufen das Kästchen „Band frei, niemand steht darauf, Not-Stopp-Schlüssel
   befestigt“ bzw. beim Radfahren „Rad sicher in der Rolle eingespannt, Umfeld frei.“ anhaken und **START** drücken.
   Beim Laufband funktioniert START nur, wenn das Band im Zustand „wartet auf Start“ ist; sonst kommt eine
   Fehlermeldung (Band aus- und einschalten, siehe [FEHLERSUCHE.md](FEHLERSUCHE.md)). Nach dem Start wechselt die
   Oberfläche direkt in die **3D-Ansicht** (ohne 3D-Kurs oder wenn 3D auf dem Gerät nicht verfügbar ist – z. B.
   Smartphone hochkant – stattdessen auf die **Live**-Seite).

Nach dem START läuft beim Laufen das Band mit etwa 1,2 km/h an und beschleunigt auf das Soll-Tempo des ersten
Schritts. Erst wenn es läuft, zählt die Trainingszeit, und die Steigung wird gesetzt. **Stell dich erst auf das Band,
wenn es läuft** und sicher dein Tempo erreicht hat.

### Radtraining (Rolle, Übersicht)

Für das Radtraining trägst du unter **Einstellungen → Nutzer** im Bereich „Radfahren (Rolle)“ optional **FTP (W)**
und **Gewicht (kg)** ein (eine Leistungsgrenze gibt es nicht; es gilt nur der von der Rolle gemeldete Bereich); unter **Einstellungen → Geräte** („Rolle (Indoor Cycling)“) suchst,
merkst und prüfst du deine FTMS-Rolle. Im Radtraining zeigt die **Kopfzeile** statt der Laufband-Grenzen die
Rollengrenze (`Rolle: bis … W` bzw. den Steigungsbereich, falls vorhanden; `SIMULATOR` bleibt unverändert). Während der
Fahrt (in **Live** und **Strecke 3D**) schaltest du (beim freien Fahren startet die Rolle im Steigungsmodus, mit
Workout in ERG) zwischen **ERG** (feste Zielleistung in Watt) und **Steigung**
(Geländesteigung und Gang) um. Gang, Intensität und Zielleistung stellst du mit dem **großen + und −**
([siehe unten](#großes--und--laufen-und-rad)) ein: im Steigungsmodus (auch im FreeRide-Abschnitt) ändert es den **Gang** (Beschriftung „Gang“,
Anzeige „Gang 13/24 · +3,5 %“), im ERG eines Workouts die **Intensität** („Intensität +10 %“, Wattziel für den Rest des Workouts in
5-%-Schritten, −50 % bis +50 %), im freien Fahren in ERG die **Zielleistung** (±5 %, „160 W“). Freie Abschnitte (ZWO FreeRide) laufen automatisch im Steigungsmodus („Freier Abschnitt – Widerstand nach Strecke“) und danach wieder in ERG. Im
**Smartphone-Querformat** bleibt die 3D-Werkzeugleiste einzeilig (seltenere Optionen wie Kamera,
Qualität, Mitfahrer, Klang, Sprüche und „3D aus“ liegen im Menü **Mehr**), und die Kreuzungswahl bleibt frei von
HUD-Kacheln, Geist-Feld, Minikarte und STOP-Leiste. **Bibliothek**, **Kalender**, **Historie** (mit
Leistungs-/Trittfrequenzwerten ohne Lauf-Pace) und **Inselkarte** lassen sich nach Laufen und Radfahren filtern. Alle
Details und Screenshots stehen in [RAD.md](RAD.md#bedienung-in-der-oberfläche).

Beim Radtraining wählst du als Geist **Beste Fahrt** oder **Letzte Fahrt**. Hinweise in der Live- und 3D-Ansicht
sprechen von Mitfahrern und Fahren. In der Beenden-Rückfrage wählst du zwischen dem Speichern der Fahrt und
**Weiterfahren**.

## 6. Live-Ansicht

Die Seite **Live** zeigt in sehr großen Ziffern Tempo (km/h) und Pace, Steigung, Restzeit im Schritt, Distanz und
Herzfrequenz (mit Zone). Dazu erscheinen der aktuelle Schritt, die nächsten bis zu 3 Schritte (mit Dauer/Distanz,
Tempo/Pace und Steigung laut Plan), die **Gesamt-Restdauer** des Workouts (Restzeit, Rest-km oder „ca.“ bei
gemischten Workouts), ein Profil mit Positionsmarke und Hinweise. Dieselbe Schrittvorschau und Gesamt-Restdauer
stehen auch in der **3D-Ansicht** (auf dem Smartphone im Querformat kompakt nur der nächste Schritt); bei
„Strecke ablaufen“ erscheinen stattdessen der Routenfortschritt (bei gewählter Route oder der Standardroute eines
Inselkurses mit Wegenetz, sonst „offen“) sowie in der
3D-Ansicht unten links das mitlaufende Höhenprofil mit Vorschau. Unter dem Höhenprofil steht die Position und, bei gewählter
Route, die Restdistanz der Route („2,2 km · noch 7,8 km“); ohne Routenrest nur die Position („2,2 km“).

**Countdown am Schrittende (Laufen und Rad):** Läuft ein Workout, erscheinen in den letzten 10 Sekunden eines
Zeitschritts die Restsekunden (10, 9 … 1) groß und blinkend in der Bildschirmmitte, in der **Live**-Seite und in der
**3D-Ansicht**. Bei einem Distanzschritt erscheinen die Restmeter („35 m“, ab 10 m auf 5 m, darunter auf 1 m gerundet),
sobald sie beim aktuellen Ist-Tempo in höchstens 10 Sekunden erreicht sind; steht das Band oder ist das Tempo unbekannt,
bleibt die Anzeige aus. Das gilt auch für den letzten Schritt des Workouts. Kein Countdown gibt es bei offenen Schritten,
„Strecke ablaufen“ und Freiem Fahren, in der Pause, bei Verbindungsverlust und beim Nur-Beobachten. Die Anzeige ist reine
Darstellung: bei sichtbarer Weggabel-Auswahl (3D) steht die Zahl auf Desktop und Tablet weiterhin groß, mittig direkt über dem Abzweig-Panel (bei knappem Platz etwas kleiner), auf kleinen Smartphones (Breite unter 600 oder Höhe unter 500 Pixel) klein in dessen Kopfzeile, sodass sie nie Knöpfe oder +/− überdeckt; sie nimmt keine Klicks an, liegt unter Alarm-Bannern und verdeckt den STOP-/Pause-Knopf nie, und blinkt nicht,
wenn das Betriebssystem „Bewegung reduzieren“ eingestellt hat (dann steht die Zahl ruhig und groß).

Die bisherigen Höhenmeter werden während des Trainings aus Strecke und Steigung der aufgezeichneten Messwerte
berechnet und auf ganze Meter gerundet. Beim Radfahren stehen sie zur Verfügung, wenn eine Steigung vorliegt.
Zusammen mit den Live-Durchschnitten (**Ø-Pace** beim Laufen, **Ø-Tempo** und **Ø-Leistung** beim Rad sowie **Ø-HF**
bei verbundenem Gurt) erscheinen sie als eigene Kacheln auf der **Live**-Seite und als kompakte Zusatzzeile unter den
Kennzahlen im **3D-HUD** (z. B. „Hm ↑ 42 · Ø 6:05 (km 6:11) · Ø HF 158 (km 171)“ bzw. im Workout „(Segment …)“). Im
Workout gilt der Klammerwert für den aktuellen Schritt, bei „Strecke ablaufen“ und „Freies Fahren“ rollierend für den
letzten Kilometer (solange weniger als 1000 m zurückgelegt sind, über die bisherige Strecke). Pausen und Stillstand
zählen nicht; ohne HF-Gurt wird Ø-HF weggelassen. Am Smartphone im Querformat (844×390, 740×360) kürzt sich die
HUD-Zeile einzeilig („↑ 42 m · Ø 6:05 · HF 158“), damit Kreuzungswahl, +/−, Minikarte und STOP-Leiste frei bleiben.

| Knopf | Wirkung |
|---|---|
| **Pause** | Das Band **wird gestoppt** (STOP). Zeit und Plan stehen still. |
| **Fortsetzen** | Wartet, bis das Band ganz steht, **startet es neu** (Anlauf mit ca. 1,2 km/h) und setzt Tempo und Steigung des aktuellen Schritts wieder. Das kann bis ca. 20 Sekunden dauern; der Knopf zeigt „Band läuft an …“. |
| **Großes + / −** (neben bzw. unter den großen Ziffern) | Tempo-**Versatz in Prozent bis zum Trainingsende** (±5 % je Druck, wie beim Rad; bleibt in allen folgenden Schritten; Soll = Plan × Faktor, gekappt an der Grenze, insgesamt ±50 %); Anzeige „Tempo +5 % · 11,6 km/h“. Beim Rad stellt dasselbe + / − Gang, Intensität oder Zielleistung ein. Es erscheint nur, wenn es wirkt (siehe [Großes + und −](#großes--und--laufen-und-rad)). |
| **Steigung −0,5 / +0,5** | Steigungs-Versatz bis zum Trainingsende |
| **Versatz zurücksetzen** | Tempo- und Steigungsversatz auf 0, der Plan-Sollwert wird gesendet |
| **ERG-Modus an/aus** | Aus: die Software sendet kein Tempo/keine Steigung mehr, du steuerst am Laufband; der Plan läuft weiter und das Training wird aufgezeichnet. Wieder an: nach Rückfrage („Tempo wird auf X km/h gesetzt“) wird Plan + Versatz gesendet. |
| **Überspringen** | zum nächsten Schritt (im letzten Schritt: Training beenden) |
| **STOP / Pause** (roter Knopf unten) | **Band sofort anhalten:** nur STOP (die Steigung bleibt, wie sie ist) – das Training geht in **Pause** (nicht in den Abbruch). Dann **Fortsetzen** (wie nach „Pause“) oder **Training beenden** (mit Rückfrage, Lauf wird gespeichert). Ohne geladenes Training ist es nur ein STOP. |
| **Lange Pause** | Bleibt ein Training in der Pause (z. B. nach STOP, Browser zu), trennt der Dienst nach 10 min (`pause_disconnect_s`) die Verbindung zum Laufband bzw. zur Rolle, damit jemand anderes das Gerät ungestört nutzen kann. Das ist ruhig angezeigt („Laufband getrennt (lange Pause). „Fortsetzen“ verbindet neu.“, vorher „trennt in X min“), kein Alarm. **Fortsetzen** verbindet neu und setzt fort (schlägt das fehl, bleibt es pausiert, Meldung erscheint). Nach 30 min Pause (`pause_auto_finish_s`) wird das Training automatisch beendet und gespeichert („automatisch nach langer Pause beendet“; Workouts „abgebrochen“, „Strecke ablaufen“ „beendet“). Läuft das Band dann (z. B. an der Konsole), wird nicht beendet. |
| **Training beenden** (nur in der Pause, Band steht) | Rückfrage „Training wirklich beenden?“; danach wird der Lauf gespeichert (Historie, FIT, Garmin) und kann nicht fortgesetzt werden. In normalen Workouts steht der Lauf dann als „abgebrochen“, bei „Strecke ablaufen“ als „beendet“. |

### Großes + und − (Laufen und Rad)

Ein einziges Paar großer, halbtransparenter Flächen **+** und **−** ersetzt alle früheren Knöpfe mit ±-Angaben für Tempo, Leistung und Gang.
Was ein Druck bewirkt, hängt von der Lage ab (die Beschriftung klein unter dem Symbol und die Anzeige dazwischen zeigen es):

| Lage | Wirkung | Beschriftung | Anzeige |
|---|---|---|---|
| Laufen, Workout | Tempo ±5 % (restliches Workout) | „5 %“ | „Tempo +5 % · 11,6 km/h“ (Soll) |
| Laufen, „Strecke ablaufen“ | aktuelles Tempo ±5 % | „5 %“ | „10,5 km/h“ |
| Rad, Workout im ERG | Intensität ±5 % | „5 %“ | „Intensität +10 %“ / „±0 %“ |
| Rad, freies Fahren in ERG | Zielleistung ±5 % | „5 %“ | „160 W“ |
| Rad, Steigungsmodus (auch FreeRide-Abschnitt) | Gang ±1 | „Gang“ | „Gang 13/24 · +3,5 %“ |

- **Wann sichtbar:** nur wenn es wirkt: Training läuft (nicht in Pause, „bereit“ oder bei verlorener Verbindung), ERG an, Verbindung zum Pi steht;
  beim Laufen zusätzlich nur bei laufendem Band und vorhandenem Soll-Tempo. Sonst ist es ausgeblendet, damit nichts Großes im Weg ist.
  Grenzen für Tempo, Steigung und Leistung erzwingt wie immer der Server; bei „Strecke ablaufen“ ist die Fläche an der Grenze gedimmt.
- **Wo:** In **Live** direkt unter den großen Ziffern (Reihe − Anzeige +; auf dem Smartphone hochkant ohne Scrollen sichtbar). In **Strecke 3D**
  als Spalte am rechten Rand (+ oben, Anzeige, − unten), senkrecht mittig im freien Streifen zwischen den HUD-Kacheln und der Werkzeugleiste; die
  Minikarte rückt dafür links neben die Spalte, die Tempo-Tafel von „Strecke ablaufen“ steht links daneben. Auf dem Smartphone im Querformat
  (844×390, 740×360) fehlt die Höhe für eine Spalte: dort steht eine Reihe (− Anzeige +, Flächen 64 px) in der Lücke zwischen den HUD-Kacheln
  links und rechts, unter dem Geist-Feld. HUD-Kacheln, Kreuzungswahl, Minikarte, Werkzeugleiste und STOP-Leiste bleiben frei.
  Bekannte Grenze: Beim Laufen auf 740×360 ohne Vollbild reicht die Höhe nicht, wenn gleichzeitig Geist-Feld und Kreuzungswahl erscheinen
  (die Reihe überdeckt dann einen Rand der Kreuzungswahl); mit „Vollbild“ gibt es keinen Konflikt.
- **Tastatur** (Live und 3D, beide Sportarten): `+`, `=` und **Bild↑** erhöhen, `-` und **Bild↓** senken. Die **Pfeiltasten gehören der Kreuzungswahl**
  und verstellen nichts. In Eingabefeldern und mit Strg/Alt/Meta passiert nichts. **Ein Druck ist genau ein Schritt:** Die automatische
  Tastenwiederholung einer gehaltenen Taste wird ignoriert, und solange eine Anfrage läuft, werden weitere Drücke verworfen (nicht
  gepuffert; das gilt auch für schnelles Tippen auf die Flächen). Bluetooth-Präsenter und Schalthebel-Brücken, die Bild↑/Bild↓ senden,
  funktionieren damit; bleibt eine Taste hängen, ändert sich das Tempo trotzdem nur um einen Schritt.

Bilder: [Laufen 3D](img/plusminus_3d_lauf.png) · [Strecke ablaufen mit Tempo-Tafel](img/plusminus_3d_strecke_tafel.png) ·
[Laufen Live](img/plusminus_live_lauf.png) · [Smartphone quer 844×390](img/plusminus_phone_lauf_844x390.png) ·
[Smartphone quer 740×360](img/plusminus_phone_lauf_740x360.png) · Rad: [3D](img/rad_3d_erg.png), [Live Smartphone hochkant](img/rad_phone_live.png).

Nach einer **Pause** ist das Band wirklich still. Der Neustart braucht einen Moment – stelle dich während der Pause neben das Band bzw. auf die
Seitenränder und erst wieder aufs Band, wenn es sicher läuft. Das Training läuft auf dem Pi weiter, auch wenn du die Seite schließt oder
das WLAN kurz ausfällt; beim erneuten Öffnen siehst du den aktuellen Stand.

**STOP / Pause in allen Trainings (Entscheidung 01.12.2026):** Der rote Knopf sendet wie bisher sofort STOP, das Band hält an.
Das Training bleibt aber erhalten (Zustand „pausiert“). Abbrüche gibt es nur noch bei Sicherheitsfällen: Hardwarefehler,
Sicherheitsschlüssel gezogen, ein STOP, der bei laufendem Training nicht bestätigt wird, drei abgelehnte Befehle in Folge, ein Band, das nach
dem START nicht anläuft, sowie ein STOP während des Anlaufs (START). Bei Verbindungsverlust wird STOP nach der Wiederverbindung gesendet
(danach Pause). **Tempo-Grenze auch bei „ERG aus“:** Stellst du an der Konsole ein Tempo über der wirksamen Grenze ein (Nutzer, global),
setzt die App es per Tempo-Befehl auf die Grenze zurück (Hinweis, höchstens alle 3 s, nur bei laufendem Band); sonst sendet „ERG aus“
nichts. Im Zustand „nur beobachten“ bleibt es bei „nichts senden“.

Am Ende erscheint das Ergebnis mit einem Link zum Lauf in der **Historie**.

### Alarme und Warnton

Alarme erscheinen als farbiges Banner: **rot (blinkend)** = kritisch, gelb = Warnung, blau = Hinweis. Bei jedem
neuen kritischen Alarm ertönt ein Warnton, solange er aktiv ist alle 2 Sekunden. Der Browser erlaubt Ton aber
erst nach der ersten Berührung der Seite: Tippe nach dem Öffnen einmal irgendwo hin, sonst steht dort „Warnton
noch nicht freigeschaltet“. Der Schalter „Ton an/aus“ im Kopf wird im Browser gemerkt.

**Laute Alarme (rot, Ton) gibt es nur bei aktivem Training.** Ohne Training (Leerlauf) erscheinen
Verbindungs- und Statusmeldungen nur als blauer Hinweis ohne Ton. Ein nicht verbundenes Laufband ist ohne Training der
Normalzustand und erzeugt keinen Hinweis (**Einstellungen → Geräte** und 3D-Anzeige zeigen „verbindet beim Start“). Mit `connect_on_start = true` z. B. „Laufband noch nicht verbunden –
Verbindungsversuche laufen.“ oder „Zustand des Bandes noch unbekannt (keine Verbindung). Vor dem Training Band
prüfen.“. Auch „Band läuft (Bedienung an der Konsole) – die App beobachtet nur.“ ist ruhig: Du kannst direkt am Band
trainieren. Sobald ein Training startet, gelten die lauten Regeln. Typische Alarme im Training:

- **Verbindung zum Laufband verloren** – kritischer Alarm mit Ton, die Software verbindet automatisch neu. Danach:
  - Dauerte die Trennung **höchstens 10 Sekunden** (Einstellung `resume_window_s`) und läuft das Band, **läuft das
    Training weiter** (gelbe Warnung „Verbindung nach X s wiederhergestellt – Training läuft weiter“, Tempo und
    Steigung werden neu gesetzt).
  - War die Trennung länger und das Band läuft, erscheint das Popup **„nur beobachten“**: Die Software sendet nichts
    mehr, das Band läuft mit dem zuletzt eingestellten Tempo weiter und lässt sich über die **Konsole des Laufbands**
    bedienen. Du wählst **„Steuerung übernehmen“** (setzt Tempo und Steigung des Plans wieder, das Workout geht am
    selben Punkt weiter) oder **„STOP / Pause (Training pausieren)“**. Läuft das Band in der Zwischenzeit aus, wird das
    Training pausiert.
  - Steht das Band nach der Wiederverbindung, ist das Training pausiert (Fortsetzen mit START).
  - Hast du während der Trennung STOP gedrückt, wird der STOP nach der Wiederverbindung gesendet.
  - Gelingt das Wiederverbinden nicht, steht „Band physisch prüfen“ – dann **Not-Stopp-Schlüssel ziehen**.
  Hinweis: Das Band stoppt von selbst nur, wenn es einen leeren Lauf erkennt (ab 3 km/h). Bei Tempo unter 3 km/h
  ist das nicht sicher – der Not-Stopp-Schlüssel bleibt die Sicherung.
- **Status veraltet** – das Band antwortet nicht mehr auf Statusabfragen (kritisch). Die Software steuert dann
  nicht mehr (Popup „nur beobachten“, keine automatische STOP-Aktion); Antwortet das Band nach höchstens 15 s wieder,
  übernimmt die Software die Steuerung automatisch („Status nach x s wieder da“); danach „Steuerung übernehmen“
  erst, wenn das Band wieder antwortet. **STOP** wirkt trotzdem.
- **Hardwarefehler / Sicherheitsschlüssel gezogen** – Training wird abgebrochen.
- **„Verbindung zum Pi unterbrochen“** – dein Browser (nicht das Band) hat den Kontakt zum Pi verloren; das
  Training auf dem Pi läuft weiter, die angezeigten Werte sind nicht aktuell. Im Zweifel Band mit dem
  Not-Stopp-Schlüssel anhalten.
- **Band läuft (Bedienung an der Konsole)** (ruhiger Hinweis, kein Ton) – nach einem Neustart des Dienstes lief das
  Band noch. Es wird **nur beobachtet**, nicht automatisch gestoppt; das Popup bietet „Band stoppen (STOP)“ und
  „Weiter beobachten“. Erst wenn das Band steht, verschwindet der Hinweis und ein Training lässt sich wieder laden.
  „Zustand des Bandes noch unbekannt“ (Status nicht lesbar) erscheint nur als Hinweis ohne Popup; vor dem Training
  Band prüfen.

Bildschirm: Die Seite hält den Bildschirm während des Trainings an (auch über http, mit einem unsichtbaren
Video als Rückfall); es wird bei START, Fortsetzen usw. aktiviert. Steht oben „Bildschirm kann ausgehen – einmal
tippen“, genügt ein Tipp auf die Seite. Der Energiesparmodus des Telefons kann das trotzdem verhindern – dann den
Bildschirm-Timeout am Telefon verlängern.

**Änderungen an der Laufband-Konsole:** Stellst du Tempo oder Steigung am Laufband selbst um, übernimmt die Software
den Wert als Versatz bis zum Trainingsende (Hinweis „Konsole: Tempo 10,4 km/h → Versatz +0,4 km/h“) und kämpft nicht
dagegen an. Bei ERG aus wird nichts übernommen. Ob das MyRun solche Eingaben im Training annimmt und meldet, ist
am Gerät noch zu prüfen.

> **Lagunen-Atoll:** dritte Insel in der Auswahl (Routen Atollring, Stegpfad, Sandbankschleife, Große Lagunenrunde, siehe [LAGUNEN_ATOLL.md](LAGUNEN_ATOLL.md)); im Klaus-Archipel
> führt an der „Weggabel Atollbrücke“ (Klaus Island, Westküste) und der „Weggabel Brücke“ (Perlmuttkai) eine Brücke zwischen den Inseln. Die Musik wechselt dort zu Chillout.

> **Nebelinsel:** vierte Insel in der Auswahl (Nacht, Nebel, Glühwürmchen; Routen Nebelküste 9 km, Glühwürmchenwald, Leuchtfeuer-Schleife, Große Nebelrunde, siehe [NEBELINSEL.md](NEBELINSEL.md)).
> Im Klaus-Archipel setzt das **Nebelboot** (Laterne statt Speedboot) an der „Weggabel Nebelboot“ (Wrackstrand, Südküste von Klaus Island) bzw. am Laternenkai über; ohne Wahl bleibt es auf der Insel.
> Die Musik wechselt zur dunklen Chillout-Stimmung „Nebel“. Bei „Qualität niedrig“ entfallen Glühwürmchen, Sterne, Lichtstrahl und Geisterschiff.

### Klaus Island und Vulkaninsel: Route, Insel-Modus und Gelände (3D-Strecke)

Beim Wählen eines Trainings (**Training**, Schritt 3 „Training“, sowie im **Kalender**) wählst du die **3D-Strecke** in drei Schritten (anklickbare Karten, je Nutzer gemerkt):

1. **Strecke:** *Klaus Island* (Standard) oder *Vulkaninsel* (H16b, Routen Aschenküste, Lavafeldweg, Serpentinen zum Gipfel, Kraterrunde, Große Vulkanrunde, siehe [VULKANINSEL.md](VULKANINSEL.md)) mit der **Route** (Küstenrunde 10 km, Dorfrunde, Leuchtturmschleife, Gipfelrunde,
   Wrackstrand-Runde, Große Inselrunde oder **Stadion (400-m-Bahn)**, jeweils mit Länge) | *Workout-Strecke* (die Hügel folgen dem
   Workout; Häkchen „als Runde von x km“ macht daraus eine Runde) | *Keine 3D-Strecke*.
2. **Steigung** (nur Inseln): *aus dem Workout* (Standard) oder *aus dem Gelände der Insel* (mit Regler 0–100 %, siehe unten).
3. **Darstellung** (nur Inseln, bei Steigung aus dem Workout): *feste Kulisse* (Standard) oder *Weg folgt Band*.

An jeder Kreuzung ist der Weg der gewählten Route vorausgewählt („Vorgabe“); du kannst im 3D-Overlay trotzdem abbiegen, an der nächsten
Kreuzung gilt wieder die Route. Auch „Weg folgt Band“ hat Kreuzungen und Routen.

**Umkehren:** Die Inselwege sind in beide Richtungen begehbar. Im laufenden oder pausierten Training mit Wegenetz
wählt **Umkehren** in der 3D-Ansicht (Knopf in der unteren Leiste, bei naher Kreuzung auch in der Kreuzungsauswahl) oder
auf der Live-Seite die Gegenrichtung, auch mitten auf einem Weg. Die
Trainingsdistanz zählt weiter. An einer Kreuzung führt keine Abbiegevorgabe automatisch zurück auf den gerade
verlassenen Weg; zum Wenden nutzt du den Knopf. Auf Stegen ist Wenden möglich, während einer eigentlichen Fähr- oder
Brückenüberfahrt nicht. Zwischen zwei Wendungen liegt eine kurze Sperre. Das Wenden sendet keinen Befehl ans Laufband.

**Stadion:** Kurz hinter dem Start am Hafen zweigt die „Stadionzufahrt“ ab (Weggabel Stadion). Im Stadion am Salzmuschelkai (400-m-Bahn
mit Tribünen, Bar und dem Piraten-Sportfest im Innenraum) fragt die Kreuzung an der Ziellinie „Noch eine Runde“ oder „Zurück zur
Küste“; ohne Wahl geht es zurück zur Küste. Mit der Route **Stadion (400-m-Bahn)** startest du direkt auf der Bahn und läufst Runden, bis
du abbiegst. Zufahrt und Bahn sind flach, im Geländemodus bleibt die Steigung dort bei 0 %. Die frühere Auswahl „400-m-Bahn“ gibt es nicht
mehr; gemerkte Werte werden zu Klaus Island mit der Route Stadion, alte Läufe bleiben in der Historie lesbar.

**Klaus-Archipel und Fähre (H16a):** Als Strecke gibt es auch das *Klaus-Archipel*: Du wählst die **Startinsel** und eine **Route** (Inselroute oder
Archipel-Route: *Fähre zur Vulkaninsel*, *Inselhüpfer* usw.). Am Salzmuschelkai (Klaus Island, etwa 170 m nach dem Start) und am Aschenkai (Vulkaninsel,
30 m nach dem Start) steht die Kreuzung **Weggabel Fähre**: *Weiter auf der Küste* (Vorgabe, ohne Wahl bleibst du auf der Insel) oder die Fähre zur anderen Insel. Wer
abbiegt, läuft über den Steg aufs Speedboot; die Überfahrt ist eine **20-m-Strecke ohne Unterbrechung des Laufens** (die Figur steht an Bord, kurze Überblendung), danach
läufst du auf der anderen Insel weiter, dort wieder mit der Kreuzung für die Rückfahrt. Steg und Überfahrt sind flach (im Gelände-Modus 0 %). Insel-Modus, Geist und
Abzeichen („Erste Überfahrt“) funktionieren wie auf den Inseln; die Inselkarte hat den Eintrag *Klaus-Archipel (Übersicht)*. Die Routen jeder Insel sind weiter direkt wählbar.

Die Vulkaninsel hat Serpentinen bis etwa 10 %; im Modus „aus dem Gelände der Insel“ gelten wie immer die Grenzen (Nutzer-/Gerätelimit, Rampe, bergab 0 %). Der Insel-Modus lässt sich im Lauf umschalten, die Insel bleibt gleich.

| Insel-Modus | Steigung am Band |
|---|---|
| **Kulisse** (`island_fixed`) | aus dem Workout (+ Versatz), feste Hügel |
| **Weg folgt Band** (`island_follow`) | aus dem Workout (+ Versatz) bzw. von Hand, der Weg hebt sich live mit der echten Bandsteigung |
| **Gelände** („Insel steuert Steigung“, `island_terrain`) | aus dem **Gelände**: Steigung des Wegs ca. 40 m voraus, bergab 0 %, in 0,5-%-Stufen, höchstens alle 5 s geändert (+ Versatz); Tempo bleibt aus dem Workout |

Beim Modus Gelände stellst du die **Gelände-Steigung 0–100 %** ein (Stärke; 100 % = echte Geländesteigung, 0 % = flach). Die
Höchststeigung deines Profils und alle Sicherheitsgrenzen gelten weiter; die Steigung wird nur bei laufendem Band gesetzt.

**Höhenausgleich bei „Weg folgt Band“:** Lokal siehst du immer die echte Bandsteigung (bergab/bergauf wie am Band). Damit der Weg bei langen
Bergauf-Workouts (z. B. 30 min mit 8 %) nicht zu einem meterhohen Kamm wächst, zieht sich seine aufsummierte Zusatzhöhe über die Strecke langsam zur
Inselhöhe zurück (Abklinglänge etwa 600 m) und bleibt dargestellt unter etwa 72 m. Nahe dieser Grenze flacht der Weg sichtbar ab; die Bandsteigung selbst
ändert sich dadurch nie – es ist reine Darstellung. Hält eine Steigung oder ein Gefälle an (länger als etwa 150 m), wird sie weniger überhöht dargestellt (von etwa dreifach auf nahezu die echte Bandsteigung), damit sie länger sichtbar bleibt; kurze Hügel und Intervalle bleiben voll überhöht, nach dem Anstieg kehrt die Überhöhung über einige hundert Meter zurück. Technik: [3D.md](3D.md#höhenausgleich-bei-weg-folgt-band).

**Umschalten während des Laufs:** Auf der Live-Seite und in der 3D-Ansicht gibt es den Umschalter **Insel-Modus** (Kulisse / Weg
folgt Band / Gelände) mit dem Regler für die Stärke. Ändert der Wechsel die Bandsteigung, fragt die Oberfläche vorher: „Steigung wird
auf x % gesetzt“ – erst nach **Wechseln** wird gesendet. Position und gewählte Wege bleiben beim Wechsel erhalten, die 3D-Ansicht lädt
die Szene neu. **ERG aus:** der Umschalter bleibt bedienbar, es werden aber keine Steigungsbefehle gesendet (Hinweis „ERG aus – keine
Steigungsbefehle“); die Insel wird nur abgelaufen, die Steigung stellst du an der Konsole ein.

Die **Höhe in der FIT-Datei** kommt immer aus der tatsächlichen Bandsteigung, nie aus dem Gelände.

### 3D-Ansicht: Werkzeugleiste, ERG und Minikarte

- **Werkzeugleiste unten:** Enthält Insel-Modus, ERG, Karte, Mitläufer, Klang, Sprüche, Vollbild, Kamera und Qualität (bei „Strecke ablaufen“ auch die Tempo-Tafel mit der Schnellwahl). Das **große + / −** am rechten Rand gehört nicht zur Leiste und bleibt sichtbar, solange es wirkt ([Großes + und −](#großes--und--laufen-und-rad)). Nach 5 Sekunden ohne Eingabe blendet sie weich aus und erscheint bei Mausbewegung, Antippen oder Tastendruck wieder; solange ein Menü offen ist oder der Zeiger darauf liegt, bleibt sie sichtbar. Der rote **STOP-Knopf** bleibt immer sichtbar.
- **ERG in der 3D-Ansicht:** Über „ERG: an / aus“ in der Werkzeugleiste schaltest du ERG sofort aus; beim Wiedereinschalten fragt die App aus Sicherheitsgründen mit dem nächsten Soll-Tempo und der Steigung nach (genau wie auf der Live-Seite).
- **Statusanzeigen:** Grüne Verbindungs- und Betriebsbadges („Pi verbunden“, „Band verbunden“, „ERG an“) blenden nach kurzer Zeit aus und erscheinen bei Bewegung oder Änderungen wieder. Ohne Training erscheint das Band-Badge neutral „Laufband: verbindet beim Start“ und blendet ebenfalls aus. Störungen oder Warnzustände („Pi getrennt“, im Training „Band getrennt“, „verbindet …“, „ERG aus“) bleiben immer sichtbar.
- **Minikarte:** Die runde, halbtransparente Karte unten rechts zeigt Insel, Wege, deine bisher gelaufene Strecke, deine Position mit Blickrichtung und Mitläufer. Über **„Karte“** in der Werkzeugleiste schaltest du sie ein oder aus (wird im Browser gemerkt). Details: [3D.md](3D.md#bedienleiste-statusanzeigen-erg-knopf-und-minikarte).

### Strecke ablaufen (Start per App, Tempo an App oder Konsole)

Auf der Seite **Training** (Schritt 3 „Training“) gibt es unter **„Freies Training“** die Wahl **„Strecke ablaufen“**: kein Workout, sondern Insel und Route
(z. B. Klaus Island, Gipfelrunde), optional ein Geist. Die Steigung kommt immer aus dem Gelände der Route (Stärke-Regler);
das Band startest du **mit „Start“ in der App**, das Tempo stellst du danach in der App **oder** an der Konsole ein.
(Grund, Gerätetest 01.12.2026: Sobald sich die App als Fernsteuerung angemeldet hat, ignoriert die Konsole des MyRun die
Starttaste. Der Start an der Konsole bleibt nur als Rückfall, falls ein Gerät ihn doch zulässt.)

1. In Schritt 4 (**Gerät**) lädt und verbindet die App das Laufband. In Schritt 5 (**Start**) – sowie bei Bedarf auf der Live-Seite –
   setzt du das Häkchen „Das Band ist frei …“ und drückst **START** (danach wechselt die App direkt in die 3D-Ansicht;
   Live-Seite zeigt den Hinweis „Strecke ablaufen: mit „Start“ das Band starten. Tempo per App oder Konsole, Steigung aus dem Gelände.“) –
   derselbe START wie bei Workouts (Sicherheitsprüfung, Anlaufen, dann „läuft“).
2. Nach dem Anlaufen sendet die App **keinen Tempo-Befehl**: Das Band läuft mit dem Starttempo des Geräts. Die App setzt nur die
   Steigung nach dem Gelände (nur bei laufendem Band, mit den üblichen Grenzen). Liegt das Tempo (Konsole) über der wirksamen
   Grenze (Nutzer, global), setzt die App es auf die Grenze zurück und weist darauf hin.
   **Tempo in der App** (Live-Seite und kompakt in der 3D-Ansicht, nur bei laufendem Band, Zustand „läuft“ und ERG an):
   das **große + / −** ändert das Soll am Band um ±5 % des aktuellen Tempos (mindestens 0,1 km/h; Anzeige z. B. „10,5 km/h“),
   die Schnellwahl setzt **10 km/h · 6:00 min/km**,
   **12 km/h · 5:00 min/km** oder **15 km/h · 4:00 min/km** (3D: Tafel über „Tempo“ in der Werkzeugleiste). Alles läuft über die Sicherheitsprüfung: Über der wirksamen
   Grenze (Nutzer, global) sind die Schnellwahl-Knöpfe deaktiviert („Grenze <Wert> km/h“) und das + gedimmt; der
   Server kappt zusätzlich auf die Grenze. Konsole und App sind gleichberechtigt, der letzte Wert gilt.
3. **Pause:** der rote STOP-Knopf („STOP / Pause“), „Pause (STOP)“ oder Stop an der Konsole (Zeit und Distanz halten an).
   **Weiter** mit dem Knopf **„Weiter“** (die App wartet, bis das Band steht, sendet START, das Band läuft an). Das zuletzt
   eingestellte Tempo wird **nicht** wiederhergestellt (Sicherheit: kein ungewolltes Hochfahren): Hinweis „Tempo per App oder Konsole
   einstellen“. Erkennt die App in „bereit“ oder Pause ein laufendes Band (Start an der Konsole, falls das Gerät es zulässt),
   beginnt bzw. setzt sie das Training ohne eigenen START fort; ein „Start“-Klick in diesem Moment sendet keinen zweiten START.
4. **Beenden** nur in der Pause über „Training beenden“ mit Rückfrage; der Lauf wird dann gespeichert. Es gibt kein
   Zeitlimit und kein automatisches Ende (auch nicht nach langem Stillstand oder am Routenende, Runden laufen weiter).
5. „ERG aus“ heißt hier: keine Steigungsbefehle und kein großes + / − mehr; nur die Kappung eines Konsolen-Tempos über der Grenze bleibt (wie in allen Modi mit ERG-Schalter).
6. Bei „Strecke ablaufen“ zeigen Live- und 3D-Ansicht den Fortschritt der gewählten Route oder, ohne Routenwahl
   auf einem Inselkurs mit Wegenetz, der Standardroute der Startinsel
   (`Route: … von … km · noch … km` mit Fortschrittsbalken), nach dem Ziel **„Route geschafft“** (und weiter offen
   `offen · x km`) sowie bei Abweichung oder Wenden **„abseits der Route“** (bei Rückkehr auf die Route in
   Routenrichtung zählt der Rest wieder); ohne verfügbare Route bleibt es bei **„offen“**. In der 3D-Ansicht erscheint
   unten links das mitlaufende Höhenprofil mit Vorschau.

Der Gerätetest (01.12.2026) bestätigt: Der MyRun nimmt Steigungsbefehle an. Lehnt er sie dennoch dreimal in Folge ab, stellt die App die Steigungsbefehle ein (Hinweis), das Training läuft weiter.

![Laden](img/strecke_ablaufen_laden.png) ![Bereit](img/strecke_ablaufen_live_bereit.png)
![Lauf](img/strecke_ablaufen_lauf.png) ![Pause](img/strecke_ablaufen_pause.png)
![Rückfrage](img/strecke_ablaufen_beenden_rueckfrage.png)
![Tempo per App](img/strecke_ablaufen_tempo.png) ![Tempo in der 3D-Ansicht](img/strecke_ablaufen_tempo_3d.png)

**Pace neben dem Tempo:** Überall, wo Tempo oder Durchschnittstempo steht (Live-Seite, 3D-Einblendung, Übersicht und Bild am
Trainingsende, Historie, Einstellungen → Geräte, Beobachten, CLI `history show`), steht zusätzlich die Pace in min/km (bei Tempo 0 „–:––“).

### Geister-Läufer (Tempomacher)

Beim Wählen einer Einheit unter **Training** (Schritt 3 „Training“) oder im **Kalender** kannst du den **Geister-Läufer** wählen. *Bester Lauf* und
*Letzter Lauf* vergleichen frühere Läufe desselben Nutzers auf derselben 3D-Strecke ab 500 m. *Feste Pace* (mm:ss,
2:30 bis 15:00 min/km) geht auch ohne 3D-Strecke. Die Auswahl wird je Nutzer gemerkt. Unter dem Feld steht, welcher
frühere Lauf gemeint ist. Gibt es noch keinen passenden Lauf, zeigt die App einen Hinweis und lädt das Training ohne Geist.

Aufzeichnungen mit Gegenrichtung oder Wenden kannst du unter **Aufzeichnung mit Gegenrichtung** gezielt auswählen.
Der Geist folgt dann seiner gespeicherten Strecke. Der Vergleich wird nur angezeigt, solange deine gelaufene Strecke zur
Aufzeichnung passt. Die automatische Auswahl für *Bester Lauf* und *Letzter Lauf* verwendet die bisherigen Vorwärtsläufe;
der Geist mit fester Pace folgt deiner Strecke.

Der Geist läuft nur als **Anzeige**: In der 3D-Ansicht als durchscheinende Figur mit Schild („Geist · +12 m“) und oben mittig
„Geist: 12 m hinter dir · 3 s“ (grün = du bist vorn, orange = Geist vorn), auf der Live-Seite als Kachel „Geist“. Er läuft nur, wenn
du läufst (Pause hält ihn an) und steuert das Laufband nie. In größerer Entfernung wird die Figur für bessere Sichtbarkeit
allmählich vergrößert; das Schild bleibt über ihr. In der Historie steht am Ende z. B. „Geist (Pace 6:00 min/km): 120 m voraus“.

### Mitläufer (Bots)

Auf der Live-Seite die Karte **Mitläufer (Bots)** aufklappen (oder in der 3D-Ansicht das Menü **Mitläufer** in der Werkzeugleiste) und
**Aus**, **Wenige (3)**, **Mittel (6)** oder **Viele (12)** wählen. Die Bots laufen nur in der 3D-Ansicht, ungefähr in deinem Tempo mit langsamen
Schwankungen; die Einstellung gilt für deinen Nutzer und lässt sich auch im Training ändern. Das Laufband wird dadurch nie gesteuert. Auf der
Karte stehen im Training die Folger mit ihrem Abstand. Fällt die Bildrate dauerhaft ab, reduziert die 3D-Ansicht auf „Wenige“ (mit Hinweis).
Details: [3D.md](3D.md#mitläufer-bots).

### Sprüche und Laufduell

Beim Laufen kommentiert der **Papagei** den Lauf (Start, volle Kilometer, Pause und Weiter, Stadion, Gipfel, Ziel) und – mit Geist –
den Abstand. Auch Kraterrand, Lavafeld, Stegpfad und Delfinbucht, Brücke, Fähre und Nebelboot sowie Glühwürmchen,
Geisterbucht und Leuchtfeuer haben eigene Sprüche. Der **Geisterkapitän** (nur mit Geist) fordert dich zu Beginn eines
schnelleren Intervalls heraus und sagt am Ende, ob
du das Tempo gehalten hast; beantwortet wird das Duell durch Laufen, nicht durch Antippen. In der 3D-Ansicht erscheint der Spruch
etwa 6 Sekunden als Sprechblase oben mittig, auf der **Live-Seite** steht der letzte Spruch in einer Zeile unter der Statuszeile.
Über das Menü **Sprüche** (3D-Werkzeugleiste und Live-Seite) schaltest du Sprüche aus, wählst die Häufigkeit (selten alle 90 s,
normal 45 s, oft 20 s) und schaltest den Geisterkapitän ab; die Einstellung gilt je Browser. Das Laufband wird dadurch nie gesteuert. Vorlesen und Klänge
stehen im Menü **Klang** (nächster Abschnitt).

### Klang: Signale, Musik, Vorlesen

Über das Menü **Klang** (3D-Werkzeugleiste und Live-Seite, neben „Sprüche“) stellst du die Lautstärke ein (Standard 50 %) und schaltest
**Signale** (Standard an: Kanonenschuss zum Start, Schiffsglocke beim Intervallwechsel, Glasen bei jedem Kilometer, Fanfare im Ziel, im Stadion
Jubel bei der La-Ola), **Musik** (Standard aus: eigene Seemanns-Stimmung, ruhig beim Einlaufen/in der Erholung, treibend bei schnelleren
Abschnitten, aus bei Pause), **Sprüche vorlesen** (Standard aus, braucht eine deutsche Stimme im Browser) und **Kanone auch beim Intervallwechsel**
ein oder aus. **Probe hören** spielt zum Prüfen kurz Glasen und Glocke. Der Ton wird erst nach der ersten Berührung des Bildschirms frei.
Der **Alarmton hat immer Vorrang**: Solange ein kritischer Alarm (z. B. Verbindungsverlust) aktiv ist oder „Ton aus“ oben gewählt ist, sind
Musik, Signale und Vorlesen sofort stumm; der Klang ist immer leiser als der Alarmton. Alle Klänge entstehen im Browser, es werden keine
Dateien geladen. Die Einstellung gilt je Browser. Auch hier gilt: Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.

### Schatzkarte und Abzeichen

Auf der Seite **Inselkarte** zeigt **Meine Schatzkarte** (mit Nutzerwahl), welche Wege der Insel du schon gelaufen bist: gelaufene Wege sind
farbig (je öfter, desto kräftiger), alles andere liegt im gestrichelten „Nebel“; oben steht, wie viel Prozent des Wegenetzes du schon
kennst, und an erreichten Orten (Gipfel, Leuchtturm, Dorf, Riff, Stadion) liegt eine Truhe. Darunter stehen deine **Abzeichen**: Küstenrunde
und andere Routen, Orte, 1/5/10 km und Halbmarathon, Geist geschlagen, Duell gehalten, **Goldene Truhe** für eine persönliche
Bestleistung auf derselben Strecke (ab dem zweiten Lauf dort). Es gibt auch ein geheimes Abzeichen: eine **Gummiente** liegt irgendwo
am Wegrand und taucht erst in der Karte auf, wenn du sie gefunden hast (in der 3D-Ansicht erscheint beim Vorbeilaufen „Gummiente
gefunden!“). Am Trainingsende zeigt die Live-Seite die neuen Abzeichen, in der Historie steht je Lauf „Neu erhalten“. Ausgewertet wird
beim Speichern des Laufs auf dem Pi; die Daten liegen nur lokal. Einmal verdiente Abzeichen bleiben dauerhaft, auch wenn du den Lauf
löschst. Die Wege auf der Karte (Abdeckung, gelaufene Wege, erreichte Orte) zeigen immer nur die vorhandenen Läufe: Sie werden beim Löschen eines
Laufs sofort und bei jedem Start der App im Hintergrund neu berechnet. Einen Knopf „Neu berechnen“ gibt es nicht mehr (nur noch für Technik:
`myrun-training badges rebuild --user ID`).

### Aktivitätsfotos

Im Nutzerprofil lassen sich automatische Fotos einschalten (Standard: an), die Höchstzahl von 3 bis 30
festlegen (Standard: 12) und das Anhängen an Garmin separat ein- oder ausschalten (Standard: an). Die
Einstellung für Übersichts- und Diagrammbild bleibt eigenständig.

Für Aufnahmen eine 3D-Strecke wählen und **Strecke 3D** sichtbar geöffnet lassen. Vor dem Start entsteht
ein Inselüberblick, danach Bilder am Start, im Ziel und an wichtigen Orten. Zwischen Fotos von Orten liegen
mindestens 60 Sekunden Trainingszeit; drei Plätze sind für Übersicht, Start und Ziel reserviert. Es können
weniger Bilder entstehen, wenn Orte fehlen oder die Ansicht nicht sichtbar ist. Nach dem Lauf zeigt die
Historie die Fotos und eine Karte der gelaufenen Spur mit Fotopunkten; dort lassen sie sich lokal herunterladen.
Die Karte zählt nicht zur gewählten Höchstzahl der Fotos. [Technische Einzelheiten](3D.md#aktivitätsfotos)

## 7. Historie und FIT-Download

Unter **Historie** erscheinen die Läufe je Nutzer, neueste zuerst, mit Ergebnis (beendet/abgebrochen), Dauer,
Distanz und Garmin-Status. Ein Lauf zeigt das Diagramm (Tempo Ist/Soll, Steigung, Herzfrequenz), Runden je
Schritt, Alarme und neue Einträge des Fehlerspeichers. Die Übersicht zeigt auch Insel und Route sowie neu erhaltene Abzeichen.
Diese stehen mit Symbol und Namen auch im Übersichtsbild.

Die Streckenskizze in Historie und Übersichtsbild schließt nur geschlossene Kursumrisse; die gelaufene Spur bleibt offen.
Möglich sind:

- **CSV herunterladen** (Rohdaten je Sekunde),
- **FIT herunterladen** (`activity.fit`, Standardformat für Trainingsdaten),
- **FIT für Garmin** (für den Upload umgeschriebene Datei, siehe unten),
- **Übersichtsbild und Diagramme** ansehen, herunterladen, teilen (am Trainingsende erscheint dieselbe Übersicht
  schon auf der Live-Seite); vorhandene Bilder können in der Historie neu erzeugt werden,
- **Löschen** des Laufs.

Bei sehr schmalen Bildschirmen zeigt die Rundentabelle nur Schritt, Zeit, Pace und Herzfrequenz; alle Werte stehen
im Übersichtsbild.

Die FIT-Datei wird am Ende jedes Trainings automatisch erzeugt und bleibt lokal auf dem Pi.

## 8. Garmin Connect (optional)

Nur mit installiertem Extra (`--with-garmin`, siehe [INSTALLATION.md](INSTALLATION.md)). Die Anbindung nutzt
eine **inoffizielle Schnittstelle**, die Garmin ändern oder sperren kann; die FIT-Datei geht dadurch nie
verloren.

1. **Einstellungen → Nutzer → Bearbeiten → „Garmin Connect“.** Gerät wählen (Standard Forerunner 965), Seriennummer leer lassen
   oder passend eintragen, „Garmin-Einstellungen speichern“.
2. **Anmelden:** E-Mail und Passwort eingeben, „Anmelden“; fragt Garmin nach einem MFA-Code, erscheint ein Feld
   dafür. Das Passwort wird nicht gespeichert, nur ein Token; danach steht dort „hinterlegt“. Die Anmeldung
   läuft über http im Heimnetz – lieber am Pi per `myrun-training garmin login --user ID`, wenn du dem Netz
   nicht traust.
3. **Upload:** In der Historie beim Lauf „Zu Garmin hochladen“ (bzw. „Erneut hochladen“). Wer es automatisch
   will, schaltet „Nach dem Training automatisch hochladen“ ein (Standard aus). Status: läuft, hochgeladen, bereits
   vorhanden, fehlgeschlagen, übersprungen (Läufe unter 30 s bzw. 20 m).
4. **Bilder:** Nach dem Upload kann die App die Standardbilder sowie die separat einstellbaren Aktivitätsfotos
   anhängen (beide Schalter standardmäßig an). Insgesamt höchstens zehn Bilder, einschließlich vorhandener
   fremder Anhänge; bei einem Duplikat oder fehlender Aktivitäts-ID keine Bilder. „Bilder erneut anhängen“
   steht in der Historie. Strava bekommt keine Bilder.
5. **Abmelden** löscht das Token. Zeigt die Seite „abgelaufen – neu anmelden nötig“, melde dich neu an.

Einzelheiten: [GARMIN.md](GARMIN.md).

## 8a. Strava nachbessern (optional)

Kein eigener Upload: Die Läufe erreichen Strava über Garmin. Der Pi kann danach Name, Beschreibung (Insel, Route,
Distanz, Höhenmeter, neue Abzeichen) und „Virtueller Lauf“ der angekommenen Aktivität setzen. Einmal die Strava-API-App
einrichten (Client-ID/Secret unter **Einstellungen → Nutzer → Bearbeiten → „Strava“**, Callback-Domain beachten), dann **„Mit Strava
verbinden“** und den Schalter „Nach dem Lauf bei Strava nachbessern“ (Standard aus) einschalten. In der Historie gibt
es zusätzlich den Knopf „Bei Strava nachbessern“. Fotos sind über die Strava-API nicht möglich.
Schritt für Schritt: [STRAVA.md](STRAVA.md).

## Simulator-Schalter (vorübergehend, Entwicklung)

Unter **Einstellungen → Geräte** schaltet die Karte „Simulator (Entwicklung, vorübergehend)“ zwischen Simulator und
echtem Laufband um – ohne Konfiguration, immer sichtbar. Das Umschalten geschieht per **Neustart des Dienstes**
(Rückfrage vorher): Der Dienst legt bzw. löscht die Merker-Datei `<data_dir>/dev-sim` und beendet sich geordnet
(Exit-Code 75); systemd (`Restart=on-failure`) startet ihn neu, die Seite lädt dann von selbst neu. Ohne systemd
(Entwicklung) endet der Dienst nur und muss von Hand gestartet werden. Nach dem Neustart verbindet sich der Dienst
nicht von selbst mit dem Laufband.

- Gesperrt nur während eines Trainings mit **echter Hardware** (Entscheidung des Nutzers 04.12.2026). Den Simulator
  abschalten geht immer; ein laufendes Simulator-Training beendet der Neustart (STOP, der Lauf wird gespeichert).
  Läuft das Band nur beobachtet oder ist sein Zustand unbekannt, erscheint ein Hinweis (auch in der Rückfrage), aber
  keine Sperre – Band dann vorher physisch prüfen.
- Ist der Simulator per `--sim` erzwungen (systemd-Override), kann nicht auf das echte Laufband gewechselt werden.
- Läufe im Simulator tragen in `summary.json` `"simulated": true`, in der Historie das Abzeichen „simuliert“ und
  werden **nicht automatisch** hochgeladen (Garmin/Strava); der manuelle Upload bleibt möglich.
- Dieser Schalter wird nach der Entwicklungsphase vollständig entfernt (`web/devsim.py`,
  `static/pages/devsim_panel.js`).

## Bedienung per Kommandozeile

Ohne Weboberfläche geht es auch im Terminal (am Pi oder per SSH). Aufruf auf dem installierten Pi, Dienst
vorher anhalten (`sudo systemctl stop myrun-training`), weil das Band nur eine Verbindung annimmt:

```bash
sudo /opt/myrun_training/venv/bin/myrun-training status                     # Zustand, kein START
sudo /opt/myrun_training/venv/bin/myrun-training run --speed 2 --duration 30
sudo /opt/myrun_training/venv/bin/myrun-training train --user anna --workout intervalle-5x3min
sudo /opt/myrun_training/venv/bin/myrun-training history list --user anna
```

Beim Training: `p` Pause/Fortsetzen, `n` nächster Schritt, `+`/`-` Tempo, `u`/`d` Steigung, Enter oder `s`
**STOP**. Alle Befehle, Optionen und Rückgabewerte: [CLI.md](CLI.md). Zum Ausprobieren ohne Band: Option
`--sim` vor den Unterbefehl, z. B. `myrun-training --sim train --user anna --workout einlaufen-20min`.
