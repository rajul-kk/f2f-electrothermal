# a12-heat-scale-probe (dry, no bar)

**Question.** Could a tier assignment gain anything from heat? A cell's delay rises about 0.1% per K (ASAP7 at 0.7 V,
`o3dt/derate.py`). Heat would matter only if the two tiers run at temperatures far enough apart that their delay
factors differ by more than M2n's timing noise floor, 18.1 / 1049.24 = 1.7% of the period.

**Answer: no, at any die size from 52 µm to 3.2 mm.** The two tiers stay within 1.9 K of each other per W/mm². At
5.5 W/mm² (M2i's 2.5x power case, taken there as a realistic hotspot upper bound: `gates/m2/record/2026-12-02_m2i_x2.5`), the largest delay-factor gap is 0.93% (F2F, all power on the bottom
tier). That is about half the noise floor. Die size changes how hot the whole stack gets, not the gap between tiers.
Heat is a whole-die derate to sign off against, not something to optimise tier by tier.

| Stack | Die side (µm) | Rise per W/mm², bottom / upper (K), even split | Delay-factor gap at 5.5 W/mm², even / all on bottom | Upper tier at 5.5 W/mm² (C) |
|---|---|---|---|---|
| F2F | 52.352 | 7.55 / 6.63 | -0.46% / -0.93% | 61.5 |
| F2F | 200 | 7.76 / 6.83 | -0.47% / -0.93% | 62.6 |
| F2F | 800 | 8.53 / 7.60 | -0.47% / -0.93% | 66.8 |
| F2F | 3200 | 17.56 / 16.63 | -0.35% / -0.69% | 116.5 |
| M3D | 52.352 | 6.76 / 6.55 | -0.11% / -0.22% | 61.0 |
| M3D | 200 | 6.98 / 6.76 | -0.11% / -0.22% | 62.2 |
| M3D | 800 | 7.74 / 7.52 | -0.11% / -0.22% | 66.4 |
| M3D | 3200 | 16.78 / 16.56 | -0.08% / -0.16% | 116.1 |

Source: `record/2026-12-05_probe_v1/probe.json`, keys `stacks.<variant>_<side>.<split>`. The gap is upper minus
bottom, so a negative value means the upper tier is faster. With all power on the upper tier, the two tiers' rises
are equal to 0.01 K and the gap is 0. Every `exceeds_noise` is false.

## Method

`run_probe.sh` builds each stack with f2fet (`tools/f2fet`, the n16 G2 stack scaled to the die side, F2F or the
monolithic variant). It computes one PACT thermal operator R per stack in f2fet's pinned container (2 GB, 2 CPUs),
one at a time. `probe.py` applies R to uniform power at 1 W/mm² with three splits (even, all on the bottom tier,
all on the upper tier), scales to 0.5, 2 and 5.5 W/mm² over a 25 C ambient, and turns each tier's mean temperature
into a delay factor. Hashes of the scripts, operators and stacks: `record/2026-12-05_probe_v1/inputs.sha256`.
OpenTSense 547c2e3.

## Caveats

- Uniform power, not M2n's tpu maps tiled N x N as the task first planned. The densities cover the same range: 2
  W/mm² is Ibex's program power (C7d) and 5.5 W/mm² is its 2.5x case. A hotspot puts a larger gap under the cells beside it, but the gate's question is the tier mean.
  M2n's noise floor is also a whole-design figure.
- Above 150 C the delay curve is extended linearly. No row here exceeds 117 C.
- The thermal stack is the G2 package model scaled in plane only. The cooling coefficient and layer thicknesses are
  unchanged.

Consequence for a12: no heat term in the timing-aware partitioner (`../diffpart/`). The 3.2 mm rows show that a
large die needs a whole-die derate (about 9% at 116 C), which G4c already models.
