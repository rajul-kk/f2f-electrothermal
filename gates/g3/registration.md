# G3: workload power maps on the sealed test programs

Protocol dated **23 November 2026**, after the [draft](draft.md), dry v1 and power v1-v3, before any G3 test window
is simulated. Bars and design were set by the agent under the student's delegation of 23 Nov ("do the rest and finish
the task graph without me having to prompt you"), on top of the student's 22 Nov decisions in the draft.

## Question

On the fixed G1 r1 `ibex/asap7_3D` layout, does the dry-tested VCD-to-OpenSTA-to-map pipeline produce valid per-tier
power maps for programs it has never seen? G3's gated claim is pipeline validity; the default-versus-workload
contrast is reported, not gated (student, 22 Nov).

## Seen before registration

crc32 w000-w003 and idle w000-w003 (train) at FF and TT: every VCD pin annotated (73,145 / 0 for crc32/w000), zero
unmatched scopes, map conservation within 6.0e-14 relative ([power v2](record/2026-11-22_power_v2/README.md),
[power v3](record/2026-11-23_power_v3/README.md)). The test programs below have not been simulated on this layout.
**Prediction: PASS.**

## Cases

- Programs: G84's test groups `matmult-int`, `md5sum`, `nsichneu`, `qrduino` (pinned G84 `programs_by_split`),
  G81b's software images and expected results.
- Windows: per program, 4 disjoint 1,000-cycle windows centred in four equal parts of the MARK start/stop compute
  interval, the dry crc32 rule (`dry_adapter.schedule_crc32_windows`: stride = (stop - start) / 4, start of window i
  = int(start + (i + 0.5) × stride - 500), clamped inside the interval, at least one cycle apart). The list is
  hashed and written before any power run. 16 windows.
- Plus the vectorless default unit, as in power v3.
- Everything else as power v3: r1 archive, Verilator smoke image and build, TT tier Liberties (tierlib v1 pins),
  OpenSTA build, 32 × 32 maps on G2's footprint.

## Fixed bars (all must hold; any unverifiable item makes the gate INCONCLUSIVE, any measured miss FAILS it)

| # | Check | Bar |
|---|---|---|
| V1 | Program result and markers | expected G81b checksum; start/stop cycles equal G81b's |
| V2 | Window completeness | all 16 VCDs complete, start/end ticks equal the hashed schedule |
| V3 | Annotation | ≥ 99% of OpenSTA's power-relevant pins annotated in every window; zero unmatched scopes |
| V4 | Conservation | per tier and category, map tile sum within 0.1% of the audited leaf total (`conservation`) |
| V5 | Inputs | archive, Liberty, image and window-list hashes equal the pins |

The bar can fail: a program whose activity reaches pins the train windows never toggled, or a marker mismatch on a
new program, misses V1-V3.

## Reported only

Per tier and window: total, peak tile and shape distance against the default unit; within- and between-program spread.

## Handoff

The 16 TT test-window maps (internal + switching, and leakage) are the gated inputs of G2's and G4's registered runs.

## Lints

A10 cost from power v3 (13-17 s, ≤ 0.55 GiB per window) plus the simulator; A14 new record directory;
A16/A17 per-window units; A25 every number in the README cites a receipt; L76 bar-can-fail argued above.
