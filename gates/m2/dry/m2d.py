"""M2d dry study: the monolithic-3D thermal stack against the face-to-face one, on G2's n16 Ibex package (no bars).

    python -B gates/m2/dry/m2d.py operators OUT    (in G2's solver image)  one PACT operator R per stack variant
    python -B gates/m2/dry/m2d.py ice OUT          (in G2's solver image)  3D-ICE on one window, against R @ P
    python -B gates/m2/dry/m2d.py fields OUT       (host, OpenTSense on PYTHONPATH)  fixed points and s* per window

Variants of G4's pinned n16 stack (G2 dry v2 bundle, `G4_DRY_V1_OPERATOR_PINS`), layers listed from the sink side:
- f2f:          lid, tim, upper Si 50 um, upper BEOL, hybrid bond, bottom BEOL, bottom Si 100 um (G2 as built; control)
- f2f_flip:     the same dies with the sink on the bottom die's bulk (separates orientation from stack change)
- m3d:          flip-chip monolithic (Samal et al., DAC 2014, Fig. 1): lid, tim, bottom Si 100 um (handle bulk with
                the first tier), bottom BEOL, ILD 0.1 um SiO2 k 1.38 (their Table 1), upper device layer 0.03 um,
                upper BEOL
- m3d_t500:     m3d with a 0.5 um upper device layer
- m3d_faceup:   the monolithic stack with the sink on the upper tier's BEOL
Kept from G2 on purpose: materials (Si k 130 vs Samal's 141), the bottom tier's 100 um silicon (Samal: 75 um), BEOL
films, package, coefficient. Tier names stay logical: `upper` is the second-built (thin in M3D) tier, as in M2a.
Power: G3 TT maps of the train and cal windows (G5's population, no test windows), placed as in the F2F layout.
"""
import copy
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "gates" / "g4"))
import dry_loop as g4
from opentsense.stack import model

STACK = ROOT / "gates" / "g2" / "record" / "2026-11-22_dry_v2" / "bundle" / "n16" / "stack.yaml"
PINS = g4.G4_DRY_V1_OPERATOR_PINS["n16"]
ILD = model.Material(1.38, 2.0e6)   # Samal et al. Table 1; cv unused (steady state only)
VARIANTS = ("f2f", "f2f_flip", "m3d", "m3d_t500", "m3d_faceup")
ICE_UNIT = "crc32/w000"


def variant(base, name):
    """G2's stack with its die-stack layers reordered and the F2F-only layers swapped for monolithic ones."""
    st = copy.deepcopy(base)
    st.name = f"m2d_{name}"
    lay = {layer.name: layer for layer in st.layers}
    lid, tim = lay["lid"], lay["tim"]
    up, up_beol, hyb, bot_beol, bot = (lay[k] for k in ("upper", "upper_beol", "hybrid", "bottom_beol", "bottom"))
    if name == "f2f":
        return st
    if name == "f2f_flip":
        bot.source_side, up.source_side = "bottom", "top"
        st.layers = [lid, tim, bot, bot_beol, hyb, up_beol, up]
        return st
    st.materials["ild"] = ILD
    ild = copy.deepcopy(hyb)
    ild.name, ild.thickness_um = "ild", 0.1
    ild.regions = [model.Region("ild", r.rect_um) for r in hyb.regions]
    t = 0.5 if name == "m3d_t500" else 0.03
    up.thickness_um, up.source_um, up.n_sub = t, t / 2, 1
    if name in ("m3d", "m3d_t500"):
        bot.source_side, up.source_side = "bottom", "bottom"
        st.layers = [lid, tim, bot, bot_beol, ild, up, up_beol]
    elif name == "m3d_faceup":
        bot.source_side, up.source_side = "top", "top"
        st.layers = [lid, tim, up_beol, up, ild, bot_beol, bot]
    else:
        raise ValueError(name)
    return st


def stacks():
    g4.verify_file(STACK, PINS["stack_sha256"])
    base = model.load(STACK)
    return {name: variant(base, name).validate() for name in VARIANTS}


