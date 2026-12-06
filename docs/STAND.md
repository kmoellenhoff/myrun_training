# Projektstand myrun_training

Diese Datei ist die Übergabe für jeden, der weiterarbeitet (Claude, Codex oder Mensch). Nach jedem
Arbeitsschritt aktualisieren und mit committen.

**Stand: 05.12.2026**

## Überblick

| Phase | Inhalt | Status |
|---|---|---|
| 0 | Plan, BLE-Abbruchtest-Skript + Anleitung | **fertig** – Test am Gerät durch den Nutzer **offen** |
| 1 | BLE-Kern, SafetyGuard, Konfiguration, GATT-Simulator, CLI | **fertig** (113 Tests grün), am echten Gerät noch nicht getestet |
| 2a | Workout-Modell, ZWO-Import/-Export, Bibliothek, Nutzerprofile | **fertig** (169 Tests grün); Doku ZWO: [ZWO.md](ZWO.md) |
| 2b | TrainingEngine, Aufzeichnung, Historie, CLI `train`/`history` | **fertig** (197 Tests grün); Doku [ENGINE.md](ENGINE.md) |
| 3 | Weboberfläche | **fertig** (244 Tests grün) – Backend [WEB_API.md](WEB_API.md), Oberfläche [WEB_UI.md](WEB_UI.md), Screenshots `docs/img/`; iOS-Safari, Warnton und Wake Lock am echten Gerät ungetestet |
| 4 | HF-Gurt | **fertig** (300 Tests grün) – Doku [HF.md](HF.md); Stabilitätstest am Pi 5 offen (Nutzer) |
| 5 | FIT-Export, Fit File Faker, Garmin-Upload | **fertig** (350 Tests grün) – Doku [GARMIN.md](GARMIN.md); mit echtem Garmin-Konto ungetestet |
| 6 | Installation, systemd, README, Doku für Dritte | **fertig** (369 Tests grün) – [README](../README.md), [INSTALLATION.md](INSTALLATION.md), [BEDIENUNG.md](BEDIENUNG.md), [SICHERHEIT.md](SICHERHEIT.md), [FEHLERSUCHE.md](FEHLERSUCHE.md); auf dem echten Pi ungetestet |

Plan und Architektur: [PLAN.md](PLAN.md). Entscheidungen des Nutzers: PLAN.md Abschnitt 7.

## Höhenausgleich „Weg folgt Band“ (06.12.2026, gemergt)

