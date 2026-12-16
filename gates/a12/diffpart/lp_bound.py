"""a12-diffpart-timing (dry, no bar): how much cell area can tpu put on a 1.10x slower tier at a given recovery?

A tier assignment with a timing term, solved exactly as a mixed-integer program: z_i in {0, 1} puts cell i on the
slow tier, every known path p must meet the target period P_t, and the slow area is maximised:

    max sum_i a_i z_i   s.t.   780 - s_p + 0.10 sum_{i in p} d_i z_i + c sum_{(i,j) on p} |z_i - z_j| <= P_t

(s_p: the path's slack with every cell fast; d_i: cell i's arc delay on p; c: the cost of one tier crossing). Cells
on no known path go on the slow tier. A continuous relaxation would split cells half and half to dodge c, so z is
integer. Each assignment is checked by static timing on the same layout (M2m's what-if): the paths that run worst
under it are added and the program is solved again (cutting planes) until the check meets the target or the rounds
run out. The check derates cells only: placement and wiring stay fixed, so crossings appear in the model (c) but
not in the check. The solver's dual bound is an upper bound on the slow area under the model.

    python -B gates/a12/diffpart/lp_bound.py OUT_DIR [--targets ...] [--crossing-ps 0 21 43] [--rounds 3]
"""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, milp

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "m2" / "m2m" / "dry"))
# shortcut: G4c's STA runner is reached through M2m's census module by path; promote gates/g4c/sta_ir.py into o3dt
# when a second new caller needs it (docs/architecture.md, step 5)
import cone_census as cc  # noqa: E402

si = cc.si
STAGE = ROOT / "gates/m2/m2n/dry/runs/tt-v2/stage_1p10"
CENSUS = ROOT / "gates/m2/m2m/dry/runs/census_v1/dry_1p10/census.log"   # upper tier derated 1.10
DF = 1.10
CLOCK_PS = 780.0
P_BASE = 1040.50      # same stage, no derate (M2m whatif.json "nominal")
P_DERATE = 1142.58    # same stage, upper derated (M2n tt_periods.json p_derate_rerun_ps)
TOTAL_AREA = 5495.158  # Liberty cell area of the whole design (M2m runs/pe_rows_v1 SPLIT lines)
LIB_CELL = re.compile(r"^\s*cell\s*\(\s*\"?([\w]+)\"?\s*\)\s*\{(.*?)^\s*area\s*:\s*([\d.]+)", re.M | re.S)

VERIFY_TCL = """\
set_propagated_clock [all_clocks]
set fast [dict create]
foreach n {%(fast)s} { dict set fast $n 1 }
set s {}; set f {}; set a_s 0.0; set a_f 0.0
foreach c [get_cells *] {
  set a [get_property [get_lib_cells -of_objects $c] area]
  if {[dict exists $fast [get_full_name $c]]} { lappend f $c; set a_f [expr {$a_f + $a}] } else { lappend s $c; set a_s [expr {$a_s + $a}] }
}
puts "SPLIT slow_cells=[llength $s] fast_cells=[llength $f] slow_area=$a_s fast_area=$a_f"
foreach e {-early -late} {
  set_timing_derate -cell_delay $e %(fb)g $f
  set_timing_derate -cell_check $e %(fb)g $f
  set_timing_derate -cell_delay $e %(df)g $s
  set_timing_derate -cell_check $e %(df)g $s
}%(override)s
puts "== TIMING"
report_worst_slack -max -digits 4
report_tns -digits 4
report_clock_min_period
puts "== PATHS"
report_checks -path_delay max -group_path_count %(n)d -endpoint_path_count 2 -digits 3
puts "== PATHS END"
"""
_SPLIT = re.compile(r"^SPLIT slow_cells=(\d+) fast_cells=(\d+) slow_area=(\S+) fast_area=(\S+)", re.M)


def lib_areas(libs):
    """{master: area um^2} from the stage's Liberty files."""
    out = {}
    for p in sorted(Path(libs).glob("*.lib")):
        for m in LIB_CELL.finditer(p.read_text(encoding="utf-8", errors="replace")):
            out[m[1]] = float(m[3])
    if not out:
        raise ValueError(f"no cell areas under {libs}")
    return out


