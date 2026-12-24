"""Static what-if: swap cells with timing slack to ASAP7's highest-threshold (SRAM) masters and recompute s*.

Same layout and tiers (D1's M3D Ibex). Per instance: worst pin slack from OpenSTA on the timing stage, leakage from
the D1 power run's per-instance report. A swapped instance's leakage scales by its master's SRAM/RVT leakage ratio
and its delay by the SRAM/RVT delay ratio (set_timing_derate, TT 25 C libraries; same model as a12's LVT what-if).
Arms per slack guard G: every cell with slack >= G; the same cells inside the top quarter of tiles by z (the margin's
left-Perron sensitivity); and as many cells chosen by own leakage instead of z.
Usage: python -B gates/m3d_part/vt_margin.py <timing stage> <power run dir> <vt lib dir> <operator dir> <out dir>
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import runaway

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "gates/a12/vt"), str(HERE.parents[1] / "gates/rq6")]
from gradient_check import G92E, T_AMB
from heuristics import leak_model
from power import g3, rect_rows
from vt_whatif import lib_cells

from o3dt import sta
from o3dt.partition import plain

GUARDS_PS = (50.0, 100.0)
Z_TOP = 0.25
N = 16
SLOW = 1.10  # the layout's upper-tier cell-delay scale (D1 m3d_slow)

SLACK_BODY = """\
puts "P control [sta::find_clk_min_period [sta::find_clock core_clock] 0]"
foreach c [get_cells *] {
  set s INF
  foreach p [get_pins -of_objects $c] {
    set v [get_property $p slack_max]
    if {[string is double -strict $v] && ($s eq "INF" || $v < $s)} { set s $v }
  }
  puts "SL [get_full_name $c] $s"
}
"""
DER_PROC = "proc der {f cells} { foreach e {-early -late} { set_timing_derate -cell_delay $e $f $cells } }\n"


def upper_tcl(upper):
    """Tcl preamble: `der` (cell-delay derate, early and late), the upper tier derated SLOW, a propagated clock."""
    return DER_PROC + f"der {SLOW:.6f} [get_cells {{{' '.join(sorted(upper))}}}]\nset_propagated_clock [all_clocks]\n"


def slack_of(text, names):
    """{name as the rows spell it (escaped): worst pin slack in ps} from SLACK_BODY's log, which prints names plain."""
    sl = {m[1]: float(m[2]) for m in re.finditer(r"^SL (\S+) (\S+)$", text, re.MULTILINE) if m[2] != "INF"}
    return {n: sl[plain(n)] for n in names if plain(n) in sl}


def base_of(master):
    """RVT base of a tiered master: NAND2x1_ASAP7_75t_R_upper -> NAND2x1_ASAP7_75t."""
    base = master.rsplit("_", 1)[0]
    if not base.endswith("_R"):
        raise ValueError(f"not an RVT master: {master}")
    return base[:-2]


def ratios(lib_dir):
    """{RVT base: (SRAM/RVT delay ratio, SRAM/RVT leakage ratio)} from the TT libraries."""
    cells = lib_cells(sorted(Path(lib_dir).glob("*_TT_*.lib*")))
    return {n[:-2]: (cells[n[:-2] + "_SRAM"][0] / d, cells[n[:-2] + "_SRAM"][1] / lk)
            for n, (d, lk) in cells.items() if n.endswith("_R") and n[:-2] + "_SRAM" in cells and lk > 0}


def derate_tcl(arms, masters, rat):
    """Tcl that prints the clock period with each arm's swapped cells derated on top of the tier's, then resets them."""
    out = []
    for name, cells in arms.items():
        groups, resets = {}, {}
        for c in cells:
            t = SLOW if masters[c].endswith("_upper") else 1.0
            groups.setdefault(rat[base_of(masters[c])][0] * t, []).append(c)
            resets.setdefault(t, []).append(c)
        for f, cs in groups.items():
            out.append(f"der {f:.6f} [get_cells {{{' '.join(cs)}}}]")
        out.append(f'puts "P {name} [sta::find_clk_min_period [sta::find_clock core_clock] 0]"')
        for f, cs in resets.items():
            out.append(f"der {f:.6f} [get_cells {{{' '.join(cs)}}}]")
    return "\n".join(out) + "\n"


def run_sta(stage, out, tag, body):
    return run_tcl(stage, out, tag, sta.render(sta.vectorless_activity(), body))


