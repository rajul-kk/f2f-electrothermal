"""Option B multi-physics audit of extended electrothermal margins on real routed 2T-6T M3D stacks.

Upgrades over audit_v1:
  1. Reliability (105C, 125C) vs runaway swept at 25C, 45C, and 85C ambient (non-zero s*_rel crossover curve).
  2. Local k x k patch leakage tolerance with explicit tile_side_um reported.
  3. Coupled Vdd scaling v*_run with kappa in {0.0, 0.4, 0.8} sensitivity check, v*_rel gated at ASAP7 V_min = 0.63V,
     plus real ASAP7 M8||M9 (0.0434 Ohm/sq) PDN-coupled check on 2T.
  4. Closed-form Perron variance across cross-tier correlation rho_tier in {0.0, 0.5, 1.0} with deterministic eta_pred,
     validated by n_mc = 200 certified Tarski MC draws (unique seeds) on Ibex 2T and TPU 2T.
  5. Full-node 3D transient RC burst integration (Si + BEOL + bond + TIM + Cu lid heat capacities from stack.materials)
     strictly on converged stacks below 105C at 45C ambient.
Usage: python -B gates/a27_margin_audit/margin_audit_v2.py <out.json>
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "gates/rq9"), str(ROOT / "dry/c7")]
import cooling_bs
import ntier
import split
import tier_wall_pvt as twp
from f2fet import _g4 as g4
from f2fet import default_opentsense_root
from f2fet import margins_ext as mext
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import runaway

from o3dt import pathfind as pf

AMBIENTS_K = (298.15, 318.15, 358.15)  # 25C, 45C, 85C
T_AMB_TRANS = 318.15                   # 45C ambient: converged stacks safely below 105C
T_AMB_HOT = 358.15                     # 85C ambient: high-ambient wall regime
MEASURED_FF = {"ibex": 2.367, "tpu": 2.760}
UNIT_OF = {"ibex": ("default", "gates/m3d/runs/dry_v2/power/default"), "tpu": ("W1", "gates/rq1/runs/tpu_prog_v2/power/W1")}
WORK_DIR = ROOT / "gates/rq9/runs/pvt_wall_work"
ASAP7_M8M9_OHM_SQ = 0.0434


def load_stack_and_op(design: str, n: int, cooling: str):
    """Build exact quarter-symmetry tile operator R and return (stack_n, r_op, tile_indices, die_side_um)."""
    base_um = twp.DESIGNS[design][0]
    side, lid = twp.fold_geometry(base_um, n)
    folder = WORK_DIR / f"{design}_n{n}"
    if not (folder / "stack.yaml").is_file():
        build_m3d_stack(folder, n=16, die_side_um=side, lid_widths=lid)
    st = model.load(str(folder / "stack.yaml"))
    st_n = ntier.ntier(st, n)
    if cooling == "backside_power":
        st_n = cooling_bs.backside(st_n, 50, 71)
    names = ntier.dies(n)
    R = twp.operator(st_n, names, bottom_share=0.0)
    tile_idx = split.tiles(nw.Network(st_n), names)
    return st_n, runaway.operator(R), tile_idx, float(side)


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(
        default_opentsense_root() / "gates/g92e/record/asap7/result.json",
        expected_sha=g4.G92E_ASAP7_RESULT_SHA,
    )

    rel_vs_run = []
    local_hot = []
    voltage_rows = []
    corr_pvt = []
    burst_rows = []

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    def _checkpoint(complete: bool = False):
        doc_ckpt = {
            "ambients_K": list(AMBIENTS_K),
            "measured_ff_mult": MEASURED_FF,
            "leak_curve_sha256": curve_sha,
            "reliability_vs_runaway": rel_vs_run,
            "local_hotspot": local_hot,
            "coupled_voltage": voltage_rows,
            "pdn_asap7_m8m9_ref": pdn_ref,
            "correlated_pvt": corr_pvt,
            "full_node_transient_burst": burst_rows,
            "wall_s": round(time.perf_counter() - t0, 2),
            "complete": complete,
        }
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(doc_ckpt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        tmp.replace(p)

    pdn_ref = {}
    for design in ("ibex", "tpu"):
        unit_name, p_rel = UNIT_OF[design]
        dyn2, an2, grid_n, _ = load_power_verified(ROOT / p_rel)
        ff_mult = MEASURED_FF[design]

        for cooling in ("frontside", "backside_power"):
            for n in (2, 3, 4, 5, 6):
                st_n, r_op, tile_idx, side_um = load_stack_and_op(design, n, cooling)
                dyn = split.folded(dyn2, n)
                an_tt = split.folded(an2, n)
                an_ff = an_tt * ff_mult
                tile_um = round(side_um / grid_n, 3)

                # 1. Reliability (105C, 125C) vs Runaway across 25C, 45C, 85C ambient
                for t_amb in AMBIENTS_K:
                    for corner, an in (("TT", an_tt), ("FF", an_ff)):
                        rr = mext.reliability_vs_runaway(r_op, dyn, an, curve, t_amb)
                        rel_vs_run.append({
                            "design": design, "unit": unit_name, "cooling": cooling, "tiers": n,
                            "corner": corner, "t_amb_C": round(t_amb - 273.15, 1), **rr,
                        })

                if cooling == "frontside":
                    # 2. Local patch tolerance (explicit tile_side_um) at 85C TT
                    if n in (2, 4, 5):
                        lh = mext.local_hotspot_margin(r_op, dyn, an_tt, curve, T_AMB_HOT, n, grid_n=grid_n)
                        local_hot.append({
                            "design": design, "cooling": cooling, "tiers": n, "corner": "TT",
                            "tile_side_um": tile_um, **lh,
                        })

                    # 3. Coupled Vdd scaling at 45C & 85C (with kappa sensitivity check on 5T TT)
                    if n in (2, 4, 5, 6):
                        for t_amb in (T_AMB_TRANS, T_AMB_HOT):
                            for corner, an in (("TT", an_tt), ("FF", an_ff)):
                                v2 = mext.voltage_margin(r_op, dyn, an, curve, t_amb, p_exp=2.0)
                                v3 = mext.voltage_margin(r_op, dyn, an, curve, t_amb, p_exp=3.0)
                                row_v = {
                                    "design": design, "cooling": cooling, "tiers": n, "corner": corner,
                                    "t_amb_C": round(t_amb - 273.15, 1), "fixed_f_v2": v2, "dvfs_v3": v3,
                                }
                                if n == 5 and corner == "TT" and t_amb == T_AMB_HOT:
                                    row_v["kappa_sensitivity_v2_run"] = {
                                        f"k{kp:g}": round(
                                            mext.voltage_margin(r_op, dyn, an, curve, t_amb, kappa=kp, p_exp=2.0)["runaway"]["v_star"],
                                            4,
                                        )
                                        for kp in (0.0, 0.4, 0.8)
                                    }
                                voltage_rows.append(row_v)

                    # 4. Closed-form Perron variance across rho_tier in {0, 0.5, 1}, + n_mc = 200 on 2T (unique seeds)
                    if (design == "ibex" and n in (2, 4, 5)) or (design == "tpu" and n in (2, 5)):
                        n_mc = 200 if n == 2 else 0
                        seed = (100 if design == "ibex" else 200) + n
                        cp = mext.correlated_pvt_variance(
                            r_op, dyn, an_tt, curve, T_AMB_HOT, n, grid_n=grid_n,
                            sigma_ln=0.35, corr_lens_frac=(0.0, 0.25, 1.0, float("inf")),
                            cross_tier_rhos=(0.0, 0.5, 1.0), n_mc=n_mc, seed=seed, rtol=5e-3,
                        )
                        corr_pvt.append({"design": design, "cooling": cooling, "tiers": n, "corner": "TT", **cp})

                    # 5. Full-node 3D transient RC burst (Si + BEOL + bond + TIM + Cu lid) on converged stacks at 45C
                    if n in (2, 3, 4):
                        for corner, an in (("TT", an_tt), ("FF", an_ff)):
                            br = mext.full_node_transient_burst(st_n, tile_idx, dyn, an, curve, T_AMB_TRANS)
                            burst_rows.append({
                                "design": design, "cooling": cooling, "tiers": n, "corner": corner,
                                "t_amb_C": round(T_AMB_TRANS - 273.15, 1), **br,
                            })

                print(f"DONE {design:4s} {cooling:14s} {n}T ({time.perf_counter() - t0:.1f}s)", flush=True)
                _checkpoint(complete=False)

    # 3b. Real ASAP7 M8||M9 (0.0434 Ohm/sq) PDN impact reference on TPU W1 2T via o3dt.pathfind
    for pdn_on in (False, True):
        res_pf = pf.pathfind({
            "tiers": 2, "grid_n": 16, "pdn_enabled": pdn_on, "pdn_sheet_ohm": ASAP7_M8M9_OHM_SQ,
            "power_map": str(ROOT / UNIT_OF["tpu"][1]),
        })
        pdn_ref["pdn_on" if pdn_on else "pdn_off"] = {
            "best_orientation": res_pf["orientation"],
            "s_star_best": round(float(res_pf["s_star"]), 4),
            "s_star_other": round(float(res_pf["other_orientation"]["s_star"]), 4),
            "certified": bool(res_pf["certified"]),
        }
    pdn_ref["sheet_ohm_sq"] = ASAP7_M8M9_OHM_SQ
    pdn_ref["drop_pct"] = round(100.0 * (pdn_ref["pdn_on"]["s_star_best"] / pdn_ref["pdn_off"]["s_star_best"] - 1.0), 2)

    _checkpoint(complete=True)
    print(f"WROTE {p} in {round(time.perf_counter() - t0, 2)}s")


if __name__ == "__main__":
    main(sys.argv[1])
