# RQ7 array gate: does the margin-guided mapping beat random mappings and the checkerboard on held-out windows? (registration)

Protocol dated **9 December 2026**, written after the core-array dry (`README.md`, "Core array";
`record/2026-12-06_array_gated/`). No gated run has started.

## Question

On a 3.2 mm die of 4 x 4 cores per tier (the a12 probe operators, F2F and M3D), 32 jobs (the 20 G3 programs plus 12
clock-gated cores) with total power fixed: does the greedy swap search guided by the margin sensitivity z (RQ6) find
a mapping whose certified runaway margin s* beats the best of 120 random mappings by 1% and the checkerboard rule by
5%, on program windows the method was not developed on?

## Bars (owner, 7 Dec 2026: "go with you bars")

| Cell | PASS needs |
|---|---|
| each of w001, w002, w003 on F2F and on M3D (six cells) | guided >= 1.01 x best certified random **and** guided >= 1.05 x checkerboard |

Verdict PASS if every cell passes, FAIL if any valid cell fails. **INVALID** if in any cell more than 2 of the 4
greedy starts end without a certified mapping (after up to 3 tries each, below), fewer than 100 of the 120 random
mappings certify, or the checkerboard does not certify. "Guided" is the best certified search end in that cell.

## Seen before registration

- The dry on window w000 (`record/2026-12-06_array_gated/array_gated_3200.json`): guided ends 37.7 (F2F) and 39.3
  (M3D) against best random 36.2 and 38.2 (+4.3%, +2.9%) and checkerboard 34.4 and 36.6 (+9.8%, +7.5%); 118 and 113
  random mappings certified; 5 of 16 starts over both sizes stopped on an unsettled probe.
- Windows w001-w003 were loaded once to check they exist for all 20 programs (total program power 110.5, 112.8 and
  108.9 mW against 114.5 mW in w000, unscaled). No margin has been computed on them.

## What changed since the dry (all before any held-out margin)

`array_map.py`: a window argument; the attempt cap from 40 to 200 (`GREEDY_STEPS`); each search end records why it
stopped (`no_gain`, `cap`, `start_error`); a start that stops at its first boundary on an unsettled probe is replaced
by a spare random mapping (seed 8, its own stream, so the 120 seed-7 random mappings are unchanged), up to 3 tries.
`pairing_sweep.py`: `core_maps(window)` and a repo-relative G3 path (the absolute one broke when the repo moved).
New: `evaluate.py` (the verdict), `run_gate.sh` (the run).

## Noise floor

The computation is deterministic (seeded mappings; certified brackets: random mappings and the checkerboard at rtol
1e-4, bracket width about 7e-5 of s*; guided search at rtol 1e-5 through `dp.boundary`, about 9e-6). The bars (1% and
5%) are more than 100 times the wider bracket. The w000 dry is one draw of the program set; the
held-out windows test whether its gains carry to other activity.

## Prediction

PASS on F2F in all three windows. M3D is the risk: at w000 its gain over the best random was +2.9%, the smaller of
the two 3.2 mm gains, and the windows differ by up to 5% in total power. I expect PASS overall with
probability about 0.7, and the checkerboard bar to hold everywhere.

## Run plan and cost

`with_slot.sh <repo> rq7-gate medium 1.5 600 240 gates/rq7/runs/gate.log bash gates/rq7/run_gate.sh`: three windows in
turn, 6 worker processes, outputs `runs/gate/array_<window>.json` (a finished window is skipped on resume), then
`evaluate.py` writes `runs/gate/result.json`. The 3.2 mm part of the dry took 1 h 50 min with the 40-attempt cap; with
200 attempts, estimate 2-4 h per window, 6-12 h in all. One run; INVALID may be replaced once with the same code,
into a fresh directory and log (`... runs/gate_r2.log bash gates/rq7/run_gate.sh gates/rq7/runs/gate_r2`).

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| gates/rq7/array_map.py | a4f4865e74478ed638fcf002ae6e0d6ab28e31af0d09f21fc39c018945f91288 |
| gates/rq7/evaluate.py | f77e4279eb69822d0a14f3e0ca088ed802273accfa63ba82447d51310e8f8a67 |
| gates/rq7/pairing_sweep.py | 841397641670a22079c377503dab0e25b9dad6fd712189d0509d2a759c908635 |
| gates/rq7/run_gate.sh | 8fe53144be27aadd95fc2dc8cc74ab4f4d99ba3663b28dc7aef2ed86df8e2ca9 |
| tools/f2fet/_g4.py | 4540f80854c5dff077728f5d1dfb48bc427dfd1874f0dac7f8abac91890b6ec5 |
| tools/f2fet/_g4b.py | b3e352bab9d1298ca14f103c564db73b705038edcdde67b608ce6e669c4002fc |
| a12 operator op_f2f_3200, R | f9b86137f804ad30fb05597899257e75c460779df862bcf491b68ae5a784491c |
| a12 operator op_m3d_3200, R | 3a57a9221d1ac9dd868b9431b7a7d4c935e0f87e4a465bb9a005083c4a9c669b |
| G92e ASAP7 leakage curve | 383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919 |

The G3 power manifests are pinned inside `pairing_sweep.py` (`SOURCES`) and checked on every load.

Lints checked: A11 (detached, under a slot), A14 (outputs beside the dry's, new folder), A16 and A17 (one output per
window, finished windows skipped), A25 (README numbers will cite `result.json`), A26 (held-out maps loaded before
registration), A31 (deterministic run; the floor is the bracket width).
