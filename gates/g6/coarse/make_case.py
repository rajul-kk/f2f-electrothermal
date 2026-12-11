"""Generate the G6 coarse conjugate OpenFOAM case (lid + plate-fin sink + air duct) and write per-face die flux.

    python -B gates/g6/coarse/make_case.py CASE              # write the case tree (q uniform 0 placeholder)
    python -B gates/g6/coarse/make_case.py --set-flux CASE   # read 0/lid/C and write nonuniform q in 0/lid/T

Geometry (SI metres; x flow, z up; dx = dy = 0.5 mm):
- Copper lid (k = 400 W/(m K)): 15 x 15 x 0.5 mm at x, y in [7.5, 22.5] mm, z in [0, 0.5] mm (2 z-cells).
- Aluminium sink (k = 200 W/(m K)): 30 x 30 x 3 mm base at x, y in [0, 30] mm, z in [0.5, 3.5] mm (6 z-cells),
  plus 12 fins 1.0 mm thick, 1.5 mm gaps, 15 mm tall at z in [3.5, 18.5] mm (20 z-cells), running along x.
  12 fins + 11 gaps span 28.5 mm; starting at y = 0.5 mm puts all 24 fin edges on the 0.5 mm grid with 0.5 mm and
  1.0 mm outer edge clearances so all 12 fins are wetted on both sides.
- Air duct: x in [-10, 50] mm (10 mm upstream, 20 mm downstream), y in [0, 30] mm, z in [3.5, 23.5] mm (5 mm
  above fin tips, 5 top z-cells). Inlet 2 m/s at 300 K, outlet fixed pressure 101325 Pa.
- Heat input: 10 W over the centred 5 x 5 mm die at x, y in [12.5, 17.5] mm on lidBottom (z = 0), from the sum of
  both dies' G3 crc32/w000 TT maps (`scale_screen.power(st)`), conservatively area-mapped onto the 0.5 mm faces.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DRY_DIR = ROOT / "gates" / "g6" / "dry"
STAGE_PKG = ROOT / "gates" / "g4" / "record" / "2026-11-22_dry_v1" / "stage" / "pkg"

# Grid and geometry parameters (SI metres).
DX_M = 0.0005
DY_M = 0.0005

X_DUCT_0, X_DUCT_1 = -0.010, 0.050
Y_DUCT_0, Y_DUCT_1 = 0.0, 0.030

X_SINK_0, X_SINK_1 = 0.0, 0.030
Y_SINK_0, Y_SINK_1 = 0.0, 0.030

X_LID_0, X_LID_1 = 0.0075, 0.0225
Y_LID_0, Y_LID_1 = 0.0075, 0.0225
LID_SIDE_M = X_LID_1 - X_LID_0

X_DIE_0, X_DIE_1 = 0.0125, 0.0175
Y_DIE_0, Y_DIE_1 = 0.0125, 0.0175
DIE_SIDE_M = X_DIE_1 - X_DIE_0

Z_LEVELS = (0.0, 0.0005, 0.0035, 0.0185, 0.0235)
Z_LID_0, Z_LID_1, Z_BASE_1, Z_FIN_1, Z_TOP = Z_LEVELS
NZ_BANDS = (2, 6, 20, 5)
NX_TOTAL = round((X_DUCT_1 - X_DUCT_0) / DX_M)  # 120
NY_TOTAL = round((Y_DUCT_1 - Y_DUCT_0) / DY_M)  # 60

N_FINS = 12
FIN_THICK_M = 0.0010
FIN_GAP_M = 0.0015
FIN_PITCH_M = FIN_THICK_M + FIN_GAP_M
FIN_Y0_M = 0.0005  # 0.5 mm left margin, 1.0 mm right margin -> every fin edge on the 0.5 mm grid

T_INLET_K = 300.0
T_SOLID_INIT_K = 318.0  # near expected ~318-320 K steady solid mean to shorten initial thermal transient
U_INLET_M_S = 2.0
# Low-turbulence duct inflow (I = 2%, l = 0.07 * D_h ~ 1.7 mm -> nut/nu ~ 3) for kOmegaSST wake closure.
K_INLET_M2_S2 = 0.0024
OMEGA_INLET_1_S = 53.0
P_OUTLET_PA = 101325.0
POWER_W = 10.0
MAX_ITER = 1500
WRITE_INTERVAL = 500
PURGE_WRITE = 2
ENERGY_COUPLING_ITERS = 3
RESIDUAL_THRESHOLDS: dict[str, dict[str, float]] = {
    "air": {"p_rgh": 1e-6, "Ux": 1e-6, "Uy": 1e-6, "Uz": 1e-6, "h": 1e-7},
    "lid": {"h": 1e-8},
    "sink": {"h": 1e-8},
}


def fin_y_ranges() -> list[tuple[float, float]]:
    """Return [(y0, y1), ...] in metres for all 12 fins along y."""
    return [
        (round(FIN_Y0_M + i * FIN_PITCH_M, 7), round(FIN_Y0_M + i * FIN_PITCH_M + FIN_THICK_M, 7))
        for i in range(N_FINS)
    ]


def expected_cell_counts() -> dict[str, int]:
    """Analytical cell counts per region for the 0.5 mm coarse grid."""
    nx_lid = round((X_LID_1 - X_LID_0) / DX_M)
    ny_lid = round((Y_LID_1 - Y_LID_0) / DY_M)
    nx_sink = round((X_SINK_1 - X_SINK_0) / DX_M)
    ny_sink = round((Y_SINK_1 - Y_SINK_0) / DY_M)
    ny_fin = round(FIN_THICK_M / DY_M)

    lid = nx_lid * ny_lid * NZ_BANDS[0]
    base = nx_sink * ny_sink * NZ_BANDS[1]
    fins = N_FINS * nx_sink * ny_fin * NZ_BANDS[2]
    sink = base + fins
    air = NX_TOTAL * NY_TOTAL * (NZ_BANDS[2] + NZ_BANDS[3]) - fins
    return {
        "blockMesh": NX_TOTAL * NY_TOTAL * sum(NZ_BANDS),
        "lid": lid,
        "sink": sink,
        "air": air,
        "total": lid + sink + air,
    }


def _header(cls: str, location: str, obj: str) -> str:
    return (
        "FoamFile\n"
        "{\n"
        "    version     2.0;\n"
        "    format      ascii;\n"
        f"    class       {cls};\n"
        f'    location    "{location}";\n'
        f"    object      {obj};\n"
        "}\n\n"
    )


def _fmt(v: float) -> str:
    return f"{v:.10g}"


def _block_mesh_dict() -> str:
    verts = []
    for k, z in enumerate(Z_LEVELS):
        for j, (x, y) in enumerate((
            (X_DUCT_0, Y_DUCT_0),
            (X_DUCT_1, Y_DUCT_0),
            (X_DUCT_1, Y_DUCT_1),
            (X_DUCT_0, Y_DUCT_1),
        )):
            verts.append(f"    ({_fmt(x)} {_fmt(y)} {_fmt(z)})   // {4 * k + j}")

    blocks = []
    for k, nz in enumerate(NZ_BANDS):
        b = 4 * k
        t = 4 * (k + 1)
        blocks.append(
            f"    hex ({b} {b+1} {b+2} {b+3} {t} {t+1} {t+2} {t+3}) "
            f"({NX_TOTAL} {NY_TOTAL} {nz}) simpleGrading (1 1 1)"
        )

    def x0_face(k: int) -> str:
        b, t = 4 * k, 4 * (k + 1)
        return f"({b} {t} {t+3} {b+3})"

    def x1_face(k: int) -> str:
        b, t = 4 * k, 4 * (k + 1)
        return f"({b+1} {b+2} {t+2} {t+1})"

    def y0_face(k: int) -> str:
        b, t = 4 * k, 4 * (k + 1)
        return f"({b} {b+1} {t+1} {t})"

    def y1_face(k: int) -> str:
        b, t = 4 * k, 4 * (k + 1)
        return f"({b+3} {t+3} {t+2} {b+2})"

    def patch_block(name: str, ptype: str, faces: list[str]) -> str:
        body = "\n".join(f"            {f}" for f in faces)
        return (
            f"    {name}\n"
            "    {\n"
            f"        type {ptype};\n"
            "        faces\n"
            "        (\n"
            f"{body}\n"
            "        );\n"
            "    }"
        )

    patches = [
        patch_block("inlet", "patch", [x0_face(2), x0_face(3)]),
        patch_block("outlet", "patch", [x1_face(2), x1_face(3)]),
        patch_block("ductTop", "symmetry", ["(16 17 18 19)"]),
        patch_block("ductSides", "symmetry", [y0_face(2), y0_face(3), y1_face(2), y1_face(3)]),
        patch_block("sinkSides", "wall", [y0_face(1), y1_face(1)]),
        patch_block("lidBottom", "wall", ["(0 3 2 1)"]),
        patch_block(
            "unused",
            "patch",
            [x0_face(0), x0_face(1), x1_face(0), x1_face(1), y0_face(0), y1_face(0)],
        ),
    ]

    return (
        _header("dictionary", "system", "blockMeshDict")
        + "scale   1;\n\n"
        + "vertices\n(\n"
        + "\n".join(verts)
        + "\n);\n\n"
        + "blocks\n(\n"
        + "\n".join(blocks)
        + "\n);\n\n"
        + "edges\n(\n);\n\n"
        + "boundary\n(\n"
        + "\n".join(patches)
        + "\n);\n"
    )


def _topo_set_dict() -> str:
    def box_action(name: str, action: str, lo: tuple[float, float, float], hi: tuple[float, float, float]) -> str:
        lo_s = " ".join(_fmt(v) for v in lo)
        hi_s = " ".join(_fmt(v) for v in hi)
        return (
            "    {\n"
            f"        name    {name};\n"
            "        type    cellSet;\n"
            f"        action  {action};\n"
            "        source  boxToCell;\n"
            "        sourceInfo\n"
            "        {\n"
            f"            box ({lo_s}) ({hi_s});\n"
            "        }\n"
            "    }"
        )

    def set_action(name: str, action: str, src_set: str) -> str:
        return (
            "    {\n"
            f"        name    {name};\n"
            "        type    cellSet;\n"
            f"        action  {action};\n"
            "        source  cellToCell;\n"
            "        sourceInfo\n"
            "        {\n"
            f"            set {src_set};\n"
            "        }\n"
            "    }"
        )

    def zone_action(zone_name: str, src_set: str) -> str:
        return (
            "    {\n"
            f"        name    {zone_name};\n"
            "        type    cellZoneSet;\n"
            "        action  new;\n"
            "        source  setToCellZone;\n"
            "        sourceInfo\n"
            "        {\n"
            f"            set {src_set};\n"
            "        }\n"
            "    }"
        )

    actions = [
        box_action("lidCells", "new", (X_LID_0, Y_LID_0, Z_LID_0), (X_LID_1, Y_LID_1, Z_LID_1)),
        zone_action("lid", "lidCells"),
        box_action("sinkCells", "new", (X_SINK_0, Y_SINK_0, Z_LID_1), (X_SINK_1, Y_SINK_1, Z_BASE_1)),
    ]
    for y0, y1 in fin_y_ranges():
        actions.append(box_action("sinkCells", "add", (X_SINK_0, y0, Z_BASE_1), (X_SINK_1, y1, Z_FIN_1)))
    actions.extend([
        zone_action("sink", "sinkCells"),
        box_action("airCells", "new", (X_DUCT_0, Y_DUCT_0, Z_BASE_1), (X_DUCT_1, Y_DUCT_1, Z_TOP)),
        set_action("airCells", "subtract", "sinkCells"),
        zone_action("air", "airCells"),
        set_action("keepCells", "new", "lidCells"),
        set_action("keepCells", "add", "sinkCells"),
        set_action("keepCells", "add", "airCells"),
    ])

    return (
        _header("dictionary", "system", "topoSetDict")
        + "actions\n(\n"
        + "\n".join(actions)
        + "\n);\n"
    )


def _control_dict() -> str:
    return (
        _header("dictionary", "system", "controlDict")
        + "application     chtMultiRegionSimpleFoam;\n\n"
        + "startFrom       startTime;\n\n"
        + "startTime       0;\n\n"
        + "stopAt          endTime;\n\n"
        + f"endTime         {MAX_ITER};\n\n"
        + "deltaT          1;\n\n"
        + "writeControl    timeStep;\n\n"
        + f"writeInterval   {WRITE_INTERVAL};\n\n"
        + f"purgeWrite      {PURGE_WRITE};\n\n"
        + "writeFormat     ascii;\n\n"
        + "writePrecision  10;\n\n"
        + "writeCompression off;\n\n"
        + "timeFormat      general;\n\n"
        + "timePrecision   6;\n\n"
        + "runTimeModifiable true;\n\n"
        + "functions\n"
        + "{\n"
        + "    lidWallHeatFlux\n"
        + "    {\n"
        + "        type            wallHeatFlux;\n"
        + "        libs            (fieldFunctionObjects);\n"
        + "        region          lid;\n"
        + "        patches         (lid_to_sink lidBottom);\n"
        + "        writeFields     true;\n"
        + "        writeControl    writeTime;\n"
        + "        log             true;\n"
        + "    }\n\n"
        + "    airWallHeatFlux\n"
        + "    {\n"
        + "        type            wallHeatFlux;\n"
        + "        libs            (fieldFunctionObjects);\n"
        + "        region          air;\n"
        + "        patches         (air_to_sink);\n"
        + "        writeFields     false;\n"
        + "        writeControl    writeTime;\n"
        + "        log             true;\n"
        + "    }\n"
        + "}\n"
    )


def _fv_schemes_solid(location: str) -> str:
    return (
        _header("dictionary", location, "fvSchemes")
        + "ddtSchemes\n{\n    default         steadyState;\n}\n\n"
        + "gradSchemes\n{\n    default         Gauss linear;\n}\n\n"
        + "divSchemes\n{\n    default         none;\n}\n\n"
        + "laplacianSchemes\n{\n    default         Gauss linear orthogonal;\n}\n\n"
        + "interpolationSchemes\n{\n    default         linear;\n}\n\n"
        + "snGradSchemes\n{\n    default         orthogonal;\n}\n"
    )


def _fv_schemes_air() -> str:
    return (
        _header("dictionary", "system/air", "fvSchemes")
        + "ddtSchemes\n{\n    default         steadyState;\n}\n\n"
        + "gradSchemes\n{\n    default         cellLimited Gauss linear 1;\n}\n\n"
        + "divSchemes\n{\n"
        + "    default         none;\n"
        + "    div(phi,U)      bounded Gauss upwind;\n"
        + "    div(phi,h)      bounded Gauss linearUpwind grad(h);\n"
        + "    div(phi,K)      bounded Gauss upwind;\n"
        + "    div(phi,k)      bounded Gauss upwind;\n"
        + "    div(phi,omega)  bounded Gauss upwind;\n"
        + "    div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;\n"
        + "}\n\n"
        + "laplacianSchemes\n{\n    default         Gauss linear orthogonal;\n}\n\n"
        + "interpolationSchemes\n{\n    default         linear;\n}\n\n"
        + "snGradSchemes\n{\n    default         orthogonal;\n}\n\n"
        + "wallDist\n{\n    method          meshWave;\n}\n"
    )


def _fv_solution_root() -> str:
    return (
        _header("dictionary", "system", "fvSolution")
        + "SIMPLE\n{\n"
        + "    nNonOrthogonalCorrectors 0;\n"
        + "    energyCoupling\n    {\n"
        + f"        iterations      {ENERGY_COUPLING_ITERS};\n"
        + "    }\n"
        + "}\n"
    )


def _fv_solution_air() -> str:
    return (
        _header("dictionary", "system/air", "fvSolution")
        + "solvers\n{\n"
        + "    p_rgh\n    {\n"
        + "        solver          GAMG;\n"
        + "        smoother        GaussSeidel;\n"
        + "        tolerance       1e-7;\n"
        + "        relTol          0.01;\n"
        + "    }\n\n"
        + "    p_rghFinal\n    {\n"
        + "        $p_rgh;\n"
        + "        relTol          0;\n"
        + "    }\n\n"
        + '    "(U|h|k|omega)"\n    {\n'
        + "        solver          PBiCGStab;\n"
        + "        preconditioner  DILU;\n"
        + "        tolerance       1e-9;\n"
        + "        relTol          0.01;\n"
        + "    }\n\n"
        + '    "(U|h|k|omega)Final"\n    {\n'
        + "        solver          PBiCGStab;\n"
        + "        preconditioner  DILU;\n"
        + "        tolerance       1e-9;\n"
        + "        relTol          0;\n"
        + "    }\n"
        + "}\n\n"
        + "SIMPLE\n{\n"
        + "    nNonOrthogonalCorrectors 0;\n"
        + "    pRefCell        0;\n"
        + f"    pRefValue       {_fmt(P_OUTLET_PA)};\n"
        + "    residualControl\n    {\n"
        + f"        p_rgh           {_fmt(RESIDUAL_THRESHOLDS['air']['p_rgh'])};\n"
        + f"        U               {_fmt(RESIDUAL_THRESHOLDS['air']['Ux'])};\n"
        + f"        h               {_fmt(RESIDUAL_THRESHOLDS['air']['h'])};\n"
        + "    }\n"
        + "}\n\n"
        + "relaxationFactors\n{\n"
        + "    fields\n    {\n"
        + "        p_rgh           0.3;\n"
        + "        rho             1.0;\n"
        + "    }\n"
        + "    equations\n    {\n"
        + "        U               0.7;\n"
        + "        h               0.9;\n"
        + "        k               0.5;\n"
        + "        omega           0.5;\n"
        + "    }\n"
        + "}\n"
    )


def _fv_solution_solid(region: str) -> str:
    # Unrelaxed (h = 1.0) pure elliptic conduction on the 50k-cell sink needs GAMG (~11 cycles vs ~214 for PCG/DIC).
    if region == "sink":
        h_solver = (
            "    h\n    {\n"
            "        solver          GAMG;\n"
            "        smoother        DICGaussSeidel;\n"
            "        tolerance       1e-12;\n"
            "        relTol          0;\n"
            "        maxIter         200;\n"
            "    }\n\n"
        )
    else:
        h_solver = (
            "    h\n    {\n"
            "        solver          PCG;\n"
            "        preconditioner  DIC;\n"
            "        tolerance       1e-12;\n"
            "        relTol          0;\n"
            "        maxIter         2000;\n"
            "    }\n\n"
        )
    return (
        _header("dictionary", f"system/{region}", "fvSolution")
        + "solvers\n{\n"
        + h_solver
        + "    hFinal\n    {\n"
        + "        $h;\n"
        + "    }\n"
        + "}\n\n"
        + "SIMPLE\n{\n"
        + "    nNonOrthogonalCorrectors 0;\n"
        + "    residualControl\n    {\n"
        + f"        h               {_fmt(RESIDUAL_THRESHOLDS[region]['h'])};\n"
        + "    }\n"
        + "}\n\n"
        + "relaxationFactors\n{\n"
        + "    equations\n    {\n"
        + "        h               1.0;\n"
        + "    }\n"
        + "}\n"
    )


def _thermo_air() -> str:
    return (
        _header("dictionary", "constant/air", "thermophysicalProperties")
        + "// Constant-property dry air at ~300 K (same as gates/g6/cases/v1_plate).\n"
        + "thermoType\n{\n"
        + "    type            heRhoThermo;\n"
        + "    mixture         pureMixture;\n"
        + "    transport       const;\n"
        + "    thermo          hConst;\n"
        + "    equationOfState rhoConst;\n"
        + "    specie          specie;\n"
        + "    energy          sensibleEnthalpy;\n"
        + "}\n\n"
        + "mixture\n{\n"
        + "    specie\n    {\n        molWeight       28.96;\n    }\n"
        + "    equationOfState\n    {\n        rho             1.2;\n    }\n"
        + "    thermodynamics\n    {\n        Cp              1005;\n        Hf              0;\n    }\n"
        + "    transport\n    {\n        mu              1.8e-5;\n        Pr              0.7;\n    }\n"
        + "}\n"
    )


def _thermo_solid(region: str, *, mol_weight: float, kappa: float, cp: float, rho: float) -> str:
    return (
        _header("dictionary", f"constant/{region}", "thermophysicalProperties")
        + "thermoType\n{\n"
        + "    type            heSolidThermo;\n"
        + "    mixture         pureMixture;\n"
        + "    transport       constIso;\n"
        + "    thermo          hConst;\n"
        + "    equationOfState rhoConst;\n"
        + "    specie          specie;\n"
        + "    energy          sensibleEnthalpy;\n"
        + "}\n\n"
        + "mixture\n{\n"
        + f"    specie\n    {{\n        molWeight       {_fmt(mol_weight)};\n    }}\n"
        + f"    transport\n    {{\n        kappa           {_fmt(kappa)};\n    }}\n"
        + f"    thermodynamics\n    {{\n        Hf              0;\n        Cp              {_fmt(cp)};\n    }}\n"
        + f"    equationOfState\n    {{\n        rho             {_fmt(rho)};\n    }}\n"
        + "}\n"
    )


def _radiation_off(region: str) -> str:
    return (
        _header("dictionary", f"constant/{region}", "radiationProperties")
        + "radiation       off;\n"
        + "radiationModel  none;\n"
    )


def _turbulence_komega_sst() -> str:
    return (
        _header("dictionary", "constant/air", "turbulenceProperties")
        + "simulationType  RAS;\n\n"
        + "RAS\n{\n"
        + "    RASModel        kOmegaSST;\n"
        + "    turbulence      on;\n"
        + "    printCoeffs     off;\n"
        + "}\n"
    )


def _region_properties() -> str:
    return (
        _header("dictionary", "constant", "regionProperties")
        + "regions\n(\n"
        + "    fluid\n    (\n        air\n    )\n\n"
        + "    solid\n    (\n        lid\n        sink\n    )\n"
        + ");\n"
    )


def _gravity() -> str:
    return (
        _header("uniformDimensionedVectorField", "constant", "g")
        + "dimensions      [0 1 -2 0 0 0 0];\n"
        + "value           (0 0 0);\n"
    )


def _air_fields() -> dict[str, str]:
    p_str = _fmt(P_OUTLET_PA)
    t_str = _fmt(T_INLET_K)
    u_str = f"({_fmt(U_INLET_M_S)} 0 0)"
    k_str = _fmt(K_INLET_M2_S2)
    om_str = _fmt(OMEGA_INLET_1_S)
    return {
        "T": (
            _header("volScalarField", "0/air", "T")
            + "dimensions      [0 0 0 1 0 0 0];\n\n"
            + f"internalField   uniform {t_str};\n\n"
            + "boundaryField\n{\n"
            + f"    inlet\n    {{\n        type            fixedValue;\n        value           uniform {t_str};\n    }}\n\n"
            + f"    outlet\n    {{\n        type            inletOutlet;\n        inletValue      uniform {t_str};\n        value           uniform {t_str};\n    }}\n\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + "    exposed\n    {\n        type            zeroGradient;\n    }\n\n"
            + "    air_to_sink\n    {\n"
            + "        type            compressible::turbulentTemperatureCoupledBaffleMixed;\n"
            + "        Tnbr            T;\n"
            + "        kappaMethod     fluidThermo;\n"
            + "        value           $internalField;\n"
            + "    }\n\n"
            + '    ".*"\n    {\n        type            zeroGradient;\n    }\n'
            + "}\n"
        ),
        "U": (
            _header("volVectorField", "0/air", "U")
            + "dimensions      [0 1 -1 0 0 0 0];\n\n"
            + f"internalField   uniform {u_str};\n\n"
            + "boundaryField\n{\n"
            + f"    inlet\n    {{\n        type            fixedValue;\n        value           uniform {u_str};\n    }}\n\n"
            + f"    outlet\n    {{\n        type            inletOutlet;\n        inletValue      uniform (0 0 0);\n        value           uniform {u_str};\n    }}\n\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + "    exposed\n    {\n        type            slip;\n    }\n\n"
            + "    air_to_sink\n    {\n        type            noSlip;\n    }\n\n"
            + '    ".*"\n    {\n        type            slip;\n    }\n'
            + "}\n"
        ),
        "p": (
            _header("volScalarField", "0/air", "p")
            + "dimensions      [1 -1 -2 0 0 0 0];\n\n"
            + f"internalField   uniform {p_str};\n\n"
            + "boundaryField\n{\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + f'    ".*"\n    {{\n        type            calculated;\n        value           uniform {p_str};\n    }}\n'
            + "}\n"
        ),
        "p_rgh": (
            _header("volScalarField", "0/air", "p_rgh")
            + "dimensions      [1 -1 -2 0 0 0 0];\n\n"
            + f"internalField   uniform {p_str};\n\n"
            + "boundaryField\n{\n"
            + f"    outlet\n    {{\n        type            fixedValue;\n        value           uniform {p_str};\n    }}\n\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + f'    ".*"\n    {{\n        type            fixedFluxPressure;\n        value           uniform {p_str};\n    }}\n'
            + "}\n"
        ),
        "k": (
            _header("volScalarField", "0/air", "k")
            + "dimensions      [0 2 -2 0 0 0 0];\n\n"
            + f"internalField   uniform {k_str};\n\n"
            + "boundaryField\n{\n"
            + f"    inlet\n    {{\n        type            fixedValue;\n        value           uniform {k_str};\n    }}\n\n"
            + f"    outlet\n    {{\n        type            inletOutlet;\n        inletValue      uniform {k_str};\n        value           uniform {k_str};\n    }}\n\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + "    exposed\n    {\n        type            zeroGradient;\n    }\n\n"
            + f"    air_to_sink\n    {{\n        type            kqRWallFunction;\n        value           uniform {k_str};\n    }}\n\n"
            + '    ".*"\n    {\n        type            zeroGradient;\n    }\n'
            + "}\n"
        ),
        "omega": (
            _header("volScalarField", "0/air", "omega")
            + "dimensions      [0 0 -1 0 0 0 0];\n\n"
            + f"internalField   uniform {om_str};\n\n"
            + "boundaryField\n{\n"
            + f"    inlet\n    {{\n        type            fixedValue;\n        value           uniform {om_str};\n    }}\n\n"
            + f"    outlet\n    {{\n        type            inletOutlet;\n        inletValue      uniform {om_str};\n        value           uniform {om_str};\n    }}\n\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + "    exposed\n    {\n        type            zeroGradient;\n    }\n\n"
            + f"    air_to_sink\n    {{\n        type            omegaWallFunction;\n        value           uniform {om_str};\n    }}\n\n"
            + '    ".*"\n    {\n        type            zeroGradient;\n    }\n'
            + "}\n"
        ),
        "nut": (
            _header("volScalarField", "0/air", "nut")
            + "dimensions      [0 2 -1 0 0 0 0];\n\n"
            + "internalField   uniform 0;\n\n"
            + "boundaryField\n{\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + "    air_to_sink\n    {\n        type            nutkWallFunction;\n        value           uniform 0;\n    }\n\n"
            + '    ".*"\n    {\n        type            calculated;\n        value           uniform 0;\n    }\n'
            + "}\n"
        ),
        "alphat": (
            _header("volScalarField", "0/air", "alphat")
            + "dimensions      [1 -1 -1 0 0 0 0];\n\n"
            + "internalField   uniform 0;\n\n"
            + "boundaryField\n{\n"
            + "    ductTop\n    {\n        type            symmetry;\n    }\n\n"
            + "    ductSides\n    {\n        type            symmetry;\n    }\n\n"
            + "    air_to_sink\n    {\n"
            + "        type            compressible::alphatJayatillekeWallFunction;\n"
            + "        Prt             0.85;\n"
            + "        value           uniform 0;\n"
            + "    }\n\n"
            + '    ".*"\n    {\n        type            calculated;\n        value           uniform 0;\n    }\n'
            + "}\n"
        ),
    }


def _solid_p_field(region: str) -> str:
    return (
        _header("volScalarField", f"0/{region}", "p")
        + "dimensions      [1 -1 -2 0 0 0 0];\n\n"
        + "internalField   uniform 100000;\n\n"
        + "boundaryField\n{\n"
        + '    "duct(Top|Sides)"\n    {\n        type            symmetry;\n    }\n\n'
        + '    ".*"\n    {\n        type            calculated;\n        value           uniform 100000;\n    }\n'
        + "}\n"
    )


def _lid_t_field(q_spec: str = "uniform 0") -> str:
    t_str = _fmt(T_SOLID_INIT_K)
    return (
        _header("volScalarField", "0/lid", "T")
        + "dimensions      [0 0 0 1 0 0 0];\n\n"
        + f"internalField   uniform {t_str};\n\n"
        + "boundaryField\n{\n"
        + "    lidBottom\n    {\n"
        + "        type            externalWallHeatFluxTemperature;\n"
        + "        mode            flux;\n"
        + f"        q               {q_spec};\n"
        + "        kappaMethod     solidThermo;\n"
        + "        value           $internalField;\n"
        + "    }\n\n"
        + "    lid_to_sink\n    {\n"
        + "        type            compressible::turbulentTemperatureCoupledBaffleMixed;\n"
        + "        Tnbr            T;\n"
        + "        kappaMethod     solidThermo;\n"
        + "        value           $internalField;\n"
        + "    }\n\n"
        + "    exposed\n    {\n        type            zeroGradient;\n    }\n\n"
        + '    "duct(Top|Sides)"\n    {\n        type            symmetry;\n    }\n\n'
        + '    ".*"\n    {\n        type            zeroGradient;\n    }\n'
        + "}\n"
    )


def _sink_t_field() -> str:
    t_str = _fmt(T_SOLID_INIT_K)
    return (
        _header("volScalarField", "0/sink", "T")
        + "dimensions      [0 0 0 1 0 0 0];\n\n"
        + f"internalField   uniform {t_str};\n\n"
        + "boundaryField\n{\n"
        + "    sink_to_lid\n    {\n"
        + "        type            compressible::turbulentTemperatureCoupledBaffleMixed;\n"
        + "        Tnbr            T;\n"
        + "        kappaMethod     solidThermo;\n"
        + "        value           $internalField;\n"
        + "    }\n\n"
        + "    sink_to_air\n    {\n"
        + "        type            compressible::turbulentTemperatureCoupledBaffleMixed;\n"
        + "        Tnbr            T;\n"
        + "        kappaMethod     solidThermo;\n"
        + "        value           $internalField;\n"
        + "    }\n\n"
        + "    sinkSides\n    {\n        type            zeroGradient;\n    }\n\n"
        + "    exposed\n    {\n        type            zeroGradient;\n    }\n\n"
        + '    "duct(Top|Sides)"\n    {\n        type            symmetry;\n    }\n\n'
        + '    ".*"\n    {\n        type            zeroGradient;\n    }\n'
        + "}\n"
    )


def write_case(case_dir: str | Path) -> Path:
    """Write the full OpenFOAM case tree (with placeholder uniform 0 heat flux on lidBottom)."""
    root = Path(case_dir)
    files: dict[str, str] = {
        "system/controlDict": _control_dict(),
        "system/blockMeshDict": _block_mesh_dict(),
        "system/topoSetDict": _topo_set_dict(),
        "system/fvSchemes": _fv_schemes_solid("system"),
        "system/fvSolution": _fv_solution_root(),
        "system/air/fvSchemes": _fv_schemes_air(),
        "system/air/fvSolution": _fv_solution_air(),
        "system/lid/fvSchemes": _fv_schemes_solid("system/lid"),
        "system/lid/fvSolution": _fv_solution_solid("lid"),
        "system/sink/fvSchemes": _fv_schemes_solid("system/sink"),
        "system/sink/fvSolution": _fv_solution_solid("sink"),
        "constant/g": _gravity(),
        "constant/regionProperties": _region_properties(),
        "constant/air/thermophysicalProperties": _thermo_air(),
        "constant/air/turbulenceProperties": _turbulence_komega_sst(),
        "constant/air/radiationProperties": _radiation_off("air"),
        "constant/lid/thermophysicalProperties": _thermo_solid(
            "lid", mol_weight=63.546, kappa=400.0, cp=385.0, rho=8960.0
        ),
        "constant/lid/radiationProperties": _radiation_off("lid"),
        "constant/sink/thermophysicalProperties": _thermo_solid(
            "sink", mol_weight=26.982, kappa=200.0, cp=900.0, rho=2700.0
        ),
        "constant/sink/radiationProperties": _radiation_off("sink"),
        "0/lid/T": _lid_t_field("uniform 0"),
        "0/lid/p": _solid_p_field("lid"),
        "0/sink/T": _sink_t_field(),
        "0/sink/p": _solid_p_field("sink"),
    }
    for name, text in _air_fields().items():
        files[f"0/air/{name}"] = text

    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    return root


# ---------------------------------------------------------------------------
# OpenFOAM ASCII field parsing & conservative per-face flux assignment
# ---------------------------------------------------------------------------

def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def _extract_braced_block(text: str, key: str) -> str:
    m = re.search(rf"(?:^|\s){re.escape(key)}\s*\{{", text)
    if not m:
        raise KeyError(f"block {key!r} not found")
    start = m.end()
    depth = 1
    i = start
    n = len(text)
    while i < n and depth > 0:
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    if depth != 0:
        raise ValueError(f"unbalanced braces in block {key!r}")
    return text[start:i - 1]


def parse_patch_field(path: str | Path, patch: str, field_key: str = "value") -> np.ndarray:
    """Parse a boundary patch's scalar or vector List from an OpenFOAM ASCII volField file."""
    clean = _strip_comments(Path(path).read_text(encoding="utf-8"))
    bf = _extract_braced_block(clean, "boundaryField")
    pblock = _extract_braced_block(bf, patch)

    m_non = re.search(
        rf"(?:^|\s){re.escape(field_key)}\s+nonuniform\s+List<(scalar|vector)>\s*(\d+)\s*\(",
        pblock,
    )
    if m_non:
        kind = m_non.group(1)
        count = int(m_non.group(2))
        pos = m_non.end()
        if kind == "scalar":
            end = pblock.find(")", pos)
            if end < 0:
                raise ValueError(f"{path}:{patch}: unterminated scalar list")
            vals = np.fromstring(pblock[pos:end], sep=" ", dtype=np.float64)
            if vals.size != count:
                raise ValueError(f"{path}:{patch}: expected {count} scalars, got {vals.size}")
            return vals
        # vector list: count tuples of (x y z) before closing ')'
        depth = 1
        i = pos
        while i < len(pblock) and depth > 0:
            if pblock[i] == "(":
                depth += 1
            elif pblock[i] == ")":
                depth -= 1
            i += 1
        if depth != 0:
            raise ValueError(f"{path}:{patch}: unterminated vector list")
        body = pblock[pos:i - 1]
        vecs = re.findall(r"\(\s*([^\s()]+)\s+([^\s()]+)\s+([^\s()]+)\s*\)", body)
        if len(vecs) != count:
            raise ValueError(f"{path}:{patch}: expected {count} vectors, got {len(vecs)}")
        return np.asarray(vecs, dtype=np.float64)

    m_uni = re.search(rf"(?:^|\s){re.escape(field_key)}\s+uniform\s+([^;]+);", pblock)
    if m_uni:
        raw = m_uni.group(1).strip()
        if raw.startswith("(") and raw.endswith(")"):
            return np.fromstring(raw[1:-1], sep=" ", dtype=np.float64)
        return np.asarray(float(raw), dtype=np.float64)

    raise ValueError(f"{path}:{patch}: key {field_key!r} not found")