- Die dargestellte Zusatzhöhe des Wegs relaxiert zur Grundhöhe und ist auf ~72 m begrenzt; Korridor ohne Steilwand. Reine Anzeige, keine Änderung an Engine/BLE/Workout.
  Technik und Konstanten: [3D.md](3D.md#höhenausgleich-bei-weg-folgt-band), Bedienung: [BEDIENUNG.md](BEDIENUNG.md). Tests: `tests/hoehenausgleich.test.mjs`, `tests/test_hoehe.py`, `tests/hoehe_browser_check.mjs`.

## Aktivitätsfotos (01.12.2026)

- Fotoautomatik, lokale Ablage, separate Fotokarte, Galerie und Garmin-Anhänge sind umgesetzt; siehe
  [3D.md](3D.md#aktivitätsfotos), [BEDIENUNG.md](BEDIENUNG.md#aktivitätsfotos) und
  [GARMIN.md](GARMIN.md#bilder-zur-aktivität). Die finale Playwright-Prüfung auf Klaus Island, Dorfrunde, mit aktiver Phase-0-Sperre war grün: START mit
  Sicherheitscheckbox, Übersicht vor Start, Start, zwei Orte (Fass-Bar und Weggabel Stadion) und Ziel; alle fünf
  Fotos mit GPS und Uploads HTTP 200. Galerie, Karte und Downloads ohne JavaScript- oder CSP-Fehler.
- Ausgangsstand auf `5d90597`: 1116 Tests grün. Gezielt geprüft: 9 Foto-/Kartentests, 76 Garmin-/Profiltests
  sowie 6 Node-Auslöserfälle und 1 Transporttest. Die vollständige pytest-Suite ist grün: 1153 bestanden, 1 übersprungen (optionaler Geografietest ohne
  `global_land_mask`), 1 bestehende Starlette-Warnung, 254,03 s. Neue Fotoanhänge wurden nicht mit einem echten
  Garmin-Konto getestet.

## 3D-Streckenansicht

- H0 umgesetzt. Kursformat, Validator und drei JSON-Beispiele bilden die Grundlage für die
  Streckengeneratoren. Die vollständige Testsuite mit H0 meldet 641 bestandene Tests.
  [3D-Dokumentation](3D.md) · [3D-Plan](PLAN_3D.md)
- H3a umgesetzt. Der Generator liefert die flache 400-m-Bahn als geschlossenen 3D-Kurs entlang
  der Messlinie von Bahn 1. Die vollständige Testsuite meldet 645 bestandene Tests.
  [400-m-Bahn](3D.md#h3a--400-m-bahn)
- H3b umgesetzt. Pro Workout entsteht eine offene Küstenstrecke mit Steigungsprofil und Zielgerade
  innerhalb der Planlänge. Die vollständige Testsuite meldet 660 bestandene Tests. Offen bleibt das
  Verhalten der Ansicht nach dem letzten Schritt.
  [Strecke pro Workout](3D.md#h3b--strecke-pro-workout)
- H2 umgesetzt. Die 3D-Ansicht zeigt Live-Werte und Trainingsintervalle sowie auf der 400-m-Bahn
  die aktuelle Runde. Offen bleibt die Bereitstellung der Profilpunkte bei laufendem Training.
  [Einblendung](3D.md#h2--einblendung) · [Screenshot aus dem Simulator](img/3d_h2_hud.png)
- H3c umgesetzt. H7 bietet im Training angepasste Runden von 1 bis 50 km an. Die Kursabschnitte
  füllen die Runde proportional zu den geschätzten Schrittlängen. Ein Höhenversatz am Ringschluss
  bleibt für H5/H6 zu klären. [Angepasste Runde](3D.md#h3c--an-das-workout-angepasste-runde)
- H9 umgesetzt. Paletten, Ortsnamen und Regeln für Wahrzeichen und Kilometermarken stehen für die
  Einbindung in die Szene bereit. [Gestaltungsleitfaden](3D_GESTALTUNG.md)
- H8 umgesetzt. Die Qualitätsautomatik senkt die Stufe bei anhaltend niedriger Bildrate, eine feste
  Wahl sperrt die Automatik. Die mittlere Stufe erreicht im SwiftShader-Vergleich 10,36 statt 4,29 FPS.
  Messung auf einem Mittelklasse-Tablet offen. [Leistung und Geräte](3D.md#h8--leistung-und-geräte)
- H4 umgesetzt. 17 lokale CC0-Modelle mit 1.736.936 Bytes und animierter Läuferfigur. Bei Datei- und
  Ladefehlern stehen die prozeduralen Modelle bereit. [Modelle](3D.md#h4--modelle)
- Das gebaute Wheel enthält alle drei JSON-Beispiele. Der aktuelle 3D-Plan enthält Konzeptbilder
  für Insel, Workout-Strecke und Stadion sowie einen Entwurf für ein Wegenetz mit Abzweigungen (H11).

## Kalender und Trainingsvorschläge

- **Heute geplant** zeigt die Tagesläufe auf **Live** vor dem Laden bzw. nach dem Ende eines Trainings,
  in **Training** und in der aktuellen Woche im **Kalender**. **Training prüfen** öffnet die Vorschau.
  Anschließend kann das Laufband direkt vorbereitet werden. **In Bibliothek übernehmen** speichert
  bei Bedarf eine Kopie. [Einrichtung und Bedienung](BEDIENUNG.md#trainingskalender-mit-pushing-limits)
- Die Vorschau bietet dieselbe 3D-Strecken- und Geisterauswahl wie die Bibliothek. Beide merken die Auswahl
  je Nutzer. Für Kalender-Workout-Strecken bleibt die Termin-ID über erneutes Laden hinweg stabil.
- Die API prüft beim Laden die Revisionskennung der Vorschau. Zum Start eines Kalendertrainings braucht
  sie die ausdrückliche Sicherheitsbestätigung und die Kennung des geladenen Trainings.
  [API-Ablauf](WEB_API.md#kalendertraining)
- Im Browser mit nachgebildeter Intervals.icu-API und Laufbandsimulator geprüft wurden der Link aus **Live**,
  die Tagesvorschläge, FIT-Vorschau vor der Laufbandvorbereitung, Laden ohne Bibliothekseintrag, die Ablehnung
  veralteter Vorschau- und Ladekennungen sowie START und STOP.
  [Kalender am Laptop](img/kalender_laptop.png) · [Startfreigabe am iPhone](img/kalender_start_iphone.png) ·
  [Tagesvorschläge am iPhone](img/training_heute_iphone.png)
- Für TrainingPeaks sind Dateiimport und Kalenderabo über Intervals.icu dokumentiert.
  [TrainingPeaks](TRAININGPEAKS.md)

## Wichtige Dateien

- Phase 0: `tools/phase0_ble_abbruchtest.py` (eigenständig, nicht mit dem Paket verknüpfen),
  Anleitung [PHASE0_BLE_ABBRUCHTEST.md](PHASE0_BLE_ABBRUCHTEST.md).
- Paket `src/myrun_training/`:
  - `ble/protocol.py` – UUIDs, Payloads, Whitelist (`check_text_command`, `check_ftms_payload`), Parser.
  - `ble/treadmill.py` – `MyRunTreadmill` (einzige Laufband-Implementierung; Textkanal und FTMS getrennt
    gesperrt; STOP wartet nie auf den Textkanal; Wiederverbindung mit Alarm `reconnect_failed` und
    Weiterversuchen; nach Wiederverbindung bei laufendem Band STOP; `status_stale`/`status_ok`).
  - `ble/sim_device.py` – `SimulatedMyRunDevice` (ersetzt den bleak-Client; Fehlerinjektion).
  - `safety.py` – `SafetyGuard` (Minimum aus global/Nutzer/Phase-0-Sperre 3 km/h; Steigung nur bei
    laufendem Band).
  - `config.py` – TOML-Konfiguration außerhalb des Repos; Beispiel `install/config.example.toml`.
  - `cli.py` – `myrun-training [--sim] scan|status|console|run` (Doku: [CLI.md](CLI.md)).
  - `users.py` – Nutzerprofile (`UserStore`, Paces), `workouts/` – Modell (`resolve`), ZWO (defusedxml), Bibliothek.
  - `engine/runner.py` – `TrainingEngine` (Zustandsautomat, Pause = STOP/START, Watchdog), `engine/recorder.py`,
    `history.py` (`HistoryStore`).
  - CLI `shutdown()` wartet ohne Verbindung auf Wiederverbindung, um STOP zu senden (2. Strg+C beendet).
  - `web/` – FastAPI (`app.py`, `api.py`, `state.py`), Oberfläche `web/static/` (vanilla JS, uPlot lokal).
  - `ble/heartrate.py`, `ble/sim_hr.py` (HF), `ble/coordinator.py` (Scan/Verbinden nacheinander; **Laufband hat
    Vorrang** und verdrängt HF-Vorgänge), `stability.py` (Stabilitätstest).
  - `fit/export.py` (FIT mit fit-tool, manufacturer development), `fit/garmin.py` (Fit File Faker, Anmeldung mit
    MFA, **nur Token** in `<data_dir>/secrets/<nutzer>/garmin/` mit 700/600, Upload im Hintergrund).
  - Weitere Kanäle zum MyRun (RFCOMM/SPP laut qdomyos-zwift, für uns gesperrt): [QZ_KANAELE.md](QZ_KANAELE.md).
- Beispiel-Workouts: `workouts/` (JSON) und `workouts/zwo/`. Achtung Phase 6: Beispielpfad wird über
  `parents[2]` gefunden (nur bei editierbarer Installation) – bei der Installation neu lösen.
- Tests: `tests/` (pytest, alles mit Simulator).

## Entwicklung

Die vollständige Testsuite benötigt Python 3.12 oder neuer und das Extra `garmin`.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev,garmin]'
python -m pytest -q
myrun-training --sim status
myrun-training --sim run --speed 2.5 --duration 10 --yes
```

## Offene Punkte / Warten auf den Nutzer

Stand 05.12.2026 (aufgeräumt). Im Code ist nichts halb fertig; alle Aufträge sind gemergt.

**Am Gerät (Nutzer):**
1. **Phase-0-Abbruchtest** – Pflicht, solange diese Version das Band steuert. Die 3-km/h-Sperre ist auf Wunsch des
   Nutzers entfernt (01.12.2026); nach dem Test das Verhalten bei Verbindungsverlust endgültig festlegen (PLAN.md
   Abschnitt 7). [Abbruchtest](PHASE0_BLE_ABBRUCHTEST.md) · [QZ-Kanäle](QZ_KANAELE.md)
2. **Pi 5:** USB-Bluetooth-Stick (internes BT aus: `dtoverlay=disable-bt`, `hciuart` deaktivieren, Stick an USB 2 mit
   Verlängerung), Installation `sudo install/install.sh` (BlueZ-Zugriff trotz Härtung, Watchdog, Dienststart bei
   laufendem Band → STOP), CLI-Test `status` / `run --speed 2 --duration 30` (Band leer).
3. **HF-Gurt:** 60-Minuten-Stabilitätstest (`myrun-training stability --minutes 60 --hr-address <ADR>`, docs/HF.md).
4. **Echte Konten:** Garmin (Anmeldung + MFA, Upload, Darstellung, Token-Laufzeit); Kalender über Intervals.icu und
   TrainingPeaks. [Bedienung](BEDIENUNG.md#trainingskalender-mit-pushing-limits) · [TrainingPeaks](TRAININGPEAKS.md)
5. **Geräteprüfung** nach [GERAETETEST.md](GERAETETEST.md) (echte FPS, Hörprobe Musik, iOS/Android, NoSleep).

**Entscheidungen/Kleinigkeiten:**
6. ✔ FIT-GPS bei der Fähre: bleibt wie es ist (gerade Linie ≈ 17 km übers Wasser, Distanz korrekt) – Entscheidung des Nutzers 05.12.2026.
7. Kosmetik: Minikarten zeigen die Lagune als Land; Delfine nur aus der Ferne; Boot in der Überfahrt klein.
8. Simulator-Schalter (Entwicklung) später wieder entfernen.
9. Von der Engine festgelegt, ggf. anpassen: 3 abgelehnte Befehle in Folge → Abbruch mit STOP; Rückgabewerte
   `train` 0/5/6/130 (docs/CLI.md). Hinweis Garmin: `fit-file-faker` 2.3.0 pinnt `openpyxl==2.5.12` und `bitstruct==8.11.1`.
10. **Eigene Konfiguration auf dem Pi:** `connect_on_start = false` setzen (sonst bleibt das Band dauerhaft verbunden;
    `install.sh` warnt beim Update). Neue Schlüssel `pause_disconnect_s`/`pause_auto_finish_s` optional (Standard 600/1800 s).

## Arbeitsweise (Kurzfassung, verbindlich: CLAUDE.md)

- Deutsch für Doku/UI/Commits, Code-Bezeichner englisch.
- Nach jeder abgeschlossenen Änderung committen und pushen (Branch `main`).
- Keine Zugangsdaten, Tokens, BLE-Adressen realer Geräte oder persönlichen Daten ins Repo.
- Sicherheitsregeln aus CLAUDE.md sind verbindlich (Whitelist der Befehle, Grenzen serverseitig,
  Steigung nur bei laufendem Band, Phase-0-Sperre).
- Am Ende jeder Phase: Tests, kurzer Bericht (hier eintragen), Commit, Push.

## Verlauf

- 28.11.2026: Phase 0 (Plan, Abbruchtest) und Phase 1 (BLE-Kern, Simulator, CLI) fertig.
- 28.11.2026: Phase 2a fertig (Nutzer, Workout-Modell, ZWO-Import/-Export, Bibliothek, CLI users/workouts); Phase 2b begonnen.
- 28.11.2026: Phase 2b fertig (Engine, Aufzeichnung, Historie, CLI train/history); Phase 3a begonnen.
- 28.11.2026: Phase 3a fertig (FastAPI, REST, WebSocket, `/api/stop`, Origin-Prüfung, `serve`); Wettlauf START/STOP behoben
  (`_stop_seq` in MyRunTreadmill: kein START/Tempo/Steigung nach angefordertem STOP). Phase 3b begonnen.
- 28.11.2026: Phase 3b fertig (Weboberfläche, Screenshots). Handversatz bezieht sich jetzt auf das gekappte
  Plantempo (vorher z. B. „-4,2“ unter der Phase-0-Sperre). QZ-Recherche: docs/QZ_KANAELE.md.
- 28.11.2026: Phase 4 fertig (HF-Gurt, Zonen, Stabilitätstest; Laufband-Vorrang im BLE-Koordinator). Phase 5 begonnen.
- 28.11.2026: Phase 5 fertig (FIT-Export, validiert mit garmin-fit-sdk und fitdecode; Fit File Faker; Garmin-Anmeldung
  mit MFA, nur Token gespeichert; Auto-Upload abschaltbar, Standard aus). Phase 6 begonnen.
- 28.11.2026: Phase 6a fertig (Dienststart stoppt laufendes Band, auch wenn die Statusabfrage scheitert; Beispiele als
  Paketdaten; Installationsskripte; systemd mit sd_notify-Watchdog). Phase 6b (README, Doku für Dritte) begonnen.
- 28.11.2026: Phase 6b fertig. `phase0_max_speed_kmh` auf höchstens 3,0 begrenzt (Sperre nur mit `phase0_lock = false`
  aufhebbar); klarere Meldung bei unlesbarer Konfiguration (CLI auf dem Pi mit sudo). **Alle Phasen 0–6 umgesetzt;
  nächster Schritt: Tests am echten Gerät durch den Nutzer (offene Punkte oben).**
- 28.11.2026: ShellCheck-Befunde in den Installationsskripten behoben. Alle 370 Tests grün,
  einschließlich ShellCheck 0.11.0 und der Trockenläufe. START und STOP im Simulator geprüft.
- 28.11.2026: ShellCheck-Änderungen von Codex geprüft (SC2015 durch if-Blöcke ersetzt, SC2034 in common.sh gezielt
  abgeschaltet – korrekt); `bash -n` und Trockenläufe aller Skripte ok, 369 Tests grün (ShellCheck hier nicht
  installiert, der Test wird übersprungen). Liste der offenen Punkte neu nummeriert.
- 28.11.2026: Wochenkalender für geplante Intervals.icu-Läufe und Import in die Bibliothek ergänzt, auch für
  Einheiten aus Pushing Limits. ZWO, geplante FIT-Läufe und MyRun-JSON sind per Datei importierbar.
  374 Tests und Browserprüfung mit nachgebildeter Kalender-API erfolgreich. Der Abgleich mit einem echten Konto ist offen.
  [Einrichtung](BEDIENUNG.md#trainingskalender-mit-pushing-limits)
- 28.11.2026: Für TrainingPeaks sind Dateiimport und Kalenderabo über Intervals.icu dokumentiert.
  Der direkte API-Zugang setzt eine Partnerfreigabe voraus. [TrainingPeaks](TRAININGPEAKS.md)
- 28.11.2026: Tagesvorschläge und direkter Kalenderstart fertig. Die vollständige Testsuite meldet 377
  bestandene Tests. Der Kalenderablauf im Browser wurde mit Testdaten im Simulator geprüft und bebildert.
- 28.11.2026: Demo über GitHub Codespaces (`.devcontainer/`, startet nur den Simulator, Phase-0-Sperre bleibt aktiv) und
  lokal (README „Demo ausprobieren“). Neu: `[web] allowed_origins` / `serve --allow-origin` (nur exakte Origins,
  Standard leer). 382 Tests grün. Im echten Codespace noch ungetestet.
- 28.11.2026: Standard-Branch ist `main`; alter Branch `ccr-4376a6b9-9wvo4q` entfernt.
- 28.11.2026: Installationsskripte erkennen das System (Raspberry Pi OS/Debian bzw. Fedora 43–45, Override `--os`);
  Fedora: dnf, System-Python 3.14, keine Gruppe `bluetooth`, firewalld/SELinux berücksichtigt; Pi: Python 3.13;
  `--with-garmin` installiert gcc (bitstruct 8.11.1 nur als Quellpaket); neue Optionen `--no-service`, `--python`.
  Testsuite inkl. Extras unter Python 3.13, 3.14.10 und 3.15.2 grün; 407 Tests. Doku: [FEDORA_NOTEBOOK.md](FEDORA_NOTEBOOK.md).
  Auf echtem Fedora/Pi noch ungetestet.
- 29.11.2026: QZ-Quellcode zum BLE-Abbruch mit dem Phase-0-Testplan abgeglichen. Der Testplan präzisiert
  die Angaben zum Messaufbau und unterscheidet Adapterabschaltung per `rfkill`, Softwarehänger und
  vollständigen Stromausfall. Messwerte für das echte MyRun stehen noch aus. [Abbruchtest](PHASE0_BLE_ABBRUCHTEST.md)
- 29.11.2026: Neues Verhalten bei Verbindungsverlust (Entscheidung des Nutzers): ≤ 10 s Training läuft weiter,
  länger „nur beobachten“ mit Popup (Steuerung übernehmen / STOP); ebenso bei Dienststart mit laufendem Band und bei
  `status_stale`. Während der Trennung angeforderter STOP wird immer nachgeholt, sonst keine aufgestauten Befehle.
  Optionen `on_reconnect`, `resume_window_s`, `on_service_start_running`, `on_status_stale` ("stop" = altes Verhalten).
  438 Tests grün (ein einzelner Testfehler im ersten Gesamtlauf direkt nach der Agentenarbeit, in 8 weiteren Läufen nicht
  reproduzierbar – vermutlich Umgebung; bei erneutem Auftreten mit `-rf` den Testnamen festhalten).
  Auftrag: [auftraege/VERBINDUNGSVERLUST.md](auftraege/VERBINDUNGSVERLUST.md). Screenshot: [Popup](img/beobachten_iphone.png).
- 29.11.2026: Der Nutzer hebt die Phase-0-Sperre auf seinem Fedora-Laptop bewusst vor dem Abbruchtest auf
  (`phase0_lock = false` in seiner lokalen Konfiguration; „Ich bin mir der Gefahr bewusst“). Im Repo bleibt der
  Standard `phase0_lock = true` zum Schutz Dritter. Der Abbruchtest bleibt offen.
- 29.11.2026: Rückmeldung vom Fedora-Notebook (Python 3.14, ohne Extra `garmin`): 5 Testfehler, alle in Tests, nicht in der
  Laufbandsteuerung. Behoben: Garmin-CLI-Tests werden ohne Extra übersprungen; Trockenlauf-Tests der Installation sind
  unabhängig von firewalld/SELinux des Testrechners (`MYRUN_SELINUX`, `MYRUN_FIREWALLD` nur für Tests). Nachgestellt:
  410 passed, 20 skipped.
- 29.11.2026: **Erster Kontakt am echten Gerät** (Fedora-Laptop): Verbindung, `QSWaitForStartRC` ok. Ein zweites FTMS-Init auf
  derselben Verbindung (Dienststart-Prüfung, danach „Training laden“) beantwortet das MyRun mit `80 00 04`
  (OPERATION_FAILED). Behoben: Init nur einmal je Verbindung; `80 00 04` auf Init wird toleriert (wie in
  myrun_diagnostics/qdomyos-zwift, die die Antwort nicht auswerten); Simulator bildet das nach. Anzeige „null“ auf der
  Laufband-Seite (und am Trainingsende) behoben. 440 Tests grün.
- 29.11.2026: Rückmeldungen nach dem ersten Training umgesetzt ([Auftrag](auftraege/FEEDBACK_2911.md)): FIT mit Höhe
  (`altitude`, `total_ascent/descent`, Basis `[fit] base_altitude_m`, wählbarer `sub_sport`); Handversatz gilt bis
  Trainingsende (+ „Versatz zurücksetzen“); Sollwertänderungen an der Konsole werden zum Versatz (eigene Befehle und
  Quittungen ausgeschlossen); ERG-Modus an/aus (aus = nur aufzeichnen, Plan läuft weiter); Bildschirm bleibt an über
  NoSleep.js 0.12.0 (auch über http). 468 Tests grün. Am Gerät offen: NoSleep auf echtem iOS/Android.
- 29.11.2026: Am Gerät bestätigt (Nutzer): Tempoänderungen an der Konsole werden auch während der App-Steuerung
  (`QSRunningRC`) angenommen.
- 29.11.2026: Garmin Connect zeigt die aus der Steigung berechnete Höhe bei `sub_sport = treadmill` als Höhenkurve
  (geprüft mit dem nachbearbeiteten FIT des ersten Trainings: 100–192 m, 93 m Anstieg). Standard bleibt `treadmill`.
  Befund dabei: 8 beschädigte Statusantworten (Steigung 49/50 statt 4,9/5,0 – Dezimalpunkt fehlte); Prüfsumme der
  Textantworten belegt (Bytesumme mod 256, 111 echte Antworten).
- 29.11.2026: Textantworten mit falscher Prüfsumme werden verworfen (`CorruptReply`, Zähler `corrupt_replies`, bei
  Bedarf einmal sofort neu gelesen); Plausibilitätsgrenzen in `parse_status`; Ausreißerfilter der Steigung für Höhe/FIT.
  Befund: Die letzten drei Ziffern von `@FWVER#` sind die Prüfsumme – die Firmware heißt `WFW0699_BA30.35`
  (myrun_diagnostics nennt `WFW0699_BA30.35167`). Simulator erzeugt jetzt echte Prüfsummen. 508 Tests grün.
- 29.11.2026: Plan für eine 3D-Streckenansicht (three.js im Browser, Häppchen H0–H10 mit festen Schnittstellen und
  getrennten Dateien für paralleles Arbeiten, auch mit Codex): [PLAN_3D.md](PLAN_3D.md). Noch nicht umgesetzt.
- 29.11.2026: Virtueller Kurs „Klaus Island“ (Option je Nutzer, Standard aus): fiktive 10-km-Runde vor der Westküste
  Sardiniens (Mitte 40,2000° N / 8,3301° O, 9,5–12,5 km vor der Küste, Hoheitsgewässer, Zeitzone Europe/Rome; offline
  geprüft: alle Punkte Wasser, kein Land im 3-km-Umkreis). FIT mit GPS und `virtual_activity`, GPX-Export, Inselskizze in
  der Historie. 526 Tests grün. [VIRTUELLER_KURS.md](VIRTUELLER_KURS.md). Offen: Darstellung bei Garmin/Strava.
- 29.11.2026: H0 fertig. Das 3D-Kursformat wird validiert, drei JSON-Beispiele sind im Wheel enthalten.
  Die vollständige Testsuite auf Basis von `b405019` meldet 641 bestandene Tests. [3D-Dokumentation](3D.md#h0--kursformat-und-beispiele)
- 29.11.2026: H3a fertig. Der 400-m-Bahn-Generator erzeugt eine Runde mit Start-/Ziellinie und flachem
  Höhenprofil. Die vollständige Testsuite meldet 645 bestandene Tests. [400-m-Bahn](3D.md#h3a--400-m-bahn)
- 29.11.2026: H3b fertig. Die Streckenlänge folgt den Distanzschritten und dem Referenztempo des Nutzers
  für Zeitschritte. Die vollständige Testsuite meldet 660 bestandene Tests.
  [Strecke pro Workout](3D.md#h3b--strecke-pro-workout)
- 29.11.2026: Bilder zur Garmin-Aktivität: Übersichtsbild (alle Kennwerte, Diagramme, Runden, ggf. Inselkarte) und
  Diagrammbild (Pillow, DejaVu-Schrift); Übersicht am Trainingsende in der App; nach dem Upload automatisch an die
  Garmin-Aktivität angehängt (`garmin.upload_images`, Standard an; ID aus `detailedImportResult.successes[0].internalId`).
  540 Tests grün (der WIP-Commit e87a9db davor hatte 4 rote Garmin-Tests – behoben). Offen mit echtem Konto: ID in der
  Antwort, Anzeige der Fotos.
- 29.11.2026: 3D-Themen festgelegt ([3D_THEMEN.md](3D_THEMEN.md)): Bar „Zum Laufenden Fass“ an jeder Strecke (auch 400-m-Bahn),
  Gummiente als Easter Egg, Affenstatue mit fünf Köpfen, keine Voodoo-Hütte; Spielideen H12–H15 vor weiteren Inseln (H16,
  ganz zuletzt). Nur geplant.
- 29.11.2026: H1 fertig (Claude): three.js 0.170.0 lokal, Seite „Strecke 3D“ (`#/3d`) mit Grundszene (Himmel, Meer,
  Platzhalter-Insel, Licht), Geräteregeln (PC/Tablet direkt, Smartphone nur quer und nach Aktivierung), Qualitätsstufen,
  `3d/engine.js`, `3d/device.js`, `pages/scene3d.js`. 665 Tests grün. Offen bei Codex: H3c, H9 (H2 optional).
  Als Nächstes möglich ohne Konflikt: H3d (Klaus Island als course3d), H7 (Server-Schnittstellen).
- 29.11.2026: H3d fertig (Claude): Klaus Island als `course3d` (`courses/island3d.py`; Modi `island_fixed` mit festen Hügeln,
  72 m Anstieg/Runde, max. 5 %, Gipfel bei km 6,5, und `island_follow`), lokale Meter ↔ GPS, Kulisse mit Palmen, Leuchtturm,
  Steg, Wrack, Truhen je km, Bar „Zum Laufenden Fass“ nahe Start/Ziel, Affenstatue mit fünf Köpfen, Gummiente bei 3730 m.
  678 Tests grün. Als Nächstes H7 (Claude).
- 29.11.2026: H7 fertig (Claude): `courses/catalog.py`, `courses/scene3d.py`; `GET /api/courses3d`, `/api/courses3d/{id}`,
  `/api/training/course3d`; `POST /api/training/load` mit `course3d: {kind, loop_km?}`; Snapshot-Feld `scene3d`
  (intervall- bzw. distanzgenau, Höhe aus Profil oder Bandsteigung); Auswahl „3D-Strecke“ im Training-Dialog. 710 Tests grün.
  **Für Codex (H3c):** Der Server erwartet `courses.adapt.generate_adapted_course(workout, user, loop_km=...)`; bei anderem
  Namen nur `loop_generator()` in `web/api.py` anpassen. Als Nächstes möglich: H5 (Szene), H6 (Bewegung), H4 (Modelle), H8.
- 30.11.2026: H2 fertig. HUD mit Trainingsdaten, Verbindungen, Rundenzähler und optionalem Höhenprofil.
  Node-Playwright prüfte die Anzeige im Simulator mit laufendem Training und die globale STOP-Leiste.
  718 Tests grün. Die gemeinsame Einbindung mit `createCourseView` ist zu prüfen, sobald H5/H6 auf `main` liegt.
  [Einblendung](3D.md#h2--einblendung) · [Screenshot](img/3d_h2_hud.png)
- 30.11.2026: H3c fertig. Der Rundengenerator ist über H7 verfügbar und übernimmt die geplanten
  Steigungen auf proportional verteilte Kursabschnitte. Offen bleibt die Darstellung eines möglichen
  Höhenversatzes am Ringschluss (H5/H6). 737 Tests grün.
  [Angepasste Runde](3D.md#h3c--an-das-workout-angepasste-runde)
- 30.11.2026: H9 fertig. `3d/theme.js` enthält Farben für Insel und Stadion, Ortsnamen und das Aussehen
  der Kilometertruhen. Der Gestaltungsleitfaden hält die Motiv- und Platzierungsregeln fest. 737 Tests grün.
  [Gestaltung](3D.md#h9--gestaltung)
- 30.11.2026: H5 + H6 fertig (Claude): Szene aus dem `course3d` (Gelände, Weg, Meer, Palmen, Leuchtturm, Wrack, Truhen, Bar
  „Zum Laufenden Fass“ an jeder Strecke, Gummiente, Affenstatue, Intervall-Tore, Stadion), Läuferfigur, Kamera (Verfolger/Ego),
  weiche Bewegung aus `scene3d` (H7), zusammen mit Codex' HUD (H2) in `pages/scene3d.js`. Codex: H2, H3c, H9 fertig.
  746 Tests grün. Screenshots `docs/img/3d_h56_*.png`. Offen: H4 (CC0-Modelle), H8 (Leistung; Schatten teuer), H10, H11,
  danach H12–H15, zuletzt H16.
- 30.11.2026: H10 fertig (Claude): FIT-GPS folgt bei 3D-Strecken der Position der 3D-Ansicht (Spalte `course_progress_m`),
  Virtual Run; erzeugte Strecken liegen um den Klaus-Island-Anker in einem geprüften Wasserrechteck ±7 km (Europe/Rome);
  Strecken über ~25 km offen/~37 km Runde werden für GPS verkleinert (Distanz in den Records bleibt echt). Historie zeigt die
  Spur auf der 3D-Strecke. 773 Tests grün. Hinweis: Strava könnte bei verkleinerten Langstrecken die Distanz aus GPS rechnen –
  mit echtem Konto prüfen. Kosmetik offen: Skizze offener Strecken zeigt die Schlusslinie des Umrisses.
- 30.11.2026: H11 fertig (Claude): Wegenetz auf Klaus Island (14 Knoten, 18 Kanten, 6 Routen: Küstenrunde 10 km plus Abzweige
  Windseildorf, Kap der Windlaternen, Fächerpalmenhöhe/Gipfel, Treibholzriff); Kreuzungs-Overlay 200 m vorher (Tippen oder
  Pfeiltasten, ohne Wahl Standardweg), Wegweiser, `POST /api/training/route_choice` (nur für die nächste Kreuzung, sonst 409);
  GPS und Historie folgen der gelaufenen Kantenfolge. Netz nur bei „Klaus Island fest“. 820 Tests grün.
  Offen: Vorauswahl einer ganzen Route beim Laden. Bei Codex: H8, H4. Danach H12–H15, zuletzt H16.
- 30.11.2026: Wunsch des Nutzers H11b beauftragt ([Auftrag](auftraege/H11B_ROUTEN_GELAENDE.md), Agent arbeitet): Route beim
  Laden wählen; Wegenetz auch bei „Weg folgt Band“; neuer Modus „Insel steuert Steigung“ (Bandsteigung aus dem Inselgelände,
  bergab 0 %, Stärkeregler 0–100 %, höchstens alle 5 s, Stufen 0,5 %, nur über SafetyGuard); Umschalten während des Laufs mit
  Bestätigung. FIT-Höhe bleibt immer aus der echten Bandsteigung. Codex: H8, H4 (Dateien siehe Auftrag, nicht anfassen).
- 30.11.2026: H11b fertig (Agent, von Claude geprüft): Route beim Laden wählbar (6 Routen, Kreuzungsvorgabe folgt der Route,
  Abweichen möglich, GPS folgt der Route); Wegenetz auch bei „Weg folgt Band“ (gelaufene Kanten folgen live der Bandhöhe);
  neuer Modus „Insel steuert Steigung“ (`island_terrain`: Steigung aus dem Gelände 40 m voraus, bergab 0 %, Stärke 0–100 %,
  0,5-%-Stufen, höchstens alle 5 s, nur über `_apply_targets`/SafetyGuard, nur bei laufendem Band und ERG an);
  `POST /api/training/island_mode` zum Umschalten während des Laufs (409 mit Vorschau „Steigung wird auf x % gesetzt“, dann
  `confirm`); Umschalter auf der Live-Seite und zugeklappt in der 3D-Ansicht. FIT-Höhe bleibt aus der echten Bandsteigung.
  Dazu: Ego-Kamera blendet die eigene Figur aus und sitzt 0,3 m davor ohne Nachlauf (Wunsch des Nutzers). 827 Tests grün
  (Garmin-Extras in der Prüfumgebung nicht installiert → übersprungen). Screenshots `docs/img/3d_h11b_*.png`.
  Offen: Bestätigung nur bei laufendem Band mit ERG an (in Pause/bereit wird ohne Rückfrage gewechselt; die Steigung wird erst
  nach START/Fortsetzen gesetzt). Wegweiser/Palmen folgen bei „Weg folgt Band“ nicht der live gehobenen Höhe.
- 30.11.2026: 3D-Ansicht mit Knopf „Vollbild“ (STOP-Leiste bleibt sichtbar). Planung „Piraten-Sportfest“ im Innenraum der
  400-m-Bahn (H17a–c) in [3D_THEMEN.md](3D_THEMEN.md) – noch nicht umsetzen, Auswahl durch den Nutzer offen.
- 30.11.2026: Entscheidungen des Nutzers: Tempo-Schrittweite einheitlich **0,5 km/h** (Web und CLI); übrige offene Punkte
  „wie geplant“ (u. a. Abbruch nach 3 abgelehnten Befehlen bleibt). H12 beauftragt ([Auftrag](auftraege/H12_GEISTER_TEMPOMACHER.md)):
  Geister-Läufer aus bestem/letztem Lauf auf demselben Kurs **oder mit fester Pace**, reine Anzeige. Codex: H8, H4.
- 30.11.2026: H8 fertig. Stufen steuern Schattenkarte, Nebel, Sichtweite, Pixelverhältnis und Vegetation. Playwright prüfte
  die automatische Absenkung, die gespeicherte Stufenwahl und den STOP. 865 Tests grün. Die FPS je Stufe stehen im Vergleich.
  [Leistung und Geräte](3D.md#h8--leistung-und-geräte) · [Screenshot](img/3d_h8_automatik.png)
- 30.11.2026: H4 fertig. Lokaler glTF-Loader und 17 lizenzgeprüfte CC0-Modelle mit Stand- und Laufanimation.
  Playwright prüfte Insel, Stadion und den prozeduralen Ersatz bei einer beschädigten Modelldatei.
  Die Dateien sind im Wheel enthalten. 865 Tests grün.
  [Quellen und Lizenzen](3D_ASSETS.md) · [Insel](img/3d_h4_insel.png) · [Stadion](img/3d_h4_stadion.png)
- 30.11.2026: H12 fertig (Agent, von Claude geprüft): Geister-Läufer beim Laden wählbar (Aus / bester Lauf / letzter Lauf auf
  demselben Kurs / **feste Pace** 2:30–15:00 min/km, Pace auch ohne 3D-Strecke). Geist-Zeit = eigene Trainingszeit nur im Zustand
  „läuft“ (Pause/Verbindungsverlust halten ihn an); durchscheinende Figur auf der eigenen Route, Abstandsanzeige in m und s
  (3D oben mittig, Live-Kachel), Ergebnis in summary/Historie; `GET /api/history/{user}/ghost_candidates`. Reine Anzeige, keine
  Befehle. Tempo-Tasten 0,5 km/h (Web und CLI). Kreuzungsfenster in der 3D-Ansicht höher gesetzt (verdeckte die Werkzeugleiste).
  868 Tests grün. Offen: Kalender-Pfad lädt ohne 3D-Kurs/Geist; Geistfigur in großer Entfernung klein (Schild skaliert).
  Nächstes laut Plan: H13 (Sprüche), H14, H15, H17a–c, zuletzt H16. Codex: H8 und H4 fertig (Geist nutzt das neue Läufermodell aus H4).
- 30.11.2026: H17 (Piraten-Sportfest im Stadion-Innenraum) beauftragt ([Auftrag](auftraege/H17_STADION_SPORTFEST.md)), Häppchen
  H17a (Kulisse), H17b (Reaktionen, Affenaugen bei jeder vollen 1-km-Marke), H17c (Publikum, Papagei, Geisterschiff).
  Codex arbeitet parallel an auswählbaren Läuferfiguren (Vergleichsbilder, Profilfeld, 360°-Vorschau) – dessen Dateien
  (`avatar.js`, `ghost.js`, `motion.js`, `assets*`, `users.py`, Nutzer-Seite) sind für H17 tabu.
- 30.11.2026: Kreuzungsauswahl in 3D durchscheinend. Entscheidungen des Nutzers zur Streckenauswahl: drei Fragen (Strecke:
  Klaus Island mit Route | Workout-Strecke mit Häkchen „als Runde von x km“ | keine; Steigung: Workout | Gelände; Darstellung:
  feste Kulisse (Standard) | Weg folgt Band – beide bleiben). 400-m-Bahn wird ein Stadion auf Klaus Island mit Route und
  Abzweig. Auftrag [H11c](auftraege/H11C_STRECKENWAHL_STADION.md), startet nach H17a/b.
- 30.11.2026: H17a + H17b fertig (Agent, von Claude geprüft): Piraten-Sportfest im Innenraum der 400-m-Bahn – Affenstatue mit fünf
  Köpfen auf Rasen-Schatzkarte, gestrandetes Piratenschiff mit Rundensegel, Wurfanlage (Kanonenkugeln, Anker, Harpunen),
  Wassergraben mit Gummiente und Krake, Sandgrube als Ausgrabung, Truhen an den 100-m-Marken, Hängematte mit Pirat, Kanonen.
  Reaktionen: Augen aller fünf Köpfe leuchten bei jeder vollen 1-km-Marke, Truhen öffnen sich, Kanonen bei Start/Intervall,
  Ente wechselt je Runde, Pirat wacht bei Tempoanstieg auf. Freistreifen (3 m, ≤ 1,2 m) und Budget (45 Objekte, ~15 200 Dreiecke)
  per Test geprüft. Als verschiebbare Gruppe gebaut (`buildStadiumInfield`, `createStadiumFun`) für das Insel-Stadion (H11c).
  881 Tests grün. Screenshots `docs/img/3d_h17_*.png`. Nächstes: H11c, dann H17c. In Arbeit: Inselkarte (Agent), Figuren (Codex).
- 30.11.2026: Inselkarte fertig (Agent, von Claude geprüft): neue Seite „Inselkarte“ (`#/karte`) mit 2D-Karte (SVG, zoombar, Routen
  hervorheben, Kreuzungen/Wege antippen) und drehbarer 3D-Ansicht; Daten zur Laufzeit aus `/api/courses3d` – neue Routen/Orte
  erscheinen automatisch. Gummiente bewusst nicht eingezeichnet (Easter Egg). Doku-Bilder und Routentabelle in
  [KLAUS_ISLAND_KARTE.md](KLAUS_ISLAND_KARTE.md), Erzeugung `tools/make_island_map.py` und `tools/island_map_3d/render.mjs`.
  885 Tests grün. Bekannt (aus `scenery.js`): Wasserfläche quadratisch begrenzt, Gelände außerhalb des Fokus grob. In Arbeit: H11c.
- 30.11.2026: Entscheidung des Nutzers: Inselkarte 3D stark überhöht (Standard 6×, Regler 1×–10×), Laufansicht bleibt gedeckelt.
  [Auftrag](auftraege/KARTE_UEBERHOEHUNG.md), startet nach H11c (gleiche Szenendateien).
- 30.11.2026: H11c fertig (Agent, von Claude geprüft): neue Streckenauswahl im Training in drei Schritten (Strecke: Klaus Island
  mit Route | Workout-Strecke mit „als Runde von x km“ | keine; Steigung: Workout | Gelände; Darstellung: feste Kulisse |
  Weg folgt Band), Standard Klaus Island/Küstenrunde/Workout/feste Kulisse; alte gemerkte Werte werden übernommen.
  Stadion am Salzmuschelkai als Ort auf der Insel (215 m landeinwärts, eingeebnet, Tribünen, Bar, H17-Innenraum), Abzweig
  100 m nach dem Start („Weggabel Stadion“), Schleifenkante „Noch eine Runde“ (400 m), Rückweg zur Küste; Route „Stadion
  (400-m-Bahn)“. `track_400` bleibt für alte Läufe/API, wird nicht mehr angeboten. Übersichtskarte zeigt das Stadion
  (Layout passt sich der Routenzahl an). 905 Tests grün. Offen: bei „Weg folgt Band“ kann am Stadionknoten ein Höhensprung
  entstehen; Schotterfläche um die Tribünen von weitem hell. Nächstes: Inselkarte 3D-Überhöhung, dann H17c.
- 30.11.2026: Inselkarte 3D stark überhöht (Standard 6×, Regler 1×–10×, je Browser gemerkt; auf dem Handy oben in der Karte),
  feines Gelände über die ganze Insel, Wasserrand und Geländeblock behoben, Schotter ums Insel-Stadion dezenter. Neue Optionen
  `maxDisplayRange`/`fineCell`/`waterSize` nur aus `3d/islandmap.js`; Laufansicht unverändert gedeckelt
  (`test_run_view_keeps_cap_and_factor_without_options`). 910 Tests grün. Nächstes: H17c. Codex: Figuren.
- 30.11.2026: H17c fertig (Agent, von Claude geprüft): Piraten-Fans auf den Tribünen (instanziert, nur < 300 m sichtbar, „hoch“
  ~3 700 Fans/100 000 Dreiecke, „niedrig“ keine), La-Ola bei jeder vollen 1-km-Marke (mit den Affenaugen), Papagei auf dem
  Flutlichtmast, Geisterschiff vor dem Salzmuschelkai (nur „mittel“/„hoch“). Insel-Stadion geprüft, `track_400` nicht im Browser.
  914 Tests grün. H17 damit komplett. Offen laut Plan: H13 (Sprüche), H14 (Schatzkarte/Abzeichen, Gummiente finden),
  H15 (Musik/Signale), zuletzt H16. Codex: Figuren.
- 30.11.2026: Drei CC0-Figuren ausgewählt und zusammen mit Klötzchenfigur sowie Quaternius-Läufer auf
  Klaus Island verglichen. Die 15 Aufnahmen zeigen dieselbe laufende Simulator-Szene bei aktiver
  Phase-0-Sperre. 950 Tests grün auf dem verwendeten Ausgangsstand. Die Standardwahl bleibt offen.
  [Figurenvergleich](3D_FIGUREN.md)
- 30.11.2026: H13 (Papagei-Sprüche, Laufduell mit dem Geisterkapitän) beauftragt ([Auftrag](auftraege/H13_SPRUECHE.md)).
- 30.11.2026: Läuferfigur im Profil wählbar. 360°-Vorschau mit Stand, Lauf, reduzierter Bewegung
  und Bildliste ohne WebGL 2. Der Simulator-Browsertest prüfte Speicherung, Laden der ausgewählten
  Figur, Geist, Ego-Ansicht und den Ersatz bei Ladefehlern. `runner` bleibt die Vorgabe.
  Im Wheel sind drei Figuren und fünf Vorschaubilder mit zusammen 564.660 Bytes zusätzlich enthalten.
  973 Tests grün.
  [Figurenwahl](3D.md#läuferfigur-im-nutzerprofil) · [Profilvorschau](img/figuren/profil-vorschau.png)
- 30.11.2026: H13 fertig (Agent, von Claude geprüft, Sprüche gelesen): Papagei (Start, km, Pause/Weiter, Ziel, Stadion, Gipfel,
  Geist überholt/Abstand schrumpft) und Geisterkapitän (nur mit Geist: Duell-Auftakt bei Tempoanstieg, gehalten/verpasst bei
  Mittel ≥ Soll − 0,3 km/h, überholt dich, Abstand wächst, im Ziel); 155 eigene Sprüche in `3d/sprueche.json` (+ `sprueche.js`,
  Gleichheit per Test). Sprechblase in 3D, Zeile auf der Live-Seite, Menü „Sprüche“ (an/aus, selten/normal/oft, Kapitän).
  Keine Sprachausgabe (kommt mit H15). 931 Tests grün. Offen: wachsender eigener Vorsprung ohne Spruch.
- 30.11.2026: H14 (Schatzkarte, Abzeichen, goldene Truhe) beauftragt ([Auftrag](auftraege/H14_SCHATZKARTE_ABZEICHEN.md), Claude-Agent).
  Codex: Kalender-Pfad (Kalender-Training mit 3D-Strecke und Geist) und Spruch für wachsenden eigenen Vorsprung.
- 30.11.2026: H14 fertig (Agent, von Claude geprüft): Schatzkarte je Nutzer (gelaufene Wege in 4 Stufen, Rest als Nebel,
  Abdeckung in %, Truhen an erreichten Orten; 2D und 3D auf der Inselkarte), 20+ Abzeichen (Routen, Orte, Distanzen, Geist,
  Duell ≥ 2 gehaltene Intervalle, Gummiente – bleibt geheim bis gefunden, goldene Truhe bei Bestleistung auf demselben Kurs).
  Auswertung nach dem Speichern (`badges.py`, `<data_dir>/treasure/<nutzer>/treasure.json`, Fehler stören das Speichern nie),
  Neuberechnung per CLI `badges rebuild` und API. Anzeige am Trainingsende, in der Historie, „Gummiente gefunden!“ und
  „Goldene Truhe!“ in 3D. 987 Tests grün. Offen: Übersichtsbild ohne Abzeichen; gelöschte Läufe erst nach Neuberechnung raus.
- 30.11.2026: H15 (Klang: Kanone, Schiffsglocke, km-Glasen, Fanfare, Stadion-Jubel, adaptive Musik, Sprüche vorlesen) beauftragt
  ([Auftrag](auftraege/H15_KLANG.md)); alles im Browser synthetisiert, Alarmton aus `sound.js` hat Vorrang (alles andere stumm).
- 30.11.2026: H15 fertig (Agent, von Claude geprüft): alle Klänge im Browser synthetisiert (keine Dateien) – Kanone zum Start
  (optional bei Intervallwechsel), Schiffsglocke beim Intervallwechsel (2/3 Schläge), Glasen je km, Fanfare im Ziel, Jubel im
  Stadion, Papageien-Krächzen; generative Musik (eigene Seemannsstimmung, ruhig/treibend nach Soll-Tempo, aus bei Pause);
  Sprüche vorlesen per Browser-Sprachausgabe. Menü „Klang“ (Standard: Signale an, Musik aus, Vorlesen aus, 50 %). Alarmton
  unverändert mit Vorrang: bei kritischem Alarm/„Ton aus“ sofort alles stumm, Lautstärke gedeckelt unter dem Alarm; Klangmodul
  wird in `app.js` abgesichert nachgeladen (Fehler darin blockieren nie STOP/Alarme). 1007 Tests grün. Klangqualität nur nach
  Gehör prüfbar. Nächstes: H16 (weitere Inseln) – ganz zuletzt laut Nutzer.
- 30.11.2026: Entscheidungen des Nutzers zu H16: zuerst Fähre + Archipel (H16a), dann Vulkaninsel (H16b). Überfahrt ohne
  Laufunterbrechung als 20-m-Übergangskante (Speedboot; Brücke später für Nachbarinseln), ohne Wahl auf der Insel bleiben.
  [Auftrag](auftraege/H16_ARCHIPEL_FAEHRE_VULKAN.md) – noch nicht gestartet (Freigabe des Nutzers abwarten).
- 30.11.2026: Nutzer: Routen jeder Insel direkt wählbar; Start mit der Vulkaninsel (H16b, eigenständig mit Routen und Anleger),
  danach Fähre/Archipel (H16a). H16b gestartet (Agent).
- 30.11.2026: H16b Vulkaninsel fertig (Agent, von Claude geprüft): eigenständige, direkt wählbare Insel (Auswahl „Strecke“:
  Klaus Island | Vulkaninsel | Workout-Strecke | keine; API-Feld `course3d.island`, rückwärtskompatibel). Küstenrunde 7 km,
  Krater 205 m, Serpentinen 6–10 % (Gelände-Modus durch die Grenzen gekappt), 5 Routen (Aschenküste, Lavafeldweg, Serpentinen
  zum Gipfel, Kraterrunde, Große Vulkanrunde), Grog-Brauerei am Krater, Bar am Hafen, Lavafelder, Rauchsäule, Funken/Asche,
  neue versteckte Gummiente, Abzeichen „Kraterrand erreicht“/„Lavafeld-Läufer“, Musikstimmung Vulkan, GPS 15 km westlich von
  Klaus Island (geprüft). Anleger-Knoten für H16a vorbereitet. Karten in Vulkanfarben (Claude). 1040 Tests grün.
  Offen: Sprüche für Vulkan-Orte, Lavarisse nah am Weg kräftiger. Nächstes: H16a Fähre/Archipel.
- 30.11.2026: H16a (Archipel und Fähre) gestartet (Agent, Zwischenstand in /tmp/myrun_h16a_stand.md). Bei Unterbrechung durch
  das Nutzungslimit setzt Claude um 23:40 (Europe/Berlin) selbst fort (geplante Erinnerung).
- 30.11.2026: Kalendertraining ergänzt um die gemeinsame 3D-Strecken- und Geisterauswahl aus der Bibliothek.
  Die stabile Workout-ID `icu-<Termin-ID>` ermöglicht den Vergleich früherer Läufe auf erzeugten und angepassten
  Workout-Strecken. Tests prüfen „bester“ und „letzter Lauf“, getrennte Termine und die Rundenlänge.
  Im Simulator wurden Laden, bestätigter START und sichtbarer Geist geprüft. Der Browser-Test bestätigt,
  dass die Auswahl beim Wechsel vom Kalender über die Bibliothek zu Training erhalten bleibt.
  [Kalendertraining mit Geist](img/3d_kalender_geist.png)
- 30.11.2026: H13 ergänzt: Der Papagei kommentiert den wachsenden eigenen Vorsprung vor dem Geist mit zehn neuen eigenen
  Sprüchen. Die Schwellen liegen bei 25, 100 und 250 m und werden nach Rückgang unter 80 % erneut scharfgeschaltet.
  Die Sprüche bleiben reine Anzeige.
- 01.12.2026: H16a nach Limit fortgesetzt (Agent). Neue Wünsche des Nutzers festgehalten
  ([NAECHSTE_WUENSCHE_0112.md](auftraege/NAECHSTE_WUENSCHE_0112.md)): Lagunen-Atoll + Nebelinsel mit Chillout-Elektro-Musik,
  automatische Fotos für die Aktivität, Modus „Strecke ablaufen“ (Vorschlag, Bestätigung offen). Rückfall-Erinnerung 4:42 Uhr.
- 01.12.2026: H16a fertig (Agent, von Claude geprüft): Klaus-Archipel mit Fähre. Fähr-Kreuzung auf beiden Inseln (Vorgabe: auf
  der Insel bleiben), Steg, 20-m-Übergang (Speedboot, Überblendung), Ankunft am anderen Anleger; Engine tauscht den Kurs in der
  Mitte der Überfahrt, nächste Insel wird 300 m vorher vorgeladen, alte freigegeben (Speicher gemessen gleichbleibend).
  Auswahl „Klaus-Archipel“ (API `course3d.archipelago`, rückwärtskompatibel), Routen Inselhüpfer u. a.; Gelände-Modus auf
  Steg/Überfahrt 0 %; Geist folgt; Abzeichen „Erste Überfahrt“, „Alle Inseln betreten“; Inselkarte mit Archipel-Übersicht.
  1068 Tests grün. Offen: FIT-GPS springt bei der Überfahrt ~17 km in 20 m (Entscheidung des Nutzers nötig); Boot in der
  Überfahrt klein im Bild; `check_course_location.py --ferry` ohne optionale Pakete ungetestet.
- 01.12.2026: H16a gepusht (zusammengeführt mit Codex' Kalender-Pfad: Streckenauswahl jetzt in `course-choice-ui.js`, Archipel-
  Auswahl dorthin übertragen; 1080 Tests grün). Lagunen-Atoll gestartet (Agent; Brücke zu Klaus Island, Chillout-Musik,
  GPS nahe Klaus Island). Danach Nebelinsel. Offen beim Nutzer: GPS-Sprung der Fähre (~17 km), Modus „Strecke ablaufen“.
- 01.12.2026: Entscheidungen des Nutzers: „Strecke ablaufen“ wie vorgeschlagen; Stop = Pause, kein automatisches Trainingsende,
  Ende nur mit Bestätigung nach Pause (grundsätzlich). GPS bei Überfahrten: 20 m geradeaus ins Meer, dann FIT-Pause, auf der
  neuen Insel wieder Start (geht an den Atoll-Agenten). Siehe [Wünsche](auftraege/NAECHSTE_WUENSCHE_0112.md).
- 01.12.2026: Lagunen-Atoll fertig (Agent, von Claude geprüft): Ring 7 km, fast flach, 4 Routen (Ringrunde, Stegpfad über die
  Lagune mit 2,35 km Holzsteg, Sandbankschleife, Große Lagunenrunde), Pfahlhütten, Delfine, Bar am Perlmuttkai, Gummiente,
  Abzeichen „Über die Lagune“/„Über die Brücke“; Brücke von Klaus Island (km 4,1, Westküste; Vorgabe: auf der Insel bleiben),
  Archipel-Routen Atoll-Hüpfer; GPS 1,7 km neben Klaus Island (geprüft). Chillout-Musik (Pads, warmer Bass, 88–104 BPM).
  GPS bei Überfahrten (Fähre und Brücke): 20 m geradeaus ins Meer, FIT-Timer stop, auf der neuen Insel start (Test mit
  fitdecode). 1090 Tests grün. Offen: Delfine nur aus der Ferne im Bild, Mini-Karten zeigen die Lagune als Land, Überblendung
  nicht live durchlaufen. Nächstes: Nebelinsel, dann „Strecke ablaufen“. Codex: automatische Fotos (Prompt beim Nutzer).
- 01.12.2026: Foto-Profiloptionen geprüft: Altprofile erhalten die Vorgaben (Aufnahme an, 12 Fotos, Garmin an),
  die Höchstzahl ist von 3 bis 30 einstellbar und der Garmin-Schalter unabhängig. 35 gezielte Tests waren vor dem Pull grün.
- 01.12.2026: Aktivitätsfotos: Backend speichert laufgebundene Aufnahmen und erstellt eine separate Fotokarte
  aus der gelaufenen Spur; 9 gezielte Foto-/Kartentests grün.
- 01.12.2026: Garmin-Bildauswahl ergänzt: unabhängiger Foto-Schalter und App-Deckel von zehn Bildern inklusive
  vorhandener Anhänge; 76 gezielte Garmin-/Profiltests grün. Echtes Garmin-Konto weiterhin offen.
- 01.12.2026: 3D-Aufnahmen und Historiengalerie ergänzt; 6 Node-Auslöserfälle und 1 Transporttest sowie finale
  Playwright-Simulatorprüfung grün. Vollständige pytest-Suite: 1153 bestanden, 1 optionaler Geografietest
  übersprungen, 1 bestehende Starlette-Warnung (254,03 s).
- 01.12.2026: Nebelinsel fertig (Agent, von Claude geprüft): Nacht, Nebel, Mondlicht, Glühwürmchen (bis 280, „niedrig“ keine),
  Wegleuchten alle 64 m (Weg gut lesbar), Mooskapelle, Leuchtfeuer Irrlichthöhe, Geisterschiff in der Geisterbucht, Bar am
  Laternenkai, Gummiente. Küste 9 km, 4 Routen (Nebelküste 9,0 · Glühwürmchenwald 9,6 · Leuchtfeuer-Schleife 9,2 · Große
  Nebelrunde 9,8 km, max. 2,7 %), Abzeichen „Durch den Nebel“. Anbindung per Nebelboot (Stil `lantern`) von Klaus Islands
  Südküste/Wrackstrand, 2,3 km Luftlinie (GPS geprüft), Archipel-Routen Nebel-Hüpfer. Chillout-Stimmung „Nebel“ (E-Moll,
  tiefe Pads, Hall, 80–90 BPM). 1103 Tests grün (vor dem Zusammenführen mit Codex' Fotos). Offen: Hörprobe, echte FPS.
- 01.12.2026: Nebelinsel + Codex' Aktivitätsfotos zusammengeführt (1130 Tests grün). Modus „Strecke ablaufen“ beauftragt
  ([Auftrag](auftraege/STRECKE_ABLAUFEN.md)): Start/Stop an der Konsole, Tempo von der Konsole (App kappt nur über der Grenze),
  Steigung aus dem Gelände, Stop = Pause, Ende nur mit Bestätigung.
- 01.12.2026: Modus „Strecke ablaufen“ fertig (Agent, von Claude geprüft): Training „Strecke ablaufen: <Route>“ ohne Workout
  (`POST /api/training/load_course`, Kurs mit Steigung aus dem Gelände). Start/Weiter nur an der Konsole (App sendet nie START),
  Stop an der Konsole bzw. STOP-/Pause-Knopf = Pause, Ende nur `POST /api/training/finish` mit Bestätigung; kein automatisches
  Ende. Tempo nur von der Konsole; App kappt per 0x02 nur über der wirksamen Grenze (inkl. Phase-0-Sperre, bei ERG an).
  Steigung über den Gelände-Pfad; nach 3 Ablehnungen keine Steigungsbefehle mehr (Training läuft weiter). Verbindungsverlust-
  Logik unverändert. Gefundene automatische Enden in anderen Modi nur gemeldet (Band läuft nach START nicht an, 3 abgelehnte
  Befehle, unbestätigter STOP, Workout-Ende, STOP-Knopf = Abbruch, Sicherheitsabbrüche) – kein Ende bei Stillstand gefunden.
  1151 Tests grün. Am Gerät offen: Steigungsbefehle bei an der Konsole gestartetem Band.
- 01.12.2026: Nutzer: MyRun nimmt Steigungsbefehle an. Nachtrag „Strecke ablaufen“ beauftragt: Tempo auch per App (±0,5 km/h,
  Schnellwahl 10/12/15 km/h mit Pace), Pace neben aktuellem und Durchschnittstempo überall.
- 01.12.2026: Entscheidungen des Nutzers: Tempo-Grenze gilt auch bei „ERG aus“; STOP-Knopf = Pause auch in normalen Workouts
  (Ende nur mit Bestätigung). [Auftrag](auftraege/STOP_PAUSE_UND_ERG_GRENZE.md) – startet nach dem Tempo-Nachtrag.
- 01.12.2026: „Strecke ablaufen“: Tempo per App (±0,5 km/h, Schnellwahl 10/12/15 km/h mit Pace, `POST /api/training/set_speed`,
  nur running/Band läuft/ERG an, SafetyGuard, Phase-0-Kappung getestet); Pace zusätzlich in Historie, Laufband-Seite,
  Beobachten-Hinweis, CLI. 1158 Tests grün. Offen (nächster Auftrag): Tempo-Leiste in 3D überdeckt Kreuzungsauswahl,
  Intervall-Karte zeigt „noch 999967 m“ (offenes Workout).
- 01.12.2026: STOP / Pause umgesetzt (Agent, von Claude geprüft und ergänzt): Knopf heißt „STOP / Pause“, sendet wie bisher
  sofort STOP, das Training geht in Pause statt Abbruch (alle Modi); Ende nur über „Training beenden“ mit Rückfrage
  (`/api/training/finish`, `can_finish`). Sicherheitsabbrüche bleiben (Fault, Sicherheitsschlüssel, unbestätigter STOP,
  3 abgelehnte Befehle, Band läuft nach START nicht an, STOP während `starting`). Claude: bei dauerhaft verlorener Verbindung
  ist „Training beenden“ ebenfalls möglich (sonst Sackgasse; gemerkter STOP geht bei Rückkehr weiter raus). Tempo-Kappung
  über der Grenze jetzt auch bei „ERG aus“ (nur 0x02, nur bei laufendem Band); „nur beobachten“ unverändert. 3D: Tempo-Tafel
  einklappbar am rechten Rand, „offen“ statt Platzhalter-Restdistanz. 1167 Tests grün.
- 01.12.2026: Plan für die Restpunkte angelegt ([RESTPUNKTE_PLAN.md](auftraege/RESTPUNKTE_PLAN.md)): Claude C1–C4 (Weg folgt
  Band, Überfahrt-Kamera, Insel-Feinschliff, Schatzkarte beim Löschen), Codex X1–X4 (Sprüche neue Inseln, Abzeichen im
  Übersichtsbild, Skizze offener Strecken, Geist in der Ferne); Gerätetest-Checkliste für den Nutzer.
- 01.12.2026: Entscheidungen: Standardfigur = ursprüngliche Klötzchenfigur `classic` (umgesetzt, andere wählbar, bestehende
  Profile behalten ihre Figur); Nebelinsel per eigener Route mit Start nahe dem Nebelboot-Anleger (C3); Grafik Stufe 1 (G1)
  vor C1 gestartet. Rückfall-Erinnerung 9:41 Uhr (Nutzungslimit).
- 01.12.2026: X1 ergänzt je acht Papagei-Sprüche für zehn Orte und Überfahrten auf Vulkaninsel, Lagunen-Atoll und Nebelinsel
  (80 Sprüche insgesamt).
  Zusammenhängende Kanten zählen als eine Passage; Überfahrten bleiben beim Inselwechsel anhand ihrer ID erkennbar.
  22 H13-Tests bestanden; [Papagei beim Nebelboot im Simulator](img/3d_x1_inselspruch.png).
- 01.12.2026: X2 ergänzt Insel und Route sowie neu erhaltene Abzeichen in der Historien-Übersicht und im Übersichtsbild;
  vorhandene Bilder lassen sich in der Historie neu erzeugen. Playwright prüfte die Historien-API und fünf Abzeichen mit Symbolen
  sowie Klaus Island/Küstenrunde an einem synthetischen 10-km-Lauf, ohne JavaScript- oder CSP-Fehler:
  [Historie](img/x2_historie_abzeichen.png) · [Übersichtsbild](img/x2_uebersicht_abzeichen.png). 42 gezielte Tests bestanden
  (`test_images.py`, `test_h14.py`).
- 01.12.2026: X3 zeigt offene Kursumrisse in Historie und Übersichtsbild ohne Schlusslinie; geschlossene Inselumrisse
  bleiben auch im Archipel geschlossen, die gelaufene Spur offen. Die Fotokarte berücksichtigt denselben `closed`-Wert
  mit Rückfall für ältere Daten. 18 gezielte Tests bestanden (`test_x3_sketch.py`, `test_history.py`, `test_photo_map.py`,
  `test_images.py`). Playwright prüfte zwei gespeicherte Testläufe mit Kursgenerator und Archipel-Tracker samt Fähre,
  ohne JavaScript- oder CSP-Fehler: [Offene Strecke](img/x3_offene_strecke.png) · [Archipel](img/x3_archipel.png).
- 01.12.2026: X4 verbessert die Sichtbarkeit des Geists: Ab 14 m Kameraabstand wächst die Figur stufenlos bis Faktor 2,5;
  das Schild bleibt über ihr und im Nahbereich bleibt die Darstellung unverändert. Zwei statische X4-Tests bestanden.
  Playwright/SwiftShader zeigte im Klaus-Island-Lauf bei 2,8 km/h und aktiver Phase-0-Sperre Figur, Schild und HUD bei rund 30 m:
  [Geist in der Ferne](img/3d_x4_geist_ferne.png). Stadion-Gegenprobe bei 43 m: Schild sichtbar, Figur vor der Tribüne in
  der Kurve kontrastärmer. Keine JavaScript- oder CSP-Fehler. 41 H12-/X4-Tests bestanden (einschließlich der zwei statischen),
  zusätzlich der dynamische Node-Test (1 bestanden, in der Vollsuite enthalten). Vollsuite: 1216 bestanden, 1 optionaler
  Geografietest ohne `global_land_mask` übersprungen, 1 bestehende Starlette-Warnung, 315,23 s.
- 01.12.2026: G1 Grafik Stufe 1 fertig (Agent, von Claude geprüft): ACES-Tone-Mapping und Belichtung je Thema, Bloom für
  Leuchtendes (Lava, Glühwürmchen, Laternen, Leuchtfeuer, Sonne, Affenaugen), FXAA und Feinschliff nur „hoch“, bewegtes Wasser
  (Spiegelwasser auf Vulkan- und Nebelinsel), PMREM-Umgebungslicht; three.js-Addons lokal vendort (MIT). „niedrig“ ohne
  Nachbearbeitung (−11 % FPS), „mittel“ 71 % (SwiftShader, relativ). Vergleich: [GRAFIK_G1.md](GRAFIK_G1.md). 1172 Tests grün.
  C1 geht an Codex (Prompt beim Nutzer), Claude macht mit C2 weiter.
- 01.12.2026: C1 in Arbeit: Höhenanschlüsse am Stadion und an festen Stegen sowie lokale Objektanker für „Weg folgt Band“.
  Baseline der Vollsuite: 1220 bestanden, 1 optionaler Test übersprungen und 1 vorbestehender Fehler im X4-Node-Fixture durch
  den G1-Postfx-Import. Das Fixture wurde anschließend extern auf `main` korrigiert (`1a174d6`). 12 gezielte C1-/X4-/G1-Tests
  bestanden; Simulatorprüfung und erneute Vollsuite laufen noch.
- 01.12.2026: C1 (Codex, Branch `codex-c1`, von Claude geprüft und nach main übernommen): „Weg folgt Band“ ohne Höhensprünge
  an Stadion, Stegen, Anlegern und Brückenköpfen (weiche Rampen, Stadion eben), Kulisse (Wegweiser, Palmen, Truhen) folgt der
  live angehobenen Weghöhe in Figurnähe (`3d/live_network.js`, `3d/ground_anchors.js`). 1191 Tests grün. Bekannte Schwäche →
  neue Aufgabe **C6** (Nutzer): Gelände bei „Weg folgt Band“ mit anheben (Graben an der Stadionzufahrt, Stadion wirkt schwebend).
- 01.12.2026: C2 fertig (Agent, von Claude geprüft): Sonderkamera bei Fähre (Dreiviertelblick, Gischt, Kielwasser), Brücke
  (Brückenhöhe, Blick geradeaus) und Nebelboot (nah, Laterne); kein Kamera-Rückstand durch den Zeitraffer; Boot liegt auf dem
  Wasser statt auf Steghöhe; Ego vom Bug; kein Wegweiser mehr im Wasser. Echte Simulatorläufe über alle drei Überfahrten,
  alte Insel jeweils freigegeben. C3 fertig: Nebelboot-Routen ab Wrackstrand (Überfahrt nach ~516 m), Delfine nah am Steg,
  Lava durch G1 ausreichend, Lagune in Mini-Karten als Wasser. Phase-0-Sperre entfernt (eigener Commit). Hardware: Pi 4 Model B
  statt Pi 5 (Hinweise in INSTALLATION.md). C4-Entscheidungen im Plan. 1200 Tests grün. Nächstes: C4, dann C6 (Codex).
- 01.12.2026: C4 Schatzkarte: Abzeichen dauerhaft in `treasure/<nutzer>/badges.json` (Migration aus `treasure.json`, nie
  entfernen); Löschen eines Laufs rechnet die Wege-Karte sofort neu (im Thread); beim App-Start additive Neuberechnung für
  alle Nutzer im Hintergrund (wartet bei laufendem Training); Knopf „Neu berechnen“ entfernt, API/CLI `badges rebuild`
  additiv. Siehe [3D.md](3D.md) Abschnitt C4. Nächster Schritt laut Restpunkte-Plan: C6 (Codex), C5 nur auf Wunsch.
- 01.12.2026: „Strecke ablaufen“ – Start per App (Gerätetest: nach dem FTMS-Init ignoriert die Konsole die Starttaste,
  Zustand QSWaitForStartRC). START/Weiter über denselben Pfad wie Workouts (0x07, SafetyGuard), danach kein Tempo-Befehl
  und kein Wiederherstellen des letzten Tempos; Konsolenstart bleibt als Fallback. Simulator ignoriert Konsolenstart nach
  Init (Schalter `console_start_after_init`). Neue Profileinstellung `auto_3d_on_start` (Standard aus): einmal je Training
  zur 3D-Ansicht, nur von Live-/Trainingsseite. 1228 Tests grün. Offen am Gerät: Start/Weiter im Fernsteuer-Modus.
- 01.12.2026: Garmin-Bilder: Aktivitäts-ID fehlt oft in der Upload-Antwort (Garmin verarbeitet asynchron, HTTP 202).
  Jetzt Nachschlagen über `get_activities` (5 × 4 s, Startzeit ±120 s und Dauer/Distanz plausibel, bei Mehrdeutigkeit
  keine ID). „Bilder erneut anhängen“ in der Historie schlägt ebenfalls nach. Am echten Konto noch ungeprüft.
- 01.12.2026: BLE-Adresse merken: nach dem ersten Fund per Namen in `<data_dir>/treadmill.json` (600). Reihenfolge
  config.toml-Adresse → gemerkte Adresse (max. 8 s) → Namenssuche (Rest des Timeouts). Laufband-Seite zeigt sie mit
  „Vergessen“, API `GET/DELETE /api/treadmill/known`, CLI `treadmill info|forget`. Simulator merkt nichts. 1286 Tests grün.
  Danach: C6 (Gelände bei „Weg folgt Band“) fortsetzen.
- 01.12.2026: C6 „Weg folgt Band“: Gelände folgt dem angehobenen Weg (`3d/live_terrain.js`: Korridor 4 m auf
  Wegbetthöhe, Smoothstep-Übergang 20–120 m je nach Hub; Stadionfläche mit adaptiver Flanke; Wasser bleibt, Land knapp
  über dem Meer gedämpft; Neuaufbau nur betroffener Kacheln). Kulisse unverändert. FPS im Rahmen der Messschwankung.
  1289 Tests grün. Restpunkte-Plan: C1–C4, C6 erledigt; C5 (weitere Inseln) nur auf Wunsch.
- 01.12.2026: Web-Update: Laufband-Seite „Software-Update“ (prüfen, aktualisieren mit Rückfrage, gesperrt im Training).
  Webdienst schreibt nur `<data_dir>/update-request`; `myrun-update.path` startet `myrun-update.service` (root) mit
  `install/web-update.sh`: Fast-Forward von origin, Neuinstallation, Neustart, Gesundheitsprüfung 60 s, sonst Zurückrollen.
  Einmalig auf dem Pi `sudo install/install.sh` erneut ausführen. Offen: Test auf echtem systemd/Pi, SELinux auf Fedora.
- 01.12.2026: Alarme (Entscheidung des Nutzers): laut (Ton, Blinken, rot) nur bei aktivem Training in der App. Ohne
  Training nur ruhige Hinweise – auch bei laufendem Band (Training an der Konsole ohne App), gezogenem Schlüssel,
  Hardwarefehler, Dienststart ohne Verbindung, Status-Aussetzern. Nur Darstellung; Befehle/STOP/Wiederverbindung
  unverändert. 1343 Tests grün.
- 01.12.2026: App-Symbol „Insel-Band“ (Entscheidung des Nutzers: überall): Favicon, Apple-Touch-Icon, Web-App-Manifest
  (installierbar), Kopfzeile, README; `docs/img/app-icon-512.png` für Strava. Siehe WEB_UI.md.
- 01.12.2026: Strava-Nachbearbeitung (API v3, kein eigener Upload, keine Fotos): App-Zugangsdaten im Profil → „Strava“
  (`<data_dir>/secrets/.strava_app/app.json`, 600), OAuth je Nutzer (Tokens 600, state einmalig/10 min), nach
  Garmin-Upload Strava-Aktivität suchen (10 × 60 s) und Name/Beschreibung/VirtualRun setzen; Knopf in der Historie.
  Anleitung docs/STRAVA.md. Am echten Konto noch ungeprüft.
- 03.12.2026: Mitläufer (Bots) in der 3D-Ansicht, reine Anzeige: Profilfeld `bots` (off/few/medium/many),
  `PUT /api/users/{id}/bots` (auch im Training), Karte auf der Live-Seite und Menü in der 3D-Leiste. Folger laufen
  deine Route (gleiche Abbiegungen), Streuner frei über die Insel; Tempo = Läufertempo · (Faktor ± langsame
  Schwankung ≤ 10 %), deterministisch über `load_id`. Inseltypische Fantasienamen (Piraten auf Klaus Island usw.).
  Leistungsschutz: < 24 FPS über 8 s → nur für die Ansicht auf „Wenige“, mit Hinweis. Doku 3D.md „Mitläufer (Bots)“.
  Am Tablet/Pi-Bildschirm noch ungeprüft. Plan: Ideen für später (Abschnitt 8, Indoor Cycling mit ERG als Standard).
- 03.12.2026: Aufträge für eigene Branches angelegt (docs/auftraege/BRANCHES_0312.md): Codex `codex/zweiseitige-wege`
  (Wege in beide Richtungen, Wenden, danach Routenrest/Höhenprofil), Gemini `gemini/3d-leiste` (Bedienleiste, Statusanzeigen,
  ERG-Knopf, Minikarte), Gemini `gemini/workout-rest` (Schritte, Gesamt-Restdauer). Merge erst nach Prüfung durch Claude.
- 03.12.2026: Branches von Claude geprüft (noch nicht gemergt):
  - `codex/zweiseitige-wege` @39434f7, Teil 1 (zweiseitiges Netz, Wenden): 1385 Tests grün (31 übersprungen), Node grün.
    Teil 2 (Routenrest, Höhenprofil) wartet auf Freigabe durch den Nutzer. Beim Mergen: Knopf „Umkehren“ ohne nahe
    Kreuzung in die ausblendende 3D-Leiste verlegen.
  - `gemini/3d-leiste` @12f4778 (aus Bundle übernommen): 1365 grün, Node grün, Playwright Desktop/Tablet/Smartphone OK.
  - `gemini/workout-rest` @b413197: Server-Feld nur lesend, 1371 grün (31 übersprungen), Node 39/39, Playwright OK.
  - Probe-Merges: nur triviale Konflikte (live.js; hud.js-Importe, hud.css, WEB_UI.md zwischen den Gemini-Branches;
    docs/ENGINE.md mit Codex).
- 03.12.2026: **Alle drei Branches in `main` gemergt** (`codex/zweiseitige-wege` Teil 1, `gemini/3d-leiste`,
  `gemini/workout-rest`). Konflikte aufgelöst (live.js ERG/Umkehren, hud.js-Importe, hud.css, ENGINE.md, WEB_UI.md).
  Nacharbeit: „Umkehren“ sitzt jetzt in der ausblendenden 3D-Werkzeugleiste (`startTurn` in `pages/scene3d.js`); die
  Kreuzungsauswahl zeigt ihn nur bei naher Kreuzung und im Smartphone-Querformat gar nicht (sonst Überlappung mit dem
  Geist-Feld). Tests: pytest 1446 grün (2 übersprungen), Node 65/65, Playwright `leiste3d_check`, `workout_rest_check`,
  `bots_check` OK. Teil 2 (Routenrest, Höhenprofil) geht an Gemini: [auftraege/GEMINI_ROUTENREST.md](auftraege/GEMINI_ROUTENREST.md).
- 03.12.2026: **`gemini/routenrest` in `main` gemergt** (Teil 2: Routenrest „Route: x von y km · noch z km“ /
  „abseits der Route“ / „Route geschafft“ und Höhenprofil entlang der tatsächlichen Kantenfolge mit Vorschau). Gemini
  stoppte am 5-h-Limit mit sauberem Übergabestand; Claude ergänzte Playwright-Prüfung `tests/routenrest_check.mjs`,
  Screenshots und Smartphone-Feinschliff. pytest 1473 grün, Node 73/73. Details: [auftraege/GEMINI_ROUTENREST.md](auftraege/GEMINI_ROUTENREST.md).
  Am Gerät noch ungeprüft (Tablet/Pi-Bildschirm): Routenrest, Höhenprofil, Leiste, Umkehren.
- 03.12.2026: Gerätetest-Checkliste für den Nutzer: [GERAETETEST.md](GERAETETEST.md) (Sicherheit zuerst, dann Training,
  3D am Tablet, Pi/Update, Konten). Rückmeldungen dort abhaken bzw. an Claude geben.
- 03.12.2026: **Radfahren und neuer Startablauf beauftragt** ([PLAN_CYCLING.md](PLAN_CYCLING.md)). Entscheidungen des Nutzers:
  Rolle (Zwift Ride/Hub, FTMS) mit ERG und Steigungsmodus, virtuelle Gänge in der App (keine Zwift-Schalthebel), fremde
  Sensoren nur lesend (Regeln in CLAUDE.md ergänzt), Startablauf Nutzer → Sportart → Training → Gerät → Start → 3D als neue
  Startseite statt „Training“. Codex: [CODEX_RAD.md](auftraege/CODEX_RAD.md) (`codex/rad`), Gemini:
  [GEMINI_STARTABLAUF.md](auftraege/GEMINI_STARTABLAUF.md) (`gemini/startablauf`); Rad-Oberfläche folgt danach.
  Fähren-GPS: bereits gelöst (FIT Timer stop/start, siehe 3D.md), der alte Vermerk „Entscheidung nötig“ ist erledigt.
- 03.12.2026: **Laufband verbindet nur noch beim Start** (Entscheidung des Nutzers, streng: auch nach Absturz kein
  automatisches Verbinden). `connect_on_start = false` Standard; `POST /api/training/start` verbindet und bereitet vor
  (503/409 ohne START bei Fehlern, STOP während des Verbindens verhindert den Start); Trennen `idle_disconnect_s` (30 s)
  nach Trainingsende, nur bei stehendem Band; ein STOP des Nutzers darf verbinden. Ohne Training neutrale Anzeige, kein
  Banner; im Training unverändert. Verhalten bei Verbindungsverlust im Training unverändert. Folge: Konsolenstart bei
  „Strecke ablaufen“ wird erst nach „Start“ in der App erkannt; STOP ohne Verbindung dauert bis zu ~20 s (am Gerät
  prüfen). Agent (Sonnet), von Claude geprüft; pytest 1493 grün, Node 75/75, Playwright leiste3d/workout_rest/
  routenrest/bots OK (workout_rest_check an den Routenrest-Titel angepasst). Doku: SICHERHEIT.md, INSTALLATION.md.
- 03.12.2026: **Verbinden im Schritt „Gerät“** (Entscheidung des Nutzers): `POST /api/training/connect` verbindet und
  bereitet das Band für das geladene Training vor (gemeinsame Logik mit dem Rückfall beim Start, 503/409 ohne Seiteneffekt),
  Snapshot `band_ready`. Ohne Start nach `prestart_disconnect_s` (300 s) trennen, nur bei stehendem Band (gilt auch für
  „Verbinden“ auf der Laufband-Seite). Oberfläche folgt im Startablauf (Gemini), Rolle ergänzt Codex an derselben Stelle.
  Agent (Sonnet), von Claude geprüft; pytest 1507 grün, Node 75/75.
- 03.12.2026: **Startablauf (Gemini) und Radfahren (Codex) geprüft und zusammengeführt** – zunächst nur auf dem
  Prüf-Branch `ccr-4376a6b9-9wvo4q`, nach OK des Nutzers in `main` übernommen (Fast-Forward). Startablauf: neue Startseite
  `#/start` (Nutzer → Sportart → Training → Gerät mit Verbinden → Start → 3D), Menü mit „Einstellungen“ (Nutzer, Geräte),
  Weiterleitungen der alten Links. Rad: FTMS-Rolle (nur 0x00/0x05/0x11/0x07/0x08 02), CP/CSC nur lesend, Simulator,
  `/api/trainer…`, Rad-Engine mit Physik, ERG/Steigungsmodus, 24 virtuelle Gänge, Grenzen und Rampen (10 W/s,
  0,5 %/s), Workouts in % FTP, ZWO bike, FIT/Strava `VirtualRide`, Historie/Geist/Abzeichen nach Sportart; Doku
  [RAD.md](RAD.md). Konflikt `sports.py` aufgelöst: Radfahren in der Oberfläche bis zur Rad-UI „kommt bald“
  (`BIKE_AVAILABLE = False`), per API/CLI/Simulator voll nutzbar. pytest auf dem Prüf-Branch grün, Node grün,
  Playwright startablauf/leiste3d/workout_rest/routenrest OK, Links OK. Offen: Rad-Oberfläche (S2, inkl. Rad-Zweig im
  Startablauf und Freischalten), Hardwaretest Rolle, alte Seite `pages/training.js` ist nicht mehr verlinkt (später entfernen).
- 03.12.2026: Auftrag **Rad-Oberfläche (S2)** für Gemini: [GEMINI_RAD_UI.md](auftraege/GEMINI_RAD_UI.md) (`gemini/rad-ui`):
  Rad-Zweig im Startablauf (Rollensuche/-merken, Verbinden im Schritt „Gerät“), Profil FTP/Gewicht/Leistungsgrenze,
  Einstellungen → Geräte → Rolle, Rad-HUD und -Leiste (Watt, Trittfrequenz, Modus, Gang, Ziel-Watt), Live, Radfigur,
  Sportart in Historie/Bibliothek/Kalender, Freischalten (`BIKE_AVAILABLE`), alte Seite „Training“ entfernen. Hinweis zum
  Prüfen am Gerät: Strava-Zuordnung nach dem Garmin-Upload berücksichtigt jetzt nur passende Aktivitätstypen
  (Run/VirtualRun bzw. Ride/VirtualRide).
- 03.12.2026: Gemini nach Commit 5 von 7 im Limit (Stand geprüft: pytest 1613 grün, Node 108, Playwright startablauf/
  leiste3d/workout_rest/routenrest OK). Rest aufgeteilt: Gemini Schritt 6/7 (Historie/Kalender/Schatzkarte nach Sportart,
  `pages/training.js` entfernen, Freischalten, Playwright, Doku) auf `gemini/rad-ui`; Codex die vier Server-Anzeigefelder
  auf `codex/rad-anzeige` ([CODEX_RAD_ANZEIGE.md](auftraege/CODEX_RAD_ANZEIGE.md)).
- 03.12.2026: **Simulator-Schalter (vorübergehend, Entwicklung)** in Einstellungen → Geräte (Wunsch des Nutzers, ohne
  Konfiguration, fliegt später raus): Umschalten nur im Leerlauf mit Rückfrage, Merker `<data_dir>/dev-sim` (600), Dienst
  beendet sich über uvicorn `should_exit` mit Exit-Code 75 → systemd (`Restart=on-failure`) startet neu; per `--sim`
  erzwungen → gesperrt. Simulator-Läufe `summary.json` `"simulated": true`, Abzeichen „simuliert“, **kein automatischer**
  Garmin-/Strava-Upload, manuell möglich. Software-Update jetzt auch im Simulator erlaubt. Agent (Sonnet), Befund
  „Exit 143 statt 75“ (uvicorn gibt SIGTERM nach dem Herunterfahren weiter, systemd hätte nicht neu gestartet) von Claude
  gefunden und vom Agenten behoben; echter Prozess-Neustart geprüft. Rückbau: `web/devsim.py`, `pages/devsim_panel.js`
  und mit „VORÜBERGEHEND (Entwicklung)“ markierte Stellen. Auf dem Pi ungeprüft (systemd-Neustart).
- 04.12.2026 (nachts): **Rad-Oberfläche geprüft und zusammengeführt** – nach OK des Nutzers in `main` (04.12.2026). `codex/rad-anzeige` (Anzeigefelder: geltende Leistungsgrenze, Watt-Ziele in
  Schritten/Profil, Ø/Max-Leistung und Ø-Trittfrequenz, Radwerte in der Nutzerliste; nur Anzeige, Lauf-FIT unverändert)
  und `gemini/rad-ui` (Rad-Zweig im Startablauf mit Rollensuche, Profil FTP/Gewicht/Leistungsgrenze, Einstellungen →
  Rolle, Rad-HUD und -Leiste, Live, Radfigur, Sportart in Historie/Kalender/Inselkarte, `pages/training.js` entfernt,
  Radfahren freigeschaltet). Konflikte nur Historie/WEB_API mit dem Simulator-Schalter. Claude-Korrektur: Gang per
  Tastatur nur noch `+`/`-`/Bild↑/Bild↓ (↑ hätte an Kreuzungen zugleich „geradeaus“ gewählt und hochgeschaltet).
  pytest 1645 grün, Node 110, Playwright rad_ui/startablauf/leiste3d/workout_rest/routenrest/devsim OK, Links OK.
  Offen: Freies Fahren startet im ERG mit 0 W Ziel (sinnvoller Startwert fehlt), Kopfzeile zeigt im Radtraining
  Tempo-/Steigungsgrenzen statt Leistungsgrenze, Smartphone quer im Radtraining eng (Leiste zweizeilig + Kreuzungswahl),
  Hardwaretest mit der echten Rolle.
- 04.12.2026: Folgeauftrag [GEMINI_RAD_FEINSCHLIFF.md](auftraege/GEMINI_RAD_FEINSCHLIFF.md) (`gemini/rad-feinschliff`):
  Startleistung beim freien Fahren (Standard 50 % FTP bzw. 100 W, begrenzt), Kopfzeile mit Leistungsgrenze im
  Radtraining, Smartphone quer im Radtraining entzerren.
- 04.12.2026: **Entscheidung des Nutzers: keine Leistungsgrenze für die Rolle** (weder im Profil noch global). Begrenzt
  wird nur noch auf den von der Rolle gemeldeten Leistungsbereich; Rampe 10 W/s und Steigungsgrenzen bleiben.
  CLAUDE.md (Regel „Smarttrainer“) und der Folgeauftrag („Zielleistung zu Beginn“, Kopfzeile „Rolle: bis … W“)
  angepasst. Code-Umsetzung auf Branch `claude/ohne-leistungsgrenze` (in Arbeit, Merge nach OK des Nutzers).
- 04.12.2026: **Entscheidung des Nutzers: Widerstand nach Trainingsart.** Freies Fahren startet im Steigungsmodus
  (Widerstand nach Strecke), Workouts in ERG (nach Workout). Wird mit auf `claude/ohne-leistungsgrenze` umgesetzt;
  Punkt 1 („Zielleistung zu Beginn“) im Folgeauftrag entfällt.
- 04.12.2026: `claude/ohne-leistungsgrenze` (71062ab) geprüft: Leistungsgrenze entfernt (Profil, Konfiguration, CLI,
  Oberfläche; alte Profile/Konfigurationen laden weiter), freies Fahren startet in `sim`, Workouts in `erg`, Wechsel
  nach ERG übernimmt gemessene Leistung (sonst 100 W). pytest 1649 grün, Node 110, alle Playwright-Prüfungen OK,
  Links OK. Wartet auf OK des Nutzers für `main`.
- 04.12.2026: `gemini/rad-feinschliff` geprüft (Kopfzeile „Rolle: bis … W“, Smartphone quer mit „Mehr“-Menü) und mit
  `claude/ohne-leistungsgrenze` auf `ccr-4376a6b9-9wvo4q` zusammengeführt (51eb6d3): pytest 1651, Node 112, alle
  Playwright-Prüfungen OK. Noch nicht auf `main`.
- 04.12.2026: **Entscheidungen des Nutzers:** FreeRide-Abschnitte in Workouts folgen der Strecke (automatisch Steigung,
  danach zurück in ERG). Virtuelle Schaltung im ERG-Modus = Intensität ±5 % pro Klick (relativ zum Ziel, −50 % bis
  +50 %) für das restliche Workout. Umsetzung auf `claude/erg-schaltung` (in Arbeit, Agent).
- 04.12.2026: `claude/erg-schaltung` (433262f, enthält ohne-leistungsgrenze + rad-feinschliff) geprüft: FreeRide-Abschnitte
  im Workout automatisch nach Strecke (sanfte Übergänge), Schalten im ERG = Intensität ±5 % (−50…+50 %) fürs restliche
  Workout, freies Fahren in ERG ±5 % Ziel. Snapshot `bike.effective_mode`, `free_section`, `erg_offset_pct`.
  pytest 1658, Node 114, alle Playwright-Prüfungen OK, Links OK. FreeRide-Abschnitt nur per pytest geprüft (nicht im
  Browser). Wartet auf OK des Nutzers für `main`.
- 04.12.2026: **Entscheidung des Nutzers: gleiche +/−-Bedienung für Laufen und Rad.** Laufen: Tempo-Versatz im Workout
  in Prozent (±5 % je Druck, −50…+50 %, auch Konsolenänderungen als %), freier Lauf ±5 % aufs aktuelle Tempo.
  Oberfläche: alle Knöpfe mit ±-Angaben (Gang, Intensität, ±W, Tempo ±0,5) durch ein großes, halbtransparentes
  + und − ersetzen (Tasten +/−/Bild↑/Bild↓ bei beiden Sportarten). Branch `claude/plus-minus` (auf `claude/erg-schaltung`):
  Schritt 1 Server (Agent, in Arbeit), Schritt 2 Oberfläche (danach).
  Korrektur des Nutzers: Änderungen an der Laufband-Konsole bleiben ein km/h-Versatz für die restlichen Schritte (keine
  Umrechnung in %); nur die App-/Tasten-Schritte wirken in Prozent. Soll = Plan × (1 + %) + km/h-Versatz.
- 04.12.2026: `claude/plus-minus` Schritt 1 (Server) geprüft: Laufen mit zwei Tempo-Versätzen (App/Tasten in %, Konsole in
  km/h), freier Lauf `delta_pct`, CLI +/− = 5 %; Korrektur fa8d253 (Prozent nur bei Kappung zurückrechnen). Schritt 2
  (Oberfläche: großes + / −, Beschriftung „5 %“ bzw. „Gang“, Tastenwiederholung ignoriert) beauftragt (Agent).
  Zwift-Schalttasten: Recherche auf `codex/rad-anzeige` (docs/ZWIFT_SCHALTTASTEN.md, 4cd6dc4) gesichtet; Empfehlung an
  den Nutzer: kein eigener Decoder (Regel), stattdessen externe Tastatur-Brücke (BikeControl bzw. ESP32 „RideToWoosh“)
  auf Bild↑/Bild↓. Antwort des Nutzers offen (Ride V1/V2, Dokument übernehmen?).
  Nutzer 04.12.2026: Zwift-Recherche ignorieren (nicht übernehmen, nicht umsetzen).
- 04.12.2026: `claude/plus-minus` Schritt 2 (Oberfläche) geprüft (38d6eda): ein großes halbtransparentes + / − für Laufen
  und Rad (Live und 3D; Beschriftung „5 %“ bzw. „Gang“), alte ±-Knöpfe entfernt, Tasten +/−/Bild↑/Bild↓ mit
  ignorierter Wiederholung. pytest 1669, Node 127, alle 7 Playwright-Prüfungen (neu `plusminus_check`) OK, Links OK.
  Offen: Laufen auf 740×360 mit Geist + Kreuzungswahl gleichzeitig ist eng (Überdeckung gab es dort schon vorher).
  Branch enthält ohne-leistungsgrenze, rad-feinschliff, erg-schaltung, plus-minus. Wartet auf OK für `main`.
- 04.12.2026: **Nach OK des Nutzers in `main` zusammengeführt:** `claude/plus-minus` (enthält `claude/ohne-leistungsgrenze`,
  `gemini/rad-feinschliff`, `claude/erg-schaltung`). Stand wie oben geprüft (pytest 1669, Node 127, 7 Playwright-Prüfungen).
  Nächste Schritte: Gerätetest am echten Band und an der Rolle (docs/GERAETETEST.md, Abschnitte B, D, E, F).
- 04.12.2026: **Fehler nach Update behoben** (`claude/cache-fix`, nach OK in `main`): Browser mischten nach dem Update alte
  und neue JS-Module („does not provide an export named powerProfileChart“), weil statische Dateien ohne Cache-Control
  heuristisch zwischengespeichert wurden. Jetzt `Cache-Control: no-cache` (ETag, meist 304). Bereits gespeicherte alte
  Dateien einmal über „Websitedaten löschen“ entfernen. pytest 1670 grün.
- 04.12.2026: **Simulator-Schalter gelockert** (Entscheidung des Nutzers): gesperrt nur bei Training mit echter Hardware,
  Simulator abschalten immer; Band beobachtet/Zustand unbekannt nur Hinweis. Branch `claude/sim-schalter-frei` (ea702aa),
  pytest 1671, Node 127, devsim_check OK. Nach OK des Nutzers in `main`.
- 04.12.2026: **Simulator: Rolle ohne Merken** (direkt auf `main` auf Wunsch des Nutzers): Im Simulator gilt eine eigene
  Merk-Datei `trainer-sim.json`; ohne gemerktes Gerät wird automatisch die simulierte Rolle verwendet (Startablauf
  Schritt 4 verbindet ohne Suchen). Die gemerkte echte Rolle (`trainer.json`) bleibt beim Umschalten unberührt.
  pytest 1672, Node 127, alle 7 Playwright-Prüfungen OK.
- 04.12.2026: Auftrag [CODEX_NAVIGATION.md](auftraege/CODEX_NAVIGATION.md) (`codex/navigation`): Startablauf merkt sich
  seinen Stand (Rückweg aus den Einstellungen, „Neu beginnen“), Menü: Training · Live/3D (nur mit Training) · Historie ·
  „⋮ Mehr“ (Bibliothek, Kalender, Inselkarte, Einstellungen); während des Trainings nur Live/3D + Mehr.
- 05.12.2026: **Prüfung `codex/navigation`** (27349f3) durch Claude: Sicherheit erfüllt (gemerkter Stand lädt/verbindet/
  startet nie selbst – Schritt 4 nach Rückkehr ohne Automatik, Verbinden nur per Knopf; Sicherheits-Häkchen nie gemerkt;
  „Mehr“-Menü endet oberhalb der STOP-Leiste; keine Server-Änderung). pytest 1674 grün (1 Garmin-Test nur im Gesamtlauf
  einmal rot, einzeln grün), Node 137, 7 von 8 Playwright-Prüfungen OK; `navigation_check` scheitert an einer Zeitfrage im
  Test (prüft die Markierung „Mehr“ vor dem Seitenwechsel) – mit Warten grün, Korrektur beim Merge. Links OK.
  Wartet auf OK des Nutzers für `main`.
- 05.12.2026: **`codex/navigation` in `main`** (OK des Nutzers). Beim Merge korrigiert: `navigation_check` wartet auf die
  Markierung „Mehr“ nach dem Seitenwechsel; Knopf in Schritt 4 nach Rückkehr heißt „Verbinden“ (statt „Erneut
  versuchen“, Fehlerfall unverändert), in BEDIENUNG.md beschrieben. pytest 1675, Node 137, alle 8 Playwright-Prüfungen OK.
  Hinweis für Workouts mit 3D-Insel: Steigung „aus dem Workout“ + Darstellung „Weg folgt Band“ lässt das Gelände zur
  Workout-Steigung passen.
- 05.12.2026: Auftrag [CODEX_EDITOR.md](auftraege/CODEX_EDITOR.md) (`codex/editor`): Wiederholung in Wiederholung,
  Duplizieren und feste Bausteine im Editor, absolute Pace als eigene Tempo-Art `pace_absolute` (Entscheidung des Nutzers:
  gespeichert als Pace, beim Laden km/h auf 0,1 gerundet, gleiche Grenzen), Rad-Texte statt „Lauf“ in der Oberfläche.
  Antwort an den Nutzer: Die Höhe in der FIT-Datei kommt immer aus der tatsächlichen Bandsteigung × Strecke
  (`fit/export.py`, `elevation.py`), nie aus dem Inselprofil – bei „feste Kulisse“ also die Workout-Steigung.
- 05.12.2026: **Prüfung `codex/editor`** (de54b7c) durch Claude: verschachtelte Wiederholungen (max. 3 Ebenen,
  max. 1000 aufgelöste Schritte, FIT-Import, ZWO-Export ausgerollt), Duplizieren, Bausteine Lauf/Rad, Tempo-Art
  `pace_absolute` (nur Laufen, gleiche Grenze `SPEED_RANGE`, beim Auflösen km/h auf 0,1 gerundet; danach wie bisher
  Nutzer-/globale Grenze), Rad-Texte über `sport-words.js`. Stichproben: 2:00 min/km und 76:40 min/km abgelehnt, Tiefe 4
  und 10 000 Schritte abgelehnt. pytest 1710, Node 148, alle 9 Playwright-Prüfungen OK (neu `editor_check`), Links OK.
  Wartet auf OK des Nutzers für `main`.
- 05.12.2026: **`codex/editor` in `main`** (OK des Nutzers), Merge ohne Konflikte; Stand vor dem Merge vollständig
  getestet (pytest 1710, Node 148, 9 Playwright-Prüfungen), nach dem Merge Node 148 und Workout-Tests grün.
- 05.12.2026: FEHLERSUCHE.md: WLAN abschalten, wenn der Pi am LAN hängt (`nmcli radio wifi off` bzw.
  `dtoverlay=disable-wifi`), gegen Bluetooth-Abbrüche (Nutzer meldet wiederholte BLE-Abbrüche).
- 05.12.2026: **Pi-Bluetooth defekt/gestört:** Am Pi kommt keine `@STATUS#`-Antwort vollständig an (abgeschnitten nach
  ca. 150–180 Zeichen, einzelne Zeichen fehlen); Dienststart bleibt in „Zustand unbekannt“, Laden gesperrt (richtig).
  Reboot, Band stromlos, WLAN aus (`nmcli radio wifi off`), kürzeres Verbindungsintervall (debugfs 6/12) helfen nicht;
  `dmesg` ohne Fehler. Gleiches Band am Fedora-Notebook: `status` geht. Empfehlung: USB-Bluetooth-Stick am Pi. Der
  Nutzer trainiert vorerst am Notebook.
- 05.12.2026: **Branch `claude/status-auto`** (dbbd6f0, Entscheidung des Nutzers): `status_stale` erst nach 15 s
  (`[treadmill] status_stale_s`), automatisches „Steuerung übernehmen“, wenn der Status binnen 15 s nach dem Alarm
  zurückkommt (`stale_auto_resume_s`, 0 = aus; gleiche Prüfungen wie der Knopf). Verbindungsverlust unverändert.
  Von Claude geprüft (Code, gezielte Tests 89 grün; Agent: pytest 1715, Node 148). Wartet auf OK für `main`.
- 05.12.2026: Auftrag [CODEX_TRAININGSWERTE.md](auftraege/CODEX_TRAININGSWERTE.md) (`codex/trainingswerte`): Routenrest
  auch für die Standardroute (Fehler: `stateToChoice` lässt `route_id` der Standardroute weg → „offen“), Höhenmeter live,
  Ø-Pace und Ø-HF gesamt sowie letzter km rollierend bzw. aktuelles Segment im Workout, Anzeige in 3D-HUD und Live.
- 05.12.2026: `codex/trainingswerte` bei 0bf3bf5 (Punkte 1–2: Routenrest Standardroute, `ascent_m` live) wegen Codex-Limit
  angehalten; unfertige lokale Änderungen von Codex werden nicht gepusht. Gemini setzt auf `gemini/trainingswerte` (ab
  0bf3bf5) mit Punkten 3–5 fort (Ø-Pace/-Tempo/-Leistung, Ø-HF, HUD/Live).
- 05.12.2026: Branch `claude/status-auto` (wartet auf OK des Nutzers für `main`): veralteter Status (Schwelle 15 s,
  automatisches Übernehmen bis 15 s), FIT-Timer bei „nur beobachten“ korrigiert (`listen_only` zählt als aktiv, keine
  Timer-Lücken), keine „Konsole“-Runden mehr, Auto-Lap im Nutzerprofil (Opt-in, Lauf 1 km / Rad 5 km, nur freies
  Training, FIT `lap_trigger` distance). Geprüft: pytest 1730 grün, Node 148, alle Playwright-Prüfungen grün.
- 05.12.2026: **Gemergt nach `main`:** `claude/status-auto` (veralteter Status 15 s + automatisches Übernehmen, FIT-Timer
  bei „nur beobachten“, keine „Konsole“-Runden, Auto-Lap im Profil) und `gemini/trainingswerte` (auf
  `codex/trainingswerte` aufbauend: Rest-km der Standardroute, Höhenmeter live, Ø-Pace/-Tempo/-Leistung und Ø-HF gesamt
  sowie letzter km bzw. Segment, Anzeige im 3D-HUD und Live). Beim Zusammenführen: Konflikt in `_account` gelöst;
  Höhenmeter (live, Summary, 3D-Höhe) zählen wie der FIT-Export auch in `listen_only` (`ACTIVE_SAMPLE_STATES`). Am
  Smartphone 740×360 ohne Vollbild tritt die Statistikzeile zurück, solange die Kreuzungswahl sichtbar ist.
  Geprüft: pytest 1749 grün, Node 156, alle Playwright-Prüfungen grün.
- 05.12.2026: Ausblick (Diskussion mit dem Nutzer): Plattform-Version in neuem, privatem Repo unter neuem Namen
  (erster Namensvorschlag nach Markenrecherche von Claude, ChatGPT und Gemini verworfen; Name noch offen), TypeScript-Kern, PWA zuerst, dann Server, Desktop (Electron, Entwickler-Ausgabe mit Garmin
  für den Nutzer), später Store-Apps. Plan wird im neuen Repo abgelegt, nicht hier (Repo ist öffentlich).

- 05.12.2026: Name für die Plattform-Version festgelegt (nach weiteren verworfenen Kandidaten) und privates Repo
  angelegt; Plan (Phasen A–G), Arbeitsregeln und Stand liegen dort. Name wird hier erst genannt, wenn Domains und
  Marke gesichert sind. Dieses Repo bleibt öffentlich (EUPL) und die Python-Version wird hier weiter gepflegt.
- 05.12.2026: Aufgeräumt: Recherche Zwift-Schalttasten (`codex/rad-anzeige`) übernommen ([ZWIFT_SCHALTTASTEN.md](ZWIFT_SCHALTTASTEN.md)),
  überholter Branch `wip-h5-h6` gelöscht, Liste „Offene Punkte“ aktualisiert (Sperre entfernt, Tempo-Schritt erledigt).
- 06.12.2026: **Gemergt nach `main`:** `claude/pause-trennen` (OK des Nutzers): lange Pause (Band steht) trennt nach
  `pause_disconnect_s` (600 s) ohne STOP und ohne Verbindungsverlust-Logik, „Fortsetzen“ verbindet und bereitet neu vor;
  nach `pause_auto_finish_s` (1800 s) automatisch beenden und speichern wie „Training beenden“; Laufband und Rolle.
  `install.sh` warnt bei `connect_on_start = true`. Prüfung durch Claude: 1777 pytest, 156 Node, 9 Playwright grün.
- 06.12.2026: **Gemergt nach `main`:** `claude/stop-ohne-absenken` (Entscheidung und OK des Nutzers): STOP sendet nur noch
  `08 01`, vorher kein Steigungsbefehl mehr; die Steigung bleibt (gilt für jeden STOP, auch Workout-Ende). Tests und Doku
  (BEDIENUNG, SICHERHEIT, CLI, ENGINE, PLAN) angepasst. Prüfung durch Claude: 1777 pytest, 156 Node, 9 Playwright grün.
- 06.12.2026: **Gemergt nach `main`:** `claude/fix-weggabel-gelaende` (OK des Nutzers): Abzweige ragen in der 3D-Ansicht
  nicht mehr als Kamm ins Gelände der eigenen Route (Hauptweg zählt im Korridor mit, Kantenenden und Wegband-Abtastung
  korrigiert, Kamera mindestens 1 m über Grund). Neue Prüfung `tests/weggabel_gelaende_check.mjs` (6312 Messpunkte).
  Prüfung durch Claude: 1779 pytest, 156 Node, 9 Playwright grün.
- 06.12.2026: **Gemergt nach `main`:** `claude/countdown` (Wunsch und OK des Nutzers): letzte 10 s eines Zeitsegments
  groß und blinkend in der Mitte, bei Distanzsegmenten die Restmeter ca. 10 s vor Ende (nach Ist-Tempo); Live- und
  3D-Ansicht, Laufen und Rad, reine Anzeige. An der Weggabel steht die Zahl auf Desktop/Tablet groß über dem
  Abzweig-Panel, auf kleinen Smartphones klein in dessen Kopfzeile. Höhenprofil beschriftet „x km · noch y km“
  (Restdistanz der Route statt „voraus“). Prüfung `tests/countdown_check.mjs`. Prüfung durch Claude: 1779 pytest,
  165 Node, 9 Playwright und countdown_check grün.
- 06.12.2026: **Gemergt nach `main`:** `claude/hoehenausgleich` (Wahl des Nutzers): Bei „Weg folgt Band“ zieht sich die
  dargestellte Zusatzhöhe zur Inselhöhe zurück (höchstens ~72 m statt bis über 1000 m); bei anhaltender Steigung sinkt die
  Überhöhung stetig von 3× auf 1× (8 % bleiben ~700–800 m sichtbar), kurze Hügel bleiben weitgehend überhöht. Korridor
  ohne Steilwände (Böschung breiter, Ufer-Dämpfung erst bei kleiner Anhebung). Reine Anzeige. Offen (vorbestehend):
  steiler Hang zwischen Serpentinen der Vulkaninsel, Höhensprung vor dem Stadion auf der großen Inselrunde.
  Prüfung durch Claude: 180 Node, 9 Playwright, 1780 pytest, 3D-Prüfungen (Weggabel, Folge, Korridor, Höhe, Browser) grün.
- 06.12.2026: Lokales Modell (Ollama, `qwen3-coder:30b`) Probeauftrag 1 (`lokal/probe-1`, nicht zum Mergen): 26/33
  Tests, Korrekturversuch ohne Wirkung. Fazit: nur Routineaufgaben mit sehr genauer Vorgabe. Probeauftrag 2 beim Nutzer.
- 07.12.2026: Lokale Modelle Probeauftrag 2 (`lokal/probe-2`, nicht zum Mergen; Routineaufgabe `lap_summary`, 24 Tests,
  Claude hat alle Lösungen selbst nachgetestet und mit 5 Zusatzfällen zur Spezifikation geprüft):
  - `qwen3.6:35b-a3b-q4_K_M`: 24/24 und alle Zusatzfälle richtig; langsam (404 s, langes Nachdenken, 23 GB, 39 % CPU).
  - `gpt-oss:20b`: 24/24, schnell (76 s, 12 GB, ganz auf der GPU), aber 2 Zusatzfälle falsch (Pace aus gerundeter statt
    exakter Distanz) – hält sich nur an das, was Tests prüfen.
  - `devstral-small-2`: 22/24, `qwen3-coder:30b`: 20/24; Korrekturversuch ohne Wirkung. Nicht für Aufgaben mit Rundung
    oder Grenzfällen.
  - Empfehlung Claude: Qwen 3.6 35B-A3B für unbeaufsichtigte Aufträge (Qualität vor Tempo), gpt-oss:20b für schnelle,
    einfache Aufgaben. Jede Regel der Spezifikation braucht einen eigenen Test. Claude prüft jedes Ergebnis selbst.
