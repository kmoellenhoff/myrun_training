# Kommunikationskanäle zum MyRun laut qdomyos-zwift (QZ)

Stand: 28.11.2026. Quelle: Quellcode von [qdomyos-zwift](https://github.com/cagnulein/qdomyos-zwift)
(GPL-3.0), Stand master 0fc3d99, nur gelesen. Hier stehen ausschließlich Protokollbeobachtungen, kein
übernommener Code. „Belegt“ = im QZ-Code gelesen; es ist **kein Beleg, dass das MyRun so reagiert**.

## Ergebnis in Kürze

QZ kennt **zwei** Wege zum MyRun, sonst nichts (kein WLAN, ANT+, USB, keine Technogym-Cloud):

| Weg | QZ-Datei | Auswahl in QZ |
|---|---|---|
| BLE (GATT) – unser Weg | `src/devices/technogymmyruntreadmill/technogymmyruntreadmill.cpp` | Standard |
| Bluetooth Classic **RFCOMM / SPP** („Serial Port“) | `src/devices/technogymmyruntreadmillrfcomm/technogymmyruntreadmillrfcomm.cpp` | Einstellung „MyRun Experimental“ (Standard aus; nicht auf iOS) |

Gerätename muss mit `MYRUN ` beginnen (`src/devices/bluetooth.cpp`, ab Z. 2274). Warum es den RFCOMM-Weg
gibt (Modell-/Firmwarevariante?), ist nirgends dokumentiert.

## RFCOMM-/SPP-Weg (nur Beobachtung, bei uns nicht verwendet)

- Verbindung zum SDP-Dienst „Serial Port“ (Rückfall: Standard-UUID SerialPort).
- Befehle als ganze Strings (nicht Byte für Byte), Mischung aus `@…#` und einer uns unbekannten Form
  `!DEV,NNN[,Parameter]#`.
- Init-Folge: `@FWVER#`, `!DEV,027#`, `!DEV,060#`, `!DEV,101,1,21,4#@rtg_id#`, `!DEV,073#`, `!DEV,102#`,
  `!DEV,104#`, `!DEV,073#`, `!DEV,053,0.0,0#@SSIUNITS#@DISABLE_PACE#`, `!DEV,032,0#` – Bedeutung unbekannt,
  teils vermutlich schreibend.
- Tempo `!DEV,024,<km/h>,1.8#` (Bedeutung von 1.8 unbekannt), Steigung `!DEV,025,<%>#`. Kein START/STOP
  (Sendecode auskommentiert).
- Messwerte: von selbst gesendete Zeilen (> 60 Zeichen), Feld 2 = Tempo, Feld 3 = Steigung; Format nicht
  dokumentiert. Kein Watchdog, keine Wiederverbindung.

**Für uns gesperrt:** Diese Befehle sind nicht in myrun_diagnostics belegt (CLAUDE.md). Ohne ausdrückliche
Freigabe des Nutzers wird nichts davon gesendet.

## BLE-Weg in QZ – Abweichungen zu uns

- Gleich: FTMS-Init `00 93 F0 51 E8 1B 42 92 8E`, START 0x07, Tempo 0x02, Steigung 0x03, STOP 08 01,
  Setup `@DISABLE_PACE#`, `@SSIUNITS#`, `@RJSK_EN 1#`, `@LJSK_EN 1#` Byte für Byte.
- QZ sendet zusätzlich `@SETDATE …#` (Kommentar im QZ-Code: „maybe useless?“) – **bei uns verboten**
  (verfälscht Zeitstempel im Fehlerspeicher).
- QZ schreibt zusätzlich `30 43` auf 0x2A98 (Weight) – Zweck unbekannt, **bei uns nicht verwendet**.
- Messwerte nur aus 0x2ACD (Tempo, Steigung) und RSC 0x2A53 (Kadenz); kein Textkanal-Polling. Distanz
  integriert QZ selbst. Hinweis aus myrun_diagnostics: das Tempo in 0x2ACD ist auf der untersuchten
  Firmware der **Sollwert** – unser Ist-Tempo kommt aus `MeasSpeed` (`@STATUS#`).
- Dienst `6e40a8d5-…` wird in QZ nicht benutzt.
- **Kein Heartbeat/Watchdog**; bei Verbindungsabbruch nur Wiederverbinden nach 1 s, **kein STOP**.
  Was das Band bei Abbruch tut, klärt QZ nicht → Phase-0-Test bleibt nötig.

## Mögliche nächste Schritte (nur mit Freigabe)

1. Rein passiv prüfen, ob das MyRun überhaupt einen Classic-SPP-Dienst anbietet:
   `bluetoothctl info <ADRESSE>` (zeigt angebotene UUIDs, u. a. „Serial Port“ 0x1101) bzw.
   `sdptool browse <ADRESSE>` – sendet **keine** Befehle an die Steuerung.
2. Mitlesen auf SPP ohne zu senden (was schickt das Band von selbst?) – erst nach Freigabe.
3. Issues/PRs bei QZ (u. a. #1737, #2732, #3253, #5128) konnten nicht gelesen werden; ggf. dort Formate.
