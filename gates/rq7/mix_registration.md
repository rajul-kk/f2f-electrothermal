# RQ7 mixed-array gate: does the margin-guided mapping keep a large lead when core power is spread? (registration)

Protocol dated **16 December 2026**, written after the mixed-array dry (`README.md`, "Mixed cores: tpu and Ibex in
one array"; `record/2026-12-14_tpu_mix/tpu6.json`). No gated run has started.

## Question

The RQ7 gate and the generalisation gate showed that the greedy swap search guided by the margin sensitivity z beats
random mappings and hand rules, by little where every core draws about the same power (busy32: +1%) and by more where
heat removal or ambient is the limit. When the cores themselves differ in power (tpu cores at 7.2-11.6 mW beside Ibex
cores at 5.1-6.5 mW, a 2.3 to 1 spread), is the lead large, on held-out windows?

## Cells and bar (delegated review, 16 Dec 2026; decision 42)

The owner delegated this decision (16 Dec 2026: "complete these ambitions as a wave and for any new decisions take
yours and [the second reviewer's] opinion and do not ask me for a decision"). **Bar set by delegated review, not by the owner.** Two
reviewers proposed blind from the dry numbers and noise floor below: reviewer A +3% over the best random and +10% over the
checkerboard (`runs/mix_gate_bar_a.md`, written before reviewer B's reply); reviewer B +5% and +10%.
Rule: equal or within the noise floor, that bar; otherwise the stricter. The checkerboard thresholds are equal; the
random thresholds differ by 2 points, more than the search spread (0.89%), so the stricter, +5%, applies.

| Cell | Setup | PASS needs, in each of w001, w002, w003 |
|---|---|---|
| tpu6 / F2F, tpu6 / M3D | `tpu_mix.py`: 14 Ibex programs (seed 11), tpu W1-W3 twice each, 12 gated cores; 4 x 4 cores per tier, 3.2 mm die, 300 K | guided >= 1.05 x best certified random **and** guided >= 1.10 x checkerboard |

One verdict over the six (window, stack) results: PASS if all six pass, FAIL if any valid one fails, **INVALID** if
any is invalid. A result is invalid, as in the RQ7 gate, if more than 2 of the 4 greedy starts end without a
certified mapping (after up to 3 tries each), fewer than 100 of the 120 random mappings certify, or the checkerboard
does not certify. "Guided" is the best certified search end. Held out are the Ibex windows w001-w003; the tpu cores
use their own program windows W1-W3 in every window, as in the dry.

## Seen before registration

The dry on training window w000 (`record/2026-12-14_tpu_mix/tpu6.json`, keys `stacks.<stack>.random`, `rules`,
`greedy`): F2F guided 25.45, best random 23.68 (+7.48%), checkerboard 21.06 (+20.87%), 120 random certified, no failed
start; M3D guided 26.35, best random 24.95 (+5.58%), checkerboard 23.14 (+13.88%), 118 certified. No mixed-array margin
has been computed on w001-w003. Those windows were used by the RQ7 gate and the generalisation gate for Ibex-only
arrays.

## What changed since the dry

Nothing in the computation: `tpu_mix.py`, `array_map.py`, `pairing_sweep.py`, the operators and the tpu power maps are
the dry's (pins below). New: `mix_evaluate.py` (the verdict: `evaluate.py`'s cell test with this gate's two
thresholds, set only when it runs as a script) and `test_mix_evaluate.py` (through the script: the w000 dry relabelled
as the three windows passes; with the best random mapping 1% higher, or the checkerboard 5% higher, M3D fails and F2F
passes; importing it leaves `evaluate.py`'s bars at 1% and 5%).

## Noise floor

Deterministic computation: seeded mappings, certified brackets at rtol 1e-4 (about 7e-5 of s*). The search's own
spread is larger: the four greedy ends agreed within 0.59% (F2F) and 0.89% (M3D) on w000. M3D's dry gain over the best
random (+5.58%) is 0.58 points above the +5% bar, within that spread; every other dry margin is at least 2.4 points
from its bar.

## Prediction

Reviewer A: F2F passes in every window (probability 0.8); M3D is the risk on the random bar; overall PASS with probability
about 0.45. Reviewer B (blind): PASS, 0.6, M3D against the best random the main risk.

## Run plan and cost

Kaggle CPU sessions through `gates/rq7/kaggle_rq7.py run` (4 workers, one BLAS thread per worker), dataset
`rajulkabir/open3d-rq7-bundle-v2` at the version whose `bundle.sha256` has SHA-256
c2f7cbb14d1f4ba57ac6f4ba2e5b2bb25932e13f9c3b479dc942982b1441524b. Each notebook first checks every bundle file against
`bundle.sha256` and stops if one differs. Session A (`rajulkabir/open3d-rq7-mix-a-r1`, notebook SHA-256
f0c2a3893417dfe303b7df62211a0ec462ee681d534030dd3c82a9559193615f): w000, then w001. Session B
(`rajulkabir/open3d-rq7-mix-b-r1`, 0113cce9da7278a454cc08b93ab3cb4ed6e025b4bab61ad2e22d48368b897662): w002, then
w003. The dry took 2 h 13 min per window locally; about 4-5 h per session.

**Parity first:** session A's w000 output must match `record/2026-12-14_tpu_mix/tpu6.json`: the same map, operator and
leakage-curve hashes, the same random orders, the same set of certified random mappings and the same greedy starts
certified, on both stacks, and every certified random, rule and greedy-end s* (`greedy[*].s_last`) within
relative 1e-4 of the dry's (the brackets' rtol; the generalisation gate saw a rounding difference
of that size on an AMD host). If it does not, the run
is INVALID and no window is evaluated. The parity case is not part of the verdict.

No case starts after 9 h of a session. A session that ends early keeps its finished cases; its unfinished cases run in
a new session (`-r2`) with the same cases. Outputs are downloaded to `runs/mix_gate/tpu6_<window>.json`;
`mix_evaluate.py` runs locally on the three held-out ones and writes `runs/mix_gate/result.json`. One run. If the
verdict is INVALID, the run may be repeated once with the same code into `runs/mix_gate_r2/` (kernels `-rep1`); a
valid FAIL is never rerun.

## Pins (SHA-256 of the LF bytes)

| File | SHA-256 |
|---|---|
| gates/rq7/tpu_mix.py | 433c4d45e211e3205a4935f41dc1d0f21ef5de3c9a7db49a7bec8703f1f64de1 |
| gates/rq7/array_map.py | a4f4865e74478ed638fcf002ae6e0d6ab28e31af0d09f21fc39c018945f91288 |
| gates/rq7/pairing_sweep.py | 841397641670a22079c377503dab0e25b9dad6fd712189d0509d2a759c908635 |
| gates/rq7/gen_dry.py (tpu_mix's mix seed) | 539848f639addc3668c633f5251716092d770182413fe6a2d03bf2ca03f56a7f |
| gates/rq7/evaluate.py | f77e4279eb69822d0a14f3e0ca088ed802273accfa63ba82447d51310e8f8a67 |
| gates/rq7/mix_evaluate.py | fd9bd0497d734edd3e326e2aaec8057fb53a429683bdba5e01bea2ccf6e2df8a |
| gates/rq7/kaggle_rq7.py | 09fa26c1ec1b16cf1051dedd9e5b47ff76c90bce9e2a50cb7fc606901f3b8d53 |
| tools/f2fet/_g4.py | 4540f80854c5dff077728f5d1dfb48bc427dfd1874f0dac7f8abac91890b6ec5 |
| tools/f2fet/_g4b.py | b3e352bab9d1298ca14f103c564db73b705038edcdde67b608ce6e669c4002fc |
| tools/f2fet/margin.py | 35884a4a3a591fe6e45c2ff0e34088eb81e447ed6a176e78bafdeac3a25a0399 |
| a12 operator op_f2f_3200, R | f9b86137f804ad30fb05597899257e75c460779df862bcf491b68ae5a784491c |
| a12 operator op_m3d_3200, R | 3a57a9221d1ac9dd868b9431b7a7d4c935e0f87e4a465bb9a005083c4a9c669b |
| G92e ASAP7 leakage curve | 383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919 |
| tpu power W1 / W2 / W3 (`power_sha256`) | 35a49f5e277b7c3fa89d5a5690962ee065b87c0e3e8888f646f66e8b2ccfbbc2 / 851939648d177e3cf9d8c875a081f96b870e77c614500e49b26c41fe9c0fe513 / 5eca26360d5952ee155c609c044860358246dabf0bacbc579f97bf07becb7676 |

Each output records its operators', leakage curve's and maps' hashes (`stacks.<stack>.operator_sha256`,
`leak_curve_sha256`, `maps_sha256`); the README's claim check compares them with this table.

Lints checked: A11 (remote sessions, detached), A14 (new output folder), A16 and A17 (one output per window, finished
ones kept), A18 (Kaggle parity case first), A25 (README numbers will cite `result.json`), A26 (held-out windows not
run on this mix before registration), A31 (deterministic computation; the floor is the search spread, stated above).
