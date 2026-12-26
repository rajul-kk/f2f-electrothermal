# RQ7 generalisation gate: where does the margin-guided mapping keep its lead? (registration)

Protocol dated **14 December 2026**, written after the generalisation dry (`README.md`, "Does the win generalise?";
`record/2026-12-14_gen_dry/`). No gated run has started.

## Question

The RQ7 gate (`registration.md`, PASS 10 Dec) showed that on a 3.2 mm die of 4 x 4 cores per tier, with 20 programs
and 12 clock-gated cores at 300 K, the greedy swap search guided by the margin sensitivity z finds a mapping whose
certified runaway margin s* beats the best of 120 random mappings by 1% and the checkerboard rule by 5%, on held-out
windows. Does that hold, cell by cell, for two other job mixes, a hot ambient and a poorly cooled stack?

## Cells and bars (owner, 14 Dec 2026: picked "Original bars, per cell (Recommended)"; decision 41)

| Cell | Changes from the RQ7 gate | PASS needs, in each of w001, w002, w003 |
|---|---|---|
| busy32 / F2F, M3D | 20 programs + 12 more drawn from them (seed 11), no gated core | guided >= 1.01 x best certified random **and** guided >= 1.05 x checkerboard |
| half16 / F2F, M3D | 16 programs drawn (seed 11) + 16 gated cores | same |
| hot358 / F2F, M3D | the gate's mix at 358.15 K ambient | same |
| adverse / F2F | the gate's mix on F2F with BEOL k 1.0, BEOL twice as thick, hybrid-bond R 12 | same |

Each of the seven cells has its own verdict: PASS if it passes in all three windows, FAIL if any valid window fails,
**INVALID** if any window is invalid there. A window is invalid in a cell, as in the RQ7 gate, if more than 2 of the 4
greedy starts end without a certified mapping (after up to 3 tries each), fewer than 100 of the 120 random mappings
certify, or the checkerboard does not certify. "Guided" is the best certified search end. No overall verdict: the
question is which cells generalise.

## Seen before registration

The dry on training window w000 (`record/2026-12-14_gen_dry/`, keys `stacks.<stack>.random`, `rules`, `greedy`):

| Cell | Guided vs best random | Guided vs checkerboard | Random certified | Failed starts |
|---|---|---|---|---|
| busy32 F2F | +0.95% | +1.65% | 120 | 0 |
| busy32 M3D | +1.18% | +1.85% | 120 | 0 |
| half16 F2F | +4.73% | +4.85% | 115 | 0 |
| half16 M3D | +2.51% | +1.69% | 118 | 2 |
| hot358 F2F | +4.85% | +10.42% | 119 | 0 |
| hot358 M3D | +3.51% | +7.93% | 120 | 0 |
| adverse F2F | +19.67% | +78.62% | 118 | 0 |

Windows w001-w003 were used by the RQ7 gate with the base mix at 300 K; no margin has been computed on them for any
cell here. The mixes draw the same programs in every window (seed 11, sorted program names).

## What changed since the dry

Nothing in the computation: `gen_dry.py`, `array_map.py`, `pairing_sweep.py` and the adverse operator are the dry's
(pins below). New: `gen_evaluate.py` (the verdict; it reuses `evaluate.py`'s cell test) and `run_gen_gate.sh` (the
run). `test_gen_evaluate.py` checks that the w000 dry, relabelled as the three windows, gives the predicted verdicts.

## Noise floor

The computation is deterministic (seeded mappings, certified brackets at rtol 1e-4, about 7e-5 of s*). The search's
own spread is larger: the four greedy ends of one cell agreed within 0.95% (half16 F2F) and within 0.83% elsewhere (certified ends)
in the dry. half16 F2F's checkerboard gain (+4.85%) is within that spread of the 5% bar; every other dry cell is at
least 2.9 points from the 5% bar, the one that decides it (busy32 F2F is 0.05 points under the 1% bar as well).

## Prediction

