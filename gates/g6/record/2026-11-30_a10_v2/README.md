# G6 A10: OpenFOAM cost per cell in 3D, to size the 5 mm chip case (dry, no bars)

Run 30 Nov 2026, `bash gates/g6/dry/run_a10.sh v2` (heavy slot), pinned image
`opencfd/openfoam-default@sha256:adbf625a…946b` (v2412), `chtMultiRegionSimpleFoam`, serial (one process). Case: V1's
laminar flat plate (`gates/g6/cases/v1_plate`, `../2026-11-27_v1_v3/README.md`) with its one-cell span split into
20 or 80 cells and the front and back made one `symmetry` patch, 200 steps each. Logs: [run.log](run.log),
`solver_nz*.log`, `checkMesh_nz*.log`; input hashes: [inputs.sha256](inputs.sha256). This measures cost only: with
a symmetric span the flow is still V1's 2D plate.

| Mesh | Cells | Solver time, 200 steps (s) | us per cell-step | Mean p_rgh GAMG iterations per step | Peak container memory (MiB) | Max cell aspect ratio |
|---|---:|---:|---:|---:|---:|---:|
| nz20 | 100,000 | 73.8 | 3.7 | 10.6 | 200 | 27.7 |
| nz80 | 400,000 | 1278.6 | 16.0 | 105.6 | 599 | 72.4 |

## What it says

- **Cost does not scale with cells alone.** Four times the cells cost 17 times the time, because the pressure solve
  took ten times the GAMG iterations (the residual it starts from is also 16 times larger at step 200). The finer
  span makes thin, flat cells (aspect ratio 72 against 28); which of mesh size and cell shape drives the iterations
  is not separated here.
- **Memory** grows about 1.4 kB per added cell (599 - 200 MiB over 300,000 cells), on a base of under 100 MiB.

## Sizing the 5 mm case (estimate, mine)

A lid, a 30 x 30 mm plate-fin sink and its duct at 1-3 million cells would need about 1.5-4.5 GB, inside Kaggle's
CPU sessions and this machine's 6 GB container cap. Time at 3.7-16 us per cell-step and V1's 1000-2500 steps is 1 to
33 hours serial; the high end is past one Kaggle session (M2's runner budgets 11 h), so the range depends on keeping the pressure solve near 10 iterations per step (cell shape, solver
settings, or a coarser start). V1's own runs show this before: at a 1e-8 pressure tolerance most steps ran 1000
GAMG cycles (`../2026-11-27_v1_v3/README.md`, "Earlier attempts").

## Not measured

Parallel runs (decomposePar on 4 cores), solid regions (conduction is a cheaper solve per cell), a real fin geometry
and its mesh, and convergence of the chip case.

Earlier attempt: v1 stopped in `blockMesh`: one `symmetryPlane` patch cannot hold the front and back faces, whose
normals point opposite ways; v2 uses `symmetry`.
