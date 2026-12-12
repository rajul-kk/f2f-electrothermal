# M2n gated run v1-r1 (4 Dec 2026): FAIL

**On tpu (ASAP7 face to face, upper tier 1.10x slower), swapping which partition sits on the slow tier recovers 9.4%
of the derate's period loss, against a bar of 50%.** On Ibex the same swap (M2g) recovered 100.2%. Bar and validity
rules: `gates/m2/m2n/gated/registration.md` (bars set under decision 29's delegation, not by the owner). Verdict from
`result.json` (pinned `evaluate.py`, sha in `files.sha256`, matching the registration).

## Verdict

| Quantity | Value | Source |
|---|---|---|
| P_base (unswapped, no derate) | 1049.24 ps | dry `tt_periods.json` (pinned 7643238...) |
| P_derate (unswapped, upper 1.10x) | 1142.58 ps | same |
| P_derate - P_base | 93.34 ps (validity floor 18.1 ps: valid) | `result.json` `delta_ps` |
| P_new (swapped, upper 1.10x) | 1133.79 ps | `result.json` `p_new_ps`; `sta_stage_1p10s_df_up_1.1.log` |
| recovery = (P_derate - P_new) / delta | **0.094** (bar >= 0.50) | `result.json` `recovery` |
| Validity reasons | none | `result.json` `reasons` |

## Reported, no bar

| Quantity | Value | Source |
|---|---|---|
| Swapped layout without derate | 1032.53 ps (16.71 ps faster than P_base) | `result.json` `p_new_at_df_up_1p00_ps` |
| Cost of the 1.10x derate on the swapped layout | 101.26 ps (unswapped: 93.34 ps) | 1133.79 - 1032.53 |
| Final DRC markers (hb_layer) | 9 (7); dry 1p00 9 (9), dry 1p10 11 (11) | `result.json` `reported.drc_markers` |
| Power by tier, vectorless, derated state | bottom 87.1 mW, upper 91.1 mW of 178.2 mW | `sta_stage_1p10s_df_up_1.1.log` (IR sections) |

## Reading

The swap moved the partition, and the swapped layout routed and closed as well as the dry arms did. Its derate cost
did not fall, though: 101.3 ps against 93.3 ps. Power splits almost evenly between the tiers, which fits the
prediction's warning case. tpu is a regular systolic array, so its critical paths run through both partitions, and
moving one partition off the slow tier still leaves paths on it. On Ibex the critical partition could move off the slow
tier as a whole. The swapped layout is 16.7 ps faster at nominal speed. That is a placement and route difference, not
an effect of the derate, and the bar does not count it.

Decision 21's revive condition for M2m (tier swap recovering under about 0.8 on tpu) is met: path-level (cone)
assignment is the next step for a design whose critical paths span both partitions.

## How it ran

One private Kaggle CPU session (four threads), S1 build, the dry `1p10` flow with M2g's orientation patch at line 897
(`orientation_patch.txt`, matches the registration exactly; `evidence_check.txt` all PASS). Every stage rc 0
(`rc.txt`); the tpu arm took 8,192 s (`steps.log`). Seal: `complete.txt`. The evaluator ran G4c's state runner locally
at TT 25 C, vectorless, at df_up 1.00 and 1.10 (`sta_*.log`).

## Caveats

- One design, one seed, one derate (1.10x), TT 25 C vectorless timing; no heat (M2i found none to give back on Ibex).
- The bar (0.50), the validity floor (18.1 ps) and the single-arm plan were set under decision 29's delegation.
- Prediction before the run: PASS, recovery about 0.6 (registration). The result is well below it.
