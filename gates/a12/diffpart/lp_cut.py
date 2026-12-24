"""a12-diffpart-flow (dry, no bar): the shortest tpu period a tier assignment reaches with its net cut capped.

lp_bound's split recovered 0.906 statically but cut 15,357 nets (TritonPart: 423), so this program keeps the cut in:
every cell starts at TritonPart's label (M2n dry 1.10x arm; 1 = upper = slow), the cells on known paths (and with
--neighbours their net neighbours) are free, and

    min T   s.t.   780 - s_p + 0.10 sum_{i in p} d_i z_i + c sum_{(i,j) on p} |z_i - z_j| <= T     (each known path)
                   sum_n (hi_n - lo_n) <= cap,  hi_n >= z_i >= lo_n for i on net n                 (cut, ports on 0)
                   bottom area share within TritonPart's +- BAL_TOL

Cells the partition does not know (buffers added later) keep their layout tier, or with --free-buffers take either. Each solution is checked by
static timing as in lp_bound (the 2,000 worst paths under it are added, cutting planes).

    python -B gates/a12/diffpart/lp_cut.py OUT_DIR PARTITION_TXT NETLIST_V LEF_DIR [--caps 846 2115] [--rounds 4]
"""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import sparse


sys.path.insert(0, str(Path(__file__).resolve().parent))
import lp_bound as lb  # noqa: E402

sys.path.insert(0, str(lb.ROOT))
from o3dt import partition as P  # noqa: E402

BAL_TOL = 0.01
DUMP_TCL = 'foreach c [get_cells *] { puts "CELL [get_full_name $c] [get_property [get_lib_cells -of_objects $c] name]" }\n'
CELL = re.compile(r"^CELL (\S+) \S+_(bottom|upper)$", re.M)


def layout_tiers(out_dir):
    """{cell: 1 if upper else 0} for every cell of the derated tpu layout, read once by STA."""
    d = Path(out_dir) / "tiers"
    d.mkdir(parents=True, exist_ok=True)
    tcl = d / "dump.tcl"
    tcl.write_text(lb.si.render(lb.si.vectorless_activity(), DUMP_TCL), encoding="utf-8", newline="\n")
    text, _, _ = lb.si.docker_runner(lb.STAGE, tcl, d, timeout_s=1800)
    (d / "dump.log").write_text(text, encoding="utf-8", newline="\n")
    tiers = {n: int(t == "upper") for n, t in CELL.findall(text)}
    if not tiers:
        raise SystemExit(f"{d}: no cells listed")
    return tiers


