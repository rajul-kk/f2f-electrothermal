# G6 V1: OpenFOAM laminar flat plate against the textbook Nusselt correlation (dry, no bars)

Run 27 Nov 2026 00:50, `bash gates/g6/dry/run_v1.sh v3` (heavy slot), pinned image
`opencfd/openfoam-default@sha256:adbf625a…946b` (v2412), `chtMultiRegionSimpleFoam` with one fluid region `air`.
Case: [`gates/g6/cases/v1_plate`](../../cases/v1_plate): 2D air flow at 1.5 m/s over an isothermal plate
(L = 0.10 m, 310 K) from 300 K, constant properties (rho 1.20 kg/m^3, mu 1.80e-5 Pa s, Cp 1005 J/kg/K, Pr 0.70),
a 0.02 m symmetry lead-in and a symmetry top at 0.10 m. Re_L = 10,000. Correlation (Incropera et al., ch. 7,
Eq. 7.30): Nu_L = 0.664 Re_L^(1/2) Pr^(1/3) = 58.957. Numbers: [v1.json](v1.json); hashes:
[inputs.sha256](inputs.sha256).

| Mesh | Cells | Nu_L | vs correlation | Plate heat flow (W) | Min T in the field (K) | wall (s) |
|---|---:|---:|---:|---:|---:|---:|
| coarse | 5,000 | 59.509 | +0.94% | 0.15378940 | 299.351 | 41 |
| fine | 20,000 | 59.597 | +1.09% | 0.15401586 | 299.518 | 84 |

Coarse to fine the mean Nusselt number moves by 0.15%. The fixed plate and inlet temperatures read back as 310 K
and 300 K. Both runs take all 2500 steps: the heat flow is unchanged to 8 digits on the coarse mesh from step 1000
on and to 2e-9 W on the fine mesh between steps 2000 and 2500 (`wallHeatFlux.dat`). The solver's residual control
does not stop the run early here (not looked into).

Within the case's proposed tolerances (5% on the fine mesh, 2% coarse to fine; `v1_check.py`, a proposal, not a
bar). A result about 1% above the boundary-layer correlation is the expected direction, for two reasons the case
README gives (neither separately checked here): the correlation neglects streamwise diffusion near the leading edge,
an O(Re_L^-1/2) or about 1% effect, and the symmetry top at 0.10 m speeds up the outer flow by the boundary layer's
displacement, worth about +0.6% in Nu. The minimum temperature falls 0.65 K (coarse) and 0.48 K (fine)
below the 300 K free stream: an undershoot of the second-order convection scheme near the leading edge, shrinking
with the mesh; it does not show in the wall heat flow beyond the 0.15% mesh change.

Earlier attempts: v1 stopped at once (a `$"(U|h)"` reference in `system/air/fvSolution` is not valid dictionary
syntax; the final-solver block is now spelled out). v2 ran the coarse mesh in 483 s and stopped the fine mesh at its
900 s limit, step 1503: the pressure solver's tolerance (1e-8) was mostly not reached, so 960 of the 1503 steps
ran the full 1000 GAMG cycles; at 1e-7 a step takes one cycle. v2's coarse result and its fine heat flow at step 1503 agree with v3 to
7e-10 W and 6e-9 W.
The case's `fvSolution` comment, `README.md` and the runner's usage comment were edited after the run (wording only); `inputs.sha256` holds the versions that ran.
