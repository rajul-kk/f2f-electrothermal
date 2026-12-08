# C7c v3: power-temperature-IR fixed point, frontside vs backside heat path (dry, no bars)

Run 30 Nov 2026: `bash dry/c7/run_c7c.sh v3` under a medium slot, container 299 s, rc 0. Design
[c7c_draft.md](../../c7c_draft.md); every number below is from [summary.md](summary.md) (copied from
`runs/c7c_v3/summary.md`); full per-case output `runs/c7c_v3/c7c.json` stays local (sha256 in
[outputs.sha256](outputs.sha256)). Inputs: [inputs.sha256](inputs.sha256), [host_inputs.sha256](host_inputs.sha256).

## What it computes

G4c's loop on a synthetic MATRIX-A5 die (16 x 16 tiles, no P&R): dynamic power per tile (uniform, or a 10x centre
hotspot), leakage(T) from c3 (svt, lvt, ulvt), heat path from c6 (3 frontside and 5 backside stacks), IR drop from
the C7b PDNs with metal rho(T). Each case reports peak temperature, worst IR at the fixed point, and the runaway
margin: the largest leakage scale s before the loop runs away (s < 1 means it runs away as built). Two thermal
solvers (PACT, 3D-ICE), 204 rows, two ambients (300 K, 358.15 K).

## Results

| Finding | Value | Rows |
|---|---|---|
| The backside heat path cuts the runaway margin | BS/FS margin 0.47-0.88 | all backside stacks |
| ...most with a thin, low-conductivity back stack | 0.47-0.64 (`bs_kbeol0.6_*`), 0.74-0.78 (`bs_kbeol1.2`), 0.86-0.88 (`bs_kbeol3.0`) | per stack |
| Backside IR at temperature vs frontside, same PDN | 1.005-1.169x | converged pairs |
| Worst IR drop at the fixed point | 0.455-3.06 mV (VDD + VSS), at most 0.44% of 0.70 V | all converged rows |
| ulvt at 358.15 K runs away as built | margin 0.26-0.46 (frontside and backside) | `ulvt`, 358.15 K |
| lvt at 358.15 K runs away on backside 0.6 stacks only | margin 0.78-0.93 (frontside 1.52) | `bs_kbeol0.6_*` |
| PACT vs 3D-ICE | peak rise within 0.59%, worst IR 0.03%, margin 0.77% | check 4 |

## What it does not show

- **IR feedback does not move the margin here, by construction.** `s_crit_from_nominal` equals the thermal margin in
  all 204 rows: the search starts at 0.70 V (G4c's convention), so the first iterate is the thermal problem at
  nominal voltage, and runaway there ends the search. IR drop only lowers V, which lowers power, so it can only
  help, on a lower-voltage branch this search does not follow (draft; reviewer finding, 30 Nov). With IR at most
  3.06 mV, power falls by under about 1% (dynamic ~V^2, leakage ~V), so that branch would move the margin by at most
  about that much; not computed.
- Synthetic placement and power (no P&R on MATRIX-A5); the frontside PDN rows are MATRIX-A5's backside PDN under a
  frontside heat path, and ASAP7's frontside PDN is a separate cross-PDK reference table, not in the ratios.
- MATRIX-A5 is academic-use only (ambitions.md 7).

## Validity (all pass)

1-D thermal check 0.028%; PACT D4 symmetry 2e-9 K; 3D-ICE direct solves vs the assembled operator <= 0.0005 K on an
off-wedge tile and the hotspot map; direct SPICE re-solve 2.7e-11 V; one-tile hand-solved fixed point to 1e-13 K /
1e-16 V; no planned solver failed.

## History

v1 failed at import in the container (`HERE.parents[1]` under `/stage`; log `dry/c7/c7c-v1.log`). v2 stopped by hand
after one stack took ~48 min (unpinned BLAS threads on a shared machine plus repeated bisections); fixed in v3
(single-thread BLAS, the thermal bracket reused), along with six review findings (record of them in `context.md`).
