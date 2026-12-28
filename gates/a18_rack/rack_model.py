"""a18 rack-model-dry: certified runaway stability (s*) and z-guided scheduling for liquid-cooled AI GPU racks.

Models direct-to-chip liquid-cooled GPU manifolds (16-GPU 4x4 and 72-GPU NVL72-class 18x4 series-parallel branches)
with turbulent cold-plate scaling (h ~ flow^0.8), downstream coolant advection (1/(m_dot*cp)), and G92e leakage(T).
Validates against analytical 1-D series coolant/junction rise, then compares z-guided, upstream, interleaved,
downstream, and random job schedules across CDU flow degradation (100%, 70%, 50%, 35%).
Usage: python -B gates/a18_rack/rack_model.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
T_IN_K = 318.15            # 45 C facility liquid inlet (Blackwell/Rubin warm-water loop)
R_CP_NOM = 0.028           # K/W cold-plate junction-to-coolant resistance at nominal flow
MCP_BRANCH_NOM = 260.0     # W/K branch heat capacity rate (~0.068 kg/s PG25 water-glycol, cp=3850 J/kg-K)
G_CHASSIS = 1e-4           # K/W weak shared-manifold conduction (keeps operator irreducible)
FLOW_SCALES = (1.0, 0.7, 0.5, 0.35)


def build_rack_R(n_branches, n_series, flow_scale=1.0, r_cp_nom=R_CP_NOM, mcp_nom=MCP_BRANCH_NOM, g_chassis=G_CHASSIS):
    """Build (N, N) thermal resistance matrix for a parallel-branch, series-cooled liquid manifold."""
    n = n_branches * n_series
    R = np.full((n, n), float(g_chassis), dtype=float)
    r_cp = r_cp_nom / (flow_scale ** 0.8)
    inv_mcp = 1.0 / (mcp_nom * flow_scale)
    for b in range(n_branches):
        for i in range(n_series):
            gi = b * n_series + i
            R[gi, gi] = r_cp + 0.5 * inv_mcp
            for j in range(i):
                R[gi, b * n_series + j] = inv_mcp
    return R


def analytical_series_rise(powers, r_cp, mcp):
    """Exact 1-D series coolant + cold-plate junction temperature rise for one branch (zero chassis coupling)."""
    out = np.zeros(len(powers), dtype=float)
    upstream = 0.0
    for i, p in enumerate(powers):
        out[i] = (upstream + 0.5 * p) / mcp + p * r_cp
        upstream += p
    return out


def eval_schedule(R, dyn, an, curve, t_in=T_IN_K):
    """Compute certified s*, nominal peak rise, and normalized left-Perron z."""
    r_op = runaway.operator(R)
    n = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)
    b = None
    for lo in (1e-4, 1.3e-4, 7e-5, 1e-3):
        try:
            b = g4._certified_bracket(r_op, dyn, mk, t_in, lo=lo, hi=1e4, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
            break
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    if b is None:
        raise RuntimeError("certified bracket did not converge")
    o = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_in, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk(b["s_lo"]), o.T)
    z = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
    z = z / float(np.sum(np.abs(z)))
    nom = runaway.classify(r_op, dyn, mk(1.0), t_in, max_it=800, T_cap=dp.T_CAP)
    pk = float(np.max(nom.T) - t_in) if nom.status == "converged" else None
    return {"s_star": float(b["s_star"]), "s_lo": float(b["s_lo"]), "s_hi": float(b["s_hi"]),
            "certified": bool(dp.certified(b)), "nom_peak_rise_K": pk, "z": z}


def z_guided_schedule(R, jobs_dyn, jobs_an, curve, t_in=T_IN_K):
    """Rank slots by uniform-load left-Perron z and assign highest-power jobs to lowest-z slots."""
    n = len(jobs_dyn)
    u_dyn = np.full(n, float(np.mean(jobs_dyn)))
    u_an = np.full(n, float(np.mean(jobs_an)))
    z_unif = eval_schedule(R, u_dyn, u_an, curve, t_in)["z"]
    slot_order = np.argsort(z_unif)                  # lowest z first
    job_order = np.argsort(-jobs_dyn)                # heaviest job first
    dyn, an = np.zeros(n), np.zeros(n)
    for slot, job in zip(slot_order, job_order):
        dyn[slot], an[slot] = jobs_dyn[job], jobs_an[job]
    return dyn, an, z_unif


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    # 1. Analytical 1-D validation (zero chassis coupling, zero leakage)
    p_test = np.array([1200.0, 400.0, 1200.0, 400.0])
    R1 = build_rack_R(1, 4, flow_scale=0.5, g_chassis=0.0)
    t_num = R1 @ p_test
    t_ana = analytical_series_rise(p_test, R_CP_NOM / (0.5 ** 0.8), MCP_BRANCH_NOM * 0.5)
    ana_err = float(np.max(np.abs(t_num - t_ana)) / np.max(np.abs(t_ana)))

    rng = np.random.default_rng(2026)
    configs = (("rack_16gpu", 4, 4), ("rack_72gpu_nvl72", 18, 4))
    doc = {
        "t_in_K": T_IN_K,
        "r_cp_nom_K_per_W": R_CP_NOM,
        "mcp_branch_nom_W_per_K": MCP_BRANCH_NOM,
        "leak_curve_sha256": curve_sha,
        "analytical_1d_rel_err": ana_err,
        "racks": {},
    }

    for rname, nb, ns in configs:
        n = nb * ns
        # Heterogeneous mix: half heavy training GPUs (1200 W, 10 W leak@25C), half inference (400 W, 3.3 W leak@25C)
        jobs_dyn = np.array([1200.0 if i < n // 2 else 400.0 for i in range(n)])
        jobs_an = np.array([10.0 if i < n // 2 else 3.3 for i in range(n)])
        rack_out = {"n_gpus": n, "branches": nb, "series": ns, "total_dyn_kW": round(float(jobs_dyn.sum()) / 1000.0, 2), "flows": {}}
        for fs in FLOW_SCALES:
            R = build_rack_R(nb, ns, flow_scale=fs)
            z_dyn, z_an, z_unif = z_guided_schedule(R, jobs_dyn, jobs_an, curve)
            z_pos = [round(float(sum(z_unif[b * ns + i] for b in range(nb))), 4) for i in range(ns)]

            scheds = {"z_guided": (z_dyn, z_an)}
            for sname, heavy_pos in (("upstream_heavy", (0, 1)), ("interleaved", (0, 2)), ("downstream_heavy", (2, 3))):
                d, a = np.full(n, 400.0), np.full(n, 3.3)
                idx = [b * ns + i for b in range(nb) for i in heavy_pos]
                d[idx], a[idx] = 1200.0, 10.0
                scheds[sname] = (d, a)

            res = {}
            for sname, (d, a) in scheds.items():
                ev = eval_schedule(R, d, a, curve)
                res[sname] = {k: ev[k] for k in ("s_star", "s_lo", "s_hi", "certified", "nom_peak_rise_K")}

            # 30 random schedules for spread
            rand_s = []
            for _ in range(30):
                perm = rng.permutation(n)
                ev = eval_schedule(R, jobs_dyn[perm], jobs_an[perm], curve)
                if ev["certified"]:
                    rand_s.append(ev["s_star"])
            res["random_30"] = {
                "certified_count": len(rand_s),
                "min_s_star": float(min(rand_s)),
                "median_s_star": float(np.median(rand_s)),
                "max_s_star": float(max(rand_s)),
            }
            s_z = res["z_guided"]["s_star"]
            pct = round(fs * 100)
            fkey = f"flow_{pct}pct"
            rack_out["flows"][fkey] = {
                "z_by_series_pos": z_pos,
                "schedules": res,
                "z_gain_vs_downstream_pct": round((s_z / res["downstream_heavy"]["s_star"] - 1) * 100, 2),
                "z_gain_vs_interleaved_pct": round((s_z / res["interleaved"]["s_star"] - 1) * 100, 2),
                "z_gain_vs_rand_median_pct": round((s_z / res["random_30"]["median_s_star"] - 1) * 100, 2),
            }
            print(f"{rname} flow={pct}%: z={s_z:.3f} vs_down={rack_out['flows'][fkey]['z_gain_vs_downstream_pct']:+.2f}% vs_rand_med={rack_out['flows'][fkey]['z_gain_vs_rand_median_pct']:+.2f}%", flush=True)
        doc["racks"][rname] = rack_out

    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1])
