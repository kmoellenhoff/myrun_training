#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Installation von myrun_training auf einem Raspberry Pi (Raspberry Pi OS/Debian) oder einem Fedora-Notebook.
# Das System wird automatisch erkannt (/etc/os-release).
# Aufruf aus dem Repo-Checkout:
#   sudo install/install.sh [--dry-run] [--with-garmin] [--no-service] [--no-web-update] [--port N] [--python X.Y] [--os debian|fedora] [--yes]
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")
# shellcheck source=install/common.sh
. "$SCRIPT_DIR/common.sh"

WITH_GARMIN=0
NO_SERVICE=0
NO_WEB_UPDATE=0
PORT=""
PY_VERSION=""

usage() {
    cat <<USAGE
Aufruf: sudo install/install.sh [Optionen]

  --dry-run       nur anzeigen, was getan würde (ändert nichts, kein root nötig)
  --with-garmin   Extra "garmin" mitinstallieren (Fit File Faker, garminconnect; braucht einen C-Compiler)
  --no-service    keinen systemd-Dienst einrichten (z. B. Notebook zum Testen; Start von Hand)
  --no-web-update kein Update aus der Weboberfläche einrichten (sonst: root-Units myrun-update.path/.service)
  --port N        Port der Weboberfläche für eine NEUE Konfiguration (Standard ${DEFAULT_PORT})
  --python X.Y    Python-Version (mindestens 3.${PY_MIN_MINOR}); Standard: 3.13 (Debian/Pi OS), 3.14 (Fedora)
  --os FAMILIE    Systemerkennung übersteuern: debian oder fedora (für Tests und Trockenläufe)
  --yes           keine Rückfragen (auch bei nicht getesteter Version/Plattform)
  -h, --help      diese Hilfe
USAGE
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --with-garmin) WITH_GARMIN=1 ;;
        --no-service) NO_SERVICE=1 ;;
        --no-web-update) NO_WEB_UPDATE=1 ;;
        --port)
            [ $# -ge 2 ] || die "--port braucht eine Zahl"
            PORT="$2"
            shift
            ;;
        --python)
            [ $# -ge 2 ] || die "--python braucht eine Version (z. B. 3.13)"
            PY_VERSION="$2"
            shift
            ;;
        --os)
            [ $# -ge 2 ] || die "--os braucht debian oder fedora"
            OS_OVERRIDE="$2"
            shift
            ;;
        --yes | -y) ASSUME_YES=1 ;;
        -h | --help) usage; exit 0 ;;
        *) usage >&2; die "unbekannte Option: $1" ;;
    esac
    shift
done

[ -z "$PORT" ] || valid_port "$PORT" || die "ungültiger Port: $PORT (1 bis 65535)"
[ -z "$PY_VERSION" ] || valid_python_version "$PY_VERSION" || die "ungültige Python-Version: $PY_VERSION (Format X.Y, mindestens 3.${PY_MIN_MINOR})"
require_root "$@"
[ -f "$REPO_DIR/pyproject.toml" ] || die "pyproject.toml nicht gefunden – install.sh muss im Repo-Checkout liegen"
[ -f "$SCRIPT_DIR/myrun-training.service" ] || die "install/myrun-training.service fehlt"
for f in web-update.sh myrun-update.path myrun-update.service; do
    [ -f "$SCRIPT_DIR/$f" ] || die "install/$f fehlt"
done
[ -f "$SCRIPT_DIR/config.example.toml" ] || die "install/config.example.toml fehlt"

[ "$DRY_RUN" -eq 1 ] && info "TROCKENLAUF (--dry-run): es wird nichts geändert; Befehle erscheinen mit '+'."

# ------------------------------------------------------------------ 1. Prüfungen
info "== 1. Prüfungen"
detect_os
require_supported_os
if [ -z "$PY_VERSION" ]; then
    case "$OS_FAMILY" in
        fedora) PY_VERSION=3.14 ;;
        *) PY_VERSION=3.13 ;;
    esac
fi
info "Python-Version: ${PY_VERSION}"
if ! command -v systemctl > /dev/null 2>&1; then
    if [ "$DRY_RUN" -eq 1 ]; then
        warn "systemctl nicht gefunden"
    elif [ "$NO_SERVICE" -eq 0 ]; then
        die "systemd (systemctl) nicht gefunden (ohne Dienst: --no-service)"
    fi
fi
[ "$NO_SERVICE" -eq 1 ] && info "Option --no-service: Es wird kein systemd-Dienst eingerichtet."

