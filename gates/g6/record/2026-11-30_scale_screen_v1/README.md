# G6 re-scope screen v1: the coefficient's shape reaches a 5 mm die (dry, no bars)

30 Nov 2026. Code `gates/g6/dry/scale_screen.py`, launcher `gates/g6/dry/run_scale_screen.sh v1` (hashes and the v6
patched image in [inputs.sha256](inputs.sha256)), heavy slot (2 GB). Output: [screen.json](screen.json); the
launcher's log is [run.log](run.log). Design: `gates/g6/draft.md`, "Re-scope screen" (decision 13: 5 mm die, 10 W,
one Ibex map stretched).

## What was run

G2's pinned n16 stack scaled laterally to a 5 mm die under a 15 mm copper lid (thicknesses unchanged), 10 W of G3's
crc32/w000 TT map on the die, a cooler of R_c K/W spread over the lid top. Each R_c was solved with the uniform
coefficient (`plain`) and with two factor maps of mean 1 (the same total conductance): `centre` (peaked over the
die, about 11:1) and `tilt` (16:1). Peaks are taken on the die window.

## Result

Peak rise over ambient on the die (K) and each map's change relative to `plain` (`screen.json` `cases`):

| R_c (K/W) | Solver | Plain | Centre | Tilt | Centre change | Tilt change |
|---|---|---:|---:|---:|---:|---:|
| 1 | 3D-ICE | 21.981 | 19.072 | 23.935 | -13.2% | +8.9% |
| 1 | PACT | 21.960 | 19.050 | 23.920 | -13.3% | +8.9% |
| 1 | HotSpot | 21.979 | 19.071 | 23.933 | -13.2% | +8.9% |
| 3 | 3D-ICE | 42.337 | 39.337 | 44.881 | -7.1% | +6.0% |
| 3 | PACT | 42.310 | 39.310 | 44.860 | -7.1% | +6.0% |
| 3 | HotSpot | 42.324 | 39.324 | 44.865 | -7.1% | +6.0% |

Largest change 13.3% (`max_abs_rel` 0.1325) against decision 9's 5% VOID line: `predicted_void` false. The three
solvers agree to 0.03 K on every case.

## What it shows, and what it does not

- On the 5 mm die the shape of the top coefficient reaches the die through the lid: a map with the same total
  conductance moves the peak by 6 to 13%, so the re-scoped chip case is not predicted VOID by this screen.
- The relative change is larger at R_c = 1 than at 3 K/W (13% against 7% for `centre`), although the cooler's
  share of the rise is smaller there; a guess, not checked: the higher coefficient shortens the lid's spreading
  length (draft table: 6.7 mm at 1 K/W against 11.6 mm at 3 K/W), so the lid flattens the map less.
- The maps are made up (11:1 and 16:1). The screen measures how sensitive the solvers' peak is to the coefficient's
  shape; it does not say how uneven OpenFOAM's coefficient map will be. A milder real map could still fall under
  5%.
- Next (A10): the OpenFOAM mesh probe for the 5 mm case (`gates/g6/draft.md`, "Feasibility probe").
