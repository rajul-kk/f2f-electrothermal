# G3 dry smoke v1: Verilator on the routed r1 netlist

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Report only (`"bars": null` in [results/result.json](results/result.json)). Draft: [../../draft.md](../../draft.md).

## What ran

The plan was built from G1 r1's sealed archive (`afa5157f…`) and G81b's pinned harness, models and program images ([manifest.json](manifest.json)). The routed flat netlist `6_final.v` (sha `e18b145c…`) and the 125 tier-model variants (`tier_models.v`, sha `57e12c4d…`) form one Verilator build in image `sha256:76e26852…` (G81b's, Verilator 5.032). The testbench clock comes from the r1 SDC: 1,200 ps period ([sim/build_receipt.json](sim/build_receipt.json) `plan_tree_sha256`; manifest `clock_period_ps`).

## Checks (all passed; [results/result.json](results/result.json))

| Program | Result | Cycles | Markers equal plan | Windows (1,000 cycles each) | VCD start/end ticks exact |
|---|---|---:|---|---:|---|
| crc32 | `00000000` (expected) | 983,657 | start 76, stop 983,624 | 4 of 4, `truncated=0` | yes, all 4 |
| idle | `9c2704d8` (expected) | 370,965 | 21 phase markers, the first at 1,670 | 4 of 4, `truncated=0` | yes, all 4 |

The routed netlist reproduces G81b's crc32 start and stop cycles and all 21 idle phase markers exactly, so the windows placed from G81b's markers lie where the plan says. Window start ticks follow `N × 1,200 − 600` ps. For example, crc32 window 0 starts at cycle 122,519 and tick 147,022,200 (result.json `windows`).

## Cost

| Unit | Wall (s) | Peak (private cgroup) | Scratch |
|---|---:|---:|---:|
| Build | 561 | 1.46 GiB | 334 MB |
| crc32 run | 122 | 0.03 GiB | 93 MB |
| idle run | 44 | 0.03 GiB | 61 MB |

Source: `sim/build_receipt.json` and `results/*/receipt.json` (`wall_s`, `peak_container_bytes`, `scratch_bytes`). Each run is its own container with the simulator as a subprocess, so the 0.03 GiB peak covers the simulator. G81b's priors were build 1,129 s, crc32 670 s and idle 348 s ([run.log](run.log) `EXPECTED_COST`). This smoke was faster. Those G81b runs did other work as well, so the speed-up is not attributed to anything here.

## Not yet done

- OpenSTA power on these VCDs.
- Annotation coverage.
- The default-activity comparison and tier maps.

These are the next G3 stages (draft "Activity, power and maps"). The VCDs are kept locally and hashed in the receipts.
