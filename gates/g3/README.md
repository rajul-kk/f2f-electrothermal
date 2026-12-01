# G3: workload power maps on the sealed test programs — PASS

Registered 23 Nov 2026 ([registration.md](registration.md)), run the same day. Verdict and every number below:
[record/2026-11-23_power_v4/result.json](record/2026-11-23_power_v4/result.json) (`verdict: PASS`), from the
simulation record [record/2026-11-23_dry_v2](record/2026-11-23_dry_v2) and the TT power record
[record/2026-11-23_power_v4](record/2026-11-23_power_v4) (both `status=COMPLETE rc=0`).

## Verdict

| Bar | Result | Evidence (`result.json`) |
|---|---|---|
| V1 program result and markers | PASS | all four programs `00000000`, MARK start/stop and cycle counts equal G81b's run logs exactly (matmult-int 51,391-1,072,432; md5sum 4,728-1,029,239; nsichneu 138-1,000,994; qrduino 12,412-836,576) |
| V2 window completeness | PASS | 16/16 VCDs, start and end ticks equal the hashed schedule (`windows.*.V2`) |
| V3 annotation ≥ 99% | PASS | 73,145 of 73,145 power-relevant pins in every window, 0 unannotated (`windows.*.V3`) |
| V4 conservation ≤ 0.1% | PASS | largest tile-sum vs leaf-total error 5.5e-14 relative (`windows.*.V4.max_rel_err`) |
| V5 input pins | PASS | archive, TT Liberties, image, window list and per-window VCD hashes (`windows.*.V5`) |

The prediction (PASS) held. The pipeline built on crc32 and idle carries unchanged to four programs it had not seen.

## Reported only: workload against vectorless default (TT)

Per window, from `reported.default_vs_vcd.per_window`:

| Tier | Workload power (mW) | Workload / default | Shape distance |
|---|---|---|---|
| bottom | 3.485-3.833 | 0.670-0.737 | 0.274-0.340 |
| upper | 1.646-2.373 | 0.141-0.204 | 0.711-0.773 |

The vectorless default (16.84 mW leaf total, `reported.default_leaf_total_W`) puts most power on the upper tier
(11.64 of 16.84 mW, `default_totals_W`); executed programs put most on the bottom tier, and the upper-tier map shape
differs almost completely (shape distance above 0.7). Any thermal or margin result fed with default activity
misplaces the heat between tiers. Zero-delay simulation omits glitch power (draft, "Zero-delay bias"); this is not
corrected.

## Cost

Verilator build 547 s, 1.45 GiB; simulation 96-143 s per program, 0.03 GiB (`results/*/receipt.json` and
`sim/build_receipt.json` in the simulation record); power 10.5-12.9 s and 0.47-0.55 GiB per unit, 17 units
(`results/**/receipt.json` in the power record).

## Handoff

The 16 TT test-window maps in the power record are the gated inputs of G2 and G4 (their registrations).
