# M2b equivalence control: 1.10-scaled upper Liberty against M2a's 1.10 upper-cell derate

Run 27 Nov 2026 on G4c's verified v3 stage (G1b's layout), vectorless, through G4c's state runner
(`gates/g4c/sta_ir.py`). Code: `gates/m2/m2b/equiv_check.py` (control) and `gates/m2/m2b/equiv_diag.py`
(diagnosis); hashes in [inputs.sha256](inputs.sha256).

## Question

M2b's flow reads an upper Liberty whose cell delays and timing checks are scaled by 1.10 (`scale_lib.py`). M2a
measured the same slowdown as an OpenSTA `set_timing_derate` on upper-tier cells. Before M2b's recovery is
computed against M2a's numbers, do the two give the same timing on the same layout?

Rule, fixed before the run: `period_min` and WNS within 0.05 ps, TNS within 0.1%.

## Result: FAIL

| State | `period_min` (ps) | WNS (ps) | TNS (ps) |
|---|---:|---:|---:|
| M2a derate 1.10 (`../2026-11-27_derate_v1/probe.json`) | 1725.61 | -525.609 | -588843.69 |
| Scaled libs 1.10, underated ([equiv.json](equiv.json)) | 1736.73 | -536.7286 | -596123.31 |
| Difference | +11.12 | -11.12 | -1.24% |

The scaled libs time 11.12 ps slower, 7.4% of M2a's 150.78 ps loss at 1.10. The scaler changed 5078 / 74 / 4588 /
113 / 438 delay tables and 532 check tables in the SEQ lib ([scale_counts.log](scale_counts.log)). Run v1 did not
reach the comparison (missing `PYTHONPATH` for OpenTSense); v2 is the result.

## Diagnosis ([diag.log](diag.log))

| Delay calculator | derate `period_min` (ps) | scaled `period_min` (ps) | gap (ps) |
|---|---:|---:|---:|
| default (effective capacitance) | 1725.61 | 1736.73 | +11.12 |
| `lumped_cap` | 1678.16 | 1678.16 | 0.0000 |

- diag v1 (default delay calculator, worst path `full_clock_expanded` both ways): the same path and arcs, with
  larger slews under the scaled libs. `set_timing_derate` scales the computed arc delays only; scaled tables also
  change the driver model OpenSTA fits to them, so slews grow and each later arc slows a little more.
- diag v2 (`lumped_cap`, which fits no driver model): the two agree to 0.0000 ps, within the 0.05 ps rule fixed
  before that run (`equiv_diag.py` docstring).

So `scale_lib.py` scales exactly what it should, and the gap is how OpenSTA's default delay calculator responds to
slower tables. A scaled Liberty is a slightly harsher slowdown than a derate: about 161.9 ps against 150.78 ps on
this layout. The rule is not loosened.

## Consequence for M2b

M2b's verdict uses M2a's derate numbers as the owner fixed them (P_base 1574.83 ps, P_m2a 1725.61 ps). The flow
optimises against the scaled libs, about 7% harsher than that derate on G1b's layout; the recovery measured against
the scaled-lib reference (1736.73 ps) is reported beside it. See `gates/m2/m2b/registration.md`.
