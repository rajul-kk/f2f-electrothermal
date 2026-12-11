"""G6 reference, step 0: whether chtMultiRegionSimpleFoam's turbulentTemperatureRadCoupledMixed applies
`thicknessLayers`/`kappaLayers` as a series resistance on a solid-solid interface. A 1D stack of two solids (flux q in
at the bottom, fixed 300 K at the top) with one thin layer on the interface; the exact bottom temperature is
300 + q (L1/k1 + t/kt + L2/k2).

    python -B gates/g6/ref/layer_check.py write CASE {one|both|two}   (host: writes the case)
    python -B gates/g6/ref/layer_check.py check CASE {one|both|two}   (host: reads T after the run, prints JSON)
Run in the pinned image: blockMesh; topoSet; splitMeshRegions -cellZones -overwrite; chtMultiRegionSimpleFoam.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "coarse"))
import make_case as mc  # noqa: E402
import numpy as np  # noqa: E402

L1, K1, L2, K2 = 100e-6, 130.0, 50e-6, 130.0      # silicon, as the dies
T_LAYER, K_LAYER = 25e-6, 4.0                      # the TIM of G2's stack
Q, T_TOP, NZ = 4.0e5, 300.0, 30                    # 10 W over a 5 mm die is 4e5 W/m^2
Q_TWO = (4.0e5, 1.0e5)                             # "two": unequal heating of two side-by-side 1 mm columns
LAYERS_TWO = ((T_LAYER, K_LAYER), (1e-6, 2.0))     # "two": two film entries in series (TIM, then a BEOL-like film)


def exact():
    return T_TOP + Q * (L1 / K1 + T_LAYER / K_LAYER + L2 / K2)


def _solid_dicts(region):
    return {
        f"constant/{region}/thermophysicalProperties": mc._thermo_solid(region, mol_weight=28.09, kappa=K1, cp=700, rho=2330),
        f"constant/{region}/radiationProperties": mc._radiation_off(region),
        f"system/{region}/fvSchemes": mc._fv_schemes_solid(f"system/{region}"),
        f"system/{region}/fvSolution": mc._fv_solution_solid("lid").replace("system/lid", f"system/{region}"),
    }


def _layers(sides):
    return LAYERS_TWO if sides == "two" else ((T_LAYER, K_LAYER),)


def _t_field(region, sides):
    nbr = "upper" if region == "lower" else "lower"
    t_list, k_list = (" ".join(mc._fmt(v[i]) for v in _layers(sides)) for i in (0, 1))
    layers = (f"        thicknessLayers ({t_list});\n        kappaLayers     ({k_list});\n"
              if sides != "one" or region == "lower" else "")
    q = f"nonuniform List<scalar> 2({mc._fmt(Q_TWO[0])} {mc._fmt(Q_TWO[1])})" if sides == "two" else f"uniform {mc._fmt(Q)}"
    outer = ("    bottom\n    {\n        type            externalWallHeatFluxTemperature;\n        mode            flux;\n"
             f"        q               {q};\n        kappaMethod     solidThermo;\n"
             "        value           uniform 300;\n    }\n\n" if region == "lower" else
             f"    top\n    {{\n        type            fixedValue;\n        value           uniform {mc._fmt(T_TOP)};\n    }}\n\n")
    return (mc._header("volScalarField", f"0/{region}", "T") + "dimensions      [0 0 0 1 0 0 0];\n\n"
            + "internalField   uniform 300;\n\nboundaryField\n{\n" + outer
            + f"    {region}_to_{nbr}\n    {{\n        type            compressible::turbulentTemperatureRadCoupledMixed;\n"
            + "        Tnbr            T;\n        kappaMethod     solidThermo;\n" + layers
            + "        value           uniform 300;\n    }\n\n"
            + '    ".*"\n    {\n        type            zeroGradient;\n    }\n}\n')


def write(case, sides):
    case = Path(case)
    h = L1 + L2
    nz1 = round(NZ * L1 / h)
    nx = 2 if sides == "two" else 1
    files = {
        "system/controlDict": mc._control_dict().split("functions\n")[0]
        .replace(f"endTime         {mc.MAX_ITER};", "endTime         200;")
        .replace(f"writeInterval   {mc.WRITE_INTERVAL};", "writeInterval   200;"),
        "system/fvSolution": mc._fv_solution_root(),
        "system/fvSchemes": mc._fv_schemes_solid("system"),
        "constant/g": mc._gravity(),
        "system/blockMeshDict": mc._header("dictionary", "system", "blockMeshDict") + "scale 1;\n\nvertices\n(\n"
        + "".join(f"    ({x} {y} {z})\n" for z in (0, L1, h) for x, y in ((0, 0), (nx * 1e-3, 0), (nx * 1e-3, 1e-3), (0, 1e-3)))
        + ");\n\nblocks\n(\n"
        + f"    hex (0 1 2 3 4 5 6 7) ({nx} 1 {nz1}) simpleGrading (1 1 1)\n"
        + f"    hex (4 5 6 7 8 9 10 11) ({nx} 1 {NZ - nz1}) simpleGrading (1 1 1)\n);\n\n"
        + "boundary\n(\n    bottom\n    {\n        type wall;\n        faces ((0 3 2 1));\n    }\n"
        + "    top\n    {\n        type patch;\n        faces ((8 9 10 11));\n    }\n);\n",
        "system/topoSetDict": mc._header("dictionary", "system", "topoSetDict") + "actions\n(\n"
        + f"    {{ name lower; type cellZoneSet; action new; source boxToCell; box (-1 -1 -1) (1 1 {L1 * 0.999999}); }}\n"
        + f"    {{ name upper; type cellZoneSet; action new; source boxToCell; box (-1 -1 {L1 * 1.000001}) (1 1 1); }}\n);\n",
        "constant/regionProperties": mc._header("dictionary", "constant", "regionProperties")
        + "regions\n(\n    fluid ()\n    solid (lower upper)\n);\n",
        "0/lower/T": _t_field("lower", sides),
        "0/upper/T": _t_field("upper", sides),
        "0/lower/p": mc._solid_p_field("lower").replace('"0/lid"', '"0/lower"'),
        "0/upper/p": mc._solid_p_field("upper").replace('"0/lid"', '"0/upper"'),
    }
    for region in ("lower", "upper"):
        files.update(_solid_dicts(region))
    for rel, text in files.items():
        p = case / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")


def _internal(path):
    """The internalField of an ASCII volScalarField as an array."""
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r"internalField\s+nonuniform\s+List<scalar>\s*(\d+)\s*\(", text)
    vals = np.array(text[m.end():text.index(")", m.end())].split(), dtype=np.float64)
    if vals.size != int(m.group(1)):
        raise ValueError(f"{path}: expected {m.group(1)} values, got {vals.size}")
    return vals


def check(case, sides):
    case = Path(case)
    last = max((d for d in case.iterdir() if d.name.replace(".", "").isdigit() and d.name != "0"), key=lambda d: float(d.name))
    if sides != "two":
        t_bottom = float(mc.parse_patch_field(last / "lower" / "T", "bottom").max())
        return {"sides": sides, "time": last.name, "T_bottom_K": t_bottom, "exact_one_layer_K": exact(),
                "rel_err_rise": (t_bottom - exact()) / (exact() - T_TOP)}
    # Face by face: the jump across the films over (flux x sum t/k), the flux from each side's half-cell gradient.
    r_films = sum(t / k for t, k in LAYERS_TWO)
    nz1 = round(NZ * L1 / (L1 + L2))
    dz1, dz2 = L1 / nz1, L2 / (NZ - nz1)
    tf_lo = mc.parse_patch_field(last / "lower" / "T", "lower_to_upper")
    tf_up = mc.parse_patch_field(last / "upper" / "T", "upper_to_lower")
    tc_lo, tc_up = _internal(last / "lower" / "T")[-2:], _internal(last / "upper" / "T")[:2]
    q_lo = K1 * (tc_lo - tf_lo) / (dz1 / 2)
    q_up = K2 * (tf_up - tc_up) / (dz2 / 2)
    jump = tf_lo - tf_up
    return {"sides": sides, "time": last.name, "q_lower_W_m2": q_lo.tolist(), "q_upper_W_m2": q_up.tolist(),
            "jump_K": jump.tolist(), "jump_over_qR": (jump / (0.5 * (q_lo + q_up) * r_films)).tolist(),
            "heat_in_W_m2": list(Q_TWO)}


if __name__ == "__main__":
    cmd, case, sides = sys.argv[1:4]
    if cmd == "write":
        write(case, sides)
    else:
        print(json.dumps(check(case, sides), indent=1))
