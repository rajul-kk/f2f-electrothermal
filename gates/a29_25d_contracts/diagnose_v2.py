"""Post-hoc diagnosis of the v2 FAIL: mesh convergence behind B3, and sound neighbour baselines behind B1.

Usage: python -B gates/a29_25d_contracts/diagnose_v2.py <v2 result.json> <out.json>
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from f2fet import _g4 as g4
from f2fet import geom
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et

from gates.a29_25d_contracts import contracts_gate as g29
from gates.a29_25d_contracts import contracts_validate_v2 as v2

TILE_M, HTC_TOP, HTC_BOT, CH, PAD = 0.5e-3, 3500.0, 200.0, 16, 4
T_LIMS_K = np.arange(373.15, 474.0, 5.0)


def boxes_for(shape, gap):
    """((nx, ny), chiplet boxes) of a v2 B1 package."""
    step = CH + gap
    org = [(r, c) for r in range(2) for c in range(2)] if shape == "2x2" else [(0, c) for c in range(4)]
    boxes = [(PAD + r * step, PAD + r * step + CH, PAD + c * step, PAD + c * step + CH) for r, c in org]
    return (boxes[-1][3] + PAD, boxes[-1][1] + PAD), boxes


def voxels(grid_xy, boxes, lid_mm, r, m):
    """(k per cell [nz, ny, nx], cell heights, tile index per lateral cell, -1 outside chiplets) at r x r x m refinement."""
    nx, ny = grid_xy
    tile = np.full((ny, nx), -1)
    pos = 0
    for r0, r1, c0, c1 in boxes:
        tile[r0:r1, c0:c1] = pos + np.arange((r1 - r0) * (c1 - c0)).reshape(r1 - r0, c1 - c0)
        pos += (r1 - r0) * (c1 - c0)
    tile = np.kron(tile, np.ones((r, r), int))
    layers = [np.full(tile.shape, 130.0), np.where(tile >= 0, 130.0, 3.0), np.full(tile.shape, 5.0), np.full(tile.shape, 400.0)]
    dz = np.repeat(np.array([100e-6, 100e-6, 50e-6, lid_mm * 1e-3]) / m, m)
    return np.repeat(np.array(layers), m, axis=0), dz, tile


def fvm(grid_xy, boxes, lid_mm, r, m):
    """(conductance matrix, tile averaging matrix [tiles, cells]); a tile's power spreads evenly over its cells."""
    k, dz, tile = voxels(grid_xy, boxes, lid_mm, r, m)
    h, idx = TILE_M / r, np.arange(k.size).reshape(k.shape)
    H = dz[:, None, None]
    ij, g = [], []
    for a, b in ((np.s_[:, :, :-1], np.s_[:, :, 1:]), (np.s_[:, :-1], np.s_[:, 1:])):
        ij.append((idx[a].ravel(), idx[b].ravel()))
        g.append((2 * H * k[a] * k[b] / (k[a] + k[b])).ravel())
    ij.append((idx[:-1].ravel(), idx[1:].ravel()))
    g.append((h * h / (H[:-1] / (2 * k[:-1]) + H[1:] / (2 * k[1:]))).ravel())
    i, j, g = np.concatenate([x[0] for x in ij]), np.concatenate([x[1] for x in ij]), np.concatenate(g)
    d = np.bincount(i, g, k.size) + np.bincount(j, g, k.size)
    for layer, htc in ((0, HTC_BOT), (-1, HTC_TOP)):
        d[idx[layer].ravel()] += h * h / (dz[layer] / (2 * k[layer].ravel()) + 1 / htc)
    A = sp.diags(d) - sp.coo_matrix((np.r_[g, g], (np.r_[i, j], np.r_[j, i])), shape=(k.size, k.size))
    rows, cells = np.tile(tile[tile >= 0], m), idx[m:2 * m][:, tile >= 0].ravel()
    M = sp.csr_matrix((np.full(len(rows), 1 / (r * r * m)), (rows, cells)), shape=(tile.max() + 1, k.size))
    return A.tocsc(), M


