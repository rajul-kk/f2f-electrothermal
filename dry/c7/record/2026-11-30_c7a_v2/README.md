# C7a: c6's backside heat-path result in three solvers (dry, no bars)

Run 30 Nov 2026, `bash dry/c7/run_c7a.sh v2` (medium slot, 607 s, c6's image `opentsense:g93a` and c6 v3's archived
OpenTSense package). All numbers: [compare.json](compare.json) (from [c7a.json](c7a.json)); input hashes:
[inputs.sha256](inputs.sha256). Script: `dry/c7/c7a.py`.

## What was run

c6 (`dry/c6/record/2026-11-20_c6_v3/README.md`) built its frontside / backside comparison in PACT alone. Here each of
c6's 15 stacks (3 frontside, 12 backside: k_beol 0.6 / 1.2 / 3.0 W/(m K), carrier 50 / 200 um, backside k 71 / 10)
gets one direct steady solve per workload (uniform, centre hotspot; no leakage) in PACT, 3D-ICE and HotSpot: 90
solves, 0 errors.

## Result

| Workload | Backside / frontside peak rise, PACT | 3D-ICE | HotSpot | c6 (PACT, via R) |
|---|---|---|---|---|
| uniform | 1.085-1.366 x | 1.086-1.366 x | 1.086-1.367 x | 1.085-1.366 x |
| hotspot | 1.504-2.894 x | 1.505-2.891 x | 1.506-2.893 x | 1.504-2.895 x |

| Check | Value |
|---|---|
| Largest gap between two solvers on one stack's peak rise, uniform | 0.10% (PACT vs HotSpot) |
| Same, hotspot | 0.74% (PACT vs 3D-ICE) |
| PACT's direct peak against c6's R-based peak, largest difference | 0.0043 K (same solver: a check of this script) |

c6's headline, a backside stack's peak rise 1.09-1.37 x the frontside one (uniform) and 1.50-2.90 x (hotspot), holds
in all three solvers: every range end is within 0.004 of c6's.

## What it does not show

- **The margin.** c6's runaway margin needs R per solver (1024 solves per stack); only the no-leakage peaks are
  compared here.
- **Independence.** The three solvers read the same stack description through OpenTSense's converters, so a wrong
  layer or property would be shared. That is C7b's question (PDNSim's backside view), not this one.
- **Material names.** 3D-ICE's grammar rejects a '.' in a material name (c6's `beol_0.6`), which stopped every 3D-ICE
  solve in run v1; `c7a.solver_safe` renames them (`beol_0p6`) without changing any value. v1 was stopped and not
  recorded.