# ------------------------------------------------------------------ 2. Pakete
UV=""
PY_BIN=""
if [ "$OS_FAMILY" = "fedora" ]; then
    info "== 2. Systempakete (dnf: bluez, python${PY_VERSION}, uv)"
    PY_BIN="/usr/bin/python${PY_VERSION}"
    pkgs=(bluez "python${PY_VERSION}" uv)
    [ "$WITH_GARMIN" -eq 0 ] || pkgs+=(gcc "python${PY_VERSION}-devel" redhat-rpm-config)
    if ! run dnf install -y "${pkgs[@]}"; then
        # Fallback: das Standard-Python des Systems, falls es neu genug ist.
        sys_py=$(/usr/bin/python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2> /dev/null || true)
        if [ -n "$sys_py" ] && valid_python_version "$sys_py"; then
            warn "python${PY_VERSION} nicht installierbar; verwende /usr/bin/python3 (${sys_py}) statt dessen"
            PY_VERSION="$sys_py"
            PY_BIN=/usr/bin/python3
            pkgs=(bluez uv)
            [ "$WITH_GARMIN" -eq 0 ] || pkgs+=(gcc python3-devel redhat-rpm-config)
            run dnf install -y "${pkgs[@]}"
        else
            die "python${PY_VERSION} nicht installierbar und /usr/bin/python3 (${sys_py:-nicht gefunden}) ist älter als 3.${PY_MIN_MINOR}"
        fi
    fi
else
    info "== 2. Systempakete (apt: bluez, curl, ca-certificates, python3-venv)"
    pkgs=(bluez curl ca-certificates python3-venv)
    [ "$WITH_GARMIN" -eq 0 ] || pkgs+=(gcc libc6-dev)
    run apt-get update
    run apt-get install -y "${pkgs[@]}"
fi

# ------------------------------------------------------------------ 3. Systemnutzer
info "== 3. Systemnutzer ${APP_USER}"
if getent passwd "$APP_USER" > /dev/null 2>&1; then
    skip "Nutzer ${APP_USER} existiert"
    if bluetooth_group_exists; then
        run usermod -aG bluetooth "$APP_USER"
    else
        skip "Gruppe bluetooth existiert nicht (z. B. Fedora; BlueZ erlaubt den Zugriff über D-Bus auch ohne Gruppe)"
    fi
else
    useradd_args=(--system --user-group --no-create-home --home-dir "$DATA_DIR" --shell /usr/sbin/nologin)
    if bluetooth_group_exists; then
        useradd_args+=(--groups bluetooth)
    else
        skip "Gruppe bluetooth existiert nicht (z. B. Fedora; BlueZ erlaubt den Zugriff über D-Bus auch ohne Gruppe)"
    fi
    run useradd "${useradd_args[@]}" "$APP_USER"
fi

# ------------------------------------------------------------------ 4. Python und venv
info "== 4. Python ${PY_VERSION} und virtuelle Umgebung in ${APP_DIR}"
run install -d -m 755 "$APP_DIR"
if [ "$OS_FAMILY" = "fedora" ]; then
    UV=/usr/bin/uv
    # Fedora: System-Python verwenden, keine Downloads (uv-Konfiguration /etc/uv/uv.toml: python-downloads manual)
    export UV_PYTHON_DOWNLOADS=never
    if [ -x "$APP_DIR/venv/bin/python" ]; then
        skip "venv existiert"
    else
        run "$UV" venv --python "$PY_BIN" "$APP_DIR/venv"
    fi
else
    if [ -x "$APP_DIR/bootstrap/bin/pip" ]; then
        skip "Bootstrap-venv existiert"
    else
        run python3 -m venv "$APP_DIR/bootstrap"
    fi
    run "$APP_DIR/bootstrap/bin/pip" install --quiet --upgrade pip uv
    UV="$APP_DIR/bootstrap/bin/uv"
    export UV_PYTHON_INSTALL_DIR="$APP_DIR/python"
    run "$UV" python install "$PY_VERSION"
    if [ -x "$APP_DIR/venv/bin/python" ]; then
        skip "venv existiert"
    else
        run "$UV" venv --python "$PY_VERSION" "$APP_DIR/venv"
    fi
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
    check_existing_config "$CONF_DIR/config.toml"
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

# ------------------------------------------------------------------ 7. Bluetooth
info "== 7. Bluetooth"
run systemctl enable --now bluetooth.service
if command -v rfkill > /dev/null 2>&1 || [ "$DRY_RUN" -eq 1 ]; then
    run rfkill unblock bluetooth
fi
run bluetoothctl power on || warn "bluetoothctl power on fehlgeschlagen (kein Adapter? später mit 'sudo bluetoothctl power on' wiederholen)"

