# G3 power dry v2: OpenSTA per-window power and 32×32 tier maps

Status: `COMPLETE rc=0` ([status.txt](status.txt)). This is a report only, with no bars. Draft: [../../draft.md](../../draft.md). v1 ([../2026-11-22_power_v1](../2026-11-22_power_v1)) failed at the power-to-placement join. G2's inventory keeps DEF-escaped names (`q\[0\]`), and OpenSTA prints them decoded. 3,552 instances were unmatched (v1 `results/default/receipt.json` `error`). v2 decodes both sides.

## What ran

There were 9 units, one container each, on G81b's ORFS image `openroad/orfs@sha256:55266bc7…` with `--memory 6g`:

- **Default arm:** r1's scripted vectorless activity, 0.2 at duty 0.5 on the inputs and the register outputs.
- **VCD arm:** the 8 windows (crc32 w000–w003, idle w000–w003) of G3 dry smoke v1, read with `read_vcd -scope tb/dut`.

The pinned inputs are r1's routed 6_final.odb, .sdc and .spef, plus the 10 tier FF Liberties from Pin-3D `51a19d6f`. The smoke VCDs are verified by SHA-256 against the smoke receipts ([power_manifest.json](power_manifest.json)). The tier rectangles come from G2 dry v3's inventory.

The opentsense package snapshot carries an uncommitted `opentsense/stack/model.py` ([opentsense_status.txt](opentsense_status.txt), head `2180de83`). Only `dry_stack`'s import path uses it here.

## Results

Source for every row: `results/<unit>/receipt.json` (`meta.design_total_W`, `leaf_total_W`, `tier_totals_W`, `meta.annotation`, `conservation`, `wall_s` and `peak_container_bytes`). The tile peak is the max of `maps_32x32.npz` `*_total_W`, and its sha256 is in the receipt.

| Unit | Design total (mW) | Bottom / upper (mW) | Leakage (µW) | Tile peak (µW) | VCD pins annotated / unannotated | Wall (s) | Peak (GiB) |
|---|---:|---:|---:|---:|---|---:|---:|
| default | 21.281 | 6.700 / 14.581 | 1.635 | 985.6 | — | 10.9 | 0.476 |
| crc32/w000 | 7.835 | 4.934 / 2.901 | 2.088 | 39.7 | 73,145 / 0 | 11.2 | 0.475 |
| crc32/w001 | 7.814 | 4.929 / 2.885 | 2.090 | 39.6 | 73,145 / 0 | 11.7 | 0.476 |
| crc32/w002 | 7.832 | 4.934 / 2.899 | 2.089 | 39.7 | 73,145 / 0 | 12.2 | 0.476 |
| crc32/w003 | 7.817 | 4.931 / 2.887 | 2.090 | 39.6 | 73,145 / 0 | 12.2 | 0.475 |
| idle/w000 | 8.047 | 5.121 / 2.926 | 2.129 | 39.6 | 73,145 / 0 | 11.8 | 0.476 |
| idle/w001 | 2.559 | 1.228 / 1.331 | 2.515 | 33.8 | 73,145 / 0 | 11.5 | 0.475 |
| idle/w002 | 8.093 | 5.134 / 2.959 | 2.124 | 39.6 | 73,145 / 0 | 11.6 | 0.476 |
| idle/w003 | 2.559 | 1.228 / 1.331 | 2.515 | 33.8 | 73,145 / 0 | 11.5 | 0.476 |

The 73,145 / 0 count was checked against the raw `report_activity_annotation` output in `results/crc32/w000/sta.log`. All 8 VCD units have zero unmatched scopes.

## Checks

- **Join:** all 22,226 placed instances matched one-to-one, in every unit (`join_power_to_tiers` raises otherwise).
- **Conservation:** the 32×32 tile sums equal the leaf sums to at most 1.02e-13 relative error, in every tier, category and unit (`conservation.*.rel_err`; the bar is 1e-3).
- **Leaf total against the design total:** they agree to within 0.17 µW in every unit, and within 0.01 µW in the VCD units (`design_minus_leaf_W`).
- **Default against r1:** the default arm's 21.28 mW reproduces the 0.0213 W that G2 took from r1's report. That is the expected cross-check, since both use the same activity script.
- **Annotation:** every VCD window annotates every pin OpenSTA counts. This meets the proposed ≥ 99% rule (`meets_99pct_proposal: true`).

## Reading it (observations, causes unverified)

- **The VCD power is 2.6–8.3× below the default arm.** The ratio is 2.72 for crc32, 2.63–2.64 for idle w000 and w002, and 8.32 for idle w001 and w003. With measured activity, the bottom tier carries 63.0–63.6% of the power, except in idle w001 and w003, where it carries 48.0%. Under the default activity, the bottom tier carries 31.5%, so the upper tier carries 68.5%. Why is not established here. Which cells sit on which tier and how their default activity compares with the measured activity would need a per-cell breakdown.
- **The default arm's tile peak is about 25× the VCD peak** (986 against 40 µW). The default activity concentrates power in a few tiles, and the measured activity does not. The tile behind the peak has not been identified.
- **idle w001 and w003 are a low-power phase** (2.56 mW, identical to 0.1 µW). w000 and w002 match the crc32 level. Where these windows sit in G81b's idle phases is in the smoke plan; this README does not tie them to a phase name.
- **Leakage moves with state** (1.64 µW in the default arm, 2.09–2.52 µW in the VCD windows), as OpenSTA's state-dependent leakage would predict. It is 0.008% of total power in the default arm and 0.026–0.098% in the VCD windows, at the Liberty temperature. The temperature dependence comes from G92e's table in G4, not from here.

## Cost

| Item | Value | Source |
|---|---|---|
| Wall per unit | 10.9–12.2 s | receipts `wall_s` |
| Peak per unit (private cgroup) | 0.475–0.476 GiB | receipts `peak_container_bytes` |
| Projection (L88, 1.5×) | 32.2 s, 1.50 GiB | [run.log](run.log) `EXPECTED_COST` |
| Stage size | 214 MB (archive, odb, spef, libs) | `du` of `stage/` |

Both projections were conservative. The 21.4 s/window G81b prior includes its own pipeline overhead.

## Next

- Feed these tier maps to G4 in place of the area-weighted placeholder.
- The owner fixes G3's bars: annotation coverage, default-versus-VCD reporting, and the window set.

## Caveat added 22 Nov 2026: mixed library corners

These units used Pin-3D's tier Liberties as shipped (commit 51a19d6f). Their headers are not one corner. The SIMPLE and the FAKE DFF tier libs say `nom_temperature 25`, `nom_voltage 0.7`. The AO, INVBUF, OA and SEQ tier libs say `0`, `0.77` (checked with `git show` on `platforms/asap7_3D/lib_bottom/NLDM/*.bottom.lib`). The power numbers above therefore mix TT-labelled and FF cells. Owner decision (22 Nov, "do your recoms"): G3 power is re-run at TT throughout (v3) from converted stock ORFS TT libraries.
