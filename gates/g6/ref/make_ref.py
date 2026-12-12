"""G6 OpenFOAM die-temperature reference: coarse v3's lid, sink and air plus the two dies, their films and per-tile power.

    python -B gates/g6/ref/make_ref.py write CASE {parity|full} POWER UNIT [--refine 2] [--second-order]
                                                                   (host; PYTHONPATH=<G4 stage pkg>)
    python -B gates/g6/ref/make_ref.py window BASE CASE POWER UNIT  (host: restart a converged full case, flow frozen)
    python -B gates/g6/ref/make_ref.py peak CASE                    (host, after the run: JSON on stdout)
    python -B gates/g6/ref/make_ref.py post CASE OUT                (host: peak + checks -> OUT/ref.json)

`parity`: the solids alone (lid, upper, bottom) with coarse v3's mean coefficient as a uniform Robin h on the lid top,
the registration's conduction-parity case. `full`: coarse v3's sink and air on top; `--refine 2` halves every column
(mesh check), `--second-order` uses linearUpwind on U, k, omega (flow-model check). POWER is a G3 power source key
(`v3-tt`, `v4-tt-test`), UNIT a window (`crc32/w000`). Dies sit under the lid centre, z < 0; every film value is read
from G6's scaled stack (`gates/g6/dry/scale_screen.py` `scaled()`).
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "coarse"))
sys.path.insert(0, str(HERE.parent / "dry"))
import make_case as mc  # noqa: E402

ROOT = mc.ROOT
POWER_DIRS = {"v3-tt": ROOT / "gates/g3/record/2026-11-23_power_v3", "v4-tt-test": ROOT / "gates/g3/record/2026-11-23_power_v4"}
N_TILES = 16
TILE_M = mc.DIE_SIDE_M / N_TILES                    # 0.3125 mm, the solvers' die cell
H_PARITY = 2180.846618470541                        # coarse v3 mean h_eff, W/(m^2 K) (record/2026-12-03_coarse_v3/screen.json)
NZ_DIE = 6                                          # one source cell plus five graded
LID_NZ = mc.NZ_BANDS[0]
PARITY_SCREEN = ROOT / "gates/g6/record/2026-12-03_coarse_v3/screen.json"   # solvers' uniform-h peaks at H_PARITY
PARITY_TOL = 0.01                                   # registration, conduction parity
WINDOW_ITERS = 1000                                # energy-only iterations after a frozen-flow restart


def stack():
    """{die: (thickness_m, source_m, source_side)} and the two film lists [(t_m, k)], read from the scaled stack."""
    import scale_screen as ss
    st = ss.scaled()
    names = [layer.name for layer in st.layers]
    i_up, i_bot = names.index("upper"), names.index("bottom")

    def films(layers):
        return [(layer.thickness_um * 1e-6, st.materials[layer.regions[0].material].k) for layer in layers]
    dies = {d.name: (d.thickness_um * 1e-6, d.source_um * 1e-6, d.source_side) for d in st.dies}
    k_si = {st.materials[d.regions[0].material].k for d in st.dies}
    if names[0] != "lid" or len(k_si) != 1 or st.materials["copper"].k != 400.0:
        raise ValueError(f"unexpected G6 stack {names}")
    return dies, films(st.layers[1:i_up]), films(st.layers[i_up + 1:i_bot]), k_si.pop()


def axis_edges(lo, hi, win0, extra=()):
    """Cell edges along one axis: 0.5 mm outside the die window, the 16 tile edges plus `extra` inside it."""
    win1 = win0 + mc.DIE_SIDE_M
    inside = np.concatenate([win0 + TILE_M * np.arange(N_TILES + 1), [e for e in extra if win0 < e < win1]])
    edges = np.concatenate([np.arange(lo, win0, mc.DX_M), inside, np.arange(win1, hi + mc.DX_M / 2, mc.DX_M)])
    return np.unique(np.round(edges, 9))


def lateral_edges(x_lo=mc.X_DUCT_0, x_hi=mc.X_DUCT_1, y_lo=mc.Y_DUCT_0, y_hi=mc.Y_DUCT_1, refine=1):
    """x carries the tile edges; y also the fin edges that cross the window, so lid, sink and dies stay conformal.
    `refine` splits every column into that many equal ones (the registration's mesh check uses 2)."""
    fins = [e for pair in mc.fin_y_ranges() for e in pair]
    out = []
    for e in (axis_edges(x_lo, x_hi, mc.X_DIE_0), axis_edges(y_lo, y_hi, mc.Y_DIE_0, fins)):
        out.append(np.concatenate([np.linspace(a, b, refine + 1)[:-1] for a, b in zip(e[:-1], e[1:])] + [e[-1:]]))
    return tuple(out)


def _grading(widths):
    """blockMesh multi-section grading: one uniform section per run of equal widths."""
    runs = []
    for w in np.round(widths, 12):
        if runs and runs[-1][0] == w:
            runs[-1][1] += 1
        else:
            runs.append([w, 1])
    return "(" + " ".join(f"({mc._fmt(w * n)} {n} 1)" for w, n in runs) + ")"


def _die_grading(t, src, side):
    """z grading of a die: one source cell of `src` on its source face, the rest in NZ_DIE - 1 cells growing away."""
    rest, n = mc._fmt(t - src), NZ_DIE - 1
    return (f"(({mc._fmt(src)} 1 1) ({rest} {n} 4))" if side == "bottom" else f"(({rest} {n} 0.25) ({mc._fmt(src)} 1 1))")


def _block_mesh(xe, ye, z, nz, gz, patches):
    """One hex block per z band over the whole lateral grid; `patches` maps name -> (type, faces by band index)."""
    nx, ny = len(xe) - 1, len(ye) - 1
    corners = ((xe[0], ye[0]), (xe[-1], ye[0]), (xe[-1], ye[-1]), (xe[0], ye[-1]))
    verts = [f"    ({mc._fmt(x)} {mc._fmt(y)} {mc._fmt(zz)})" for zz in z for x, y in corners]
    gx, gy = _grading(np.diff(xe)), _grading(np.diff(ye))
    blocks = [f"    hex ({' '.join(str(4 * k + i) for i in range(4))} {' '.join(str(4 * k + 4 + i) for i in range(4))}) "
              f"({nx} {ny} {n}) simpleGrading ({gx} {gy} {g})" for k, (n, g) in enumerate(zip(nz, gz))]
    face = {"x0": lambda b, t: (b, t, t + 3, b + 3), "x1": lambda b, t: (b + 1, b + 2, t + 2, t + 1),
            "y0": lambda b, t: (b, b + 1, t + 1, t), "y1": lambda b, t: (b + 3, t + 3, t + 2, b + 2),
            "z0": lambda b, t: (b, b + 3, b + 2, b + 1), "z1": lambda b, t: (t, t + 1, t + 2, t + 3)}
    body = []
    for name, (ptype, faces) in patches.items():
        fs = "\n".join(f"            ({' '.join(map(str, face[s](4 * k, 4 * k + 4)))})" for s, k in faces)
        body.append(f"    {name}\n    {{\n        type {ptype};\n        faces\n        (\n{fs}\n        );\n    }}")
    return (mc._header("dictionary", "system", "blockMeshDict") + "scale   1;\n\nvertices\n(\n" + "\n".join(verts)
            + "\n);\n\nblocks\n(\n" + "\n".join(blocks) + "\n);\n\nedges\n(\n);\n\nboundary\n(\n" + "\n".join(body) + "\n);\n")


def _box(name, action, lo, hi):
    return (f"    {{ name {name}; type cellSet; action {action}; source boxToCell; "
            f"box ({' '.join(mc._fmt(v) for v in lo)}) ({' '.join(mc._fmt(v) for v in hi)}); }}")


def _zone(zone, cset):
    return f"    {{ name {zone}; type cellZoneSet; action new; source setToCellZone; set {cset}; }}"


def _topo_set(kind, z_bot, z_mid):
    lid = (mc.X_LID_0, mc.Y_LID_0, mc.Z_LID_0), (mc.X_LID_1, mc.Y_LID_1, mc.Z_LID_1)
    acts = [_box("upperCells", "new", (mc.X_DIE_0, mc.Y_DIE_0, z_mid), (mc.X_DIE_1, mc.Y_DIE_1, 0.0)), _zone("upper", "upperCells"),
            _box("bottomCells", "new", (mc.X_DIE_0, mc.Y_DIE_0, z_bot), (mc.X_DIE_1, mc.Y_DIE_1, z_mid)), _zone("bottom", "bottomCells"),
            _box("lidCells", "new", *lid), _zone("lid", "lidCells")]
    keep = ["lidCells", "upperCells", "bottomCells"]
    if kind == "full":
        acts.append(_box("sinkCells", "new", (mc.X_SINK_0, mc.Y_SINK_0, mc.Z_LID_1), (mc.X_SINK_1, mc.Y_SINK_1, mc.Z_BASE_1)))
        acts += [_box("sinkCells", "add", (mc.X_SINK_0, y0, mc.Z_BASE_1), (mc.X_SINK_1, y1, mc.Z_FIN_1)) for y0, y1 in mc.fin_y_ranges()]
        acts += [_zone("sink", "sinkCells"),
                 _box("airCells", "new", (mc.X_DUCT_0, mc.Y_DUCT_0, mc.Z_BASE_1), (mc.X_DUCT_1, mc.Y_DUCT_1, mc.Z_TOP)),
                 "    { name airCells; type cellSet; action subtract; source cellToCell; set sinkCells; }",
                 _zone("air", "airCells")]
        keep += ["sinkCells", "airCells"]
    acts.append(f"    {{ name keepCells; type cellSet; action new; source cellToCell; set {keep[0]}; }}")
    acts += [f"    {{ name keepCells; type cellSet; action add; source cellToCell; set {s}; }}" for s in keep[1:]]
    return mc._header("dictionary", "system", "topoSetDict") + "actions\n(\n" + "\n".join(acts) + "\n);\n"


def _coupled(nbr, films):
    t, k = (" ".join(mc._fmt(v[i]) for v in films) for i in (0, 1))
    return (f"    {nbr}\n    {{\n        type            compressible::turbulentTemperatureRadCoupledMixed;\n"
            "        Tnbr            T;\n        kappaMethod     solidThermo;\n"
            f"        thicknessLayers ({t});\n        kappaLayers     ({k});\n        value           $internalField;\n    }}\n\n")


def _solid_t(region, entries):
    return (mc._header("volScalarField", f"0/{region}", "T") + "dimensions      [0 0 0 1 0 0 0];\n\n"
            + f"internalField   uniform {mc._fmt(mc.T_SOLID_INIT_K)};\n\nboundaryField\n{{\n" + "".join(entries)
            + '    "duct(Top|Sides)"\n    {\n        type            symmetry;\n    }\n\n'
            + '    ".*"\n    {\n        type            zeroGradient;\n    }\n}\n')


def die_maps(power, unit):
    """{die: (16, 16) W, rows y} for one G3 window, scaled to mc.POWER_W over both dies."""
    import scale_screen as ss
    g4 = ss.g4
    dyn, _, _ = g4.load_g3_unit_power(POWER_DIRS[power], unit, expected_manifest_sha=g4.G3_POWER_SOURCES[power][0])
    dyn = np.asarray(dyn, dtype=np.float64) * (mc.POWER_W / float(np.sum(dyn)))
    n = N_TILES * N_TILES
    return {die: dyn[i * n:(i + 1) * n].reshape(N_TILES, N_TILES) for i, die in enumerate(g4.DIES)}


def source_z(dies, z_mid):
    """{die: (z0, z1)} of each die's source cell; the dies meet at z_mid (F2F: both sources face it)."""
    out = {}
    for die, (t, src, side) in dies.items():
        top = 0.0 if die == "upper" else z_mid
        bot = top - t
        out[die] = (bot, bot + src) if side == "bottom" else (top - src, top)
    return out


def _tile_sources(die, pmap, zr):
    """(topoSetDict, fvOptions) for one die: a cellSet per powered tile, boxed on exactly its source cells (built once
    by `topoSet -region die`; a geometric fvOption selection re-runs every iteration), and one absolute source on h."""
    sets, ents = [], []
    for iy, ix in zip(*np.nonzero(pmap)):
        x0, y0 = mc.X_DIE_0 + ix * TILE_M, mc.Y_DIE_0 + iy * TILE_M
        sets.append(_box(f"t_{iy}_{ix}", "new", (x0, y0, zr[0]), (x0 + TILE_M, y0 + TILE_M, zr[1])))
        ents.append(f"t_{iy}_{ix}\n{{\n    type            scalarSemiImplicitSource;\n    selectionMode   cellSet;\n"
                    f"    cellSet         t_{iy}_{ix};\n    volumeMode      absolute;\n"
                    f"    injectionRateSuSp {{ h ({float(pmap[iy, ix]):.12g} 0); }}\n}}\n")
    return (mc._header("dictionary", f"system/{die}", "topoSetDict") + "actions\n(\n" + "\n".join(sets) + "\n);\n",
            mc._header("dictionary", f"constant/{die}", "fvOptions") + "\n".join(ents))


def _air_schemes(second_order):
    """Coarse v3's air schemes; `second_order` swaps upwind for TVD-limited second order on U, k and omega (the
    flow-model check; unlimited linearUpwind stalled at a p_rgh residual of 1.6e-2, runs/ref_full_v2)."""
    text = mc._fv_schemes_air()
    if second_order:
        for f, scheme in (("U", "limitedLinearV 1"), ("k", "limitedLinear 1"), ("omega", "limitedLinear 1")):
            a = f"div(phi,{f})" + " " * (16 - len(f"div(phi,{f})")) + "bounded Gauss upwind;"
            if text.count(a) != 1:
                raise ValueError(f"air fvSchemes: expected one {a!r}")
            text = text.replace(a, a.replace("upwind;", f"{scheme};"))
    return text


def write(case, kind, power, unit, refine=1, second_order=False):
    """Write the case tree; returns the meta (cells by design, power by die, films) also saved as case/ref_meta.json."""
    if kind not in ("parity", "full") or refine < 1 or (kind == "parity" and (refine != 1 or second_order)):
        raise ValueError(f"{kind} refine={refine} second_order={second_order}")
    case = Path(case)
    dies, tim, mid, k_si = stack()
    z_mid = -dies["upper"][0]
    z_bot = z_mid - dies["bottom"][0]
    zsrc = source_z(dies, z_mid)
    maps = die_maps(power, unit)
    gz_dies = [_die_grading(*dies["bottom"]), _die_grading(*dies["upper"])]
    if kind == "full":
        xe, ye = lateral_edges(refine=refine)
        z = (z_bot, z_mid, *mc.Z_LEVELS)
        nz = (NZ_DIE, NZ_DIE, *mc.NZ_BANDS)
        gz = (*gz_dies, "1", "1", "1", "1")
        side = [(s, k) for s in ("x0", "x1", "y0", "y1") for k in (0, 1, 2)] + [(s, 3) for s in ("x0", "x1")]
        patches = {"inlet": ("patch", [("x0", 4), ("x0", 5)]), "outlet": ("patch", [("x1", 4), ("x1", 5)]),
                   "ductTop": ("symmetry", [("z1", 5)]),
                   "ductSides": ("symmetry", [(s, k) for s in ("y0", "y1") for k in (4, 5)]),
                   "sinkSides": ("wall", [("y0", 3), ("y1", 3)]), "unused": ("patch", [("z0", 0), *side])}
        regions = "    fluid\n    (\n        air\n    )\n\n    solid\n    (\n        lid\n        sink\n        upper\n        bottom\n    )\n"
    else:
        xe, ye = lateral_edges(mc.X_LID_0, mc.X_LID_1, mc.Y_LID_0, mc.Y_LID_1)
        z = (z_bot, z_mid, mc.Z_LID_0, mc.Z_LID_1)
        nz, gz = (NZ_DIE, NZ_DIE, LID_NZ), (*gz_dies, "1")
        patches = {"lidTop": ("wall", [("z1", 2)]),
                   "unused": ("patch", [("z0", 0)] + [(s, k) for s in ("x0", "x1", "y0", "y1") for k in (0, 1, 2)])}
        regions = "    fluid\n    (\n    )\n\n    solid\n    (\n        lid\n        upper\n        bottom\n    )\n"
    lid_top = ("    lidTop\n    {\n        type            externalWallHeatFluxTemperature;\n        mode            coefficient;\n"
               f"        h               uniform {mc._fmt(H_PARITY)};\n        Ta              constant {mc._fmt(mc.T_INLET_K)};\n"
               "        kappaMethod     solidThermo;\n        value           $internalField;\n    }\n\n")
    lid_sink = ("    lid_to_sink\n    {\n        type            compressible::turbulentTemperatureCoupledBaffleMixed;\n"
                "        Tnbr            T;\n        kappaMethod     solidThermo;\n        value           $internalField;\n    }\n\n")
    ctrl = mc._control_dict()
    ctrl = ctrl.split("functions\n")[0] if kind == "parity" else ctrl.replace("patches         (lid_to_sink lidBottom);", "patches         (lid_to_sink lid_to_upper);")
    files = {
        "system/controlDict": ctrl, "system/blockMeshDict": _block_mesh(xe, ye, z, nz, gz, patches),
        "system/topoSetDict": _topo_set(kind, z_bot, z_mid), "system/fvSchemes": mc._fv_schemes_solid("system"),
        "system/fvSolution": mc._fv_solution_root(), "constant/g": mc._gravity(),
        "constant/regionProperties": mc._header("dictionary", "constant", "regionProperties") + f"regions\n(\n{regions});\n",
        "constant/lid/thermophysicalProperties": mc._thermo_solid("lid", mol_weight=63.546, kappa=400.0, cp=385.0, rho=8960.0),
        "0/lid/T": _solid_t("lid", [lid_top if kind == "parity" else lid_sink, _coupled("lid_to_upper", tim)]),
        "0/upper/T": _solid_t("upper", [_coupled("upper_to_lid", tim), _coupled("upper_to_bottom", mid)]),
        "0/bottom/T": _solid_t("bottom", [_coupled("bottom_to_upper", mid)]),
    }
    for die in ("upper", "bottom"):
        files[f"constant/{die}/thermophysicalProperties"] = mc._thermo_solid(die, mol_weight=28.09, kappa=k_si, cp=700.0, rho=2330.0)
        files[f"system/{die}/topoSetDict"], files[f"constant/{die}/fvOptions"] = _tile_sources(die, maps[die], zsrc[die])
    for region in ("lid", "upper", "bottom"):
        files[f"constant/{region}/radiationProperties"] = mc._radiation_off(region)
        files[f"system/{region}/fvSchemes"] = mc._fv_schemes_solid(f"system/{region}")
        files[f"system/{region}/fvSolution"] = mc._fv_solution_solid("lid").replace("system/lid", f"system/{region}")
        files[f"0/{region}/p"] = mc._solid_p_field(region).replace('"0/lid"', f'"0/{region}"')
    if kind == "full":
        files.update({
            "system/air/fvSchemes": _air_schemes(second_order), "system/air/fvSolution": mc._fv_solution_air(),
            "system/sink/fvSchemes": mc._fv_schemes_solid("system/sink"), "system/sink/fvSolution": mc._fv_solution_solid("sink"),
            "constant/air/thermophysicalProperties": mc._thermo_air(), "constant/air/turbulenceProperties": mc._turbulence_komega_sst(),
            "constant/air/radiationProperties": mc._radiation_off("air"),
            "constant/sink/thermophysicalProperties": mc._thermo_solid("sink", mol_weight=26.982, kappa=200.0, cp=900.0, rho=2700.0),
            "constant/sink/radiationProperties": mc._radiation_off("sink"),
            "0/sink/T": mc._sink_t_field(), "0/sink/p": mc._solid_p_field("sink"),
            **{f"0/air/{k}": v for k, v in mc._air_fields().items()},
        })
    def n_win(e, w0):
        return int(np.sum((e[:-1] >= w0 - 1e-12) & (e[1:] <= w0 + mc.DIE_SIDE_M + 1e-12)))
    meta = {"kind": kind, "power": power, "unit": unit, "refine": refine, "second_order": second_order, "columns": [len(xe) - 1, len(ye) - 1],
            "blockMesh_cells": (len(xe) - 1) * (len(ye) - 1) * sum(nz),
            "die_cells": 2 * NZ_DIE * n_win(xe, mc.X_DIE_0) * n_win(ye, mc.Y_DIE_0),
            "power_W": {d: float(m.sum()) for d, m in maps.items()}, "source_z_m": zsrc,
            "films": {"tim": tim, "mid": mid}, "k_si": k_si, "h_parity": H_PARITY if kind == "parity" else None}
    files["ref_meta.json"] = json.dumps(meta, indent=1) + "\n"
    for rel, text in files.items():
        p = case / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    return meta


def read_internal(path):
    """internalField of an ASCII volScalarField (N,) or volVectorField (N, 3)."""
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r"internalField\s+nonuniform\s+List<(scalar|vector)>\s*(\d+)\s*\(", text)
    end = text.index("\n)", m.end())
    vals = np.array(text[m.end():end].replace("(", " ").replace(")", " ").split(), dtype=np.float64)
    vals = vals.reshape(-1, 3) if m.group(1) == "vector" else vals
    if len(vals) != int(m.group(2)):
        raise ValueError(f"{path}: expected {m.group(2)} values, got {len(vals)}")
    return vals


