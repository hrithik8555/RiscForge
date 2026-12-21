#!/usr/bin/env bash
# syn/run_all.sh - timing for both cores at both memory sizes, then the table.
#
# 4 configurations x 5 placement seeds. Takes a while (each nextpnr run
# is a minute or two; the 256-word single-cycle build is the slow one).
# Needs `make cpi` to have been run first, because the table combines
# Fmax with the measured CPI.

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

for words in 64 256; do
    for core in top top_pipeline; do
        MEM_WORDS=$words bash "$ROOT/syn/run_timing.sh" "$core"
    done
done

python3 "$ROOT/syn/timing_table.py"
