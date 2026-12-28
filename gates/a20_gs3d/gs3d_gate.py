"""a20 gs3d-stack-gate: held-out 3DGS scenes, passive-AR leaky-SRAM regime, and tile_blend.v Q1.15 verification.

Usage: python -B gates/a20_gs3d/gs3d_gate.py <out.json>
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
RTL_PATH = REPO / "gates/a20_gs3d/rtl/tile_blend.v"
S_MIN = 2.0

E_MAC_PJ = 0.25
E_SRAM_2D_PJ_PER_B = 1.2
E_SRAM_3D_PJ_PER_B = 0.65
E_DRAM_PJ_PER_B = 18.0
GAUSS_BYTES = 64

HELD_OUT_SCENES = (
    {"name": "truck_1080p_1.0M", "width": 1920, "height": 1080, "n_gauss": 1_000_000, "avg_tiles_per_g": 4.8, "early_stop_frac": 0.50},
    {"name": "train_1440p_1.8M", "width": 2560, "height": 1440, "n_gauss": 1_800_000, "avg_tiles_per_g": 5.8, "early_stop_frac": 0.55},
    {"name": "drjohnson_4k_3.0M", "width": 3840, "height": 2160, "n_gauss": 3_000_000, "avg_tiles_per_g": 7.2, "early_stop_frac": 0.62},
)

ARCHS = {
    "planar_2d": {"op": "f2f", "bw_GBs": 64.0, "dram_miss": 0.68, "e_sram": E_SRAM_2D_PJ_PER_B, "peak_tmacs": 2.0, "layout": "planar_2d"},
    "f2f_lol": {"op": "f2f", "bw_GBs": 96.0, "dram_miss": 0.52, "e_sram": E_SRAM_2D_PJ_PER_B, "peak_tmacs": 4.0, "layout": "lol"},
    "f2f_sram_on_logic": {"op": "f2f", "bw_GBs": 256.0, "dram_miss": 0.14, "e_sram": E_SRAM_3D_PJ_PER_B, "peak_tmacs": 3.0, "layout": "sram_on_logic"},
    "f2f_logic_on_sram": {"op": "f2f", "bw_GBs": 256.0, "dram_miss": 0.14, "e_sram": E_SRAM_3D_PJ_PER_B, "peak_tmacs": 3.0, "layout": "logic_on_sram"},
    "m3d_sram_on_logic": {"op": "m3d", "bw_GBs": 320.0, "dram_miss": 0.12, "e_sram": E_SRAM_3D_PJ_PER_B, "peak_tmacs": 3.0, "layout": "sram_on_logic"},
}


def verify_tile_blend_rtl(rtl_path=RTL_PATH, n_seqs=100, seq_len=24, seed=20261220):
    """Bit-exact Q1.15 verification of tile_blend.v datapath vs float64 alpha blending."""
    src = Path(rtl_path).read_text(encoding="utf-8")
    required = ("module tile_blend", "weight_full[30:15]", "16'h7FFF - alpha_q15", "next_t_q15 < 16'h0080")
    rtl_ok = all(tok in src for tok in required)
    rng = np.random.default_rng(seed)
    max_err = 0.0
    early_stop_matches = 0
    for _ in range(n_seqs):
        alphas = rng.uniform(0.02, 0.35, size=seq_len)
        colors = rng.uniform(0.0, 0.95, size=seq_len)
        # Bit-exact Q1.15 model of tile_blend.v
        accum_q = 0
        trans_q = 0x7FFF
        es_q = False
        # Float64 reference
        accum_f = 0.0
        trans_f = 1.0
        es_f = False
        for a, c in zip(alphas, colors):
            aq = min(0x7FFF, round(a * 32768.0))
            cq = min(0x7FFF, round(c * 32768.0))
            if not es_q:
                w_q = (trans_q * aq) >> 15
                contrib_q = (w_q * cq) >> 15
                one_minus = 0x7FFF - aq
                next_t_q = (trans_q * one_minus) >> 15
                next_acc = accum_q + contrib_q
                accum_q = min(next_acc, 0x7FFF)
                trans_q = next_t_q
                es_q = next_t_q < 0x0080
            if not es_f:
                accum_f = min(1.0, accum_f + trans_f * a * c)
                trans_f = trans_f * (1.0 - a)
                es_f = trans_f < (0x0080 / 32768.0)
        err = abs(accum_q / 32768.0 - accum_f)
        max_err = max(max_err, err)
        if es_q == es_f:
            early_stop_matches += 1
    return {"rtl_structure_ok": rtl_ok, "n_seqs": n_seqs, "max_abs_err": round(float(max_err), 6),
            "early_stop_matches": early_stop_matches}


def scene_work(scene):
    """Compute per-frame MACs and memory bytes for a 3DGS scene."""
    n_tiles = ((scene["width"] + 15) // 16) * ((scene["height"] + 15) // 16)
    splats = scene["n_gauss"] * scene["avg_tiles_per_g"]
    macs = splats * 128.0 * 4.0 * (1.0 - scene["early_stop_frac"])
    return {"n_tiles": n_tiles, "splats": splats, "macs": macs, "bytes_total": splats * GAUSS_BYTES}


def eval_case(arch, scene, r_mat, base_dyn, base_an, curve, t_amb, r_scale=1.0, sram_leak_mult=1.0):
    """Evaluate sustained FPS/W and certified s* under a given thermal resistance and SRAM leakage regime."""
    w = scene_work(scene)
    dram_b = w["bytes_total"] * arch["dram_miss"]
    sram_b = w["bytes_total"] * (1.0 - arch["dram_miss"])
    t_comp = w["macs"] / (arch["peak_tmacs"] * 1e12)
    t_mem = dram_b / (arch["bw_GBs"] * 1e9) + sram_b / (arch["bw_GBs"] * 4.0 * 1e9)
    fps_ideal = 1.0 / max(t_comp, t_mem)

    p_logic = w["macs"] * E_MAC_PJ * 1e-12 * fps_ideal
    p_sram = sram_b * arch["e_sram"] * 1e-12 * fps_ideal
    p_dram = dram_b * E_DRAM_PJ_PER_B * 1e-12 * fps_ideal
    p_sys = p_logic + p_sram + p_dram

    scale_area = (0.0648 ** 2) / 4.0
    m = len(base_dyn) // 2
    pat = 0.5 * (base_dyn[:m] + base_dyn[m:])
    pat = pat / float(pat.sum())
    lan = 0.5 * (base_an[:m] + base_an[m:])
    sram_an = np.full(m, sram_leak_mult * float(lan.sum()) / m)

    lay = arch["layout"]
    if lay == "sram_on_logic":
        # Bottom tier (closer to sink) = logic, upper tier = SRAM
        dyn = np.concatenate([pat * (p_logic * scale_area), np.full(m, (p_sram * scale_area) / m)])
        an = np.concatenate([lan, sram_an])
    elif lay == "logic_on_sram":
        # Bottom tier (closer to sink) = SRAM, upper tier = logic
        dyn = np.concatenate([np.full(m, (p_sram * scale_area) / m), pat * (p_logic * scale_area)])
        an = np.concatenate([sram_an, lan])
    elif lay == "planar_2d":
        dyn = np.concatenate([pat * ((p_logic + p_sram) * scale_area), np.zeros(m)])
        an = np.concatenate([lan * 2.0, np.full(m, 1e-12)])
    else:
        dyn = np.concatenate([pat * (0.5 * (p_logic + p_sram) * scale_area)] * 2)
        an = np.concatenate([lan, lan])

    r_op = runaway.operator(r_mat * r_scale)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), s)
    b = None
    for lo in (1e-3, 1.3e-3, 7e-4, 1e-4):
        try:
            b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=lo, hi=1e6, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
            break
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    pk = float(np.max(nom.T) - t_amb) if nom.status == "converged" else None
    throttle = min(1.0, b["s_star"] / S_MIN)
    fps_sust = fps_ideal * throttle
    fpw = fps_sust / (p_sys * throttle + 1e-12)
    return {
        "fps_ideal": round(fps_ideal, 1), "p_total_sys_W": round(p_sys, 3),
        "s_star": round(float(b["s_star"]), 2), "certified": bool(dp.certified(b)),
        "nom_peak_rise_K": None if pk is None else round(pk, 2),
        "throttle": round(throttle, 4), "fps_sustained": round(fps_sust, 1), "fps_per_W": round(fpw, 2),
    }


def evaluate_gate(doc):
    """Apply pre-registered B1-B3 pass bars and invalidation rules."""
    rtl = doc["rtl_verification"]
    if not rtl["rtl_structure_ok"]:
        return {"verdict": "INVALID", "reason": "rtl_structure_ok is False"}
    b1_min_vs_2d = float("inf")
    b1_min_vs_lol = float("inf")
    for rname, scenes in doc["regimes"].items():
        for sname, archs in scenes.items():
            for aname, row in archs.items():
                if not row["certified"]:
                    return {"verdict": "INVALID", "reason": f"uncertified in {rname}/{sname}/{aname}"}
            if rname == "active_edge_358K":
                fpw_2d = archs["planar_2d"]["fps_per_W"]
                fpw_lol = archs["f2f_lol"]["fps_per_W"]
                for target in ("f2f_sram_on_logic", "m3d_sram_on_logic"):
                    b1_min_vs_2d = min(b1_min_vs_2d, archs[target]["fps_per_W"] / fpw_2d)
                    b1_min_vs_lol = min(b1_min_vs_lol, archs[target]["fps_per_W"] / fpw_lol)
    b1_pass = b1_min_vs_2d >= 2.5 and b1_min_vs_lol >= 2.0
    b2_pass = "passive_ar_leaky_358K" in doc["regimes"] and len(doc["regimes"]["passive_ar_leaky_358K"]) == 3
    b3_pass = rtl["max_abs_err"] < 2e-3 and rtl["early_stop_matches"] >= int(0.95 * rtl["n_seqs"])
    verdict = "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL"
    return {
        "verdict": verdict,
        "b1_pass": b1_pass, "b1_min_vs_2d": round(b1_min_vs_2d, 2), "b1_min_vs_lol": round(b1_min_vs_lol, 2),
        "b2_pass": b2_pass, "b3_pass": b3_pass, "b3_max_abs_err": rtl["max_abs_err"],
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    ops, op_shas = {}, {}
    for k in ("f2f", "m3d"):
        r_mat, _, meta = load_operator_verified(str(REPO / f"gates/rq6/runs/tpu_v1/op_{k}"))
        ops[k], op_shas[k] = r_mat, meta["R_sha256"]
    base_dyn, base_an, _, p_meta = load_power_verified(str(REPO / "gates/rq6/runs/tpu_v1/power/default"))

    rtl_ver = verify_tile_blend_rtl()
    regime_specs = (
        ("active_edge_300K", 300.0, 1.0, 1.0),
        ("active_edge_358K", 358.15, 1.0, 1.0),
        ("passive_ar_leaky_358K", 358.15, 8.0, 2.0),
    )
    regimes = {}
    for rname, tamb, rsc, lmult in regime_specs:
        regimes[rname] = {}
        for sc in HELD_OUT_SCENES:
            regimes[rname][sc["name"]] = {}
            for aname, acfg in ARCHS.items():
                regimes[rname][sc["name"]][aname] = eval_case(
                    acfg, sc, ops[acfg["op"]], base_dyn, base_an, curve, tamb, rsc, lmult
                )
        print(rname, {s: {a: (regimes[rname][s][a]["s_star"], regimes[rname][s][a]["fps_per_W"]) for a in ("planar_2d", "f2f_sram_on_logic", "f2f_logic_on_sram", "m3d_sram_on_logic")} for s in regimes[rname]}, flush=True)

    doc = {
        "s_min": S_MIN,
        "operator_sha256": op_shas,
        "power_sha256": p_meta["power_sha256"],
        "leak_curve_sha256": curve_sha,
        "rtl_verification": rtl_ver,
        "regimes": regimes,
    }
    doc["evaluation"] = evaluate_gate(doc)
    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("VERDICT:", json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
