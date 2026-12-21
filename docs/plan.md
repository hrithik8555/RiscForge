# RiscForge Implementation Plan

## Context

The PDD is the precode plan and stays untouched. Two of its decisions get upgraded for the build:

1. Branch predictor is mandatory. Predict-not-taken is fine in a textbook and bad on loops, which is most of what real programs do. CPI numbers in the final writeup need to be honest, so a 2-bit saturating predictor with a Branch Target Buffer goes into the baseline.
2. I-cache is mandatory. A pipelined core with single-cycle perfect memory is not actually a pipelined core under any realistic latency. The fetch side gets a cache. D-cache stays as a real stretch.

Locked-in design decisions:

- Predictor: 2-bit saturating counters + direct-mapped BTB, plus a return address stack (added after stage 2, see stage 3).
- Cache: direct-mapped I-cache, parameterized (default 4 KB, 4-word lines).
- Branch resolution: ID stage with dedicated comparator. 1-cycle misprediction penalty. Revisited with data in stage 3.5.

Stage shape (important): every stage ends with a fully working, committable, demonstrable processor. Stage 1 is not "a quarter of a processor", it is a single-cycle processor that runs RV32I programs end to end with an assembler and a test suite. Stage 2 is that same processor, pipelined. Stage 3 adds the predictor on top. Stage 4 adds the cache. The repo at every stage gate is something I would not be embarrassed to push.

Commit pattern matches this: small commits inside a stage walk toward the stage's working artifact. Each stage ends with a tag (e.g. `v0.1-singlecycle`, `v0.2-pipeline`).

## Status

- Stage 1 done, tagged `v0.1-singlecycle`.
- Stage 2 done, tagged `v0.2-pipeline`.
- Stage 2.5 interlude done: fuzzing + mutation check, C benchmarks + cycle accounting, FPGA timing.
- Next: stage 3.

## Cross-cutting decisions (set once, document in docs/architecture.md)

- Reset: synchronous, active-high. Distributed by `top.sv`.
- Endianness: little-endian, byte-addressable, 32-bit words.
- Misaligned access: trap. Processor halts the simulation with a recognizable signature.
- ECALL / EBREAK: halt simulation via a testbench-observable signal. Used by the official `riscv-tests` harness to signal pass/fail through the `tohost` MMIO address.
- FENCE / FENCE.I: decoded as NOPs. Documented.
- MMIO UART: stores to `0xFFFF0000` get printed via cocotb. Loads return zero. `tohost` at `0x80001000`.
- Memory model latency: parameterized. 1 cycle in stages 1-3, raised to 4 cycles in stage 4 when the cache goes in.
- Reference model: Python RV32I emulator, lockstepped against the RTL on every commit forward. The emulator is itself validated against `riscv-tests rv32ui` before any RTL lockstep happens.
- Module decomposition matches the PDD. New modules allowed only for the upgraded features: `bp_predictor.sv`, `btb.sv`, `ras.sv`, `icache.sv`. (`ras.sv` added after stage 2, see stage 3.)
- CI from day one: `.github/workflows/ci.yml` runs on every push.
- Diagrams as source: Mermaid in `docs/diagrams/`, rendered at doc-build time. No sourceless PNGs.
- CHANGELOG.md updated at every stage tag as an honest development narrative.
- Docs and commit messages: no hard wraps, one line per paragraph. No Co-Authored-By trailer in commits (credit added later by me).
- The single-cycle core (`top.sv`) stays in the repo next to the pipeline (`top_pipeline.sv`). Both run every conformance, fuzz, and CPI check, so shared modules are always tested through two different datapaths.

## Toolchain and harness failure modes (learned in stage 1, apply to every stage)

The stage-1 predicted-failure lists were accurate about where RV32I design bugs live (immediates, signedness, x0), and naming them meant I wrote those parts right the first time. But nearly all the actual debugging was tooling and integration, none of which was predicted. Capturing it here so later stages design against it from the start.

