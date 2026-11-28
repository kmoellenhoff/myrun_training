#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Installation von myrun_training auf einem Raspberry Pi (Raspberry Pi OS Bookworm, 64 bit).
# Aufruf aus dem Repo-Checkout:  sudo install/install.sh [--dry-run] [--with-garmin] [--port N] [--yes]
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")
# shellcheck source=install/common.sh
. "$SCRIPT_DIR/common.sh"

WITH_GARMIN=0
PORT=""

usage() {
    cat <<USAGE
Aufruf: sudo install/install.sh [Optionen]

  --dry-run       nur anzeigen, was getan würde (ändert nichts, kein root nötig)
  --with-garmin   Extra "garmin" mitinstallieren (Fit File Faker, garminconnect)
  --port N        Port der Weboberfläche für eine NEUE Konfiguration (Standard ${DEFAULT_PORT})
  --yes           keine Rückfragen (auch bei abweichender Plattform)
  -h, --help      diese Hilfe
USAGE
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --with-garmin) WITH_GARMIN=1 ;;
        --port)
            [ $# -ge 2 ] || die "--port braucht eine Zahl"
            PORT="$2"
            shift
            ;;
        --yes | -y) ASSUME_YES=1 ;;
        -h | --help) usage; exit 0 ;;
        *) usage >&2; die "unbekannte Option: $1" ;;
    esac
    shift
done

[ -z "$PORT" ] || valid_port "$PORT" || die "ungültiger Port: $PORT (1 bis 65535)"
require_root "$@"
[ -f "$REPO_DIR/pyproject.toml" ] || die "pyproject.toml nicht gefunden – install.sh muss im Repo-Checkout liegen"
[ -f "$SCRIPT_DIR/myrun-training.service" ] || die "install/myrun-training.service fehlt"
[ -f "$SCRIPT_DIR/config.example.toml" ] || die "install/config.example.toml fehlt"

[ "$DRY_RUN" -eq 1 ] && info "TROCKENLAUF (--dry-run): es wird nichts geändert; Befehle erscheinen mit '+'."

# ------------------------------------------------------------------ 1. Prüfungen
info "== 1. Prüfungen"
codename=""
if [ -r /etc/os-release ]; then
    codename=$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")
fi
arch=$(uname -m)
platform_ok=1
[ "$codename" = "bookworm" ] || { warn "Betriebssystem ist nicht Raspberry Pi OS Bookworm (gefunden: ${codename:-unbekannt})"; platform_ok=0; }
[ "$arch" = "aarch64" ] || { warn "Architektur ist nicht aarch64/64 bit (gefunden: $arch)"; platform_ok=0; }
if [ "$platform_ok" -eq 0 ]; then
    confirm "Trotzdem fortfahren?" || die "abgebrochen"
fi
if ! command -v systemctl > /dev/null 2>&1; then
    if [ "$DRY_RUN" -eq 1 ]; then
        warn "systemctl nicht gefunden"
    else
        die "systemd (systemctl) nicht gefunden"
    fi
fi

# ------------------------------------------------------------------ 2. Pakete
info "== 2. Systempakete (bluez, curl, ca-certificates, python3-venv)"
run apt-get update
run apt-get install -y bluez curl ca-certificates python3-venv

# ------------------------------------------------------------------ 3. Systemnutzer
info "== 3. Systemnutzer ${APP_USER}"
if getent passwd "$APP_USER" > /dev/null 2>&1; then
    skip "Nutzer ${APP_USER} existiert"
    run usermod -aG bluetooth "$APP_USER"
else
    run useradd --system --user-group --no-create-home --home-dir "$DATA_DIR" \
        --shell /usr/sbin/nologin --groups bluetooth "$APP_USER"
fi

# ------------------------------------------------------------------ 4. uv, Python 3.12, venv
info "== 4. uv, Python 3.12 und virtuelle Umgebung in ${APP_DIR}"
run install -d -m 755 "$APP_DIR"
if [ -x "$APP_DIR/bootstrap/bin/pip" ]; then
    skip "Bootstrap-venv existiert"
else
    run python3 -m venv "$APP_DIR/bootstrap"
