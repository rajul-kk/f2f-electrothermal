# cert: a realistic certified runaway margin (a16 strand 2)

Own sparse thermal network (`tools/f2fet/network.py`), silicon k(T) certificate (`tools/f2fet/kt.py`), mesh band.
The k(T) dry (`kt_dry.py`) and the network parity record (`parity.py`) are written up here once they finish.

## Mesh band (dry, no bar; 10 Dec 2026)

**Result: on f2fet's F2F stack, for the eight G3 v3-tt workload windows plus the default case, the largest observed
change of the certified margin s* (bracket midpoints) from the n16 to the n32 lateral grid is about 0.023% (every
bracket certified at both; the endpoints allow up to 0.0237%), and the largest observed die peak-rise changes are
about 0.18% from n16 to n32 and 0.12% from n32 to n64. The changes are too small and too irregular for the planned geometric band:
the rise ratio (n64 - n32) / (n32 - n16) fell outside [0, 1) on every unit, so no extrapolated band is claimed.**

Source: `record/2026-12-10_mesh_band_v1/mesh_band_v1.json` (`units.<unit>.16|32.s_star`, `rise_K`, `band`).

| Unit | s* n16 | s* n32 | change |
|---|---|---|---|
| default | 244.460 | 244.517 | +0.023% |
| crc32 w000-w003 | 557.8 to 558.6 | 557.9 to 558.7 | +0.017% each |
| idle w000, w002 | 536.689, 535.601 | 536.782, 535.694 | +0.017% |
| idle w001, w003 | 738.050 | 738.134 | +0.011% |

| Peak rise change (largest over dies and units) | Value | Where |
|---|---|---|
| n16 to n32 | -0.18% | default, upper die |
| n32 to n64 | -0.12% | default, upper die |

What ran (`mesh_band.py`): the F2F stack from `f2fet.stack_power._f2f_stack(n)` built as the
own network (77,440 / 306,944 / 1,222,144 nodes at n16 / n32 / n64; `grids`). s*: G4b's dense certificate on the tile
R, each column solved by CG preconditioned with Ruge-Stuben multigrid (relative tolerance 1e-10). Rises: one CG solve of the unit's dynamic plus anchor-leakage
power. G3 maps load at 32 x 32 and are split evenly above that, so n16 to n32 also sharpens the power map, while
n32 to n64 changes only the mesh.

Cost: network, multigrid setup and R build 697 s at n16 and 13,343 s at n32 (`grids.setup_s`); peak RAM was not
measured (the run held a 2 GB slot).

Caveats:
- One stack (F2F) at fixed k; the M3D stack and k(T) were not meshed.
- The planned band needed the rise differences to shrink geometrically. At changes of 1e-4 relative they change sign
  between dies and grids, so the observed n16 to n32 change of the s* midpoints (about 0.023%, mesh and power map refined together) is the
  evidence, not an extrapolation or a bound.
