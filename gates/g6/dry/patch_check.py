"""G6 solver patches: does a per-cell factor on the top coefficient do only what it should?

    python -B gates/g6/dry/patch_check.py run OUT LABEL     (in a solver image) -> OUT/LABEL.npz
    python -B gates/g6/dry/patch_check.py compare OUT       (host) base.npz + patched.npz -> OUT/check.json

G2's pinned n16 stack (G2 dry v2 bundle) without its lid and TIM, so the sink face lies on the upper die, its sink
htc scaled by HTC_SCALE, and G3's crc32/w000 TT dynamic power scaled by POWER_SCALE (the solve is linear: the scale
only lifts the signal above the solvers' printed steps), solved by 3D-ICE, PACT and HotSpot. Earlier designs read
nothing: patch_v3 (lid kept, htc x 1e-4) gave a tilt signal of about 0.1 mK, the lid spreading the map flat; patch_v4
(lid dropped, native htc) about 1 mK, the sink a small share of the path. amp_v1 (`amp_probe.py`, no bars) measured
the upper-die high-minus-low quartile gap at 10-14 mK for htc x 0.003-0.03 with unscaled power: at htc x 0.01 and
power x 20 that is about 0.26-0.28 K (3D-ICE, PACT), while the bottom die's gap stays 3-18 mK, near PACT's 10 mK step.
The base image runs `plain` only; the patched image runs `plain` (no factor variable), `unit` (a factor file of
ones), `double` (a factor file of twos), `native2` (no variable, the stack's own htc doubled) and `tilt` (factor
exp(0.8 x' - 0.6 y'), x', y' in [-1, 1] across the footprint, so 0.25 to 4, highest at the right and lower edges).
The factor file is in OpenTSense's (ny, nx) order, row 0 at the lower edge; each patch reorders it for its own grid.
Pass rules (v5, fixed 27 Nov from amp_v1 before the run; all three solvers barred): rebuild and unit within 1e-9 K
of plain; double within TOL of native2 (the factor has the size of a native coefficient change): 1e-6 K for
HotSpot, the printed step for 3D-ICE (1 mK) and PACT (10 mK); under tilt each solver, on the upper die's window
(TILT_DIES; the bottom die is reported), has a lower mean dT (tilt - plain) on the high-factor quartile than the low one, on the right half than the
left and on the lower half than the upper (a flipped row or column order fails one), and its dT map correlates
>= 0.9 with 3D-ICE's with a least-squares slope on it in [0.8, 1.25] (a map stretched or shrunk over the wrong
extent fails) and a relative L2 distance to it <= 0.25 (an offset fails); compare exits 1 unless
all pass. HotSpot: its spreader-sink link, rz_spreader/2 + rz_sink/2 (`find_res` via `find_res_3D`), holds the
sink's convective term, so a patch on the ambient branch alone gives 2/3 of a native change (patch_v3 4.5 K,
patch_v4 4.5 mK; the v4 hunk on the other builder's Rb was inert). The v5 patch applies the factor in
`find_res_3D` for the sink layer, which both builders read. The pairwise peak-rise gaps are reported, not barred.
"""
import dataclasses
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4"))
import dry_loop as g4

STACK = ROOT / "gates" / "g2" / "record" / "2026-11-22_dry_v2" / "bundle" / "n16" / "stack.yaml"
UNIT = "crc32/w000"
VARS = ("PACT_TOP_HTC_FACTOR", "TDICE_TOP_HTC_FACTOR", "HOTSPOT_SINK_HTC_FACTOR")
SOLVERS = ("ice", "pact", "hotspot")
TOL = {"ice": 1e-3 + 1e-9, "pact": 1e-2 + 1e-9, "hotspot": 1e-6}   # printed steps: 3D-ICE 1 mK, PACT 10 mK
DROP = ("lid", "tim")
HTC_SCALE, POWER_SCALE = 0.01, 20.0   # from amp_v1 (see docstring)
TILT_DIES = ("upper",)


def tilt(ny, nx):
    y, x = np.meshgrid(np.linspace(-1, 1, ny), np.linspace(-1, 1, nx), indexing="ij")
    return np.exp(0.8 * x - 0.6 * y)


def inputs(htc_scale, power_scale):
    """The test stack (lid and TIM dropped, sink htc scaled) and the per-die power maps (scaled)."""
    from opentsense.stack import model
    g4.verify_file(STACK, g4.G4_DRY_V1_OPERATOR_PINS["n16"]["stack_sha256"])
    st = model.load(STACK)
    if tuple(x.name for x in st.layers[:len(DROP)]) != DROP:
        raise ValueError(f"expected the stack to start with {DROP}")
    st = dataclasses.replace(st, layers=st.layers[len(DROP):], htc=st.htc * htc_scale)
    dyn, _, _ = g4.load_g3_unit_power(ROOT / "gates/g3/record/2026-11-23_power_v3", UNIT,
                                      expected_manifest_sha=g4.G3_POWER_SOURCES["v3-tt"][0])
    nx, ny = st.grid
    n = nx // 3
    power = {}
    for i, die in enumerate(g4.DIES):
        m = np.zeros((ny, nx))
        m[n:2 * n, n:2 * n] = power_scale * dyn[i * n * n:(i + 1) * n * n].reshape(n, n)
        power[die] = m
    return st, power


