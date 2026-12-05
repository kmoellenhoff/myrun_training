# FIT-Export, Fit File Faker und Garmin-Upload (Phase 5)

Auftrag: [auftraege/PHASE5.md](auftraege/PHASE5.md). Recherche und Entscheidungen: [PLAN.md](PLAN.md) Abschnitt 4.
Code: `src/myrun_training/fit/export.py` (FIT schreiben), `src/myrun_training/fit/garmin.py` (Fit File Faker,
Anmeldung, Upload), Haken in `engine/runner.py` (`on_saved`) und `history.py` (`export_fit`).

> **Die Garmin-Anbindung ist eine inoffizielle Schnittstelle.** `garminconnect` ahmt die Anmeldung der Garmin-
> Connect-Apps nach; Garmin kann sie jederzeit ändern oder sperren. Die FIT-Datei jedes Trainings bleibt
> immer lokal auf dem Pi erhalten, ein fehlgeschlagener Upload ist nie ein Verlust und lässt sich wiederholen.
> Das Umschreiben der Datei auf ein Garmin-Gerät (Fit File Faker) täuscht Garmin Connect ein Gerät vor – das
> geschieht bewusst und nur für das eigene Konto.

## Ablauf

```
Training endet ─► Historie speichern (samples.csv, summary.json)
               ─► activity.fit erzeugen (fit-tool, manufacturer development)          [immer]
               ─► Auto-Upload an und Token vorhanden? ─► Hintergrund-Thread:
                     activity_garmin.fit (Fit File Faker) ─► Anmeldung mit Token ─► upload_activity
                     Status in summary.json: upload {state, message, t, activity_id, images {state, message}}
                     ─► Upload ok? ─► freigegebene Standardbilder und Aktivitätsfotos anhängen
```

Davor (immer, unabhängig von Garmin) erzeugt das Training `overview.png` und `charts.png` in der Historie
(siehe „Bilder zur Aktivität“).

- **FIT-Export** (`export.py`, Bibliothek `fit-tool`): `file_id` (Typ activity, **manufacturer development 255**,
  product 0, Seriennummer aus dem Profil oder stabil aus der Nutzer-ID abgeleitet), `device_info` (Ersteller,
  Software-Version), `event` (Timer start/stop_all je Laufabschnitt – Pausen sind Timer-Stopps), `record` je
  Sample (Zeit, Distanz, Tempo als `speed`/`enhanced_speed` in m/s, Herzfrequenz, Steigung als `grade`,
  **Höhe** als `altitude`/`enhanced_altitude`), `lap` je Runde (`lap_trigger` time/distance/manual; Auto-Lap-Runden des freien Trainings: distance, letzte Runde
  session_end, `total_ascent`/`total_descent`, Höhen-Ø/Min/Max), `session` (sport `running`, sub_sport
  `treadmill` oder nach Konfiguration, Summen, Ø/Max., `total_ascent`/`total_descent`), `activity`
  (`num_sessions` 1, `local_timestamp`).
- **Höhenmeter:** Das Laufband meldet keine Höhe. Sie wird aus Steigung × Strecke aufsummiert (je Sample
  Δhöhe = Δdistanz × Steigung/100, bevorzugt die gemessene Steigung, sonst der Sollwert; negative Steigung ergibt
  Abstieg) und beginnt bei `[fit] base_altitude_m` (Standard 100 m, damit sie nie negativ wird). Anstieg/Abstieg
  stehen in ganzen Metern in Runden und Session sowie in `summary.json` (`totals.ascent_m`, `descent_m`), in der
  Historie-Liste und -Ansicht. Beispiel: 1000 m bei 5 % ergeben 50 m Anstieg.
- **`[fit] sub_sport`** (`"treadmill"` Standard | `"indoor_running"` | `"virtual_activity"`): Am 29.11.2026 mit einer
  echten Aktivität geprüft: Garmin Connect zeigt bei `treadmill` („Laufbandtraining“) die Höhenkurve und Minimum/
  Maximum (100–192 m) an. Der Standard bleibt daher `treadmill`; die anderen Werte nur bei Bedarf.