- Verilator combinational loops (UNOPTFLAT) from same-cycle feedback. The write-first reg-file bypass formed a real cycle in single-cycle. Fix: a `WRITE_FIRST` parameter, off for single-cycle, on for the pipeline.
- Emulator (unified memory) vs RTL (Harvard) divergence in lockstep. Hand-written lockstep programs keep data clear of code.
- cocotb cancels a test's forked tasks when that test ends. Start the clock at the top of every test.
- cocotb + Verilator multi-program harness: load programs into the memory arrays over VPI (`--public-flat-rw`), reset between programs.
- cocotb Makefile default-goal ordering: custom rules go after the `include` of `Makefile.sim`.
- Verilator lint mechanics: package first, `-Wno-MULTITOP` for leaf lint, scoped `UNUSEDSIGNAL` waivers with a comment.
- riscv-tests boot needs CSRs, solved two opposite ways: minimal CSR slice in the emulator, CSR-free bare-metal env for the RTL. Keep CSRs out of the datapath.
- A harness that switches TOPLEVEL must use a separate build directory per top (`SIM_BUILD := sim_build_$(TOPLEVEL)`), or it silently reuses the other core's simulator.
- Heredoc commit messages break on apostrophes when piped through `wsl bash -lc '...'`. Write the message to a file and use `git commit -F`.
- Windows exec-bit churn made every file look modified; fixed with `core.fileMode false`.

## Stage 1: Working single-cycle RV32I processor (done, `v0.1-singlecycle`)

Working artifact: a complete single-cycle implementation of all RV32I base instructions, with an assembler, a reference model, a unit and integration test suite, and docs.

Commits laddered up as planned: repo init, CI, shared encoding tables with a CI diff, Python emulator, emulator validated on rv32ui, two-pass assembler, then the RTL leaf modules one per step (pc_register + instr_memory, reg_file, alu, imm_gen, decoder, data_memory, branch_unit), top.sv, per-opcode directed tests, program-level lockstep (Fibonacci, GCD, factorial), architecture doc + datapath diagram, CHANGELOG, tag.

Additions beyond the original ladder: rv32ui on the RTL through a CSR-free bare-metal environment (the stage-1 gate required it, but the ladder had no step for it).

Predicted failures and what happened: all the design-level ones (x0, readmemh ordering, B/J scrambles, SRA, SLT/SLTU, SLTIU immediate, LI sign bump, Python wrap, tohost convention, encoding drift) were avoided by building against them. The real debugging was the toolchain list above.

## Stage 2: Pipelined version (done, `v0.2-pipeline`)

Working artifact: the same RV32I processor in a 5-stage pipeline with forwarding, load-use stall, branch resolution in ID, and flush. Predict-not-taken baseline. rv32ui 38/38 on the pipeline. CPI measured.

What actually happened versus the ladder:

1. Pipeline registers plus a skeleton in a new `top_pipeline.sv` (built additively next to `top.sv` instead of rewiring it, so stage-1 tests never went red). Branches in EX, NOP-padded programs.
2. `forwarding_unit.sv`, padding gone for ALU dependencies.
3. `hazard_unit.sv` load-use stall, padding gone entirely. Stalls only on registers an opcode actually reads.
4. Branch resolution moved to ID, MEM-to-ID forwarding including load data, branch-operand stall for a producer still in EX. The flush from step 5 is inseparable from this and landed here.
5. Became: rv32ui on the pipeline as the proof of all of the above (covers all 6 branch conditions, JAL, JALR).
6. CPI measurement, predict-not-taken baseline.
7. Docs: pipeline section, `pipeline.mmd`, `performance.md`.
8. CHANGELOG `v0.2-pipeline`.
9. Tag.

Bugs found that were not predicted: `halt_cause` latched a cycle late; clean halt in a pipeline needed a shadow cause pipeline; the NOP padder could not see inside pseudo-ops (`li` large, `call`).

## Stage 2.5: Interlude, hardening and real measurement (new)

