#!/usr/bin/env bash
# scripts/build_c_benchmarks.sh
#
# Build the C benchmarks in tools/benchmarks/c/ two ways:
#   1. for the core: riscv64-unknown-elf-gcc, -march=rv32i, our crt0 and
#      link script, linked against libgcc for the multiply/divide helpers
#      (RV32I has no M extension).
#   2. for the host: plain gcc with a tiny main() that prints the result.
#      That native answer is the expected value, independent of our own
#      emulator.
#
# Outputs go to tools/benchmarks/_bin/: <name>.elf, <name>.dis (a
# disassembly, handy when reading CPI numbers), and expected.json.
#
# Flags worth explaining:
#   -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns:
#       there is no libc, so stop gcc from turning loops into memset or
#       memcpy calls that would not link.
#   -mno-relax -msmall-data-limit=0: no gp-relative addressing, since
#       crt0 does not set up gp.
#   -O2: what a normal person would compile with.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$REPO_ROOT/tools/benchmarks/c"
OUT="$REPO_ROOT/tools/benchmarks/_bin"
RVGCC=riscv64-unknown-elf-gcc
IMEM_BYTES=4096
BENCHES=(crc32 qsort sieve matmul)

CFLAGS=(-march=rv32i -mabi=ilp32 -O2 -ffreestanding -fno-builtin
        -fno-tree-loop-distribute-patterns -mno-relax -msmall-data-limit=0
        -nostdlib -nostartfiles -static -T "$SRC/link.ld"
        -Wl,--no-warn-rwx-segments)   # one flat RWX segment is the point here

mkdir -p "$OUT"
echo "{" > "$OUT/expected.json.tmp"
first=1
for b in "${BENCHES[@]}"; do
    "$RVGCC" "${CFLAGS[@]}" "$SRC/crt0.S" "$SRC/$b.c" -lgcc -o "$OUT/$b.elf"
    riscv64-unknown-elf-objdump -d "$OUT/$b.elf" > "$OUT/$b.dis"

    # everything the testbench loads (text + rodata + data) must fit imem
    read -r text data bss _ < <(riscv64-unknown-elf-size "$OUT/$b.elf" | tail -1)
    loaded=$((text + data))
    if [ "$loaded" -gt "$IMEM_BYTES" ]; then
        echo "error: $b loads $loaded bytes, imem is $IMEM_BYTES" >&2
        exit 1
    fi

    gcc -O2 -o "$OUT/$b.host" "$SRC/host_main.c" "$SRC/$b.c"
    expect=$("$OUT/$b.host")

    [ $first -eq 1 ] || echo "," >> "$OUT/expected.json.tmp"
    first=0
    printf '  "%s": %s' "$b" "$expect" >> "$OUT/expected.json.tmp"
    printf "  %-8s loaded=%5d B  bss=%5d B  expected=%s\n" "$b" "$loaded" "$bss" "$expect"
done
printf "\n}\n" >> "$OUT/expected.json.tmp"
mv "$OUT/expected.json.tmp" "$OUT/expected.json"
echo ">>> built ${#BENCHES[@]} C benchmarks into $OUT"
