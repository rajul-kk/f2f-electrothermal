# Macro-scale 3D SoC pathfinding with supply coupling (`o3dt/pathfind.py`)

**Question.** Can one spec-driven call certify the runaway margin `s*` (largest leakage scale with an operating point)
of a 2 to 5 tier stack, say which tier order is better, and include the supply drop, in seconds?

Run: `python -B gates/a22_pathfind/pathfind_gate.py gates/a22_pathfind/record/2026-12-21_gate_v2/result.json`

## Model

- Thermal: `f2fet.geom`'s finite-volume layers for any tier count, solved through one sparse factorisation (no dense
  `R`). Equal to `geom.build_masked_stack_R` on every shape at two tiers (test).
- Margin: `f2fet.pdn`'s coupled map and runaway chain (Tarski). The safe side is the same invariant-box certificate as
  `pdn.safe`, with a matrix-free solve in place of its dense Jacobian; both agree on a small stack (test).
- Supply: VDD plus VSS sheet per tier, tier-to-tier vias, 16 feeds under the bottom tier, `pdn.transfer` for the drops.
  Each feed is a pad half a feed pitch wide (0.5 mm), its 0.01 ohm bump spread over the pad's tiles, so the sheet's
  spreading resistance is the same on every grid.
  The scored margin takes leakage at full supply (conservative). A second figure lets droop lower leakage by 0.4
  decade/V (`gates/cert/README.md`); its runaway side is loose, so only its safe end is a claim.
- Workload: synthetic. One logic tier with 4 cores and 80% of the dynamic power, the rest SRAM tiers with 4 hard macros
  each; 8 W on 4 x 4 mm, 0.2% of it leakage at 25 C, 358.15 K ambient.
- Routed workload (`power_map`): a hash-checked 2-tier map from a routed design, 16 x 16 tiles per tier, sets where the
  power and leakage go; `power_W` and `leak_fraction` still set the totals. Its higher-power tier counts as the logic
  tier. Only 2-tier `rect` stacks, and `grid_n` must be a multiple of the map's 16.

## Registered bars

Set before the gate run. Development runs had already shown most of these cases, including wall times of 1.8 s at 32x32x2
and 9.0 s at 64x64x2, so the bars are checks on the tool and not blind predictions.

- **B1 (scale and certification).** 4-core + 4-macro stack at 16x16x2, 32x32x2 and 64x64x2: every bracket of both tier
  orders certified (safe end and runaway end proven, width <= 1e-3), and each whole call at 32x32x2 and above < 10 s.
- **B2 (supply coupling).** 16x16x2 with no supply network, then 0.05 (nominal), 0.1 and 0.2 (degraded) ohm/sq: every
  bracket certified, and for both tier orders `s*` falls at each step with non-overlapping brackets.
- **B3 (shapes and tiers).** 2, 3, 4 and 5 tiers x `rect`, and `l_shaped` and `stepped_vcache` with air and silicon
  spacer: every bracket certified, the better tier order decided by non-overlapping brackets in every case, and `s*`
  with silicon above `s*` with air for both orders.

- **B4 (routed designs).** Ibex (`gates/m3d/runs/dry_v2/power/default`) and TPU (`gates/rq1/runs/tpu_prog_v2/power/W1`)
  maps at 16x16x2, 32x32x2 and 64x64x2: every bracket certified, the better tier order decided and the same on every
  grid, and the better order's `s*` within 5% between 32 and 64 tiles per side.

B2 also checks since v2 that the supply's `s*` change at 0.05 ohm/sq differs by at most 1 percentage point between
16x16x2 and 32x32x2. That check and B4 were added after the v1 diagnosis and development runs (below), so they test
the fix, not a blind prediction.

Any uncertified bracket is a FAIL. Tier-order flips are reported, not scored.

## Result v2: PASS on all four bars (21 Dec 2026)

Source: `record/2026-12-21_gate_v2/result.json`. One run on a shared laptop, 109 s, peak 0.94 GB.

| Bar | Result | Observed |
|---|---|---|
| **B1** | **PASS** | All brackets certified. Whole call 0.44 s at 16x16x2, 1.11 s at 32x32x2, **5.84 s at 64x64x2** |
| **B2** | **PASS** | All brackets certified, `s*` falls at every step for both orders; supply change -10.99% at 16x16x2 and -10.53% at 32x32x2 (0.46 points apart) |
| **B3** | **PASS** | 20 of 20 cases certified and decided, silicon above air in all 16 comparisons (unchanged from v1) |
| **B4** | **PASS** | 12 of 12 brackets certified; each design keeps one order on every grid; 32 to 64 change +2.39% (Ibex), 0.00% (TPU) |

`s*` without supply is 1.939, 1.959 and 1.964 at 16, 32 and 64 tiles per side (logic on memory), as in v1.