Why this exists: after stage 2 the core was correct but the evidence was thin in three places. The tests only covered hazards I thought of, the benchmarks were about 1k instructions of hand-written asm, and there was no clock frequency number, which is half of what pipelining is for. Fixing that before stage 3 makes the predictor results trustworthy.

1. Random differential testing (done). `tools/fuzz/rand_prog.py` generates random programs dense in dependencies, loads feeding the next instruction, stores, forward branches and jumps, and x0 writes. `tb/fuzz` runs them on both cores against the emulator, comparing registers and a data window. `scripts/mutation_check.sh` plants realistic one-line bugs and checks the fuzzer catches each. Result: 5000 programs per core clean; all six reachable planted bugs caught; one dead-path mutant (EX-EX JAL link forward, unreachable with branches in ID) survives by design.
2. Compiled C benchmarks and cycle accounting (done). `crc32`, `qsort`, `sieve`, `matmul` compiled with gcc -O2 for rv32i, each checked against a native x86 build. CPI harness runs both cores. Pipeline event counters (redirects, load-use, branch-operand stalls) with an exact accounting identity checked on every program. Result: pipeline CPI 1.255; flushes 10-23% of cycles; branch-operand stall 10.4% on matmul.
3. Timing (done). `make timing`: Yosys + nextpnr-ecp5 on an ECP5-25F, both cores, 64- and 256-word memories, 5 placement seeds each, combined with CPI. Result: with tiny memories the single-cycle core is about 16% faster overall; with RAM-sized memories the pipeline wins by about 6%. In every pipeline build the critical path is branch resolution in ID. Getting Yosys 0.33 to read the RTL needed a synthesis-only rewrite (`syn/qualify_pkg.py`, it has no `import` support) and removing `return` from a few RTL functions.

Predicted failures for step 3:

- Yosys 0.33 SystemVerilog support is partial. Likely trouble: package imports, enum casts like `opcode_e'(...)`, functions returning packed structs, `unique case`, the `string` variable and `$value$plusargs` in the memories. Simulation-only code goes under `ifndef SYNTHESIS`; anything else gets the smallest rewrite that keeps Verilator happy too.
- The memories are 20 KB of asynchronous-read RAM, which does not map to FPGA block RAM (it is synchronous) and would be built from LUTs. Synthesize with small memories and say so: the comparison between cores holds, the absolute Fmax is optimistic until stage 4 changes the memory system.
- The perf counters and halt logic are simulation aids and may survive synthesis if anything reads them. Check the utilization report.
- The critical path may sit somewhere unexpected (the MEM-to-ID forward through the data memory read is the suspect). Read the timing report, do not just quote the number.

## Stage 3: Branch prediction as a measured experiment (revised)

Working artifact: pipelined processor with a real branch predictor, a return address stack, and a measured comparison of predictor designs on the C suite. Accuracy, misprediction counts, and CPI breakdown reported in the run log.

Commits ladder up like this:

0. Pipeline trace in Konata format: the simulation writes a per-instruction stage timeline that Konata displays, so every flush and stall is visible. Debug aid for everything after it, and a good README image.
1. `bp_predictor.sv`: direct-mapped table of 2-bit saturating counters, indexed by PC bits. Parameterized size (default 256 entries).
2. `btb.sv`: direct-mapped target buffer, stores target + valid bit, same indexing as the predictor.
3. IF-stage prediction: lookup predictor + BTB; if predictor says taken and BTB hits, redirect fetch.
4. ID-stage update path: updates come from the resolved branch in ID, never from anything downstream or speculative.
5. Misprediction recovery: on disagreement between prediction and resolution, flush IF/ID and fetch the correct path.
6. Performance counters: branches, mispredictions, BTB hits/misses, accuracy. Extend the accounting identity so it still adds up exactly.
7. `ras.sv`: return address stack. Push on calls (JAL/JALR with rd = ra), pop on returns (JALR x0, 0(ra)). Fixes the JALR limitation the original plan accepted, for the common case of function returns. Measured on `qsort` (recursion).
8. gshare as a comparison point (moved up from stage 6): same harness, swap the indexing. Report bimodal vs gshare accuracy and CPI on the C suite.
9. CPI re-measurement: side-by-side table vs predict-not-taken baseline, with the breakdown.
10. Docs: architecture, performance, `predictor.mmd`.
11. CHANGELOG `v0.3-predictor`. Tag.