def load_die_power_n16() -> np.ndarray:
    """Load G3 crc32/w000 TT power map via scale_screen.power(st), summed over both dies -> (16, 16) W."""
    if str(DRY_DIR) not in sys.path:
        sys.path.insert(0, str(DRY_DIR))
    if STAGE_PKG.is_dir() and str(STAGE_PKG) not in sys.path:
        sys.path.append(str(STAGE_PKG))
    import scale_screen as ss  # noqa: E402

    st = ss.scaled()
    pmaps = ss.power(st)
    total = sum(pmaps.values())
    n = st.grid[0] // 3
    die = np.asarray(total[n:2 * n, n:2 * n], dtype=np.float64)
    if not np.all(np.isfinite(die)) or die.min() < 0:
        raise ValueError("invalid G3 die power map")
    return die


def face_grid_overlaps(
    centres: np.ndarray,
    x_edges: np.ndarray,
    y_edges: np.ndarray,
    *,
    dx: float = DX_M,
    dy: float = DY_M,
) -> tuple[np.ndarray, np.ndarray]:
    """Return 1D interval overlap matrices (ox, oy) of shapes (N_faces, nx) and (N_faces, ny).

    Each face is treated as [cx - dx/2, cx + dx/2] x [cy - dy/2, cy + dy/2]; dx, dy are scalars or one per face.
    Touching-edge noise below 1e-12 * dx (or dy) is zeroed.
    """
    pts = np.asarray(centres, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] < 2:
        raise ValueError(f"centres must have shape (N, 3) or (N, 2), got {pts.shape}")
    if not (np.all(np.asarray(dx) > 0) and np.all(np.asarray(dy) > 0)):
        raise ValueError("dx and dy must be positive")
    xe = np.asarray(x_edges, dtype=np.float64)
    ye = np.asarray(y_edges, dtype=np.float64)

    cx = pts[:, 0]
    cy = pts[:, 1]
    fx0, fx1 = cx - 0.5 * dx, cx + 0.5 * dx
    fy0, fy1 = cy - 0.5 * dy, cy + 0.5 * dy

    # 1D interval overlaps: (N_faces, nx) and (N_faces, ny); drop 1-ULP touching-edge noise.
    ox = np.maximum(0.0, np.minimum(fx1[:, None], xe[1:][None, :]) - np.maximum(fx0[:, None], xe[:-1][None, :]))
    oy = np.maximum(0.0, np.minimum(fy1[:, None], ye[1:][None, :]) - np.maximum(fy0[:, None], ye[:-1][None, :]))
    ox[ox < 1e-12 * np.reshape(dx, (-1, 1))] = 0.0
    oy[oy < 1e-12 * np.reshape(dy, (-1, 1))] = 0.0
    return ox, oy


