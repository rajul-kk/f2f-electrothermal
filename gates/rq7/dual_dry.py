"""RQ1 x RQ6 dry: each mapping's peak tile rise per tier at nominal power, beside its certified s*, for an
array_map.py or tpu_mix.py run (no bar).
Usage: python -B gates/rq7/dual_dry.py <a12 probe run dir> <run json> <out.json> [tpu power dir (tpu_mix runs)]
"""
import json
import sys

import numpy as np
from opentsense.thermal import runaway

import array_map as am
import pairing_sweep as ps
from f2fet.margin import load_leak_curve, load_operator_verified


def mappings(st):
    """(label, order, s*) for every scored mapping: random, rules, guided ends."""
    out = [(f"random{k}", r["order"], r["s_star"] if r["certified"] else None) for k, r in enumerate(st["random_rows"])]
    out += [(k, r["order"], r["s_star"] if r["certified"] else None) for k, r in st["rule_rows"].items()]
    out += [(f"guided_{g['start']}", g["order"], g["path"][-1] if g["certified"] and g["path"] else None)
            for g in st["greedy_rows"]]
    return out


def peaks(r_op, order, cores, curve, t_amb):
    """(bottom, upper) peak tile rise in K at s = 1, leakage at temperature; None if it does not settle."""
    dyn, an = am.assemble(order, cores)
    o = runaway.classify(r_op, dyn, am._mk(an, curve)(1.0), t_amb)
    if o.status != "converged":
        return None
    rise = o.T - t_amb
    return float(rise[: len(rise) // 2].max()), float(rise[len(rise) // 2:].max())


def summary(rows):
    """Random mappings' rank correlation of s* with peak rise (hotter tier), and where the best-s* and the
    lowest-peak mapping land; mappings without a certified s* or a settled peak are left out and counted."""
    from scipy.stats import spearmanr
    ok = [dict(r, peak=max(r["bottom_peak_rise_K"], r["upper_peak_rise_K"])) for r in rows
          if r["s_star"] is not None and r["upper_peak_rise_K"] is not None]
    rnd = [r for r in ok if r["mapping"].startswith("random")]
    peak = np.array([r["peak"] for r in rnd])
    best, cool = max(ok, key=lambda r: r["s_star"]), min(ok, key=lambda r: r["peak"])
    return {"left_out": len(rows) - len(ok), "random_n": len(rnd),
            "spearman_s_star_peak": float(spearmanr([r["s_star"] for r in rnd], peak)[0]),
            "random_peak_K": {"min": float(peak.min()), "median": float(np.median(peak)), "max": float(peak.max())},
            "best_s_star": {"mapping": best["mapping"], "s_star": best["s_star"], "peak_K": best["peak"],
                            "random_cooler_share": float((peak < best["peak"]).mean())},
            "lowest_peak": {"mapping": cool["mapping"], "s_star": cool["s_star"], "peak_K": cool["peak"]}}


def main(argv):
    probe, run, out = argv[:3]
    doc = json.load(open(run, encoding="utf-8"))
    if len(argv) > 3:
        import tpu_mix
        ibex_maps = ps.core_maps
        ps.core_maps = lambda w: {**ibex_maps(w), **tpu_mix.tpu_maps(argv[3])}
    _, curve, curve_sha = load_leak_curve(ps.G92E)
    if curve_sha != doc["leak_curve_sha256"]:
        raise SystemExit("leakage curve differs from the run's")
    maps = ps.core_maps(doc["window"])
    cores = {p: (am.core_map(v[0], doc["power_scale"]), am.core_map(v[1], doc["power_scale"])) for p, v in maps.items()}
    cores["gated"] = (np.zeros_like(cores["idle"][0]), cores["idle"][1])
    res = {"run": run, "window": doc["window"], "filler": doc["filler"], "t_amb_K": doc["t_amb_K"], "stacks": {}}
    for stack, op_dir in ps.op_dirs(probe, int(doc["die_side_um"])).items():
        R, _, info = load_operator_verified(op_dir)
        if info["R_sha256"] != doc["stacks"][stack]["operator_sha256"]:
            raise SystemExit(f"{stack}: operator differs from the run's")
        r_op = runaway.operator(R)
        rows = []
        for label, order, s in mappings(doc["stacks"][stack]):
            p = peaks(r_op, order, cores, curve, doc["t_amb_K"])
            rows.append({"mapping": label, "s_star": s, "bottom_peak_rise_K": p and p[0], "upper_peak_rise_K": p and p[1]})
        res["stacks"][stack] = {"summary": summary(rows), "rows": rows}
        print(stack, json.dumps(res["stacks"][stack]["summary"]), flush=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