# ------------------------------------------------------------------ Port ermitteln
if [ -n "$PORT" ]; then
    final_port="$PORT"
elif [ "$DRY_RUN" -eq 1 ] && [ ! -e "$CONF_DIR/config.toml" ]; then
    final_port="$DEFAULT_PORT"
else
    final_port=$(configured_port)
fi

# ------------------------------------------------------------------ 8. Firewall und SELinux
info "== 8. Firewall und SELinux"
open_firewall_port "$final_port"
restore_selinux_contexts

# ------------------------------------------------------------------ 9. Dienst
if [ "$NO_SERVICE" -eq 1 ]; then
    info "== 9. systemd-Dienst: übersprungen (--no-service)"
else
    info "== 9. systemd-Dienst"
    install_unit
    run systemctl daemon-reload
    if [ "$DRY_RUN" -eq 0 ] && systemctl is-active --quiet "$SERVICE"; then
        skip "Dienst läuft bereits; Paket ist aktualisiert, Neustart nur über install/update.sh (prüft ein laufendes Training)"
        run systemctl enable "$SERVICE"
    else
        run systemctl enable --now "$SERVICE"
    fi
    if [ "$NO_WEB_UPDATE" -eq 1 ]; then
        info "Update aus der Weboberfläche: übersprungen (--no-web-update)"
        run rm -f "$WEB_UPDATE_MARKER"
        if [ -e "$UNIT_DIR/$UPDATE_PATH_UNIT" ]; then
            run systemctl disable --now "$UPDATE_PATH_UNIT"
        fi
    else
        info "Update aus der Weboberfläche: root-Units ${UPDATE_PATH_UNIT} und ${UPDATE_SERVICE_UNIT} (reagieren nur auf ${DATA_DIR}/update-request)"
        install_update_unit "$UPDATE_SERVICE_UNIT"
        install_update_unit "$UPDATE_PATH_UNIT"
        run systemctl daemon-reload
        run systemctl enable --now "$UPDATE_PATH_UNIT"
        run install -m 644 /dev/null "$WEB_UPDATE_MARKER"
    fi
fi

# ------------------------------------------------------------------ Abschluss
host=$(hostname 2> /dev/null || echo raspberrypi)
manual_cmd="sudo -u ${APP_USER} ${APP_DIR}/venv/bin/myrun-training --config ${CONF_DIR}/config.toml"
if [ "$NO_SERVICE" -eq 1 ]; then
    service_info="  Dienst:         nicht eingerichtet (--no-service). Start von Hand:
                    ${manual_cmd} serve
                  Mit Simulator (ohne Laufband):
                    ${manual_cmd} --sim serve
                  Auf dem Notebook vorher Bereitschaft/Bildschirmsperre verhindern, z. B. mit
                    systemd-inhibit --what=sleep:idle:handle-lid-switch <Startbefehl>
                  (Einzelheiten: docs/FEDORA_NOTEBOOK.md)"
else
    service_info="  Dienst:         systemctl status ${SERVICE}   |   journalctl -u ${SERVICE} -f"
    if [ "$NO_WEB_UPDATE" -eq 0 ]; then
        service_info="${service_info}
  Web-Update:     Weboberfläche, Seite Laufband, Bereich Software-Update (Units ${UPDATE_PATH_UNIT}/${UPDATE_SERVICE_UNIT};
                  abschalten: sudo systemctl disable --now ${UPDATE_PATH_UNIT} && sudo rm ${WEB_UPDATE_MARKER})"
    fi
fi
suffix=""
[ "$DRY_RUN" -eq 1 ] && suffix=" (Trockenlauf, nichts geändert)"
cat <<MSG

Installation abgeschlossen${suffix}.

  Weboberfläche:  http://${host}.local:${final_port}   (oder http://<IP-Adresse>:${final_port})
${service_info}
  Konfiguration:  ${CONF_DIR}/config.toml   (Daten: ${DATA_DIR})

SICHERHEIT – bitte lesen:
  * Es gibt keine pauschale Tempo-Sperre mehr. Bis zum BLE-Abbruchtest eine vorsichtige Nutzergrenze im Profil setzen.
  * Der Not-Stopp-Schlüssel bleibt die eigentliche Sicherung; ein Software-STOP ersetzt ihn nie.
    Beim Training immer in Reichweite halten.
  * Es gibt keinen Zugriffsschutz: wer die Adresse erreicht, kann das Band bedienen.
    Nur im vertrauenswürdigen Heimnetz betreiben, nie ins Internet freigeben.
  * Startet der Dienst bzw. das Programm neu, wird ein noch laufendes Band gestoppt (Alarm in der Oberfläche).
MSG
