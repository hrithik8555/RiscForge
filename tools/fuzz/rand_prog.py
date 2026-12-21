"""rand_prog.py - random RV32I program generator for differential testing.

The hand-written tests only cover the hazard cases I thought of. This
generates random straight-line-ish programs that are dense in exactly
the things a pipeline gets wrong: back-to-back dependencies on a small
register pool, loads feeding the next instruction, stores, branches and
jumps in the middle of all that, and writes to x0. Each program is run
on the RTL and on the reference emulator, and the register file plus a
data-memory window are compared.

Constraints, so every program terminates and never traps:
  - Branches and jumps only go forward (1 to 3 ops ahead), so there are
    no loops and no way to run off the end.
  - Loads and stores always use x31 as the base, which holds the data
    window address and is never a destination. Offsets are aligned to
    the access size, so no misaligned traps.
  - JALR targets come from `la x30, label`; x30 is reserved for that.
  - The data window (0x800, 256 bytes) sits above the program, so
    stores never hit code (the emulator has one unified memory).

Self-checking hazard templates. Plain random ops turned out to be weak
at one thing: a wrong value forwarded into a branch compare only shows
up through a 1-bit taken/not-taken outcome, and comparing a small
address against a random 32-bit register gives the same outcome either
way. I proved this with planted bugs: a broken JAL-link forward into the
ID compare survived 300 random programs. So the generator also emits
short snippets where the correct answer makes a `bne` fall through and
a wrong forwarded value makes it jump, which sends execution down a
different random path and shows up in the final state:
  - jal link into the ID compare (auipc+addi computes the expected link)
  - load data into the ID compare (store a value, load it back, compare)
  - ALU result into the ID compare, one from MEM and one through the
    branch-operand stall

What it does NOT generate: backward branches (no loops), FENCE, ECALL
in the middle, or anything outside RV32I. Loops are covered by the
directed and benchmark programs.
"""

import random

DATA_BASE = 0x800          # data window, above any generated program
DATA_BYTES = 256
POOL = [0, 1, 2, 3, 4, 5, 6, 7, 8]   # small pool -> lots of dependencies

R_OPS = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and"]
I_OPS = ["addi", "slti", "sltiu", "xori", "ori", "andi"]
SHIFT_IMM = ["slli", "srli", "srai"]
BRANCHES = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
LOADS = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}
STORES = {"sb": 1, "sh": 2, "sw": 4}

# rough mix, in weights
MIX = [
    ("rr", 25), ("ri", 22), ("shift", 8), ("upper", 5),
    ("load", 14), ("store", 10), ("branch", 10), ("jal", 3), ("jalr", 3),
    ("check", 6),
]


def _reg(rng, allow_x0=True):
    # x0 shows up about one time in nine; writes to it must be dropped
    pool = POOL if allow_x0 else POOL[1:]
    return f"x{rng.choice(pool)}"


def _aligned_offset(rng, size):
    return rng.randrange(0, DATA_BYTES, size)


def _check_template(rng, i, tgt):
    """One self-checking hazard snippet. Correct hardware falls through
    the final bne; a wrong forwarded value jumps to L{tgt}."""
    a, b, c = rng.sample(POOL[1:], 3)
    kind = rng.choice(["jal_link", "load_data", "alu_into_branch"])
    if kind == "jal_link":
        # expected link = address of the jal + 4 = auipc address + 12.
        # The jal skips one instruction on purpose: if it jumped to the
        # very next instruction, the jump target (the JAL's ALU result)
        # would equal the link, and a bug that forwards the wrong one of
        # the two would be invisible. I found that the hard way.
        return [
            f"auipc x{b}, 0",
            f"addi x{b}, x{b}, 12",
            f"jal x{a}, T{i}",
            "nop",
            f"T{i}:",
            f"bne x{a}, x{b}, L{tgt}",
        ]
    if kind == "load_data":
        off = _aligned_offset(rng, 4)
        # one op between the load and the bne puts the load in MEM while
        # the bne is in ID: the MEM-to-ID forward of load data
        return [
            f"sw x{b}, {off}(x31)",
            f"lw x{a}, {off}(x31)",
            "nop",
            f"bne x{a}, x{b}, L{tgt}",
        ]
    imm = rng.randint(-2048, 2047)
    # x{a} reaches the bne from MEM, x{c} from EX (branch-operand stall)
    return [
        f"addi x{a}, x{b}, {imm}",
        f"addi x{c}, x{b}, {imm}",
        f"bne x{a}, x{c}, L{tgt}",
    ]


def gen_program(seed, n_ops=60):
    """Return assembly source for one random program."""
    rng = random.Random(seed)
    kinds = [k for k, _ in MIX]
    weights = [w for _, w in MIX]

    ops = []          # each entry is a list of asm lines
    targets = set()   # op indices that need a label in front

    for i in range(n_ops):
        kind = rng.choices(kinds, weights)[0]
        if kind == "rr":
            ops.append([f"{rng.choice(R_OPS)} {_reg(rng)}, {_reg(rng)}, {_reg(rng)}"])
        elif kind == "ri":
            ops.append([f"{rng.choice(I_OPS)} {_reg(rng)}, {_reg(rng)}, {rng.randint(-2048, 2047)}"])
        elif kind == "shift":
            ops.append([f"{rng.choice(SHIFT_IMM)} {_reg(rng)}, {_reg(rng)}, {rng.randint(0, 31)}"])
        elif kind == "upper":
            op = rng.choice(["lui", "auipc"])
            ops.append([f"{op} {_reg(rng)}, {rng.randint(0, 0xFFFFF)}"])
        elif kind == "load":
            op = rng.choice(list(LOADS))
            off = _aligned_offset(rng, LOADS[op])
            ops.append([f"{op} {_reg(rng)}, {off}(x31)"])
        elif kind == "store":
            op = rng.choice(list(STORES))
            off = _aligned_offset(rng, STORES[op])
            ops.append([f"{op} {_reg(rng)}, {off}(x31)"])
        else:
            tgt = min(i + rng.randint(1, 3), n_ops)
            targets.add(tgt)
            if kind == "check":
                ops.append(_check_template(rng, i, tgt))
            elif kind == "branch":
                ops.append([f"{rng.choice(BRANCHES)} {_reg(rng)}, {_reg(rng)}, L{tgt}"])
            elif kind == "jal":
                ops.append([f"jal {_reg(rng)}, L{tgt}"])
            else:  # jalr through x30
                ops.append([f"la x30, L{tgt}", f"jalr {_reg(rng)}, 0(x30)"])

    lines = [f"li x31, {DATA_BASE}"]
    # seed the register pool with random values so the data is interesting
    for r in POOL[1:]:
        lines.append(f"li x{r}, {rng.randint(-(1 << 31), (1 << 31) - 1)}")
    for i, op in enumerate(ops):
        if i in targets:
            lines.append(f"L{i}:")
        lines.extend(op)
    if n_ops in targets:
        lines.append(f"L{n_ops}:")
    lines.append("ecall")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(gen_program(1))
