# G2: three-solver agreement on the folded Ibex stack, on unseen workload maps

Protocol dated **23 November 2026**, after the [draft](draft.md) and dry v1-v5, before any gated solve. The bars are
the student's of 22 Nov (draft, "Owner decisions"). Mesh and cases were set by the agent under the student's
delegation of 23 Nov ("do the rest and finish the task graph without me having to prompt you").

## Question

Does one conversion of TaiWei-Pin-3D's routed `ibex/asap7_3D` into an OpenTSense stack give steady source-layer
temperatures that agree across 3D-ICE, PACT and HotSpot, for power maps none of the dry runs used?

## Dated change from the draft

The dry runs used the area-weighted placeholder map and its 14 sensitivity variants, so a gated run on those maps
would only replay deterministic numbers it has already seen. The gated cases are therefore G3's 16 TT test-window
maps (see [G3 registration](../g3/registration.md)), which no solver has seen; the placeholder map is rerun and
reported only. The stack, converter, package and boundary settings are the dry v5 ones, unchanged.

## Seen before registration

On the placeholder map at n16v2: 3D-ICE-PACT peak gap 0.136-0.158 K, 3D-ICE-HotSpot ≤ 0.0002 K
([dry v3](record/2026-11-22_dry_v3/README.md)); at n16v3 3D-ICE-PACT 0.072-0.086 K
([dry v5](record/2026-11-22_dry_v5/README.md)); peak rises about 52-59 K. **Prediction: PASS** on every window.

## Mesh

n16v2 (16 × 16 cells per die, two sublayers) for all three solvers: the finest mesh HotSpot ran within the 6 GiB
container (4.54 GiB, dry v3). n16v3 for 3D-ICE and PACT is run and reported only.

## Fixed bars (per window, per die, all three solver pairs; limits inclusive)

| Check | Bar |
|---|---|
| Peak source-layer rise difference | ≤ 1 K and ≤ 4% of the 3D-ICE peak rise |
| Die-field RMS difference | ≤ 2% of the 3D-ICE mean rise |

PASS needs every window, die and pair inside both bars. Validity (else INCONCLUSIVE): complete finite fields, positive
reference rises, each solver's control peak at its expected cell, input hashes (stack bundle, G3 map manifest, images)
equal the pins.

**Bar-can-fail control (required, scored separately):** one window's map scaled by 1.10 in PACT only must fail the
peak bar (a 10% power error gives about 5 K on a ~52 K rise, over the 1 K limit). If it does not fail, the gate is
INCONCLUSIVE.

## Cost

Dry v3/v5 receipts: n16v2 units 44-62 s (3D-ICE, PACT) and up to 4.54 GiB (HotSpot). 16 windows × 3 solvers plus
the control and the reported runs: about 1.5 h on one heavy slot (A10).

## Lints

A10, A14 (new record directory), A16/A17 (per-unit receipts, resume), A21 (control peak check), A25, L76 (control
above), L88 (RAM projection 1.5×).
