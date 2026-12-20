# MIV D1 (dry, no bar): Pin-3D's Ibex flow on an F2F view against a monolithic 3D (M3D) view, runs r1 to r3

**Both clean pairs now exist. With the upper tier 1.10x slower and the partition swapped, the M3D view gives a 2.85 ps
(0.23%) shorter minimum period than the F2F view (1232.82 against 1235.67 ps), 1 DRC marker against 140, and 5.5x the
inter-tier cuts (2,077 MIVs against 376 bonds). With no slow tier, the M3D view is 8.13 ps (0.66%) slower (1244.78
against 1236.65 ps), but that arm only finished because r3 let global-routing congestion through. So the MIV removes
the bond-spacing DRC markers in both pairs, while its timing effect changes sign between them and is under 1%.** All
numbers: `summary_r2.json` and `summary_r3.json` (`gates/m2/miv/dry/summarize.py` on `runs/miv-d1-v1-r2` and `-r3`).

## Pairs

Each pair differs only in the stack (tech view, bond or MIV, routing layers); the flow, design, seed partition and
clock are the same. The F2F arm gave identical numbers in r1 and r2 (`summary_r1.json`), so the flow is repeatable
across sessions and the pairs can span runs.

| Pair | Arm (run) | Tech view | Min period ps | WNS ps | TNS ps | DRC markers (hb_layer) | Inter-tier cuts | Cross-tier nets | Wire um | Peak RAM MiB |
|---|---|---|---|---|---|---|---|---|---|---|
| slow upper tier | f2f_slow (r3) | F2F (`_add` LEF, sha 81f54ec5) | 1235.67 | -35.67 | -5,718.96 | 140 (136) | 376 bond | 631 | 92,233.24 | 24,751 |
| slow upper tier | m3d_slow (r2) | M3D (sha a951ab03) | 1232.82 | -32.82 | -4,840.37 | 1 (0) | 2,077 MIV | 631 | 93,604.54 | 17,818 |
| no slow tier | f2f (r2) | F2F | 1236.65 | -36.65 | -5,937.28 | 99 (99) | 399 bond | 638 | 93,171.54 | 14,047 |
| no slow tier | m3d (r3) | M3D | 1244.78 | -44.78 | -8,783.48 | 1 (0) | 1,691 MIV | 640 | 92,828.60 | 24,767 |

"Slow upper tier": upper-tier libraries 1.10x slower and the partition swapped (M2g's orientation). Timing is the
flow's own final report with parasitics estimated from global routing (OpenRCX off in every arm); core area
2,317.55 um^2 in every finished arm. r3's two arms peak at about 24.2 GiB against r2's 13.7 to 17.4 GiB; the cause was
not checked.

| Change from F2F to M3D | Slow upper tier | No slow tier |
|---|---|---|
| Min period | -2.85 ps (-0.23%) | +8.13 ps (+0.66%) |
| TNS | +878.59 ps (15% less negative) | -2,846.20 ps (48% more negative) |
| Wire length | +1.49% | -0.37% |
| Inter-tier cuts | 5.5x | 4.2x |
| DRC markers | 140 to 1 | 99 to 1 |

## Runs

| Run | Kaggle | Runner `run_d1.sh` | Arms | Outcome |
|---|---|---|---|---|
| r1 | `rajulkabir/open3d-miv-d1-v1-r1` | 0778b070 | f2f, m3d, m3d_slow | f2f ok; both M3D arms stopped in upper-tier placement (GRT-0126, below) |
| r2 | `rajulkabir/open3d-miv-d1-v1-r2` | c0a32562 | m3d, m3d_slow, f2f | m3d stopped in global routing (GRT-0116); m3d_slow and f2f ok |
| r3 | `rajulkabir/open3d-miv-d1-v1-r3` | e3c322e0 | f2f_slow, m3d | both ok; m3d with `-allow_congestion` |

## The M3D view (`gates/m2/miv/m3d_view.py`)

The upper tier stacks face-up on an MIV cut (`hb_layer`, 32 nm, 100 nm pitch) that lands on M6 below and M1_m above.
M7 and V6 are dropped: OpenROAD's global router refuses adjacent routing layers with one preferred direction
(GRT-0126), and M7 and M1_m are both vertical. That stopped both M3D arms of r1 in upper-tier placement
(`runs/miv-d1-v1-r1`). The view is checked by replaying the router's direction check (`test_m3d_view.py`).

## Why r2's `m3d` stopped, and what r3 changed

In r2, global routing's first pass had no overflow (`m3d_grt_first_pass.txt`: total usage 22.0%, overflow 0 on every
layer). After the timing repair on the upper tier, the incremental reroute ended with GRT-0116, "Global routing
finished with congestion" (`m3d_grt_error.txt`, `5_1_grt.log:1052`). r3 runs that arm with `global_route
-allow_congestion`, so the same state warns (GRT-0115, three times in r3's `5_1_grt.log`) and the flow goes on to
detailed routing, which ends with 1 marker (`m3d_5_route_drc.rpt`: metal spacing on M1_m). The flag also skips the
router's overflow recovery, so only that arm uses it; `f2f_slow` runs without it, as r2's `m3d_slow` did.

## Reading

- The M3D view routes in Pin-3D's flow: as is with the slow upper tier, and with no slow tier once congestion is let
  through.
- MIVs at 100 nm pitch give 4.2x to 5.5x the inter-tier cuts of the 1 um bond pitch for about the same number of
  cross-tier nets (631 to 640), and remove the bond's cut-spacing markers (136 and 99 on `hb_layer`).
- The timing effect is under 1% and changes sign between the pairs. The no-slow-tier M3D arm had congestion after
  repair and no overflow recovery, which can cost timing; it is not a like-for-like timing comparison.
- The M3D arms also lose M7 and the `_add` layers, so a timing change is the whole stack's, not the MIV's alone.

## Caveats

- One run per arm; Ibex only; parasitics from global routing, not extraction.
- The F2F arms keep S8's routing layers (M7 and the `_add` layers, top M3_add); the M3D arms stop at M6 on the bottom
  and M6_m on top.
- MIV resistance and cut rules are the F2F bond's except width and pitch (`gates/m2/miv/draft.md`).

## Files

`summary_r1.json`, `summary_r2.json`, `summary_r3.json`, `m3d_slow_5_route_drc.rpt` (r2's one marker),
`m3d_5_route_drc.rpt` (r3's one marker), `m3d_grt_first_pass.txt`, `m3d_grt_error.txt`; `files.sha256` pins them and
the current runner, view and summarizer (r3's; earlier runner hashes are in the Runs table).