hot358 F2F and M3D: PASS (probability about 0.8; M3D's +3.5% over best random at w000 is the smaller margin).
adverse F2F: PASS (0.9). busy32 F2F and M3D: FAIL (0.95; neither is near the 5% bar). half16 M3D: FAIL (0.9);
half16 F2F: FAIL (0.65; it sits on the 5% bar). The finding I expect: the guided mapping's lead holds when heat
removal or ambient is the limit, and needs idle cores in between the busy ones when it comes from the mix.

## Run plan and cost

`launch.py --pin <each file below> . rq7-gen-gate medium <GB> <min> <wait> gates/rq7/runs/gen_gate.log bash
gates/rq7/run_gen_gate.sh`, under one medium slot; `WORKERS` set at launch to fit free RAM (2 workers peaked at
2.35 GB in the dry; the result does not depend on the worker count). Four cases per window, 12 outputs
`runs/gen_gate/<case>_<window>.json` (a finished one is kept on resume), then `gen_evaluate.py` writes
`runs/gen_gate/result.json`. The dry took 7 h 19 min for one window at 2 workers: about 22 h at 2 workers, 9-10 h at
6. One run. If any cell is INVALID, the whole run may be repeated once with the same code into a fresh directory
(`... bash gates/rq7/run_gen_gate.sh gates/rq7/runs/gen_gate_r2`, its own `result.json`); the verdict of a cell that
was INVALID in the first run is then the repeat's, and every other cell keeps its first-run verdict.

## Amendment 1 (14 Dec 2026, before the run): the cases run on Kaggle CPU sessions

Why: on the laptop the run waited behind other projects' jobs for free RAM, about 22 h at 2 workers once started;
the owner said "yes" on 14 Dec to moving it to Kaggle CPU sessions after a parity check. Parity: the dry's busy32 w000 case rerun on Kaggle (4 workers, 1,156 s) matched the local record exactly: same map, operator and curve hashes, same random orders, zero relative difference in every certified s*, and the same greedy end points and step counts on both stacks (`record/2026-12-14_kaggle_parity/parity.md`).

What changes, and only this: the 12 cases run in three Kaggle CPU sessions, one per window (kernels
`rajulkabir/open3d-rq7-gate-w001-r1`, `-w002-r1`, `-w003-r1`; dataset `rajulkabir/open3d-rq7-bundle-v1`), through
`gates/rq7/kaggle_rq7.py run` (SHA-256 d59d3c785818662ceb976a24e12de8ac02e17df0214eae05b1fa4ed80d2735af) with
`run_gen_gate.sh`'s `gen_dry.py` arguments at 4 workers. Each notebook first checks every bundle file against
`bundle.sha256` and stops if one differs; that file lists `gen_dry.py`, `array_map.py`, `pairing_sweep.py`, the
three operators and the leakage curve with the hashes in the pins table. No case starts after 9 h of a session. The
outputs are downloaded to `runs/gen_gate/<case>_<window>.json` and `gen_evaluate.py` runs locally on them as before.
A session that ends early keeps its finished cases; its unfinished cases run in a new session of the same window
(`-r2`), as a local resume would. The repeat rule for INVALID cells is unchanged; a repeat runs as kernels
`rajulkabir/open3d-rq7-gate-w00N-rep1` into `runs/gen_gate_r2/`. Notebook SHA-256 (`run.ipynb`): w001
fc27e24d1b5426a3aa1b935ca56c91c26a8e556aa5a96c87673e333875df707a, w002
b0b53e199caf3b4ab6720cbc2791cb5095544dcf7ad4505b5841e1cee82505ff, w003
6c4b0dc38b6e1cd39ba995508d82bfa44c443bdc6c55834be2820a9d0cb3a8a0; dataset version 1, whose `bundle.sha256` has
SHA-256 1b30cd24543ff5ddc3d221a457ac98a3f133f51cc55fa1311e5b3b2445c1b657, the one the parity run checked.

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| gates/rq7/gen_dry.py | 539848f639addc3668c633f5251716092d770182413fe6a2d03bf2ca03f56a7f |
| gates/rq7/array_map.py | a4f4865e74478ed638fcf002ae6e0d6ab28e31af0d09f21fc39c018945f91288 |
| gates/rq7/pairing_sweep.py | 841397641670a22079c377503dab0e25b9dad6fd712189d0509d2a759c908635 |
| gates/rq7/evaluate.py | f77e4279eb69822d0a14f3e0ca088ed802273accfa63ba82447d51310e8f8a67 |
| gates/rq7/gen_evaluate.py | cb2a8ce65c60a8fb8ddda01e4e43626c4584cf5f71b9dad05bf511985781011a |
| gates/rq7/run_gen_gate.sh | 28e65efb7676868fd75ffcccae6bef8999200c357a54bddedeb2fec79baf8476 |
| tools/f2fet/_g4.py | 4540f80854c5dff077728f5d1dfb48bc427dfd1874f0dac7f8abac91890b6ec5 |
| tools/f2fet/_g4b.py | b3e352bab9d1298ca14f103c564db73b705038edcdde67b608ce6e669c4002fc |
| a12 operator op_f2f_3200, R | f9b86137f804ad30fb05597899257e75c460779df862bcf491b68ae5a784491c |
| a12 operator op_m3d_3200, R | 3a57a9221d1ac9dd868b9431b7a7d4c935e0f87e4a465bb9a005083c4a9c669b |
| adverse operator `runs/gen_dry/op_f2f_adverse`, R | 915d919763188f4a11ef92eab01dfbe0c9682d35e67f786ea10044a41e96f66f |
| G92e ASAP7 leakage curve | 383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919 |

Each output records its operators' and leakage curve's hashes (`stacks.<stack>.operator_sha256`,
`leak_curve_sha256`). `run_gen_gate.sh` checks the leakage curve's hash before the first case (the curve lives
outside this repo, so the launcher cannot pin it); `gen_evaluate.py` does not check the operator hashes, so the
README's claim check compares them with this table.

Lints checked: A11 (detached, under a slot), A14 (new output folder beside the dry's), A16 and A17 (one output per
case and window, finished ones kept), A25 (README numbers will cite `result.json`), A26 (held-out windows not run on
these cells before registration), A31 (deterministic computation; the floor is the search spread, stated above).
