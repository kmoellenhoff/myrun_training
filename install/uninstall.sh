#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Entfernt den Dienst und die Programmdateien. Konfiguration und Daten bleiben, außer mit --purge.
# Aufruf:  sudo install/uninstall.sh [--dry-run] [--purge] [--yes]
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=install/common.sh
. "$SCRIPT_DIR/common.sh"

PURGE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --purge) PURGE=1 ;;
        --yes | -y) ASSUME_YES=1 ;;
        -h | --help)
            echo "Aufruf: sudo install/uninstall.sh [--dry-run] [--purge] [--yes]"
            echo "  --purge  zusätzlich Konfiguration (${CONF_DIR}), Daten (${DATA_DIR}) und Systemnutzer löschen"
            exit 0
            ;;
        *) die "unbekannte Option: $1" ;;
    esac
    shift
done

require_root "$@"

if [ "$PURGE" -eq 1 ]; then
    warn "--purge löscht Konfiguration, Nutzerprofile, Workouts, Historie und Garmin-Token unwiderruflich."
    confirm "Wirklich alles löschen?" || die "abgebrochen"
fi

info "== Web-Update-Units entfernen"
run systemctl disable --now "$UPDATE_PATH_UNIT" || warn "${UPDATE_PATH_UNIT} war nicht aktiv"
run systemctl stop "$UPDATE_SERVICE_UNIT" || true
run rm -f "$UNIT_DIR/$UPDATE_PATH_UNIT" "$UNIT_DIR/$UPDATE_SERVICE_UNIT" "$WEB_UPDATE_MARKER"
run rm -f "$DATA_DIR/update-request" "$DATA_DIR/update-status.json" "$DATA_DIR/update-status.json.new"

info "== Dienst entfernen"
# Beim Stoppen (SIGTERM) sendet der Dienst STOP an das Band und speichert ein laufendes Training.
run systemctl disable --now "$SERVICE" || warn "Dienst war nicht aktiv"
run rm -f "$UNIT_PATH"
run systemctl daemon-reload

# Firewall-Ports schließen, die install.sh geöffnet hat (Marker); fremde Freigaben bleiben unberührt.
if [ -r "$FIREWALL_MARKER" ]; then
    info "== Firewall-Ports schließen, die install.sh geöffnet hat"
    if command -v firewall-cmd > /dev/null 2>&1 && firewall-cmd --state > /dev/null 2>&1; then
        while IFS= read -r portspec; do
            case "$portspec" in
                [0-9]*/tcp)
                    run firewall-cmd --permanent --remove-port="$portspec" || warn "Port ${portspec} nicht entfernt"
                    ;;
            esac
        done < "$FIREWALL_MARKER"
        run firewall-cmd --reload
        run rm -f "$FIREWALL_MARKER"
    else
        warn "firewalld läuft nicht; Ports aus ${FIREWALL_MARKER} bleiben eingetragen (ggf. von Hand entfernen)"
    fi
fi

info "== Programmdateien entfernen (${APP_DIR})"
run rm -rf "$APP_DIR"

if [ "$PURGE" -eq 1 ]; then
    info "== Konfiguration, Daten und Nutzer löschen"
    run rm -rf "$CONF_DIR" "$DATA_DIR"
    if getent passwd "$APP_USER" > /dev/null 2>&1; then
        run userdel "$APP_USER"
    fi
else
    info "Konfiguration (${CONF_DIR}) und Daten (${DATA_DIR}) bleiben erhalten; vollständig entfernen mit --purge."
fi
info "Deinstallation abgeschlossen."
