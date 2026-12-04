# Plan: Indoor Cycling und neuer Startablauf (03.12.2026)

Wunsch des Nutzers (03.12.2026): Radfahren auf der Rolle mit derselben App, zuerst auf den vorhandenen Inseln.
Gerät des Nutzers: Zwift Ride (Rahmen) mit Zwift-Rolle; soll aber mit anderen Rollen genauso gehen. ERG-Modus ist
Standard. Trittfrequenz kommt von der Rolle, Herzfrequenz wie bisher vom Gurt. Fremde Sensoren zunächst nur lesend.
Dazu ein neuer, geführter Startablauf für alle Sportarten.

**Entscheidungen des Nutzers (03.12.2026):** ERG und Steigungsmodus an der Rolle (Regel in [CLAUDE.md](../CLAUDE.md));
virtuelle Gänge in der App statt Zwift-Schalthebel; neuer Startablauf ersetzt die Seite „Training“ und wird Startseite;
Umsetzung durch Codex (Bluetooth, Engine) und Gemini (Startablauf, Rad-Oberfläche) auf eigenen Branches, Claude prüft
und mergt.

## 1. Was die Hardware kann (Recherche)

- Zwift Hub / Hub One (auch im Zwift Ride) sprechen **Bluetooth FTMS** (Fitness Machine Service) und ANT+ FE-C. Andere
  Apps (TrainerRoad, Rouvy, Wahoo SYSTM) steuern damit **ERG** und lesen Leistung, Trittfrequenz, Geschwindigkeit.
  FTMS ist der gemeinsame Standard fast aller aktuellen Rollen (Wahoo, Tacx, Elite, Saris …) → eine Umsetzung für alle.
- **Virtuelles Schalten** der Zwift-Ride-Hebel bzw. Zwift Click ist ein geschlossenes Zwift-Protokoll (nur per
  Reverse Engineering, z. B. Rouvy, SwiftControl). Ohne Schalten ist der **Steigungsmodus** (Widerstand folgt dem
  Gelände) mit dem Einzelritzel (Zwift Cog) an steilen Stellen kaum fahrbar. Darum: ERG als Standard; für den
  Steigungsmodus **eigene virtuelle Gänge in der App** (Tasten am Bildschirm/Tastatur), die den simulierten Widerstand
  skalieren. Die Ride-Hebel bleiben vorerst außen vor.

## 2. Neuer Startablauf (alle Sportarten)

1. **Nutzer** wählen (bei nur einem Nutzer automatisch).
2. **Sportart:** Laufen (Laufband) oder Radfahren (Rolle).
3. **Was:** Workout (Kalender „Heute geplant“ oder Bibliothek), freies Laufen/Fahren auf einer Insel („Strecke
   ablaufen/abfahren“, mit Routenwahl), Sonstiges.
4. **Gerät:** Laufband bzw. Rolle (gemerktes Gerät oder Suche), optional HF-Gurt. **Hier wird die Verbindung
   hergestellt** (Entscheidung des Nutzers 03.12.2026): Training laden, dann `POST /api/training/connect`; „Start“ erst,
   wenn das Gerät bereit ist. Ohne Start innerhalb `prestart_disconnect_s` (5 min) wird getrennt, nach Trainingsende nach
   ca. 30 s. Der Dienst verbindet nie von selbst (auch nicht nach Absturz); „Start“ verbindet als Rückfall bei Bedarf.
5. **Start** → direkt in die 3D-Ansicht.

Der Ablauf ersetzt die Seite „Training“ und ist die Startseite (`#/start`). Menü: Start, Live, Strecke 3D, Historie,
Kalender, Bibliothek, Inselkarte, Einstellungen (Nutzer, Geräte = bisherige Laufband-Seite samt Update). Alte Links
(`#/training`, `#/laufband`, `#/nutzer`) leiten weiter.

## 3. Radfahren: Umfang der ersten Ausbaustufe

- **Bluetooth:** FTMS Indoor Bike (Leistung, Trittfrequenz, Geschwindigkeit) als Rolle; Cycling Power (0x1818) und
  Cycling Speed & Cadence (0x1816) als fremde Sensoren **nur lesend**. Simulator für Rolle und Sensoren (Entwicklung,
  Tests, Screenshots). Bluetooth-Koordinator: Das jeweilige Trainingsgerät (Laufband oder Rolle) hat Vorrang.
- **Steuerung der Rolle (Regel in CLAUDE.md):** nur FTMS-Steuerpunkt 0x00 (Steuerung anfordern), 0x05 (Zielleistung
  = ERG), 0x11 (Simulationsparameter = Steigungsmodus), 0x07/0x08 (Start/Pause). Grenzen serverseitig: Zielleistung
  höchstens Nutzergrenze (Profil) bzw. globale Grenze (Konfiguration), Steigung im Steigungsmodus begrenzt (z. B. −10 bis
  +15 %), sanfte Rampen. ERG aus = Rolle frei (keine Befehle).
- **Tempo aus Leistung:** Physikmodell (Gewicht Fahrer + Rad, Luftwiderstand, Rollwiderstand, Steigung aus dem Gelände)
  → Geschwindigkeit auf der Insel. Profil: Gewicht, FTP (lokal gespeichert, wie alle Profildaten).