**What changed from v1.**
- *Supply drift.* v1 fed each of the 16 feeds into one tile. A point contact's spreading resistance in a sheet grows
  with the log of the grid size, and `astype(int)` put the feed half a tile off its true place by an amount that also
  changed with the grid. So the change at 0.05 ohm/sq was -17.4% at 16x16x2 and -22.4% at 32x32x2. With fixed-size pads
  it is -10.99% and -10.53%, and the worst drop at the margin 60.0 and 57.6 mV. Pads also lower the supply's whole
  effect, so the v2 supply figures are not comparable to v1's.
- *64x64x2 wall time.* v1's 10.01 s was mostly the shared machine: the same code took 5.8 to 6.5 s with the machine
  idle. Most of the time is about 2,900 sparse solves in the fixed-point chains near `s*`, and the solver's ordering is
  already the fastest of SuperLU's (1.5 ms per solve). The chains now stop at 1e-6 (K and mV) instead of 1e-8: the box
  test proves each safe end directly, so the brackets on three development configs came out bit-identical.

**Supply coupling, 16x16x2, logic on memory**

| Sheet (ohm/sq) | `s*` | Change | Worst drop at the margin | Safe end with droop-lowered leakage | First limit |
|---:|---:|---:|---:|---:|---|
| none | 1.939 | | | | temperature |
| 0.05 | 1.726 | -10.99% | 60.0 mV | 1.803 (-7.0%) | temperature |
| 0.1 | 1.689 | -12.92% | 79.5 mV | 1.779 (-8.2%) | supply voltage |
| 0.2 | 1.612 | -16.86% | 119.5 mV | 1.724 (-11.1%) | supply voltage |

**Routed designs (B4), better order, same 8 W budget as the macro layout**

| Design | Grid | Better order | Certified `s*` bracket | Gain over the other order |
|---|---|---|---|---:|
| Ibex | 16x16x2 | memory on logic | 0.17121 to 0.17135 | 5.01% |
| Ibex | 32x32x2 | memory on logic | 0.19347 to 0.19364 | 1.96% |
| Ibex | 64x64x2 | memory on logic | 0.19810 to 0.19826 | 1.36% |
| TPU W1 | 16x16x2 | logic on memory | 1.87900 to 1.88058 | 0.42% |
| TPU W1 | 32x32x2 | logic on memory | 1.88058 to 1.88217 | 0.42% |
| TPU W1 | 64x64x2 | logic on memory | 1.88058 to 1.88217 | 0.34% |

- Ibex's default map is one hot spot: 4 of its 256 upper-tier tiles carry 41% of the power (peak 50x the mean). At
  8 W that runs away at nominal leakage (`s*` about 0.2, against 1.94 for the 4-core layout), and the better order puts
  that tier against the 50 um base silicon, which spreads the spot better than the 20 um upper tier. The spot is what
  the grid has to resolve: `s*` rises 13% from 16 to 32 tiles per side and 2.4% from 32 to 64.
- TPU W1 is nearly flat (peak 1.8x the mean); its `s*` is 3% below the 4-core layout's and moves by 0.1% across grids.
- With supply at 16x16x2 (report only), TPU W1 loses 12.8% of `s*` with a 73.7 mV drop at the margin. Ibex's map has
  no operating point with supply at 8 W.

**Tier order (B3).** Logic on memory (logic next to the sink) wins for `rect` by 0.8% at 2 tiers and 4.1% at 5, and for
both cut shapes with an air spacer. Memory on logic wins for both cut shapes with silicon, by 13% to 22%, because the
logic tier then keeps the full footprint.

v1 (`record/2026-12-21_gate_v1/result.json`): FAIL on B1's 64x64x2 wall time (10.01 s), B2 and B3 PASS.

## Limits

- The 4-core layout's tiles stand for a large SoC's floorplan; no netlist or cell count is simulated. Its power split,
  leakage split, feed count and size, via and bump resistances are assumed values, not extracted ones.
- The routed maps keep their designs' power pattern but not their size: a 52 or 65 um die's map is stretched to 4 mm
  and scaled to 8 W, so the routed check tests patterns, not those chips.
- The supply network is a dense transfer matrix, so it stops at 4096 active tiles (32x32x2); its mesh check covers 16
  and 32 tiles per side only. The 32x32x2 supply call took 45 s; B1's times are without the supply network.
- Wall times are from one run on a shared laptop; the routed TPU call at 64x64x2 took 10.95 s (not scored).
- Supply resistance is taken at the stack's hottest tile. Silicon `k` is fixed. Leakage above 125 C is extrapolated, as
  in the other margin gates. The certificate covers this discrete model, not the physical stack.
- The per-watt sensitivity `z` is the thermal operator's at the reported safe end; it does not include the supply
  network, so read it with care when `first_limit` is `supply_voltage`.
