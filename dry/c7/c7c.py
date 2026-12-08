"""C7c (dry, no bars): coupled power-temperature-IR fixed point on synthetic MATRIX-A5 stacks.

    python -B c7c.py pdn <out.json>                              host: base 25 C PDN metrics via c4/pgspice + c7b_sources
    python -B c7c.py run <leak.json> <pdn.json> <workdir> <out>  container: PACT + 3D-ICE operators, coupled loop, s_crit
    python -B c7c.py verify <c7c.json>                           host: direct SPICE re-solve + spatial rho(T) check
    python -B c7c.py summary <c7c.json> <summary.md>             host: validity checks, FS vs BS table, solver gaps

Combines c3 leakage(T) (`dry/c6/record/2026-11-20_c6_v3/leak.json`), c6/C7a frontside and backside thermal stacks in
two solvers (PACT via `response.build` and 3D-ICE via exact D4-symmetric `run_3dice` basis solves), and c5/C7b PDN
networks (`pgspice.solve_network`, `c7b_sources.bump_nodes`) with metal rho(T) in G4c's outer (P, T, V) fixed-point
loop (`gates/g4c/coupled.py`). No bars are set here; C7 gate's claim and bars are the owner's after C7c.
"""
import argparse
import csv
import math
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
for _cand in (HERE, HERE.parent / "c6", HERE.parent / "c4", HERE.parent.parent / "gates" / "g4c"):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

import c6
import c7a
import coupled as g4c

GRID = 16
HOTSPOT_UM = 125.0                     # matches c6's 4 x 31.25 um centre hotspot exactly (2 x 62.5 um on grid=16)
AMBIENTS_K = (300.0, 358.15)           # 26.85 C (c6) and 85 C (G4c hot ambient)
ARMS = (1.0, 10.0)                     # nominal PDN and 10x IR stress (as G4c)
SOLVERS = ("pact", "ice")
DEFAULT_STACKS = (
    "fs_kbeol0.6", "fs_kbeol1.2", "fs_kbeol3.0",
    "bs_kbeol0.6_tc50_kbs71", "bs_kbeol1.2_tc50_kbs71", "bs_kbeol3.0_tc50_kbs71",
    "bs_kbeol0.6_tc50_kbs10", "bs_kbeol1.2_tc50_kbs10",
)
D4_OPS = tuple((flip, rot) for flip in (False, True) for rot in range(4))
DIRECT_CHECK_STACKS = ("fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71")
OFF_WEDGE_TILE = (11, 3)               # outside fundamental wedge 0 <= r <= c < G/2 for G=16 (breaks all D4 ops)
VERIFY_CASE = ("bs_kbeol1.2_tc50_kbs71", "pact", "hotspot", "ulvt", 300.0, "ring_L50_hotspot", 1.0)
WORKLOAD_PDN = {"uniform": "area_L50_p20", "hotspot": "ring_L50_hotspot"}
C4_REF_STACK = "fs_kbeol1.2"
C4_REF_AREA_MM2 = 0.072522 * 0.071820  # ITermNode bounding box from dry/c4/record/2026-11-18_c_export (um -> mm)
C5_L50_AREA_MM2 = 0.050 * 0.050


def dyn_tiles(workload, grid=GRID):
    """(grid*grid,) dynamic W per tile, row-major; preserves c6's 125 x 125 um centre hotspot and 0.5 W/mm^2 mean."""
    tile_um = c6.SIZE_UM / grid
    tile_mm2 = (tile_um / 1000.0) ** 2
    w = np.ones((grid, grid), dtype=float)
    if workload == "hotspot":
        hot_f = HOTSPOT_UM / tile_um
        hot = round(hot_f)
        if abs(hot - hot_f) > 1e-9 or (grid - hot) % 2 != 0:
            raise ValueError(f"grid={grid} cannot centre a {HOTSPOT_UM} um hotspot exactly")
        c0 = (grid - hot) // 2
        w[c0:c0 + hot, c0:c0 + hot] = c6.HOT_X
    elif workload != "uniform":
        raise ValueError(f"unknown workload {workload!r}")
    return (w / w.mean() * c6.DYN_W_MM2 * tile_mm2).ravel()


def d4_transform(arr, op):
    """Apply dihedral symmetry op=(flip_lr, rot90_ccw) to a 2-D square array."""
    flip, rot = op
    out = np.fliplr(arr) if flip else arr
    return np.rot90(out, rot) if rot else out


def d4_coord(r, c, grid, op):
    """Image of cell (r, c) under d4_transform(..., op)."""
    flip, rot = op
    if flip:
        c = grid - 1 - c
    for _ in range(rot):
        r, c = grid - 1 - c, r
    return r, c


