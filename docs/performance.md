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