def run_main(out, label):
    st, power = inputs(HTC_SCALE, POWER_SCALE)
    nx, ny = st.grid
    cases = {"plain": (st, None)}
    if label != "base":
        cases.update({"unit": (st, np.ones((ny, nx))), "double": (st, np.full((ny, nx), 2.0)),
                      "native2": (dataclasses.replace(st, htc=2 * st.htc), None), "tilt": (st, tilt(ny, nx))})
    np.savez(Path(out) / f"{label}.npz", **solve(cases, power, SOLVERS, Path(out), label))


def solve(cases, power, solvers, out, label):
    """{case: (stack, factor map or None)} -> {case/solver/die: T}; the factor file goes to every solver's variable."""
    from opentsense.thermal import run
    fn = {"ice": run.run_3dice, "pact": run.run_pact, "hotspot": run.run_hotspot}
    res = {}
    for case, (stack, f) in cases.items():
        for v in VARS:
            os.environ.pop(v, None)
        if f is not None:
            path = out / f"factor_{case}.txt"
            np.savetxt(path, f, fmt="%.17g")
            os.environ.update({v: str(path) for v in VARS})
        for s in solvers:
            wd = out / label / case / s
            wd.mkdir(parents=True, exist_ok=True)
            T = fn[s](stack, power, str(wd))
            for die in g4.DIES:
                res[f"{case}/{s}/{die}"] = T[die]
            print(label, case, s, f"peak {max(T[d].max() for d in g4.DIES):.6f} K", flush=True)
    return res


def compare_main(out):
    out = Path(out)
    base, new = np.load(out / "base.npz"), np.load(out / "patched.npz")
    ny, nx = new["plain/pact/bottom"].shape
    n = nx // 3
    die = (slice(n, 2 * n), slice(n, 2 * n))
    f = tilt(ny, nx)[die]
    t_amb = 300.0
    doc = {"rebuild_max_abs_K": {}, "unit_max_abs_K": {}, "double_vs_native2_max_abs_K": {}, "tilt": {},
           "pairwise_peak_rise_gap": {}}
    hi, lo = f > np.quantile(f, 0.75), f < np.quantile(f, 0.25)
    hy, hx = f.shape[0] // 2, f.shape[1] // 2
    ok = []
    for d in g4.DIES:
        ice = (new[f"tilt/ice/{d}"] - new[f"plain/ice/{d}"])[die].ravel()
        for s in SOLVERS:
            k = f"{s}/{d}"
            doc["rebuild_max_abs_K"][k] = float(np.abs(base[f"plain/{k}"] - new[f"plain/{k}"]).max())
            doc["unit_max_abs_K"][k] = float(np.abs(new[f"unit/{k}"] - new[f"plain/{k}"]).max())
            doc["double_vs_native2_max_abs_K"][k] = float(np.abs(new[f"double/{k}"] - new[f"native2/{k}"]).max())
            dT = (new[f"tilt/{k}"] - new[f"plain/{k}"])[die]
            t = {"mean_dT_high_factor_K": float(dT[hi].mean()), "mean_dT_low_factor_K": float(dT[lo].mean()),
                 "mean_dT_right_K": float(dT[:, hx:].mean()), "mean_dT_left_K": float(dT[:, :hx].mean()),
                 "mean_dT_lower_K": float(dT[:hy].mean()), "mean_dT_upper_K": float(dT[hy:].mean()),
                 # a flat map (3D-ICE's included) scores as a failure, not a NaN
                 "corr_with_ice": float(np.corrcoef(dT.ravel(), ice)[0, 1]) if dT.std() > 0 < ice.std() else 0.0,
                 "slope_on_ice": float(np.polyfit(ice, dT.ravel(), 1)[0]) if ice.std() > 0 else 0.0,
                 "rel_l2_to_ice": (float(np.linalg.norm(dT.ravel() - ice) / np.linalg.norm(ice))
                                   if np.linalg.norm(ice) > 0 else 1e9),
                 "peak_rise_K": float(new[f"tilt/{k}"][die].max() - t_amb)}
            t["pass"] = bool(t["mean_dT_high_factor_K"] < t["mean_dT_low_factor_K"]
                             and t["mean_dT_right_K"] < t["mean_dT_left_K"]
                             and t["mean_dT_lower_K"] < t["mean_dT_upper_K"] and t["corr_with_ice"] >= 0.9
                             and 0.8 <= t["slope_on_ice"] <= 1.25 and t["rel_l2_to_ice"] <= 0.25)
            doc["tilt"][k] = t
            ok += [doc["rebuild_max_abs_K"][k] <= 1e-9, doc["unit_max_abs_K"][k] <= 1e-9,
                   doc["double_vs_native2_max_abs_K"][k] <= TOL[s]] + ([t["pass"]] if d in TILT_DIES else [])
    for case in ("plain", "tilt"):
        peaks = {s: max(new[f"{case}/{s}/{d}"][die].max() for d in g4.DIES) - t_amb for s in SOLVERS}
        doc["pairwise_peak_rise_gap"][case] = {
            f"{a}-{b}": float(abs(peaks[a] - peaks[b]) / max(peaks[a], peaks[b]))
            for i, a in enumerate(SOLVERS) for b in SOLVERS[i + 1:]}
    doc["all_pass"] = all(ok)
    g4.write_json_atomic(out / "check.json", doc)
    print(json.dumps(doc, indent=1))
    return 0 if doc["all_pass"] else 1


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_main(sys.argv[2], sys.argv[3])
    else:
        sys.exit(compare_main(sys.argv[2]))
