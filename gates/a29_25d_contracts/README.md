# `a29_25d_contracts` — Composable Runaway-Safe Thermal Contracts for 2.5D Multi-Vendor Chiplets

**v1 record:** [record/2026-12-23_gate_v1/result.json](record/2026-12-23_gate_v1/result.json) (`complete: true`, strict JSON)  
**v1 registration:** [registration.md](registration.md) (queued before run as `#782`)  
**Verdict:** v3 **PASS** (current result, [v3](#v3)). v2 **FAIL** (B1, B3, [v2](#v2)). v1 was recorded as PASS, but its B2 fails (84.4% against 85%) once the denominator is corrected ([Correction](#correction)). The messages are **not private**; v1's B3 is withdrawn.

## v3

[registration_v3.md](registration_v3.md), [result.json](record/2026-12-23_gate_v3/result.json). **PASS.** One run, 23 min.

| Bar | Result | Status |
|---|---|---|
| B1: median 85%, min 75%, 0 unsafe, median above every registered baseline | median 91.9%, min 88.1%, 0 unsafe; best registered baseline 87.3% | PASS |
| B2: ngspice within 0.05 K, no tile above the bound | 5.0e-7 K, 0 tiles, 4/4 | PASS |
| B3: CalculiX peak rise within 5% | 0.4% and 3.4%, no tile above the bound | PASS |
| B4: k(T) contracts, median 80%, min 70% | median 92.3%, min 87.6%, 4/4 converged | PASS |

| Kept | `contract_4x4` | `contract_1x1` | `single_4x4` | `per_chiplet_4x4` | `single_full` | `per_chiplet_full` |
|---|---:|---:|---:|---:|---:|---:|
| `2x2_mix_g1.5_lid0.75` | 88.1% | 52.0% | 79.3% | 84.1% | 86.8% | 92.4% |
| `2x2_mix_g1.5_lid1.5` | 92.2% | 65.2% | 83.0% | 87.7% | 88.2% | 93.1% |
| `2x2_mix_g2.5_lid0.75` | 89.6% | 59.5% | 80.0% | 86.3% | 85.8% | 93.3% |
| `2x2_mix_g2.5_lid1.5` | 93.0% | 71.2% | 83.8% | 88.9% | 87.7% | 93.5% |
| `2x2_tpu_g1.5_lid0.75` | 88.2% | 47.0% | 79.5% | 81.0% | 89.7% | 91.1% |
| `2x2_tpu_g1.5_lid1.5` | 92.5% | 61.7% | 83.7% | 85.2% | 90.2% | 91.6% |
| `2x2_tpu_g2.5_lid0.75` | 89.9% | 54.7% | 81.7% | 83.3% | 90.1% | 91.7% |
| `2x2_tpu_g2.5_lid1.5` | 93.5% | 68.0% | 85.1% | 86.3% | 90.8% | 92.1% |
| `1x4_mix_g1.5_lid0.75` | 90.3% | 54.9% | 63.8% | 75.8% | 70.4% | 82.6% |
| `1x4_mix_g1.5_lid1.5` | 93.0% | 66.6% | 55.1% | 76.3% | 59.3% | 81.0% |
| `1x4_mix_g2.5_lid0.75` | 91.6% | 61.1% | 66.2% | 77.4% | 72.4% | 83.4% |
| `1x4_mix_g2.5_lid1.5` | 93.9% | 71.4% | 56.7% | 77.4% | 60.7% | 81.6% |
| **Median** | **91.9%** | **61.4%** | **79.8%** | **83.7%** | **87.3%** | **91.6%** |

What this does and does not show:

- With messages of the same detail (16 zone powers) the contract beats every static baseline on all 12 packages.
- `per_chiplet_full`, left out of the bar before the run, nearly ties: median 91.6%, and it wins on 6 of 12
  packages. `single_full` wins on 2. Both need every tile's power. So the gain is coarser messages, not more margin.
- Finding the limit took 309-583 rounds of 16 numbers per chiplet over all scales tried (19-43 at the accepted one): more
  numbers in total than a 256-tile map, though only ever zone sums. They still reveal detail inside
  the zones ([Disclosure](#disclosure-the-messages-are-not-private)).
- The packages are new, the chips are not: TPU maps correlate at 0.99 with v2's, and `default` was used before.
- B2 checks the nonlinear solve only. B4's safety rests on a full-package check, not on the contract alone.
- The mesh, contact and cooling models are ours. No measured package is involved.

## Disclosure: the messages are not private

`disclosure_v3.py`, [result.json](record/2026-12-23_disclosure_v3/result.json), post hoc. **v1's B3 is withdrawn.** It stacked the
same zone-sum equation 28 times, so it could not have learnt anything from more rounds, whatever they revealed.

Each round changes the tile temperatures, and leakage follows temperature, so rounds differ in what they show inside a
zone. This attack fits all 512 tile powers through the vendor's own thermal model. `Detail` is the share of within-zone
variation recovered: 0% is no better than the zone means, 100% is the exact map, below 0% is worse than the means.

| Chip map | Attacker | Dynamic detail, full / 3 digits | Leakage detail, full / 3 digits | Dynamic L2 error, full (zone means) | Peak tile, full / 3 |
|---|---|---:|---:|---:|---|
| `W2` | passive | 17% / 3% | 63% / 21% | 35.5% (39.0%) | yes / no |
| `W2` | active | 3% / 3% | 100% / -43% | 38.4% (39.0%) | yes / no |
| `crc32__w001` | passive | 53% / 1% | 82% / 25% | 41.1% (59.7%) | no / no |
| `crc32__w001` | active | 7% / 4% | 100% / -47% | 57.6% (59.7%) | yes / no |
| `idle__w003` | passive | 70% / 5% | 85% / 48% | 23.1% (42.0%) | no / no |
| `idle__w003` | active | 16% / 2% | 100% / -55% | 38.4% (42.0%) | yes / no |
| `default` | passive | 74% / 15% | 31% / 50% | 44.1% (85.7%) | yes / yes |
| `default` | active | 23% / 12% | 95% / 66% | 75.2% (85.7%) | yes / yes |

- Passive reads the 420-583 real messages (the attack fits 256). Active heats one tile by 20 K per message, 256 messages.
- Full precision is what the gate exchanged. None of those passive fits had converged; a better one could recover more.
- Rounding messages up to 3 digits keeps the contract safe and does not cost margin on these two packages (90.9% and
  91.7% kept, against 88.1% and 90.3%). It reduces the passive leak but does not close it.
- The record's `bound` is a linearised estimate, not a limit: the 3-digit passive attack beats it on leakage on all four maps.
  By that estimate an active attacker still gets 74-91% of the leakage detail at 3 digits, though this attack got less.
- The attacker is told R, the leakage curve and each map's overall within-zone spread.

## Summary of Pre-Registered Bars (v1, as recorded; kept margins overstated, see Correction)

| Bar | Pre-Registered Target | Observed (`gate_v1`) | Status |
|---|---|---|---|
| **B1** 20 unseen 2.5D packages (`seed=7777`, 3–8 chiplets, fixed `4x4` zones) | Median `>= 85%`, min `>= 75%`, `0/20` unsafe, `>= 16/20` neighbors matter, beats `1x1` by `> 10 pp` | Median **`90.3%`** (`1x1`: `59.6%`), min **`81.9%`**, **`0/20`** unsafe, **`20/20`** neighbors matter (`1.43x–9.86x`) | **PASS** |
| **B2** 4 routed `16x16` TPU+Ibex 2.5D packages (fixed `4x4` zones) | `0/4` unsafe, median `>= 85%`, min `>= 75%` | **`0/4`** unsafe, median **`85.8%`**, min **`82.3%`** (`1x1`: `40.8%–69.2%`) | **PASS** |
| **B3** Full-transcript NNLS privacy audit (28 rounds of `4x4` zone powers) | L2 err `>= 20%` on both (`>= 50%` on Ibex) | **`36.6%`** on TPU W1 (`43.2%` uniform baseline), **`86.0%`** on Ibex (`96.8%` uniform baseline) | Withdrawn ([why](#disclosure-the-messages-are-not-private)) |

## Protocol Summary
- The integrator owns the public passive package (interposer + chiplet/mold layer + TIM + Cu lid + heatsink) and sends each vendor $v$ only its neighbor-heating upper bound $\Delta T_{\text{nb}, v}$.
- Each vendor $v$ privately certifies a local outward-rounded Tarski upper solution $U_v \le T_{\text{cap}}$ on its own die and returns **only 16 numbers (`4x4` coarse zone total powers $P_{v, z}$, including leakage)**.
- The integrator maps neighbor zone totals via $\max_{j \in z} R_{vu}[i, j] \cdot P_{u, z}$, guaranteeing **zero false-safe passes** (`0/24` across B1 + B2, confirmed by both local contract checks and an independent full-package outward-rounded audit).

## Routed `16x16` Packages & Full-Transcript Privacy (v1 B2 + B3; B3 withdrawn)

| Package (`16x16` TPU + Ibex) | Exact $s^*$ | `4x4` Contract Kept | `1x1` Baseline Kept | Unsafe |
|---|---:|---:|---:|---:|
| `routed_g1_lid05` (`1 mm` gap, `0.5 mm` lid) | 3.416 | **82.3%** | 40.8% | 0 |
| `routed_g1_lid20` (`1 mm` gap, `2.0 mm` lid) | 3.742 | **86.4%** | 63.7% | 0 |
| `routed_g2_lid05` (`2 mm` gap, `0.5 mm` lid) | 4.225 | **85.3%** | 49.3% | 0 |
| `routed_g2_lid20` (`2 mm` gap, `2.0 mm` lid) | 4.597 | **87.1%** | 69.2% | 0 |

| Private Vendor (`256` tiles, `28`-round transcript) | Null Space | NNLS L2 Err (vs Uniform) | Peak Mag Err (vs Uniform) | Peak Dist |
|---|---:|---:|---:|---:|
| `tpu_w1` | `240 / 256` | **36.6%** (43.2%) | **41.8%** (61.2%) | 1.00 tile |
| `ibex_default` | `240 / 256` | **86.0%** (96.8%) | **87.8%** (98.0%) | 3.61 tiles |

*(Scope note: linear package conduction; resistance is measured against this NNLS attack and not against arbitrary domain-specific priors.)*

## Correction

`full_certified_bracket` counted a scale still undecided after 400 iterations as runaway, so `s_hi` was too low and every
kept margin too high. `fold_check.py` recomputes the limit: safe side by a checked upper solution, runaway side by the
chain from ambient passing 1000 K. No contract endpoint was unsafe before or after.
Record: [fold.json](record/2026-12-23_diagnose_v2/fold.json).

| Kept margin (`4x4`), median / min | Recorded | Corrected | Corrected, up to 100 rounds (post hoc) |
|---|---:|---:|---:|
| v1 B1, 20 packages | 90.3% / 81.9% | 88.2% / 81.1% | 92.5% / 84.5% |
| v1 B2, 4 packages (bar: median 85%) | 85.8% / 82.3% | **84.4%** / 80.7% | 90.8% / 85.1% |
| v2 B1, 12 packages (bar: median 85%) | 86.2% / 79.4% | 85.0% / 79.2% | 91.1% / 84.5% |

The 20-round cap also stopped the contract before it converged. More rounds recover margin but disclose more.

## v2

[registration_v2.md](registration_v2.md), [result.json](record/2026-12-23_gate_v2/result.json). **FAIL.** Two bars missed, unchanged below.
The first run stopped in B4 (one undecided k(T) probe); the retry over smaller `eta_rel` was added after that, before the recorded run.

| Bar | Result | Status |
|---|---|---|
| B1: median 85%, min 75%, beats every baseline | median 86.2%, min 79.4%, 0 unsafe, but the 125 C neighbour baseline has median 98.9% | **FAIL** |
| B2: ngspice within 0.05 K, no tile above `U_contract` | 5.0e-7 K, 0 tiles, 4/4 | PASS |
| B3: CalculiX peak rise within 5% | 14.8% and 17.8% | **FAIL** |
| B4: k(T) contracts, median 80%, min 70% | median 88.6%, min 85.5%, 4/4 converged | PASS |

ngspice solves our own network, so B2 checks the nonlinear solve, not the thermal model.

### Why (post hoc, `diagnose_v2.py`, [result.json](record/2026-12-23_diagnose_v2/result.json))

**B3 is mesh error.** One 0.5 mm cell per tile is too coarse in both codes. At fixed tile power, on a shared mesh:

| Cells per tile (xy, z) | FVM / CalculiX peak rise, `g1_lid05` | FVM / CalculiX, `g2_lid20` |
|---|---|---|
| 1, 1 | 106.6 / 90.8 K (14.8%) | 100.6 / 82.7 K (17.8%) |
| 2x2, 2 | 99.3 / 94.8 K (4.5%) | 92.0 / 86.9 K (5.6%) |
| 4x4, 2 | 97.3 / 95.8 K (1.6%) | 90.0 / 87.8 K (2.4%) |

The coarse FVM reads the peak about 10 K high. Every mesh stays below `U_contract` on every tile.

**B1's winning baseline is unsafe.** It assumes neighbours stay at 125 C without checking, and sees their full power maps.
Its scale runs away on 5 of 12 packages. Requiring each chiplet to stay under the assumed limit makes it sound:

| Sound static baseline, best single limit | Mixed packages (8) | All-TPU packages (4) |
|---|---|---|
| `4x4` zones disclosed | 27-31% kept | 77-88% kept |
| Full maps disclosed | 31-36% kept | 90-93% kept |

(Shares of the recorded `s_hi`.) At 20 rounds the static `4x4` baseline beats the contract on both 2 mm-lid TPU packages.
One limit is shared by all chiplets; per-chiplet limits were not tried and would help the mixed packages.

**B4 limit.** Freezing silicon at its lowest conductivity is not a proven bound on tile temperatures, since less spreading
can cool some tiles. Safety there rests on the full-package `kt.classify` check, so B4 is not yet a composable proof.