def compute_lid_bottom_flux(
    centres: np.ndarray,
    die_power: np.ndarray,
    *,
    dx: float = DX_M,
    dy: float = DY_M,
    power_w: float = POWER_W,
) -> np.ndarray:
    """Conservatively map a (ny_d, nx_d) die power map (W) onto lidBottom face centres -> q (W/m^2).

    Each face is treated as the [cx - dx/2, cx + dx/2] x [cy - dy/2, cy + dy/2] cell on the uniform 0.5 mm grid.
    Faces outside [X_DIE_0, X_DIE_1] x [Y_DIE_0, Y_DIE_1] receive q = 0 (adiabatic).
    """
    pts = np.asarray(centres, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] < 2:
        raise ValueError(f"centres must have shape (N, 3) or (N, 2), got {pts.shape}")
    p_map = np.asarray(die_power, dtype=np.float64)
    if p_map.ndim != 2 or p_map.min() < 0 or not np.all(np.isfinite(p_map)):
        raise ValueError("die_power must be a non-negative finite 2D array")
    p_sum = float(p_map.sum())
    if not (p_sum > 0):
        raise ValueError("die_power must have positive total power")
    p_map = p_map * (power_w / p_sum)

    ny_d, nx_d = p_map.shape
    tx_edges = np.linspace(X_DIE_0, X_DIE_1, nx_d + 1)
    ty_edges = np.linspace(Y_DIE_0, Y_DIE_1, ny_d + 1)
    tile_area = (DIE_SIDE_M / nx_d) * (DIE_SIDE_M / ny_d)
    face_area = dx * dy

    ox, oy = face_grid_overlaps(pts, tx_edges, ty_edges, dx=dx, dy=dy)

    # Face power P_f = sum_{iy, ix} p_map[iy, ix] * (ox[f, ix] * oy[f, iy] / tile_area)
    p_face = np.einsum("fi,fj,ji->f", ox, oy, p_map) / tile_area
    q = p_face / face_area

    q_total = float(np.sum(q * face_area))
    rel = abs(q_total - power_w) / power_w
    if rel > 1e-9:
        raise ValueError(f"integrated flux {q_total:.12g} W deviates from {power_w} W by {rel:.3e} (> 1e-9)")
    return q


