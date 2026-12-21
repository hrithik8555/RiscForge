"""summarize.py - condense the nextpnr reports for one core.

Reads report_<seed>.json from a run directory and prints:
  - Fmax for every placement seed, plus min / median / max. The seeds
    are the noise floor: if two designs differ by less than the spread
    across seeds, the difference is not real.
  - utilization (LUTs/carry, flip-flops, block RAM)
  - the worst path of the median seed, condensed to the sequence of
    modules it passes through, with logic vs routing delay.

Writes summary.json next to the reports for the timing table.

Usage: python3 summarize.py <core> <run_dir>
"""

import json
import re
import statistics
import sys
from pathlib import Path

# suffixes nextpnr/yosys glue onto net and cell names after mapping
_TECH = re.compile(r"(_LUT4|_L6MUX21|_PFUMX|_TRELLIS|_CCU2C|_DOA|_DOB|\$).*")


def module_of(cell):
    name = re.sub(r"^u_core\.", "", cell)
    if name.startswith("$nextpnr"):
        return None                       # placer-inserted carry glue
    first = name.split(".")[0]
    return _TECH.sub("", first) or first


def condense(path):
    mods = []
    for seg in path:
        if seg["type"] == "routing":
            continue
        m = module_of(seg["from"]["cell"])
        if m and (not mods or mods[-1] != m):
            mods.append(m)
    end = module_of(path[-1]["to"]["cell"])
    if end and mods[-1] != end:
        mods.append(end)
    logic = sum(s["delay"] for s in path if s["type"] != "routing")
    route = sum(s["delay"] for s in path if s["type"] == "routing")
    return mods, logic, route


def main(core, run_dir):
    run_dir = Path(run_dir)
    runs = {}
    for rep in sorted(run_dir.glob("report_*.json")):
        seed = int(rep.stem.split("_")[1])
        r = json.loads(rep.read_text())
        fmax = next(iter(r["fmax"].values()))["achieved"]
        runs[seed] = (fmax, r)

    fmaxes = sorted(f for f, _ in runs.values())
    median = statistics.median(fmaxes)
    # report on the seed closest to the median
    med_seed = min(runs, key=lambda s: abs(runs[s][0] - median))
    rep = runs[med_seed][1]
    util = {k: v["used"] for k, v in rep["utilization"].items() if v["used"]}
    mods, logic, route = condense(rep["critical_paths"][0]["path"])

    print(f"{core}: Fmax over {len(fmaxes)} seeds: "
          f"min {fmaxes[0]:.2f}  median {median:.2f}  max {fmaxes[-1]:.2f} MHz")
    print(f"  per seed: " + ", ".join(f"{s}:{runs[s][0]:.2f}" for s in sorted(runs)))
    print(f"  utilization: LUT/carry {util.get('TRELLIS_COMB', 0)}, "
          f"FF {util.get('TRELLIS_FF', 0)}, block RAM {util.get('DP16KD', 0)}")
    print(f"  critical path (seed {med_seed}): {logic:.1f} ns logic + {route:.1f} ns routing")
    print(f"    " + " -> ".join(mods))

    summary = {
        "core": core,
        "fmax_mhz": {str(s): runs[s][0] for s in sorted(runs)},
        "fmax_min": fmaxes[0], "fmax_median": median, "fmax_max": fmaxes[-1],
        "utilization": util,
        "critical_path": {"seed": med_seed, "modules": mods,
                          "logic_ns": logic, "routing_ns": route},
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