def tile_means(t, c, v, zr):
    """(16, 16) volume-weighted mean T over the source cells (centres inside zr) of each tile; rows y."""
    sel = (c[:, 2] > zr[0]) & (c[:, 2] < zr[1])
    ix = np.floor((c[sel, 0] - mc.X_DIE_0) / TILE_M).astype(int)
    iy = np.floor((c[sel, 1] - mc.Y_DIE_0) / TILE_M).astype(int)
    if ix.min() < 0 or iy.min() < 0 or ix.max() >= N_TILES or iy.max() >= N_TILES:
        raise ValueError("source cells outside the die window")
    num, den = np.zeros((N_TILES, N_TILES)), np.zeros((N_TILES, N_TILES))
    np.add.at(num, (iy, ix), t[sel] * v[sel])
    np.add.at(den, (iy, ix), v[sel])
    if (den == 0).any():
        raise ValueError("a tile has no source cell")
    return num / den


def peak(case):
    """Die peak rise above T_inlet: max over both dies' 16 x 16 source tile means, at the latest time."""
    case = Path(case)
    meta = json.loads((case / "ref_meta.json").read_text(encoding="utf-8"))
    last = max((d for d in case.iterdir() if d.is_dir() and re.fullmatch(r"[0-9.]+", d.name) and d.name != "0"),
               key=lambda d: float(d.name))
    if meta.get("restart_from") and float(last.name) <= float(meta["restart_time"]):
        raise ValueError(f"{case}: no time newer than the restart time {meta['restart_time']}")
    out = {"time": last.name}
    for die in ("upper", "bottom"):
        m = tile_means(read_internal(last / die / "T"), read_internal(case / "0" / die / "C"),
                       read_internal(case / "0" / die / "V"), meta["source_z_m"][die])
        out[f"{die}_peak_rise_K"] = float(m.max() - mc.T_INLET_K)
    out["peak_rise_K"] = max(out["upper_peak_rise_K"], out["bottom_peak_rise_K"])
    return out


