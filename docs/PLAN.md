# Plan: myrun_training

Stand: 28.11.2026, vom Nutzer freigegeben (Entscheidungen in Abschnitt 7). Grundlage: BLE-Wissen aus
[myrun_diagnostics](https://github.com/kmoellenhoff/myrun_diagnostics) (`docs/BLE_PROTOKOLL.md`,
`docs/SKRIPTE.md`, `myrun_fast_monitor.py`).

## 1. Architektur

Ein einziger Python-Prozess (asyncio) auf dem Raspberry Pi, gestartet als systemd-Dienst:

```text
 Browser (iPhone/iPad/Laptop)            Raspberry Pi (Dienst myrun-training)
 ┌──────────────────────┐   HTTP/REST   ┌───────────────────────────────────────────────┐
 │ statisches HTML/JS   │──────────────▶│ FastAPI (uvicorn)                             │
 │ Live, Editor,        │◀──WebSocket───│   └─ liest Zustand, sendet nur Befehle        │
 │ Bibliothek, Historie │   Live-Daten  │ TrainingEngine (läuft unabhängig vom Browser) │
 └──────────────────────┘               │   ├─ Workout-Ablauf (Intervalle, Rampen)      │
                                        │   ├─ Recorder (CSV/JSON, später FIT)          │
                                        │   └─ SafetyGuard (Grenzen, Regeln)            │
                                        │ Treadmill-Schnittstelle                       │
                                        │   ├─ MyRunTreadmill (bleak, BLE)              │
                                        │   └─ SimulatedTreadmill (ohne Laufband)       │
                                        │ HeartRateMonitor (bleak, 0x180D)              │
                                        └───────────────────────────────────────────────┘
```

Wesentliche Entscheidungen:

- **Training serverseitig:** Die `TrainingEngine` ist eine asyncio-Task im Dienst. Browser verbinden sich per
  WebSocket, bekommen beim (Wieder-)Verbinden einen vollständigen Zustands-Schnappschuss und danach
  Aktualisierungen (ca. 1/s). Schließen des Browsers oder WLAN-Ausfall beeinflussen das Training nicht.
- **Zwei Kanäle zum Laufband, getrennt serialisiert:**
  - Technogym-Textkanal (`@…#`, Byte für Byte mit 0,04 s, eine Antwort ≈ 1–2 s): eigene Warteschlange,
    immer nur ein Befehl. Nur Lesebefehle im Betrieb (`@STATUS#` zyklisch, `@RERRORLOG#` am Anfang/Ende).
  - FTMS Control Point (START/Tempo/Steigung/STOP): eigene Sperre, **nicht** hinter dem Textkanal
    eingereiht, damit ein STOP nie auf eine laufende `@STATUS#`-Abfrage warten muss.
- **Messwerte:** Sollwerte aus FTMS 0x2ACD und den Quittungen; **Ist-Tempo aus `MeasSpeed` (`@STATUS#`)**,
  weil 0x2ACD auf dieser Firmware nur den Sollwert liefert (siehe BLE_PROTOKOLL.md, Abschnitt 5).
  Distanz aus `@STATUS#` (`Distance`, Meter) bzw. Integration von `MeasSpeed`; Zustand
  `QSHardwareFault` und neue Fehlerspeicher-Einträge brechen das Training ab.
- **SafetyGuard in der Laufband-Schicht:** Jeder Tempo-/Steigungsbefehl – aus Workout, manuellem ±,
  CLI oder API – läuft durch dieselbe Prüfung. Grenze = Minimum aus globaler Konfiguration
  (Standard 20 km/h, 12 %), Nutzerprofil (die frühere Phase-0-Sperre ist entfernt, siehe Abschnitt 5 und 7).
  Steigung nur bei laufendem Band (Zustand `QSRunning*` und `MeasSpeed` > 0). Beim Ende/Abbruch nur STOP, die
  Steigung bleibt (Nutzer 06.12.2026). Werte außerhalb werden abgelehnt bzw. auf die Grenze
  begrenzt und im Log/UI gemeldet.