def run_tcl(stage, out, tag, tcl):
    """Run a full Tcl script on the stage; (log, {name: period in ps} from its `P <name> <s>` lines)."""
    (out / f"{tag}.tcl").write_text(tcl, encoding="utf-8", newline="\n")
    text, _, _ = sta.docker_runner(stage, out / f"{tag}.tcl", out, timeout_s=3600, mem="2g")
    (out / f"{tag}.log").write_text(text, encoding="utf-8", newline="\n")
    if sta.END_MARKER not in text:
        raise RuntimeError(f"{tag}: STA did not finish, see {out / f'{tag}.log'}")
    return text, {m[1]: float(m[2]) * 1e12 for m in re.finditer(r"^P (\S+) (\S+)$", text, re.MULTILINE)}  # s to ps


def tile_of(row):
    """Index into the 2 x 16 x 16 margin vector of the tile holding the cell's centre."""
    x, y, w, h = row["rect_um"]
    p = g3.dry_stack.PAD_UM / N
    i, j = min(N - 1, int((y + h / 2) / p)), min(N - 1, int((x + w / 2) / p))
    return (row["tier"] == "upper") * N * N + i * N + j


def anchor_after(joined, swapped, masters, rat):
    """Leakage anchor vector after scaling the swapped instances' leakage, binned as the power run binned it."""
    rows = []
    for r in joined:
        if r["name"] in swapped:
            k = rat[base_of(masters[r["name"]])][1]
            pw = dict(r["power_W"], leakage=r["power_W"]["leakage"] * k)
            pw["total"] = pw["internal"] + pw["switching"] + pw["leakage"]
            r = dict(r, power_W=pw)
        rows.append(r)
    maps, _ = g3.bin_tier_power_maps(rows, n=g3.BIN_GRID)
    return np.concatenate([maps[t]["leakage"].reshape(N, 2, N, 2).sum(axis=(1, 3)).ravel() for t in ("bottom", "upper")])


def main(stage, power_dir, lib_dir, op_dir, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    log = (Path(power_dir) / "sta.log").read_text(encoding="utf-8")
    joined, _ = g3.join_power_to_tiers(g3.parse_power_report(log, is_vcd=False)[0], rect_rows(log))
    masters = dict(re.findall(r"^RECT (\S+) (\S+) ", log, re.MULTILINE))
    rat = ratios(lib_dir)
    upper = {r["name"] for r in joined if r["tier"] == "upper"}
    text, periods = run_sta(stage, out, "slack", upper_tcl(upper) + SLACK_BODY)
    slack = slack_of(text, (r["name"] for r in joined))
    cells = {r["name"]: r for r in joined if r["name"] in slack and base_of(masters[r["name"]]) in rat}

    r_mat, _, op_meta = load_operator_verified(op_dir)
    r_op, mk_for = runaway.operator(r_mat), leak_model(load_leak_curve(G92E)[1])
    dyn, anchor, _, p_meta = load_power_verified(power_dir)
    b, o, _, z, _, _ = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)
    s0 = b["s_star"]
    w = z * mk_for(np.ones(len(dyn)))(1.0).tiles(o.T)
    hot = set(np.argsort(-w, kind="stable")[:round(Z_TOP * len(w))])

    arms = {}
    for g in GUARDS_PS:
        ok = [c for c in cells if slack[c] >= g]
        zc = [c for c in ok if tile_of(cells[c]) in hot]
        arms[f"all_g{g:g}"] = ok
        arms[f"z_g{g:g}"] = zc
        arms[f"leak_g{g:g}"] = sorted(ok, key=lambda c: -cells[c]["power_W"]["leakage"])[:len(zc)]
    _, p_arm = run_sta(stage, out, "derate", upper_tcl(upper) + derate_tcl(arms, masters, rat))
    p0 = periods["control"]
    rows = []
    for name, sw in arms.items():
        an = anchor_after(joined, set(sw), masters, rat)
        nb = dp.boundary(r_op, dyn, mk_for(an), T_AMB)[0]  # gains can pass rebracket's 1.5x window
        rows.append({"arm": name, "swapped": len(sw), "period_ps": p_arm[name], "period_change_ps": p_arm[name] - p0,
                     "leak_W": float(an.sum()), "s_star": nb["s_star"], "s_ratio": nb["s_star"] / s0,
                     "certified": dp.certified(nb)})
        print(json.dumps(rows[-1]), flush=True)
    doc = {"t_amb_K": T_AMB, "guards_ps": GUARDS_PS, "z_top": Z_TOP, "cells": len(joined), "swappable": len(cells),
           "control_period_ps": p0, "leak_W": float(anchor.sum()), "s_star": s0, "certified": dp.certified(b),
           "operator_sha256": op_meta["R_sha256"], "power_sha256": p_meta["power_sha256"], "rows": rows,
           "complete": True}
    (out / "vt_margin.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:6])
