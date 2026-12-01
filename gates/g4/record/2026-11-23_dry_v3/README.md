# G4 dry v3: electrothermal margins on TT power, leakage anchored at 25 °C

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Report only (`"bars": null`). Draft: [../../draft.md](../../draft.md),
owner decisions of 22 Nov (TT throughout, anchor at 25 °C). Source for every number:
[results/margin_g3_summary.json](results/margin_g3_summary.json); v2 numbers from
[../2026-11-22_dry_v2/results/margin_g3_summary.json](../2026-11-22_dry_v2/results/margin_g3_summary.json).

What changed from v2: only the power maps. They now come from G3 power v3 (TT tier Liberties, 25 °C / 0.7 V;
manifest sha256 `6c35e75f…`, `--power-source v3-tt`). The operators (G4 dry v1, n16 and n16v2) and G92e's leakage
curve are the same. The curve is normalised at 25 °C, so the OpenSTA leakage anchor and the curve now share one
corner (`leakage_corner`).

**Label error in this record.** `power_source` in the summary reads "G3 power dry v2 …" because the label was a
constant in `dry_loop.py`. The data are v3's (`power_manifest_sha256` = `6c35e75f…`, checked against every unit
receipt). The constant is now part of `G3_POWER_SOURCES`; re-summarising a copy of these results with the fixed code
changes only that one field (my diff, 23 Nov). The record is kept as written (A14).

## Stack margin s* (n16), TT v3 against FF v2

s* is the leakage scale at which the loop loses its operating point (`s_star_stack`; per-tier s* scales one tier).

| Unit | 300 K: peak bottom / upper (K) | s* stack v3 (v2) | v3 / v2 | 358.15 K: s* stack v3 (v2) | v3 / v2 |
|---|---|---|---:|---|---:|
| default | 344.74 / 343.93 | 244.5 (202.1) | 1.21 | 32.5 (27.2) | 1.20 |
| crc32 w000-w003 | 317.35-317.39 / 314.72-314.76 | 557.8-558.6 (567.0-568.0) | 0.98 | 64.4 (68.1-68.2) | 0.95 |
| idle w000, w002 (active) | 317.89-317.98 / 315.17-315.26 | 535.6-536.7 (542.3-543.6) | 0.99 | 62.1-62.2 (65.4-65.6) | 0.95 |
| idle w001, w003 (sleep) | 305.45 / 304.79 | 738.1 (867.8) | 0.85 | 77.7 (92.5) | 0.84 |

- **The corner change moves s* by -16% to +21%, not by the 18× seen between v1's placeholder anchor and v2.** TT
  lowers dynamic power by 0.78× (G3 power v3 README), which cools the die and raises s*. Its anchor leakage is
  1.25-1.26× higher (25 °C tables against FF's 0 °C ones; default 1.635 → 2.041 µW, crc32/w000 2.088 → 2.614 µW,
  idle/w001 2.515 → 3.174 µW, `tier_totals_W` in the two G3 records), which lowers s*. For the default arm the
  first wins (+21%), for the measured windows the second (-2% to -16%). This run does not separate the two.
- Measured activity still raises the margin over the default arm: 2.19-3.02× at 300 K, 1.91-2.39× at 358.15 K
  (v2: up to 4.29×).
- The bottom tier limits the stack in every unit (`s_star_bottom` < `s_star_upper`), as in v1 and v2.
- Vertical mesh n16 → n16v2 changes s* by -0.11% to -0.25%.
- Table range: G92e's leakage table ends at 125 °C (398.15 K). At 358.15 K the default arm peaks at 403.2 K, outside
  it (end-segment extrapolation, unverified); every VCD window peaks at 363.7-376.3 K, inside it.

## Cost

9 units, 13.3-15.5 s each, peak container 0.10 GiB (`results/<unit>/receipt.json`).

## Open for the owner

The G4 bar. These dry numbers give the scale: s* between about 62 and 740 for measured activity, between 32 and 245
for the vectorless default, with the leakage-anchor choice now settled.
