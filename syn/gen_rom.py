"""gen_rom.py - random contents for the instruction ROM in synthesis.

Yosys needs the instruction memory to hold something, otherwise it
reads as undefined and the entire core gets optimized away behind it.
I fill it with random 32-bit words (fixed seed, so runs are repeatable)
rather than a real program, because a real program would let the tool
simplify the decoder for opcodes that never appear and flatter the
timing. Random words hit every opcode, legal and illegal.

Usage: python3 gen_rom.py [words] > imem_syn.hex
"""

import random
import sys

words = int(sys.argv[1]) if len(sys.argv) > 1 else 64
rng = random.Random(0xC0FFEE)
for _ in range(words):
    print(f"{rng.getrandbits(32):08x}")
