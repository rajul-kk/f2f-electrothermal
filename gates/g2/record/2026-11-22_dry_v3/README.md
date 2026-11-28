# G2 dry v3: mesh slice (n16, n16v2, n32)

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Report only (`"bars": null` in [comparison.json](results/comparison.json)). Cases:

- `n16`: 16 cells per die edge, the v2 grid.
- `n16v2`: n16 with every layer's sublayer count doubled.
- `n32`: 32 cells per die edge.

HotSpot n32 was refused before solving, by the node-scaled budget check: it projected to 6.68 GiB against the 6 GiB container cap ([run.log](run.log), its receipt's `cost_projection`). Each grid's own control peaked at its expected package cell, with no ties: (18, 17) at n16 and n16v2, (34, 33) at n32 (receipts, `mapping_check`).

## Replay

The n16 nominal source fields are bit-identical to dry v2's, with a maximum absolute difference of 0.0 K for each of the three solvers. I compared `results/n16/nominal/*/source_fields_K.npz` here against `../2026-11-22_dry_v2/results/nominal/*/source_fields_K.npz`. The replay floor on this image is therefore zero.

## Mesh changes (peak rise on each grid's native die crop; RMS after area-weighted coarsening)

| Solver | Die | n16→n32 peak (K) | n16→n32 RMS / mean rise | n16→n16v2 peak (K) | n16→n16v2 RMS / mean rise |
|---|---|---:|---:|---:|---:|
| 3D-ICE | upper | 0.000 | 0.00008 | −0.167 | 0.00310 |
| 3D-ICE | bottom | −0.008 | 0.00011 | −0.173 | 0.00275 |
| PACT | upper | 0.000 | 0.00010 | +0.070 | 0.00112 |
| PACT | bottom | −0.010 | 0.00015 | +0.020 | 0.00097 |
| HotSpot | upper | unmeasured (refused) | | −0.167 | 0.00310 |
| HotSpot | bottom | unmeasured (refused) | | −0.173 | 0.00275 |

Source: `comparison.json` `mesh`.

## Solver spread per case (3D-ICE–PACT peak-rise difference)

| Case | Upper (K) | Bottom (K) |
|---|---:|---:|
| n16 | 0.3950 | 0.3290 |
| n32 | 0.3950 | 0.3310 |
| n16v2 | 0.1580 | 0.1360 |

Source: `comparison.json` `pairwise`. At n16v2, 3D-ICE–HotSpot stays at or below 0.0002 K on both dies.

## Reading it

- **Lateral refinement barely moves anything:** at most 0.010 K at peak. **Vertical refinement dominates.** Doubling the sublayers moves 3D-ICE and HotSpot by −0.17 K and PACT by +0.02 to +0.07 K. That cuts the 3D-ICE–PACT gap to 0.14–0.16 K, roughly 40% of its n16 value. At n16, then, most of the inter-solver spread is vertical discretization, not a solver disagreement. A further vertical doubling, which was not run, would show whether the gap keeps closing.
- **Floors for the bar proposal:** the replay floor is 0. The lateral mesh floor is ≤ 0.010 K. The vertical floor is up to 0.17 K at n16 and is not yet converged. The draft's proposed 1 K / 4% / 2% bars sit well above all of these, so they would not be bars against noise. The owner sets them.
- **Cost:** recorded unit wall times sum to 1,389 s (receipts). The node-linear RAM projection was 1.30–1.53× optimistic at measured peaks. Examples: HotSpot n16v2 at 4.54 GiB against 3.14 projected, 3D-ICE n32 at 3.79 against 2.48, PACT n32 at 4.51 against 3.40 (receipts, `peak_container_bytes` against `cost_projection.projected_peak_gib`). HotSpot n32 would therefore likely need well over 6.68 GiB, and the refusal was right. The heavy-slot claim for this run was 3.4 GB, below the 4.54 GiB peak. The 6 GiB container cap held.
