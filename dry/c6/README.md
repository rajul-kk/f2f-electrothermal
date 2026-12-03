# c6: backside vs frontside heat path and runaway margin (dry study, no bars)

Question, stacks and checks: `DESIGN.md` (with Amendment 1, 20 Nov 2026). Code: `c6.py` (CLI over OpenTSense's
`stack`, `thermal.response`, `electrothermal`, `runaway`), run by `run_c6.sh`; tests in `test_c6.py`.

This is a dry study: it sets no bars and claims no verdict, and it is PACT only (no second solver).

## Records

| Record | Status | Why |
|---|---|---|
| `record/2026-11-19_c6_v1/` | stopped by hand, not used | `run.log` ends `rc=137 after 480 s`: two stacks and five of the third stack's six cases finished, with no `c6.json` (the lesson is in A17) |
| `record/2026-11-19_c6_v2/` | complete, not used for a verdict | `summary.md` check c: 86 of 90 margins; four svt searches stopped on `LinAlgError` in OpenTSense's rho after a Newton step into leakage overflow (Amendment 1) |
| `record/2026-11-20_c6_v3/` | **the result** | rho fixed in OpenTSense, package archived in the record; `run.log` ends `docker rc=0 after 3579 s` and `rc=0`; checks a-d pass |

## Result (from `record/2026-11-20_c6_v3/README.md` and its `summary.md`)

Backside / frontside ratios at the same BEOL conductivity, workload and Vt, over all 12 backside stacks and three Vts:

| | Uniform | Hotspot |
|---|---|---|
| Peak rise per W, no leakage | 1.085 to 1.366 x | 1.504 to 2.895 x |
| Runaway margin s_crit | 0.568 to 0.881 x | 0.497 to 0.880 x |

The backside stacks run hotter and lose runaway margin in every case. The BEOL conductivity sets most of the
spread, and under the hotspot the backside PDN's conductivity matters too (record README, svt rows).

Check b passes at its limit (0.004998 K against 0.005 K, half of PACT's 0.01 K output step), so it cannot resolve
differences below PACT's rounding. Limits from `DESIGN.md`: one VDD, TT only, cell-mean leakage, isotropic BEOL and
BSPDN layers, adiabatic bottom face.

Cost: 3,579 s of Docker wall time for 15 stacks, about 240 s per stack (`DESIGN.md` estimated minutes; A10).
