"""cert-pdn dry (gates/cert/pdn_draft.md): coupled supply-thermal margin on f2fet's F2F stack with G4c's as-built
per-tier grids (PDNSim's own network) and the same grids weakened to a 10% IR budget at the uncoupled s*.

Usage: python -B gates/cert/pdn_dry.py <dry_v2 run dir> <pdn export dir> <out dir> [kappa,kappa,...] [unit ...]
"""
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g2 as g2
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import pdn
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dry/c4"))
import pgspice  # noqa: E402

G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
UNITS = ("default", "crc32__w000", "idle__w000")
AMBIENTS = (300.0, 358.15)
N, RTOL, BUDGET = 16, 1e-3, 0.10
TIERS = {"bot": ("BOT_VDD", "BOT_VSS"), "up": ("TOP_VDD", "TOP_VSS")}


def tier_transfer(export, nets, die, dbu):
    """A (N^2 x N^2) of one tier, VDD plus VSS, with each net's tile currents and checks."""
    A, rows = 0.0, {}
    pitch = g2.PAD_UM / N
    for net in nets:
        names, edges, sinks, sources = pgspice.read_spice(export / f"pg_{net}.sp")
        nodes = np.fromiter(sinks, int)
        xy = np.array([pgspice.parse_name(names[k])[2:] for k in nodes], float) / dbu - np.array(die[:2]) / dbu
        if xy.min() < 0 or xy.max() >= g2.PAD_UM:
            raise ValueError(f"{net}: sink outside the {g2.PAD_UM} um padded die")
        tile = (np.floor(xy[:, 1] / pitch) * N + np.floor(xy[:, 0] / pitch)).astype(int)
        a, per_tile = pdn.transfer(len(names), edges, sources, nodes, tile, np.fromiter(sinks.values(), float), N * N)
        A = A + a
        rows[net] = {"nodes": len(names), "edges": len(edges[0]), "sources": len(sources), "sinks": len(nodes),
                     "current_A": float(per_tile.sum()), "tile_current_A": per_tile.tolist(),
                     "parity_vs_pdnsim": pgspice.compare(str(export), net, dbu)}
    return A, rows


def main(argv):
    run, export, out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    kappas = [float(k) for k in argv[3].split(",")] if len(argv) > 3 else [0.0]
    units = argv[4:] or UNITS
    out.mkdir(parents=True, exist_ok=False)
    m = re.search(r"^DIE (-?\d+) (-?\d+) (-?\d+) (-?\d+) DBU (\d+)", (export / "export.log").read_text(), re.M)
    die, dbu = [int(v) for v in m.groups()[:4]], int(m[5])
    t0 = time.monotonic()
    blocks = {t: tier_transfer(export, nets, die, dbu) for t, nets in TIERS.items()}
    A = np.zeros((2 * N * N, 2 * N * N))
    A[:N * N, :N * N], A[N * N:, N * N:] = blocks["bot"][0], blocks["up"][0]
    np.savez_compressed(out / "transfer.npz", A=A)
    doc = {"budget": BUDGET, "rtol": RTOL, "kappas": kappas, "v_nom": pdn.V_NOM, "v_floor": pdn.V_FLOOR,
           "tcr_per_K": pdn.TCR_PER_K, "die_dbu": die, "dbu": dbu, "transfer_s": time.monotonic() - t0,
           "nets": {n: r for t in blocks.values() for n, r in t[1].items()}, "units": {}}

    r_mat, _, _ = load_operator_verified(run / "op_f2f")
    r_op = runaway.operator(r_mat)
    _, curve, doc["leak_curve_sha256"] = load_leak_curve(G92E)
    for u in units:
        dyn, anchor, _, meta = load_power_verified(run / "power" / u)
        mk = lambda s, an=anchor: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), s)
        row = doc["units"][u] = {"power_sha256": meta["power_sha256"], "dyn_W": float(dyn.sum())}
        for t_amb in AMBIENTS:
            ref = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-2, hi=1e6, rtol=RTOL, max_it=dp.MAX_IT, t_cap=dp.T_CAP)
            T = runaway.classify(r_op, dyn, mk(ref["s_lo"]), t_amb, max_it=dp.MAX_IT, T_cap=dp.T_CAP).T
            i_ref = (dyn + mk(ref["s_lo"]).tiles(T)) / pdn.V_NOM
            d_ref = A @ i_ref
            grids = {"none": 0 * A, "as_built": A, "sized": A * BUDGET * pdn.V_NOM / d_ref.max()}
            cell = row[f"{t_amb:g}K"] = {"uncoupled": ref, "as_built_d_at_ref_max_V": float(d_ref.max()),
                                         "sized_factor": float(BUDGET * pdn.V_NOM / d_ref.max())}
            for g, Ag in grids.items():
                for kappa in kappas if g != "none" else [0.0]:
                    t1 = time.monotonic()
                    make = lambda s, Ag=Ag, kappa=kappa: pdn.Coupled(r_op, Ag, dyn, mk(s), t_amb, kappa)
                    s0 = ref["s_star"]
                    lo, top, hi = pdn.critical_scale(make, lo=s0 / 2, hi=s0 * (8 if kappa else 2), rtol=RTOL)
                    _, x = pdn.safe(make(lo), dp.T_CAP)
                    cell[f"{g}|kappa{kappa:g}"] = {"s_lo": lo, "s_top": top, "s_hi": hi, "ratio_to_uncoupled": lo / ref["s_lo"],
                                                   "peak_T_K": float(x[0].max()), "max_d_V": float(x[1].max()),
                                                   "wall_s": time.monotonic() - t1}
                    print(u, f"{t_amb:g}K", g, kappa, json.dumps(cell[f"{g}|kappa{kappa:g}"]), flush=True)
        (out / "pdn_dry.json").write_text(json.dumps(doc, indent=1))
    doc["complete"] = True
    (out / "pdn_dry.json").write_text(json.dumps(doc, indent=1))
    print("CERT_PDN_DRY_DONE")


if __name__ == "__main__":
    main(sys.argv[1:])