- **Virtueller Kurs:** Ist er im Nutzerprofil aktiv ([VIRTUELLER_KURS.md](VIRTUELLER_KURS.md)), erhalten Records, Runden und
  Session GPS-Positionen auf der fiktiven Insel „Klaus Island“ und `sub_sport` ist immer **`virtual_activity`**
  (unabhängig von `[fit] sub_sport`): Garmin/Strava zeigen „Virtuelles Laufen“/„Virtual Run“, Outdoor-Bestleistungen
  und Segmente werden nicht verfälscht. Die Höhe kommt weiter aus der Laufbandsteigung. Ob Garmin Connect bei
  `virtual_activity` die Höhenkurve ebenso zeigt wie bei `treadmill`, ist am echten Konto noch nicht geprüft.
- **3D-Strecke (H10):** Läuft ein Training mit 3D-Strecke, folgen die GPS-Positionen der in der 3D-Ansicht gezeigten Lage (Spalte
  `course_progress_m`), `sub_sport` ist `virtual_activity`, und die 3D-Strecke hat Vorrang vor dem virtuellen Kurs. Die Höhe bleibt
  die aus der Steigung. Details: [3D.md](3D.md#h10--gps-für-3d-strecken).
- **Zeitbasis:** Startzeit aus `summary.json`; danach läuft die Zeit mit der Trainingszeit (`elapsed_s`), in
  Pausen mit der Wanduhr (im Simulator-Zeitraffer mal `time_scale`). Zeitstempel sind streng aufsteigend
  (FIT kennt nur Sekunden). In Pausen gibt es keine Records; „nur beobachten“ (`listen_only`) zählt wie „läuft“ (Band läuft, Timer an, Records), ohne Timer-Lücke. Läuft ein Abschnitt nahtlos weiter (gleicher Zeitstempel), werden Abschnitte zusammengelegt, nie steht START vor STOP_ALL.
- Fehler beim Erzeugen stehen in `summary.json` unter `fit` (`state: failed`, `message`); der Lauf bleibt
  gespeichert. Nachträglich: `myrun-training fit export --user ID RUN_ID` oder `POST /api/history/{user}/{run}/fit`.
- **Fit File Faker** (`build_garmin_fit`): schreibt `activity.fit` nach `activity_garmin.fit` um (Hersteller
  `development` → `garmin`, Produkt und Seriennummer aus dem Profil, `device_info` des Erstellers entsprechend).
  Die Datei wird bei jedem Upload und bei jedem Abruf neu erzeugt, damit Gerät und Seriennummer aktuell sind.
- **Upload** (`GarminService.upload_run`): im eigenen Thread, höchstens ein Upload gleichzeitig, **ohne
  Verbindung zu Engine oder Laufband** (das Band ist zu diesem Zeitpunkt längst gestoppt). Zustände in
  `summary.json` und Oberfläche: `pending` (läuft), `ok`, `duplicate` (bei Garmin bereits vorhanden – kein
  Fehler), `failed` (mit Meldung; manuell wiederholbar), `skipped` (Auto-Upload ohne Anmeldung oder bei zu
  kurzem Lauf unter 30 s bzw. 20 m).
- **Strava:** Garmin reicht die Läufe an Strava weiter; die optionale Nachbearbeitung (Name, Beschreibung,
  „Virtueller Lauf“) startet nach einem erfolgreichen Upload, siehe [STRAVA.md](STRAVA.md).
- **Auto-Upload** ist standardmäßig **aus** (`garmin.upload_enabled` am Profil). Manuell: Historie → „Zu Garmin
  hochladen“ / „Erneut hochladen“, `POST /api/history/{user}/{run}/upload`, `myrun-training garmin upload`.
- **Simulator-Läufe (vorübergehend, Entwicklung):** Läufe mit `"simulated": true` in `summary.json` werden nie
  automatisch hochgeladen (weder Garmin noch die daran anschließende Strava-Nachbearbeitung). Der manuelle Upload
  bleibt möglich; die Strava-Nachbearbeitung schließt sich dann wie gewohnt an.

## Bilder zur Aktivität

Nach jedem Training entstehen mit Pillow und der mitgelieferten Schrift DejaVu Sans (Lizenz:
`src/myrun_training/fonts/LICENSE-DejaVu.txt`) zwei PNG-Dateien im Verzeichnis des Laufs:

- `overview.png` (Hochformat, 1080 px breit, mindestens 1350 hoch): Titel mit Workout, Datum/Uhrzeit und Nutzername,
  alle Kennwerte (Dauer, Trainingszeit, Distanz, Ø/max. Tempo und Pace, Höhenmeter, Ø/max. Herzfrequenz), bei
  gesetztem Maximalpuls die Herzfrequenz-Zonen-Anteile, Ergebnis/Abbruchgrund, kleine Diagramme (Tempo/Pace,
  Herzfrequenz, Steigung/Höhe), bei aktivem virtuellem Kurs die Inselskizze mit der gelaufenen Strecke und die
  Rundentabelle (Schritt, Zeit, Strecke, Ø Pace, Ø HF, Steigung; ab 24 Runden gekürzt). Insel und Route sowie die im
  gespeicherten Lauf neu erhaltenen Abzeichen erscheinen mit Namen, die Abzeichen auch mit Symbolen. Die Skizze schließt
  nur geschlossene Kursumrisse; die gelaufene Spur bleibt offen.
- `charts.png` (Querformat 1600 × 900): Tempo/Pace, Herzfrequenz und Steigung/Höhe übereinander.

Die Bilder enthalten außer dem Namen des Nutzerprofils keine persönlichen Daten. Fehler beim Erzeugen stehen in
`summary.json` unter `images`; der Lauf bleibt gespeichert. Nachträglich/neu: Historie → „Bilder erzeugen“ bzw.
`POST /api/history/{user}/{run}/images`.

**Anhängen an die Garmin-Aktivität** (Einstellung je Nutzer `garmin.upload_images`, Standard **an**): Nach einem
erfolgreichen Upload werden die Standardbilder mit `Garmin.upload_activity_image(activity_id, pfad)` (garminconnect 0.3.21,
`POST /activity-service/activity/{id}/image`, PNG/JPEG) angehängt. Die zusätzliche Einstellung für Aktivitätsfotos
(Standard **an**) steuert die 3D-Aufnahmen und ihre Karte unabhängig von den Standardbildern.

Insgesamt hängt die App höchstens zehn Bilder an, bereits vorhandene fremde Anhänge zählen mit. Die Reihenfolge
ist Standardbilder, Fotokarte, Start/Ziel/Übersicht und weitere Fotos; dieselbe Reihenfolge und Grenze gelten beim
erneuten Anhängen. Näheres zur Aufnahme und lokalen Galerie: [Aktivitätsfotos](3D.md#aktivitätsfotos).

- **Aktivitäts-ID:** `upload_activity` liefert bei 0.3.21 das geparste JSON (kein Response-Objekt). Die ID steht in
  `detailedImportResult.successes[0].internalId` (Ersatzweise `activityId`/`internalId` auf oberster Ebene; auch
  Objekte mit `.json()` werden gelesen). Sie wird in `summary.json` unter `upload.activity_id` vermerkt. Fehlt sie
  (z. B. weil Garmin die Datei noch verarbeitet und `successes` leer ist), gibt es einen Hinweis und **keine Bilder**;
  geraten wird nicht.
- **Duplikat (409 oder `failures` mit „Duplicate“):** keine Bilder.
- **Fehler beim Bild:** der Upload bleibt „hochgeladen“; der Bildstatus (`upload.images {state: ok|failed|skipped|
  pending, message, count, ids}`) zeigt das Ergebnis. Historie → „Bilder erneut anhängen“ rendert neu, entfernt
  die früher von uns angehängten Bilder (`delete_activity_image`, soweit die `imageId` bekannt ist) und hängt die
  neuen an.
- **Strava:** Bilder werden nicht übertragen; die öffentliche Strava-API erlaubt keinen Foto-Upload. Die Bilder
  lassen sich aus der Historie herunterladen und in der Strava-App von Hand hinzufügen.

## Sicherheit der Zugangsdaten (verbindlich)

- **Das Passwort wird nie gespeichert** – nicht im Profil, nicht in der Konfiguration, nicht in der Historie,
  nicht im Log, nicht in Fehlermeldungen. Es lebt nur im Arbeitsspeicher während der Anmeldung. Wartet Garmin
  auf einen MFA-Code, bleibt der Anmeldevorgang (mit dem Passwort im Speicher des `garminconnect`-Objekts)
  **höchstens 10 Minuten** und höchstens 3 Codeversuche; danach wird er verworfen. Nach Erfolg wird das
  Passwort aus dem Objekt entfernt. Ein Vorgang je Nutzer.
- **Die E-Mail-Adresse wird nicht gespeichert** (weder Profil noch Token-Verzeichnis).
- Gespeichert wird **nur das Token** von `garminconnect` (`garmin_tokens.json`) unter
  `<data_dir>/secrets/<user_id>/garmin/`; dort liegt zusätzlich `garmin_meta.json` mit dem Zeitpunkt der
  Anmeldung und der Marke „neu anmelden nötig“ (keine Geheimnisse). **Verzeichnisse 700, Dateien 600**; die
  Rechte werden nach jedem Schreiben geprüft und gesetzt, Abweichungen führen zu einem Fehler.
  **Symlinks werden abgelehnt** (`secrets/`, Nutzerverzeichnis, `garmin/` und jede Datei darin; zusätzlich lehnt
  `garminconnect` Symlinks im Pfad selbst ab).
- `secrets/` liegt im Datenverzeichnis, nicht im Repo und nicht im statischen Verzeichnis der Weboberfläche;
  **keine API gibt Dateien daraus aus.** Status und Einstellungen zeigen nur „hinterlegt“/„nicht hinterlegt“
  und Zeitpunkte, nie Token-Inhalte (der Test `test_secrets_not_reachable_via_web` prüft das).
- Ein **Log-Schutz** (`install_log_redaction`, eine Log-Record-Fabrik) ersetzt in jeder Logzeile und jedem
  Ausnahmetext das Passwort und die E-Mail laufender Anmeldungen, JWT-artige Tokens und Felder wie
  `password=…`/`token: …`/`Authorization Bearer …` durch `***`. Meldungen an den Nutzer enthalten nie den
  Originaltext der Bibliothek, nur eine deutsche Zusammenfassung.
- Tests (`tests/test_garmin.py`, `tests/test_web_garmin.py`, `tests/test_cli_garmin.py`) durchsuchen nach
  Anmeldung, MFA, Upload und Fehlern **alle Dateien unter `data_dir` und alle Logausgaben** nach Passwort,
  E-Mail und MFA-Code.
- Das Token gibt Zugriff auf das Garmin-Konto, solange es gültig ist: Den Pi und das Datenverzeichnis wie das
  Konto selbst schützen (Dateirechte, Datenträgerverschlüsselung, keine Datensicherung an fremde Orte). Die
  Weboberfläche hat keinen Zugriffsschutz (Entscheidung 28.11.2026) – im Heimnetz kann **jeder dort** über die
  Oberfläche Läufe hochladen oder das Token löschen, aber nie lesen. Die Anmeldung selbst (E-Mail/Passwort)
  läuft über HTTP im Heimnetz: nur im vertrauenswürdigen Netz eingeben oder `myrun-training garmin login` am Pi
  benutzen (Passwort per `getpass`, ohne Echo).

## Anmeldung, Token, Ablauf

1. **Einstellungen → Nutzer → Bearbeiten** → „Garmin Connect“ → E-Mail und Passwort → „Anmelden“ (oder `myrun-training garmin login
   --user ID`). `Garmin(email, password, return_on_mfa=True).login()` liefert `(None, None)` oder
   `("needs_mfa", Zustand)`; bei MFA fragt die Oberfläche den Code ab und ruft `resume_login(Zustand, Code)`.
2. Danach schreibt `client.dump(<secrets/…/garmin>)` das Token (700/600, siehe oben). Die Oberfläche zeigt nur
   „hinterlegt“ mit Zeitpunkt und „Abmelden“ (löscht das Token, `DELETE …/garmin/login`).
3. Später nur `Garmin().login(tokenstore=<Verzeichnis>)` ohne Passwort. `garminconnect` erneuert das Token
   selbst und schreibt es zurück (`_persist_tokens`); nach jedem Upload werden die Rechte erneut geprüft.
4. **Token abgelaufen oder abgelehnt** (`GarminConnectAuthenticationError` beim Token-Login oder Upload):
   Marke `needs_relogin` in `garmin_meta.json`, Upload-Status `failed` mit „neu anmelden nötig“, Oberfläche zeigt
   „abgelaufen – neu anmelden nötig“ und das Anmeldeformular. Eine erfolgreiche Anmeldung setzt die Marke zurück.
   Wie lange ein Token hält, bestimmt Garmin; das Refresh-Token hält erfahrungsgemäß lange, ist aber nicht
   zugesichert.
5. Netzwerkfehler, Rate-Limit (HTTP 429/427) und unerwartete Antworten ergeben einen deutschen Hinweis
   („später erneut versuchen“), ohne das Token zu verwerfen.

Ist die Umgebungsvariable `GARMINTOKENS` gesetzt, lehnt die Anmeldung ab (`garminconnect` würde sie statt der
eingegebenen Daten verwenden).

## Fit File Faker: Geräteauswahl

`list_devices()` liest die Registry von Fit File Faker (`fit_file_faker.config.get_supported_garmin_devices`
und `SUPPLEMENTAL_GARMIN_DEVICES`): Uhren (Forerunner, Fenix, Epix) vor Radcomputern (Edge) und Tacx-Apps,
neuere zuerst. Gespeichert wird die **Produktnummer als Text** (`garmin.device`, z. B. `"4315"` = Forerunner
965; auch ein FIT-Name wie `FORERUNNER_265`/`EDGE_830` wird akzeptiert). Leer = Standard Forerunner 965.
Die Seriennummer (`garmin.serial_number`, 1 000 000 000 bis 4 294 967 295, optional) sollte zum gewählten
Gerät passen; leer = stabile Nummer aus der Nutzer-ID. Standard ist eine Laufuhr (Forerunner 965); wie Garmin
Connect Laufband-Läufe je nach Geräteart darstellt, ist nur mit einem echten Konto prüfbar.

Fit File Faker legt beim Import ein Konfigurationsverzeichnis an. Deshalb zeigen
`XDG_CONFIG_HOME`/`XDG_DATA_HOME`/`XDG_CACHE_HOME` nur während des Imports auf `<data_dir>/fff/` (danach
zurückgesetzt, Test `test_fff_import_keeps_home_clean`). Der `config_manager` von Fit File Faker wird nie
benutzt; es entsteht höchstens eine leere `.config.json`, **keine Zugangsdaten**. Das Profil für den
`FitEditor` wird im Code erzeugt (`Profile(garmin_username="", garmin_password="", …)`).

## Aktivitäts-ID nachschlagen (asynchroner Upload)

Garmin verarbeitet Uploads asynchron (HTTP 202); `detailedImportResult.successes` ist in der Antwort oft noch leer, die
Aktivitäts-ID (`internalId`) fehlt dann. Ohne ID gibt es keine Bilder, deshalb schlägt der Dienst sie nach
(`GarminService.find_activity_id`, nur in Hintergrund-Threads, blockiert nie den Event-Loop und berührt weder Engine
noch Laufband):

- Quelle: `Garmin.get_activities(0, 20)` (die 20 jüngsten Aktivitäten des Kontos; geprüft in garminconnect 0.3.21).
  Die Bibliothek hat keine Abfrage über `uploadId`/`uploadUuid`; eigene Endpunkte werden nicht gebaut.
- Versuche: `LOOKUP_ATTEMPTS = 5` im Abstand `LOOKUP_INTERVAL_S = 4 s` (Fehler der Liste zählen als erfolgloser Versuch).
- Zuordnung (`match_activity`), alles zusammen: `startTimeGMT` höchstens 120 s vom Start des Laufs (der FIT-Start liegt
  wenige Sekunden nach `start`) **und** Dauer innerhalb max(60 s, 10 %) **oder** Distanz innerhalb max(100 m, 5 %) der
  Summen des Laufs (Garmin zählt Pausen und Rundung anders, deshalb genügt eine der beiden Größen; fehlt auf
  einer Seite jede vergleichbare Größe, gibt es keinen Treffer). Mehrere Kandidaten: die beste Bewertung (Startabweichung
  plus Größenabweichung); liegen die besten zwei fast gleichauf, gilt es als nicht eindeutig. Ohne eindeutigen
  Treffer wird nie eine ID geraten.
- Gefundene ID: im Upload-Status (`activity_id`, `summary.json`), danach laufen die Bilder wie gewohnt.
- Nicht gefunden: Bilder „übersprungen“ mit „Garmin hat die Aktivität noch nicht bereitgestellt - später „Bilder erneut
  anhängen““. Der Upload selbst bleibt „hochgeladen“.
- Nachholen: In der Historie (FIT und Garmin) erscheint „Bilder erneut anhängen“, wenn der Upload ok ist und die ID
  bekannt ist oder die Bilder übersprungen/fehlgeschlagen sind. `POST /api/history/{user}/{run}/garmin_images` schlägt
  eine fehlende ID im Hintergrund-Job nach (Antwort sofort 202); Fortschritt unter `upload.images`.

## Python-Version und Installation

`fit-file-faker` und `garminconnect` verlangen **Python ≥ 3.12**; der Rest des Pakets läuft ab 3.11. Beide
liegen deshalb im Extra `garmin`, `fit-tool` ist Pflichtabhängigkeit, `garmin-fit-sdk` und `fitdecode` stehen
in `dev` (nur zum Prüfen):

```bash
pip install -e '.[dev,garmin]'      # Entwicklung (Python ≥ 3.12)
pip install 'myrun_training[garmin]'
```

Auf dem Pi (Bookworm: Python 3.11) legt das Installationsskript (Phase 6) die venv über `uv` mit Python 3.12
an. Fehlt ein Paket oder läuft Python < 3.12, kommt eine klare Meldung (API 503, Oberfläche zeigt einen Hinweis
im Garmin-Abschnitt), FIT-Export und alles übrige funktionieren weiter. `fit-file-faker` 2.3.0 hängt
`openpyxl==2.5.12` und `bitstruct==8.11.1` fest an; das kann mit anderen Paketen in derselben venv kollidieren.

## Verwendete Funktionen (geprüft im installierten Quellcode)

| Paket (Version) | Funktion | Zweck |
|---|---|---|
| fit-tool 0.10.0 | `FitFileBuilder(auto_define=True).add(...)`, `.build().to_bytes()`; Nachrichten `FileIdMessage`, `DeviceInfoMessage`, `EventMessage`, `RecordMessage`, `LapMessage`, `SessionMessage`, `ActivityMessage`; Enums aus `profile_type` | FIT schreiben (Zeitstempel in ms seit 1970) |
| garmin-fit-sdk 21.222.0 | `Decoder(Stream.from_file/from_byte_array).is_fit()`, `.check_integrity()`, `.read()` | Prüfung in den Tests |
| fitdecode 0.11.0 | `FitReader`, `FIT_FRAME_DATA` | Werte in den Tests zurücklesen |
| fit-file-faker 2.3.0 | `fit_file_faker.fit_editor.FitEditor(profile).edit_fit(Path, output=Path)`; `fit_file_faker.config.Profile`, `AppType.CUSTOM`, `get_supported_garmin_devices(show_all)`, `SUPPLEMENTAL_GARMIN_DEVICES`; `fit_file_faker.vendor.fit_tool.profile.profile_type.GarminProduct`/`Manufacturer` | Hersteller/Gerät/Seriennummer umschreiben; Geräteliste |
| garminconnect 0.3.21 | `Garmin(email, password, return_on_mfa=True)`, `.login()`, `.resume_login(state, code)`, `.client.dump(Verzeichnis)`; `Garmin().login(tokenstore=Verzeichnis)`, `.upload_activity(Pfad)` (liefert das JSON als dict), `.upload_activity_image(activity_id, Pfad)` (liefert `imageId`, `url`, …), `.delete_activity_image(activity_id, image_id)`; Ausnahmen `GarminConnectAuthenticationError`, `GarminConnectConnectionError` (mit `.response.status_code`, 409 = Duplikat), `GarminConnectTooManyRequestsError` | Anmeldung, Token, Upload |

Besonderheiten der Version 0.3.21: Mit `return_on_mfa=True` speichert `login()` das Token **nicht** (es kehrt vor dem
Schreiben zurück) – deshalb ruft der Dienst `client.dump()` selbst auf, auch im Fall ohne MFA. Beim Anmelden mit
Zugangsdaten wird kein `tokenstore` übergeben, damit ein vorhandenes (womöglich fremdes) Token nicht stillschweigend
die Eingabe ersetzt. Das Token liegt als `garmin_tokens.json` (Felder `di_token`, `di_refresh_token`,
`di_client_id`); die alte garth-Ablage (`oauth1_token.json`) wird nicht mehr unterstützt. `upload_activity` wirft bei
HTTP ≥ 400 eine `GarminConnectConnectionError` mit `.response`; ein Duplikat meldet Garmin als 409 oder als
202 mit `detailedImportResult.failures` („Duplicate Activity“) – beides wird als `duplicate` gewertet.

## Was sich nur mit einem echten Garmin-Konto prüfen lässt

Die Tests mocken `garminconnect` vollständig. Offen bleiben: tatsächlicher Anmelde- und MFA-Ablauf (Cloudflare,
Änderungen bei Garmin), Lebensdauer des Tokens, die Annahme des umgeschriebenen FIT durch Garmin Connect (Anzeige
als Laufband-Lauf, Gerät, Trainingseffekt), das Duplikat-Verhalten (409 oder 202-Antwort) und die Antwortzeit
auf dem Pi (Upload-Timeout der Bibliothek: 15 s je Anfrage). Für die Bilder zusätzlich: ob Garmin in der
Upload-Antwort bei neuen FIT-Dateien tatsächlich `successes[0].internalId` liefert (sonst wird die Aktivität über die Aktivitätenliste nachgeschlagen, siehe oben), ob die angehängten Bilder in der Aktivität erscheinen (Reihenfolge, Größe, Anzeige in App und Web)
und das Entfernen alter Bilder beim erneuten Anhängen. Geklärt (29.11.2026): Die aus der Steigung
berechnete Höhe wird bei `sub_sport = treadmill` als Höhenkurve angezeigt.

## Überfahrten im Klaus-Archipel (FIT)

Bei Überfahrten (Speedboot oder Brücke) führt die GPS-Spur 20 m geradeaus ins Meer; danach folgt ein virtuelles Pausieren (Timer stop) und sofort ein Timer start am Anleger der
Zielinsel. In der Garmin-Aktivität gibt es so keinen Positionssprung von mehreren Kilometern. Details: [3D.md](3D.md#gps-und-fit-bei-überfahrten-fähre-und-brücke-entscheidung-des-nutzers).

Für die neuen Aktivitätsfotos und die Auswahl der Anhänge wurde kein Test mit einem echten Garmin-Konto durchgeführt.

## Radtraining

Radtrainings (`sport: bike`) verwenden denselben Garmin-Uploadweg. Das ursprüngliche FIT enthält die Sportart
`cycling`, ohne GPS `indoor_cycling`, mit virtuellem Kurs `virtual_activity`; Leistung und Trittfrequenz werden,
sofern vorhanden, zusammen mit der Herzfrequenz in den Records gespeichert. Die Archipel-Überfahrten verwenden
dieselben Timer-Unterbrechungen wie beim Laufen. Das Verhalten wurde mit simulierten Daten geprüft, nicht mit einem echten Konto.
