"""qualify_pkg.py - make the RTL readable by Yosys 0.33, for synthesis only.

Yosys 0.33 (what Ubuntu 24.04 ships) has no support for `import` at all:
not in a module header, not in a module body, not at file scope. It does
accept fully qualified names like `riscv_pkg::ALU_ADD`. Rewriting the
real RTL that way would make it much harder to read for the sake of one
old tool, so instead this script writes a synthesis copy:

  - every `import riscv_pkg::*;` line is dropped
  - every package identifier (typedef names, enum members, localparams,
    collected by reading riscv_pkg.sv) becomes `riscv_pkg::NAME`

The checked-in RTL is untouched and Verilator never sees the copy. The
shortcut: this is a word-boundary text substitution, not a parser. It is
safe here because package names are distinctive (uppercase enum members,
`_e` / `_t` type names) and nothing else in the RTL reuses them; a name
inside a comment also gets qualified, which is harmless.

Usage: python3 qualify_pkg.py <out_dir> <pkg.sv> <file.sv>...
Prints the rewritten paths, package first.
"""

import re
import sys
from pathlib import Path

PKG = "riscv_pkg"


def package_names(pkg_text):
    names = set()
    # typedef ... name;   (enums and structs)
    names.update(re.findall(r"}\s*(\w+)\s*;", pkg_text))
    # enum members: NAME = value inside an enum body
    for body in re.findall(r"enum[^{]*\{(.*?)\}", pkg_text, re.S):
        names.update(re.findall(r"\b([A-Z][A-Z0-9_]*)\s*=", body))
    # localparams
    names.update(re.findall(r"localparam\s+(?:[\w\[\]:\s]+?\s)?(\w+)\s*=", pkg_text))
    return names


def qualify(text, names):
    text = re.sub(r"^\s*import\s+riscv_pkg::\*\s*;\s*\n", "", text, flags=re.M)
    pattern = re.compile(r"(?<![\w.:])(" + "|".join(sorted(names, key=len, reverse=True)) + r")\b")
    text = pattern.sub(PKG + r"::\1", text)
    # Yosys 0.33 also rejects casts to a package type, e.g.
    # riscv_pkg::opcode_e'(inst[6:0]). In synthesis an enum is just a bit
    # vector of the same width, so dropping the cast changes nothing.
    return re.sub(PKG + r"::\w+'\(", "(", text)


def main(argv):
    out_dir, pkg_file, files = Path(argv[1]), Path(argv[2]), [Path(f) for f in argv[3:]]
    out_dir.mkdir(parents=True, exist_ok=True)
    names = package_names(pkg_file.read_text())
    pkg_out = out_dir / pkg_file.name
    pkg_out.write_text(pkg_file.read_text())
    print(pkg_out)
    for f in files:
        dst = out_dir / f.name
        dst.write_text(qualify(f.read_text(), names))
        print(dst)


if __name__ == "__main__":
    main(sys.argv)
