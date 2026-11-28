#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Update von myrun_training: git pull im Checkout, Paket neu installieren, Dienst neu starten.
# Bricht ab, wenn gerade ein Training läuft.  Aufruf:  sudo install/update.sh [--dry-run] [--with-garmin] [--os debian|fedora]
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")
# shellcheck source=install/common.sh
. "$SCRIPT_DIR/common.sh"

WITH_GARMIN=0
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --with-garmin) WITH_GARMIN=1 ;;
        --os)
            [ $# -ge 2 ] || die "--os braucht debian oder fedora"
            OS_OVERRIDE="$2"
            shift
            ;;
        -h | --help)
            echo "Aufruf: sudo install/update.sh [--dry-run] [--with-garmin] [--os debian|fedora]"
            echo "  Das Extra garmin bleibt erhalten, wenn es bereits installiert ist."
            exit 0
            ;;
        *) die "unbekannte Option: $1" ;;
    esac
    shift
done

require_root "$@"
detect_os
[ -n "$OS_FAMILY" ] || { warn "Systemfamilie nicht erkannt (ID=${OS_ID:-unbekannt}); Update läuft trotzdem"; OS_FAMILY=debian; }
info "System: ${OS_PRETTY:-${OS_ID:-unbekannt}} (Familie ${OS_FAMILY})"
if [ ! -x "$APP_DIR/venv/bin/python" ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
        warn "keine Installation in ${APP_DIR} gefunden"
    else
        die "keine Installation in ${APP_DIR} gefunden – zuerst install.sh ausführen"
    fi
fi

# ------------------------------------------------------------------ Training aktiv?
port=$(configured_port)
url="http://127.0.0.1:${port}/api/training"
if body=$(curl -fsS --max-time 5 "$url" 2> /dev/null); then
    state=$(printf '%s' "$body" | sed -n 's/.*"state"[[:space:]]*:[[:space:]]*"\([a-z_]*\)".*/\1/p' | head -n 1)
    case "$state" in
        starting | running | pausing | paused | resuming | connection_lost | finishing)
            die "Es läuft ein Training (Zustand: ${state}). Update erst nach dem Training ausführen."
            ;;
        "") die "Zustand des Trainings nicht lesbar (${url}) – Update vorsichtshalber abgebrochen" ;;
        *) info "Kein Training aktiv (Zustand: ${state})." ;;
    esac
else
    info "Dienst nicht erreichbar (${url}) – es läuft vermutlich kein Training."
fi

# ------------------------------------------------------------------ Update
info "== Quellcode aktualisieren"
owner=$(stat -c %U "$REPO_DIR")
if [ "$(id -u)" -eq 0 ] && [ "$owner" != "root" ]; then
    run sudo -u "$owner" git -C "$REPO_DIR" pull --ff-only
else
    run git -C "$REPO_DIR" pull --ff-only
fi

pkg="$REPO_DIR"
if [ "$WITH_GARMIN" -eq 1 ] || "$APP_DIR/venv/bin/python" -c "import garminconnect" > /dev/null 2>&1; then
    pkg="${REPO_DIR}[garmin]"
fi
info "== Paket neu installieren"
UV=$(find_uv)
run "$UV" pip install --python "$APP_DIR/venv/bin/python" --reinstall-package "$APP" "$pkg"
run chmod -R go+rX "$APP_DIR"
restore_selinux_contexts

if [ ! -e "$UNIT_PATH" ] && [ "$DRY_RUN" -eq 0 ]; then
    info "Kein systemd-Dienst eingerichtet (install.sh --no-service?) – Neustart entfällt; ein laufendes Programm von Hand neu starten."
    info "Update abgeschlossen."
    exit 0
fi

if [ -f "$SCRIPT_DIR/myrun-training.service" ] && ! render_unit | cmp -s - "$UNIT_PATH"; then
    info "== systemd-Unit aktualisieren"
    install_unit
    run systemctl daemon-reload
fi

info "== Dienst neu starten"
run systemctl restart "$SERVICE"
if [ "$DRY_RUN" -eq 0 ]; then
    for _ in $(seq 1 30); do
        curl -fsS --max-time 2 "$url" > /dev/null 2>&1 && { info "Dienst antwortet wieder."; break; }
        sleep 1
    done
fi
info "Update abgeschlossen. Hinweis: Nach dem Neustart wird ein noch laufendes Band gestoppt (Alarm in der Oberfläche)."
