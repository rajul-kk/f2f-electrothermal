"""a20 gs3d-stack-gate v2: real ASAP7 7nm synthesized tile_blend.v power + real low-htc passive-AR f2fet stack.

Replaces v1's literature 0.25 pJ/MAC and 8x-scaled R with:
1. OpenROAD/Yosys ASAP7 7nm RVT TT synthesis of rtl/tile_blend.v (area 353.42 um^2, crit path 2037.36 ps,
   29.08 mW at a 1000 ps STA clock, activity 0.25, 183.75 nW leakage @ 25 C). One PE does one blend per cycle, so
   that is 29.08 pJ per blend, and the unpipelined PE closes at 1 / 2037.36 ps = 490.8 MHz.
2. Explicit 3D FV passive-AR thermal operators built via f2fet.network from tpu_v1 stack_{f2f,m3d} with
   reduced convective sink htc (20x lower than desktop liquid sink).
Usage: python -B gates/a20_gs3d/gs3d_gate_v2.py <out.json>
"""
import copy
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs3d_gate as gg

REPO = gg.REPO
# Measured from OpenROAD/Yosys ASAP7 7nm RVT TT synthesis of gates/a20_gs3d/rtl/tile_blend.v
ASAP7_SYNTH = {
    "area_um2": 353.4192,
    "seq_area_pct": 3.54,
    "crit_path_ps": 2037.355,
    "p_dyn_1ghz_W": 0.0290793,
    "p_leak_25c_W": 1.837482e-7,
}
# Blend PEs per architecture: the arrays behind v1's peak rates (peak_tmacs at 4 MACs per blend and 1 GHz)
N_PE = {"planar_2d": 500, "f2f_lol": 1000, "f2f_sram_on_logic": 750, "f2f_logic_on_sram": 750, "m3d_sram_on_logic": 750}
PASSIVE_HTC_DIV = 20.0


def build_passive_ar_operator(stack_yaml, htc_div=PASSIVE_HTC_DIV):
    """Build real 3D FV passive-AR tile operator via f2fet.network with reduced heat-sink htc."""
    st = model.load(str(stack_yaml))
    st_ar = copy.deepcopy(st)
    st_ar.htc = st.htc / float(htc_div)
    net = nw.Network(st_ar)
    return nw.tile_operator(net), float(st.htc), float(st_ar.htc)


def pe_clock(synth):
    """(pJ per blend, max clock in Hz) of the synthesized PE: power at the 1000 ps STA clock x 1 ns, 1 / critical path."""
    return synth["p_dyn_1ghz_W"] * 1e3, 1e12 / synth["crit_path_ps"]


def eval_case_v2(arch, n_pe, scene, r_mat, base_dyn, base_an, curve, t_amb, e_blend_pj, f_pe_hz, sram_leak_mult=1.0):
    """Evaluate sustained FPS/W and certified s* using real ASAP7 PE energy and clock and an explicit 3D FV operator."""
    w = gg.scene_work(scene)
    blends = w["macs"] / 4.0   # scene_work counts 4 MACs per pixel blend
    dram_b = w["bytes_total"] * arch["dram_miss"]
    sram_b = w["bytes_total"] * (1.0 - arch["dram_miss"])
    t_comp = blends / (n_pe * f_pe_hz)
    t_mem = dram_b / (arch["bw_GBs"] * 1e9) + sram_b / (arch["bw_GBs"] * 4.0 * 1e9)
    fps_ideal = 1.0 / max(t_comp, t_mem)

    p_logic = blends * e_blend_pj * 1e-12 * fps_ideal
    p_sram = sram_b * arch["e_sram"] * 1e-12 * fps_ideal
    p_dram = dram_b * gg.E_DRAM_PJ_PER_B * 1e-12 * fps_ideal
    p_sys = p_logic + p_sram + p_dram

    scale_area = (0.0648 ** 2) / 4.0
    m = len(base_dyn) // 2
    pat = 0.5 * (base_dyn[:m] + base_dyn[m:])
    pat = pat / float(pat.sum())
    lan = 0.5 * (base_an[:m] + base_an[m:])
    sram_an = np.full(m, sram_leak_mult * float(lan.sum()) / m)

    lay = arch["layout"]
    if lay == "sram_on_logic":
        dyn = np.concatenate([pat * (p_logic * scale_area), np.full(m, (p_sram * scale_area) / m)])
        an = np.concatenate([lan, sram_an])
    elif lay == "logic_on_sram":
        dyn = np.concatenate([np.full(m, (p_sram * scale_area) / m), pat * (p_logic * scale_area)])
        an = np.concatenate([sram_an, lan])
    elif lay == "planar_2d":
        dyn = np.concatenate([pat * ((p_logic + p_sram) * scale_area), np.zeros(m)])
        an = np.concatenate([lan * 2.0, np.full(m, 1e-12)])
    else:
        dyn = np.concatenate([pat * (0.5 * (p_logic + p_sram) * scale_area)] * 2)
        an = np.concatenate([lan, lan])

    r_op = runaway.operator(r_mat)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), s)
    b = None
    for lo in (1e-4, 1.3e-4, 7e-5, 1e-3):
        try:
            b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=lo, hi=1e6, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
            break
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    pk = float(np.max(nom.T) - t_amb) if nom.status == "converged" else None
    throttle = min(1.0, b["s_star"] / gg.S_MIN)
    fps_sust = fps_ideal * throttle
    fpw = fps_sust / (p_sys * throttle + 1e-12)
    return {
        "fps_ideal": round(fps_ideal, 1), "p_logic_W": round(p_logic, 3), "p_sram_W": round(p_sram, 3),
        "p_dram_W": round(p_dram, 3), "p_total_sys_W": round(p_sys, 3),
        "s_star": round(float(b["s_star"]), 2), "certified": bool(dp.certified(b)),
        "nom_peak_rise_K": None if pk is None else round(pk, 2),
        "throttle": round(throttle, 4), "fps_sustained": round(fps_sust, 1), "fps_per_W": round(fpw, 2),
    }


