# C7e v1: the power pattern matters once the die is dense; at 0.5 W/mm^2 it barely does (dry)

Run `c7d_c7e_v1`, 2 Dec 2026, local under a medium slot, `bash dry/c7/run_c7e.sh v1` (docker rc 0 after 583 s).
Every number below is from [summary.md](summary.md), made by `python -B dry/c7/summarize_c7d.py
dry/c7/runs/c7d_c7e_v1` from each config's `result.json` (sha256 of every `c7.json` and `result.json` in
[outputs.sha256](outputs.sha256); code hashes in [inputs.sha256](inputs.sha256); the files stay local). Dry: no bar,
no verdict.

## Why

C7d ([record](../2026-12-02_c7d_v1/README.md)) found that power density, not pattern, sets the backside (BS) /
frontside (FS) runaway-margin ratio for Ibex's maps: stretching vs tiling moved the worst ratio by at most 0.069.
Ibex's stretched map is mild (peak/mean about 3.4, tiled about 1.10). C7e asks where that stops being true: how hot
and how small a hotspot must be before the pattern moves the ratio.

## What ran

C7d's chain unchanged except the power map (`dry/c7/c7d.py`, the `uniform` and `cluster-c<C>-f<F>` patterns): a
centred square hot cluster with area F% of the die and power density C times the rest, scaled so the die mean is the
stated density. Grid: density 0.5, 2, 5 W/mm^2 x (uniform + contrast 2, 5, 10, 20 x area 5, 15, 50%) = 39 configs, on
the best (`bs_kbeol3.0_tc50_kbs71`) and worst (`bs_kbeol0.6_tc50_kbs71`) backside stacks with their frontside
twins; one program window (a synthetic map is the same for every window), 3 Vts x 2 ambients x 2 solvers = 12 cells
per stack and config. Effect = the config's worst (max) BS/FS ratio minus the uniform map's at the same stack and
density. A stack's row counts only if its own excluded cells are within C7's 5% rule (with 12 cells: none) and the
run had no other problem; the evaluator's run-level INVALID, which covers both stacks, is not used per row.

## Results: pattern effect on the worst BS/FS ratio (negative = backside worse than uniform)

| Density | Best stack (kbeol3.0) | Worst stack (kbeol0.6) |
|---|---|---|
| 0.5 W/mm^2 | uniform 0.881; every cluster within 0.010 (largest at contrast 20, 5%) | uniform 0.637; under 0.05 up to contrast 10 (-0.045 to -0.047 at 5-15%); -0.162 at contrast 20, 5% |
| 2 W/mm^2 (about Ibex's own) | uniform 0.755; under 0.05 at contrast 2-5; -0.117 at contrast 10 (5%, 15%); -0.356 at contrast 20, 5% | uniform 0.354; -0.179 to -0.188 at contrast 5 (5%, 15%); -0.28 to -0.32 at contrast 10-20 |
| 5 W/mm^2 | uniform 0.559; -0.007 to -0.024 at contrast 2; -0.074 / -0.104 at contrast 5 / 10 with 50% area; smaller, hotter clusters run away (excluded) | no valid comparison: in every config, uniform included, some backside cells run away below the margin bracket and are excluded |

Large clusters (50% of the die) move the ratio much less than small ones at the same contrast (e.g. 2 W/mm^2,
contrast 10: -0.087 at 50% vs -0.28 to -0.32 at 5-15% on kbeol0.6). Every valid effect is negative or zero.

Coverage: 21 of 78 stack/config pairs have no valid comparison (summary.md "Coverage"), almost all at 5 W/mm^2 or
contrast 20, where backside cells run away below the margin bracket (`bracket_miss`). One odd exclusion: kbeol0.6 at
0.5 W/mm^2, contrast 2, 5% lost its two svt / 300 K backside cells as `nonconverged` (both solvers), a benign case,
so that row is blank; unexplained.

## What it means

- **"Density, not pattern" holds for mild maps.** Up to contrast 5 at 0.5 W/mm^2, and contrast 2 at 2 W/mm^2, the
  pattern moves the ratio by under 0.05 on either stack. Ibex's own maps (peak/mean about 3.4) sit in that range,
  which is why C7d saw only 0.014-0.069.
- **Pattern matters for concentrated hotspots on a dense die.** At about Ibex's density a cluster 5x hotter than the
  rest already costs the worst stack about 0.18, and a 10x one costs the best stack 0.12. Hot, small blocks (a busy
  core or accelerator in an idle die) make the backside penalty much worse than the mean density suggests.
- **At 5 W/mm^2 the worst stack cannot be compared:** even with uniform power its leakier backside cells (lvt, ulvt at 358 K) run away below the margin bracket.

## What it does not show

- Synthetic, centred square clusters on MATRIX-A5's 1 mm die, not real designs; one cluster per die.
- One program window's leakage and Vt setup; dry and diagnostic, no bar set before the run.
