# crt0.S - minimal startup for the C benchmarks.
#
# The core resets to PC 0 and has no OS, so this is all there is: set a
# stack pointer near the top of data memory (16 KiB), call bench(), and
# ECALL. The benchmark's return value is left in a0, where the harness
# reads it. No .data copy and no .bss clear: the testbench loads the
# image directly into memory and every other word starts at zero.
#
# The three nops between the ECALL and the safety spin are deliberate.
# The pipeline halts when the ECALL reaches WB, three stages after
# decode. Without the nops, the `j` would be decoded (and counted as a
# branch redirect by the performance counters) while the ECALL was still
# in flight, charging the program for a flush that happens after it is
# already finished.
    .section .text.init
    .globl _start
_start:
    li   sp, 0x3ff0
    call bench
    ecall
    nop
    nop
    nop
1:  j    1b