- **Simulator auf GATT-Ebene:** Ein simuliertes MyRun-Gerät (`SimulatedMyRunDevice`) ersetzt nur den
  bleak-Client und beantwortet Textbefehle (`@STATUS#` im echten Antwortformat …), FTMS-Control-Point-
  Befehle (Indication `80 op res`) und sendet 0x2ACD/0x2ADA-Notifications. Damit läuft im Simulator
  **derselbe Code** wie am echten Laufband. Zustandsautomat `QSWaitForStartRC → QSRunningRC →
  QSStoppingRC`, Anlauf mit 1,2 km/h, endliche Beschleunigung, Zeitraffer für Tests, einstellbare Fehler
  (Verbindungsabbruch, `QSHardwareFault`, abgelehnter STOP, Fehlerspeicher-Eintrag).
- **Frontend ohne Build-Schritt:** statisches HTML/CSS/JS, vanilla JS (ES-Module), Diagramme mit
  [uPlot](https://github.com/leeoniya/uPlot) (MIT, klein), lokal im Repo abgelegt (Pi und Browser brauchen
  kein Internet). Große Ziffern, dunkles Thema, Hoch-/Querformat.
- **Konfiguration** als TOML außerhalb des Repos, Suchreihenfolge: `$MYRUN_TRAINING_CONFIG`,
  `/etc/myrun_training/config.toml`, `~/.config/myrun_training/config.toml`. Daten (Nutzer, Historie,
  Tokens) in `data_dir` (Standard `~/.local/share/myrun_training`). Geheimnisse je Nutzer in
  `data_dir/secrets/<nutzer>/` (Verzeichnis 700, Dateien 600).

## 2. Dateistruktur

```text
myrun_training/
├── LICENSE                     EUPL-1.2 (aus myrun_diagnostics)
├── README.md                   Überblick, Screenshots, Schnellstart (Phase 6)
├── CLAUDE.md                   Arbeitsregeln
├── pyproject.toml              Paket myrun_training, Einstiegspunkt `myrun-training`
├── src/myrun_training/
│   ├── config.py               TOML laden, Standardwerte, Pfade
│   ├── safety.py               SafetyGuard (Grenzen, Steigungsregel)
│   ├── ble/
│   │   ├── protocol.py         UUIDs, FTMS-Init, Frame-Parser, Payloads, STATUS/0x2ACD-Parser
│   │   ├── treadmill.py        abstrakte Schnittstelle + Telemetrie-Datentyp
│   │   ├── myrun.py            bleak-Implementierung, Warteschlangen, Wiederverbindung
│   │   ├── sim_device.py       SimulatedMyRunDevice (Ersatz für den bleak-Client)
│   │   └── heartrate.py        HF-Gurt / Uhr (0x180D, 0x2A37)              (Phase 4)
│   ├── workouts/
│   │   ├── model.py            Workout, Segment (Dauer|Distanz, Tempo %|absolut, Steigung, Rampe, Wiederholung)
│   │   ├── zwo.py              ZWO-Import/-Export
│   │   └── library.py          Bibliothek im Ordner workouts/
│   ├── engine/
│   │   ├── runner.py           TrainingEngine (Zustandsautomat, Intervalle, Pause, Überspringen, ±)
│   │   └── recorder.py         Messreihen, CSV/JSON
│   ├── users.py                Nutzerprofile, Referenz-Paces
│   ├── history.py              abgeschlossene Trainings
│   ├── fit/
│   │   ├── export.py           FIT-Aktivität (Laufen/Laufband, Records, Runden)   (Phase 5)
│   │   └── garmin.py           Fit File Faker, Upload, Token je Nutzer             (Phase 5)
│   ├── web/
│   │   ├── app.py              FastAPI: REST + WebSocket /ws
│   │   └── static/             index.html, *.js, style.css, vendor/uPlot
│   └── cli.py                  scan, status, start/speed/incline/stop, run (auch --sim)
├── workouts/                   gemeinsame Bibliothek (JSON), Beispiele
├── tools/phase0_ble_abbruchtest.py   Phase-0-Test (eigenständig)
├── install/                    install.sh, myrun-training.service, config.example.toml
├── docs/                       PLAN.md, PHASE0_BLE_ABBRUCHTEST.md, ZWO.md, SICHERHEIT.md, INSTALLATION.md
└── tests/                      pytest (Simulator, Parser, ZWO, Engine, Safety, FIT)
```

