"""CPI measurement for either core, on two benchmark suites.

Suites:
  - asm: the small hand-written programs in tools/benchmarks/programs.py
    (about a thousand instructions total). Kept because they are the
    numbers the stage-2 baseline was first reported with.
  - c: compiled C programs (crc32, qsort, sieve, matmul), 24k to 48k
    instructions each, built by scripts/build_c_benchmarks.sh. These are
    the ones to trust. The tiny asm programs are distorted by the fixed
    pipeline-fill and ECALL overhead; at these lengths it disappears.

For each program I run the emulator (instruction count + expected final
state), run the RTL and count clock cycles to halt, check the final
register file matches the emulator, and for C also check the result
against the answer from a native x86 build of the same source. Then
CPI = cycles / instructions. A program that fails any check gets no
number.

Cycle counting: rather than polling `halted` every cycle from Python
(slow at 50k cycles), I wait for the halted edge and convert simulated
time back to a cycle count. The formula reproduces the old per-cycle
count exactly: count every rising clock edge after reset is released,
up to and including the one where halted goes high. So the numbers stay
comparable with what stage 2 first reported.

Results are also written to tools/benchmarks/_bin/cpi_<top>.json for
the timing step, which combines CPI with clock frequency.
"""

import json
import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer, First
from cocotb.utils import get_sim_time
from elftools.elf.elffile import ELFFile

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "assembler"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "refmodel"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "benchmarks"))
from assemble import assemble  # noqa: E402
from rv32i_emu import RV32I  # noqa: E402
from programs import BENCHMARKS  # noqa: E402

BIN_DIR = REPO_ROOT / "tools" / "benchmarks" / "_bin"
C_BENCHES = ["crc32", "qsort", "sieve", "matmul"]

CLK_PERIOD_NS = 10
SETTLE_NS = 1
MAX_CYCLES = 2_000_000
IMEM_WORDS = 1024
DMEM_WORDS = 4096
HALT_ECALL = 1


# ---------- loading

def words_from_asm(src):
    return {i: w for i, w in enumerate(assemble(src))}


def words_from_elf(path):
    words = {}
    with open(path, "rb") as f:
        for seg in ELFFile(f).iter_segments():
            if seg["p_type"] != "PT_LOAD" or seg["p_filesz"] == 0:
                continue
            base = int(seg["p_paddr"])
            for off, b in enumerate(seg.data()):
                a = base + off
                words[a >> 2] = words.get(a >> 2, 0) | (b << ((a & 3) * 8))
    return words


def _image_bytes(words):
    top = max(words) + 1 if words else 0
    return b"".join((words.get(i, 0) & 0xFFFFFFFF).to_bytes(4, "little") for i in range(top))


def run_emulator(words):
    cpu = RV32I(mem_size=64 * 1024, mem_base=0)
    cpu.pc = 0
    cpu.load_program(_image_bytes(words), base=0)
    reason = cpu.run(max_steps=5_000_000)
    return cpu, reason


def load_rtl(dut, words):
    for i in range(IMEM_WORDS):
        dut.u_imem.mem[i].value = words.get(i, 0) & 0xFFFFFFFF
    for i in range(DMEM_WORDS):
        dut.u_dmem.mem[i].value = words.get(i, 0) & 0xFFFFFFFF


# ---------- one measurement

