# C7: does the backside heat path lower the runaway margin under real program power patterns?

Protocol dated 1 December 2026. Design [draft.md](draft.md) (the change, the data split, the 1 Dec amendment to the
exclusion rules). Claim and bar are the owner's: decision 16 in `goals.md` (1 Dec: "PASS if BS/FS margin <= 0.90 on
every backside stack, FAIL otherwise (Recommended)"; one local run).

## Question

C7c (dry, `dry/c7/record/2026-11-30_c7c_v3`) found that every backside (BS) heat path lowers the leakage runaway
margin to 0.47-0.88 of the matching frontside (FS) path on synthetic power. Does it hold for Ibex's real program power
patterns (G3 gate-level power maps)?

## The change

C7c's loop, stacks, leakage, solvers and ambients, unchanged; only the power pattern differs. Each G3 window's
dynamic map (`bottom_` + `upper_`, `internal_W` + `switching_W`), 32 x 32 summed 2 x 2 to 16 x 16, normalised to
c6's 0.5 W/mm^2 mean on the 1 x 1 mm MATRIX-A5 die. This tests the Ibex spatial pattern, stretched from the ~50 um
ASAP7 die and rescaled; not Ibex's absolute power.

## Fixed bar

    ratio(cell) = s_crit_thermal(BS stack) / s_crit_thermal(c6.fs_of(BS stack))   on the same window, Vt, ambient, solver
    PASS iff, for each of the 5 BS stacks, max over its valid cells of ratio <= 0.90; else FAIL

Grid: 8 stacks (3 FS, 5 BS), PACT and 3D-ICE, svt/lvt/ulvt, 300 and 358.15 K, the 16 sealed test windows plus
`default` of `gates/g3/record/2026-11-23_power_v4` (`power_manifest.json` sha256 `bb25013a...` =
`bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b`, the evaluator's `GATED_POWER_MANIFEST_SHA256`).
IR drop is reported only (one PDN, `area_L50_p20`, arm 1.0).

## Validity (INVALID, not FAIL)

As draft.md "Validity" (amended 1 Dec, before this registration):
- non-converged bracket searches retried once at 4x iteration limits; a cell still unresolved takes its other-solver
  twin's ratio; it is excluded only if both solvers fail; more than 5% excluded, or a BS stack with no valid cell:
  INVALID;
- a missing, duplicate, malformed or contradictory row, a plan that is not the full grid above, missing provenance
  digests, a nonzero runner exit or a host-input change: INVALID;
- C7c's checks (1-D thermal, PACT D4 symmetry, 3D-ICE direct solves, one-tile fixed point) and the reproduction of
  C7c v3's uniform s_crit_thermal on `fs_kbeol1.2` for every solver x Vt x ambient to 1e-9 relative.

The verdict is `result.json`'s, from the pinned evaluator. One run; an INVALID run may be replaced once, after a
dated amendment naming the cause; a valid FAIL is never rerun.

## Seen before registering (dry, `power_v5`: 56 training/calibration windows, none of the test programs)

Run `gates/c7/runs/c7_dry_v3` with the pinned code below (1653 s, 228 MiB peak), `DIAGNOSTIC_PASS` (a dry run is
diagnostic by design: not the gated manifest, no `default`):

| BS stack | max ratio | min | worst cell |
|---|---|---|---|
| `bs_kbeol0.6_tc50_kbs71` | 0.632 | 0.587 | edn/w000, ulvt, 300 K, PACT |
| `bs_kbeol0.6_tc50_kbs10` | 0.630 | 0.583 | edn/w000, ulvt, 300 K, PACT |
| `bs_kbeol1.2_tc50_kbs71` | 0.774 | 0.745 | edn/w000, ulvt, 300 K, PACT |
| `bs_kbeol1.2_tc50_kbs10` | 0.774 | 0.744 | edn/w000, ulvt, 300 K, PACT |
| `bs_kbeol3.0_tc50_kbs71` | **0.880** | 0.864 | edn/w001, ulvt, 300 K, PACT |

3360 cells; 12 non-converged after the retry (all recovered by their twins), 0 excluded; reproduction max relative
difference 0.0; PACT vs 3D-ICE gap on s_crit_thermal 0.05%. The bar can fail: `bs_kbeol3.0` is 0.020 under it, and the
dry run's spread across windows on that stack is 0.016.

## Prediction

PASS, with `bs_kbeol3.0` the closest at about 0.87-0.89. A FAIL would mean the test programs' patterns concentrate
power more than any of the 56 dry windows.

## Run plan and cost

    with_slot.sh <repo> c7-gated medium 2 90 60 gates/c7/c7-gated.log \
      bash gates/c7/run_c7.sh gated_v1 gates/g3/record/2026-11-23_power_v4 --include-default

About 9 minutes (17 windows vs the dry run's 56 in 27.5 min), < 0.3 GB, local, no GPU.

## Pins (sha256 of the committed LF bytes)

| File | sha256 |
|---|---|
| `gates/c7/run_c7.py` | `6fe1d0bad3c766eee5b97a7a4ce0af9f97890f8d152e1adcd8f8f14a85fc96ac` |
| `gates/c7/evaluate.py` | `cc8e92938c0c6c26b2a2cce4763d081c6007d1d9c3ca42f5d5dbc1d43c50f1c1` |
| `gates/c7/run_c7.sh` | `bca8b8011f2e65c5fb5ce6e198a81e376536d798aa5dd6136db61fcb1ff5269d` |
| `dry/c7/c7c.py` | `0311d5b8e3a69d9781630b45a4ad5d0e9ed4f9a7a19c130e7d52928db9398d82` |
| `dry/c6/c6.py` | `8b432b0e8c1844dfbd6633efa2bc80d284732f2330768dc181b765391a8fd625` |
| `dry/c7/c7a.py` | `ac3dd025a8d35fbee0cbed6c27e66fd732cff8bc9fa64d7531505f16c6619a87` |
| `gates/g4c/coupled.py` | `3a7f273bbbc859ee28e894d64317bfa6fc3dd9c7600492ba053c0a857be6e157` |
| image | `sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98` (`opentsense:g93a`) |
| leakage `dry/c6/record/2026-11-20_c6_v3/leak.json` | `911286a81b296a989bc81405965ed05a25d06225669255a0865cdb57dc8b40ae` |

The full input list the launcher checks is `runs/c7_dry_v3/inputs.sha256`'s; the gated run writes its own.
