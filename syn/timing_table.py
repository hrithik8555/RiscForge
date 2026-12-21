"""timing_table.py - combine clock speed with CPI into actual runtime.

CPI alone says nothing about speed and Fmax alone says nothing either;
what matters is time per instruction = CPI / Fmax. This reads every
syn/build/<core>_m<words>/summary.json (from run_timing.sh) and the C
suite CPI from tools/benchmarks/_bin/cpi_<core>.json (from make cpi),
and prints one row per configuration.

The spread columns use the slowest and fastest placement seeds, so a
difference between two rows that is smaller than their spreads should
be read as "no real difference".

Writes syn/build/timing.json as well.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "syn" / "build"
BIN = ROOT / "tools" / "benchmarks" / "_bin"


def main():
    rows = []
    for summ in sorted(BUILD.glob("*_m*/summary.json")):
        s = json.loads(summ.read_text())
        core, words = summ.parent.name.rsplit("_m", 1)
        cpi_file = BIN / f"cpi_{core}.json"
        if not cpi_file.exists():
            raise SystemExit(f"missing {cpi_file}; run `make cpi` first")
        cpi = json.loads(cpi_file.read_text())["c_total"]["cpi"]
        ns_med = 1000.0 * cpi / s["fmax_median"]
        ns_best = 1000.0 * cpi / s["fmax_max"]
        ns_worst = 1000.0 * cpi / s["fmax_min"]
        rows.append({
            "core": core, "mem_words": int(words), "cpi": cpi,
            "fmax_min": s["fmax_min"], "fmax_median": s["fmax_median"],
            "fmax_max": s["fmax_max"],
            "ns_per_instr": ns_med, "ns_best": ns_best, "ns_worst": ns_worst,
            "luts": s["utilization"].get("TRELLIS_COMB", 0),
            "ffs": s["utilization"].get("TRELLIS_FF", 0),
            "bram": s["utilization"].get("DP16KD", 0),
            "critical_path": " -> ".join(s["critical_path"]["modules"]),
        })

    rows.sort(key=lambda r: (r["mem_words"], r["core"]))
    print("| memory | core | CPI (C suite) | Fmax MHz, median (min-max) | ns/instr, median (range) | LUTs | FFs | BRAM |")
    print("|---|---|---:|---|---|---:|---:|---:|")
    for r in rows:
        print(f"| {r['mem_words']} words | {r['core']} | {r['cpi']:.3f} | "
              f"{r['fmax_median']:.1f} ({r['fmax_min']:.1f}-{r['fmax_max']:.1f}) | "
              f"{r['ns_per_instr']:.1f} ({r['ns_best']:.1f}-{r['ns_worst']:.1f}) | "
              f"{r['luts']} | {r['ffs']} | {r['bram']} |")
    print()
    for r in rows:
        print(f"critical path, {r['core']} at {r['mem_words']} words: {r['critical_path']}")
    (BUILD / "timing.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