def fvm_R(grid_xy, boxes, lid_mm, r, m):
    """Tile-mean response matrix of the refined FVM network."""
    A, M = fvm(grid_xy, boxes, lid_mm, r, m)
    lu = spla.splu(A, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
    return np.hstack([M @ lu.solve(M[s:s + 128].T.toarray()) for s in range(0, M.shape[0], 128)])


def fvm_T(grid_xy, boxes, lid_mm, r, m, P):
    """Tile-mean temperatures of the refined FVM network at tile powers P."""
    A, M = fvm(grid_xy, boxes, lid_mm, r, m)
    b = M.T @ P
    x, info = spla.cg(A, b, rtol=1e-10, maxiter=20000, M=sp.diags(1 / A.diagonal()))
    if info:
        raise RuntimeError(f"CG did not converge ({info})")
    return g29.T_AMB_K + M @ x


def ccx_T(grid_xy, boxes, lid_mm, r, m, P):
    """Tile-mean temperatures from CalculiX DC3D8 on the same refined mesh."""
    k, dz, tile = voxels(grid_xy, boxes, lid_mm, r, m)
    nz, ny, nx = k.shape
    h = TILE_M / r
    nid = np.arange((nz + 1) * (ny + 1) * (nx + 1)).reshape(nz + 1, ny + 1, nx + 1)
    zz, yy, xx = np.meshgrid(np.r_[0, np.cumsum(dz)], np.arange(ny + 1) * h, np.arange(nx + 1) * h, indexing="ij")
    lo, hi = nid[:-1], nid[1:]
    conn = np.stack([f[s].ravel() for f in (lo, hi) for s in
                     (np.s_[:, :-1, :-1], np.s_[:, :-1, 1:], np.s_[:, 1:, 1:], np.s_[:, 1:, :-1])], axis=1)
    eid = np.arange(k.size).reshape(k.shape)
    chip, t_of = eid[m:2 * m][:, tile >= 0].ravel(), np.tile(tile[tile >= 0], m)
    q = P[t_of] / (TILE_M * TILE_M * 100e-6)
    with tempfile.TemporaryDirectory() as td:
        with open(Path(td) / "p.inp", "w", newline="\n") as f:
            f.write("*NODE, NSET=NALL\n")
            np.savetxt(f, np.c_[nid.ravel() + 1, xx.ravel(), yy.ravel(), zz.ravel()], "%d, %.9e, %.9e, %.9e")
            f.write("*ELEMENT, TYPE=DC3D8, ELSET=EALL\n")
            np.savetxt(f, np.c_[eid.ravel(), conn] + 1, "%d", ", ")
            for kv in np.unique(k):
                f.write(f"*ELSET, ELSET=E{int(kv)}\n")
                np.savetxt(f, eid[k == kv] + 1, "%d")
                f.write(f"*MATERIAL, NAME=M{int(kv)}\n*CONDUCTIVITY\n{kv}\n*SOLID SECTION, ELSET=E{int(kv)}, MATERIAL=M{int(kv)}\n")
            f.write("*STEP\n*HEAT TRANSFER, STEADY STATE\n*DFLUX\n")
            f.writelines(f"{e + 1}, BF, {v:.9e}\n" for e, v in zip(chip, q))
            f.write("*FILM\n")
            f.writelines(f"{e + 1}, F1, {g29.T_AMB_K}, {HTC_BOT}\n" for e in eid[0].ravel())
            f.writelines(f"{e + 1}, F2, {g29.T_AMB_K}, {HTC_TOP}\n" for e in eid[-1].ravel())
            f.write("*NODE FILE\nNT\n*END STEP\n")
        subprocess.run(["docker", "run", "--rm", "-v", f"{Path(td).as_posix()}:/work", "-w", "/work", v2.CCX_IMAGE,
                        "ccx", "-i", "p"], capture_output=True, text=True, timeout=1500, check=True)
        T, on = np.full(nid.size, np.nan), False
        for ln in (Path(td) / "p.frd").read_text(errors="ignore").splitlines():
            if ln.startswith(" -4"):
                on = "NDTEMP" in ln
            elif ln.startswith(" -3"):
                on = False
            elif on and ln.startswith(" -1"):
                T[int(ln[3:13]) - 1] = float(ln[13:25])
    if np.isnan(T).any():
        raise RuntimeError("CalculiX returned no temperature for some nodes")
    return np.bincount(t_of, T[conn[chip]].mean(axis=1)) / np.bincount(t_of)


def neighbour_limit(R, ch_tiles, dyn, anchor, curve, s_hi, zn, t_lims):
    """Best scale with neighbours assumed at t_lim; zn: zones disclosed (None: full maps); own tiles must obey it too."""
    n, V = len(dyn), len(ch_tiles)
    zone = np.repeat(np.repeat(np.arange(zn * zn).reshape(zn, zn), CH // zn, 0), CH // zn, 1).ravel() if zn else np.arange(CH * CH)
    Rz = {(v, u): np.stack([R[np.ix_(ch_tiles[v], ch_tiles[u][zone == z])].max(axis=1) for z in range(zone.max() + 1)], 1)
          for v in range(V) for u in range(V) if u != v}

    def ok(s, t_lim):
        P = dyn + et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s).tiles(np.full(n, t_lim))
        for v, tv in enumerate(ch_tiles):
            nb = sum(Rz[v, u] @ np.bincount(zone, P[ch_tiles[u]]) for u in range(V) if u != v)
            good, U, _ = g29.vendor_local_solve(R[np.ix_(tv, tv)], dyn[tv], anchor[tv], curve, nb, s)
            if not good or U.max() > t_lim:
                return False
        return True

    best = (0.0, None)
    for t in t_lims:
        lo, hi = max(best[0], 1e-3), 2 * s_hi
        if not ok(lo, t):
            continue
        while hi / lo - 1 > g29.RTOL:
            mid = (lo * hi) ** 0.5
            lo, hi = (mid, hi) if ok(mid, t) else (lo, mid)
        best = max(best, (lo, float(t)), key=lambda x: x[0])
    return best


def runaway(R, dyn, anchor, curve, s, max_it=20000):
    """True when the monotone chain from ambient passes T_cap at scale s."""
    n = len(dyn)
    lk = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
    T = np.full(n, g29.T_AMB_K)
    for _ in range(max_it):
        T = g29.T_AMB_K + R @ (dyn + lk.tiles(T))
        if T.max() > g29.T_CAP_K:
            return True
    return False


def package(name):
    """(dyn, anchor, grid, boxes, lid_mm, coarse R, chiplet tiles) of a v2 B1 package."""
    tpu, ibx = g29._load_routed_tile_map(g29.TPU_MAP, 18.0), g29._load_routed_tile_map(g29.IBEX_MAP, 14.0)
    shape, mix, g, lid = name.split("_")
    lid_mm, (grid, boxes) = int(lid[3:]) / 10, boxes_for(shape, 2 * int(g[1:]))
    dyn, anchor = (np.concatenate(x) for x in zip(*((tpu, ibx, ibx, tpu) if mix == "mix" else (tpu,) * 4)))
    return dyn, anchor, grid, boxes, lid_mm, *g29.build_25d_package(grid, TILE_M, boxes, lid_mm, HTC_TOP)


def baselines(old):
    """Neighbour baselines and the refined-mesh contract for one v2 row."""
    _, curve, _ = load_leak_curve(geom.G92E)
    dyn, anchor, grid, boxes, lid_mm, R, tiles = package(old["name"])
    s_hi = old["s_full_hi"]
    w125 = old["kept_worst_nb_125C"] * s_hi
    row = {"name": old["name"], "s_full_hi": s_hi, "kept_iter_4x4": old["kept_4x4"],
           "wnb125_registered": {"kept": w125 / s_hi, "runaway_at_that_scale": runaway(R, dyn, anchor, curve, w125)}}
    for key, zn in (("full_map", None), ("4x4", 4)):
        row[f"sound_125C_{key}"] = neighbour_limit(R, tiles, dyn, anchor, curve, s_hi, zn, [398.15])[0] / s_hi
        s, t = neighbour_limit(R, tiles, dyn, anchor, curve, s_hi, zn, T_LIMS_K)
        row[f"sound_best_{key}"] = {"kept": s / s_hi, "t_lim_K": t}
    Rf = fvm_R(grid, boxes, lid_mm, 2, 2)
    full = g29.full_certified_bracket(Rf, dyn, anchor, curve)
    c4 = g29.contract_max_safe(Rf, tiles, dyn, anchor, curve, 4, CH, full["s_hi"])
    row["fine_2x2x2"] = {"s_hi": full["s_hi"], "s_contract": c4["s_contract"], "kept": c4["s_contract"] / full["s_hi"],
                         "audit_ok": c4["full_audit_ok"], "coarse_contract_over_fine_s_hi": old["s_contract_4x4"] / full["s_hi"]}
    return row


def mesh_case(name, s, r, m):
    """FVM and CalculiX on one shared mesh, at the powers v2 used."""
    _, curve, _ = load_leak_curve(geom.G92E)
    dyn, anchor, grid, boxes, lid_mm, R, tiles = package(name)
    T = v2.solve_py_eq(R, dyn, anchor, curve, s)
    P = dyn + et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(len(dyn)), len(dyn), s).tiles(T)
    U = v2._get_contract_U(R, tiles, dyn, anchor, curve, 4, CH, s)
    a, b = fvm_T(grid, boxes, lid_mm, r, m, P), ccx_T(grid, boxes, lid_mm, r, m, P)
    pa, pb = a.max() - g29.T_AMB_K, b.max() - g29.T_AMB_K
    return {"name": name, "refine_xy": r, "refine_z": m, "fvm_peak_rise_K": pa, "ccx_peak_rise_K": pb,
            "rel_diff": abs(pa - pb) / pa, "max_ccx_minus_U_K": (b - U).max(), "max_fvm_minus_U_K": (a - U).max()}


def main(v2_path, out_path):
    """Run both diagnoses on the v2 packages in parallel and write the record."""
    t0 = time.perf_counter()
    prior = json.loads(Path(v2_path).read_text())["b1_routed_12"]
    with ProcessPoolExecutor(3) as ex:
        mesh = [ex.submit(mesh_case, o["name"], o["s_contract_4x4"], r, m) for r, m in ((4, 2), (2, 2), (1, 1))
                for o in prior if o["name"] in ("2x2_mix_g1_lid05", "2x2_mix_g2_lid20")]
        rows = [ex.submit(baselines, o) for o in prior]
        for f in as_completed(mesh + rows):
            print(round(time.perf_counter() - t0), json.dumps(f.result(), default=float), flush=True)
    out = {"post_hoc": True, "mesh": [f.result() for f in mesh], "packages": [f.result() for f in rows],
           "wall_s": time.perf_counter() - t0, "complete": True}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
