# myrun_training

Trainingssteuerung für ein **Technogym MyRun** über einen Raspberry Pi (Bluetooth Low Energy, Python,
später Weboberfläche mit Workouts, Historie und FIT-Export).

**Status: in Entwicklung, Phase 1** (BLE-Kern, SafetyGuard, Konfiguration, Simulator, Kommandozeile).
Diese README ist vorläufig und wird in Phase 6 ausgebaut.

> **Sicherheitshinweis:** Der Not-Stopp-Schlüssel ist die eigentliche Sicherung. Ein Software-STOP ersetzt
> nie den physischen Stopp. Bis der BLE-Abbruchtest (Phase 0) ausgewertet ist, begrenzt die Software das
> Tempo auf höchstens 3 km/h.

## Dokumentation

- [Plan und Architektur](docs/PLAN.md)
- [Kommandozeile, Konfiguration, Simulator](docs/CLI.md)
- [Phase 0: BLE-Abbruchtest](docs/PHASE0_BLE_ABBRUCHTEST.md)

Die BLE-Grundlagen stammen aus [myrun_diagnostics](https://github.com/kmoellenhoff/myrun_diagnostics).

## Lizenz

[EUPL-1.2](LICENSE)
