"""G6 re-scope screen (decision 13, 30 Nov; no bars): on a 5 mm die, does the shape of the top coefficient reach the
die through the lid, by more than decision 9's 5% VOID line?

    python -B gates/g6/dry/scale_screen.py run OUT        (in the v6 patched solver image) -> OUT/screen.npz
    python -B gates/g6/dry/scale_screen.py compare OUT    (host) -> OUT/screen.json

G2's pinned n16 stack, lid and TIM kept, scaled laterally so the die is 5 mm and the lid 15 mm (layer thicknesses
unchanged); G3's crc32/w000 TT map stretched onto the die and scaled to 10 W in total (decision 13). The cooler is
R_c K/W spread over the lid top, as G2's `cooler_R_K_W` (h = 1 / (R_c side^2)), at two values because a 30 x 30 mm
sink's own R_c is OpenFOAM's output. Each R_c is solved with the uniform coefficient (`plain`) and with two
per-cell factor maps of mean 1, so the same total conductance: `centre` (peaked over the die, 0.1 floor, about 11:1)
and `tilt` (patch check's exp(0.8 x' - 0.6 y'), 16:1). The output is each map's change of the peak rise relative to
`plain`'s; if every change is within 5%, the re-scoped chip case is still predicted VOID.
"""
import dataclasses
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_check as pc  # noqa: E402

g4 = pc.g4
DIE_UM, POWER_W = 5000.0, 10.0       # decision 13
COOLER_R = (1.0, 3.0)                # K/W over the lid top
MAPS = ("centre", "tilt")
VOID_LINE = 0.05                     # decision 9


def scaled():
    """G2's n16 stack with every lateral length scaled so the die side is DIE_UM."""
    from opentsense.stack import model
    g4.verify_file(pc.STACK, g4.G4_DRY_V1_OPERATOR_PINS["n16"]["stack_sha256"])
    st = model.load(pc.STACK)
    s = DIE_UM / (st.size_um[0] / 3)   # the G2 lid is three die widths

    def sc(v):
        return round(v * s, 6)
    layers = [dataclasses.replace(layer, regions=[dataclasses.replace(r, rect_um=tuple(sc(v) for v in r.rect_um))
                                                  for r in layer.regions]) for layer in st.layers]
    return dataclasses.replace(st, size_um=tuple(sc(v) for v in st.size_um), layers=layers).validate()


def power(st):
    """G3's crc32/w000 TT dynamic map on the die cells (as patch_check), scaled to POWER_W in total."""
    dyn, _, _ = g4.load_g3_unit_power(pc.ROOT / "gates/g3/record/2026-11-23_power_v3", pc.UNIT,
                                      expected_manifest_sha=g4.G3_POWER_SOURCES["v3-tt"][0])
    dyn = dyn * (POWER_W / dyn.sum())
    nx, ny = st.grid
    n = nx // 3
    out = {}
    for i, die in enumerate(g4.DIES):
        m = np.zeros((ny, nx))
        m[n:2 * n, n:2 * n] = dyn[i * n * n:(i + 1) * n * n].reshape(n, n)
        out[die] = m
    return out


def maps(ny, nx):
    y, x = np.meshgrid(np.linspace(-1, 1, ny), np.linspace(-1, 1, nx), indexing="ij")
    centre = 0.1 + np.exp(-(x ** 2 + y ** 2) / (2 * 0.4 ** 2))
    tilt = pc.tilt(ny, nx)
    return {"centre": centre / centre.mean(), "tilt": tilt / tilt.mean()}


def htc(rc, side_um):
    """A cooler of rc K/W spread over a square lid top of side_um, in W/(m^2 K) (G2's cooler_R_K_W)."""
    return 1 / (rc * (side_um * 1e-6) ** 2)


def run_main(out):
    st = scaled()
    nx, ny = st.grid
    cases = {}
    for rc in COOLER_R:
        s_rc = dataclasses.replace(st, htc=htc(rc, st.size_um[0]))
        cases[f"r{rc:g}_plain"] = (s_rc, None)
        cases.update({f"r{rc:g}_{name}": (s_rc, f) for name, f in maps(ny, nx).items()})
    np.savez(Path(out) / "screen.npz", **pc.solve(cases, power(st), pc.SOLVERS, Path(out), "screen"))


def summarise(res, t_amb):
    """{case/solver/die: T} -> per R_c and solver: peak rises on the die window (the centre third, as patch_check)
    and each map's change relative to plain."""
    doc = {}

    def rise(key):
        T = res[key]
        n = T.shape[1] // 3
        w = T[n:2 * n, n:2 * n]
        if not np.isfinite(w).all():
            raise ValueError(f"{key}: non-finite temperature")
        return float(w.max()) - t_amb

    for rc in COOLER_R:
        for s in pc.SOLVERS:
            peak = {c: max(rise(f"r{rc:g}_{c}/{s}/{d}") for d in g4.DIES) for c in ("plain", *MAPS)}
            if not peak["plain"] > 0:
                raise ValueError(f"r{rc:g}/{s}: uniform peak rise {peak['plain']} K is not positive")
            doc[f"r{rc:g}/{s}"] = {"peak_rise_K": peak,
                                   **{f"{c}_rel": (peak[c] - peak["plain"]) / peak["plain"] for c in MAPS}}
    worst = max(abs(v[f"{c}_rel"]) for v in doc.values() for c in MAPS)
    return {"cases": doc, "max_abs_rel": worst, "void_line": VOID_LINE, "predicted_void": worst <= VOID_LINE}


def compare_main(out):
    t_amb = scaled().ambient_K   # verifies the stack's pin
    doc = summarise(np.load(Path(out) / "screen.npz"), t_amb)
    g4.write_json_atomic(Path(out) / "screen.json", doc)
    print(json.dumps(doc, indent=1))
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run_main(sys.argv[2])
    else:
        sys.exit(compare_main(sys.argv[2]))
