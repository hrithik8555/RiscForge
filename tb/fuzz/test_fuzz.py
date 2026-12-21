"""Random differential testing: RTL vs reference emulator.

For each seed I generate a random program (tools/fuzz/rand_prog.py),
run it on the emulator and on the core under test, and compare the full
register file plus the 256-byte data window. Any difference is a bug in
one of them, and since the emulator passes the official suite, it is
almost always the RTL.

On a mismatch the program is written to tb/fuzz/fail_<seed>.s so it can
be replayed and minimized by hand, and the run keeps going (up to a cap)
so one bug does not hide another.

Speed shortcut: instead of clearing all 1024 + 4096 memory words per
program over VPI, I only rewrite the first 512 words of each memory
(every generated program is far smaller) plus the data window. That is
about five times faster and loses nothing, because nothing outside
those ranges is ever fetched or loaded.
"""

import os
import sys
import time
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "assembler"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "refmodel"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "fuzz"))
from assemble import assemble  # noqa: E402
from rv32i_emu import RV32I  # noqa: E402
from rand_prog import gen_program, DATA_BASE, DATA_BYTES  # noqa: E402

CLK_PERIOD_NS = 10
SETTLE_NS = 1
MAX_CYCLES = 2000
CODE_WORDS = 512                      # programs stay well under this
DATA_W0 = DATA_BASE // 4
DATA_WORDS = DATA_BYTES // 4
HALT_ECALL = 1
MAX_FAILS = 5

N_PROGRAMS = int(os.environ.get("FUZZ_N", "200"))
FIRST_SEED = int(os.environ.get("FUZZ_SEED", "1"))
FAIL_DIR = Path(__file__).resolve().parent


async def _reset(dut):
    dut.rst.value = 1
    for _ in range(2):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


def _load(dut, words):
    for i in range(CODE_WORDS):
        w = words[i] & 0xFFFFFFFF if i < len(words) else 0
        dut.u_imem.mem[i].value = w
        dut.u_dmem.mem[i].value = w
    for i in range(DATA_W0, DATA_W0 + DATA_WORDS):
        dut.u_dmem.mem[i].value = 0


def _emu(words):
    img = b"".join((w & 0xFFFFFFFF).to_bytes(4, "little") for w in words)
    cpu = RV32I(mem_size=64 * 1024, mem_base=0)
    cpu.pc = 0
    cpu.load_program(img, base=0)
    reason = cpu.run(max_steps=20000)
    return cpu, reason


def _emu_word(cpu, addr):
    return int.from_bytes(cpu.mem[addr:addr + 4], "little")


async def run_one(dut, seed):
    """Return None on a match, or a short description of the first difference."""
    src = gen_program(seed)
    words = assemble(src)
    cpu, reason = _emu(words)
    if reason != "ecall":
        return f"emulator ended with {reason}"   # generator bug, not RTL

    _load(dut, words)
    await Timer(SETTLE_NS, units="ns")
    await _reset(dut)
    for _ in range(MAX_CYCLES):
        await RisingEdge(dut.clk)
        await Timer(SETTLE_NS, units="ns")
        if int(dut.halted.value) == 1:
            break
    else:
        return f"no halt within {MAX_CYCLES} cycles"
    if int(dut.halt_cause.value) != HALT_ECALL:
        return f"halt cause {int(dut.halt_cause.value)}, expected ECALL"

    for i in range(1, 32):
        r = int(dut.u_regfile.xregs[i].value) & 0xFFFFFFFF
        e = cpu.regs[i] & 0xFFFFFFFF
        if r != e:
            return f"x{i}: RTL=0x{r:08x} emu=0x{e:08x}"
    for k in range(DATA_WORDS):
        r = int(dut.u_dmem.mem[DATA_W0 + k].value) & 0xFFFFFFFF
        e = _emu_word(cpu, DATA_BASE + 4 * k)
        if r != e:
            return f"mem[0x{DATA_BASE + 4 * k:x}]: RTL=0x{r:08x} emu=0x{e:08x}"
    return None


@cocotb.test()
async def random_differential(dut):
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, units="ns").start())
    top = os.environ.get("TOPLEVEL", "?")
    t0 = time.time()
    fails = []
    for seed in range(FIRST_SEED, FIRST_SEED + N_PROGRAMS):
        diff = await run_one(dut, seed)
        if diff is not None:
            fails.append((seed, diff))
            (FAIL_DIR / f"fail_{seed}.s").write_text(gen_program(seed))
            dut._log.error(f"  seed {seed}: {diff}")
            if len(fails) >= MAX_FAILS:
                break
    dt = time.time() - t0
    dut._log.info(
        f"fuzz on {top}: {N_PROGRAMS} programs from seed {FIRST_SEED}, "
        f"{len(fails)} failures, {dt:.1f} s"
    )
    if fails:
        lines = "\n".join(f"  seed {s}: {d}" for s, d in fails)
        raise AssertionError(f"{len(fails)} random programs diverged:\n{lines}")