## 3. Workout-Modell (Kurzfassung, Details in Phase 2)

- Segment: `duration_s` **oder** `distance_m`; Tempo als `pace_pct` (Anteil der
  Referenzgeschwindigkeit, 100 % = 10-km-Wettkampftempo des Nutzers) **oder** `speed_kmh` absolut;
  optional Rampe (`*_start` → `*_end`, linear); Steigung `incline_pct`; Wiederholungsblöcke.
- ZWO: `Power` = Anteil der Referenzgeschwindigkeit, `pace`-Attribut wählt die Referenz (1 Meile … Marathon);
  vorerst wird immer die 10-km-Pace benutzt, die übrigen werden gespeichert. Die genaue Interpretation
  dokumentiere ich in `docs/ZWO.md`.
- Rampen werden in kleinen Stufen gefahren (z. B. alle 5 s bzw. ≥ 0,1 km/h), um den Textkanal nicht zu fluten.

Recherche-Ergebnis (Community-Quellen, keine offizielle Spezifikation): `sportType` ohne Rücksicht auf
Groß/Klein (`run`/`Run`), `Duration` immer Sekunden (`durationType="distance"` nicht belegt → Distanz-
Intervalle gibt es nur im eigenen JSON-Format, beim ZWO-Export in Zeit umgerechnet), `pace` 0 = 1 Meile,
1 = 5 km, 2 = 10 km, 3 = Halbmarathon, 4 = Marathon; Warmup/Cooldown = Rampe PowerLow → PowerHigh
(Cooldown oft fallend); ZWO kennt **keine Steigung** (Export: Steigung geht verloren, Hinweis im UI).
Ob `Power` linear zur Geschwindigkeit oder zur Pace-Zeit gilt, ist nicht belegt; ich nehme Geschwindigkeit
(1,1 = schneller) und dokumentiere das.

## 4. FIT und Garmin (Recherche-Ergebnis, Details in Phase 5)

- FIT schreiben mit **fit-tool** (BSD-3), `sport=running`, `sub_sport=treadmill`, Records, Laps je Intervall,
  Session, Activity; Validierung mit dem Decoder des **Garmin FIT SDK** (`garmin-fit-sdk`) und fitdecode.
- **Fit File Faker** (MIT) ändert nur Dateien bestimmter Hersteller (u. a. `development` = 255). Unsere
  FIT-Dateien tragen deshalb `manufacturer=development`; FFF wird als Bibliothek (`FitEditor`) mit einem
  im Code erzeugten Profil je Nutzer aufgerufen (Gerät, Seriennummer).
- Upload über **python-garminconnect** direkt (FFF fragt MFA nur interaktiv ab und speichert das Passwort
  im Klartext in seiner Konfiguration). garminconnect unterstützt `return_on_mfa` → zweistufige Anmeldung
  im UI (Passwort, dann MFA-Code). **Gespeichert wird nur das Token** (`garmin_tokens.json`) in
  `data_dir/secrets/<nutzer>/` mit 600; das Passwort wird nicht gespeichert. Läuft das Token ab, zeigt
  das UI „Neu anmelden“.
- **Achtung:** fit-file-faker und garminconnect (aktuelle Versionen) verlangen **Python ≥ 3.12**,
  Bookworm liefert 3.11. Vorschlag: Das Installationsskript legt die venv mit Python 3.12 über `uv` an.