def operators_main(out):
    out = Path(out)
    for name, st in stacks().items():
        d = out / "operators" / name
        d.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        R = g4._build_pact_operator(st, d / "work")
        np.savez(d / "R.npz", R=R)
        rec = {"variant": name, "layers": [[x.name, x.thickness_um, x.source_side] for x in st.layers],
               "R_sha256": g4.digest_file(d / "R.npz"), "wall_s": time.perf_counter() - t0}
        if name == "f2f":   # control: G2's stack, rebuilt here, must give G4's pinned operator
            pinned = np.load(ROOT / "gates/g4/record/2026-11-22_dry_v1/operators/n16/R.npz")["R"]
            rec["control_max_rel"] = float(np.abs(R - pinned).max() / np.abs(pinned).max())
        g4.write_json_atomic(d / "receipt.json", rec)
        print(name, f"{rec['wall_s']:.1f}s", rec.get("control_max_rel", ""), flush=True)


def full_maps(st, dyn):
    """512-tile dyn (bottom tier first, 16x16 each) -> {die: (ny, nx)} on the stack's footprint grid."""
    ny, nx = st.grid[1], st.grid[0]
    n = nx // 3
    maps = {}
    for i, die in enumerate(g4.DIES):
        m = np.zeros((ny, nx))
        m[n:2 * n, n:2 * n] = dyn[i * n * n:(i + 1) * n * n].reshape(n, n)
        maps[die] = m
    return maps


def ice_main(out):
    """3D-ICE steady on one window's dynamic power (no leakage) per variant, against PACT's R @ P."""
    from opentsense.thermal import run
    out = Path(out)
    dyn, _, _ = g4.load_g3_unit_power(ROOT / "gates/g3/record/2026-11-23_power_v3", ICE_UNIT,
                                      expected_manifest_sha=g4.G3_POWER_SOURCES["v3-tt"][0])
    rows = {}
    for name, st in stacks().items():
        wd = out / "ice" / name
        wd.mkdir(parents=True, exist_ok=True)
        T = run.run_3dice(st, full_maps(st, dyn), str(wd))
        n = st.grid[0] // 3
        t_ice = np.concatenate([T[d][n:2 * n, n:2 * n].ravel() for d in g4.DIES]) - st.ambient_K
        t_pact = np.load(out / "operators" / name / "R.npz")["R"] @ dyn
        rows[name] = {"peak_rise_ice_K": float(t_ice.max()), "peak_rise_pact_K": float(t_pact.max()),
                      "max_abs_diff_K": float(np.abs(t_ice - t_pact).max()),
                      "rel_peak_diff": float(abs(t_ice.max() - t_pact.max()) / t_pact.max())}
        print(name, rows[name], flush=True)
    g4.write_json_atomic(out / "ice.json", {"unit": ICE_UNIT, "rows": rows})


def tier_stats(rise):
    return {f"{d}_{k}": float(f(rise[i * 256:(i + 1) * 256])) for i, d in enumerate(g4.DIES)
            for k, f in (("peak", np.max), ("mean", np.mean))}


def fields_main(out):
    sys.path.insert(0, str(ROOT / "gates" / "g5"))
    import g5  # its population and certified fixed point, unchanged
    from opentsense.thermal import runaway
    out = Path(out)
    curve, _, g92e_sha = g4.load_g92e_rvt_curve(g5.G92E)
    units = [(split, unit, g4.load_g3_unit_power(rdir, unit, expected_manifest_sha=sha)[:2])
             for split, _, unit, rdir, sha in g5.population("dry")]
    doc = {"T_amb_K": g5.T_AMB, "g92e_result_sha256": g92e_sha, "units": [u for _, u, _ in units], "variants": {}}
    for name in VARIANTS:
        rd = out / "operators" / name
        R = np.load(rd / "R.npz")["R"]
        r_op = runaway.operator(R)
        per_w = {d: R[:, i * 256:(i + 1) * 256].sum(axis=1) / 256 for i, d in enumerate(g4.DIES)}  # 1 W uniform
        rows = []
        for split, unit, (dyn, anchor) in units:
            r = g5.thermal_unit(r_op, dyn, anchor, curve, g5.T_AMB)
            rows.append({"split": split, "unit": unit, "s_star": r["s_star"], **tier_stats(r["T"] - g5.T_AMB)})
        doc["variants"][name] = {
            "R_sha256": json.loads((rd / "receipt.json").read_text())["R_sha256"],
            "per_W_uniform": {d: tier_stats(v) for d, v in per_w.items()}, "units": rows}
        print(name, f"s* median {np.median([r['s_star'] for r in rows]):.2f}", flush=True)
    g4.write_json_atomic(out / "m2d.json", doc)


if __name__ == "__main__":
    {"operators": operators_main, "ice": ice_main, "fields": fields_main}[sys.argv[1]](sys.argv[2])
