# Zwift-Schalttasten für das Radtraining

Recherchiert am 4. Dezember 2026. QZ unterstützt die Schalttasten des ursprünglichen Zwift Ride. Für `myrun_training` kommt eine externe Eingabebrücke infrage. Die Kompatibilität mit dem konkreten Gerät und seiner Firmware bleibt am Rad zu prüfen. Über eine Umsetzung ist noch nicht entschieden.

## Projektgrenze und vorhandene Schnittstelle

Die Projektregeln schließen Reverse Engineering geschlossener Protokolle ausdrücklich auch für Zwift-Schalthebel aus. Ein eigener proprietärer Decoder würde eine Änderung dieser Vorgabe voraussetzen. [Projektregeln](../CLAUDE.md#sicherheit-verbindlich)

`POST /api/training/bike/gear` nimmt `{"delta": -1}` oder `{"delta": 1}` entgegen und begrenzt den virtuellen Gang auf 1 bis 24. Für eine spätere Tastenzuordnung sind „Training läuft“, Steigungsmodus, verbundene Rolle und eingeschaltete Steuerung vorgeschlagene Bedingungen. Der bestehende Endpunkt erzwingt sie nicht. Die Anwendung verarbeitet den Gangwechsel, und die Rad-Engine steuert die Rolle wie bisher über FTMS. [Rad-API](WEB_API.md#radtraining) · [Radtraining](RAD.md#radtraining)

## Öffentliche Quellen

- **QZ (qdomyos-zwift)** verbindet sich per Bluetooth mit dem Controller, schreibt zur Initialisierung an dessen BLE-Dienst und übersetzt Tastennachrichten in Plus- und Minus-Ereignisse. Die Tests spielen auch aufgezeichnete Ride-Tastennachrichten ab. [Bluetooth-Anbindung](https://github.com/cagnulein/qdomyos-zwift/blob/3d267e5bd9a43c77d4b56b5ab687f1e9323479e4/src/zwift_play/zwiftclickremote.cpp#L36-L45) · [Decoder](https://github.com/cagnulein/qdomyos-zwift/blob/3d267e5bd9a43c77d4b56b5ab687f1e9323479e4/src/zwift_play/abstractZapDevice.h#L186) · [Ride-Controller-Tests](https://github.com/cagnulein/qdomyos-zwift/blob/3d267e5bd9a43c77d4b56b5ab687f1e9323479e4/tst/Devices/TestZwiftRideController.cpp)
- **Makinolo** beschreibt das ursprüngliche Ride-Protokoll. Beide Lenkerhälften melden ihre Tasten über eine BLE-Verbindung zum linken Controller. Unverschlüsselte Protobuf-Nachrichten enthalten die gedrückten Tasten als Bitmaske. Firmware vom Januar 2025 änderte die Service-UUID. Für die damaligen Play-Controller beschreibt ein eigener Artikel einen verschlüsselten Handshake. [Zwift Ride Protocol](https://www.makinolo.com/blog/2024/07/26/zwift-ride-protocol/) · [Zwift Play](https://www.makinolo.com/blog/2023/10/08/connecting-to-zwift-play-controllers/)
- **BikeControl**, früher SwiftControl, kann Controller-Eingaben an Trainings-Apps weitergeben, etwa als Tastaturereignisse oder über das offene OpenBikeControl-Protokoll. Das App-Repository dokumentiert private Emulatorbestandteile im `prop`-Submodul. [BikeControl und `prop`](https://github.com/OpenBikeControl/bikecontrol#about-the-prop-submodule) · [Offene OpenBikeControl-Spezifikation](https://github.com/OpenBikeControl/openbikecontrol-protocol)
- **Firmware:** Im BikeControl-Betrieb braucht Ride V1 laut Projekt keine tägliche Freischaltung. Für Ride V2 ab Firmware 1.3 beschreibt BikeControl eine Freischaltung über die Zwift-App ungefähr alle 24 Stunden. Für Click V2 gelten eigene Einschränkungen. [BikeControl zur Firmware-Kompatibilität](https://bikecontrol.app/blog/zwift-click-v2-with-other-trainer-apps/#zwift-ride-v2)
- **ROUVY** dokumentiert die native Kopplung und Tastenbelegung für Zwift Ride, Play sowie Click V1 und V2. Das ist eine fertige Drittanbieter-Integration. [ROUVY-Doku](https://support.rouvy.com/hc/en-us/articles/47742964491665-Remote-controllers-and-control-mapping)
- **RideToWoosh** nutzt einen ESP32-S3 als externe Brücke. Er empfängt die Ride-Tasten und meldet sich am PC oder Tablet als Bluetooth-Tastatur (HID) mit frei belegbaren Tasten. [Projekt und Quellcode](https://github.com/TheInGoF/RideToWoosh)

## Beispiel für eine allgemeine Tastatureingabe

Das folgende eigenständige Browser-Beispiel zeigt nur die Zuordnung normaler Tastaturereignisse. Es startet keine Netzwerkanfrage und implementiert kein Geräteprotokoll. Die übergebene Funktion erhält `-1` oder `1`. Eine spätere Integration müsste einen aktuellen Snapshot liefern und den Aufruf der bestehenden API sowie Fehler und Zustandswechsel behandeln.

```js
function attachShiftKeys({ getSnapshot, requestGear }) {
  function onKeyDown(event) {
    const target = event.target;
    if (event.defaultPrevented || event.repeat || event.isComposing ||
        event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
        target?.isContentEditable || target?.closest?.('input, textarea, select')) {
      return;
    }

    const delta = { PageUp: 1, PageDown: -1 }[event.key];
    if (delta !== 1 && delta !== -1) return;

    const snapshot = getSnapshot();
    if (snapshot?.sport !== 'bike' || snapshot.state !== 'running' ||
        snapshot.bike?.mode !== 'sim' || !snapshot.bike?.trainer_connected ||
        !snapshot.erg_enabled) return;

    event.preventDefault();
    requestGear(delta);
  }
  window.addEventListener('keydown', onKeyDown);
  return () => window.removeEventListener('keydown', onKeyDown);
}

// Nur Demonstration. Kein HTTP-Aufruf und keine Geräteaktion.
const detach = attachShiftKeys({
  getSnapshot: () => ({
    sport: 'bike', state: 'running', erg_enabled: true,
    bike: { mode: 'sim', trainer_connected: true },
  }),
  requestGear: delta => console.log('Gangänderung', delta),
});
// detach() entfernt die Tastenzuordnung wieder.
```

Die Demo verwendet einen festen Snapshot und protokolliert die Ausgabe. Bei einer Integration würde `requestGear` den `delta`-Wert als JSON an die bestehende API senden. Die Zuordnung wäre nur in der aktiven Radansicht eingebunden und würde beim Verlassen über `detach()` entfernt.

## Möglicher späterer Umfang und Abnahme

Eine spätere Erprobung könnte mit einer normalen Tastatur im Simulator beginnen. Danach lässt sich derselbe Eingabeweg mit der externen HID-Brücke und der konkreten Ride-Firmware prüfen. OpenBikeControl wäre eine weitere Option, falls eine standardisierte Übergabe über das lokale Netz gebraucht wird.

Bei einer späteren Abnahme sollte ein einzelner Tastendruck höchstens eine Gangänderung auslösen. Automatische Tastenwiederholungen werden ignoriert. Nach Verbindungsverlust werden keine Ereignisse nachgeholt. Im Lauftraining, bei pausiertem Training, getrennter Rolle, ausgeschalteter Steuerung und außerhalb des Rad-Simulationsmodus bleibt die Eingabe ohne Wirkung. Auch die Ganggrenzen und die Trennung von Eingabe und FTMS-Steuerung sind zu prüfen.
