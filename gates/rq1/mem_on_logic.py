"""Memory-on-logic (SRAM-on-logic vs logic-on-SRAM) thermal and certified runaway margin study (dry, no bar).

Compares symmetric logic-on-logic against SRAM-on-logic (SRAM on upper tier near sink) and logic-on-SRAM (logic on
upper tier near sink) on F2F and M3D stacks using verified operators and G92e ASAP7 leakage. Reports nominal per-tier
peak rise, certified s* at 300 K and 358.15 K, and the left-Perron sensitivity tier share z at the boundary.
Usage: python -B gates/rq1/mem_on_logic.py <out.json>
"""
import json
import sys
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
T_AMBS = (300.0, 358.15)
TPU_SCALE = 0.2082
SRAM_REGIMES = (
    ("sram_low", 0.10, 0.5),
    ("sram_mid", 0.10, 1.0),
    ("sram_leaky", 0.10, 2.0),
    ("sram_active", 0.25, 1.0),
)


def make_maps(dyn2, an2, orientation, alpha_dyn=0.10, alpha_leak=1.0):
    """Build two-tier (dyn, anchor) maps for logic-on-logic, sram-on-logic, or logic-on-sram."""
    m = len(dyn2) // 2
    ldyn = 0.5 * (dyn2[:m] + dyn2[m:])
    lan = 0.5 * (an2[:m] + an2[m:])
    if orientation == "logic_on_logic":
        return np.concatenate([ldyn, ldyn]), np.concatenate([lan, lan])
    sdyn = np.full(m, alpha_dyn * float(ldyn.sum()) / m, dtype=float)
    san = np.full(m, alpha_leak * float(lan.sum()) / m, dtype=float)
    if orientation == "sram_on_logic":
        return np.concatenate([ldyn, sdyn]), np.concatenate([lan, san])
    if orientation == "logic_on_sram":
        return np.concatenate([sdyn, ldyn]), np.concatenate([san, lan])
    raise ValueError(f"unknown orientation: {orientation}")


def eval_case(r_mat, dyn, an, curve, t_amb):
    """Return nominal per-tier peaks, certified s*, and left-Perron z tier shares at the boundary."""
    m = len(dyn) // 2
    r_op = runaway.operator(r_mat)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), s)
    b = None
    for lo in (1e-3, 1.3e-3, 7e-4):
        try:
            b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=lo, hi=1e6, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
            break
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    if b is None:
        raise RuntimeError("certified bracket did not converge on any initial lo")
    o = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_amb, max_it=800, T_cap=dp.T_CAP)
    if o.status != "converged":
        raise RuntimeError(f"fixed point at s_lo is {o.status}")
    _, D = et.rho(r_op, mk(b["s_lo"]), o.T)
    zr = et.perron(r_op.T * D[None, :])
    if zr is None:
        raise RuntimeError("Perron bracket did not close")
    z = np.asarray(zr[2], dtype=float)
    t_nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    if t_nom.status != "converged":
        raise RuntimeError(f"nominal fixed point is {t_nom.status}")
    dt = np.asarray(t_nom.T) - t_amb
    z_sum = float(np.sum(np.abs(z)))
    z_bot = float(np.sum(np.abs(z[:m])) / z_sum) if z_sum > 0 else 0.0
    return {
        "s_star": float(b["s_star"]),
        "s_lo": float(b["s_lo"]),
        "s_hi": float(b["s_hi"]),
        "certified": bool(dp.certified(b)),
        "bottom_peak_rise_K": float(dt[:m].max()),
        "upper_peak_rise_K": float(dt[m:].max()),
        "z_bottom_share": z_bot,
        "z_upper_share": 1.0 - z_bot,
        "power_W": float(dyn.sum()),
        "leak_anchor_W": float(an.sum()),
    }


def main(out_path):
    _, curve, curve_sha = load_leak_curve(G92E)
    designs = {
        "ibex_default": {
            "ops": {"f2f": "gates/m3d/runs/dry_v2/op_f2f", "m3d": "gates/m3d/runs/dry_v2/op_m3d_f0"},
            "power": "gates/m3d/runs/dry_v2/power/default",
            "scale": 1.0,
        },
        "ibex_crc32": {
            "ops": {"f2f": "gates/m3d/runs/dry_v2/op_f2f", "m3d": "gates/m3d/runs/dry_v2/op_m3d_f0"},
            "power": "gates/m3d/runs/dry_v2/power/crc32__w000",
            "scale": 1.0,
        },
        "tpu_w1": {
            "ops": {"f2f": "gates/rq6/runs/tpu_v1/op_f2f", "m3d": "gates/rq6/runs/tpu_v1/op_m3d"},
            "power": "gates/rq6/runs/tpu_v1/power/default",
            "scale": TPU_SCALE,
        },
    }
    doc = {
        "t_ambs_K": list(T_AMBS),
        "leak_curve_sha256": curve_sha,
        "tpu_dyn_scale": TPU_SCALE,
        "sram_regimes": [{"name": n, "alpha_dyn": ad, "alpha_leak": al} for n, ad, al in SRAM_REGIMES],
        "designs": {},
    }
    for dname, cfg in designs.items():
        dyn2, an2, _, pmeta = load_power_verified(cfg["power"])
        dyn2 = dyn2 * cfg["scale"]
        d_out = {"power_sha256": pmeta["power_sha256"], "stacks": {}}
        for sname, op_dir in cfg["ops"].items():
            r_mat, _, ometa = load_operator_verified(op_dir)
            s_out = {"operator_sha256": ometa["R_sha256"], "cases": {}}
            for t_amb in T_AMBS:
                tkey = f"{t_amb:g}K"
                base_d, base_a = make_maps(dyn2, an2, "logic_on_logic")
                base = eval_case(r_mat, base_d, base_a, curve, t_amb)
                s_out["cases"][f"logic_on_logic@{tkey}"] = base
                for rname, ad, al in SRAM_REGIMES:
                    for ori in ("sram_on_logic", "logic_on_sram"):
                        dm, am = make_maps(dyn2, an2, ori, ad, al)
                        res = eval_case(r_mat, dm, am, curve, t_amb)
                        res["s_ratio_vs_lol"] = res["s_star"] / base["s_star"]
                        res["z_sram_share"] = res["z_upper_share"] if ori == "sram_on_logic" else res["z_bottom_share"]
                        res["z_logic_share"] = 1.0 - res["z_sram_share"]
                        s_out["cases"][f"{ori}/{rname}@{tkey}"] = res
            d_out["stacks"][sname] = s_out
        doc["designs"][dname] = d_out
        print(f"done {dname}", flush=True)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1])
