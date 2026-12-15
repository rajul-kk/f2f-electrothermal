# a12-heat-tiled: heat on a tiled tpu array (draft, dry, no bar; 5 Dec 2026)

Task `a12-heat-tiled` (ambitions a12, a11).

**Status (5 Dec): run; answer no (`README.md`, second part).** Changes from this draft: a tile is tpu's 3D die
(64.789 µm), not its 97 µm 2D one. f2fet's grid takes 16, 32 or 64 cells, so the arrays are 16 x 16 and 32 x 32,
and 32 x 32 is not yet run (RAM). G72's inputs were already on disk.

## Question

On a tiled tpu array (native tile about 97 µm; 13 x 13 and 32 x 32 tiles) on f2fet's F2F n16 stack with G2's sink,
and the M3D variant, does heat change which tier assignment is best? The three layouts are the base split, M2g's
swap, and the a12 split. Heat matters if either of these holds:

1. the ranking of the three by derated timing loss flips against the ranking at 25 C;
2. heat shifts one layout's loss against another's by more than 1.7%, M2n's noise floor.

Otherwise a11 stays timing-only.

## What is already known (bound from the uniform probe)

`README.md` here: at 5.5 W/mm² the two tiers' delay factors differ by at most 0.93%, with all power on one tier.
Two layouts differ only in how the power splits between tiers. So under uniform per-tier power, the heat-induced
loss difference between any two layouts is at most 0.93%. That is below 1.7%. Condition 2 can therefore only be met
through hotspots: a tile whose power density is well above the die mean, under critical paths.

**Prediction:** neither condition holds at the die mean. The open case is a tile denser than about 10 W/mm²
(1.7 / 0.93 x 5.5) under a path within 1.7% of the critical one. tpu W1's mean is already 8.9 W/mm², so its hot
tiles will pass 10. The outcome is genuinely open.

## Inputs

| Input | From | State |
|---|---|---|
| Tile power from simulated activity | OpenTSense G72 `gates/g72/runs/main/maps.npz` (32 x 32 W per tile) and `power/tpu_W{1,2,3}.txt` (read only) | present. W1 is 8.868 W/mm² (G72 README), above the probe's 5.5. Scaling the probe linearly gives about 1.5% (0.93 x 8.868 / 5.5), close to the 1.7% floor. G72's tpu netlist is a separate synthesis: of our 40,259 partition names, 34,740 also appear there, but the `_NNNNN_` auto-names are not the same cells. Per-tier shares therefore need our own netlist's power |
| Vectorless tile power (control) | M2n's tpu run, OpenSTA `report_power` per instance | can be made now |
| Per-cell tier labels of the three layouts | M2n dry partition.txt, its inversion, `../diffpart/runs/partition_a12.txt` | present |
| Thermal operators | f2fet, as `run_probe.sh`, at 13 x 13 x 97 µm and 32 x 32 x 97 µm | build with the probe's code |
| Timing at temperature | per-tier delay factor from `o3dt/derate.py` applied to the static what-if (`../diffpart/lp_bound.py`'s path model) | present |

## Method

For each layout and power source: tile power per tier, then the stack's operator, then each tier's tile
temperatures. Each cell's delay factor comes from its own tile and tier, applied in the static path model. The
output is the derated period per layout, compared at 25 C. Cost: two operators per stack (the probe's were
minutes each); the path model runs in seconds.

## Lints checked

- A3 (one grid): one tile grid per stack; power is binned onto it once.
- A4 (like with like): the three layouts share one placement in the static model.
- A23 and A32 (pin the inputs actually read): OpenTSense is read only, at a pinned commit, and the operators are
  verified against their stack sha, as `probe.py` does.
- A25 (cite outputs): the thresholds cite the probe and M2n records.
- A31 (noise floor): the 1.7% floor is M2n's whole-period floor, and the statistic here is also a whole period.
