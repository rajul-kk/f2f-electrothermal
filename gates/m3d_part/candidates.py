"""m3d-partition-margin step 3: z-guided candidate partitions for Pin-3D, from D1's partition.

Tile positions are ranked by RQ6's full-swap rule (the margin's left-Perron vector z at D1's boundary); at the top K%
of positions every partitioned cell changes tier, except cells whose worst pin slack is within G of the design's
worst. G is the smallest guard whose static period (OpenSTA, every cell on the upper tier after the moves derated 1.10) stays
within MAX_DP_PS of D1's (same derate, no moves). Writes partition_k<K>.txt (label 0 = upper tier, as on D1) and the predicted s*.
Usage: python -B gates/m3d_part/candidates.py <timing stage> <power run dir> <D1 partition.txt> <operator dir> <out dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import runaway

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "gates/rq6")]
from gradient_check import G92E, T_AMB, rules
from heuristics import leak_model
from power import g3, rect_rows
from vt_margin import (
    DER_PROC,
    SLACK_BODY,
    SLOW,
    N,
    run_sta,
    slack_of,
    tile_of,
    upper_tcl,
)

FRACS = (0.05, 0.10, 0.25)
GUARDS_PS = (10.0, 25.0, 50.0, 100.0, 200.0)
MAX_DP_PS = 2.0


def moved_cells(rows, labels, positions, slack, worst, guard):
    """Partitioned cells in the chosen tile positions (either tier) whose slack clears worst + guard."""
    pos = {int(p) for p in positions}
    return {r["name"] for r in rows if r["name"] in labels and tile_of(r) % (N * N) in pos
            and slack.get(r["name"], np.inf) >= worst + guard}


def flip_tiers(rows, moved):
    return [dict(r, tier={"upper": "bottom", "bottom": "upper"}[r["tier"]]) if r["name"] in moved else r for r in rows]


def maps_of(rows):
    """(dyn, leak) margin vectors from joined rows, binned as the power run binned them."""
    maps, _ = g3.bin_tier_power_maps(rows, n=g3.BIN_GRID)
    vec = lambda m: np.concatenate([m[t].reshape(N, 2, N, 2).sum(axis=(1, 3)).ravel() for t in ("bottom", "upper")])
    return (vec({t: maps[t]["internal"] + maps[t]["switching"] for t in maps}),
            vec({t: maps[t]["leakage"] for t in maps}))


def derate_tcl(arms, tier):
    """Tcl printing the period per arm with every cell on the upper tier after the arm's moves derated, reset after."""
    out = [DER_PROC + "set_propagated_clock [all_clocks]"]
    for name, moved in arms.items():
        up = " ".join(sorted(c for c, t in tier.items() if (t == "upper") != (c in moved)))
        out += [f"der {SLOW:.6f} [get_cells {{{up}}}]",
                f'puts "P {name} [sta::find_clk_min_period [sta::find_clock core_clock] 0]"',
                f"der 1.0 [get_cells {{{up}}}]"]
    return "\n".join(out) + "\n"


def main(stage, power_dir, part_path, op_dir, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    log = (Path(power_dir) / "sta.log").read_text(encoding="utf-8")
    rows, _ = g3.join_power_to_tiers(g3.parse_power_report(log, is_vcd=False)[0], rect_rows(log))
    tier = {r["name"]: r["tier"] for r in rows}
    labels = dict(ln.split()[:2] for ln in Path(part_path).read_text().splitlines() if ln.strip())
    bad = [n for n, t in tier.items() if n in labels and labels[n] != {"upper": "0", "bottom": "1"}[t]]
    if bad:
        raise ValueError(f"{len(bad)} cells break D1's label-to-tier map, e.g. {bad[:3]}")
    text, _ = run_sta(stage, out, "slack", upper_tcl({n for n, t in tier.items() if t == "upper"}) + SLACK_BODY)
    slack = slack_of(text, tier)
    worst = min(slack.values())

    r_mat, _, op_meta = load_operator_verified(op_dir)
    r_op, mk_for = runaway.operator(r_mat), leak_model(load_leak_curve(G92E)[1])
    dyn, anchor, _, p_meta = load_power_verified(power_dir)
    b, o, _, z, _, _ = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)
    s0, m = b["s_star"], len(dyn) // 2
    order = rules(z, mk_for(np.ones(len(dyn)))(1.0).tiles(o.T), s0, dyn, anchor, o.T, m, np.random.default_rng(0))["best"]
    d0, a0 = maps_of(rows)
    if not (np.allclose(d0, dyn, rtol=1e-9, atol=1e-15) and np.allclose(a0, anchor, rtol=1e-9, atol=1e-15)):
        raise ValueError("re-binned rows do not reproduce the power run's maps")

    arms = {"control": set()} | {f"k{f:g}_g{g:g}": moved_cells(rows, labels, order[:max(1, round(f * m))], slack, worst, g)
            for f in FRACS for g in GUARDS_PS}
    _, p_arm = run_sta(stage, out, "derate", derate_tcl(arms, tier))
    p0, cands = p_arm["control"], []
    for f in FRACS:
        name = next((n for n in (f"k{f:g}_g{g:g}" for g in GUARDS_PS) if p_arm[n] - p0 <= MAX_DP_PS), None)
        if name is None:
            cands.append({"frac": f, "error": f"no guard keeps the period within {MAX_DP_PS} ps"})
            continue
        mv = arms[name]
        nd, na = maps_of(flip_tiers(rows, mv))
        nb = dp.rebracket(r_op, nd, mk_for(na), T_AMB, s0)
        part = out / f"partition_k{f:g}.txt"
        part.write_text("".join(f"{n}  {('1' if v == '0' else '0') if n in mv else v}  \n" for n, v in labels.items()),
                        encoding="utf-8", newline="\n")
        cands.append({"frac": f, "arm": name, "moved": len(mv), "up": sum(tier[c] == "bottom" for c in mv),
                      "period_change_ps": p_arm[name] - p0, "s_star_pred": nb["s_star"], "s_ratio_pred": nb["s_star"] / s0,
                      "certified": dp.certified(nb), "partition": part.name})
        print(json.dumps(cands[-1]), flush=True)
    doc = {"t_amb_K": T_AMB, "fracs": FRACS, "guards_ps": GUARDS_PS, "max_dp_ps": MAX_DP_PS, "control_period_ps": p0,
           "worst_slack_ps": worst, "s_star": s0, "operator_sha256": op_meta["R_sha256"],
           "power_sha256": p_meta["power_sha256"], "arm_periods_ps": p_arm, "candidates": cands, "complete": True}
    (out / "candidates.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:6])
