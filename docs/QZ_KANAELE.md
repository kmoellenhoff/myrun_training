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

## BLE-Abbruch und Phase 0

Geprüft am [QZ-Commit `c67dcad`](https://github.com/cagnulein/qdomyos-zwift/commit/c67dcad75efe1be11fe040d8927c6a09ff7efe6d).

- Bei einem BLE-Abbruch meldet der MyRun-Treiber die Trennung und markiert die Initialisierung als offen.
  Ein Qt-Timer plant nach einer Sekunde einen Verbindungsversuch, sofern der Controller dann noch getrennt ist.
  Nach dem Verbinden sucht QZ die GATT-Dienste neu, abonniert Meldungen und wiederholt das Setup.
  [Verbindungsereignisse](https://github.com/cagnulein/qdomyos-zwift/blob/c67dcad75efe1be11fe040d8927c6a09ff7efe6d/src/devices/technogymmyruntreadmill/technogymmyruntreadmill.cpp#L663-L711), [Qt-Timer](https://github.com/cagnulein/qdomyos-zwift/blob/c67dcad75efe1be11fe040d8927c6a09ff7efe6d/src/devices/bluetoothdevice.cpp#L250-L259), [Abonnements und Initialisierung](https://github.com/cagnulein/qdomyos-zwift/blob/c67dcad75efe1be11fe040d8927c6a09ff7efe6d/src/devices/technogymmyruntreadmill/technogymmyruntreadmill.cpp#L477-L529), [Auslösung des Setups](https://github.com/cagnulein/qdomyos-zwift/blob/c67dcad75efe1be11fe040d8927c6a09ff7efe6d/src/devices/technogymmyruntreadmill/technogymmyruntreadmill.cpp#L604-L609)
- Das Setup sendet FTMS-Init mit Opcode `0x00`. Der Startbefehl `0x07` ist im Setup auskommentiert.
  Der Wiederverbindungspfad fordert keinen STOP an und stellt das zuletzt gesetzte Tempo und die Steigung
  nicht wieder her. Während der Trennung bleiben offene Anforderungen stehen. Der reguläre Update-Zyklus
  kann sie danach verarbeiten, einschließlich START und STOP.
  [FTMS-Setup und Befehlsverarbeitung](https://github.com/cagnulein/qdomyos-zwift/blob/c67dcad75efe1be11fe040d8927c6a09ff7efe6d/src/devices/technogymmyruntreadmill/technogymmyruntreadmill.cpp#L68-L217)
- Im QZ-MyRun-BLE-Treiber ist kein Heartbeat oder Watchdog erkennbar, der bei ausbleibenden Laufbanddaten
  einen STOP anfordert. Die Firmware-Reaktion, die Dauer bis zum Stillstand und die Steuerbarkeit nach
  dem Abbruch bleiben Fragen für den [Phase-0-Test](PHASE0_BLE_ABBRUCHTEST.md).

Die QZ-Wiki-Fassung vom 16. Januar 2022 beschreibt ein Anlaufen beim ersten Verbinden. Die Fassung vom
3. Februar 2022 beschreibt für Firmware `BA30.30-CA30.12` ein stehendes Band bis zum Druck auf die physische
Starttaste. Beide Berichte betreffen die Erstverbindung. Issue #3253 untersucht fehlende Messwerte und einen
fehlenden FTMS Control Point. Ein Abriss bei laufendem Band wurde dort nicht untersucht.
[Wiki vom 16. Januar](https://github.com/cagnulein/qdomyos-zwift/wiki/Technogym-MyRun-Howto-Auto-Inclination/cd34898885460fcdd28a23210cfdd9c63a8af786), [Wiki vom 3. Februar](https://github.com/cagnulein/qdomyos-zwift/wiki/Technogym-MyRun-Howto-Auto-Inclination/4f7c309348420f0ca2ae585cc7d0a5ed1169fe8c), [Issue #3253](https://github.com/cagnulein/qdomyos-zwift/issues/3253#issuecomment-2703142721)

## Mögliche nächste Schritte (nur mit Freigabe)

1. Rein passiv prüfen, ob das MyRun überhaupt einen Classic-SPP-Dienst anbietet:
   `bluetoothctl info <ADRESSE>` (zeigt angebotene UUIDs, u. a. „Serial Port“ 0x1101) bzw.
   `sdptool browse <ADRESSE>` – sendet **keine** Befehle an die Steuerung.
2. Mitlesen auf SPP ohne zu senden (was schickt das Band von selbst?) – erst nach Freigabe.
