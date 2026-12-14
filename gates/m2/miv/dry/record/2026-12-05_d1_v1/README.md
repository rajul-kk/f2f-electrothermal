# MIV D1 (dry, no bar): Pin-3D's Ibex flow on an F2F view against a monolithic 3D (M3D) view, runs r1 and r2

**The M3D view runs Pin-3D's flow to the end: with the upper tier 1.10x slower and the partition swapped (arm
`m3d_slow`, M2g's orientation), Ibex routes with 1 DRC marker (a short on M2, 0 on `hb_layer`) and a minimum period
of 1232.82 ps, against 1236.65 ps and 99 `hb_layer` markers for the F2F view with no slow tier. The plain M3D arm
(`m3d`, no slow tier) stopped in global routing (congestion after the upper-tier timing repair), so the one clean
F2F/M3D pair is still missing.** All numbers: `summary_r2.json` (`gates/m2/miv/dry/summarize.py` on
`runs/miv-d1-v1-r2`).

## Arms (r2, `rajulkabir/open3d-miv-d1-v1-r2`, runner `run_d1.sh` sha c0a32562)

| Arm | Tech view | Upper tier | Status | Min period ps | WNS ps | TNS ps | DRC markers (hb_layer) | Inter-tier cuts | Cross-tier nets | Wire um | Peak RAM MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|
| f2f | S8's F2F view (`_add` LEF, sha 81f54ec5) | as bottom | ok | 1236.65 | -36.65 | -5,937.28 | 99 (99) | 399 bond | 638 | 93,171.54 | 14,047 |
| m3d | M3D view (sha a951ab03) | as bottom | stopped, rc 3 | - | - | - | - | - | - | - | 20,345 |
| m3d_slow | M3D view | 1.10x slower, partition swapped | ok | 1232.82 | -32.82 | -4,840.37 | 1 (0) | 2,077 MIV | 631 | 93,604.54 | 17,818 |

Timing is the flow's own final report with parasitics estimated from global routing (OpenRCX off in every arm); core
area 2,317.55 um^2 in both finished arms. The F2F arm equals r1's F2F arm on every metric (`summary_r1.json`), so
the flow is repeatable across sessions.

## The M3D view (`gates/m2/miv/m3d_view.py`)

The upper tier stacks face-up on an MIV cut (`hb_layer`, 32 nm, 100 nm pitch) that lands on M6 below and M1_m above.
M7 and V6 are dropped: OpenROAD's global router refuses adjacent routing layers with one preferred direction
(GRT-0126), and M7 and M1_m are both vertical. That stopped both M3D arms of r1 in upper-tier placement
(`runs/miv-d1-v1-r1`). The view is checked by replaying the router's direction check (`test_m3d_view.py`).

## Why `m3d` stopped

Global routing's first pass had no overflow (`m3d_grt_first_pass.txt`: total usage 22.0%, overflow 0 on every
layer). After the timing repair on the upper tier, the incremental reroute ended with GRT-0116, "Global routing
finished with congestion" (`m3d_grt_error.txt`, `5_1_grt.log:1052`), after 2,947 s of flow stages. The flow keeps no
congestion report, so where it congested is not known. The same view routed in `m3d_slow`, so this is not a view
error; the swapped partition and slower upper tier gave a different placement and repair.

## Reading

- The M3D view is usable in Pin-3D's flow without other changes (`m3d_slow`).
- MIVs at 100 nm pitch give 5.2x the inter-tier cuts of the 1 um bond pitch (2,077 against 399) for about the same
  number of cross-tier nets (631 against 638), and none of the 99 bond-spacing markers.
- `m3d_slow` and `f2f` differ in three things at once (bond type and pitch, layer stack: no M7 and no `_add` layers,
  and the slow swapped upper tier), so its 3.83 ps shorter period is not an effect of the MIV.

## Caveats

- One run per arm; Ibex only; parasitics from global routing, not extraction.
- The F2F arm keeps S8's routing layers (M7 and the `_add` layers, top M3_add); the M3D arms stop at M6 on the bottom
  and M6_m on top.
- MIV resistance and cut rules are the F2F bond's except width and pitch (`gates/m2/miv/draft.md`).

## Files

`summary_r1.json`, `summary_r2.json`, `m3d_slow_5_route_drc.rpt` (the one marker), `m3d_grt_first_pass.txt`,
`m3d_grt_error.txt`; `files.sha256` pins them and the runner, view and summarizer.
