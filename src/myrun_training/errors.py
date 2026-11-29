# SPDX-License-Identifier: EUPL-1.2
"""Ausnahmen von myrun_training."""


class MyRunError(Exception):
    """Basis aller Fehler dieses Pakets."""


class LimitViolation(MyRunError):
    """Wert unzulässig (NaN, negativ, unter Mindesttempo)."""


class InclineNotAllowed(MyRunError):
    """Steigungsänderung ist gerade nicht erlaubt (Band steht)."""


class NotConnected(MyRunError):
    """Keine Verbindung zum Laufband."""


class StartNotAllowed(MyRunError):
    """START ist im aktuellen Zustand nicht zulässig."""


class CommandRejected(MyRunError):
    """Das Laufband hat einen FTMS-Befehl abgelehnt oder nicht quittiert."""

    def __init__(self, message: str, opcode: int | None = None, result: int | None = None):
        super().__init__(message)
        self.opcode = opcode
        self.result = result


class CommandNotAllowed(MyRunError):
    """Befehl steht nicht auf der Whitelist oder ist im Zustand (z. B. Fehler) gesperrt."""


class ConfigError(MyRunError):
    """Ungültige Konfiguration."""


class CorruptReply(MyRunError):
    """Antwort des Textkanals mit falscher Prüfsumme (Übertragungsfehler); sie wurde verworfen."""
