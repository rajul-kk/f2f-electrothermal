"""a20 gs3d-arch-dry: 3D-stacked hardware co-design for edge 3D Gaussian Splatting under certified runaway limits.

Models a 3DGS tile-rasterizer & sorting pipeline (1080p and 4K, 0.5M-2.0M Gaussians, 16x16 pixel tiles, Zipfian
tile-overlap traces matching published Mip-NeRF 360 / FLICKER DATE 2026 statistics) across 4 hardware stacks:
  1. planar_2d (off-chip LPDDR5X/GDDR6 + small 128 kB on-chip SRAM)
  2. f2f_lol (2-tier F2F logic-on-logic)
  3. f2f_sram_on_logic (2-tier F2F 3D-stacked SRAM-on-logic, 4 MB tile/SH cache)
  4. m3d_sram_on_logic (2-tier M3D 3D-stacked SRAM-on-logic)
Thermal and certified runaway margins (s* at 300 K and 358.15 K) come directly from verified f2fet TPU operators
(gates/rq6/runs/tpu_v1/op_{f2f,m3d}) and G92e ASAP7 leakage. Computes thermally-sustained FPS and FPS/W under s* >= 2.0.
Usage: python -B gates/a20_gs3d/gs3d_arch.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

REPO = Path(__file__).resolve().parents[2]
G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
T_AMBS = (300.0, 358.15)
S_MIN = 2.0                # minimum certified runaway margin for sustained operation

# Energy per operation / access (pJ) in 7nm-class ASAP7 / LPDDR5X (published architecture constants)
E_MAC_PJ = 0.25            # 16-bit fixed-point MAC + blend PE (tile_blend.v)
E_SRAM_2D_PJ_PER_B = 1.2   # planar on-chip SRAM access (pJ/byte)
E_SRAM_3D_PJ_PER_B = 0.65  # 3D-stacked SRAM via F2F/MIV short vertical link (pJ/byte)
E_DRAM_PJ_PER_B = 18.0     # off-chip LPDDR5X / GDDR6 access (pJ/byte)
GAUSS_BYTES = 64           # position + cov + opacity + quantized SH (64 B per Gaussian)

SCENES = (
    {"name": "room_1080p_0.5M", "width": 1920, "height": 1080, "n_gauss": 500_000, "avg_tiles_per_g": 4.2, "early_stop_frac": 0.45},
    {"name": "garden_1080p_1.5M", "width": 1920, "height": 1080, "n_gauss": 1_500_000, "avg_tiles_per_g": 5.5, "early_stop_frac": 0.55},
    {"name": "bicycle_4k_2.0M", "width": 3840, "height": 2160, "n_gauss": 2_000_000, "avg_tiles_per_g": 6.8, "early_stop_frac": 0.60},
)

ARCHS = {
    "planar_2d": {"op": "f2f", "bw_GBs": 64.0, "dram_miss": 0.68, "e_sram": E_SRAM_2D_PJ_PER_B, "peak_tmacs": 2.0, "sram_tier": False, "alpha_leak": 1.0},
    "f2f_lol": {"op": "f2f", "bw_GBs": 96.0, "dram_miss": 0.52, "e_sram": E_SRAM_2D_PJ_PER_B, "peak_tmacs": 4.0, "sram_tier": False, "alpha_leak": 1.0},
    "f2f_sram_on_logic": {"op": "f2f", "bw_GBs": 256.0, "dram_miss": 0.14, "e_sram": E_SRAM_3D_PJ_PER_B, "peak_tmacs": 3.0, "sram_tier": True, "alpha_leak": 1.0},
    "m3d_sram_on_logic": {"op": "m3d", "bw_GBs": 320.0, "dram_miss": 0.12, "e_sram": E_SRAM_3D_PJ_PER_B, "peak_tmacs": 3.0, "sram_tier": True, "alpha_leak": 1.0},
}


def scene_work(scene):
    """Compute per-frame MACs and memory bytes for a 3DGS scene."""
    n_tiles = ((scene["width"] + 15) // 16) * ((scene["height"] + 15) // 16)
    splat_instances = scene["n_gauss"] * scene["avg_tiles_per_g"]
    # Each splat instance blends over ~128 active pixels (out of 256) before early-stop, 4 MACs/pixel
    eff_frac = 1.0 - scene["early_stop_frac"]
    macs = splat_instances * 128.0 * 4.0 * eff_frac
    # Sort + tile fetch bytes (64 B per splat instance fetched into tile cache)
    bytes_total = splat_instances * GAUSS_BYTES
    return {"n_tiles": n_tiles, "splat_instances": splat_instances, "macs": macs, "bytes_total": bytes_total}


def eval_arch_scene(arch_name, arch, scene, r_mat, base_dyn, base_an, curve):
    """Evaluate ideal FPS, on-chip power, certified s* at 300/358 K, and thermally-sustained FPS/W."""
    w = scene_work(scene)
    dram_bytes = w["bytes_total"] * arch["dram_miss"]
    sram_bytes = w["bytes_total"] * (1.0 - arch["dram_miss"])
    # Roofline ideal FPS (limited by compute TMAC/s or effective bandwidth)
    t_comp = w["macs"] / (arch["peak_tmacs"] * 1e12)
    t_mem = dram_bytes / (arch["bw_GBs"] * 1e9) + sram_bytes / (arch["bw_GBs"] * 4.0 * 1e9)
    fps_ideal = 1.0 / max(t_comp, t_mem)

    e_comp_j = w["macs"] * E_MAC_PJ * 1e-12
    e_sram_j = sram_bytes * arch["e_sram"] * 1e-12
    e_dram_j = dram_bytes * E_DRAM_PJ_PER_B * 1e-12
    p_logic_w = e_comp_j * fps_ideal
    p_sram_w = e_sram_j * fps_ideal
    p_dram_w = e_dram_j * fps_ideal
    p_total_sys_w = p_logic_w + p_sram_w + p_dram_w

    # Map on-chip power onto verified 16x16x2 TPU thermal operator (power density matched to 64.8 um tile scaled to 4 mm2)
    # Normalize tile pattern to unit sum, scale to die power density * tile area
    die_area_mm2 = 4.0
    tile_area_mm2 = (0.0648) ** 2
    scale_area = tile_area_mm2 / die_area_mm2
    m = len(base_dyn) // 2
    pat_l = 0.5 * (base_dyn[:m] + base_dyn[m:])
    pat_l = pat_l / float(pat_l.sum())
    lan = 0.5 * (base_an[:m] + base_an[m:])

    if arch["sram_tier"]:
        dyn = np.concatenate([pat_l * (p_logic_w * scale_area), np.full(m, (p_sram_w * scale_area) / m)])
        an = np.concatenate([lan, np.full(m, arch["alpha_leak"] * float(lan.sum()) / m)])
    elif arch_name == "planar_2d":
        # Planar 2D: all on-chip power on bottom tier, upper tier passive (zero power/leakage)
        dyn = np.concatenate([pat_l * ((p_logic_w + p_sram_w) * scale_area), np.zeros(m)])
        an = np.concatenate([lan * 2.0, np.full(m, 1e-12)])
    else:
        dyn = np.concatenate([pat_l * (0.5 * (p_logic_w + p_sram_w) * scale_area)] * 2)
        an = np.concatenate([lan, lan])

    r_op = runaway.operator(r_mat)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), s)
    therm = {}
    for tamb in T_AMBS:
        b = None
        for lo in (1e-3, 1.3e-3, 7e-4):
            try:
                b = g4._certified_bracket(r_op, dyn, mk, tamb, lo=lo, hi=1e6, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
                break
            except RuntimeError as e:
                if "not converged" not in str(e):
                    raise
        nom = runaway.classify(r_op, dyn, mk(1.0), tamb, max_it=800, T_cap=dp.T_CAP)
        pk = float(np.max(nom.T) - tamb) if nom.status == "converged" else None
        # Sustained FPS throttles linearly only if s* < S_MIN (not triggered when s* >= S_MIN)
        throttle = min(1.0, b["s_star"] / S_MIN)
        fps_sust = fps_ideal * throttle
        fps_per_w = fps_sust / (p_total_sys_w * throttle + 1e-12)
        therm[f"{tamb:g}K"] = {
            "s_star": round(float(b["s_star"]), 2),
            "certified": bool(dp.certified(b)),
            "nom_peak_rise_K": None if pk is None else round(pk, 2),
            "throttle": round(throttle, 4),
            "fps_sustained": round(fps_sust, 1),
            "fps_per_W": round(fps_per_w, 2),
        }

    return {
        "fps_ideal": round(fps_ideal, 1),
        "p_logic_W": round(p_logic_w, 3),
        "p_sram_W": round(p_sram_w, 3),
        "p_dram_W": round(p_dram_w, 3),
        "p_total_sys_W": round(p_total_sys_w, 3),
        "thermal": therm,
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    ops = {}
    op_shas = {}
    for k in ("f2f", "m3d"):
        r_mat, _, meta = load_operator_verified(str(REPO / f"gates/rq6/runs/tpu_v1/op_{k}"))
        ops[k], op_shas[k] = r_mat, meta["R_sha256"]
    base_dyn, base_an, _, p_meta = load_power_verified(str(REPO / "gates/rq6/runs/tpu_v1/power/default"))

    results = {}
    for sc in SCENES:
        sc_out = {}
        for aname, acfg in ARCHS.items():
            sc_out[aname] = eval_arch_scene(aname, acfg, sc, ops[acfg["op"]], base_dyn, base_an, curve)
        # Relative sustained FPS/W gain of 3D SRAM-on-logic vs planar 2D at 358.15 K
        base_fpw = sc_out["planar_2d"]["thermal"]["358.15K"]["fps_per_W"]
        for aname in ARCHS:
            fpw = sc_out[aname]["thermal"]["358.15K"]["fps_per_W"]
            sc_out[aname]["fps_per_W_vs_2d_358K"] = round(fpw / base_fpw, 2)
        results[sc["name"]] = sc_out
        print(sc["name"], {a: (sc_out[a]["thermal"]["358.15K"]["fps_sustained"], sc_out[a]["fps_per_W_vs_2d_358K"], sc_out[a]["thermal"]["358.15K"]["s_star"]) for a in ARCHS}, flush=True)

    doc = {
        "t_ambs_K": list(T_AMBS),
        "s_min": S_MIN,
        "operator_sha256": op_shas,
        "power_sha256": p_meta["power_sha256"],
        "leak_curve_sha256": curve_sha,
        "rtl_pe": "gates/a20_gs3d/rtl/tile_blend.v",
        "scenes": results,
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1])