def post(case, out):
    """Die peak plus, for `full`, coarse post.py's checks (residuals, checkpoint map, energy balance) with the heat
    entering the lid through lid_to_upper; writes OUT/ref.json and returns whether every check passed."""
    import post as cp
    case, out = Path(case), Path(out)
    meta = json.loads((case / "ref_meta.json").read_text(encoding="utf-8"))
    solids = {r: {"h": mc.RESIDUAL_THRESHOLDS["lid"]["h"]} for r in ("lid", "upper", "bottom")}
    doc = {"meta": meta, **peak(case)}
    if meta["kind"] == "full":
        fluid = {"air": {"h": cp.RESIDUAL_THRESHOLDS["air"]["h"]}} if meta.get("restart_from") else {}  # frozen flow
        thresholds = {**cp.RESIDUAL_THRESHOLDS, **solids, **fluid}
        if meta.get("second_order") or meta.get("refine", 1) > 1:
            # The flow-model and mesh re-solves stall (p_rgh 5e-3 to 4e-2, runs/ref_full_v2, v3, v4) while T and h_eff
            # hold still; the registration (amended 4 Dec) judges them by the checkpoint-map and energy checks alone.
            thresholds = {r: {f: 1.0 for f in fs} for r, fs in thresholds.items()}   # still fails a diverging run
            doc["residual_check"] = "waived: validity re-solve (registration, flow model and mesh)"
        _, pdoc = cp.evaluate_case(case, out_dir=out, in_patch="lid_to_upper", q_in_w=sum(meta["power_W"].values()),
                                   edges=lateral_edges(refine=meta.get("refine", 1)), residual_thresholds=thresholds)
        doc.update(ok=pdoc["ok"], reasons=pdoc["reasons"], h_eff_mean_W_m2K=pdoc["h_eff_mean_W_m2K"])
    else:
        res = cp.parse_solver_residuals(case / "solver.log", thresholds=solids)
        reasons = [*res["missing"], *res["exceeded"]]
        # The registration's conduction-parity rule: within 1% of every solver's uniform-h peak (coarse v3 `plain`,
        # the same window and h), so it holds only for that window.
        if (meta["power"], meta["unit"]) != ("v3-tt", "crc32/w000"):
            reasons.append("parity references exist only for v3-tt crc32/w000")
        else:
            screen = json.loads(PARITY_SCREEN.read_text(encoding="utf-8"))["solvers"]
            rel = {s: (doc["peak_rise_K"] - v["peak_rise_K"]["plain"]) / v["peak_rise_K"]["plain"] for s, v in screen.items()}
            doc["parity_rel"] = rel
            reasons += [f"parity {s} {r:+.4f} beyond 1%" for s, r in rel.items() if abs(r) > PARITY_TOL]
        doc.update(ok=not reasons, reasons=reasons, solver_residuals=res)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ref.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    return doc["ok"]