async def measure(dut, name, words, expect_regs):
    cpu, reason = run_emulator(words)
    assert reason == "ecall", f"{name}: emulator halted on {reason}"
    for r, v in expect_regs.items():
        assert cpu.regs[r] == v, f"{name}: emulator x{r}={cpu.regs[r]}, expected {v}"

    load_rtl(dut, words)
    await Timer(SETTLE_NS, units="ns")
    dut.rst.value = 1
    for _ in range(2):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    t_release = get_sim_time("ns")

    timeout = Timer(MAX_CYCLES * CLK_PERIOD_NS, units="ns")
    fired = await First(RisingEdge(dut.halted), timeout)
    assert fired is not timeout, f"{name}: no halt within {MAX_CYCLES} cycles"
    t_halt = get_sim_time("ns")
    # first rising edge after release is half a period later
    cycles = round((t_halt - t_release - CLK_PERIOD_NS / 2) / CLK_PERIOD_NS) + 1
    await Timer(SETTLE_NS, units="ns")
    assert int(dut.halt_cause.value) == HALT_ECALL, f"{name}: halt cause not ECALL"

    for i in range(1, 32):
        r = int(dut.u_regfile.xregs[i].value) & 0xFFFFFFFF
        e = cpu.regs[i] & 0xFFFFFFFF
        assert r == e, f"{name}: x{i} RTL=0x{r:08x} emu=0x{e:08x}"

    row = {"instrs": cpu.steps, "cycles": cycles, "cpi": cycles / cpu.steps}
    if hasattr(dut, "perf_redirects"):   # pipeline only
        row["redirects"] = int(dut.perf_redirects.value)
        row["load_use"] = int(dut.perf_load_use.value)
        row["branch_stall"] = int(dut.perf_branch_stall.value)
        # whatever is left must be the constant pipeline fill
        row["fill"] = (cycles - cpu.steps - row["redirects"]
                       - row["load_use"] - row["branch_stall"])
    return row


def log_breakdown(dut, rows):
    """Where the cycles above one-per-instruction go, per program."""
    dut._log.info(f"  {'program':10s} {'redirect':>9s} {'load-use':>9s} "
                  f"{'br-stall':>9s} {'fill':>5s}   (extra cycles, share of total)")
    for name, r in rows.items():
        c = r["cycles"]
        dut._log.info(
            f"  {name:10s} {r['redirects']:9d} {r['load_use']:9d} "
            f"{r['branch_stall']:9d} {r['fill']:5d}   "
            f"{100 * r['redirects'] / c:4.1f}% / {100 * r['load_use'] / c:4.1f}% / "
            f"{100 * r['branch_stall'] / c:4.1f}%")
    fills = {r["fill"] for r in rows.values()}
    assert len(fills) == 1, f"cycle accounting does not add up, fill varies: {fills}"


def log_table(dut, title, rows):
    dut._log.info(title)
    dut._log.info(f"  {'program':10s} {'instrs':>8s} {'cycles':>8s} {'CPI':>6s}")
    for name, r in rows.items():
        dut._log.info(f"  {name:10s} {r['instrs']:8d} {r['cycles']:8d} {r['cpi']:6.3f}")
    ti = sum(r["instrs"] for r in rows.values())
    tc = sum(r["cycles"] for r in rows.values())
    dut._log.info(f"  {'overall':10s} {ti:8d} {tc:8d} {tc / ti:6.3f}")
    return {"instrs": ti, "cycles": tc, "cpi": tc / ti}


@cocotb.test()
async def cpi(dut):
    top = os.environ.get("TOPLEVEL", "?")
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, units="ns").start())

    asm_rows = {}
    for name, (src, expect) in BENCHMARKS.items():
        asm_rows[name] = await measure(dut, name, words_from_asm(src), expect)
    asm_total = log_table(dut, f"CPI on {top}, asm suite", asm_rows)
    if "redirects" in next(iter(asm_rows.values())):
        log_breakdown(dut, asm_rows)

    exp_path = BIN_DIR / "expected.json"
    assert exp_path.exists(), "C benchmarks not built; run scripts/build_c_benchmarks.sh"
    expected = json.loads(exp_path.read_text())
    c_rows = {}
    for name in C_BENCHES:
        words = words_from_elf(BIN_DIR / f"{name}.elf")
        c_rows[name] = await measure(dut, name, words, {10: expected[name]})
    c_total = log_table(dut, f"CPI on {top}, C suite (native answers checked)", c_rows)
    if "redirects" in next(iter(c_rows.values())):
        log_breakdown(dut, c_rows)

    all_rows = list(asm_rows.values()) + list(c_rows.values())
    if "fill" in all_rows[0]:
        fills = {r["fill"] for r in all_rows}
        assert len(fills) == 1, f"pipeline fill differs between suites: {fills}"
        dut._log.info(f"cycle accounting adds up exactly, fill = {fills.pop()} cycles")

    out = {"top": top, "asm": asm_rows, "asm_total": asm_total,
           "c": c_rows, "c_total": c_total}
    (BIN_DIR / f"cpi_{top}.json").write_text(json.dumps(out, indent=2))
