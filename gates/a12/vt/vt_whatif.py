"""Static what-if: does swapping slow-tier cells to ASAP7's low-threshold (LVT) masters win back tpu's 1.10x
upper-tier loss, and at what leakage? Same layout, no tier moves (M2n's unswapped stage, lp_bound's STA).

A swapped instance keeps its tier derate (1.10) times its master's LVT/RVT delay ratio (mean of all cell_rise and
cell_fall table entries, TT 25 C, ORFS's shipped libraries). Arms: all upper cells, and upper cells on the paths
within W ps of the worst, grown over rounds as the worst paths move.

    python -B gates/a12/vt/vt_whatif.py <LVT lib dir> <out dir>      (writes vt_whatif.json)
"""
import argparse
import gzip
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "gates/a12/diffpart")]
import lp_bound as lb  # noqa: E402
import lp_cut  # noqa: E402

TIERS_LOG = ROOT / "gates/a12/diffpart/runs/cut_v4/paths/tiers/dump.log"   # every instance's master on M2n's stage
CELL_BLOCK = re.compile(r"^\s*cell\s*\(\s*\"?(\w+)\"?\s*\)\s*\{", re.M)
DELAY = re.compile(r"cell_(?:rise|fall)\s*\([^)]*\)\s*\{.*?values\s*\((.*?)\);", re.S)
LEAK = re.compile(r"leakage_power\s*\(\s*\)\s*\{[^}]*?value\s*:\s*([-\d.eE+]+)", re.S)
NUM = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")
WINDOWS_PS = (25, 50, 100)
ROUNDS = 4
N_PATHS = 2000


def lib_cells(paths):
    """{cell: (mean delay table entry ps, mean leakage over states pW)} for every cell in the Liberty files."""
    out = {}
    for p in paths:
        text = (gzip.open(p, "rt") if p.suffix == ".gz" else open(p)).read()
        starts = [(m.start(), m[1]) for m in CELL_BLOCK.finditer(text)] + [(len(text), None)]
        for (a, name), (b, _) in zip(starts, starts[1:]):
            body = text[a:b]
            d = [float(x) for v in DELAY.findall(body) for x in NUM.findall(v)]
            lk = [float(x) for x in LEAK.findall(body)]
            if d:
                out[name] = (sum(d) / len(d), sum(lk) / len(lk) if lk else 0.0)
    return out


def lvt_of(master):
    """ORFS LVT master name of a tiered RVT master: NAND2x1_ASAP7_75t_R_upper -> NAND2x1_ASAP7_75t_L."""
    base = master.rsplit("_", 1)[0]
    if not base.endswith("_R"):
        raise ValueError(f"not an RVT master: {master}")
    return base[:-2] + "_L"


def reported(text):
    """[(slack as reported, with every derate and clock term, {instances on the path})] from a verify run."""
    slacks = [float(m[1]) for m in (lb.cc._SLACK.search(c) for c in
                                    text.split("== PATHS\n", 1)[1].split("== PATHS END", 1)[0].split("Startpoint:")[1:])]
    paths = lb.parse_paths(text, lambda inst, m: 1.0)   # instance sets only; its slack is not used
    if len(slacks) != len(paths):
        raise ValueError("path report and parsed paths differ in count")
    return [(s, set(d)) for s, (_, d, _) in zip(slacks, paths)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lvt_dir", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args(argv)
    masters = dict(re.findall(r"^CELL (\S+) (\S+)$", TIERS_LOG.read_text(), re.M))
    tiers = {n: int(t == "upper") for n, t in lp_cut.CELL.findall(TIERS_LOG.read_text())}
    rvt = lib_cells(sorted((lb.STAGE / "libs").glob("*.upper.lib")))
    lvt = lib_cells(sorted(a.lvt_dir.glob("*.lib*")))
    upper = {i for i, t in tiers.items() if t}
    fast = {i for i, t in tiers.items() if not t}

    def ratio(i):
        r, lv = rvt[masters[i]], lvt[lvt_of(masters[i])]
        return lv[0] / r[0], lv[1] - r[1]

    def check(tag, swapped):
        ov = {i: lb.DF * ratio(i)[0] for i in swapped}
        period, _, text, cost = lb.verify(a.out / tag, fast, N_PATHS, override=ov)
        extra_pw = sum(ratio(i)[1] for i in swapped)
        row = {"arm": tag, "swapped": len(swapped), "period_ps": period,
               "recovery": (lb.P_DERATE - period) / (lb.P_DERATE - lb.P_BASE), "extra_leakage_uW": extra_pw * 1e-6,
               "upper_rvt_leakage_uW": sum(rvt[masters[i]][1] for i in upper) * 1e-6, **cost}
        print(json.dumps(row), flush=True)
        return row, text

    control, control_text = check("control", set())
    rows = [control, check("all_upper", upper)[0]]
    for w in WINDOWS_PS:
        swapped, text = set(), control_text
        for rnd in range(ROUNDS):
            paths = reported(text)
            worst = min(s for s, _ in paths)
            new = {i for s, insts in paths if s <= worst + w for i in insts if i in upper} - swapped
            if not new:
                break
            swapped |= new
            row, text = check(f"w{w}_r{rnd}", swapped)
            rows.append(dict(row, window_ps=w, round=rnd))
    ratios = sorted(ratio(i)[0] for i in upper)
    doc = {"stage": lb.STAGE.relative_to(ROOT).as_posix(), "df": lb.DF, "p_base_ps": lb.P_BASE,
           "p_derate_ps": lb.P_DERATE, "upper_cells": len(upper),
           "lvt_rvt_delay_ratio_upper": {"min": ratios[0], "median": ratios[len(ratios) // 2], "max": ratios[-1]},
           "rows": rows}
    (a.out / "vt_whatif.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