Verification gate:

- All stage 2 tests pass, fuzz and mutation checks pass (add mutants for the predictor paths).
- Compliance suite passes on the pipeline.
- Accuracy on loop-heavy C benchmarks well above 50%.
- CPI improvement vs predict-not-taken clearly above noise (the simulation is deterministic, so "noise" here means: the gain shows up on every benchmark, not just one).
- Cycle accounting identity still exact.

Predicted failures I am calling now:

- Predictor updates on speculative (flushed) instructions, causing accuracy to drift down. Updates must come strictly from the resolved branch. Check: updates issued must equal branches resolved.
- BTB hit when predictor says not-taken. Trust the predictor; BTB only supplies a target when predicted taken.
- Saturating counter math that does not saturate.
- Update arrives one cycle late and the next iteration uses the stale value. Not necessarily a bug, but measure it.
- RAS corrupted by wrong-path calls and returns. The RAS is updated speculatively in IF, so a squashed call or return must not leave its push or pop behind. Needs a repair mechanism (checkpoint the top-of-stack pointer, restore on flush). This is the one most likely to cost a day.
- RAS overflow on deep recursion (qsort). Wrap around and accept a mispredict, do not crash.
- Interaction with the branch-operand stall: a predicted-taken branch fetched in IF still resolves in ID and may still stall there. Make sure the stall does not cause a double redirect.
- The fuzzer only generates forward branches, so it never trains the predictor on a loop. Extend the generator with short bounded loops before trusting it on stage 3.

## Stage 3.5: Branch resolution design-space sweep (new)

Why: the stage-2.5 work showed resolving branches in ID costs twice. The branch-operand stall is up to 10% of cycles on compiled code, and the timing runs found ID branch resolution is the critical path of every pipeline build (decode + register read + compare + redirect in one cycle, or a load forwarded from MEM into the comparator). With tiny memories the pipeline even loses to the single-cycle core. Once a predictor removes most flushes, resolving in EX (2-cycle mispredict penalty, no operand stall, much shorter ID stage) may win outright. Answer it with data rather than the textbook.

1. Make the branch resolution stage a parameter of `top_pipeline` (ID or EX).
2. A middle option worth timing too: keep resolution in ID but drop the MEM-to-ID load-data forward (stall instead). It removes the 64-word critical path at the cost of a stall when a load feeds a branch.
3. Run CPI on the C suite for each setting, with and without the predictor.
4. Run timing for each setting.
5. Report runtime = CPI / Fmax for every combination, with seed spreads, and say which wins and why.

## Stage 4: I-cache

Working artifact: pipelined processor with predictor and a real instruction cache against a backing memory with realistic latency. Hit rate and CPI reported.

1. `icache.sv`: direct-mapped, parameterized size and line size (defaults 4 KB and 4 words). Valid, tag, data arrays. Reset clears all valid bits.
2. Cache controller FSM: IDLE, MISS_FILL. Whole-line-then-deliver fill first.
3. Backing memory model with parameterized latency, default 4 cycles.
4. Integrate with IF: a miss freezes PC and IF/ID; the rest of the pipeline drains.
5. Counters: accesses, hits, misses, fill cycles, added to the accounting identity.
6. CPI on four configurations: (no predictor, no cache), (predictor, no cache), (no predictor, cache), (predictor, cache), on the C suite.
7. Timing again: the cache changes the memory path, so the stage-2.5 small-memory caveat can be revisited.
8. Docs, `icache.mmd`. CHANGELOG `v0.4-icache`. Tag.

Verification gate: all stage 3 tests pass; compliance passes with latency-4 memory and cache enabled; high hit rate on loops; CPI with cache dramatically better than without at the same latency.