def d4_orbits(grid):
    """(canonical wedge tiles, {(r, c): ((r0, c0), op)}) covering an even square grid under D4."""
    if grid % 2 != 0 or grid < 2:
        raise ValueError(f"D4 symmetry requires an even grid >= 2, got {grid}")
    wedge = [(r, c) for r in range(grid // 2) for c in range(r, grid // 2)]
    orbit = {}
    for rc0 in wedge:
        for op in D4_OPS:
            rc = d4_coord(rc0[0], rc0[1], grid, op)
            if rc not in orbit:
                orbit[rc] = (rc0, op)
    if len(orbit) != grid * grid:
        raise RuntimeError(f"D4 orbit covered {len(orbit)} of {grid * grid} tiles")
    return wedge, orbit


def d4_reconstruct(wedge_fields, grid):
    """Full (n, n) operator R from {(r0, c0): (grid, grid) rise field} on the D4 fundamental wedge."""
    _, orbit = d4_orbits(grid)
    n = grid * grid
    R = np.empty((n, n), dtype=float)
    for r in range(grid):
        for c in range(grid):
            rc0, op = orbit[(r, c)]
            R[:, r * grid + c] = d4_transform(wedge_fields[rc0], op).ravel()
    return R


def d4_symmetry_error(R, grid):
    """Max abs entry difference between R and its own D4 reconstruction from the fundamental wedge."""
    wedge, _ = d4_orbits(grid)
    fields = {rc0: R[:, rc0[0] * grid + rc0[1]].reshape(grid, grid) for rc0 in wedge}
    return float(np.abs(R - d4_reconstruct(fields, grid)).max())


def eval_pdn_base(sp_dir, gen_dir=None, *, area_bumps=False, area_mm2=C5_L50_AREA_MM2):
    """Solve one PDN pair (VDD, VSS) at 25 C via c4/pgspice.solve_network; returns base metrics dict."""
    import c7b_def
    import c7b_sources
    import pgspice

    sp_dir = Path(sp_dir)
    nets = {}
    for net in ("VDD", "VSS"):
        v0 = c7b_def.VOLT[net]
        names, (ei, ej, eg), sinks, sources = pgspice.read_spice(sp_dir / f"pg_{net}.sp")
        if area_bumps:
            if gen_dir is None:
                raise ValueError("area_bumps=True requires gen_dir")
            with open(Path(gen_dir) / f"geom_{net}.tsv", encoding="utf-8") as f:
                bumps = [r for r in csv.DictReader(f, delimiter="\t") if r["kind"] == "bterm"]
            sources = {**sources, **{k: v0 for k in c7b_sources.bump_nodes(names, bumps)}}
        _, v, n_edges = pgspice.solve_network(names, ei, ej, eg, sinks, sources)
        term = np.array([abs(x - v0) for nm, x in zip(names, v) if nm.startswith("ITermNode")], dtype=float)
        if not len(term):
            raise RuntimeError(f"{sp_dir}/pg_{net}.sp: no ITermNode entries")
        i_tot = float(sum(sinks.values()))
        nets[net] = {
            "v0_V": v0, "avg_V": float(term.mean()), "max_V": float(term.max()), "med_V": float(np.median(term)),
            "total_current_A": i_tot, "j_ref_a_per_mm2": i_tot / area_mm2,
            "nodes": len(names), "edges": n_edges, "sources": len(sources), "iterms": len(term),
        }
    j_ref = 0.5 * (nets["VDD"]["j_ref_a_per_mm2"] + nets["VSS"]["j_ref_a_per_mm2"])
    if abs(nets["VDD"]["j_ref_a_per_mm2"] - nets["VSS"]["j_ref_a_per_mm2"]) > 1e-6 * j_ref:
        raise RuntimeError(f"{sp_dir}: VDD and VSS reference currents differ")
    return {
        "area_mm2": area_mm2, "area_bumps_clamped": bool(area_bumps), "j_ref_a_per_mm2": j_ref,
        "vdd_avg_V": nets["VDD"]["avg_V"], "vdd_max_V": nets["VDD"]["max_V"],
        "vss_avg_V": nets["VSS"]["avg_V"], "vss_max_V": nets["VSS"]["max_V"],
        "nets": nets,
    }


def build_pdn_catalog(root=None):
    """Build the 25 C base PDN catalog from recorded C7b and c4 SPICE netlists (host)."""
    root = Path(root) if root is not None else HERE.parent.parent
    c5_rec = c6.read_json(root / "dry/c5/record/2026-11-18_c5_v3.json")
    c5_by = {c["case"]: c["nets"] for c in c5_rec["cases"]}
    specs = {
        "area_L50_p20": (root / "dry/c7/runs/c7b_v2/area_L50_p20", root / "dry/c5/gen/area_L50_p20", True,
                         C5_L50_AREA_MM2, "matrix_a5_backside"),
        "ring_L50": (root / "dry/c7/runs/c7b_v2/ring_L50", None, False, C5_L50_AREA_MM2, "matrix_a5_backside"),
        "ring_L50_hotspot": (root / "dry/c7/runs/c7b_v2/ring_L50_hotspot", None, False, C5_L50_AREA_MM2,
                             "matrix_a5_backside"),
        "c4_fs_ref": (root / "dry/c4/record/2026-11-18_c_export", None, False, C4_REF_AREA_MM2,
                      "asap7_frontside_reference"),
    }
    out = {}
    for name, (sp_dir, gen_dir, bumps, area_mm2, kind) in specs.items():
        entry = eval_pdn_base(sp_dir, gen_dir, area_bumps=bumps, area_mm2=area_mm2)
        entry["kind"] = kind
        entry["sp_dir"] = str(sp_dir.relative_to(root)).replace("\\", "/")
        if name in c5_by:
            entry["c5_v3_worst_mv"] = {"VDD": c5_by[name]["VDD"]["worst_mv"], "VSS": c5_by[name]["VSS"]["worst_mv"]}
        out[name] = entry
    return out


class SingleDieCase:
    """Single-die MATRIX-A5 electrothermal problem with scalar supply V scaling power as in G4c."""

    def __init__(self, r_op, dyn, leak_w, temps_c, t_amb, area_mm2, classify, leak_model,
                 *, scale=1.0, v_nom=g4c.V_NOM):
        self.r_op = np.asarray(r_op, dtype=float)
        self.dyn = np.asarray(dyn, dtype=float)
        self.leak_w = np.asarray(leak_w, dtype=float)
        self.temps_c = np.asarray(temps_c, dtype=float)
        self.t_amb = float(t_amb)
        self.area_mm2 = float(area_mm2)
        self.scale = float(scale)
        self.v_nom = float(v_nom)
        self.n = len(self.dyn)
        self.tile = np.arange(self.n)
        self._classify = classify
        self._leak_model = leak_model

    def _leak(self, v, scale=None):
        s = self.scale if scale is None else float(scale)
        return self._leak_model(self.temps_c, self.leak_w * (v / self.v_nom), self.tile, self.n, s)

    def solve_thermal(self, v, scale=None):
        s_v = v / self.v_nom
        out = self._classify(self.r_op, self.dyn * (s_v ** 2), self._leak(v, scale), self.t_amb,
                             max_it=400, T_cap=g4c.T_CAP_K)
        return np.asarray(out.T, dtype=float), out.status, float(out.rho)

    def tile_power(self, t_k, v, scale=None):
        s_v = v / self.v_nom
        return self.dyn * (s_v ** 2) + self._leak(v, scale).tiles(np.asarray(t_k, dtype=float))


def ir_at_state(pdn, t_mean_c, p_total_w, v, area_mm2, *, arm=1.0, tcr=g4c.TCR_PER_K):
    """Linear PDN drops at die mean temperature t_mean_c and supply v, with metal rho(T) factor wf."""
    wf_val = g4c.wf(t_mean_c, tcr=tcr)
    if wf_val <= 0 or not math.isfinite(wf_val):
        raise ValueError(f"non-positive metal resistance factor wf={wf_val!r} at {t_mean_c} C")
    j_cur = (float(p_total_w) / float(v)) / float(area_mm2)
    scale_j = j_cur / float(pdn["j_ref_a_per_mm2"])
    fac = wf_val * scale_j * float(arm)
    return {
        "wf": float(wf_val), "j_a_per_mm2": float(j_cur), "j_scale": float(scale_j),
        "vdd_avg_V": pdn["vdd_avg_V"] * fac, "vss_avg_V": pdn["vss_avg_V"] * fac,
        "avg_V": (pdn["vdd_avg_V"] + pdn["vss_avg_V"]) * fac,
        "vdd_max_V": pdn["vdd_max_V"] * fac, "vss_max_V": pdn["vss_max_V"] * fac,
        "max_V": (pdn["vdd_max_V"] + pdn["vss_max_V"]) * fac,
    }


def coupled_loop(case, pdn, *, scale=None, arm=1.0, tol_t=g4c.TOL_T_K, tol_v=g4c.TOL_V,
                 k_max=g4c.K_MAX, v_floor=g4c.V_FLOOR, tcr=g4c.TCR_PER_K, damping=1.0, keep_field=False):
    """G4c outer (P, T, V) fixed-point loop on a single die with metal rho(T) and divergence guards."""
    v = case.v_nom
    t_prev, iters, status = None, [], "not_converged"
    t_last = None
    for k in range(k_max + 1):
        t_k, th_status, rho = case.solve_thermal(v, scale=scale)
        if th_status != "converged" or not np.all(np.isfinite(t_k)):
            status = f"thermal_{th_status}"
            break
        t_last = t_k
        t_mean_k, t_peak_k = float(t_k.mean()), float(t_k.max())
        p_tot = float(case.tile_power(t_k, v, scale=scale).sum())
        ir = ir_at_state(pdn, t_mean_k - 273.15, p_tot, v, case.area_mm2, arm=arm, tcr=tcr)
        v_raw = case.v_nom - ir["avg_V"]
        v_next = (1.0 - damping) * v + damping * v_raw
        d_t = None if t_prev is None else float(np.abs(t_k - t_prev).max())
        d_v = abs(v_raw - v)
        iters.append({
            "k": k, "V": float(v), "V_next": float(v_next), "mean_T_K": t_mean_k, "peak_T_K": t_peak_k,
            "rho": rho, "P_tot_W": p_tot, "ir": ir, "max_dT_K": d_t, "max_dV": float(d_v),
        })
        if not math.isfinite(v_next) or v_next < v_floor:
            status = "diverged_v"
            break
        if d_t is not None and d_t <= tol_t and d_v <= tol_v:
            status = "converged"
            break
        t_prev, v = t_k, v_next
    rec = {"arm": float(arm), "status": status, "iterations": len(iters),
           "single_pass": iters[0] if iters else None, "final": iters[-1] if iters else None}
    if keep_field and t_last is not None:
        rec["T_K"] = t_last.tolist()
    return rec


def coupled_critical_scale(case, pdn, *, arm=1.0, lo=c6.BRACKET[0], hi=c6.BRACKET[1], rtol=1e-4,
                           tol_t=g4c.TOL_T_K, tol_v=g4c.TOL_V, k_max=g4c.K_MAX, v_floor=g4c.V_FLOOR,
                           thermal_bracket=None):
    """Largest leakage scale s in [lo, hi] where coupled_loop converges from V_0 = V_nom (G4c convention).

    A lower-V stable branch may exist beyond the nominal-voltage thermal fold; this reports s_crit_from_nominal.
    When `thermal_bracket=(s_lo_th, s_hi_th)` at V_nom is supplied, any s >= s_hi_th fails at k=0 (`thermal_runaway`),
    so probing `s_lo_th` closes the bracket in 1 call whenever V stays >= v_floor at the thermal fold, and otherwise
    bisects only [lo, s_lo_th] below the thermal fold.
    """
    if not 0 < lo < hi:
        raise ValueError(f"need 0 < lo < hi, got {lo:g}, {hi:g}")
    fail_states = {"thermal_runaway", "diverged_v"}

    def probe(s):
        r = coupled_loop(case, pdn, scale=s, arm=arm, tol_t=tol_t, tol_v=tol_v, k_max=k_max, v_floor=v_floor)
        st = r["status"]
        if st == "not_converged":
            # Oscillatory un-damped Picard near a steep fold: retry with damped relaxation on the same residual
            r = coupled_loop(case, pdn, scale=s, arm=arm, tol_t=tol_t, tol_v=tol_v, k_max=max(k_max, 40),
                             v_floor=v_floor, damping=0.5)
            st = r["status"]
        if st != "converged" and st not in fail_states:
            raise RuntimeError(f"coupled scale {s:.6g}: undecided status {st}")
        return st

    n_probes = 0
    if thermal_bracket is not None:
        s_lo_th, s_hi_th = float(thermal_bracket[0]), float(thermal_bracket[1])
        try:
            st_th = probe(s_lo_th)
            n_probes += 1
        except RuntimeError as e:
            return {"error": str(e)}
        if st_th == "converged" and s_hi_th / s_lo_th - 1.0 <= rtol:
            return {"s_lo": s_lo_th, "s_hi": s_hi_th, "probes": n_probes, "failure_mode": "thermal_runaway"}
        hi, st_hi = s_lo_th, st_th
        try:
            st_lo = probe(lo)
            n_probes += 1
        except RuntimeError as e:
            return {"error": str(e)}
    else:
        try:
            st_lo, st_hi = probe(lo), probe(hi)
            n_probes += 2
        except RuntimeError as e:
            return {"error": str(e)}
    if st_lo != "converged" or st_hi not in fail_states:
        return {"error": f"bracket [{lo:g}, {hi:g}] gave lo={st_lo}, hi={st_hi}"}
    hi_mode = st_hi
    while hi / lo - 1.0 > rtol:
        mid = math.sqrt(lo * hi)
        try:
            st = probe(mid)
        except RuntimeError as e:
            return {"error": str(e)}
        if st == "converged":
            lo = mid
        else:
            hi, hi_mode = mid, st
        n_probes += 1
    return {"s_lo": float(lo), "s_hi": float(hi), "probes": n_probes, "failure_mode": hi_mode}


def build_ice_operator(stack, grid, workdir, run_3dice):
    """Full (n, n) linear rise operator R from 3D-ICE using exact D4 symmetry (36 solves on grid=16)."""
    wedge, _ = d4_orbits(grid)
    fields = {}
    for idx, (r0, c0) in enumerate(wedge):
        P = np.zeros((grid, grid), dtype=float)
        P[r0, c0] = 1.0
        wd = os.path.join(workdir, f"ice_b{idx:02d}_{r0}_{c0}")
        os.makedirs(wd, exist_ok=True)
        T = run_3dice(stack, {"die": P}, wd)["die"]
        if not np.isfinite(T).all() or T.max() <= stack.ambient_K:
            raise RuntimeError(f"3D-ICE basis ({r0}, {c0}): non-finite or non-positive rise")
        fields[(r0, c0)] = T - stack.ambient_K
    return d4_reconstruct(fields, grid)


def check_coupled_1tile(classify, leak_model):
    """Hand-solved 1-tile coupled (P, T, V) check: compares coupled_loop against exact residual."""
    r_kw, dyn0, c0, a, t_amb = 40.0, 0.5, 1e-3, 0.05, 300.0
    temps = np.array([0.0, 200.0])
    leak_w = np.array([[c0 * math.exp(a * t) for t in temps]])
    pdn = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 0.01, "vss_avg_V": 0.01, "vdd_max_V": 0.02, "vss_max_V": 0.02}
    case = SingleDieCase(np.array([[r_kw]]), np.array([dyn0]), leak_w, temps, t_amb, 1.0, classify, leak_model)
    rec = coupled_loop(case, pdn, arm=1.0, tol_t=1e-10, tol_v=1e-10, k_max=30)
    if rec["status"] != "converged":
        return {"status": rec["status"], "ok": False}
    fin = rec["final"]
    t_star, v_star = fin["mean_T_K"], fin["V_next"]
    p_star = dyn0 * (v_star / g4c.V_NOM) ** 2 + c0 * math.exp(a * (t_star - 273.15)) * (v_star / g4c.V_NOM)
    t_res = abs(t_star - (t_amb + r_kw * p_star))
    v_res = abs(v_star - (g4c.V_NOM - 0.02 * g4c.wf(t_star - 273.15) * (p_star / v_star)))
    return {"status": rec["status"], "T_K": t_star, "V": v_star, "t_residual_K": float(t_res),
            "v_residual_V": float(v_res), "ok": t_res <= 1e-9 and v_res <= 1e-9}


def run_stack_solver(name, solver, R, leak, pdns, grid, et, runaway, ambients=AMBIENTS_K, arms=ARMS):
    """Run all workload x Vt x ambient x arm cases on one (stack, solver) operator R."""
    n = grid * grid
    area_mm2 = (c6.SIZE_UM / 1000.0) ** 2
    tile_mm2 = area_mm2 / n
    cases = []
    extra = {}
    for wl in c6.WORKLOADS:
        dyn = dyn_tiles(wl, grid)
        pdn_list = [WORKLOAD_PDN[wl]]
        if wl == "uniform":
            pdn_list.append("ring_L50")
            if name == C4_REF_STACK and "c4_fs_ref" in pdns:
                pdn_list.append("c4_fs_ref")
        for vt in c6.VTS:
            lw = np.tile(np.asarray(leak[vt]["w_mm2"], dtype=float) * tile_mm2, (n, 1))
            for amb in ambients:
                case = SingleDieCase(R, dyn, lw, leak[vt]["temps_c"], amb, area_mm2, runaway.classify, et.LeakModel)

                def make_th(s, lw=lw, vt=vt):
                    return et.LeakModel(leak[vt]["temps_c"], lw, np.arange(n), n, scale=s)

                th_m = {}
                try:
                    lo, hi, np_th = runaway.critical_scale(R, dyn, make_th, amb, lo=c6.BRACKET[0], hi=c6.BRACKET[1],
                                                           rtol=1e-4)
                    th_m = {"s_lo": float(lo), "s_hi": float(hi), "probes": np_th}
                except RuntimeError as e:
                    th_m = {"error": str(e)}
                for pdn_name in pdn_list:
                    pdn = pdns[pdn_name]
                    for arm in arms:
                        key = (name, solver, wl, vt, amb, pdn_name, arm)
                        keep = key == VERIFY_CASE or (
                            name in DIRECT_CHECK_STACKS and solver == "ice" and wl == "hotspot"
                            and vt == "ulvt" and amb == 300.0 and pdn_name == "ring_L50_hotspot" and arm == 1.0
                        )
                        rec = coupled_loop(case, pdn, arm=arm, keep_field=keep)
                        th_br = (th_m["s_lo"], th_m["s_hi"]) if "s_lo" in th_m and "s_hi" in th_m else None
                        c_m = coupled_critical_scale(case, pdn, arm=arm, thermal_bracket=th_br)
                        row = {
                            "stack": name, "solver": solver, "workload": wl, "vt": vt, "ambient_K": amb,
                            "pdn": pdn_name, "pdn_kind": pdn.get("kind", ""), "arm": arm,
                            "status": rec["status"], "iterations": rec["iterations"],
                            "single_pass": rec["single_pass"], "final": rec["final"],
                            "s_crit_thermal": th_m.get("s_lo"), "s_crit_thermal_err": th_m.get("error"),
                            "s_crit_from_nominal": c_m.get("s_lo"),
                            "s_crit_from_nominal_mode": c_m.get("failure_mode"),
                            "s_crit_from_nominal_err": c_m.get("error"),
                        }
                        if keep and rec["status"] == "converged" and "T_K" in rec:
                            extra["|".join(map(str, key))] = {
                                "T_K": rec["T_K"],
                                "P_W": case.tile_power(np.asarray(rec["T_K"]), rec["final"]["V_next"]).tolist(),
                            }
                        cases.append(row)
    return cases, extra


def run_container(leak_path, pdn_path, workdir, out_dir, *, grid=GRID, stack_names=DEFAULT_STACKS):
    """Container entrypoint: build PACT and 3D-ICE operators, run coupled loops, save c7c.json atomically."""
    import yaml
    from opentsense.stack import model
    from opentsense.thermal import electrothermal as et
    from opentsense.thermal import response, runaway
    from opentsense.thermal.run import run_3dice

    leak = c6.read_json(leak_path)
    pdns = c6.read_json(pdn_path)
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "c7c.json")
    all_stacks = c6.stacks(grid)
    planned = [n for n in all_stacks if stack_names is None or n in stack_names]
    res = {
        "grid": grid, "planned_stacks": planned, "ambients_K": list(AMBIENTS_K), "arms": list(ARMS),
        "pdns": pdns, "stacks": {}, "cases": [], "fields": {},
        "checks": {
            "d_1tile_thermal_rel": c6.check_d(et, runaway),
            "coupled_1tile": check_coupled_1tile(runaway.classify, et.LeakModel),
            "d4_and_direct": {},
        },
    }
    n = grid * grid
    for name in planned:
        st = all_stacks[name]
        wd = os.path.join(workdir, name)
        os.makedirs(wd, exist_ok=True)
        ypath = os.path.join(wd, "stack.yaml")
        Path(ypath).write_text(yaml.safe_dump(c7a.solver_safe(st), sort_keys=False), encoding="utf-8")
        stack = model.load(ypath)
        est = c6.one_d_k_per_w(st)
        res["stacks"][name] = {"one_d_k_per_w": est, "solvers": {}}
        for solver in SOLVERS:
            try:
                if solver == "pact":
                    R = c6.operator(stack, grid, os.path.join(wd, "pact"), response)
                else:
                    R = build_ice_operator(stack, grid, os.path.join(wd, "ice"), run_3dice)
            except Exception as e:  # noqa: BLE001 (A16: one solver failure recorded, rest proceed)
                res["stacks"][name]["solvers"][solver] = {"error": f"{type(e).__name__}: {e}"}
                c6.write_json(res, target)
                continue
            mean_rise = float(R.sum(axis=1).mean() / n)
            info = {"mean_rise_k_per_w": mean_rise, "check_1d_rel": mean_rise / est - 1.0,
                    "r_diag_max": float(R.diagonal().max())}
            if solver == "pact" and name in DIRECT_CHECK_STACKS:
                info["d4_sym_max_abs_k"] = d4_symmetry_error(R, grid)
            res["stacks"][name]["solvers"][solver] = info
            cases, fields = run_stack_solver(name, solver, R, leak, pdns, grid, et, runaway)
            res["cases"] += cases
            res["fields"].update(fields)
            if solver == "ice" and name in DIRECT_CHECK_STACKS:
                # Off-wedge single-tile direct check + converged hotspot direct check (A21)
                r_off, c_off = OFF_WEDGE_TILE
                P_off = np.zeros((grid, grid))
                P_off[r_off, c_off] = 1.0
                T_off = run_3dice(stack, {"die": P_off}, os.path.join(wd, "ice_direct_off"))["die"]
                off_err = float(np.abs((stack.ambient_K + R[:, r_off * grid + c_off].reshape(grid, grid)) - T_off).max())
                ckey = f"{name}|ice|hotspot|ulvt|300.0|ring_L50_hotspot|1.0"
                hot_err = None
                if ckey in fields:
                    P_hot = np.asarray(fields[ckey]["P_W"]).reshape(grid, grid)
                    T_hot = run_3dice(stack, {"die": P_hot}, os.path.join(wd, "ice_direct_hot"))["die"]
                    rise_r = (R @ P_hot.ravel()).reshape(grid, grid)
                    hot_err = float(np.abs(rise_r - (T_hot - stack.ambient_K)).max())
                res["checks"]["d4_and_direct"][name] = {"off_wedge_max_abs_k": off_err, "hotspot_max_abs_k": hot_err}
            print(name, solver, f"1d_rel={info['check_1d_rel']:+.4f}", f"cases={len(cases)}", flush=True)
            c6.write_json(res, target)
    fails = failed_planned_solvers(res)
    if fails:
        res["complete"] = False
        res["failed_solvers"] = [{"stack": s, "solver": sv, "error": e} for s, sv, e in fails]
        c6.write_json(res, target)
        raise SystemExit(f"{len(fails)} planned solver(s) failed: {fails}")
    res["complete"] = True
    c6.write_json(res, target)


