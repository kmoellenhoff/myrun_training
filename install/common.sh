#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Gemeinsame Hilfen für install.sh, update.sh und uninstall.sh (wird mit `source` geladen).
# Die aufrufenden Skripte verwenden die hier definierten Variablen.
# shellcheck disable=SC2034

APP=myrun_training
SERVICE=myrun-training.service
APP_USER=myrun
APP_DIR=/opt/myrun_training
CONF_DIR=/etc/myrun_training
DATA_DIR=/var/lib/myrun_training
UNIT_PATH=/etc/systemd/system/${SERVICE}
DEFAULT_PORT=8080

DRY_RUN=0
ASSUME_YES=0

info() { printf '%s\n' "$*"; }
warn() { printf 'WARNUNG: %s\n' "$*" >&2; }
die() { printf 'FEHLER: %s\n' "$*" >&2; exit 1; }

# Führt einen Befehl aus; bei --dry-run wird er nur angezeigt.
run() {
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '+ %s\n' "$*"
    else
        "$@"
    fi
}

# Hinweis auf übersprungene Schritte (nur bei --dry-run sichtbar, sonst als Information).
skip() { printf '# übersprungen: %s\n' "$*"; }

require_root() {
    if [ "$(id -u)" -ne 0 ]; then
        if [ "$DRY_RUN" -eq 1 ]; then
            warn "nicht als root gestartet (bei --dry-run nur Hinweis; echte Ausführung: sudo $0 ...)"
        else
            die "Bitte mit sudo ausführen: sudo $0 $*"
        fi
    fi
}

# Bestätigung einholen (--yes überspringt die Rückfrage; bei --dry-run nie fragen).
confirm() {
    [ "$ASSUME_YES" -eq 1 ] && return 0
    [ "$DRY_RUN" -eq 1 ] && return 0
    local answer
    read -r -p "$1 [j/N] " answer
    case "$answer" in j | J | ja | Ja | y | Y | yes) return 0 ;; *) return 1 ;; esac
}

valid_port() {
    case "$1" in '' | *[!0-9]*) return 1 ;; esac
    [ "$1" -ge 1 ] && [ "$1" -le 65535 ]
}

# Port aus der installierten Konfiguration (Standard 8080).
configured_port() {
    local p=""
    if [ -r "$CONF_DIR/config.toml" ]; then
        p=$(sed -n 's/^[[:space:]]*port[[:space:]]*=[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$CONF_DIR/config.toml" | head -n 1)
    fi
    printf '%s' "${p:-$DEFAULT_PORT}"
}
