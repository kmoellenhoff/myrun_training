# TrainingPeaks in MyRun

TrainingPeaks-Läufe lassen sich als einzelne Workout-Dateien in MyRun importieren. Ein Kalenderabo
über Intervals.icu kann zusätzlich die Termine aus TrainingPeaks Premium anzeigen. Dieser Weg ist
durch die Anbieter dokumentiert. Die Anzeige in MyRun wurde mit keinem TrainingPeaks-Konto getestet.

## Einzelne Läufe importieren

1. In TrainingPeaks im Kalender eine Laufeinheit öffnen, die mit dem **Workout Builder** erstellt wurde.
   In der Schnellansicht oben rechts **Export** wählen und die geplante Einheit als FIT herunterladen.
   Je nach Art der Vorgaben bietet TrainingPeaks auch ZWO an. Für Herzfrequenz- und zeitbasierte
   Pace-Workouts steht laut FAQ nur FIT zur Verfügung.
   [TrainingPeaks-Exportanleitung](https://help.trainingpeaks.com/hc/en-us/articles/115000325647-Structured-Workout-sync-and-Manual-Export),
   [Export-FAQ](https://help.trainingpeaks.com/hc/en-us/articles/115001844087-Structured-Workout-Export-FAQs)
2. In MyRun unter **Bibliothek → ZWO, FIT oder JSON importieren** die Datei auswählen und anschließend
   die Importhinweise, Intervalle und das aufgelöste Tempo in der Vorschau prüfen. Bei FIT kann MyRun
   Zeit, Distanz, einfache Wiederholungen und konkrete Tempobereiche übernehmen. Bei einem Tempobereich
   verwendet MyRun den Mittelwert. [MyRun-Bedienung](BEDIENUNG.md#4-workout-wählen-importieren-oder-erstellen)

## Kalenderabo über Intervals.icu

1. In TrainingPeaks Premium unter **Settings → Account → Calendar** die Webcal-Adresse kopieren.
   Der Feed umfasst die vergangenen fünf und kommenden 14 Tage. Änderungen können laut TrainingPeaks
   bis zu 24 Stunden benötigen.
   [TrainingPeaks-Kalenderabo](https://help.trainingpeaks.com/hc/en-us/articles/204072184-Sync-your-calendar)
2. In Intervals.icu im Kalender **Options → Add Calendar** öffnen und die Adresse hinterlegen.
   Die private Adresse nur dort eintragen und aus Screenshots, Logs und dem Repository heraushalten.
   [Intervals.icu-Kalenderimport](https://forum.intervals.icu/t/plan-the-training-calender-import-from-csv/51797/2)
3. MyRun mit demselben Intervals.icu-Konto verbinden und unter **Kalender** die Woche aktualisieren.
   MyRun zeigt die Termine an, die Intervals.icu als geplante Laufeinheiten an seine API liefert.
   Das Kalenderabo überträgt Angaben wie Titel, Beschreibung, Sportart und geplante Dauer. Für
   die Vorschau, das direkte Laden und **In Bibliothek übernehmen** braucht MyRun zusätzlich eine geplante
   FIT-Datei von Intervals.icu.
   Bei fehlender Datei die Einheit wie oben direkt aus TrainingPeaks exportieren. Die nativen
   Intervalle aus dem Workout Builder fehlen im Kalenderfeed.
   [MyRun-Kalender einrichten](BEDIENUNG.md#trainingskalender-mit-pushing-limits),
   [TrainingPeaks-Import in Intervals.icu](https://forum.intervals.icu/t/trainingpeaks-calendar-import-improved/83),
   [Inhalt des Kalenderfeeds](https://forum.intervals.icu/t/workout-sync-from-trainingpeaks/3681/9)

## Direkte Schnittstelle

TrainingPeaks ermöglicht zugelassenen Partnern, geplante und strukturierte Workouts abzurufen.
Der Zugang setzt die Freigabe als Entwickler einer kommerziellen Fitnessanwendung oder eines
Fitnessgeräts voraus. Für private Anwendungen vergibt TrainingPeaks laut Hilfecenter keinen
API-Zugang. Das Antragsformular meldet zum 28. November 2026 außerdem einen Aufnahmestopp für neue
Partner während Wartungsarbeiten. Für MyRun stehen damit der Dateiimport und das Kalenderabo zur Verfügung.
[API-Hilfecenter](https://help.trainingpeaks.com/hc/en-us/articles/234441128-TrainingPeaks-API),
[Partner-API](https://www.trainingpeaks.com/blog/an-update-on-trainingpeaks-partner-api/),
[Antragsformular](https://api.trainingpeaks.com/request-access)