def failed_planned_solvers(res):
    """[(stack, solver, reason)] for every planned (stack, solver) that errored or never ran."""
    planned = res.get("planned_stacks", list(res.get("stacks", {})))
    fails = []
    for name in planned:
        solvers = res.get("stacks", {}).get(name, {}).get("solvers", {})
        for sv in SOLVERS:
            if sv not in solvers:
                fails.append((name, sv, "missing"))
            elif "error" in solvers[sv]:
                fails.append((name, sv, solvers[sv]["error"]))
    return fails


def is_ref_pdn(row):
    """True for cross-PDK reference PDNs excluded from headline MATRIX-A5 tables and solver gaps."""
    return row.get("pdn") == "c4_fs_ref" or row.get("pdn_kind") == "asap7_frontside_reference"


def spice_verify(c7c_path, root=None):
    """Host check 3: direct pgspice.solve_network at converged T_mean and with per-edge spatial wf(T(x, y))."""
    import c7b_def
    import pgspice

    root = Path(root) if root is not None else HERE.parent.parent
    res = c6.read_json(c7c_path)
    key_str = "|".join(map(str, VERIFY_CASE))
    row = next((c for c in res["cases"] if (c["stack"], c["solver"], c["workload"], c["vt"],
                                            c["ambient_K"], c["pdn"], c["arm"]) == VERIFY_CASE), None)
    if row is None or row["status"] != "converged" or key_str not in res.get("fields", {}):
        raise SystemExit(f"verify case {key_str} missing or not converged in {c7c_path}")
    fin = row["final"]
    t_field_c = np.asarray(res["fields"][key_str]["T_K"], dtype=float).reshape(res["grid"], res["grid"]) - 273.15
    wf_mean = fin["ir"]["wf"]
    j_scale = fin["ir"]["j_scale"] * row["arm"]
    sp_dir = root / res["pdns"][row["pdn"]]["sp_dir"]
    g = res["grid"]
    out = {"case": key_str, "wf_mean": wf_mean, "j_scale": j_scale, "nets": {}}
    for net in ("VDD", "VSS"):
        v0 = c7b_def.VOLT[net]
        names, (ei, ej, eg), sinks, sources = pgspice.read_spice(sp_dir / f"pg_{net}.sp")
        sinks_s = {k: val * j_scale for k, val in sinks.items()}
        # (a) uniform wf(T_mean)
        _, v_u, _ = pgspice.solve_network(names, ei, ej, eg / wf_mean, sinks_s, sources)
        du = np.array([abs(x - v0) for nm, x in zip(names, v_u) if nm.startswith("ITermNode")])
        # (b) spatial wf(T(x, y)) per resistor midpoint mapped onto [0, 1]^2 of the temperature field
        coords = np.array([pgspice.parse_name(nm)[2:4] for nm in names], dtype=float)
        lo, hi = coords.min(axis=0), coords.max(axis=0)
        span = np.where(hi > lo, hi - lo, 1.0)
        mid = 0.5 * (coords[ei] + coords[ej])
        ix = np.clip(((mid[:, 0] - lo[0]) / span[0] * g).astype(int), 0, g - 1)
        iy = np.clip(((mid[:, 1] - lo[1]) / span[1] * g).astype(int), 0, g - 1)
        wf_e = 1.0 + g4c.TCR_PER_K * (t_field_c[iy, ix] - g4c.T_REF_C)
        _, v_sp, _ = pgspice.solve_network(names, ei, ej, eg / wf_e, sinks_s, sources)
        dsp = np.array([abs(x - v0) for nm, x in zip(names, v_sp) if nm.startswith("ITermNode")])
        loop_avg = fin["ir"][f"{net.lower()}_avg_V"]
        loop_max = fin["ir"][f"{net.lower()}_max_V"]
        out["nets"][net] = {
            "uniform_avg_diff_V": float(abs(du.mean() - loop_avg)),
            "uniform_max_diff_V": float(abs(du.max() - loop_max)),
            "uniform_max_mV": float(du.max() * 1e3),
            "spatial_max_mV": float(dsp.max() * 1e3),
            "spatial_over_uniform": float(dsp.max() / du.max()),
        }
    res["checks"]["spice_verify"] = out
    c6.write_json(res, c7c_path)
    return out


