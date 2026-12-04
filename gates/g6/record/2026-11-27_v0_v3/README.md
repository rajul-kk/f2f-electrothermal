# G6 V0: OpenFOAM solid conduction against the exact slab solution (dry, no bars)

Run 27 Nov 2026 00:19, `bash gates/g6/dry/run_v0.sh v3` (heavy slot), pinned image
`opencfd/openfoam-default@sha256:adbf625a…946b` (v2412), `chtMultiRegionSimpleFoam` with one solid region.
Case: [`gates/g6/cases/v0_slab`](../../cases/v0_slab) (silicon slab, L = 1 mm, k = 150 W/m/K, flux q = 1e5 W/m^2 on
the hot face, h = 1e3 W/m^2/K to 300 K on the cold face). Exact: T_hot = 300 + q (L/k + 1/h) = 400.666667 K,
T_cold = 400 K. Numbers: [v0.json](v0.json); file hashes: [inputs.sha256](inputs.sha256).

| Mesh | Cells | T_hot (K) | error (K) | T_cold (K) | wall (s) |
|---|---:|---:|---:|---:|---:|
| coarse | 50 | 400.66666667 | 3.3e-9 | 400.0 | 2 |
| fine | 200 | 400.66666666 | 6.7e-9 | 399.99999999 | 2 |

Both meet the case's check (error <= 1e-3 K on both meshes, and the fine error no larger than the coarse one or both <= 1e-4 K;
`cases/v0_slab/README.md`; here the 1e-4 K clause applies):
the solid side, its flux and convective boundary conditions and the units are right. Linear conduction is exact on
any mesh, so this checks set-up, not discretisation error; V1 (fluid side) is the first test with mesh error.

Earlier attempts: v1 stopped at once (the image's entrypoint starts in `/root` and ignores `docker -w`; the run
script now `cd`s into the case); v2 stopped because the solver reads `constant/g` and the solid region's `p` even
with no fluid (both added, as in the shipped `jouleHeatingSolid` tutorial; gravity is zero). Each run logs two
"Requested field T not found" warnings from the trailing `postProcess` step, which does not load T; the means
checked come from the solver's own function objects at its last iteration (time 50), so the step is redundant.
The run script was later changed only to remove a timed-out container by name (`docker rm -f`); `inputs.sha256` holds the version that ran.