def parse_paths(text, df_of):
    """[(slack with every cell fast, {inst: nominal arc delay}, {inst: master})] from a report_checks section;
    df_of(inst, master) is the cell-delay factor the report ran with."""
    if "== PATHS\n" not in text or "== PATHS END" not in text:
        raise ValueError("path report missing or truncated")
    body = text.split("== PATHS\n", 1)[1].split("== PATHS END", 1)[0]
    out = []
    for chunk in body.split("Startpoint:")[1:]:
        m = cc._SLACK.search(chunk)
        if not m:
            raise ValueError("path without a slack line")
        delays, masters, slack = {}, {}, float(m[1])
        capture = None
        for line in chunk[:chunk.index("data arrival time")].splitlines():
            row = si._PATH_ROW.match(line)
            if not row or row[4] in ("in", "out"):
                continue
            inst, pin = row[3].rsplit("/", 1)
            if pin not in si._OUT_PINS:          # input pins and wires carry no cell-delay derate
                capture = (inst, row[4])
                continue
            capture = None
            f = df_of(inst, row[4])
            nominal = float(row[1]) / f
            slack += float(row[1]) - nominal      # undo the derate this report applied
            delays[inst] = delays.get(inst, 0.0) + nominal
            masters[inst] = row[4]
        if capture:                               # the capturing flip-flop: no delay here, but its tier sets a crossing
            delays.setdefault(capture[0], 0.0)
            masters.setdefault(*capture)
        out.append((slack, delays, masters))
    return out


def solve(paths, areas_of, target, crossing_ps, time_limit_s=600):
    """MILP for one target recovery: ({inst: 0 or 1}, best on-path slow area found, proven upper bound on it), or
    None if a path misses the target with every cell fast. Each tier change between consecutive cells of a path
    costs crossing_ps on that path (x_e >= |z_i - z_j|, so a crossing is paid only where the tiers differ)."""
    p_t = P_DERATE - target * (P_DERATE - P_BASE)
    if any(CLOCK_PS - slack > p_t + 1e-9 for slack, _, _ in paths):
        return None
    cells = sorted({i for _, d, _ in paths for i in d})
    col = {c: k for k, c in enumerate(cells)}
    edges = sorted({tuple(sorted(e)) for _, d, _ in paths for e in zip(list(d), list(d)[1:])})
    ecol = {e: len(cells) + k for k, e in enumerate(edges)}
    nv = len(cells) + len(edges)
    rows, cols, vals, ub = [], [], [], []
    for slack, delays, _ in paths:
        r = len(ub)
        for inst, d in delays.items():
            rows.append(r), cols.append(col[inst]), vals.append((DF - 1.0) * d)
        for e in zip(list(delays), list(delays)[1:]):
            rows.append(r), cols.append(ecol[tuple(sorted(e))]), vals.append(crossing_ps)
        ub.append(p_t - (CLOCK_PS - slack))
    for (i, j), k in ecol.items():            # z_i - z_j - x <= 0 and z_j - z_i - x <= 0
        for a, b in ((i, j), (j, i)):
            r = len(ub)
            rows += [r, r, r]
            cols += [col[a], col[b], k]
            vals += [1.0, -1.0, -1.0]
            ub.append(0.0)
    a_ub = sparse.csr_matrix((vals, (rows, cols)), shape=(len(ub), nv))
    area = np.array([areas_of[c] for c in cells])
    cost = np.concatenate([-area, np.zeros(len(edges))])
    integ = np.concatenate([np.ones(len(cells)), np.zeros(len(edges))])
    res = milp(cost, constraints=LinearConstraint(a_ub, -np.inf, np.array(ub)), integrality=integ,
               bounds=Bounds(0, 1), options={"time_limit": time_limit_s, "disp": False})
    if res.x is None:
        raise RuntimeError(f"MILP found no assignment: {res.message}")
    z = {c: round(v) for c, v in zip(cells, res.x[:len(cells)])}
    return z, float(area @ res.x[:len(cells)]), float(-res.mip_dual_bound)