def window(base, case, power, unit):
    """A copy of a converged `full` case (its mesh, 0/ and latest time) with another window's tile sources, the flow
    frozen and WINDOW_ITERS more energy iterations; returns its meta."""
    base, case = Path(base), Path(case)
    meta = json.loads((base / "ref_meta.json").read_text(encoding="utf-8"))
    times = sorted((d for d in base.iterdir() if d.is_dir() and re.fullmatch(r"[0-9.]+", d.name)), key=lambda d: float(d.name))
    last = times[-1]
    ref = base.parent / "ref.json"   # run_ref.sh's post output beside the case
    doc = json.loads(ref.read_text(encoding="utf-8")) if ref.is_file() else {}
    if meta["kind"] != "full" or meta.get("restart_from") or not doc.get("ok") or doc.get("time") != last.name:
        raise ValueError(f"{base} is not a converged full base case (needs {ref} ok at time {last.name})")
    shutil.copytree(base, case, ignore=lambda d, names: [n for n in names if Path(d) == base and (
        n.endswith(".log") or n == "postProcessing" or (re.fullmatch(r"[0-9.]+", n) and n not in ("0", last.name)))])
    dies, _, _, _ = stack()
    zsrc = source_z(dies, -dies["upper"][0])
    maps = die_maps(power, unit)
    for die in ("upper", "bottom"):
        topo, fvo = _tile_sources(die, maps[die], zsrc[die])
        (case / f"system/{die}/topoSetDict").write_text(topo, encoding="utf-8", newline="\n")
        (case / f"constant/{die}/fvOptions").write_text(fvo, encoding="utf-8", newline="\n")
    sub = [(case / "system/air/fvSolution", "SIMPLE\n{\n", "SIMPLE\n{\n    frozenFlow      yes;\n"),
           (case / "system/controlDict", "startFrom       startTime;", "startFrom       latestTime;"),
           (case / "system/controlDict", f"endTime         {mc.MAX_ITER};", f"endTime         {int(float(last.name)) + WINDOW_ITERS};")]
    for path, a, b in sub:
        text = path.read_text(encoding="utf-8")
        if text.count(a) != 1:
            raise ValueError(f"{path}: expected one {a!r}")
        path.write_text(text.replace(a, b), encoding="utf-8", newline="\n")
    meta.update(power=power, unit=unit, power_W={d: float(m.sum()) for d, m in maps.items()},
                restart_from=str(base), restart_time=last.name, frozen_flow=True)
    (case / "ref_meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
    return meta


if __name__ == "__main__":
    if sys.argv[1] == "write":
        ap = argparse.ArgumentParser()
        ap.add_argument("case")
        ap.add_argument("kind", choices=("parity", "full"))
        ap.add_argument("power")
        ap.add_argument("unit")
        ap.add_argument("--refine", type=int, default=1)
        ap.add_argument("--second-order", action="store_true")
        a = ap.parse_args(sys.argv[2:])
        print(json.dumps(write(a.case, a.kind, a.power, a.unit, a.refine, a.second_order), indent=1))
    elif sys.argv[1] == "window":
        print(json.dumps(window(*sys.argv[2:6]), indent=1))
    elif sys.argv[1] == "peak":
        print(json.dumps(peak(sys.argv[2]), indent=1))
    elif sys.argv[1] == "post":
        raise SystemExit(0 if post(sys.argv[2], sys.argv[3]) else 1)
    else:
        raise SystemExit(__doc__)
