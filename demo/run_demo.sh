#!/usr/bin/env bash
# Pokaz na prawdziwym Linuksie. Uruchom z katalogu projektu: sudo PYTHON=.venv/bin/python bash demo/run_demo.sh
set -euo pipefail

PYTHON="${PYTHON:-python3}"
LOG="results/live.csv"
mkdir -p results
rm -f "$LOG"

pids=()
cleanup() {
    for pid in "${pids[@]}"; do
        kill "$pid" 2>/dev/null || true
    done
    wait 2>/dev/null || true
}
trap cleanup EXIT

"$PYTHON" -m fuzzy_cpu.controller --log "$LOG" &
pids+=("$!")

# Okno nie potrzebuje roota, a jako root często nie może połączyć się z pulpitem.
if [ -n "${SUDO_USER:-}" ]; then
    sudo -u "$SUDO_USER" "$PYTHON" -m demo.live "$LOG" &
else
    "$PYTHON" -m demo.live "$LOG" &
fi
live_pid=$!
pids+=("$live_pid")

(sleep 20 && stress-ng --cpu 0 --timeout 30 >/dev/null) &
pids+=("$!")

# Pokaz kończy się po zamknięciu okna z wykresami.
wait "$live_pid"