def solver_gaps(cases):
    """Max relative gap between PACT and 3D-ICE on MATRIX-A5 PDNs (excludes cross-PDK reference PDNs)."""
    by = {}
    for c in cases:
        if is_ref_pdn(c):
            continue
        k = (c["stack"], c["workload"], c["vt"], c["ambient_K"], c["pdn"], c["arm"])
        by.setdefault(k, {})[c["solver"]] = c
    gaps = {"peak_rise": [], "worst_ir": [], "s_crit_thermal": [], "s_crit_from_nominal": []}
    for pair in by.values():
        if "pact" not in pair or "ice" not in pair:
            continue
        p, i = pair["pact"], pair["ice"]
        if p["status"] == "converged" and i["status"] == "converged":
            rp, ri = p["final"]["peak_T_K"] - p["ambient_K"], i["final"]["peak_T_K"] - i["ambient_K"]
            gaps["peak_rise"].append(abs(rp - ri) / max(rp, ri))
            ip, ii = p["final"]["ir"]["max_V"], i["final"]["ir"]["max_V"]
            gaps["worst_ir"].append(abs(ip - ii) / max(ip, ii))
        for fld in ("s_crit_thermal", "s_crit_from_nominal"):
            if p.get(fld) and i.get(fld):
                gaps[fld].append(abs(p[fld] - i[fld]) / max(p[fld], i[fld]))
    return {k: (float(max(v)) if v else None) for k, v in gaps.items()}


