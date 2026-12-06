# M2b route diagnosis: replay of m2b-v1-r1's global-route stop (diagnostic, no verdict)

Kaggle kernel `open3d-m2b-grt-replay-r1` v2, CPU, run 27 Nov 2026 06:01-08:34 UTC, script
[`run_grt_replay.sh`](../../m2b/diag/run_grt_replay.sh). It rebuilt M2b's setup (S1 build, the S8 direct-view patch, the
1.10 upper Liberty), restored m2b-v1-r1's own `flow_results.tgz` (sha256 `4479d110...`) and restarted Pin-3D's launcher
at `ord-route` twice. The M2b v1 verdict stays INVALID; nothing below is a verdict or a recovery figure.

## Result

| Read (fixed before the run) | Outcome | Source |
|---|---|---|
| A: parity with m2b-v1-r1 | Yes. Stopped at `5_1_grt` with GRT-0116 after 1217 violating endpoints and 67 resized / 42 inserted / 10 cloned; the bottom tier never started | [steps.log](steps.log) line "replay A: parity"; phase A `5_1_grt.log` lines 458, 1125-1128, 1191 |
| B: `-allow_congestion` accepted on `-end_incremental` by the pinned build | Yes. The same call gives `[WARNING GRT-0115]` instead of the error; the build's `global_route` proc sets `allow_congestion` before the incremental branch | phase B `5_1_grt.log` line 1191; `phase_b_patch.txt` |
| B: where the overflow is (gcells, layers) | **Not found.** No `congestion*.rpt` was written in either phase, and the incremental route prints no layer table | `find` over the download: no file; phase B `5_1_grt.log` 1190-1191 |
| B: does detailed routing clear it | It completes; whether the global overflow was cleared is not measured. `5_2_route` ends with 52 violations (49 hb_layer cut spacing, 2 M3 metal spacing, 1 M2 short) and 0 antenna violations; G1b r1 ended with 99 (all hb_layer cut spacing) | phase B `5_2_route.log` lines 1667-1671, 1756-1757; `5_route_drc.rpt` of both runs |
| B: the flow's own final timing | WNS -140.99 ps, TNS -61,184.36 ps, `period_min` 1340.99 ps, 1152 failing endpoints. G1b r1: -10.93, -162.89, 1210.93 ps, 44 | [phase_b_final_summary.txt](phase_b_final_summary.txt); phase B `6_report.log` lines 81-83; G1b r1 (`gates/g1/runs/g1-v1-r1`) `6_report.log` and `final_summary.txt` |

Phase B's `5_1_grt.log` equals phase A's up to line 1189, apart from run times, one detailed-router memory line
(269) and the flag text on the earlier upper `repair_design` incremental route (line 444, which raised no congestion
in either phase). The build is S1:
the OpenROAD binary is sha256 `5dacbf47...` (`build_identity.txt`). Phase A took 1,030 s, phase B 7,306 s, and peak
machine memory was 22,871 MiB (`steps.log`).

## What this establishes

- GRT-0116 is the incremental global router's own congestion check after the upper tier's timing repair. It did not
  mark a layout that cannot be routed: with the flag, detailed routing finished with fewer violations than G1b, and
  the only non-cut violations were 3 on M2/M3.
- The flag is more than an error-to-warning switch. In the pinned OpenROAD source (`OpenROAD-Research` 305d3ba2,
  `src/grt/src/GlobalRouter.cpp`), `-allow_congestion` also skips the incremental route's overflow-recovery loop
  (line 5953: it reroutes the nets crossing the congested area up to 30 times, then legalises placement). It also
  changes how congested guides are saved (line 2773). So the flag can change routing decisions beyond bypassing the
  check; its actual contribution here, and whether it would change G1b's unscaled flow, are **not measured**.
- A congested starting route is ruled out: both runs' first global routes show 0 overflow at about 16.5% use.
  M2b did fewer repair operations at this step than G1b (222 resized, 114 inserted, 37 cloned;
  `gates/g1/runs/g1-v1-r1` `5_1_grt.log` lines 953-956). The aggregate counts don't control for which cells and
  nets were touched, so the repairs' share in the congestion is unknown.
- After the upper tier the bottom tier's incremental routes also warn (phase B lines 1346, 2715). That these are the
  upper tier's overflow carried forward rather than new overflow is **unverified**.
- The flow's own timing with the 1.10 upper Liberty is 130.06 ps (10.7%) above G1b's `period_min` at the flow's
  corner. This is a modified flow (one relaxed check) and one run, so it is not M2b's recovery figure. It is also not
  comparable to M2a's 1574.83 ps base, which was measured at another corner.

## Open

- Where the overflow sits. The two ways to find it are reading the route markers from phase B's `5_1_grt.odb`, if
  this build saves them in the database (unverified), or a new replay with a verbose incremental route. The ODB is
  in the download (`flow_results.tgz`, sha256 `2e2001ed...`).
- Whether to run M2b v2 with `-allow_congestion` on the incremental routes. That changes the protocol and needs a
  new registration and the owner's approval (see [the v1 record](../2026-11-27_m2b_v1/README.md)).

## Hashes of the download (gitignored, `gates/m2/m2b/runs/m2b-grt-replay-r1/`)

| File | SHA-256 |
|---|---|
| `flow_results.tgz` (phase B results) | `2e2001ed40de4175f9dbba6db917486b203d224572e9f227af5700b17acf64c8` |
| `record/phase_a/logs/5_1_grt.log` | `44f51eeb6c9db6b4391e69defcc73c988d0f260fd7f73b55e3c1c8c9dd87ef34` |
| `record/phase_b/logs/5_1_grt.log` | `d255a5301942fada02ef37262ffdcc5341dd0ef0f795c2768d764096d5305d40` |
| `record/phase_b/logs/5_2_route.log` | `7f478733a30d5a84817aa92b25fdfecd88e0e7c0956d0526a07e1723cf5a6506` |
| `record/phase_b/reports/5_route_drc.rpt` | `4d19ddc0aff3086937cfe9f011325ae4cf373849f89c9e69101954c308fa780b` |
| `record/phase_b/logs/6_report.log` | `ab9200c553eedc291cbda6cd4078cfce5157178af1f92b8177d98f20a378af2d` |
