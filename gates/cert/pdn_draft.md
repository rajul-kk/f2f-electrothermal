# cert-pdn draft: supply network coupled into the certified margin (a16, decision 32)

Question: how far does the supply network move the certified runaway margin s* on F2F Ibex, through constant-power
current (I = P / V), Cu TCR Joule heat in the grid, and V-dependent leakage? Two grids (decision 32): G4c's as-built
per-tier PDN, and the same grid weakened to a 10% IR budget at s* (stress case).

Scale (G4b `record/**/check_summary.json`): at s* the chip draws 26.5 mW (default) and 14.9 mW (crc32 w000), about
1.25x nominal, because s* scales leakage only. Expected effect on the as-built grid: about 1-2% of s*.

## Model

Tiles: G4b's n16 two-tier lattice (512 tiles, bottom then upper). Per tile t, supply current i_t and cell-supply
deficit d_t (VDD drop plus VSS rise, current-weighted mean over the tile's pins):

- i = P_dyn / (V_nom - d) + s * I_leak(T) * g(V_nom - d), with I_leak = P_leak / V_nom from G4b's leakage tables
  (G92E curve, unit anchor) and g(V_nom) = 1;
- d = w_tier(T) * A i, where A (512 x 512, block-diagonal per tier, >= 0) is the tile transfer resistance of the
  tier's VDD plus VSS grid and w_tier = 1 + 0.0039 (T_hot,tier - 298.15 K) (G4c's bulk-Cu TCR) at the tier's hottest
  tile;
- T = T_amb + R (V_nom * i), R G4b's tile operator. Heat per tile is all the supply power attributed to it: the load's
  own power plus i_t * d_t, whose sum is exactly the grid's Joule loss.

Admissible: T <= T_cap (G4b's 1000 K) and V_nom - d >= V_floor = 0.5 V (G4c's floor). The coupled margin s*_c is the
largest leakage scale with an admissible fixed point.

Model choices, stated as such: TCR at each tier's hottest tile (per-edge TCR makes node drops non-monotone in
conductances, so no per-edge bound is claimed); grid loss attributed to the tiles whose current causes it, by i_t d_t;
no power switches (Ibex has none).

## Certificate

- g = 1 (leakage at V_nom, an upper bound since V <= V_nom): the map is cooperative in (T, d), so the G4b pattern
  holds as is. Safe: monotone iteration from (T_amb, 0) converges to x* and an upper solution U >= x* with
  Phi(U) + slack <= U is found below T_cap and above V_floor. Runaway: the same iteration leaves the admissible box.
  This s*_c is a certified lower bound on the true coupled margin for any g <= 1.
- g(V) = 10^(-kappa (V_nom - V)) (DIBL): mixed monotone. Safe: the box [x_lo, x_hi] from the embedding
  x_hi' = D(x_hi, x_lo), x_lo' = D(x_lo, x_hi) (anti-monotone argument from the other end) is invariant with rounding
  slack, so a fixed point lies in it (Brouwer). Runaway: the lower chain with leakage at g(V_floor). Its bracket can
  be wide on the runaway side; the safe end is the claim. kappa (sensitivity cases 0.4 and 1.0) from an ngspice I_off(V_DD) sweep of the ASAP7
  TT BSIM-CMG card (`_build/asap7_corners/7nm_TT_160803.pm`), RVT inverter, 25 and 100 C.

## Grids (A19, A21)

- **As-built**: G4c's preamble (`gates/g4c/sta_ir.py` PREAMBLE: tier nets, supply at the top PDN metal's straps, an IR
  lower bound) on G3 v3's stage, then per net `analyze_power_grid` and `write_pg_spice`. A per tier: c4's `pgspice`
  reads each net, one LU factorisation, one solve per source tile with that tile's pin currents as PDNSim's weights.
  Checks: PDNSim's voltage file against our solve of its spice at full current (c4's d1 parity, <= 1 uV); A i_nom
  against the same solve aggregated to tiles; V-source count against the strap boxes (A19, C7b: PDNSim may use only
  some).
- **Sized**: A_sized = c * A with c set per unit so that max_t d_t at the uncoupled s* is 10% of V_nom.

## Runs and outputs

`tools/f2fet/pdn.py` (coupled map, both certificates, A from spice), `gates/cert/pdn_export.py` (one OpenROAD run in
G4c's image, light slot, minutes), `gates/cert/pdn_dry.py` (units default, crc32__w000, idle__w000; ambients 300 K and
358.15 K; grids as-built and sized; kappa 0 and measured). Record: `record/<date>_pdn_v1/` with A per tier (npz),
s*_c brackets, uncoupled s*, peak T, worst d at the boundary, and the A checks.

Dry before any bar: noise floor = bracket width (rtol 1e-3, as cert-kt). The bar is the owner's.

Lints checked: A3 (V, A, K, ohm throughout; DBU to um once at the spice read), A6 (logic in `tools/f2fet/pdn.py`,
scripts thin), A14/A17 (dated record, one JSON rewritten per unit with an end marker), A19 (source count, PDNSim's
sign convention per net from c4's pgspice), A21 (d1 parity against PDNSim before using A), A25 (README cites the
record), A27 (sized grid scales A itself, not a normalised quantity).
