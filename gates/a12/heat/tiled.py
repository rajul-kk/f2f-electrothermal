"""a12-heat-tiled step 4: does heat change which tpu tier assignment is best on a tiled array?

Each tile is one tpu (run_tiled.sh operators) running a G72 workload, with each tier's power taken from the
layout's share (tier_shares.py). Tier temperatures give delay factors (o3dt.derate, 1 at 25 C) on top of the upper
tier's 1.10. Period per layout: static timing on M2n's derated stage with that layout's tiers (lp_bound.verify).
A linear model from three timing runs per layout finds the worst tile, and one exact run there gives the hot
period. Heat matters if the ranking by period flips against 25 C, or one layout's period moves against another's
by more than M2n's noise floor.

    python -B gates/a12/heat/tiled.py <run_tiled.sh out dir> <shares.json> <out dir> [power scale] [upper K]
    (writes tiled.json)
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "gates/a12/diffpart"), str(ROOT)]
import lp_bound as lb  # noqa: E402
import lp_cut  # noqa: E402
import tier_shares as ts  # noqa: E402
from o3dt import derate  # noqa: E402
from f2fet.margin import load_operator_verified  # noqa: E402  (tools/ on PYTHONPATH)

TIERS_LOG = ROOT / "gates/a12/diffpart/runs/cut_v4/paths/tiers/dump.log"
STEP = 0.02           # factor step for the linear model
N_PATHS = 10
NOISE = 18.1 / 1049.24
AMBIENT_C = 25.0


def scenarios(n):
    """{name: n x n array of G72 workload names}; the hot block is the centre quarter, invariant to transposition."""
    hot = np.full((n, n), "W3", dtype=object)
    hot[n // 4: 3 * n // 4, n // 4: 3 * n // 4] = "W1"
    return {"all_W1": np.full((n, n), "W1", dtype=object), "all_def": np.full((n, n), "def", dtype=object),
            "W1_block_in_W3": hot}


def fast_sets(tiers):
    """{layout: bottom-tier cells in STA spelling}: partition cells by the layout's label, the flow's own cells
    (buffers TritonPart never saw) by their tier in the layout, as lp_cut does."""
    out = {}
    for lay, (path, sha, inv) in ts.LAYOUTS.items():
        lab = ts.labels(path, sha, inv)
        out[lay] = {raw for raw, t in tiers.items() if (lab[ts.name(raw)] == 0 if ts.name(raw) in lab else t == 0)}
    return out


def main(ops_dir, shares_path, out, scale=1.0, up_offset_K=0.0):
    """scale multiplies every tile's power; up_offset_K is added to the upper tier's temperatures (device
    self-heating above the tile on an oxide-isolated top tier)."""
    out = Path(out)
    scale, up_offset_K = float(scale), float(up_offset_K)
    shares = json.loads(Path(shares_path).read_text())["layouts"]
    tiers = {n: int(t == "upper") for n, t in lp_cut.CELL.findall(TIERS_LOG.read_text())}
    fast = fast_sets(tiers)
    table = derate.curve()

    def period(lay, fb, fu, tag):
        return lb.verify(out / f"sta_{lay}_{tag}", fast[lay], N_PATHS, df=lb.DF * fu, fb=fb)[0]

    model = {}
    for lay in fast:
        p0 = period(lay, 1.0, 1.0, "25C")
        model[lay] = {"p25": p0, "dp_dfb": (period(lay, 1 + STEP, 1.0, "fb") - p0) / STEP,
                      "dp_dfu": (period(lay, 1.0, 1 + STEP, "fu") - p0) / STEP}
    res = {"noise_fraction": NOISE, "power_scale": scale, "up_offset_K": up_offset_K, "model": model, "cases": {}}
    for op in sorted(Path(ops_dir).glob("op_*")):
        stack = Path(ops_dir) / op.name.replace("op_", "stack_", 1)
        sha = json.loads((stack / "stack_meta.json").read_text())["stack_sha256"]
        r, n, _ = load_operator_verified(op, expected_stack_sha=sha)
        for scen, grid in scenarios(n).items():
            case = {}
            for lay, m in model.items():
                w = shares[lay]["workloads"]
                p = np.concatenate([np.array([w[k]["bottom_W"] for k in grid.ravel()]),
                                    np.array([w[k]["upper_W"] for k in grid.ravel()])])
                t = AMBIENT_C + r @ (scale * p)
                t[n * n:] += up_offset_K
                fb = np.array([derate.delay_factor(x, table) for x in t[:n * n]])
                fu = np.array([derate.delay_factor(x, table) for x in t[n * n:]])
                lin = m["p25"] + m["dp_dfb"] * (fb - 1) + m["dp_dfu"] * (fu - 1)
                k = int(np.argmax(lin))
                hot = period(lay, float(fb[k]), float(fu[k]), f"{op.name}_{scen}")
                case[lay] = {"worst_tile": k, "bot_C": float(t[k]), "up_C": float(t[n * n + k]),
                             "peak_C": float(t.max()), "fb": float(fb[k]), "fu": float(fu[k]),
                             "p_linear": float(lin[k]), "p_hot": hot, "heat_shift": hot / m["p25"] - 1}
            rank25 = sorted(model, key=lambda x: model[x]["p25"])
            rank_hot = sorted(case, key=lambda x: case[x]["p_hot"])
            shifts = [c["heat_shift"] for c in case.values()]
            res["cases"][f"{op.name}/{scen}"] = {
                "layouts": case, "rank_25C": rank25, "rank_hot": rank_hot,
                "rank_flips": rank25 != rank_hot, "max_shift_gap": max(shifts) - min(shifts),
                "heat_matters": rank25 != rank_hot or max(shifts) - min(shifts) > NOISE}
    (out / "tiled.json").write_text(json.dumps(res, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:6])