def verify(out_dir, fast, n_paths, df=DF, fb=1.0, override=None):
    """Static timing with `fast` cells derated by fb (nominal by default) and every other cell by df, then each
    instance in `override` ({inst: factor}) by its own factor: (period, slow share, paths text)."""
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    names = " ".join("{" + n + "}" for n in sorted(fast))
    ov = "".join(f"\nforeach e {{-early -late}} {{ set_timing_derate -cell_delay $e {f:g} [get_cells {{{i}}}]; "
                 f"set_timing_derate -cell_check $e {f:g} [get_cells {{{i}}}] }}"
                 for i, f in sorted((override or {}).items()))
    tcl = d / "verify.tcl"
    tcl.write_text(si.render(si.vectorless_activity(), VERIFY_TCL % {"fast": names, "df": df, "fb": fb, "n": n_paths,
                                                                     "override": ov}),
                   encoding="utf-8", newline="\n")
    text, wall, peak = si.docker_runner(STAGE, tcl, d, timeout_s=3600)
    (d / "verify.log").write_text(text, encoding="utf-8", newline="\n")
    parsed, m = si.parse_log(text), _SPLIT.search(text)
    if not parsed["end_marker"] or parsed["errors"] or not m:
        raise SystemExit(f"{d}: incomplete STA run: {parsed['errors'][:3]}")
    a_s, a_f = float(m[3]), float(m[4])
    return parsed["timing"]["period_min_ps"], a_s / (a_s + a_f), text, {"wall_s": wall, "peak_bytes": peak}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--targets", type=float, nargs="+", default=[0.25, 0.5, 0.75, 1.0])
    ap.add_argument("--crossing-ps", type=float, nargs="+", default=[0.0, 21.0, 43.0],
                    help="cost of one tier crossing on a path; 21: M2e's split buffers and crossing wires per "
                         "crossing, 43: one split-buffer pair (gates/m2/m2e/record/2026-11-29_diag)")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--paths", type=int, default=500, help="worst paths added per check (cutting planes)")
    ap.add_argument("--time-limit", type=float, default=300, help="seconds per MILP")
    a = ap.parse_args(argv)
    lib_area = lib_areas(STAGE / "libs")
    census = parse_paths(CENSUS.read_text(encoding="utf-8"), lambda inst, master: DF if master.endswith("_upper") else 1.0)
    results = []
    for c in a.crossing_ps:
        pool = list(census)
        for target in a.targets:
            rows = []
            for rnd in range(a.rounds):
                masters = {i: m for _, _, ms in pool for i, m in ms.items()}
                onpath = sum(lib_area[m] for m in masters.values())
                sol = solve(pool, {i: lib_area[m] for i, m in masters.items()}, target, c, a.time_limit)
                if sol is None:
                    rows.append({"round": rnd, "paths": len(pool), "feasible": False})
                    break
                z, slow_onpath, bound_onpath = sol
                fast = {i for i, v in z.items() if v == 0}
                period, share, text, cost = verify(a.out / f"c{c:g}_t{target:g}_r{rnd}", fast, a.paths)
                recovery = (P_DERATE - period) / (P_DERATE - P_BASE)
                rows.append({"round": rnd, "paths": len(pool), "feasible": True, "fast_cells": len(fast),
                             "model_slow_share": (TOTAL_AREA - onpath + slow_onpath) / TOTAL_AREA,
                             "model_slow_share_bound": (TOTAL_AREA - onpath + bound_onpath) / TOTAL_AREA,
                             "checked_period_ps": period, "checked_recovery": recovery,
                             "checked_slow_share": share, **cost})
                print(json.dumps({"crossing_ps": c, "target": target, **rows[-1]}), flush=True)
                if recovery >= target - 0.01:
                    break
                pool += parse_paths(text, lambda inst, master: 1.0 if inst in fast else DF)
            results.append({"crossing_ps": c, "target": target, "rounds": rows})
    doc = {"stage": str(STAGE.relative_to(ROOT)), "df": DF, "p_base_ps": P_BASE, "p_derate_ps": P_DERATE,
           "total_area_um2": TOTAL_AREA, "census": str(CENSUS.relative_to(ROOT)), "results": results}
    (a.out / "lp_bound.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
