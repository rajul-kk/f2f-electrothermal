# M2i draft: does M2g's timing gain survive power, temperature and IR drop, and the slow corner?

Status: draft, 30 Nov 2026. Measurement, not a pass/fail gate: the task (`m2i-ppa-at-temperature`) asks for the
numbers on both layouts. If the owner wants a bar, it is set before the run (`gate` skill).

## Question

M2g moved the busy partition to the bottom tier and recovered M2a's timing loss at TT 25 C with a fixed 1.10 upper
derate ([record](../record/2026-11-30_m2g_v1/README.md): 1574.53 ps against G1b's 1725.61 ps). The bottom tier is
the one far from the heat sink (G2 stack: sink on the upper die). With real program power, the tiers' own
temperatures and IR drop, is M2g still faster than G1b, and does it run hotter? And does the gain hold at the slow
(SS) corner, where signoff is done?

## The chain (all existing code; only the layout and the derate change)

| Step | Existing code | G1b side | M2g side |
|---|---|---|---|
| 1. Gate-level simulation of the 16 sealed test windows | G3 dry (`gates/g3/run_g3_dry.sh`, Verilator, G81b harness) | reuse G3 `record/2026-11-23_dry_v2` (G1b repeats G1 r1 byte for byte, G1b README) | new: M2g's `6_final.v` from `gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz` |
| 2. Per-instance power maps (TT) | G3 power (`run_g3_power.sh`, `power.py`) | reuse `record/2026-11-23_power_v4` | new: M2g's `6_final.{odb,sdc,spef}` |
| 3. Coupled power-temperature-IR loop, timing at each tier's temperature | G4c (`coupled.py`, `sta_ir.py`, n16 operator `R` e96fa5bc...) | rerun with the upper tier's 1.10 derate composed on G4c's temperature derate | same |
| 4. Slow corner | G4c timing only, ASAP7 SS libraries, upper ones scaled 1.10 (`scale_lib.py` in the M2g run folder) | rerun | same |

The thermal stack and `R` are the same for both layouts (same die, same stack); only the power maps and the timing
netlist differ. The G2 three-solver check is not repeated: G4c's `R` is the gated operator.

## Reported (per layout; M2g minus G1b)

- Derated period at temperature (G4c's state, upper 1.10), TT, nominal ambient; per window and the worst window.
- Per-tier peak temperature and per-tier worst IR drop at the fixed point; runaway margin s_crit (G4c's).
- Per-tier total power (G3).
- SS-corner period, both layouts, at 25 C and at the TT fixed point's temperatures.
- Sanity: G1b's TT period at 25 C with the 1.10 derate must reproduce 1725.61 ps, M2g's 1574.53 ps (M2a, M2g records);
  otherwise the run is INVALID.

## What would change the plan

- If M2g's bottom-tier peak rises enough that its period at temperature exceeds G1b's at temperature, the swap's TT
  gain does not survive heat: this is M2m's trigger (`gates/m2/m2m/draft.md`).
- If the SS gain is much smaller than TT's, the M2 story is reported at both corners.

## Validity (INVALID, not a result)

- G3 checks unchanged: program results and markers equal G81b's, 16/16 windows, >= 99% pin annotation, map
  conservation <= 0.1% (G3 registration V1-V5), now on M2g's netlist.
- M2g's netlist joins its DEF on every instance (tier masters `_bottom`/`_upper`; G3 draft's join rule).
- G4c controls C0-C5 on the controls unit, as in G4c.
- The two 25 C anchors above.

## Cost (A10, from measured runs)

| Stage | Measured | M2i |
|---|---|---|
| Verilator build | 547 s, 1.45 GiB (G3 README, Cost) | once, M2g |
| Simulation | 96-143 s per program, 0.03 GiB | 4 programs, M2g |
| Power | 10.5-12.9 s, 0.47-0.55 GiB per unit | 17 units, M2g |
| G4c | 89 min for 17 units x 2 ambients x arms, 0.68 GB (G4c README) | 1 ambient, 1x arm, 2 layouts, TT; SS timing-only |

About 2-3 h of local work under a heavy slot at <= 2 GB; no Kaggle, no GPU.

## Code needed (smallest change)

G3 and G4c's runners pin their output directories and stages (L107), so M2i gets thin runners under
`gates/m2/m2i/` that call the same modules with M2g's archive, the composed derate and the SS libraries, and write
their own manifests. No edits to G3 or G4c files.

## Lints checked

A10 (cost from G3 and G4c receipts), A14 (inputs by sha), A19 (G4c derate composition read in `sta_ir.py`
`set_timing_derate` lines), A29 (only the layout differs between arms; G1b rerun under the same M2i code, not
mixed with G4c's old outputs for the derated numbers), L107, L127, L136.
