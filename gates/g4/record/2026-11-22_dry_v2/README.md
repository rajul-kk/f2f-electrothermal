# G4 dry v2: electrothermal margins from G3's OpenSTA tier maps

Status: `COMPLETE rc=0` ([status.txt](status.txt)). This is a report only (`"bars": null`). Draft: [../../draft.md](../../draft.md). Source for every number: [results/margin_g3_summary.json](results/margin_g3_summary.json), unless stated otherwise.

## What changed from v1

- **Power.** v1 used G2's area-weighted placeholder. v2 uses G3 power dry v2's per-instance OpenSTA power ([../../../g3/record/2026-11-22_power_v2/README.md](../../../g3/record/2026-11-22_power_v2/README.md); `power_manifest.json` sha `ee594533…`). Each unit's 32×32 maps are coarsened 2×2 to the operators' 16×16 die tiles. The block sums conserve to 1e-12 (`coarsening_rel_err`). Dynamic power is internal plus switching. The leakage anchor is OpenSTA's leakage.
- **Leakage(T) is still a PLACEHOLDER.** The anchor comes from the FF 0.77 V tier Liberties, and G92e's TT 0.7 V RVT relative curve scales it in T (`leakage_corner`). The corner and the anchor temperature are an open owner decision.
- **Operators.** v2 reuses v1's n16 and n16v2 PACT operators, verified by `R_sha256` and `stack_sha256`. They were not rebuilt.
- **A15.** The refactored placeholder path reproduces v1's `results/margin.json` bit-identically (my host replay, 22 Nov, before this run).

## Margins at 300 K (n16)

s* is the leakage scale at which the loop loses its operating point. The per-tier s* scales one tier and holds the other at 1×.

| Unit | Bottom / upper peak (K) | ρ at s = 1 | s* stack | s* bottom | s* upper | n16→n16v2 (stack) | s* / default |
|---|---|---:|---:|---:|---:|---:|---:|
| default | 356.66 / 355.55 | 0.00189 | 202.1 | 306.2 | 508.7 | −0.28% | 1.00 |
| crc32/w000 | 322.42 / 319.02 | 0.00067 | 567.2 | 897.4 | 1332.3 | −0.15% | 2.81 |
| crc32/w001–w003 | 322.37–322.42 / 318.97–319.02 | 0.00067 | 567.0–568.0 | 896.8–898.5 | 1332.4–1334.3 | −0.16% | 2.81 |
| idle/w000, w002 | 323.05–323.17 / 319.54–319.65 | 0.00070 | 542.3–543.6 | 859.5–862.5 | 1266.6–1268.6 | −0.16% | 2.68–2.69 |
| idle/w001, w003 | 307.09 / 306.22 | 0.00043 | 867.8 | 1435.0–1435.4 | 1909.5–1910.0 | −0.11% | 4.29 |

## Margins at 358.15 K (n16)

| Unit | Bottom / upper peak (K) | ρ at s = 1 | s* stack | s* bottom | s* upper | s* / default |
|---|---|---:|---:|---:|---:|---:|
| default | 415.18 / 414.02 | 0.01369 | 27.18 | 40.75 | 67.28 | 1.00 |
| crc32 w000–w003 | 380.67–380.72 / 377.26–377.31 | 0.00541–0.00542 | 68.09–68.19 | 108.4–108.6 | 156.3–156.5 | 2.51 |
| idle/w000, w002 | 381.36–381.48 / 377.83–377.94 | 0.00563–0.00564 | 65.44–65.56 | 104.5–104.8 | 149.4–149.5 | 2.41 |
| idle/w001, w003 | 365.35 / 364.46 | 0.00431 | 92.51 | 152.9 | 201.8–201.9 | 3.40 |

The n16→n16v2 stack shift is −0.11% to −0.28% at both ambients (`mesh_shift_n16_to_n16v2`).

## Reading it

- **The margins are about 18× v1's.** The default arm's stack s* is 202.1, against v1's placeholder 11.01, at nearly the same total power (21.28 mW against 21.3 mW). The leakage anchor is the difference. OpenSTA's leakage is 0.008% of the default arm's power (G3 README). The placeholder used G92e's 25 °C share of 0.135% (v1 `leak_share_25C`). Which anchor is right is the same open corner and temperature question, so neither margin is a result yet.
- **Measured activity raises the margin 2.4–4.3×** over the default arm. The VCD windows dissipate 2.6–8.3× less power (G3 README). They also carry 1.3–1.5× more anchor leakage (2.09–2.52 against 1.64 µW), the opposite tier split and a flatter map, and this run does not separate those effects. The ordering follows the power: crc32 at 2.81×, busy idle at 2.68–2.69× (it draws slightly more power than crc32), and the idle low phase at 4.29× (300 K).
- **The bottom tier limits the stack in every unit** (s* bottom below s* upper), as in v1.
- **Table range.** G92e's leakage table spans 25–125 °C (398.15 K). At 300 K, every peak is inside it. At 358.15 K, the VCD windows peak at 365.4–381.5 K, which is inside the table. The default arm peaks at 415.2 K, which is outside it, so that row extrapolates the end segment (`LeakModel`, as in the v1 README) and is unverified.
- **The vertical mesh barely moves s*** (at most 0.28%), consistent with v1's −0.25%.

## Cost

| Item | Value | Source |
|---|---|---|
| Wall per unit (2 meshes × 2 ambients) | 11.0–13.1 s | `results/<unit>/receipt.json` `wall_s` |
| Peak per unit (private cgroup) | 0.047–0.103 GiB | receipts `peak_container_bytes` |
| Projection (L88, 1.5×) | 32.3 s, 0.75 GiB | [run.log](run.log) `EXPECTED_COST` |

## Open for the owner

- The leakage corner (TT 0.7 V or FF 0.77 V) and the anchor temperature. This choice moves s* by about 18× here.
- The ambient set.
- G4's bars.
- An ICE-versus-PACT margin floor still needs a 3D-ICE operator.

## Caveat added 22 Nov 2026

The "FF 0.77 V" anchor above came from Pin-3D's tier set, which also holds 25 °C / 0.7 V SIMPLE and FAKE DFF libraries (see the G3 power v2 README caveat). The owner's decision (22 Nov) is TT throughout, with leakage anchored at 25 °C. Dry v3 re-runs the margins on TT power.