fi
run "$APP_DIR/bootstrap/bin/pip" install --quiet --upgrade pip uv
UV="$APP_DIR/bootstrap/bin/uv"
export UV_PYTHON_INSTALL_DIR="$APP_DIR/python"
run "$UV" python install 3.12
if [ -x "$APP_DIR/venv/bin/python" ]; then
    skip "venv existiert"
else
    run "$UV" venv --python 3.12 "$APP_DIR/venv"
fi

# ------------------------------------------------------------------ 5. Paket installieren
info "== 5. Paket installieren (aus ${REPO_DIR})"
if [ "$WITH_GARMIN" -eq 1 ]; then
    pkg="${REPO_DIR}[garmin]"
else
    pkg="$REPO_DIR"
fi
run "$UV" pip install --python "$APP_DIR/venv/bin/python" --reinstall-package "$APP" "$pkg"
run chmod -R go+rX "$APP_DIR"

# ------------------------------------------------------------------ 6. Konfiguration und Daten
info "== 6. Konfiguration ${CONF_DIR}/config.toml und Daten ${DATA_DIR}"
run install -d -m 755 "$CONF_DIR"
if [ -e "$CONF_DIR/config.toml" ]; then
    skip "Konfiguration existiert und bleibt unverändert"
    [ -z "$PORT" ] || warn "--port wirkt nur bei neuer Konfiguration; Port in ${CONF_DIR}/config.toml selbst ändern"
else
    run install -m 640 -o root -g "$APP_USER" "$SCRIPT_DIR/config.example.toml" "$CONF_DIR/config.toml"
    run sed -i "s|^data_dir = .*|data_dir = \"${DATA_DIR}\"|" "$CONF_DIR/config.toml"
    if [ -n "$PORT" ]; then
        run sed -i "s|^port = .*|port = ${PORT}|" "$CONF_DIR/config.toml"
    fi
fi
run install -d -m 750 -o "$APP_USER" -g "$APP_USER" "$DATA_DIR"
run install -d -m 700 -o "$APP_USER" -g "$APP_USER" "$DATA_DIR/secrets"

# ------------------------------------------------------------------ 7. systemd und Bluetooth
info "== 7. systemd-Dienst und Bluetooth"
run install -m 644 "$SCRIPT_DIR/myrun-training.service" "$UNIT_PATH"
run systemctl daemon-reload
run systemctl enable --now bluetooth.service
run bluetoothctl power on || warn "bluetoothctl power on fehlgeschlagen (kein Adapter? später mit 'sudo bluetoothctl power on' wiederholen)"
if [ "$DRY_RUN" -eq 0 ] && systemctl is-active --quiet "$SERVICE"; then
    skip "Dienst läuft bereits; Paket ist aktualisiert, Neustart nur über install/update.sh (prüft ein laufendes Training)"
    run systemctl enable "$SERVICE"
else
    run systemctl enable --now "$SERVICE"
fi

# ------------------------------------------------------------------ Abschluss
if [ -n "$PORT" ]; then
    final_port="$PORT"
elif [ "$DRY_RUN" -eq 1 ] && [ ! -e "$CONF_DIR/config.toml" ]; then
    final_port="$DEFAULT_PORT"
else
    final_port=$(configured_port)
fi
host=$(hostname 2> /dev/null || echo raspberrypi)
suffix=""
[ "$DRY_RUN" -eq 1 ] && suffix=" (Trockenlauf, nichts geändert)"
cat <<MSG

Installation abgeschlossen${suffix}.

  Weboberfläche:  http://${host}.local:${final_port}
  Dienst:         systemctl status ${SERVICE}   |   journalctl -u ${SERVICE} -f
  Konfiguration:  ${CONF_DIR}/config.toml   (Daten: ${DATA_DIR})

SICHERHEIT – bitte lesen:
  * Die Phase-0-Sperre ist aktiv: Tempo höchstens 3 km/h, bis der BLE-Abbruchtest ausgewertet ist.
  * Der Not-Stopp-Schlüssel bleibt die eigentliche Sicherung; ein Software-STOP ersetzt ihn nie.
    Beim Training immer in Reichweite halten.
  * Es gibt keinen Zugriffsschutz: wer die Adresse erreicht, kann das Band bedienen.
    Nur im vertrauenswürdigen Heimnetz betreiben, nie ins Internet freigeben.
  * Startet der Dienst neu, wird ein noch laufendes Band gestoppt (Alarm in der Oberfläche).
MSG
