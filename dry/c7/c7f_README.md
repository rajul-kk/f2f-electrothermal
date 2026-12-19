# C7f (dry, no bars): uneven G6 top cooling map on C7's backside/frontside stacks

Tests whether replacing C7's uniform top heat transfer coefficient (`5e4 W/m^2K`) with G6's real uneven
cooling map (`gates/g6/runs/coarse_v3/h_eff_n16.npy`, max/min 46.8) at the same area-integrated HTC changes
C7's backside/frontside (BS/FS) runaway-margin ratio. Dry experiment: no bar, no gate verdict.

## Shape transplant caveat and conductance invariant

`h_eff_n16.npy` comes from G6's coarse conjugate OpenFOAM model of a 15 x 15 mm copper lid on a 30 x 30 mm
plate-fin air sink in 2 m/s cross-flow (mean `2,181 W/m^2K`, `R_c = 2.038 K/W`). Here it is normalised to
mean 1 and multiplied onto C7's `5e4 W/m^2K` top boundary on C7's 1 x 1 mm MATRIX-A5 stack (500 um copper
spreader, 10 sublayers of 50 um, `k = 400 W/(m K)`). This is a **shape transplant** (applying the spatial
unevenness of G6's map to C7's 1 mm stack at fixed area-integrated HTC), not G6's lid/sink geometry or
absolute thermal resistance.

The mean-1 normalisation holds the **area-integrated HTC** constant (`mean(f) = 1`, `sum(h_i A_i) = h_0 A`).
Because 3D-ICE assembles each top cell's boundary conductance with `h_i` in series with the top copper
half-cell (`g_i = (dz / (2 k_top) + 1 / h_i)^-1`, concave in `h_i`), the area-averaged assembled top
conductance drops by **-0.74%** with G6's map (`49,844` -> `49,475 W/(m^2 K)` effective mean).
`summarize_c7d.py` computes and reports this assembled-conductance shift from `factor_g6.txt`.

## Orientation and symmetry fix

- **Orientation**: G6 flow runs along `+x` (increasing column index; upstream at column 0, downstream at
  column 15), and `h_eff_n16.npy` is binned in OpenTSense `(ny, nx)` order with row 0 at the lower `y` edge
  (`gates/g6/coarse/post.py`, `gates/g6/dry/patch_check.py`). `c7f.py` preserves this order when writing
  `factor_g6.txt`; each v6 solver patch reorders it for its own grid (PACT reverses rows `[::-1]`, 3D-ICE
  reads row 0 first).
- **Symmetry blocker**: `c7c.build_ice_operator` builds 3D-ICE's operator `R` from 36 solves on grid 16
  using D4 symmetry, which an uneven top HTC breaks. When any of `PACT_TOP_HTC_FACTOR`,
  `TDICE_TOP_HTC_FACTOR`, or `HOTSPOT_SINK_HTC_FACTOR` is set, `dry/c7/c7f.py` switches 3D-ICE to
  `build_ice_operator_full` (all `grid * grid = 256` unit solves, no D4 symmetry). PACT's `c6.operator`
  already solves all 256 basis patterns from PACT's captured SuperLU matrix without D4 symmetry.
- All C7/C7c/C7d/C6 files remain unchanged; `c7f.py` imports them as `c7d.py` does, and `run_c7f.sh` checks
  `gates/c7/runs/c7_gated_v1/stage` against `stage.sha256` and `h_eff_n16.npy` against its G6 record SHA-256.

## Arms

All 4 arms run in the pinned G6 v6 patched solver image (`sha256:a3df1666...`) on C7's full 8 stacks
(5 backside stacks + 3 frontside twins), C7's 16 G3 program windows (`c7_gated_v1/stage/g3`, matching C7d),
3 Vts, 2 ambients, and both solvers (PACT + 3D-ICE):

| Arm | Factor env vars | Power map | Purpose |
|---|---|---|---|
| `control` | none (dormant) | `stretch@0.5` | Must reproduce C7's gated BS/FS ratios and C7c uniform check |
| `unit` | `factor_unit.txt` (all 1s) | `stretch@0.5` | Proves patch + full 256-solve 3D-ICE path matches `control` |
| `g6_0.5` | `factor_g6.txt` (G6 mean-1) | `stretch@0.5` | G6 uneven cooling at C7's 0.5 W/mm^2 density |
| `g6_own` | `factor_g6.txt` (G6 mean-1) | `stretch@own` | G6 uneven cooling at Ibex's own density (1.94-2.26 W/mm^2) |

`g6_0.5` and `g6_own` run in one container invocation so the 256-solve 3D-ICE and PACT operators are built
once and reused across both densities. `summarize_c7d.py` compares `g6_0.5` against `control` (`0.5 W/mm^2`)
and `g6_own` against C7d's uniform own-density run (`dry/c7/runs/c7d_v1/stretch_own`, checked for matching
stacks, windows, Vts, ambients, solvers, and staged inputs), gates all published cooling deltas on both
`control == gated C7` and `unit == control` parity, verifies uneven-arm reproduction row coverage/uniqueness/finiteness
(exempting only the uniform-reference deviation), and enforces the PACT direct-solve check within half of
PACT's 0.01 K output step (`0.005 K`).

## How to run

Unit tests (host):

```bash
PYTHONPATH=gates/c7:dry/c6:dry/c7 python -B -m pytest dry/c7/test_c7f.py dry/c7/test_c7d.py
```

Smoke test (1 stack pair, 1 window, 1 Vt, 1 ambient, both solvers, all 4 arms; run under a medium slot):

```bash
bash dry/c7/run_c7f.sh smoke_v1 \
  --stacks fs_kbeol1.2,bs_kbeol1.2_tc50_kbs71 \
  --windows md5sum/w000 --vts ulvt --ambients 300.0
```

Full run (all 8 C7 stacks, 16 program windows, 3 Vts, 2 ambients, both solvers, all 4 arms; run under a medium slot):

```bash
C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7f-v1 medium 2 60 600 dry/c7/c7f-v1.log \
  bash dry/c7/run_c7f.sh v1
```

Re-summarize an existing run:

```bash
python -B dry/c7/summarize_c7d.py dry/c7/runs/c7f_<tag> \
  --own-baseline dry/c7/runs/c7d_v1/stretch_own \
  --gated-c7 gates/c7/runs/c7_gated_v1/c7.json \
  > dry/c7/runs/c7f_<tag>/summary.md
```
