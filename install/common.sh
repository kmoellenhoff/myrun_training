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
# Wird von install.sh (--os) bzw. für Tests gesetzt; OS_RELEASE_FILE erlaubt eine gefälschte os-release-Datei.
OS_OVERRIDE=""
OS_RELEASE_FILE="${OS_RELEASE_FILE:-/etc/os-release}"
# Mindestversion von Python (pyproject.toml verlangt >= 3.11, das Extra garmin >= 3.12).
PY_MIN_MINOR=12
# Marker: Firewall-Ports, die dieses Projekt geöffnet hat (uninstall.sh schließt nur diese wieder).
FIREWALL_MARKER="${FIREWALL_MARKER:-$DATA_DIR/firewall-ports}"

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

# ------------------------------------------------------------------ Systemerkennung

# Liest ${OS_RELEASE_FILE} und setzt OS_ID, OS_ID_LIKE, OS_VERSION_ID, OS_CODENAME, OS_PRETTY, OS_FAMILY
# (debian | fedora | leer = nicht unterstützt) und OS_ARCH. Mit OS_OVERRIDE (debian|fedora) wird die Familie
# vorgegeben. Gibt immer 0 zurück; die Prüfung übernimmt require_supported_os.
detect_os() {
    OS_ID=""; OS_ID_LIKE=""; OS_VERSION_ID=""; OS_CODENAME=""; OS_PRETTY=""; OS_FAMILY=""
    if [ -r "$OS_RELEASE_FILE" ]; then
        # In einer Unterschale einlesen, damit os-release keine Variablen des Skripts überschreibt.
        eval "$(
            # shellcheck disable=SC1090
            . "$OS_RELEASE_FILE" > /dev/null 2>&1
            printf 'OS_ID=%q OS_ID_LIKE=%q OS_VERSION_ID=%q OS_CODENAME=%q OS_PRETTY=%q' \
                "${ID:-}" "${ID_LIKE:-}" "${VERSION_ID:-}" "${VERSION_CODENAME:-}" "${PRETTY_NAME:-}"
        )"
    fi
    OS_ARCH=$(uname -m)
    case " $OS_ID $OS_ID_LIKE " in
        *" fedora "*) OS_FAMILY=fedora ;;
        *" debian "* | *" raspbian "* | *" ubuntu "*) OS_FAMILY=debian ;;
    esac
    if [ -n "$OS_OVERRIDE" ]; then
        case "$OS_OVERRIDE" in
            debian | fedora) OS_FAMILY="$OS_OVERRIDE" ;;
            *) die "ungültiger Wert für --os: $OS_OVERRIDE (erlaubt: debian, fedora)" ;;
        esac
    fi
    return 0
}

# Bricht ab, wenn das System weder Debian-artig noch Fedora ist (bei --dry-run nur Warnung, Plan für debian).
# Warnt bei nicht getesteten Versionen und fragt dann nach (außer --yes).
require_supported_os() {
    if [ -z "$OS_FAMILY" ]; then
        if [ "$DRY_RUN" -eq 1 ]; then
            warn "nicht unterstütztes System (ID=${OS_ID:-unbekannt}); der Trockenlauf zeigt den Plan für die Familie debian"
            OS_FAMILY=debian
            return 0
        fi
        die "nicht unterstütztes System (ID=${OS_ID:-unbekannt}). Unterstützt: Raspberry Pi OS/Debian/Ubuntu und Fedora. Mit --os debian|fedora erzwingen (auf eigene Gefahr)."
    fi
    info "Erkanntes System: ${OS_PRETTY:-${OS_ID:-unbekannt}} (Familie ${OS_FAMILY}, Version ${OS_VERSION_ID:-?}${OS_CODENAME:+, $OS_CODENAME}), Architektur ${OS_ARCH}"
    if [ -n "$OS_OVERRIDE" ]; then
        warn "Familie per --os ${OS_OVERRIDE} vorgegeben; Versionsprüfung übersprungen"
        return 0
    fi
    local ok=1
    case "$OS_FAMILY" in
        debian)
            case "$OS_CODENAME" in
                bookworm | trixie) ;;
                *) warn "Debian-artiges System ohne Test (Codename: ${OS_CODENAME:-unbekannt}); getestet: Bookworm, Trixie"; ok=0 ;;
            esac
            ;;
        fedora)
            case "$OS_VERSION_ID" in
                43 | 44 | 45) ;;
                *) warn "Fedora-Version ohne Test (${OS_VERSION_ID:-unbekannt}); getestet: 43 bis 45"; ok=0 ;;
            esac
            ;;
    esac
    case "$OS_ARCH" in
        aarch64 | x86_64) ;;
        *) warn "Architektur ohne Test (${OS_ARCH}); getestet: aarch64 (Pi), x86_64 (Notebook)"; ok=0 ;;
    esac
    if [ "$ok" -eq 0 ]; then
        confirm "Trotzdem fortfahren?" || die "abgebrochen"
    fi
}

# Python-Version "X.Y" prüfen (mindestens 3.${PY_MIN_MINOR}).
valid_python_version() {
    case "$1" in
        3.[0-9] | 3.[0-9][0-9]) ;;
        *) return 1 ;;
    esac
    [ "${1#3.}" -ge "$PY_MIN_MINOR" ]
}

