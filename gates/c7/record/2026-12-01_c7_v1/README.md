# C7 v1: the backside heat path lowers the runaway margin on Ibex program power patterns — PASS

Run `gated_v1`, 1 Dec 2026, local under a medium slot (container 552 s, 122 MiB peak), evaluated by the pinned
`gates/c7/evaluate.py` (sha256 `cc8e9293...`, [registration](../../registration.md)). Every number below is from
[result.json](result.json) (`kind: gate`, `verdict: PASS`, `problems: []`) or, where marked, from the run's `c7.json`
(sha256 in [outputs.sha256](outputs.sha256); stays local).

## Verdict

| Backside stack (vs `c6.fs_of`) | Max BS/FS ratio | Bar | Worst cell |
|---|---|---|---|
| `bs_kbeol0.6_tc50_kbs71` | 0.632 | <= 0.90 | md5sum/w000, ulvt, 300 K, PACT |
| `bs_kbeol0.6_tc50_kbs10` | 0.630 | <= 0.90 | md5sum/w000, ulvt, 300 K, PACT |
| `bs_kbeol1.2_tc50_kbs71` | 0.774 | <= 0.90 | md5sum/w000, ulvt, 300 K, PACT |
| `bs_kbeol1.2_tc50_kbs10` | 0.774 | <= 0.90 | md5sum/w000, ulvt, 300 K, PACT |
| `bs_kbeol3.0_tc50_kbs71` | **0.880** | <= 0.90 | md5sum/w000, ulvt, 300 K, PACT |

1020 cells (5 BS stacks x 17 windows x 3 Vts x 2 ambients x 2 solvers); 6 took their other-solver twin's value after
a non-converged search, 0 excluded. The prediction (PASS, `bs_kbeol3.0` at about 0.87-0.89) held; the test windows
gave the same maxima as the 56 dry windows (registration table) to 0.001.

## Reported, not barred

| Measure | Value |
|---|---|
| Reproduction of C7c v3 (`fs_kbeol1.2`, uniform, all solver x Vt x ambient) | max relative difference 0.0 |
| PACT vs 3D-ICE gap on s_crit_thermal | 0.05% on the 16 program windows; 4.6% on `default` (from `c7.json`) |
| Worst IR at the fixed point (one PDN, arm 1.0) | 0.455-0.995 mV; BS/FS 1.005-1.163 |
| Lowest ratios | 0.012-0.07, all on `default` (below) |

## What it means

The backside heat path costs runaway margin under real program power patterns as it did under C7c's synthetic ones:
the margin falls to 0.63 of frontside with a thin, low-conductivity back stack and 0.88 with the best one, and the
worst case is set by the stack, not the program (all program windows within 0.016 of each other in the dry run).

## What it does not show

- **Pattern, not power.** G3's maps come from a ~50 um ASAP7 Ibex at about 6 mW; here each is stretched onto C7c's
  1 mm MATRIX-A5 die and rescaled to 0.5 W/mm^2. The gate tests where power sits, not Ibex's own heat.
- **`default` is a hotspot, not a program.** G3's vectorless default map puts 13.8% of the power in one of 256 tiles
  (peak/mean 35, against about 3 for the programs; computed from the record's maps). Rescaled, that tile reaches
  about 17 W/mm^2, which collapses the backside margin (ratios 0.012-0.07) and is where the solvers part by 4.6%. It
  is in the registered grid and lowers ratios, so it cannot have produced the PASS.
- IR drop does not move this margin (C7c README); MATRIX-A5 is academic-use only.

## Validity (all pass)

Gated manifest sha256 `bb25013a...` (the registered one), full grid with `default`, provenance digests for all 17
windows, runner exit 0 and host inputs unchanged, C7c's checks and the reproduction above.