def main(out_path, synth_json=None):
    t0 = time.perf_counter()
    synth_cfg = json.loads(Path(synth_json).read_text(encoding="utf-8")) if synth_json else ASAP7_SYNTH
    _, curve, curve_sha = load_leak_curve(gg.G92E)
    ops_nom, ops_ar, htc_info = {}, {}, {}
    for k in ("f2f", "m3d"):
        r_mat, _, _ = load_operator_verified(str(REPO / f"gates/rq6/runs/tpu_v1/op_{k}"))
        ops_nom[k] = r_mat
        r_ar, h_nom, h_ar = build_passive_ar_operator(REPO / f"gates/rq6/runs/tpu_v1/stack_{k}/stack.yaml")
        ops_ar[k] = r_ar
        htc_info[k] = {"htc_nom": round(h_nom, 1), "htc_passive_ar": round(h_ar, 1)}
    base_dyn, base_an, _, _ = load_power_verified(str(REPO / "gates/rq6/runs/tpu_v1/power/default"))

    rtl_ver = gg.verify_tile_blend_rtl()
    e_blend, f_pe = pe_clock(synth_cfg)
    regimes = {}
    specs = (
        ("active_edge_358K", ops_nom, 358.15, 1.0),
        ("passive_ar_leaky_358K", ops_ar, 358.15, 2.0),
    )
    for rname, op_dict, tamb, lmult in specs:
        regimes[rname] = {}
        for sc in gg.HELD_OUT_SCENES:
            regimes[rname][sc["name"]] = {}
            for aname, acfg in gg.ARCHS.items():
                regimes[rname][sc["name"]][aname] = eval_case_v2(
                    acfg, N_PE[aname], sc, op_dict[acfg["op"]], base_dyn, base_an, curve, tamb, e_blend, f_pe, lmult
                )
        for s in regimes[rname]:
            r2d = regimes[rname][s]["planar_2d"]
            rf2f = regimes[rname][s]["f2f_sram_on_logic"]
            rlos = regimes[rname][s]["f2f_logic_on_sram"]
            rm3d = regimes[rname][s]["m3d_sram_on_logic"]
            print(f"{rname}/{s}: 2D={r2d['fps_per_W']} (s*={r2d['s_star']},pL={r2d['p_logic_W']}W) "
                  f"F2F_SoL={rf2f['fps_per_W']} ({rf2f['fps_per_W']/r2d['fps_per_W']:.2f}x,s*={rf2f['s_star']},thr={rf2f['throttle']}) "
                  f"F2F_LoS=(s*={rlos['s_star']}) M3D={rm3d['fps_per_W']} ({rm3d['fps_per_W']/r2d['fps_per_W']:.2f}x,s*={rm3d['s_star']},thr={rm3d['throttle']})", flush=True)

    doc = {
        "asap7_synth": synth_cfg,
        "pe": {"e_blend_pj": round(e_blend, 4), "f_max_MHz": round(f_pe / 1e6, 2), "n_pe": N_PE},
        "htc_info": htc_info,
        "leak_curve_sha256": curve_sha,
        "rtl_verification": rtl_ver,
        "regimes": regimes,
    }
    doc["evaluation"] = gg.evaluate_gate(doc)
    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("A20_V2_VERDICT:", json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
