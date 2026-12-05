# G6 draft: package and forced-air cooling with OpenFOAM, coefficient map back into the solvers

Draft, 26 Nov 2026. No bars. Task `g6-openfoam` (`goals.md` "Later: OpenFOAM cooling").

## Question

G2's three solvers end the stack in a fixed heat-transfer coefficient at the package top (the boundary all of G2-G5
share). How far does a conjugate heat-transfer solution of package, heat sink and forced air move the Ibex stack's
peak and tier temperatures, and does a per-tile effective coefficient map, fed back into 3D-ICE, PACT and HotSpot,
recover the conjugate result?

## Tooling (checked 26 Nov)

| Item | State |
|---|---|
| OpenFOAM on this machine | none installed (no `simpleFoam`/`foamVersion` on PATH; WSL Ubuntu present, stopped) |
| Image | `opencfd/openfoam-default` v2412, pinned by digest `sha256:adbf625a…946b` (amd64; `docker manifest inspect`, 26 Nov); pull log `dry/pull.log` |
| Solver | `chtMultiRegionFoam` (solid and fluid regions coupled at their interfaces); steady runs through its SIMPLE mode |
| Kaggle CPU | possible later for long cases; A18: the same image digest is not available there, so parity on V0/V1 first |

## Validation before any chip case (the gate's first bars come from these)

- **V0, conduction with a convective boundary (exact).** A solid slab, thickness L, conductivity k, uniform heat
  flux q on one face, coefficient h to T_amb on the other: T(0) = T_amb + q (L/k + 1/h). Solid region only. Checks
  the units, the boundary conditions and the mesh convergence of the solid side.
- **V1, laminar forced convection over a heated flat plate.** Mean Nusselt number against the textbook correlation
  Nu_L = 0.664 Re_L^(1/2) Pr^(1/3) (laminar, isothermal plate, Pr >= 0.6; Incropera et al., *Fundamentals of Heat
  and Mass Transfer*, ch. 7). Fluid region with a heated wall; checks the fluid side and the wall heat flux.
- **V2, conjugate (optional).** A heated block on a plate in channel flow, published conjugate benchmark **to be
  sourced** (a case with tabulated wall temperatures, so the coupled interface is checked, not only each side).

Dry status (27 Nov): V0 agrees with the exact slab to 1e-8 K (`record/2026-11-27_v0_v3`); V1's mean Nu is
+0.94% / +1.09% against the correlation on 5k / 20k cells, 0.15% apart (`record/2026-11-27_v1_v3`). Cost: V1's fine
mesh, 20,000 cells and 2500 steady steps, ran in 84 s wall on one core. V2 not started (no source yet).

## Chip case (after V0/V1 hold)

- Geometry: G2's n16 stack footprint and layers (die stack, BEOL, bond, package from `gates/g2/dry_stack.py`)
  as solid regions; a plate-fin heat sink and a duct of air as the fluid region; three inlet speeds.
- Power: G3's TT maps for a few sealed-out windows (train programs only; the G3 test windows stay for gated use).
- Output: the conjugate tier temperatures, and the effective coefficient h_eff(x, y) = q''(x, y) / (T_s(x, y) - T_amb)
  at the package top.
- Feedback: the three solvers with h_eff instead of the uniform coefficient. A19: which of 3D-ICE, PACT and HotSpot
  accept a non-uniform top coefficient, and how, is read from their sources before any converter change (3D-ICE's
  heat sink takes one coefficient per sink; PACT's network can take per-node conductances; HotSpot's package model
  is its own; **unverified**).

## Feasibility probe (A10)

1. Pull the pinned image and record its size and digest.
2. Run a shipped `chtMultiRegionFoam` tutorial unchanged (`heatTransfer/chtMultiRegionFoam/multiRegionHeater` or the
   closest one in v2412) under a heavy slot: wall time and peak container memory per 100 iterations at its own mesh
   size, to scale to the chip case's cell count.
3. Build V0 (a few thousand cells) and check it against the exact value: that is the noise floor for the solid side.

## Lints checked

| Lint | What this design does |
|---|---|
| A10 | Tutorial cost per cell and per iteration before sizing the chip mesh |
| A18 | Kaggle only after parity on V0/V1 with the pinned image |
| A19 | The coefficient feedback reads each solver's own boundary model first |
| A21 | V0 (exact) and V1 (correlation) say which side is right before any chip comparison |
| A22 | One grid for the chip case: the n16 tiles, so h_eff maps back onto G2's tiles without resampling |
| A25 | Every material value, correlation and benchmark cited; V2's source to be found first |

## Open

- V2's published conjugate case.
- Inlet speeds and heat-sink geometry for a laptop-class or desktop-class cooler (owner context; the Ibex die is tiny,
  so the sink, not the die, sets the mesh size).