# Gibt es die Gruppe bluetooth? Unter Debian legt das Paket bluez sie an (im Trockenlauf wird das angenommen);
# Fedora legt sie nicht an. MYRUN_BT_GROUP=0|1 erzwingt das Ergebnis (für Tests).
bluetooth_group_exists() {
    case "${MYRUN_BT_GROUP:-}" in 1) return 0 ;; 0) return 1 ;; esac
    getent group bluetooth > /dev/null 2>&1 && return 0
    [ "$DRY_RUN" -eq 1 ] && [ "$OS_FAMILY" = "debian" ] && return 0
    return 1
}

# Installiert die systemd-Unit; ohne Gruppe bluetooth wird SupplementaryGroups= entfernt (sonst startet der
# Dienst nicht). Die Datei im Repo bleibt die Vorlage.
install_unit() {
    run install -m 644 "$SCRIPT_DIR/myrun-training.service" "$UNIT_PATH"
    if ! bluetooth_group_exists; then
        run sed -i '/^SupplementaryGroups=bluetooth$/d' "$UNIT_PATH"
    fi
}

# Gibt die Unit so aus, wie install_unit sie schreiben würde (für den Vergleich in update.sh).
render_unit() {
    if bluetooth_group_exists; then
        cat "$SCRIPT_DIR/myrun-training.service"
    else
        sed '/^SupplementaryGroups=bluetooth$/d' "$SCRIPT_DIR/myrun-training.service"
    fi
}

# uv: Bootstrap-venv (Debian) oder Systempaket (Fedora).
find_uv() {
    if [ "${OS_FAMILY:-}" = "fedora" ] && [ ! -x "$APP_DIR/bootstrap/bin/uv" ]; then
        printf '%s' /usr/bin/uv
    elif [ -x "$APP_DIR/bootstrap/bin/uv" ]; then
        printf '%s' "$APP_DIR/bootstrap/bin/uv"
    elif command -v uv > /dev/null 2>&1; then
        command -v uv
    else
        printf '%s' "$APP_DIR/bootstrap/bin/uv"
    fi
}

# SELinux-Kontexte der Installationsverzeichnisse setzen, wenn SELinux aktiv ist (Fedora: Standard).
# Im Trockenlauf auf Fedora ohne selinuxenabled wird der Befehl zur Ansicht gezeigt.
# MYRUN_SELINUX=0|1 erzwingt das Ergebnis (nur für Tests/Trockenläufe, unabhängig vom Rechner).
restore_selinux_contexts() {
    case "${MYRUN_SELINUX:-}" in
        1) run restorecon -R "$APP_DIR" "$DATA_DIR" "$CONF_DIR"; return 0 ;;
        0) skip "SELinux nicht aktiv"; return 0 ;;
    esac
    if command -v selinuxenabled > /dev/null 2>&1; then
        if selinuxenabled; then
            run restorecon -R "$APP_DIR" "$DATA_DIR" "$CONF_DIR"
        else
            skip "SELinux nicht aktiv"
        fi
    elif [ "$DRY_RUN" -eq 1 ] && [ "$OS_FAMILY" = "fedora" ]; then
        info "# SELinux auf diesem Rechner nicht prüfbar; auf Fedora (falls aktiv) würde ausgeführt:"
        run restorecon -R "$APP_DIR" "$DATA_DIR" "$CONF_DIR"
    else
        skip "SELinux nicht vorhanden"
    fi
}

# Öffnet TCP-Port $1 in firewalld, wenn firewalld läuft und der Port noch nicht offen ist. Merkt sich den Port
# in ${FIREWALL_MARKER}, damit uninstall.sh nur selbst geöffnete Ports wieder schließt.
# MYRUN_FIREWALLD=absent|open|closed erzwingt den Zustand (nur für Tests/Trockenläufe, unabhängig vom Rechner).
open_firewall_port() {
    local p="$1"
    case "${MYRUN_FIREWALLD:-}" in
        absent) skip "firewalld nicht vorhanden"; return 0 ;;
        open) skip "Port ${p}/tcp ist in firewalld bereits offen"; return 0 ;;
    esac
    if [ "${MYRUN_FIREWALLD:-}" = "closed" ]; then
        :
    elif command -v firewall-cmd > /dev/null 2>&1; then
        if ! firewall-cmd --state > /dev/null 2>&1; then
            skip "firewalld läuft nicht"
            return 0
        fi
        if firewall-cmd --query-port="${p}/tcp" > /dev/null 2>&1; then
            skip "Port ${p}/tcp ist in firewalld bereits offen"
            return 0
        fi
    elif [ "$DRY_RUN" -eq 1 ] && [ "$OS_FAMILY" = "fedora" ]; then
        info "# firewalld auf diesem Rechner nicht prüfbar; auf Fedora, falls firewalld läuft und der Port nicht offen ist:"
    else
        skip "firewalld nicht vorhanden"
        return 0
    fi
    run firewall-cmd --permanent --add-port="${p}/tcp"
    run firewall-cmd --reload
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '# danach wird Port %s/tcp in %s vermerkt\n' "$p" "$FIREWALL_MARKER"
    else
        grep -qxF "${p}/tcp" "$FIREWALL_MARKER" 2> /dev/null || printf '%s/tcp\n' "$p" >> "$FIREWALL_MARKER"
    fi
}
