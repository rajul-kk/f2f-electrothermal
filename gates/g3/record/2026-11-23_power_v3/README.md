# G3 power v3: OpenSTA window power at TT (25 °C / 0.7 V) on the r1 3D Ibex

Status: `COMPLETE rc=0` ([status.txt](status.txt)); all 9 units `rc=0` ([run.log](run.log)). Dry work, no bar.
Same units, smoke record, archive and image as power v2; only the Liberty set changes: `--corner tt`, the TT tier
set from [../../../g4/record/2026-11-23_tierlib_v1](../../../g4/record/2026-11-23_tierlib_v1) (sha256 pins in
`gates/g3/power.py::TT_TIER_LIBERTY_PINS`, checked again by every unit, `power_manifest.json` `liberty_sha256`).
Reason (owner decisions of 22 Nov in `../../draft.md`): Pin-3D's FF tier set mixes corners (SIMPLE and the FAKE DFF
libs at 25 °C / 0.7 V, the rest at 0 °C / 0.77 V); the TT set is one corner for all five families.

## Leaf power, FF (v2) against TT (v3), mW

All values: `results/<unit>/receipt.json`, `leaf_total_W`, in each record.

| Unit | FF v2 | TT v3 | TT / FF |
|---|---:|---:|---:|
| default (vectorless) | 21.281 | 16.841 | 0.791 |
| crc32 w000-w003 | 7.814-7.835 | 6.064-6.080 | 0.776 |
| idle w000, w002 (active) | 8.047, 8.093 | 6.247, 6.283 | 0.776 |
| idle w001, w003 (sleep) | 2.559 | 1.972 | 0.771 |

- Per tier (crc32/w000, `tier_totals_W`): bottom 4.934 → 3.813 mW, upper 2.901 → 2.267 mW. Leakage stays at about
  0.001-0.002 mW per tier at both corners.
- The ratio is close to the supply-voltage-squared ratio (0.7 / 0.77)² = 0.826 but lower; the remaining difference
  (TT delay/slew tables and the temperature change) is not separated here.
- Map conservation (leaf sum vs tile sum, `conservation`): largest relative error 6.0e-14.

## Cost

13.2-16.8 s and 0.46-0.55 GiB per unit (`wall_s`, `peak_container_bytes`), the same order as v2.
