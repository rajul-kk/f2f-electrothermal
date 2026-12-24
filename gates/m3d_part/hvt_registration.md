# hvt-gate: registered gate for post-route high-Vt cell swapping on M3D Ibex and tpu

Registered 19 Dec 2026 (bar set by delegated review under decision 42, not by the owner).

## Claim

Swapping off-critical non-clock standard cells (`slack >= 100 ps`) to ASAP7's highest-threshold (SRAM-Vt) masters in
place on a routed M3D layout raises the certified runaway margin `s*` across unseen real workload windows on two
designs (Ibex and `tpu`) without breaking setup, hold, or ERC signoff, and ranking cells by margin sensitivity times
leakage drop (`z * dL`) beats temperature-only ranking at a matched 10% swap budget.

## Inputs and held-out split (dry vs gated)

- **Dry runs** (`record/2026-12-19_hvt_dry/{ibex,tpu}.json`, script `hvt_study.py`): Ibex D1 M3D (`default`, `crc32`
  and `idle` `w000`–`w001`) and `tpu` M2n M3D (scaled `default` at G72 W1 density).
- **Gated held-out inputs** (never scored in `hvt-dry`):
  - Ibex D1 M3D (`op_m3d_f0`): `crc32__w002`, `crc32__w003`, `idle__w002`, `idle__w003` at 300 K and 358.15 K (8 cells).
  - `tpu` M2n M3D (`tpu_v1/op_m3d`, TT timing corner, `pad_um=64.8`): real program windows `W1`, `W2`, `W3` at 300 K
    and 358.15 K (6 cells).
- **Arms:** `control` (0 swaps), `all_g100` (all non-clock cells with `slack >= 100 ps`), and matched 10% budget arms
  `z_leak_p10`, `own_leak_p10`, `temp_p10` (plus 5% budget arms reported for context).

## Pass bars (precommitted before the gated run)

The gate is **PASS** iff **B1**, **B2**, and **B3** all hold and no invalidity rule triggers:

1. **B1 (Signoff):** On both designs (`ibex` and `tpu`), every scored arm (`all_g100`, `z_leak_p10`, `own_leak_p10`,
   `temp_p10`) has setup period change `<= +1.0 ps`, hold WNS `> 0 ps`, and ERC violators (`max_slew`, `max_capacitance`,
   `max_fanout`) `<= control`.
2. **B2 (Full off-critical swap gain):** `all_g100` achieves certified `s*` ratio `>= 1.40` on all 8 held-out Ibex cells
   and `>= 1.15` on all 6 held-out `tpu` cells.
3. **B3 (Matched-budget ranking dominance):** At the 10% budget, `z_leak_p10` achieves certified `s*` ratio at least
   `+0.02` (`+2.0 pp`) above `temp_p10` on all 8 held-out Ibex cells and all 6 held-out `tpu` cells.

## Invalidation rules

The run is **INVALID** if:
- `complete` is not `true` in either design record;
- `control` power maps fail to reproduce the pinned power run (`rtol=1e-9`, enforced in `hvt_study.py`);
- any arm fails the `NSRAM` swap-and-revert count check; or
- any scored bracket has `certified != true`.
