# G4: electrothermal fixed point and certified runaway margin on unseen workload maps

Protocol dated **23 November 2026**, after the [draft](draft.md), dry v1-v3 and tierlib v1, before any gated run.
Bars set by the agent under the student's delegation of 23 Nov ("do the rest and finish the task graph without me
having to prompt you"), on top of the student's 22 Nov decisions (TT throughout, 25 °C anchor, 300 K and 358.15 K).

## Question

On the folded r1 Ibex with G2's stack and G3's TT power, are the per-tier fixed points and the certified runaway
margins `s*_stack`, `s*_bottom`, `s*_upper` numerically sound and mesh-stable for workload maps no dry run used?

## Seen before registration

Dry v3 (TT, train windows crc32 and idle plus the default arm; [README](record/2026-11-23_dry_v3/README.md)): s* stack
at 300 K 244.5 (default) to 738.1 (idle sleep); n16 → n16v2 changes s* by -0.11% to -0.25%; the bottom tier limits
the stack in every unit. **Prediction: PASS.**

## Cases

G3's 16 TT test-window maps ([G3 registration](../g3/registration.md)) at 300 K and 358.15 K, meshes n16 and n16v2,
`--power-source` pinned to the G3 test manifest. The default arm is rerun and reported only.

## Fixed bars (every window and ambient)

| # | Check | Bar |
|---|---|---|
| B1 | Analytic control: synthetic two-tier `critical_scale` against `critical_scale_1tile` (uncoupled and coupled cases) | within rtol 1e-4 |
| B2 | Newton against Picard (`lowest_fixed_point`) on converged fixed points | ≤ 1e-6 K |
| B3 | Bisection brackets for s*_stack, s*_bottom, s*_upper | `s_hi / s_lo - 1 ≤ 1e-4`, `rho(s_lo) ≥ 0.97`, zero `not_converged` probes |
| B4 | Mesh stability | `abs(s*_n16v2 / s*_n16 - 1) ≤ 1%` for all three margins |

Validity (else INCONCLUSIVE): pinned hashes (stack bundle, G3 manifest, tier Liberties, G92e curve); `R ≥ 0`
after projection; positive non-decreasing leakage tables; every `converged` verdict carries an `upper_solution`
certificate and every runaway a Tarski certificate.

**Bar-can-fail argument:** dry B4 shifts are 0.11-0.25%, 4× under the bar; a hotter map near the end of the
leakage table (the 358.15 K default arm peaks at 403 K, outside it) is where mesh sensitivity would grow. B1-B3
fail on a loosened solver tolerance, which the tests exercise.

## Reported only

PACT against 3D-ICE on the fixed point (agreement of the thermal operator is G2's gated claim); per-tile
sensitivity vectors; the default arm; margins at n16v3 if run.

## Cost

Dry v3: 13.3-15.5 s and 0.10 GiB per unit; 16 windows × 2 ambients × 2 meshes in well under 1 h (A10).

## Lints

A10, A14, A16/A17, A21 (analytic control), A25, L53/L78 (certificates), L76 (above), L90 (provenance label from the
same table row as the pin).
