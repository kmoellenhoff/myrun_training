#!/usr/bin/env bash
# Startet die myrun-Demo (NUR Simulator, kein Laufband) im Vordergrund.
# Nutzbar in GitHub Codespaces und lokal. Port per MYRUN_DEMO_PORT änderbar (Standard 8080).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
config="${here}/demo.toml"
port="${MYRUN_DEMO_PORT:-8080}"
cmd=(myrun-training --config "${config}")

# Demo-Nutzer beim ersten Start anlegen (ohne --overwrite: vorhandene bleiben unverändert).
if ! "${cmd[@]}" users list 2>/dev/null | grep -q "laeufer_a"; then
    "${cmd[@]}" users add --id laeufer_a --name "Läufer A" --pace-10k 6:00 || true
fi
if ! "${cmd[@]}" users list 2>/dev/null | grep -q "laeuferin_b"; then
    "${cmd[@]}" users add --id laeuferin_b --name "Läuferin B" --pace-10k 5:15 || true
fi

extra=()
if [[ -n "${CODESPACE_NAME:-}" && -n "${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-}" ]]; then
    origin="https://${CODESPACE_NAME}-${port}.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}"
    extra=(--allow-origin "${origin}")
    echo "Codespaces erkannt, zusätzlich erlaubte Origin: ${origin}"
fi

echo "myrun-Demo (Simulator) startet auf Port ${port}. Nur Simulator, Tempo höchstens 3 km/h (Phase-0-Sperre)."
echo "Hinweis: Die Port-Sichtbarkeit im Reiter „Ports“ auf „Private“ lassen."
exec "${cmd[@]}" --sim serve --port "${port}" ${extra[@]+"${extra[@]}"}
