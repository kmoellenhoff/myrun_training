#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Update aus der Weboberfläche. Wird NUR von der root-Unit myrun-update.service aufgerufen (ausgelöst durch
# myrun-update.path, sobald der Webdienst die Anforderungsdatei <data_dir>/update-request anlegt).
#
# Die Anforderungsdatei enthält ausschließlich das Wort "check" oder "update"; alles andere wird ignoriert.
# Es gibt keine Parameter, keine URL und keinen Befehl aus dem Web: Repo, Remote (origin) und Branch (Upstream)
# stammen allein aus dem Checkout. Ergebnis und Log stehen in <data_dir>/update-status.json (für den Dienst lesbar).
#   check:  git fetch, Stand und neue Commits ermitteln (ändert nichts am Programm)
#   update: wie update.sh (nur ohne Training, nur Fast-Forward), danach Gesundheitsprüfung; bei Fehlschlag
#           automatisch zurück auf den alten Commit.
# Von Hand (zum Prüfen, als root):  echo check | sudo tee /var/lib/myrun_training/update-request
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$SCRIPT_DIR")
# shellcheck source=install/common.sh
. "$SCRIPT_DIR/common.sh"

# Alles in main: bash liest die Funktion vollständig ein, bevor sie läuft. Ersetzt `git merge` dieses Skript im
# Checkout, liest die laufende Instanz also nicht plötzlich Zeilen der neuen Fassung.
main() {
    # Überschreibungen für Tests; die root-Unit startet mit leerer Umgebung, sie bleiben dort wirkungslos.
    DATA_DIR="${MYRUN_WU_DATA_DIR:-$DATA_DIR}"
    APP_DIR="${MYRUN_WU_APP_DIR:-$APP_DIR}"
    CONF_DIR="${MYRUN_WU_CONF_DIR:-$CONF_DIR}"
    UNIT_DIR="${MYRUN_WU_UNIT_DIR:-$UNIT_DIR}"
    UNIT_PATH="${UNIT_DIR}/${SERVICE}"
    local lock="${MYRUN_WU_LOCK:-/run/myrun-update.lock}"
    local health_timeout="${MYRUN_WU_HEALTH_TIMEOUT:-60}"
    local req="$DATA_DIR/update-request"
    STATUS_FILE="$DATA_DIR/update-status.json"

    # ---- Sperre: nur ein Lauf gleichzeitig (auch gegen ein von Hand gestartetes update.sh)
    exec 9> "$lock"
    if ! flock -n 9; then
        rm -f "$req"
        info "Ein Update läuft bereits – Anforderung verworfen."
        return 0
    fi

    # ---- Anforderung lesen und sofort löschen (sonst löst der Path-Unit erneut aus)
    if [ -L "$req" ]; then
        rm -f "$req"
        warn "Anforderungsdatei war ein Symlink – ignoriert."
        return 0
    fi
    [ -f "$req" ] || { info "Keine Anforderung vorhanden."; return 0; }
    local word
    word=$(timeout 2 head -c 16 "$req" 2> /dev/null | head -n 1 | tr -d '[:space:]') || word=""
    rm -f "$req"
    case "$word" in
        check | update) ACTION="$word" ;;
        *) warn "Unbekannte Anforderung (Länge ${#word}) – ignoriert."; return 0 ;;
    esac

    WORK=$(mktemp -d)
    LOG="$WORK/log"
    : > "$LOG"
    trap 'on_exit' EXIT

    # ---- Grundzustand
    PHASE=starting; RESULT=""; MESSAGE=""; ERROR=""; RUNNING=true; FINISHED=""
    STARTED=$(now_utc)
    BRANCH=""; CUR_COMMIT=""; CUR_SUBJECT=""; REMOTE_COMMIT=""; BEHIND=""; AHEAD=""
    COMMITS_JSON="[]"; COMMITS_TRUNC=false; BEFORE=""; AFTER=""; ROLLED_BACK=false; DONE=0
    write_status
    say "== Web-Update (${ACTION}) gestartet"

    OWNER=$(stat -c %U "$REPO_DIR")
    OWNER_HOME=$(getent passwd "$OWNER" | cut -d: -f6 || true)
    [ -n "$OWNER_HOME" ] || OWNER_HOME=/nonexistent
    setup_git_cmd
    detect_os
    [ -n "$OS_FAMILY" ] || OS_FAMILY=debian

    if [ ! -x "$APP_DIR/venv/bin/python" ]; then
        finish error "Keine Installation in ${APP_DIR} gefunden – install.sh ausführen." 1
        return 1
    fi

    # ---- Upstream bestimmen (nur origin, nur der Branch des Checkouts)
    PHASE=fetching; write_status
    if ! BRANCH=$(git_o symbolic-ref --short -q HEAD); then
        finish error "Der Checkout steht auf keinem Branch (detached HEAD) – Update nicht möglich." 1
        return 1
    fi
    local upstream
    if ! upstream=$(git_o rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2> /dev/null); then
        finish error "Der Branch ${BRANCH} hat keinen Upstream – Update nicht möglich." 1
        return 1
    fi
    case "$upstream" in
        origin/*) ;;
        *) finish error "Der Upstream ${upstream} liegt nicht auf origin – Update nicht möglich." 1; return 1 ;;
    esac
    say "Checkout: Branch ${BRANCH}, Upstream ${upstream}"
    if ! logged timeout 120 "${GIT_CMD[@]}" fetch origin; then
        finish error "git fetch origin fehlgeschlagen (Netzwerk oder Zugriff)." 1
        return 1
    fi
    read_repo_state "$upstream"
    write_status

    if [ "$ACTION" = "check" ]; then
        report_check
        return 0
    fi

    # ================================================================== update
    if [ "$BEHIND" -eq 0 ]; then
        finish up_to_date "Bereits auf dem neuesten Stand (${CUR_COMMIT})." 0
        return 0
    fi
    if [ "$AHEAD" -gt 0 ]; then
        finish error "Der Checkout weicht von ${upstream} ab (kein Fast-Forward): ${AHEAD} lokale Commits. Von Hand klären." 1
        return 1
    fi
    if [ -n "$(git_o status --porcelain --untracked-files=no)" ]; then
        finish error "Im Checkout liegen lokale Änderungen an versionierten Dateien – Update abgebrochen. Von Hand klären (git status)." 1
        return 1
    fi

    # ---- Training aktiv?
    local state
    state=$(training_state)
    case "$state" in
        unreachable) say "Dienst nicht erreichbar – es läuft vermutlich kein Training." ;;
        unknown) finish aborted "Zustand des Trainings nicht lesbar – Update vorsichtshalber abgebrochen." 0; return 0 ;;
        *)
            if training_state_active "$state"; then
                finish aborted "Es läuft ein Training (Zustand: ${state}). Update erst nach dem Training ausführen." 0
                return 0
            fi
            say "Kein Training aktiv (Zustand: ${state})."
            ;;
    esac

    BEFORE=$(git_o rev-parse --short=12 HEAD)
    UV="${MYRUN_WU_UV:-$(find_uv)}"
    PKG="$REPO_DIR"
    if "$APP_DIR/venv/bin/python" -c "import garminconnect" > /dev/null 2>&1; then
        PKG="${REPO_DIR}[garmin]"
    fi

    PHASE=installing; write_status
    say "== Quellcode aktualisieren (nur Fast-Forward)"
    if ! logged "${GIT_CMD[@]}" merge --ff-only "$upstream"; then
        finish error "git merge --ff-only fehlgeschlagen – nichts geändert." 1
        return 1
    fi
    say "== Paket neu installieren"
    if ! install_package; then
        rollback "Installation des Pakets fehlgeschlagen" "$health_timeout"
        return $?
    fi

    if training_is_running; then
        finish error "Währenddessen wurde ein Training gestartet – der Neustart unterbleibt. Nach dem Training: sudo systemctl restart ${SERVICE}" 1
        return 1
    fi
    if ! restart_and_check "$health_timeout"; then
        rollback "Der Dienst wurde nach dem Neustart nicht innerhalb von ${health_timeout} s gesund" "$health_timeout"
        return $?
    fi
    AFTER=$(git_o rev-parse --short=12 HEAD)
    CUR_COMMIT="$AFTER"
    CUR_SUBJECT=$(git_o log -1 --format=%s HEAD)
    BEHIND=0
    finish ok "Update erfolgreich: ${BEFORE} -> ${AFTER}. Der Dienst läuft wieder." 0
    return 0
}

# ------------------------------------------------------------------ Hilfen

now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# Meldung auf die Ausgabe (Journal) und ins Log für update-status.json.
say() { printf '%s\n' "$*" | tee -a "$LOG"; }

# Befehl ausführen, Ausgabe ins Journal und ins Log (Rückgabewert = der des Befehls).
logged() { "$@" 2>&1 | tee -a "$LOG"; }

# git im Checkout, mit den Rechten des Checkout-Besitzers (wie update.sh; root darf fremde Checkouts sonst nicht lesen).
git_o() {
    if [ "$(id -u)" -eq 0 ] && [ "$OWNER" != "root" ]; then
        runuser -u "$OWNER" -- env "HOME=$OWNER_HOME" GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" "$@"
    else
        GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" "$@"
    fi
}
# Dasselbe als Befehlsfeld für logged/timeout (ohne Funktionsaufruf).
setup_git_cmd() {
    if [ "$(id -u)" -eq 0 ] && [ "$OWNER" != "root" ]; then
        GIT_CMD=(runuser -u "$OWNER" -- env "HOME=$OWNER_HOME" GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR")
    else
        GIT_CMD=(env GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR")
    fi
}

# Wird ein Training laufen? (zweite Prüfung kurz vor dem Neustart)
training_is_running() {
    local s
    s=$(training_state)
    [ "$s" = "unknown" ] && return 0
    training_state_active "$s"
}

install_package() {
    logged "$UV" pip install --python "$APP_DIR/venv/bin/python" --reinstall-package "$APP" "$PKG" || return 1
    chmod -R go+rX "$APP_DIR"
    restore_selinux_contexts
}

# Stand des Checkouts lesen: Commits, Abstand zum Upstream, neue Commits (höchstens 20).
read_repo_state() {
    local upstream="$1" sha subj n=0 sep
    CUR_COMMIT=$(git_o rev-parse --short=12 HEAD)
    CUR_SUBJECT=$(git_o log -1 --format=%s HEAD | cut -c1-200)
    REMOTE_COMMIT=$(git_o rev-parse --short=12 "$upstream")
    BEHIND=$(git_o rev-list --count "HEAD..${upstream}")
    AHEAD=$(git_o rev-list --count "${upstream}..HEAD")
    COMMITS_JSON="["
    sep=""
    while IFS=$'\t' read -r sha subj; do
        [ -n "$sha" ] || continue
        n=$((n + 1))
        COMMITS_JSON+="${sep}{\"sha\":\"$(json_str "$sha")\",\"subject\":\"$(json_str "$(printf '%s' "$subj" | cut -c1-200)")\"}"
        sep=","
    done < <(git_o log --format='%h%x09%s' -n 20 "HEAD..${upstream}")
    COMMITS_JSON+="]"
    COMMITS_TRUNC=false
    [ "$BEHIND" -le 20 ] || COMMITS_TRUNC=true
}

report_check() {
    if [ "$BEHIND" -gt 0 ] && [ "$AHEAD" -gt 0 ]; then
        finish error "Der Checkout weicht von ${REMOTE_COMMIT} ab (${BEHIND} neue, ${AHEAD} lokale Commits) – ein Update wäre kein Fast-Forward." 0
    elif [ "$BEHIND" -gt 0 ]; then
        finish updates_available "${BEHIND} neue Commits verfügbar (${CUR_COMMIT} -> ${REMOTE_COMMIT})." 0
    elif [ "$AHEAD" -gt 0 ]; then
        finish up_to_date "Kein Update verfügbar (lokal ${AHEAD} Commits voraus)." 0
    else
        finish up_to_date "Bereits auf dem neuesten Stand (${CUR_COMMIT})." 0
    fi
}

# Dienst neu starten und bis zu $1 Sekunden auf "active" und eine Antwort der API warten.
restart_and_check() {
    local timeout_s="$1" i port
    PHASE=restarting; write_status
    refresh_units 2>&1 | tee -a "$LOG" || true
    say "== Dienst neu starten"
    if ! logged systemctl restart "$SERVICE"; then
        say "systemctl restart ist fehlgeschlagen."
        return 1
    fi
    PHASE=health; write_status
    port=$(configured_port)
    say "== Gesundheitsprüfung (höchstens ${timeout_s} s): systemctl is-active und http://127.0.0.1:${port}/api/info"
    for ((i = 0; i < timeout_s; i++)); do
        if systemctl is-active --quiet "$SERVICE" && curl -fsS --max-time 2 "http://127.0.0.1:${port}/api/info" > /dev/null 2>&1; then
            say "Dienst ist gesund (nach ${i} s)."
            return 0
        fi
        sleep 1
    done
    say "Dienst nicht gesund nach ${timeout_s} s."
    systemctl status "$SERVICE" --no-pager -n 15 2>&1 | tee -a "$LOG" || true
    return 1
}

# Zurück auf den alten Commit (nur im Checkout dieser Anwendung), Paket neu installieren, Dienst neu starten.
rollback() {
    local reason="$1" timeout_s="$2"
    PHASE=rolling_back
    ERROR="$reason"
    write_status
    say "== Zurückrollen auf ${BEFORE}: ${reason}"
    if ! logged "${GIT_CMD[@]}" reset --hard "$BEFORE"; then
        finish rollback_failed "${reason}. Zurückrollen (git reset) fehlgeschlagen – Eingreifen nötig." 1
        return 1
    fi
    CUR_COMMIT=$(git_o rev-parse --short=12 HEAD)
    CUR_SUBJECT=$(git_o log -1 --format=%s HEAD | cut -c1-200)
    if ! install_package; then
        finish rollback_failed "${reason}. Zurückrollen: Neuinstallation des alten Pakets fehlgeschlagen – Eingreifen nötig." 1
        return 1
    fi
    if training_is_running; then
        ROLLED_BACK=true
        finish rolled_back "${reason}. Auf ${BEFORE} zurückgerollt; der Neustart unterbleibt, weil ein Training läuft (danach: sudo systemctl restart ${SERVICE})." 1
        return 1
    fi
    if ! restart_and_check "$timeout_s"; then
        finish rollback_failed "${reason}. Auch nach dem Zurückrollen auf ${BEFORE} ist der Dienst nicht gesund – Eingreifen nötig (journalctl -u ${SERVICE})." 1
        return 1
    fi
    ROLLED_BACK=true
    AFTER="$BEFORE"
    finish rolled_back "${reason}. Auf ${BEFORE} zurückgerollt, der Dienst läuft wieder." 1
    return 1
}

# Ergebnis festhalten: $1 Ergebnis, $2 Meldung, $3 Exit-Code (0 = erwartetes Ergebnis).
finish() {
    RESULT="$1"; MESSAGE="$2"
    case "$RESULT" in
        error | rollback_failed | aborted) [ -n "$ERROR" ] || ERROR="$MESSAGE" ;;
    esac
    PHASE=done; RUNNING=false; FINISHED=$(now_utc); DONE=1
    say "== Ergebnis: ${RESULT} – ${MESSAGE}"
    write_status
    FINISH_CODE="$3"
}

on_exit() {
    local rc=$?
    if [ "${DONE:-1}" -eq 0 ]; then
        RESULT=error; MESSAGE="Unerwarteter Abbruch des Update-Skripts (Exit-Code ${rc})."
        ERROR="$MESSAGE"; PHASE=done; RUNNING=false; FINISHED=$(now_utc)
        write_status || true
    fi
    [ -z "${WORK:-}" ] || rm -rf "$WORK"
    return 0
}

# ------------------------------------------------------------------ Status-Datei

# JSON-Zeichenkette (ohne umschließende Anführungszeichen): Steuerzeichen weg, \ " Tab und Zeilenumbrüche maskiert.
json_str() {
    printf '%s' "$1" | LC_ALL=C tr -d '\000-\010\013-\037' | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\t/\\t/g' \
        | awk 'BEGIN { ORS = "" } NR > 1 { print "\\n" } { print }'
}

json_or_null() {
    if [ -z "$1" ]; then printf 'null'; else printf '"%s"' "$(json_str "$1")"; fi
}

# Letzte 50 Zeilen des Logs als JSON-Liste; Zugangsdaten in URLs (https://nutzer:token@host) werden maskiert.
log_json() {
    local first=1 line
    printf '['
    while IFS= read -r line; do
        [ "$first" -eq 1 ] || printf ','
        first=0
        printf '"%s"' "$(json_str "$line")"
    done < <(tr '\r' '\n' < "$LOG" | sed -E 's#(://)[^/@[:space:]]+@#\1***@#g' | tail -n 50)
    printf ']'
}

# Status atomar schreiben: erst in ein privates Arbeitsverzeichnis, dann mit install (löscht ein vorhandenes
# Ziel, folgt keinem Symlink) neben die Zieldatei und per rename an ihren Platz.
write_status() {
    local tmp="$WORK/status.json" now
    now=$(now_utc)
    {
        printf '{\n'
        printf '  "schema": 1,\n'
        printf '  "action": "%s",\n' "$ACTION"
        printf '  "running": %s,\n' "$RUNNING"
        printf '  "phase": "%s",\n' "$PHASE"
        printf '  "result": %s,\n' "$(json_or_null "$RESULT")"
        printf '  "message": %s,\n' "$(json_or_null "$MESSAGE")"
        printf '  "error": %s,\n' "$(json_or_null "$ERROR")"
        printf '  "started_at": "%s",\n' "$STARTED"
        printf '  "updated_at": "%s",\n' "$now"
        printf '  "finished_at": %s,\n' "$(json_or_null "$FINISHED")"
        printf '  "branch": %s,\n' "$(json_or_null "$BRANCH")"
        printf '  "current_commit": %s,\n' "$(json_or_null "$CUR_COMMIT")"
        printf '  "current_subject": %s,\n' "$(json_or_null "$CUR_SUBJECT")"
        printf '  "remote_commit": %s,\n' "$(json_or_null "$REMOTE_COMMIT")"
        printf '  "behind": %s,\n' "${BEHIND:-null}"
        printf '  "ahead": %s,\n' "${AHEAD:-null}"
        printf '  "commits": %s,\n' "$COMMITS_JSON"
        printf '  "commits_truncated": %s,\n' "$COMMITS_TRUNC"
        printf '  "before_commit": %s,\n' "$(json_or_null "$BEFORE")"
        printf '  "after_commit": %s,\n' "$(json_or_null "$AFTER")"
        printf '  "rolled_back": %s,\n' "$ROLLED_BACK"
        printf '  "log": %s\n' "$(log_json)"
        printf '}\n'
    } > "$tmp"
    install -m 644 "$tmp" "${STATUS_FILE}.new" && mv -f "${STATUS_FILE}.new" "$STATUS_FILE"
}

FINISH_CODE=0
GIT_CMD=()
main "$@" || true
exit "$FINISH_CODE"
