# M2n timing recovery on tpu

## Question

Can inverting Pin-3D's tier orientation win back at least half of the TT timing loss from a 1.10× upper-tier slowdown on tpu?

## The change

Run the dry `1p10` flow once as arm `1p10s`. Wrap the call to `::pin3d::choose_partition_orientation` on line 897 of `generate_3d_views.tcl` in `::pin3d::swap_partition_labels`. The adjusted map feeds instance replacement. The runner verifies the original call and swap procedure with grep and saves the patched line in `record/orientation_patch.txt`. [M2g patch](../../m2g/run_m2g.sh)

Use the dry arm's pinned Pin-3D and S1 build, S8 direct view, bond pitch, placement seed, `PIN3D_SPLIT_NET_FLOW=off`, default `PAR_BAL_ITERATION=11`, incremental global routing with `-allow_congestion`, detailed routing through end iteration 20, and `ord-final`. Scale the same five upper-tier FF libraries by 1.10 and use the dry watchdog and archive checks. [Dry runner](../dry/run_dry.sh) · [Dry run setup](../dry/README.md#what-it-runs)

## Fixed bar

Bar and choices “set under decision 29's delegation (goals.md), not by the owner”. The same bar makes the result comparable with M2g's Ibex result. [Draft, section 7](../draft.md#7-bars-and-choices-set-under-decision-29s-delegation-4-dec-2026-not-by-the-owner) · [Decision 29](../../../../goals.md) · [M2g registration](../../m2g/registration.md#fixed-bar)

> `recovery = (P_derate - P_new) / (P_derate - P_base) >= 0.50` PASS, else FAIL; TT 25 C vectorless, G4c's state runner, as M2g

`P_new` is the period at `df_up=1.10` on the swapped layout. Also report that layout at `df_up=1.00` and the total and `hb_layer` DRC markers for all three layouts. These are report-only. [Draft, section 7](../draft.md#7-bars-and-choices-set-under-decision-29s-delegation-4-dec-2026-not-by-the-owner)

## Validity

> INVALID unless `P_derate - P_base > 18.1 ps` at TT (twice M2h's largest seed shift, 9.07 ps)

The run is INVALID if the dry TT JSON fails its pin, the gated record fails its seal or runner and run ID checks, or the sealed orientation evidence differs from the exact registered line. The single arm must have return code zero, completed DRT and `ord-final`, no stop reason, and a hash-verified archive with the final TT inputs. The G4c TT libraries must match their pins and the derated swapped state must complete with a finite, positive period. [Draft, section 7](../draft.md#7-bars-and-choices-set-under-decision-29s-delegation-4-dec-2026-not-by-the-owner) · [Evaluator](evaluate.py)

## Seen before registration

The downloaded dry run is `m2n-dry-v1-r1`. Reuse its TT results as measured. [Dry seal](../dry/runs/m2n-dry-v1-r1/record/complete.txt) · [TT periods](../dry/runs/tt-v2/tt_periods.json)

| Quantity | Dry arm and state | Period (ps) | Source |
|---|---|---:|---|
| `P_base` | Unswapped `1p00`, `df_up=1.00` | 1049.24 | [`p_base_ps`](../dry/runs/tt-v2/tt_periods.json) |
| `P_derate` | Unswapped `1p10`, `df_up=1.10`, matched flow for the swap | 1142.58 | [`p_derate_rerun_ps`](../dry/runs/tt-v2/tt_periods.json) |
| `P_derate - P_base` | Rerun slowdown | 93.34 | [`delta_rerun_ps`](../dry/runs/tt-v2/tt_periods.json) |

Prediction (before the run): PASS, but less sure than on Ibex (M2g recovered 1.002). The swap helps when the
critical paths sit mostly in one partition, so that partition can move off the slow tier. tpu is a regular systolic
array whose critical paths may spread over both partitions; then the swap moves only part of them, and recovery could
land between 0.3 and 0.7. Best guess: recovery 0.6.

## Run plan and cost

Run `m2n-gated-v1-r1` in one private four-thread Kaggle CPU session with the S1 build attached. Preserve the dry watchdog's 28 GiB RAM cap, 39,600 s session budget and 1,800 s packaging reserve. The dry README estimated 5.1–6.5 h for two arms on Xeon. The actual dry arms took 7,833 s and 7,862 s (4.36 h combined). Budget roughly half the two-arm estimate for the switched arm, plus the shared setup once. After downloading the record and archive, evaluate the swapped layout locally with the pinned G4c Docker image. [Dry cost and budget](../dry/README.md#session-wall-time-estimate-and-noise-floor) · [Sealed dry steps](../dry/runs/m2n-dry-v1-r1/record/steps.log)

```sh
python -B gates/m2/m2n/gated/make_notebook.py gates/m2/m2n/gated/runs/kernels m2n-gated-v1-r1
python -B gates/m2/m2n/gated/evaluate.py gates/m2/m2n/gated/runs/m2n-gated-v1-r1 gates/m2/m2n/gated/runs/eval-v1
```

## Pins

Verify these SHA-256 values against the LF bytes before registration is committed and the session is started. Record the generated notebook's hash and `launch.json` for the actual submission.

| File | SHA-256 or pin source |
|---|---|
| [`run_gated.sh`](run_gated.sh) | `68693e53c4831dd1300a11cf9dd6fedc3428de981481cafed5334ccd3897e14f` |
| [`make_notebook.py`](make_notebook.py) | `fc59ea81e17a726be7bc24a2aae2ee4eb713d5f97e566cc1f4e39d3b144c8f28` |
| [`evaluate.py`](evaluate.py) | `9ef9030bc598accd2d19fb84c6687866c94f1fb6755f3fc972b8ad360f427b9d` |
| [`test_gated.py`](test_gated.py) | `760dce5396620768c81ee2fea99ebcea230336ebcadf950dea9fffdd9a40d050` |
| [`dry/run_dry.sh`](../dry/run_dry.sh) | `ba2dc359e6f4f937975569166aa4001b4de8bc0ea908603efed70432e47e65c7` |
| [`dry/summarize.py`](../dry/summarize.py) | `f9d6e496aec6a68fc351a88a824faf3c16205c722edd3c306b7d961982991c54` |
| [`dry/rs/make_notebooks.py`](../../../../dry/rs/make_notebooks.py) | `d2d14bcb5239f4e621ab7561236e5fb2bbf14ceb7d04164858b71714a4325de5` |
| [`dry/runs/tt-v2/tt_periods.json`](../dry/runs/tt-v2/tt_periods.json) | `7643238141608a18f9099e9b00cf55a73cdd185674e2222c742455268cc9590d` |
| [Dry DRC evidence seal](../dry/runs/m2n-dry-v1-r1/record/complete.txt) | `57edfd06a299eecbd44af7e1ba695f6ae68dcaa44a7dad2b2b8ff40fe08fb483` |
| [`sta_ir.py`](../../../g4c/sta_ir.py) and its ORFS image | `62110aa31337cb321b95039e5b15b8dd336ac5472772627edcacf68827b12942`, image digest in `ORFS_IMAGE` |
| [G3 TT stage manifest](../../../g3/record/2026-11-23_power_v3/stage.sha256) and its ten TT libraries | `2293648fc2b821060f0a55070604251846a63cc284a4fd9722f5c5edf0ad78a6`, library hashes in the manifest |
| `rs_lib.sh`, `add_layers.py`, `scale_lib.py`, `probe_lib.sh`, `drt_watchdog.py`, `dry_control.py` | `SIDECARS` in [`run_gated.sh`](run_gated.sh), verified at notebook build and run |
| S1 build, Pin-3D and ORFS checkout | Build and commit pins in [`rs_lib.sh`](../../../../dry/rs/rs_lib.sh) |

**Lints checked** — A10 uses the measured dry cost, A13/A17 check sealed completion before timing, A19 verifies the exact patch on the pinned upstream call, A25 cites the source records, and A29 keeps the incremental routing flag matched.

## Result (4 Dec 2026)

Run `m2n-gated-v1-r1`: **FAIL**, recovery 0.094 (P_new 1133.79 ps; bar 0.50), valid (delta 93.34 ps > 18.1 ps, no
validity reasons). Record: [`record/2026-12-04_gated-v1-r1/README.md`](record/2026-12-04_gated-v1-r1/README.md).
