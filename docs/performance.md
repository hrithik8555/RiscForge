# RiscForge performance

This is where the CPI numbers live. Right now it holds the stage-2 pipeline baseline; stage 3 adds a predictor column and stage 4 a cache column, so the story reads left to right as the microarchitecture gets smarter.

## How the numbers are measured

`make cpi` runs two benchmark suites on both cores and counts clock cycles from reset release to the cycle the core reports halted. Instructions are the dynamic instruction count the reference emulator reports for the same program. CPI is cycles divided by instructions.

- **C suite** (the one to trust): `crc32`, `qsort`, `sieve`, `matmul` in `tools/benchmarks/c/`, compiled with `riscv64-unknown-elf-gcc -O2 -march=rv32i`, 24k to 48k instructions each, about 142k in total. RV32I has no multiply, so multiplies are calls into libgcc's `__mulsi3`, which is realistic for this ISA.
- **asm suite**: the small hand-written programs in `tools/benchmarks/programs.py`, about 1k instructions in total. Kept because the first baseline was reported with them, but they are too short to trust: the fixed fill overhead is a visible slice of a 50-instruction program, and hand-written code has a different instruction mix from compiled code (see below).

Three things keep the numbers honest:

- Every benchmark is lockstepped against the emulator (final register file compared) before its CPI counts. A program that diverges produces no number, because a fast wrong answer is not a data point.
- Every C benchmark's result is also checked against a native x86 build of the same source, so the RISC-V compiler, the emulator, and the RTL all have to agree with an answer none of them produced.
- The pipeline has event counters for redirect flushes, load-use stalls, and branch-operand stalls. Every cycle that does not retire an instruction has exactly one of those causes, so `cycles = instructions + flushes + stalls + fill` must hold with the same constant fill for every program. It does (fill = 3), which checks the counters and the cycle count against each other.

## Stage 2 baseline (predict-not-taken)

The pipeline fetches the fall-through of every branch and pays a one-cycle flush when the branch turns out taken. Ideal CPI is 1.0; the overhead above that is the breakdown below.

### C suite

| program | instructions | cycles | CPI   | flushes | load-use | branch-operand |
|---------|-------------:|-------:|------:|--------:|---------:|---------------:|
| crc32   |       40,977 | 46,613 | 1.138 |  9.9%   |   0.0%   |      2.2%      |
| qsort   |       24,020 | 29,948 | 1.247 | 11.8%   |   0.0%   |      7.9%      |
| sieve   |       48,285 | 62,672 | 1.298 | 22.9%   |   0.1%   |      0.0%      |
| matmul  |       28,661 | 38,976 | 1.360 | 16.1%   |   0.0%   |     10.4%      |
| overall |      141,943 |178,209 | 1.255 |         |          |                |

Percentages are shares of total cycles. The single-cycle core runs the same programs at CPI 1.000, by construction.

### asm suite

| program   | instructions | cycles | CPI   |
|-----------|-------------:|-------:|------:|
| fib       |          130 |    154 | 1.185 |
| gcd       |           50 |     68 | 1.360 |
| factorial |          247 |    327 | 1.324 |
| sort      |          338 |    435 | 1.287 |
| matvec    |          213 |    277 | 1.300 |
| overall   |          978 |   1261 | 1.289 |

### What the breakdown says

- **Taken-branch flushes are the biggest cost**, 10 to 23% of all cycles. The worst is `sieve`, the one I expected to be easy: its loops are very regular, but under predict-not-taken every iteration ends in a taken back-edge and pays a flush. So the most predictable loops are currently the most expensive. This is exactly what the stage-3 predictor should remove.
- **The branch-operand stall is real on compiled code.** It is the price of resolving branches in ID: a branch that compares a value computed by the instruction right before it has to wait a cycle. Compiled loops do that constantly (update a counter, branch on it), so it costs 10.4% of `matmul` and 7.9% of `qsort`, while the hand-written asm suite showed at most 3%. Rough check on `matmul`: resolving in EX would cost 2 x 6263 = 12,526 cycles of flushes, against 6263 + 4049 = 10,312 for resolving in ID. Branch-in-ID still wins, but by about 20%, not the 2x the penalty numbers suggest. Once a predictor removes most flushes, this stall could become the dominant overhead, and moving resolution back to EX might win; that is worth measuring in stage 3 rather than assuming.
- **Load-use stalls are nearly free** in compiled code (0.1% at most): gcc already schedules loads away from their first use. The hand-written `sort` paid 6.4% because I did not.
- **The asm suite was misleading** on two of these three points, which is why the C suite is now the reference.

## Clock speed and actual runtime (stage 2.5)