Predicted failures: valid bits not cleared on reset; IF stall over-propagating; tag/index split off by one; miss during a branch flush (cache finishes the fill, squash handled at IF/ID); code footprint smaller than the cache so replacement is never exercised (size one benchmark above capacity); cache state surviving across test runs.

## Stage 5: Compliance, formal verification, polish, FPGA-ready

1. Full `riscv-tests rv32ui` run including the misaligned-access tests (verify trap behavior).
2. Formal verification with riscv-formal (new): add the standard RVFI trace port to the pipeline and prove it against the ISA spec with SymbiYosys. The strongest correctness claim available to a hobby core, and complementary to the fuzzer (formal finds the corner case nobody generates).
3. Program suite: fold the asm and C suites into one reproducible run, `scripts/run_benchmarks.py`, outputting JSON consumed by `docs/performance.md`.
4. Final `docs/architecture.md` with every diagram.
5. Final `docs/performance.md`: four-config CPI, predictor comparison, RAS effect, design-space sweep, cache hit rates, timing, honest discussion.
6. `README.md` with overview, Konata screenshot, build and run instructions, demo.
7. `scripts/lint.sh`.
8. FPGA scaffolding: the `syn/` scripts from stage 2.5 extended to the final design.
9. CHANGELOG `v1.0`. Tag.

Predicted failures: tohost convention mismatch (fix in stage 1's module, do not work around); state leaking between tests (full reset between runs); perf numbers drifting from the JSON (doc reads the JSON); stale diagrams (source only); synthesis choking on simulation constructs (`ifndef SYNTHESIS`); RVFI needs every retired instruction reported in order with its exact register and memory effects, and halt/flush corner cases are where that usually breaks.

## Stage 6: Real stretch (post-v1.0, optional)

- D-cache, direct-mapped, write-through.
- Macro-op fusion (new): fuse LUI+ADDI and AUIPC+JALR into one pipeline slot. Measured on the C suite, where those pairs are common.
- FPGA place-and-route on real hardware with LED or UART output.
- M extension with a multi-cycle divider (`mul_div.sv`). Would remove the `__mulsi3` calls that currently dominate `matmul`.
- Performance counters as proper CSRs.
- Compiler backend: explicitly punted.

## Top risks ranked

1. Oracle correctness. Mitigated: emulator passes rv32ui standalone, C results checked against native builds.
2. Speculative state corruption in stage 3 (predictor updates and RAS from wrong-path instructions). Mitigation: update only from resolved branches, RAS checkpoint and repair, counters that must reconcile, fuzzer extended with loops.
3. Cache miss interactions with stalls and flushes. Mitigation: small explicit FSM, state diagram before code, miss-during-flush tests.
4. Synthesis compatibility of the SystemVerilog. Mitigation: find out now in stage 2.5, not in stage 5.
5. Fuzzer blind spots. Mitigation: the mutation check; every new datapath feature adds at least one planted bug that the fuzzer must catch.

## Verification at every stage gate

1. The stage's own directed tests pass.
2. All previous stages' tests still pass.
3. Reference model lockstep on the program suite.
4. `riscv-tests rv32ui` passes on the emulator and on both cores.
5. `make fuzz` and `make mutation` pass.
6. `make cpi` passes (native answers checked) and the cycle accounting identity is exact.
7. `verilator --lint-only` clean, `encoding_check.py` passes.
8. CI on the tagged commit is green.
9. CPI and accuracy numbers committed.
10. CHANGELOG updated.

If any of these fail, do not tag the stage. Fix and re-run.

## Tasks

- [x] Stage 1.1-1.19 (tagged v0.1-singlecycle)
- [x] Stage 2.1-2.9 (tagged v0.2-pipeline)
- [x] 2.5.1 random differential testing + mutation check
- [x] 2.5.2 C benchmarks + cycle accounting
- [x] 2.5.3 timing
- [ ] Stage 3 (0-11)
- [ ] Stage 3.5 design-space sweep
- [ ] Stage 4
- [ ] Stage 5
