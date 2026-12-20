"""RQ7 follow-up numbers from a sweep JSON: orientation effect, tier-order effect, and what each predictor adds beyond
total power (partial Spearman: both log s* and the log predictor taken as residuals of a fit on log total power; and
the rms of log s* with and without the predictor as a second regressor).
Usage: python -B gates/rq7/analyse.py <pairing.json>
"""
import json
import sys

import numpy as np
from scipy.stats import spearmanr


def analyse(pairs):
    by = {(r["stack"], r["orient"], r["bottom"], r["upper"]): r["s_star"] for r in pairs if r["certified"]}
    out = {}
    for stack in sorted({r["stack"] for r in pairs}):
        keys = [k for k in by if k[0] == stack and k[1] == "aligned"]
        orient = [abs(by[k] / by[(stack, "rot180", k[2], k[3])] - 1) for k in keys if (stack, "rot180", k[2], k[3]) in by]
        order = [abs(by[k] / by[(stack, "aligned", k[3], k[2])] - 1) for k in keys if (stack, "aligned", k[3], k[2]) in by]
        sel = [r for r in pairs if r["certified"] and r["stack"] == stack and r["orient"] == "aligned"]
        x, y = np.log([r["total_W"] for r in sel]), np.log([r["s_star"] for r in sel])
        slope, icpt = np.polyfit(x, y, 1)
        resid = y - (slope * x + icpt)
        doc = {"n": len(sel), "max_rel_change_rot180": max(orient), "max_rel_change_tier_swap": max(order),
               "loglog_slope_on_total": float(slope), "resid_rms": float(resid.std())}
        for k in ("overlap_W2", "column_max_W"):
            p = np.log([r[k] for r in sel])
            p_res = p - np.polyval(np.polyfit(x, p, 1), x)
            a = np.column_stack([x, p, np.ones_like(x)])
            both = y - a @ np.linalg.lstsq(a, y, rcond=None)[0]
            doc[f"partial_spearman_{k}"] = float(spearmanr(resid, p_res).statistic)
            doc[f"resid_rms_with_{k}"] = float(both.std())
        out[stack] = doc
    return out


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        print(json.dumps(analyse(json.load(f)["pairs"]), indent=1))
