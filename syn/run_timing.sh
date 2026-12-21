#!/usr/bin/env bash
# syn/run_timing.sh - synthesize one core and place-and-route it for timing.
#
# Usage: bash syn/run_timing.sh top|top_pipeline
#        SEEDS="1 2 3" bash syn/run_timing.sh top_pipeline
#
# Flow: Yosys synth_ecp5 on syn_wrapper (which picks the core), then
# nextpnr-ecp5 for a Lattice ECP5-25F, once per placement seed. Fmax
# moves around with the seed because placement is randomized, so a
# single run is not a number you can compare; I run several and report
# the spread along with the median. Results go to syn/build/<core>/.
#
# Target is the ECP5-25F (LFE5U-25F, CABGA381): an open-toolchain FPGA
# big enough that the core fits easily. 50 MHz is only the goal handed
# to the placer; --timing-allow-fail lets it finish and report what it
# actually reached.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CORE="${1:?usage: run_timing.sh top|top_pipeline}"
SEEDS="${SEEDS:-1 2 3 4 5}"
MEM_WORDS="${MEM_WORDS:-64}"
RTL="$ROOT/rtl"
OUT="$ROOT/syn/build/${CORE}_m${MEM_WORDS}"

case "$CORE" in
    top)          DEFINE="-DSYN_MEM_WORDS=$MEM_WORDS" ;;
    top_pipeline) DEFINE="-DSYN_PIPELINE -DSYN_MEM_WORDS=$MEM_WORDS" ;;
    *) echo "unknown core $CORE" >&2; exit 2 ;;
esac

MODULES="$RTL/pc_register.sv $RTL/instr_memory.sv $RTL/reg_file.sv \
$RTL/alu.sv $RTL/imm_gen.sv $RTL/decoder.sv $RTL/branch_unit.sv \
$RTL/data_memory.sv $RTL/if_id_reg.sv $RTL/id_ex_reg.sv $RTL/ex_mem_reg.sv \
$RTL/mem_wb_reg.sv $RTL/forwarding_unit.sv $RTL/hazard_unit.sv \
$RTL/top.sv $RTL/top_pipeline.sv"

mkdir -p "$OUT"
cd "$OUT"
python3 "$ROOT/syn/gen_rom.py" "$MEM_WORDS" > imem_syn.hex

# Yosys 0.33 cannot read `import`, so synthesize a rewritten copy with
# package names fully qualified (see qualify_pkg.py). The real RTL is
# not touched.
SRC="$(python3 "$ROOT/syn/qualify_pkg.py" "$OUT/src" "$RTL/pkg/riscv_pkg.sv" $MODULES | tr '\n' ' ') $ROOT/syn/syn_wrapper.sv"

echo ">>> yosys: $CORE, ${MEM_WORDS}-word memories"
yosys -q -l yosys.log -p "read_verilog -sv $DEFINE $SRC; synth_ecp5 -top syn_wrapper -json core.json; tee -q -o stat.txt stat"

for s in $SEEDS; do
    echo ">>> nextpnr-ecp5: $CORE seed $s"
    nextpnr-ecp5 --25k --package CABGA381 --json core.json \
        --lpf-allow-unconstrained --freq 50 --timing-allow-fail \
        --seed "$s" --report "report_$s.json" -q -l "pnr_$s.log"
done

python3 "$ROOT/syn/summarize.py" "${CORE}_m${MEM_WORDS}" "$OUT"