def format_scalar_list(values: np.ndarray) -> str:
    body = "\n".join(f"{float(v):.12g}" for v in values)
    return f"nonuniform List<scalar>\n{len(values)}\n(\n{body}\n)"


def set_flux(case_dir: str | Path, *, centres_path: str | Path | None = None) -> dict[str, float | int]:
    """Read lidBottom face centres from 0/lid/C and write nonuniform q in 0/lid/T."""
    root = Path(case_dir)
    c_path = Path(centres_path) if centres_path is not None else root / "0" / "lid" / "C"
    centres = parse_patch_field(c_path, "lidBottom", field_key="value")
    if centres.ndim != 2 or centres.shape[1] != 3:
        raise ValueError(f"{c_path}: lidBottom face centres must be a nonuniform vector list")
    if float(np.max(np.abs(centres[:, 2] - Z_LID_0))) > 1e-6:
        raise ValueError(f"{c_path}: lidBottom faces are not at z = {Z_LID_0}")

    die_power = load_die_power_n16()
    q = compute_lid_bottom_flux(centres, die_power)
    t_path = root / "0" / "lid" / "T"
    t_path.write_text(_lid_t_field(format_scalar_list(q)), encoding="utf-8", newline="\n")

    face_area = DX_M * DY_M
    total_w = float(np.sum(q * face_area))
    in_die = (
        (centres[:, 0] >= X_DIE_0)
        & (centres[:, 0] <= X_DIE_1)
        & (centres[:, 1] >= Y_DIE_0)
        & (centres[:, 1] <= Y_DIE_1)
    )
    return {
        "n_faces": int(len(q)),
        "n_die_faces": int(in_die.sum()),
        "n_nonzero_faces": int(np.count_nonzero(q > 0)),
        "Q_in_W": total_w,
        "q_max_W_m2": float(q.max()),
        "rel_err": abs(total_w - POWER_W) / POWER_W,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write G6 coarse conjugate OpenFOAM case or populate lidBottom flux.")
    ap.add_argument("case_dir", help="Target OpenFOAM case directory")
    ap.add_argument("--set-flux", action="store_true", help="Read 0/lid/C and write nonuniform q list into 0/lid/T")
    args = ap.parse_args(argv)

    if args.set_flux:
        info = set_flux(args.case_dir)
        print(
            f"lidBottom flux set: faces={info['n_faces']} die_faces={info['n_die_faces']} "
            f"Q_in={info['Q_in_W']:.10f} W q_max={info['q_max_W_m2']:.3e} W/m^2 rel_err={info['rel_err']:.2e}"
        )
    else:
        write_case(args.case_dir)
        counts = expected_cell_counts()
        print(
            f"case written to {args.case_dir}: expected cells lid={counts['lid']} "
            f"sink={counts['sink']} air={counts['air']} total={counts['total']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