def summary_md(res):
    """Markdown report of validity checks, solver gaps, and frontside vs backside coupled results."""
    fails = failed_planned_solvers(res)
    complete = bool(res.get("complete")) and not fails
    lines = [] if complete else ["**Incomplete run: c7c.json has no end marker or a planned solver failed.**", ""]
    ch = res["checks"]
    gaps = solver_gaps(res["cases"])
    lines += ["## Validity checks (dry, no bars)", "", "| Check | Result |", "|---|---|"]
    if fails:
        ftxt = "; ".join(f"{s}/{sv}: {err}" for s, sv, err in fails)
        lines.append(f"| 0. Planned solver failures | {len(fails)} failed ({ftxt}) |")
    one_d = [abs(sv["check_1d_rel"]) for st in res["stacks"].values()
             for sv in st["solvers"].values() if "check_1d_rel" in sv]
    lines.append(f"| 1. 1-D thermal max abs rel diff | {max(one_d):.4%} |" if one_d else "| 1. 1-D thermal | missing |")
    d4_errs = [sv["d4_sym_max_abs_k"] for st in res["stacks"].values()
               for sv in st["solvers"].values() if "d4_sym_max_abs_k" in sv]
    lines.append(f"| 2a. PACT D4 symmetry max abs K | {max(d4_errs):.3e} K |" if d4_errs else "| 2a. PACT D4 | missing |")
    for st, d in ch.get("d4_and_direct", {}).items():
        htxt = "n/a" if d["hotspot_max_abs_k"] is None else f"{d['hotspot_max_abs_k']:.4f} K"
        lines.append(f"| 2b. 3D-ICE direct vs R ({st}) | off-wedge {d['off_wedge_max_abs_k']:.4f} K, "
                     f"hotspot {htxt} |")
    sv = ch.get("spice_verify")
    if sv:
        u_err = max(max(v["uniform_avg_diff_V"], v["uniform_max_diff_V"]) for v in sv["nets"].values())
        sp_r = {n: round(v["spatial_over_uniform"], 4) for n, v in sv["nets"].items()}
        lines.append(f"| 3. Direct SPICE re-solve | uniform max diff {u_err:.2e} V; spatial/uniform {sp_r} |")
    lines.append(f"| 4. PACT vs 3D-ICE max rel gaps (MATRIX-A5 PDNs) | {gaps} |")
    c1 = ch.get("coupled_1tile", {})
    lines.append(f"| 5. 1-tile checks | thermal rel {ch['d_1tile_thermal_rel']:+.2e}; "
                 f"coupled T/V res {c1.get('t_residual_K', float('nan')):.2e} K / "
                 f"{c1.get('v_residual_V', float('nan')):.2e} V |")
    lines += [
        "", "## Frontside vs backside (arm=1.0, MATRIX-A5 PDNs, PACT / 3D-ICE)", "",
        ("| Stack | Solver | Workload | Vt | Amb (K) | PDN | Status | Peak T (K) | Worst IR sum (mV) | "
         "s_crit (th) | s_crit_from_nominal | Mode | BS/FS IR | BS/FS s_crit |"),
        "|---|---|---|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    by = {(c["stack"], c["solver"], c["workload"], c["vt"], c["ambient_K"], c["pdn"], c["arm"]): c
          for c in res["cases"]}
    ref_rows = []
    for c in res["cases"]:
        if c["arm"] != 1.0 or c["pdn"] == "ring_L50":
            continue
        if is_ref_pdn(c):
            ref_rows.append(c)
            continue
        f = by.get((c6.fs_of(c["stack"]), c["solver"], c["workload"], c["vt"], c["ambient_K"], c["pdn"], c["arm"])) \
            if c["stack"].startswith("bs_") else None
        conv = c["status"] == "converged" and c.get("final") is not None
        f_conv = f is not None and f["status"] == "converged" and f.get("final") is not None
        pk = f"{c['final']['peak_T_K']:.2f}" if conv else "-"
        ir_mv = f"{c['final']['ir']['max_V'] * 1e3:.3f}" if conv else "-"
        sth = f"{c['s_crit_thermal']:.4g}" if c.get("s_crit_thermal") else "-"
        scpl = f"{c['s_crit_from_nominal']:.4g}" if c.get("s_crit_from_nominal") else "-"
        r_ir = f"{c['final']['ir']['max_V'] / f['final']['ir']['max_V']:.3f}" if (conv and f_conv) else "-"
        r_sc = f"{c['s_crit_from_nominal'] / f['s_crit_from_nominal']:.3f}" \
            if (f and c.get("s_crit_from_nominal") and f.get("s_crit_from_nominal")) else "-"
        lines.append(f"| {c['stack']} | {c['solver']} | {c['workload']} | {c['vt']} | {c['ambient_K']:.2f} | "
                     f"{c['pdn']} | {c['status']} | {pk} | {ir_mv} | {sth} | {scpl} | "
                     f"{c.get('s_crit_from_nominal_mode') or '-'} | {r_ir} | {r_sc} |")
    lines += [
        "",
        ("Note: `s_crit_from_nominal` is reached from a nominal-voltage start (`V_0 = V_nom`, G4c convention); "
         "a lower-`V` stable branch may exist beyond the nominal-voltage thermal fold."),
    ]
    if ref_rows:
        lines += [
            "", "## Cross-PDK frontside PDN reference (ASAP7 M1-M6, not MATRIX-A5)", "",
            ("| Stack | Solver | Workload | Vt | Amb (K) | PDN | Status | Peak T (K) | Worst IR sum (mV) | "
             "s_crit (th) | s_crit_from_nominal | Mode |"),
            "|---|---|---|---|---:|---|---|---:|---:|---:|---:|---|",
        ]
        for c in ref_rows:
            conv = c["status"] == "converged" and c.get("final") is not None
            pk = f"{c['final']['peak_T_K']:.2f}" if conv else "-"
            ir_mv = f"{c['final']['ir']['max_V'] * 1e3:.3f}" if conv else "-"
            sth = f"{c['s_crit_thermal']:.4g}" if c.get("s_crit_thermal") else "-"
            scpl = f"{c['s_crit_from_nominal']:.4g}" if c.get("s_crit_from_nominal") else "-"
            lines.append(f"| {c['stack']} | {c['solver']} | {c['workload']} | {c['vt']} | {c['ambient_K']:.2f} | "
                         f"{c['pdn']} | {c['status']} | {pk} | {ir_mv} | {sth} | {scpl} | "
                         f"{c.get('s_crit_from_nominal_mode') or '-'} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pdn")
    p.add_argument("out")
    p = sub.add_parser("run")
    p.add_argument("leak")
    p.add_argument("pdn")
    p.add_argument("workdir")
    p.add_argument("out_dir")
    p.add_argument("--grid", type=int, default=GRID)
    p.add_argument("--stacks", default="default", help="default | all | comma-separated stack names")
    p = sub.add_parser("verify")
    p.add_argument("c7c_json")
    p = sub.add_parser("summary")
    p.add_argument("c7c_json")
    p.add_argument("out_md")
    a = ap.parse_args()
    if a.cmd == "pdn":
        c6.write_json(build_pdn_catalog(), a.out)
    elif a.cmd == "run":
        names = None if a.stacks == "all" else (DEFAULT_STACKS if a.stacks == "default" else a.stacks.split(","))
        run_container(a.leak, a.pdn, a.workdir, a.out_dir, grid=a.grid, stack_names=names)
    elif a.cmd == "verify":
        print(spice_verify(a.c7c_json))
    else:
        Path(a.out_md).write_text(summary_md(c6.read_json(a.c7c_json)), encoding="utf-8")


if __name__ == "__main__":
    main()