def solve(paths, labels, masters, nets, area, tiers, cap, crossing_ps, time_limit_s, neighbours=False,
          free_buffers=False, start=None, gain=None, lam=0.0, extra_free=()):
    """{partition cell: label} minimising the known paths' worst delay minus lam x the gain of cells moved upper
    (gain: {cell: s* change in % if it sits on the upper tier rather than the bottom}), or None if the MILP finds nothing."""
    on_path = {i for _, dl, _ in paths for i in dl}
    free = {i for i in on_path if i in masters} | (set(extra_free) & set(masters))
    if neighbours:
        free |= {v for vs in nets if vs & free for v in vs if v in masters}
    fixed = {i: int(labels[i]) for i in masters if i not in free}
    pathcells = on_path - set(masters)          # layout-only cells (repair buffers): layout tier unless free_buffers
    var = {c: k for k, c in enumerate(sorted(free | (on_path & set(masters)) | pathcells))}
    tracked = [vs for vs in nets if vs & free]
    fixed_cut = sum(1 for vs in nets if not vs & free and len({fixed.get(v, 0) for v in vs}) > 1)
    nz = len(var)
    hi0, lo0 = nz, nz + len(tracked)
    edges = sorted({tuple(sorted(e)) for _, dl, _ in paths for e in zip(list(dl), list(dl)[1:])})
    xe = lo0 + len(tracked)
    t_col = xe + len(edges)
    nv = t_col + 1
    lo_b, hi_b = np.zeros(nv), np.ones(nv)
    for c, k in var.items():
        if c in pathcells and not free_buffers:
            lo_b[k] = hi_b[k] = tiers[c]
        elif c not in free and c not in pathcells:
            lo_b[k] = hi_b[k] = fixed[c]
    rows, cols, vals, ub, lbv = [], [], [], [], []

    def row(entries, lo=-np.inf, hi=np.inf):
        r = len(ub)
        for c, v in entries:
            rows.append(r), cols.append(c), vals.append(v)
        lbv.append(lo), ub.append(hi)

    for n, vs in enumerate(tracked):
        for v in vs:
            if v in var:
                row([(var[v], 1.0), (hi0 + n, -1.0)], hi=0.0)        # z <= hi
                row([(lo0 + n, 1.0), (var[v], -1.0)], hi=0.0)        # lo <= z
            elif v in fixed or v not in masters:                    # a fixed cell, or a port (label 0)
                f = fixed.get(v, 0)
                lo_b[hi0 + n] = max(lo_b[hi0 + n], f)
                hi_b[lo0 + n] = min(hi_b[lo0 + n], f)
    row([(hi0 + n, 1.0) for n in range(len(tracked))] + [(lo0 + n, -1.0) for n in range(len(tracked))],
        hi=cap - fixed_cut)
    total = sum(area[masters[i]] for i in masters)
    share = sum(area[masters[i]] for i in masters if labels[i] == "0") / total
    fixed_bottom = sum(area[masters[i]] for i, f in fixed.items() if f == 0)
    free_area = sum(area[masters[i]] for i in free)
    # bottom area = fixed_bottom + free_area - sum a_i z_i
    row([(var[i], area[masters[i]]) for i in free], lo=fixed_bottom + free_area - (share + BAL_TOL) * total,
        hi=fixed_bottom + free_area - (share - BAL_TOL) * total)
    for k, (i, j) in enumerate(edges):
        row([(var[i], 1.0), (var[j], -1.0), (xe + k, -1.0)], hi=0.0)
        row([(var[j], 1.0), (var[i], -1.0), (xe + k, -1.0)], hi=0.0)
    ecol = {e: xe + k for k, e in enumerate(edges)}
    for slack, dl, _ in paths:
        entries = [(var[i], (lb.DF - 1.0) * d) for i, d in dl.items()]
        entries += [(ecol[tuple(sorted(e))], crossing_ps) for e in zip(list(dl), list(dl)[1:])]
        row(entries + [(t_col, -1.0)], hi=-(lb.CLOCK_PS - slack))
    hi_b[t_col] = np.inf
    a = sparse.csr_matrix((vals, (rows, cols)), shape=(len(ub), nv))
    cost = np.zeros(nv)
    cost[t_col] = 1.0
    for c, k in var.items():
        cost[k] = -lam * (gain or {}).get(c, 0.0)
    integ = np.zeros(nv)
    integ[:nz] = 1
    # the start: TritonPart's labels, with each net's hi/lo, each crossing and T at their values under them
    x0 = np.zeros(nv)
    s = start or labels                      # start: TritonPart, or the best split of an earlier round
    for c, k in var.items():
        x0[k] = lo_b[k] if lo_b[k] == hi_b[k] else int(s[c]) if c in s else tiers[c]
    for n, vs in enumerate(tracked):
        zs = [x0[var[v]] if v in var else fixed.get(v, 0) for v in vs]
        x0[hi0 + n], x0[lo0 + n] = max(zs), min(zs)
    for k, (i, j) in enumerate(edges):
        x0[xe + k] = abs(x0[var[i]] - x0[var[j]])
    n_p = len(paths)
    x0[t_col] = float((a[-n_p:, :t_col] @ x0[:t_col] - np.array(ub[-n_p:])).max())
    x, status, bound = milp_from(cost, a, lbv, ub, lo_b, hi_b, integ, x0, time_limit_s)
    if x is None:
        return None
    new = {i: str(round(x[var[i]])) for i in free | (pathcells if free_buffers else set())}
    return labels | new, {"free": len(free), "tracked_nets": len(tracked), "start_period_ps": float(x0[t_col]),
                          "model_period_ps": float(x[t_col]), "model_bound_ps": bound, "status": status}


