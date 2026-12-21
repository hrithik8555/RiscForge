#!/usr/bin/env bash
# scripts/mutation_check.sh
#
# Checks that the random differential tester can actually find bugs.
# A fuzzer that never fails proves nothing on its own, so this plants
# one realistic pipeline bug at a time (a one-line change to the RTL),
# runs the fuzzer against the pipeline, and expects it to fail. Each
# mutation is undone with `git checkout` on that one file.
#
# Safety: refuses to run if rtl/ has uncommitted changes, because the
# revert step would throw them away.
#
# One mutant is expected to survive: the EX-EX forward of a JAL link.
# With branches resolved in ID that path is unreachable (a taken jump
# always leaves a bubble behind it), so the mutant changes nothing. It
# stays in the list so the day it becomes reachable, it shows up.
#
# Run from the repo root inside the venv:  bash scripts/mutation_check.sh

set -u
cd "$(dirname "$0")/.."
git diff --quiet -- rtl || { echo "rtl/ has uncommitted changes, refusing to mutate it"; exit 2; }

N=${MUT_N:-300}
unexpected=0

mutate() {   # expect(caught|survives) name file old new
    local expect=$1 name=$2 file=$3 old=$4 new=$5
    python3 - "$file" "$old" "$new" <<'PY'
import sys
p, old, new = sys.argv[1:]
s = open(p).read()
assert s.count(old) == 1, f"pattern not unique in {p}: {old!r}"
open(p, "w").write(s.replace(old, new))
PY
    local out fails
    out=$(FUZZ_N=$N FUZZ_SEED=1 make -C tb/fuzz SIM=verilator TOPLEVEL=top_pipeline 2>&1 | grep -oE "[0-9]+ failures")
    git checkout -q -- "$file"
    rm -f tb/fuzz/fail_*.s
    fails=${out%% *}
    local got="survives"
    [ "${fails:-0}" -gt 0 ] && got="caught"
    local mark="ok"
    [ "$got" != "$expect" ] && { mark="UNEXPECTED"; unexpected=$((unexpected + 1)); }
    printf "  %-10s %-9s %-45s (%s)\n" "$mark" "$got" "$name" "${out:-no result}"
}

echo ">>> mutation check, $N random programs per mutant"
mutate caught   "EX-EX forwarding disabled"            rtl/forwarding_unit.sv \
    "if (ex_mem_reg_write && (ex_mem_rd != 5'd0) && (ex_mem_rd == rs)) begin" \
    "if (1'b0) begin"
mutate caught   "forwarding ignores the x0 guard"      rtl/forwarding_unit.sv \
    "if (ex_mem_reg_write && (ex_mem_rd != 5'd0) && (ex_mem_rd == rs)) begin" \
    "if (ex_mem_reg_write && (ex_mem_rd == rs)) begin"
mutate caught   "load-use stall removed"               rtl/top_pipeline.sv \
    "assign stall = load_use_stall | branch_stall;" \
    "assign stall = branch_stall;"
mutate caught   "branch redirect not gated by stall"   rtl/top_pipeline.sv \
    "assign id_redirect = id_taken && ~stall;" \
    "assign id_redirect = id_taken;"
mutate caught   "JAL link into ID compare uses ALU"    rtl/top_pipeline.sv \
    "WB_PC4:  mem_wb_value = mem_pc4;" \
    "WB_PC4:  mem_wb_value = mem_alu_y;"
mutate caught   "load data into ID compare uses addr"  rtl/top_pipeline.sv \
    "WB_MEM:  mem_wb_value = mem_rdata;" \
    "WB_MEM:  mem_wb_value = mem_alu_y;"
mutate survives "EX-EX JAL link uses ALU (dead path)"  rtl/top_pipeline.sv \
    "WB_PC4:  mem_fwd_value = mem_pc4;" \
    "WB_PC4:  mem_fwd_value = mem_alu_y;"

git diff --quiet -- rtl || { echo "rtl/ NOT restored, check git status"; exit 3; }
if [ "$unexpected" -gt 0 ]; then
    echo ">>> $unexpected mutant(s) did not behave as expected"
    exit 1
fi
echo ">>> all mutants behaved as expected, rtl/ restored"
