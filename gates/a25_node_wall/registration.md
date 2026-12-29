# Registration: tier-wall law on measured ASAP7 corners (full gate)

Written 2026-12-21, after the dry run (`record/2026-12-21_dry_v1`) and before any full-gate solve. The dry results are disclosed in the dry README.

The B1 split between single-sided and dual-side coolings, and the B3 scope, were set after the dry run. The dry run had shown that dual-side coolings carry the large law errors and sit outside the band.

Record: `record/2026-12-21_gate_v1/result.json`, written by `node_wall_gate.py`.

## Inputs

**Libraries and cells.**
- ASAP7 RVT, LVT and SRAM, TT/FF/SS NLDM Liberty files from the `openroad/orfs` image.
- Corner conditions come from each file's `nom_temperature` and `nom_voltage`.
- The routed cells of Ibex (`gates/m3d_part/runs/power_v0/default/sta.log`) and TPU (`gates/rq1/runs/tpu_prog_v2/power/W1/sta.log`).

**Leakage multipliers per design, Vt and corner, leakage-weighted over the routed cells.**
- `k_vt`: the Vt's TT leakage over RVT TT leakage, both at 25 C.
- `m_c`: the corner's leakage over that Vt's TT leakage, referred to 25 C through the Vt's g92e curve. The curves are RVT `asap7` (sha `383d07de...`) and LVT `asap7_lvt` (sha `b8efa14a...`). SRAM uses the RVT curve, a stated shortcut.
- A cell's nominal leakage is `k_vt x m_c` times the routed TT RVT anchor map.
- These are uniform multipliers, so a cell's s* is the TT bracket of its curve divided by `k_vt x m_c`. Per-tile spread is reported, not applied.

**Power and geometry.** `gates/rq9/tier_wall_pvt.py` supplies the power maps (two units per design), the fold rule (held power density), the ambients (300 K and 358.15 K) and tiers 2-6.

**Six stacks.**

| Stack | Build |
|---|---|
| `frontside` | tier_wall_pvt |
| `backside_power` | tier_wall_pvt (C6 backside build: 50 um carrier, BSPDN k 71) |
| `dual_10pct` | tier_wall_pvt |
| `dual_full` | tier_wall_pvt |
| `cfet_mdi_oxide_bspdn` | Every inter-tier ILD (0.1 um, k 1.38) replaced by a 30 nm middle dielectric isolation (MDI) film of SiO2 (k 1.4), then the same backside build. |
| `cfet_mdi_sin_bspdn` | The same with a SiN MDI (k 3.0). |

Sources for the CFET stacks:
- MDI thickness 30 nm: the imec sequential-CFET flow (MDI of at most 30 nm).
- SiN k 3.0 W/mK: stoichiometric SiN film (Ftouni et al., arXiv 1506.01838). PECVD SiNx below 100 nm measures 0.4-0.7 W/mK (Lee and Cahill, J. Appl. Phys. 81, 2590, 1997). That would make the SiN case more resistive than oxide; this is reported as a caveat, not run.
- These two stacks model the tier interface only, not a CFET device.

**2 nm scenario, labelled and outside every bar.** It uses ASAP7 curve shape with no measured 2 nm leakage, and dynamic and leakage maps scaled by 1.177. That factor is the power-density product of published TSMC figures:

| Step | Logic density | Power at iso speed |
|---|---|---|
| N7 to N5 | x1.8 | -30% |
| N5 to N3E | x1.6 | -30% |
| N3E to N2 | x1.15 | -27.5% |

**Ground truth.** tier_wall_pvt's quarter-symmetric 3D finite-volume operator with the certified fixed-k bracket (rtol 1e-3). Exact k(T) uses `tools/f2fet/kt.py` with silicon and silicon film at exponent 1.3.

**Law.** s* = max over T of (T - Ta - R_n P) / (R_n L0 phi_vt(T)), with R_n = R_2 + dR (n - 2) per design and stack.
- It is fitted by least squares in log s* on the training split: tiers 2-4, TT, RVT curve, both units and both ambients.
- It predicts every other cell. The prediction for a Vt uses that Vt's curve.

## Cells

A cell is (design, stack, tiers, unit, ambient, Vt, corner): 2 x 6 x 5 x 2 x 2 x 3 x 3 = 2,160 cells. The 2 nm scenario adds TT RVT cells outside the bars.
- **Single-sided:** frontside, backside_power and the two CFET stacks.
- **Held out:** every cell at 5 and 6 tiers.

## Bars

| Bar | Pass condition |
|---|---|
| **B1 law accuracy** | On single-sided held-out cells (576 cells, at least 24 required): median abs error <= 10% and worst <= 20% against the certified FV s*. Dual-side held-out cells are reported with the same statistics, outside the bar. All overlapping tier_wall_pvt cells (4 stacks x 5 tiers x 2 designs x 4 unit-ambients, TT RVT) are reproduced to <= 1e-9 relative. |
| **B2 wall prediction** | A group is (design, single-sided stack, unit, ambient, Vt, corner). Its crossing is the last tier in 2-6 with s* >= 1 (none if 2 is below 1). The law's crossing equals the FV crossing on >= 90% of groups. Every single-sided cell with FV s* in [0.7, 1.5] is certified at its nominal leakage by exact k(T): `kt.classify` returns converged or runaway, not not_converged. |
| **B3 real inputs** | Library parse covers >= 99% of routed instances and leakage in every Vt and corner. Measured ratios and conditions are reported against the old 0.35x / 4.5x. At least 50% of single-sided scored cells (1,440 cells) have s* in [0.5, 2.0]. |

## Verdict and stopping rules

- **Verdict:** PASS only if B1, B2 and B3 all pass.
- **Incomplete k(T):** the k(T) part of B2 runs as a queue after the FV stage. Single-scale k(T) classifies took 0.5-3 h each in `gates/rq9/record/2026-12-21_wall_kt`. Until every queued cell has a status, B2 and the verdict are PENDING.
- **Dual-side cells** are not in the k(T) queue: `kt.Conduction` has no bottom sink.
- **No refits:** no input, split or bar changes after the FV stage starts.
- **Certification fails:** a cell whose fixed-k bracket is not certified is reported, and it fails B1 if it is held out.