CPI only counts cycles. Whether a design is faster depends on time per instruction, which is CPI divided by clock frequency, and the whole point of pipelining is a faster clock. So both cores were synthesized and placed for a real FPGA and timed.

### Method

- Target: Lattice ECP5-25F (LFE5U-25F, CABGA381), open toolchain: Yosys 0.33 `synth_ecp5`, nextpnr-ecp5 0.6. `make timing` (scripts in `syn/`).
- Each core is wrapped so all of its outputs fold into one registered pin (`syn/syn_wrapper.sv`). Otherwise about 110 unconstrained output pins get scattered over the package and the routes to them become the "critical path", which says nothing about the core.
- Placement is randomized, so Fmax moves from run to run. Every configuration is placed with 5 seeds and the spread is reported. Two rows whose ranges overlap are not really different.
- The instruction ROM is filled with random words, not a program, so the tool cannot simplify the decoder for opcodes a particular program never uses.
- Memory size is the big shortcut. The simulated memories are 20 KB of asynchronous-read RAM, which an FPGA cannot build efficiently (block RAM reads synchronously). So two sizes were timed: 64 words, where the memories become fast LUT logic, and 256 words, where they have to become real RAM. Block RAM only works when the read address comes straight out of a register, which is true for the pipeline's data memory but not the single-cycle core's (its address is computed earlier in the same cycle).
- Time per instruction uses the C-suite CPI (1.000 single-cycle, 1.255 pipeline).

### Results

| memories | core | CPI | Fmax MHz, median (5-seed range) | ns per instruction, median (range) | LUTs | FFs | block RAM |
|---|---|---:|---|---|---:|---:|---:|
| 64 words | single-cycle | 1.000 | 37.1 (35.2-37.4) | 27.0 (26.7-28.4) | 7974 | 1058 | 0 |
| 64 words | pipeline | 1.255 | 39.0 (38.2-40.0) | 32.2 (31.4-32.9) | 6961 | 1624 | 1 |
| 256 words | single-cycle | 1.000 | 27.9 (26.7-28.6) | 35.9 (35.0-37.5) | 10652 | 1026 | 1 |
| 256 words | pipeline | 1.255 | 37.4 (35.9-37.6) | 33.6 (33.4-35.0) | 7916 | 1593 | 2 |

Critical paths (median seed):

- single-cycle, 64 words: register file -> ALU -> PC / branch logic -> ALU (address) -> data memory -> register file write
- single-cycle, 256 words: register file -> ALU -> data memory -> register file write
- pipeline, 64 words: data memory read (block RAM) -> MEM-to-ID forward -> ID branch comparator -> stall/redirect logic -> IF/ID flush
- pipeline, 256 words: instruction (block RAM) -> decode -> register file read -> ID branch comparator -> stall/redirect logic -> next PC

### What it means

- **With tiny memories, the single-cycle core is about 16% faster than the pipeline**, and the seed ranges do not overlap, so this is real. Pipelining bought only about 5% more clock, nowhere near enough to pay for the 25% extra cycles.
- **With memories big enough to be real RAM, the pipeline wins, but only by about 6%**, and the ranges just touch. The single-cycle clock drops by a quarter once real memory reads sit inside its one cycle; the pipeline's barely moves, because its memories each have their own stage. That is the textbook reason to pipeline, and it does show up, just much smaller than the textbook's 3x to 5x.
- **The pipeline's clock is limited by its own branch logic.** In both pipeline builds the critical path is branch resolution in ID: either a load forwarded from MEM into the ID comparator, or decode plus register read plus compare plus redirect, all in one cycle. Resolving in ID saves a cycle per taken branch, but it piles the work of two stages into one and caps the clock. The CPI breakdown already showed the branch-operand stall it causes; this shows its clock cost too. Stage 3.5 measures the alternative (resolve in EX) instead of guessing.
- **Routing is about half of every path** (12 to 22 ns). On an FPGA, wires cost as much as logic, which is part of why the pipeline's gain is small: shorter logic per stage does not shorten the routing much.

### Fine print

- These are FPGA numbers from one device family and one open toolchain version, with default settings and no constraints beyond the clock. An ASIC flow, or a commercial FPGA tool, would give different absolute numbers and likely a bigger pipeline advantage.
- The memories are cut down, as described above. The comparison is fair between the cores at each size; the absolute MHz is not what a full-size system would reach. Stage 4 replaces the memory system and the timing gets redone then.
- None of the designs met the 50 MHz goal given to the placer; the numbers are what each one actually achieved.
- Synthesis needs a rewritten copy of the RTL because Yosys 0.33 cannot read `import` (`syn/qualify_pkg.py`). A few RTL functions were also rewritten without `return` for the same reason. Simulation results are bit-identical before and after.