- Die Garmin-Anmeldung ist inoffiziell und kann sich jederzeit ändern; Upload-Fehler werden im UI angezeigt,
  die FIT-Datei bleibt immer lokal erhalten.

## 5. Sicherheit

- Phase 0 zuerst: Abbruchtest nach [PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md).
- Die Phase-0-Sperre (Tempo ≤ 3,0 km/h bis zur Auswertung) wurde am 01.12.2026 auf Wunsch des Nutzers entfernt.
  Es gelten globale Grenze (Konfiguration) und Nutzergrenze; bis zum Abbruchtest empfiehlt sich eine vorsichtige Nutzergrenze.
- Verhalten bei Verbindungsverlust: siehe Abschnitt 7 (Entscheidung des Nutzers vom 29.11.2026). Früher vorläufig: Training pausiert als
  „Verbindung verloren“, Warnung im UI, Wiederverbindung, danach **STOP** (kein automatisches Weiterlaufen).
- UI-Hinweis überall sichtbar: „Der Not-Stopp-Schlüssel ist die eigentliche Sicherung.“
- Keine Befehle an die Steuerung außer den in myrun_diagnostics belegten (siehe CLAUDE.md).

## 6. Phasen

| Phase | Inhalt | Ergebnis / Prüfung |
|---|---|---|
| 0 | Plan, Abbruchtest-Skript + Anleitung | Nutzer führt Test aus, Auswertung, Festlegung Verbindungsverlust |
| 1 | BLE-Kern, SafetyGuard, Simulator, CLI | pytest mit Simulator; CLI-Test am Gerät ≤ 3 km/h |
| 2 | Workout-Modell, ZWO-Import/-Export, Engine, Nutzerprofile | pytest (ZWO-Beispiele, Engine im Simulator mit Zeitraffer) |
| 3 | Weboberfläche: Live, Editor, Bibliothek, Historie, Nutzer | Playwright-Screenshots (iPhone/iPad), Simulator |
| 4 | HF-Gurt/Uhr parallel zum Laufband | Test mit Simulator; Stabilitätstest am Pi (Anleitung) |
| 5 | FIT-Export, Fit File Faker, Auto-Upload je Nutzer | FIT-Validierung (fitdecode / Garmin FIT SDK) |
| 6 | Installationsskript, systemd, README mit Screenshots, Doku für Dritte | Test auf frischem Bookworm (Anleitung) |

Jede Phase endet mit Tests, kurzem Bericht, Commit und Push. Ausführung durch Agenten (höchstens
sonnet/medium), Prüfung durch Claude.

## 7. Entscheidungen (28.11.2026)

