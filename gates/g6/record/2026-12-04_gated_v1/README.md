# G6 gated run v1 (4 Dec 2026): PASS

**With OpenFOAM's per-tile cooling coefficient map, 3D-ICE, PACT and HotSpot put the die peak temperature rise
within 0.18% of a conjugate OpenFOAM solution on all 17 registered windows, closing at least 98.3% of the
uniform-coefficient gap (10.4-17.5%).** Bar: decision 9 as read in decision 27, `gates/g6/registration.md`. Verdict
from `result.json` (pinned `gates/g6/ref/evaluate.py`, sha in `PINS.sha256`).

## Verdict

| Check | Value | Limit | Source |
|---|---|---|---|
| Worst e_map, any solver and window | 0.184% (`default`) | <= 5% | `result.json` `max_e_map` |
| Worst closure where e_uni > 5% | 98.27% (`default`) | >= 80% | `result.json` `windows` |
| Uniform-h baseline e_uni | 10.35-17.54% | VOID only if <= 5% everywhere | `max_e_uni` 17.54% |
| Conduction parity | +0.15% / +0.23% / +0.17% (ice / pact / hotspot) | 1% | `validity.parity_rel` |
| Flow model (second order, limited) | dT_OF +0.22%, e_map moved 0.005 pp | 1 pp | `validity.flow_*` |
| Mesh (2x columns) | e_map / e_uni moved at most 0.63 pp; dT_OF +1.82% (reported) | 1 pp (amended) | `validity.mesh_*` |
| Solver agreement | at most 0.160 K = 0.26% of dT_OF (`default`); 0.03-0.06% elsewhere | 0.5% (amended) | `windows.*.map_spread_K` |

## Per window (three solvers each; `result.json` `windows`)

| Window | OpenFOAM rise K | e_uni | worst e_map | worst closure |
|---|---|---|---|---|
| matmult-int w000-w003 | 28.215-28.229 | 16.43-16.52% | 0.069% | 99.58% |
| md5sum w000-w003 | 27.729-28.119 | 16.47-17.54% | 0.067% | 99.60% |
| nsichneu w000-w003 | 28.389-28.457 | 16.42-16.51% | 0.068% | 99.59% |
| qrduino w000-w003 | 28.212-28.319 | 16.52-16.79% | 0.064% | 99.61% |
| default | 60.818 | 10.35-10.63% | 0.184% | 98.27% |

## How it ran

`gates/g6/ref/run_gated.sh` under a medium slot (`gated.log`): the 17 windows as frozen-flow restarts of
`runs/ref_full_v1` (all rc 0, about 1,000 s and 0.30 GB each), then the solvers on each. Its last stage stopped with
INVALID (`result.invalid-runner-check.json`): the script's mesh check read `ref-dry.log`'s line `full_v3 rc=1`, which
the dry chain wrote before the mesh run was re-posted under the amended rule (its `ref.json` is ok). The flow check had
already been moved to the evaluator's `ref.json` check; the mesh check had not. No window was re-run: the two
remaining commands of the script (solvers on the three validity runs, then `evaluate.py verdict`) were run by hand
with the pinned files unchanged (`PINS.sha256` verified), logged in `gated-resume.log`.

## Caveats

- The registration was amended four times before the gated run, all under decision 29's delegation, not the owner:
  solver agreement relative (0.5%), flow model with a limited scheme, residuals waived on the validity re-solves, and
  the mesh rule changed to the errors after the dry mesh run missed the 1% dT_OF limit. **Under the mesh rule as
  first registered the gate is INVALID** (dT_OF +1.82% on the 2x mesh). The owner accepted the amended mesh rule on 4 Dec
  (decision 30: "the amend is fine").
- OpenFOAM's absolute die rise is mesh-uncertain by about 2%; the solvers match each mesh's own reference to within
  0.7% (`runs/eval_validity_dry`).
- One cooler (30 x 30 mm plate-fin sink, 2 m/s, kOmegaSST), one die size (5 mm), 10 W per window; the second-order
  and finer-mesh flows do not settle to steady residuals, though temperature and h_eff do.
- `default` gives the same OpenFOAM rise as the dry training window (60.818 K): the unit is the same in both power
  sets.