- **Workouts:** Rad-Workouts in Prozent der FTP; Import von ZWO-Dateien mit `sportType` `bike` (Zwift-Format);
  freies Fahren mit Wunschleistung (ERG) oder Steigungsmodus mit virtuellen Gängen. Editor für Rad-Workouts später.
- **Aufzeichnung:** FIT mit Sportart Radfahren (indoor/virtuell), Leistung, Trittfrequenz, HF, GPS der Insel;
  Garmin-Upload und Strava („VirtualRide“) wie beim Laufen; Historie, Geist, Abzeichen getrennt nach Sportart.
- **3D:** vorhandene Inseln; Figur auf dem Rad (Trittbewegung nach Trittfrequenz), Mitläufer als Radfahrer;
  Anzeigen Watt, Trittfrequenz, Ziel-Watt bzw. Gang statt Pace/Steigung.

## 4. Aufteilung und Aufwand (Schätzung)

| Teil | Wer | Branch | Aufwand |
|---|---|---|---|
| R1 Bluetooth Rolle + Sensoren (lesen, ERG/Steigung schreiben), Simulator, Koordinator | Codex | `codex/rad` | 1–1,5 Tage |
| R2 Engine Radmodus: Physik, ERG/Steigung, virtuelle Gänge, Grenzen, Workouts (FTP), ZWO bike, FIT/Garmin/Strava, Historie | Codex (nach R1, gleicher Branch) | `codex/rad` | 2–3 Tage |
| S1 Neuer Startablauf (zuerst nur Laufen, Rad sichtbar „bald“) | Gemini (parallel zu R1) | `gemini/startablauf` | 1–1,5 Tage |
| S2 Rad-Oberfläche: HUD, Live, Profil (FTP, Gewicht), Radfigur in 3D | Gemini (später, nach Merge von S1 und R2) | `gemini/rad-ui` | 1,5–2 Tage |

Aufträge: [CODEX_RAD.md](auftraege/CODEX_RAD.md), [GEMINI_STARTABLAUF.md](auftraege/GEMINI_STARTABLAUF.md) (beide
fertig und in `main`, 03.12.2026), [GEMINI_RAD_UI.md](auftraege/GEMINI_RAD_UI.md) (S2).
Claude legt die Schnittstellen fest (Abschnitt 5) (API und Snapshot-Felder für Sportart und Rad), prüft und mergt jeden Branch.
Das Laufband und seine Sicherheitslogik bleiben unverändert; alle bestehenden Tests bleiben grün.

## 5. Schnittstellen (verbindlich für alle Branches)

Neue Felder sind optional; ohne sie verhält sich alles wie heute (Laufen).

- **Sportart:** `sport` ∈ `"run"`, `"bike"`. `GET /api/sports` →
  `[{"id": "run", "name": "Laufen", "device": "treadmill", "available": true},
    {"id": "bike", "name": "Radfahren", "device": "trainer", "available": false}]`.
  Gemini legt den Endpunkt an (`src/myrun_training/sports.py`, Konstante `BIKE_AVAILABLE = False`); Codex schaltet
  `available` für Rad frei, sobald der Radmodus fertig ist.
- **Gerät verbinden:** `POST /api/training/connect` (`{"load_id"}` optional) verbindet und bereitet das Gerät des
  geladenen Trainings vor (Laufband auf `main`; Rolle ergänzt Codex an derselben Stelle). Snapshot `band_ready`
  (Laufband verbunden und vorbereitet), für die Rolle entsprechend `bike.trainer_connected`.
- **Laden:** Die vorhandenen Lade-Endpunkte (Workout, Strecke ablaufen) bekommen optional `"sport"` (Standard `"run"`).
  Snapshot: `"sport": "run" | "bike"`.
- **Rolle (Codex):** `GET /api/trainer` (Status, gemerktes Gerät, verbunden), `POST /api/trainer/scan` (Liste
  `{name, address, rssi, services}`), `PUT /api/trainer/known` (`{address, name}`), `DELETE /api/trainer/known`,
  `POST /api/trainer/connect`, `POST /api/trainer/disconnect`. Gemerkte Rolle in `<data_dir>/trainer.json` (600).
- **Radtraining (Codex):** `PUT /api/training/erg` wie heute (an/aus); `PUT /api/training/bike/mode`
  (`{"mode": "erg" | "sim"}`), `PUT /api/training/bike/target_power` (`{"watts": n}`, freies Fahren im ERG),
  `POST /api/training/bike/gear` (`{"delta": 1 | -1}`).
- **Snapshot im Radtraining (Codex):** `telemetry.power_w`, `telemetry.cadence_rpm`, `telemetry.speed_kmh`
  (aus dem Physikmodell, treibt Figur und Strecke), `bike = {"mode", "target_power_w", "gear", "gears", "grade_pct",
  "ftp_w", "trainer_connected"}`; Steigungsfelder für die Anzeige wie heute (`terrain_incline_pct`).
- **Entscheidung 04.12.2026:** keine Leistungsgrenze (weder Nutzer noch global), nur der von der Rolle gemeldete Gerätebereich; `max_power_w` im Profil und `[trainer] max_power_w` entfallen.
- **Profil (Codex):** `ftp_w`, `weight_kg`, Rad-Gewicht als Konfiguration (Standard 9 kg).
