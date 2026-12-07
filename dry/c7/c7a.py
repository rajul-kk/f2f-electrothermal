"""C7a (dry, no bars): c6's frontside / backside heat-path result with a second and third solver.

    python -B c7a.py run <workdir> <out.json>               container: direct solves, every stack x workload x solver
    python -B c7a.py compare <out.json> <c6.json> <cmp.json> host: ratios per solver, gaps, and PACT against c6's R

c6 (dry/c6, record 2026-11-20_c6_v3) used PACT only: R built from one PACT solve per tile, then the loop and the
margin on R. Here every one of c6's 15 stacks (`c6.stacks`) gets one direct solve per workload (`c6.dyn_tiles`,
uniform and hotspot, no leakage) in PACT, 3D-ICE and HotSpot, through OpenTSense's runners in c6's own package and
image. Reported: peak rise per stack, workload and solver; the backside / frontside peak-rise ratio per solver at
matching k_beol (c6's headline 1.085-1.366 x uniform, 1.504-2.895 x hotspot); pairwise solver gaps; and PACT's
direct peak against c6's R-based `peak_rise_no_leak_k` (same solver, so a check of this script, not of physics).
A solver that fails on a stack is recorded, not retried (A16). The margin itself needs R per solver (1024 solves per
stack) and is not re-done here.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "c6"))
import c6  # noqa: E402

SOLVERS = ("pact", "ice", "hotspot")


def solver_safe(st):
    """c6's stack with '.' in material names replaced by 'p': 3D-ICE's .stk grammar rejects a '.' in a name
    (`beol_0.6` stopped every 3D-ICE solve in run v1). Values are unchanged."""
    ren = {m: m.replace(".", "p") for m in st["materials"]}
    return {**st, "materials": {ren[m]: v for m, v in st["materials"].items()},
            "layers": [{**l, "material": ren[l["material"]]} for l in st["layers"]]}


def run(workdir, out):
    import yaml
    from opentsense.stack import model
    from opentsense.thermal import run as tr
    fn = {"pact": tr.run_pact, "ice": tr.run_3dice, "hotspot": tr.run_hotspot}
    res = {"cases": [], "errors": []}
    for name, st in c6.stacks().items():
        wd = Path(workdir) / name
        wd.mkdir(parents=True, exist_ok=True)
        (wd / "stack.yaml").write_text(yaml.safe_dump(solver_safe(st), sort_keys=False), encoding="utf-8")
        stack = model.load(str(wd / "stack.yaml"))
        for wl in c6.WORKLOADS:
            P = c6.dyn_tiles(wl).reshape(c6.GRID, c6.GRID)
            for s in SOLVERS:
                try:
                    T = fn[s](stack, {"die": P}, str(wd / f"{wl}_{s}"))["die"]
                except Exception as e:  # noqa: BLE001 (A16: one solver's failure does not void the others)
                    res["errors"].append({"stack": name, "workload": wl, "solver": s, "error": f"{type(e).__name__}: {e}"})
                    continue
                if not np.isfinite(T).all() or T.max() <= c6.AMB_K:
                    res["errors"].append({"stack": name, "workload": wl, "solver": s,
                                          "error": "non-finite field or no positive rise under positive power"})
                    continue
                res["cases"].append({"stack": name, "workload": wl, "solver": s,
                                     "peak_rise_k": float(T.max()) - c6.AMB_K, "mean_rise_k": float(T.mean()) - c6.AMB_K})
                print(name, wl, s, f"{res['cases'][-1]['peak_rise_k']:.4f}", flush=True)
            c6.write_json(res, out)
    res["complete"] = True
    c6.write_json(res, out)


def compare(out, c6_json, cmp_path):
    res, ref = c6.read_json(out), c6.read_json(c6_json)
    if not res.get("complete"):
        raise SystemExit(f"{out}: incomplete run")
    peak = {(c["stack"], c["workload"], c["solver"]): c["peak_rise_k"] for c in res["cases"]}
    # c6 has one case per Vt; its no-leakage peak does not depend on Vt
    ref_peak = {(c["stack"], c["workload"]): c["peak_rise_no_leak_k"] for c in ref["cases"]}
    doc = {"ratios": [], "pairwise_rel_gap": {}, "pact_vs_c6_max_abs_k": None, "errors": res["errors"]}
    for (st, wl, s), v in peak.items():
        if st.startswith("bs_") and s in SOLVERS:
            f = peak.get((c6.fs_of(st), wl, s))
            if f is not None:
                doc["ratios"].append({"stack": st, "workload": wl, "solver": s, "bs_over_fs": v / f})
    for wl in c6.WORKLOADS:
        for i, a in enumerate(SOLVERS):
            for b in SOLVERS[i + 1:]:
                gaps = [abs(peak[(st, wl, a)] - peak[(st, wl, b)]) / max(peak[(st, wl, a)], peak[(st, wl, b)])
                        for st in c6.stacks() if (st, wl, a) in peak and (st, wl, b) in peak]
                doc["pairwise_rel_gap"][f"{wl}/{a}-{b}"] = max(gaps) if gaps else None
    diffs = [abs(peak[(st, wl, "pact")] - v) for (st, wl), v in ref_peak.items() if (st, wl, "pact") in peak]
    doc["pact_vs_c6_max_abs_k"] = max(diffs) if diffs else None
    for wl in c6.WORKLOADS:
        for s in SOLVERS:
            r = [x["bs_over_fs"] for x in doc["ratios"] if x["workload"] == wl and x["solver"] == s]
            doc[f"range/{wl}/{s}"] = [min(r), max(r)] if r else None
    c6.write_json(doc, cmp_path)
    print(json.dumps({k: v for k, v in doc.items() if k != "ratios"}, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3])
    else:
        compare(sys.argv[2], sys.argv[3], sys.argv[4])