def milp_from(cost, a, row_lo, row_hi, col_lo, col_hi, integ, start, time_limit_s):
    """(x or None, status, dual bound) from HiGHS started at a feasible point; scipy's milp takes no start."""
    # shortcut: scipy's private bundled HiGHS binding (scipy 1.15); move to the highspy package if scipy drops it
    from scipy.optimize._highspy import _core as h
    hs = h._Highs()
    big = hs.getInfinity()
    clip = lambda v: np.clip(np.asarray(v, dtype=float), -big, big)  # noqa: E731
    m = sparse.csc_matrix(a)
    lp = h.HighsLp()
    lp.num_col_, lp.num_row_ = m.shape[1], m.shape[0]
    lp.col_cost_, lp.col_lower_, lp.col_upper_ = cost, clip(col_lo), clip(col_hi)
    lp.row_lower_, lp.row_upper_ = clip(row_lo), clip(row_hi)
    mat = lp.a_matrix_
    mat.format_ = h.MatrixFormat.kColwise
    mat.num_col_, mat.num_row_ = m.shape[1], m.shape[0]
    mat.start_, mat.index_, mat.value_ = m.indptr, m.indices, m.data
    lp.a_matrix_ = mat
    lp.integrality_ = [h.HighsVarType.kInteger if v else h.HighsVarType.kContinuous for v in integ]
    hs.setOptionValue("output_flag", False)
    hs.setOptionValue("time_limit", float(time_limit_s))
    hs.passModel(lp)
    sol = h.HighsSolution()
    sol.col_value = list(start)
    sol.value_valid = True
    hs.setSolution(sol)
    hs.run()
    s, info = hs.getSolution(), hs.getInfo()
    if not s.value_valid:
        return None, hs.modelStatusToString(hs.getModelStatus()), None
    return np.array(s.col_value), hs.modelStatusToString(hs.getModelStatus()), float(info.mip_dual_bound)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("partition", type=Path)
    ap.add_argument("netlist", type=Path)
    ap.add_argument("lef_dir", type=Path)
    ap.add_argument("--caps", type=int, nargs="+", default=[846, 2115], help="cut caps (2x and 5x TritonPart's 423)")
    ap.add_argument("--crossing-ps", type=float, default=21.0)
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--paths", type=int, default=2000)
    ap.add_argument("--time-limit", type=float, default=300)
    ap.add_argument("--neighbours", action="store_true", help="free the net neighbours of path cells too")
    ap.add_argument("--free-buffers", action="store_true",
                    help="let layout-only cells (buffers added after partitioning) take either tier, as re-inserted buffers would")
    ap.add_argument("--gain", type=Path, help="JSON {cell: s* change in %% if upper rather than bottom} for a margin term")
    ap.add_argument("--lam", type=float, default=0.0, help="ps of period traded per %% of s* (with --gain)")
    ap.add_argument("--extra-free", type=Path, help="file of further cells to free, one name per line")
    a = ap.parse_args(argv)
    gain = json.loads(a.gain.read_text(encoding="utf-8")) if a.gain else None
    extra = a.extra_free.read_text(encoding="utf-8").split() if a.extra_free else ()
    parsed, labels = P.read_partition(a.partition.read_text(encoding="utf-8"))
    masters, nets, _ = P.read_netlist(a.netlist.read_text(encoding="utf-8"), labels)
    area = P.lef_areas(a.lef_dir)
    tiers = layout_tiers(a.out)
    base = {i: str(tiers[i]) for i in masters if i in tiers}
    if any(labels[i] != t for i, t in base.items()):
        raise SystemExit("partition labels disagree with the layout's tiers")
    census = lb.parse_paths(lb.CENSUS.read_text(encoding="utf-8"), lambda i, m: lb.DF if m.endswith("_upper") else 1.0)
    results = []
    for cap in a.caps:
        pool, rows, best = list(census), [], (np.inf, None)
        for rnd in range(a.rounds):
            sol = solve(pool, labels, masters, nets, area, tiers, cap, a.crossing_ps, a.time_limit, a.neighbours,
                        a.free_buffers, start=best[1], gain=gain, lam=a.lam, extra_free=extra)
            if sol is None:
                rows.append({"round": rnd, "paths": len(pool), "feasible": False})
                break
            new, info = sol
            st = P.stats(new, masters, nets, area)
            fast = {c for c, t in tiers.items() if (new[c] == "0" if c in new else t == 0)}
            period, share, text, cost = lb.verify(a.out / f"cap{cap}_r{rnd}", fast, a.paths)
            rows.append({"round": rnd, "paths": len(pool), "feasible": True, **info, "cut": st["cut"],
                         "ratio0": st["ratio0"], "moved": sum(new[i] != labels[i] for i in masters),
                         "checked_period_ps": period,
                         "checked_recovery": (lb.P_DERATE - period) / (lb.P_DERATE - lb.P_BASE),
                         "checked_slow_share": share, **cost})
            print(json.dumps({"cap": cap, **rows[-1]}), flush=True)
            if period < best[0]:
                best = (period, new)
            P.write(parsed, {i: new[i] for i in masters if new[i] != labels[i]}, a.out / f"cap{cap}_r{rnd}" / "partition.txt")
            pool += lb.parse_paths(text, lambda i, m: 1.0 if i in fast else lb.DF)
        results.append({"cap": cap, "rounds": rows})
    (a.out / "lp_cut.json").write_text(json.dumps({"crossing_ps": a.crossing_ps, "bal_tol": BAL_TOL,
                                                   "results": results}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
