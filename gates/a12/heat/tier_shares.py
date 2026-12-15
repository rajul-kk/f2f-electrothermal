"""a12-heat-tiled step 2: each layout's power per tier for each G72 tpu workload.

Our netlist's vectorless power per cell (tier_power.tcl) gives the pattern; G72's real-activity totals per category
set the level: sequential and combinational cells are scaled to G72's category totals, and G72's clock power (our
netlist has no clock tree yet) is split between tiers by flip-flop count. Layouts: TritonPart's split (base), its
inverse (swap, M2g's move), and lp_cut's split (a12). Label 0 is the bottom tier.

    python -B gates/a12/heat/tier_shares.py <tier_power out dir> <G72 run power dir>   (prints JSON)
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PART_DIR = ROOT / "gates/a12/diffpart/runs"
NETLIST = PART_DIR / "part_in/results/asap7_3D/tpu/openroad/2_2_floorplan_io.v"
LAYOUTS = {   # file, sha256 (gates/a12/diffpart/README.md), invert
    "base": (PART_DIR / "part_in/results/asap7_3D/tpu/openroad/partition.txt",
             "8829d29a", False),
    "swap": (PART_DIR / "part_in/results/asap7_3D/tpu/openroad/partition.txt", "8829d29a", True),
    "a12": (PART_DIR / "partition_a12.txt", "9a58257f", False),
}
WORKLOADS = ("def", "W1", "W2", "W3")    # G72 tpu reports: default activity, dense, NN-like, idle
SEQ = re.compile(r"DFF|DHL|DLL|ICG|SDF|ASYNC")
INST = re.compile(r"^\s*(\w+_ASAP7_75t_\w+)\s+(\\\S+|\w+)\s*\(", re.M)
ROW = re.compile(r"^\s*(\S+)\s+(\S+)\s+(\S+)\s+([0-9.eE+-]+)\s+(\S+)\s*$", re.M)
CAT = re.compile(r"^(Sequential|Combinational|Clock|Total)\s+\S+\s+\S+\s+\S+\s+([0-9.eE+-]+)", re.M)


def name(s):
    """One spelling for a Verilog escaped name (leading backslash) and an STA one (backslash before brackets)."""
    return (s[1:] if s.startswith("\\") else s).replace("\\[", "[").replace("\\]", "]")


def report(text):
    """(category totals in W, {instance: W}) from an OpenSTA report_power -instances log."""
    cats = {k: float(v) for k, v in CAT.findall(text)}
    inst = {}
    for m in ROW.finditer(text):
        try:
            float(m[1])
        except ValueError:
            continue
        inst[name(m[5])] = float(m[4])
    return cats, inst


def labels(path, sha, invert):
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if not got.startswith(sha):
        raise SystemExit(f"{path}: sha256 {got[:8]}, expected {sha}")
    out = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2:
            out[name(parts[0])] = 1 - int(parts[1]) if invert else int(parts[1])
    return out


def main(power_dir, g72_dir):
    ours_cats, ours = report((Path(power_dir) / "power.txt").read_text())
    masters = {name(i): m for m, i in INST.findall(NETLIST.read_text())}
    if set(ours) != set(masters):
        raise SystemExit(f"power report and netlist differ: {len(set(ours) ^ set(masters))} names")
    seq = {i for i, m in masters.items() if SEQ.search(m)}
    p_seq = sum(ours[i] for i in seq)
    p_comb = sum(p for i, p in ours.items() if i not in seq)
    # the classification must reproduce OpenSTA's category totals; its instance powers sum slightly below them
    # (up to 0.03% in G72, OpenTSense gates/g72/README.md), so the check is relative
    if abs(p_seq / ours_cats["Sequential"] - 1) > 1e-4 or abs(p_comb / ours_cats["Combinational"] - 1) > 1e-4:
        raise SystemExit(f"category split {p_seq}/{p_comb} vs report {ours_cats}")
    g72 = {w: report((Path(g72_dir) / f"tpu_{w}.txt").read_text())[0] for w in WORKLOADS}
    res = {"cells": len(ours), "flops": len(seq), "ours_W": ours_cats, "g72_W": g72, "layouts": {}}
    for lay, (path, sha, inv) in LAYOUTS.items():
        lab = labels(path, sha, inv)
        missing = set(ours) - set(lab)
        if missing:
            raise SystemExit(f"{lay}: {len(missing)} cells without a label")
        bot = lambda cells: sum(ours[i] for i in cells if lab[i] == 0)  # noqa: E731
        seq_b, comb_b = bot(seq), bot(set(ours) - seq)
        ff_b = sum(1 for i in seq if lab[i] == 0) / len(seq)
        rows = {}
        for w, c in g72.items():
            pb = c["Sequential"] * seq_b / p_seq + c["Combinational"] * comb_b / p_comb + c["Clock"] * ff_b
            rows[w] = {"bottom_W": pb, "upper_W": c["Total"] - pb, "bottom_share": pb / c["Total"]}
        res["layouts"][lay] = {"flop_bottom_share": ff_b, "workloads": rows}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
