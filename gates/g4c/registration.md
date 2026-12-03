# G4c: per-tier timing, static IR drop and the coupled (P, T, V) fixed point (gated registration)

Protocol dated **26 November 2026**, written after the [draft](draft.md), the pre-flight probe
(`record/2026-11-25_preflight/`), dry v1 (`record/2026-11-25_dry_v1/`) and dry v2 (`record/2026-11-25_dry_v2/`).
No gated run has started. The bars were fixed by the owner in four steps:
- 24 Nov, decisions 1–5 ("do recommended").
- 25 Nov, decision 6 ("do the same for c"): a control that misbehaves gives INCONCLUSIVE.
- 25 Nov after dry v1, decisions 1–6 ("real activity and extend the table and do your recommendations").
- 25–26 Nov after dry v2 ("go ahead" on the recommended B3, 10× and B2 rules). On 26 Nov the owner chose the
  single-pass reading of B3.

## Question

On the two-tier Pin-3D Ibex (G1 r1 layout, G4's `n16` thermal operator), three questions, each evaluated with
each tier at its own temperature:
1. How do per-tier cell derates and metal resistance at G4's `T*` move `period_min`, WNS and TNS?
2. How do they move the per-tier static IR drop?
3. Does the coupled loop `P(T, V) → T → V = V_nom − IR → timing` converge, and how far does it move the result
   from the single pass?

## Seen before registration

Dry v2 covered the 9 `v3-tt` units at both ambients (`record/2026-11-25_dry_v2/summary.json`: complete, controls
ok). The numbers come from the full run in `runs/dry_v2/` (gitignored), scored by this registration's evaluator
with the dry unit list (`record/2026-11-26_registration/evaluate_on_dry.py`, output `evaluate_on_dry_v2.txt`). They are not a verdict.
- **B1:** all 34 loops converge in 3–5 iterations.
- **B2:** holds on every unit and arm, on both the single pass and the final state. The pinned table gives a single
  delay sign of +1 (slowdown) at every supply.
- **B3 (single pass):** the gap to the hotter-tier bound is 1.00–4.85 ps on the 16 workload window-ambients
  (`default`: 5.78 ps nominal, 4.25 ps hot). The final-state gap is 0.05–3.03 ps; it is reported only (owner, 26 Nov).
- **C5:** maximum relative deviation is exactly 0.0. The other bound differs by at least 2.0e-3.
- **10× worst node:** the largest worst VDD drop or VSS bounce over every iteration is 45.5 mV, below the
  70 mV limit, so no 10× arm would have been reported only.
- **Source refactor (A15):** the refactored runner reran `crc32/w000` and the controls, and all 870 numeric leaves
  equal dry v2 (`record/2026-11-26_registration/compare_dry_v2.txt`; script `compare_a15.py`, launcher `a15_source.sh`). After that rerun, review changed only the resume check in
  `dry_probe.main` (the whole manifest must match) and added the output-directory guard in `run_gated.py`. Neither
  touches a computed number.

No G4c code has read the sealed v4 windows except the input check. `--check-inputs` on the final code hashes the
VCDs and maps of all 17 units, checks the pin metadata in their receipts and G4 margins, and runs no OpenROAD
(`record/2026-11-26_registration/check_inputs_gated.txt`, `G4C_INPUTS_OK`).

**Prediction: PASS** (B1, B2, B3 on all 16 test windows at both ambients; every 10× arm gated).

## Gated run

`python gates/g4c/run_gated.py gates/g4c/runs/gated_v1`, detached through `with_slot.sh`. One unit at a time, each
OpenROAD state in one container of the pinned image.

| Item | Pinned value |
|---|---|
| Power source | `v4-tt-test` (`gates/g3/record/2026-11-23_power_v4`), `power_manifest_sha256` `bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b` |
| Gated units (16) | `matmult-int/w000..w003`, `md5sum/w000..w003`, `nsichneu/w000..w003`, `qrduino/w000..w003` |
| Reported-only unit | `default` (vectorless 0.2/0.5, 1× arm only) |
| Ambients | `nominal` 300 K and `hot` 358.15 K, both gated |
| Arms | 1× on every unit (primary); 10× on the 16 VCD windows only (owner, 25 Nov) |
| Design | v3 stage (`stage.sha256` `2293648f…`): `6_final.{odb,sdc,spef}` and 10 tier Liberties. The runner checks that the v4 manifest names the same `archive_sha256`, `liberty_sha256`, `orfs_image` and corner |
| ORFS image | `openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed` |
| Thermal operator | `n16`, `R_sha256` `e96fa5bc3c1e1e92f1966894ed6d3474c19a176fdba9d75b378608cd6886ab13`, `stack_sha256` `9dd5b6a708cfc7697f9cc127d486031d744fecf1d2dec4bed1c89c58035ab291` |
| Leakage curve | G92e `383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919` (ASAP7 RVT TT 0.7 V, 25–125 °C) |
| Derate table | `record/2026-11-25_derate_tv150/derate_tv150.json`, `3d3ac25a4528d2c72b43fb977e95f04ce6b2ba80aba303f3a63d0ce728f9b4e0` (0–150 °C × 0.63/0.665/0.70 V) |
| C0 reference | G4 `gates/g4/record/2026-11-23_dry_v4/results/<unit>/margin_n16.json` (same power manifest and maps sha, checked per unit) |
| Controls unit | `crc32/w000` with v3-tt inputs (design-level controls, the path dry v2 exercised) |
| Loop settings | `TOL_T = 1e-4 K`, `TOL_V = 1e-5 V`, `K_MAX = 10`, `TCR = 0.0039 /K`, `V_nom = 0.70 V`, `V_FLOOR = 0.5 V` |
| Code (sha256, in every case's settings) | `coupled.py` `3a7f273bbbc859ee28e894d64317bfa6fc3dd9c7600492ba053c0a857be6e157`, `sta_ir.py` `62110aa31337cb321b95039e5b15b8dd336ac5472772627edcacf68827b12942`, `dry_probe.py` `45769cb78a58d523f1e6b3c0658b86079197a4b7485d37f493b176b290b19e18`, `run_gated.py` `accfa4f43e7e63c87d356b46faca1b1ff683c5b825c58449509fc77d27265065`, `gates/g4/dry_loop.py` `56ad517ce41d19b07562c1643989ae2a4fb037d0e5dcca39eb60ed5eab43cbca`, OpenTSense `runaway.py` `fc939f7328172ee07b202d68d67f4f5e7482feee2a0f3e99b3f39934f3e49759`, `electrothermal.py` `f695410e31fa2961f5a6cac872bf71afb3b23103c5787c4afc173af17fe21144` (working-tree bytes; an edit to either OpenTSense file before or during the run makes the verdict INCONCLUSIVE) |
| Evaluator | `gates/g4c/evaluate.py` sha256 `7337d1674d1a68ad3ca6a8cd9ee4617b37ad6a245a3f521cad277cfe1df8328c`. Its `REG_SETTINGS` is the settings dict `build_settings(build_context(GATED))` gives under the code above (`record/2026-11-26_registration/gated_settings.json`); every key but `opentsense_head` must match |
| Output directory | `gates/g4c/runs/gated_v1` only (`run_gated.py` refuses any other, L107): a resume continues it, and a second gated run would need a code change, which the pins refuse |
| Provenance | `opentsense_head` and this file's sha256 (`registration_sha256`) are written to `manifest.json`. A resume under another registration is refused, and the evaluator requires the run's `registration_sha256` to equal this file's sha256 |

## Controls (any failure gives INCONCLUSIVE; owner decision 6)

| # | Control | Rule |
|---|---|---|
| C0 | Host thermal fixed point = G4 | At `V_nom`, the tier means and peaks equal G4's `margin_n16.json` within `1e-6 K` on every case (`max_abs_K`, recomputed by the evaluator) |
| C1 | 25 °C baseline | Base state WNS, TNS and `period_min` equal −374.8321 / −449279.9062 / 1574.83 ps exactly on every unit |
| C2 | Resistance doubling, tier isolation | `wf = 2` scales its own tier's IR by `2 ± 0.002` and leaves the other at `1 ± 0.001`, for bot, up and both |
| C3 | Per-tier derate isolation | A 1.10 per-tier derate moves exactly its own tier's rows on a cross-tier path, each by ×1.10 within 1e-3 ps |
| C4 | PG hookup (amended 25 Nov) | PDNSim node rows per net equal the pinned counts (BOT 11316, TOP 10910) on every call, and their VDD sum equals the receipt instance count. The ±5% current clause is dropped because it holds by construction |
| Linearity | IR follows current | IR ratio / tier power ratio within `1e-3`, with power cut by at least 25% |
| C5 | Per-tier IR equality (can fail, new) | On every case with a single pass, each tier's single-pass raw IR equals the raw IR of the uniform bound at that tier's own temperature, for the mean drop + bounce, worst VDD and worst VSS (relative `1e-9`). It must also differ from the other bound by at least `1e-4` relative, or the control has tested nothing |

C2, C3 and linearity are read as `controls.json` records them. A call that fails a per-call guard (C4, end marker,
ERROR lines, power or VCD-pin checks) raises in the runner. Its case is then missing, which makes the run incomplete.

## Validity (else INCONCLUSIVE; checked before the bars, L59/L94)

1. **Pins and completeness:** the settings in `manifest.json` equal `REG_SETTINGS` (except `opentsense_head`).
   - All 51 case files (17 units × base and 2 ambients) and `controls.json` exist under that settings hash.
   - Each case carries exactly its arms (no 10× on `default`).
   - `summary.json` is complete with end marker `G4C_GATED_COMPLETE`, no failures, and 51 expected and listed
     cases. The last runner call must cover every unit.
2. **Gated cases (16 windows × 2 ambients, on every gated arm):**
   - No `thermal_*` status: the draft's validity rule names an unconverged thermal fixed point.
   - `out_of_grid` false on every iteration, and on both bounds for the 1× arm.
   - Every tier peak ≤ 398.15 K, the top of the G92e leakage table.
   - A gated window with no single pass is also INCONCLUSIVE.
3. **Delay sign:** the pinned table's `df` must rise with T at every supply (sign +1) or fall at every supply (−1).
   A mixed sign is INCONCLUSIVE. The table has +1.
4. A run that cannot be read (missing or malformed file) is INCONCLUSIVE with its reason, never scored.

## 10× scope rule (owner, 25 Nov)

A window's 10× arm is reported only, at both ambients and for every bar, in either of two cases:
- Its worst VDD drop or worst VSS bounce exceeds 70 mV (10% of `V_nom`) on either tier, at either ambient, at any
  iteration.
- Its loop supply falls below the derate grid's lowest supply, 0.63 V, on either tier at any iteration. This second
  case was added in review: it is the same "outside the linear-grid range" reason, and without it one such arm would
  void the whole gate. Other ways out of the grid (supply above `V_nom`, temperature outside 0–150 °C) are not a
  scope matter: on a gated arm they fail validity. A 10× arm with no iterations at an ambient is INCONCLUSIVE.

The 1× arm is always gated. If every 10× arm is excluded, the verdict rests on the 1× arm, and the verdict file
lists the excluded windows.

## Fixed bars (gated arms on the 16 test windows)

| # | Check | Bar |
|---|---|---|
| B1 | Outer-loop convergence | Status `converged` (both `max|ΔT| ≤ 1e-4 K` and `max|ΔV| ≤ 1e-5 V`) within `K_MAX = 10` at both ambients. `not_converged` (cap) and `diverged_v` (supply below 0.5 V) fail B1. This follows the owner-accepted bar; the draft's method note that non-convergence "is INCONCLUSIVE, not silently truncated" is read as "never truncated into a result": no B2 number is read as a pass from an unconverged arm (B2 fails on such an arm). B3 reads only the uncoupled single pass (k = 0), which does not depend on convergence |
| B2 | Monotone response | 25 °C base < 300 K < 358.15 K, strictly, on both the single pass and the converged final state. `period_min` moves in the pinned delay sign. On each tier, the worst VDD drop + worst VSS bounce sum (`max_V`, a bound over two nodes, L104; base: raw sum × arm) rises |
| B3 | Per-tier asymmetry observable | 1× single pass (k = 0) against the uniform bound at the hotter tier's single-pass mean, both at `V_nom` (like for like, A4): `|period_min(bound) − period_min(single pass)| > 0.1 ps` on every window and ambient. The final-state gap is reported only (owner, 26 Nov) |

**Verdict:** INCONCLUSIVE if any validity rule or control fails; otherwise PASS if B1, B2 and B3 all hold;
otherwise FAIL.

## Reported only (not gated)

- `default` at both ambients (1× arm): `period_min`, B3 gaps, status. At 358.15 K its tier means pass 125 °C,
  above the leakage table (dry v1 / v2).
- Excluded 10× arms, the worst node per window (`x10_worst_node_V`), and the final-state B3 gaps.
- WNS, TNS, `period_min` and `f_max`; IR mean and worst per tier; the coupled shift from the single pass; iteration
  counts; wall time.
- **Limit: IR is a lower bound.** Supply enters at ideal top-strap terminals, with no package, bump or TSV
  resistance (draft, owner decision 5 of 25 Nov).
- **Limit: model range above 125 °C is unchecked.** Model-card validity above 125 °C is not checked (ngspice
  output is discarded on success). The thin-film TCR caveat applies, and OpenRCX's 3D extraction is not
  cross-checked.

## Cost (A10)

Measured on this host:
- Dry v2: 59 min for 9 units (8 VCD units at about 6.8 min each, `default` 1× only, plus controls), 0.64 GB peak.
- A15 rerun: 8.5 min for `crc32/w000` and 2.5 min for controls, 0.68 GB peak (683347968 bytes).

The gated run should take 16 × about 7 min, plus `default` and controls, so **about 2 h** in one heavy 2 GB slot.

## Lints checked

- **A2 / A9 / L85 / L93:**
  - Every input is checked by sha256 before compute: power manifests, stage list and files, operator, G92e,
    derate table, VCD, maps, C0 margins.
  - The design identity between v3 and v4 is asserted.
  - The evaluator hard-codes the registered settings and checks them against the run.
- **A4:** B3 compares states at the same `V_nom`. B2 compares the single pass with single passes and the final
  state with final states.
- **A11 / A14 / A17 / L42:** the run is detached and resumable, with one atomic file per case. A resume under
  other settings or another registration is refused, and each attempt gets a new run directory.
- **A15:** the source refactor was proven on real data (870/870 leaves equal dry v2).
- **L29 / L59 / L77 / L94:** validity and controls are checked before the bars, and a control over no cases has not
  held. The positive end marker appears only on completion. The evaluator writes its own sha256 on every verdict,
  including INCONCLUSIVE.
- **L104:** worst VDD and worst VSS are kept apart. The 10× rule uses each one, and B2 names their sum as a bound.