| Frage | Entscheidung |
|---|---|
| Zugriffsschutz Weboberfläche | vorerst offen (kein Schutz); später ggf. PIN. Hinweis in der Doku: nur im vertrauenswürdigen Heimnetz betreiben |
| Pace-Prozent | Anteil der **Geschwindigkeit** (110 % = 10 % schneller als die Referenzgeschwindigkeit), passend zu ZWO `Power` |
| Branch | Entwicklung auf `main` |
| Python | Installationsskript legt die venv mit Python 3.12 über `uv` an; Code bleibt 3.11-kompatibel, soweit Abhängigkeiten es zulassen |
| Hardware | Raspberry Pi 4 Model B (Nutzer 01.12.2026, statt Pi 5; eingebauter Adapter), einfacher BLE-Brustgurt (Modell folgt) |
| Phase-0-Sperre | **01.12.2026 (Nutzer):** komplett entfernt (Funktion, Konfiguration, Anzeige). Es gelten globale Grenze und Nutzergrenze; Empfehlung: bis zum Abbruchtest eine vorsichtige Nutzergrenze setzen. Alte Konfigurationsschlüssel werden ignoriert (Hinweis im Log). Der Abbruchtest (`tools/phase0_ble_abbruchtest.py`) bleibt als Werkzeug. |
| Verbindungsaufbau | **03.12.2026 (Nutzer):** Laufband (und später Rolle) verbinden sich **nur für ein Training**: im Schritt „Gerät“ des Startablaufs (`POST /api/training/connect`), Rückfall beim Druck auf „Start“; Trennen nach 5 min ohne Start (`prestart_disconnect_s`) bzw. ca. 30 s nach Trainingsende. Streng: auch nach Absturz/Watchdog-Neustart kein automatisches Verbinden (`connect_on_start = false` Standard; `true` = alter Dienststart mit Prüfung). Ein vom Nutzer gedrückter STOP darf verbinden. |
| STOP und Steigung | **06.12.2026 (Nutzer):** STOP senkt die Steigung nicht mehr ab; STOP = nur ganz stoppen (FTMS 08 01), die Steigung bleibt, wie sie ist. Gilt für jeden STOP. |
| Lange Pause | **06.12.2026 (Nutzer):** lange Pause trennt (10 min, `pause_disconnect_s`), sehr lange Pause beendet (30 min, `pause_auto_finish_s`); gilt für Laufband und Rolle. Trennen ohne STOP und nur bei stehendem Band, gewolltes Trennen ist kein Verbindungsverlust (kein Alarm, keine Wiederverbindung); „Fortsetzen“ verbindet neu; Beenden speichert den Lauf wie „Training beenden“. `install.sh` warnt bei beibehaltenem `connect_on_start = true`. |
| Verbindungsverlust | **29.11.2026 (Nutzer):** Ein harter STOP mitten im Lauf gilt als gefährlicher als Weiterlaufen (das Band stoppt ab 3 km/h ohnehin, wenn niemand darauf läuft – Läufererkennung). Standard `on_reconnect = "resume_if_short"`: Wiederverbindung ≤ 10 s und Band läuft → Training läuft weiter (Sollwerte neu senden, Warnung); länger → nur beobachten (keine Befehle, Steuerung über die Konsole), Popup „Steuerung übernehmen“ / „Training beenden“; Band steht → Pause. Ein während der Trennung angeforderter STOP wird immer gesendet; aufgestaute Befehle nie. Option `"stop"` = altes Verhalten. Am Gerät zu prüfen (Phase 0): Bedienbarkeit über die Konsole nach dem Abbruch. Ebenso (Nutzer, 29.11.2026): **Dienststart bei laufendem Band** und **`status_stale`** → nur beobachten mit Popup (STOP bzw. „Steuerung übernehmen“), kein automatischer STOP (Optionen `on_service_start_running`, `on_status_stale` = `"observe"` Standard \| `"stop"`). |

## 8. Ideen für später (Gedankensammlung, nicht beauftragt)

Stand 03.12.2026, aus dem Gespräch über einen möglichen Internet-Betrieb. Reihenfolge-Empfehlung: Bots (geplant, noch
nicht beauftragt) → nur lesende Fremdgeräte → Indoor Cycling → Server mit Mitläufern.

- **Fremde Laufbänder/Sensoren nur lesend** (FTMS Treadmill Data, RSC): Steigung nur als Hinweis, Kalibrierfaktor je Gerät;
  Steuerung nur nach ausdrücklicher Freigabe pro Gerät.
- **Indoor Cycling** – **beauftragt 03.12.2026**, Plan: [PLAN_CYCLING.md](PLAN_CYCLING.md). (FTMS Indoor Bike, Cycling Power, CSC): Tempo aus Watt über ein Physikmodell, größere Radinsel.
  **Entscheidung des Nutzers (03.12.2026): ERG bzw. Steigungs-Widerstand am Smarttrainer ist dort Standard** – beim Rad setzt
  sich nichts in Bewegung, die Laufband-Sicherheitslogik (Freigabe pro Gerät) gilt dafür nicht.
- **Internet-Betrieb**: Alpha ohne Backup-Zusage, FIT-Download statt Garmin-Partnerprogramm; DSGVO (Herzfrequenz) bleibt zu beachten.
