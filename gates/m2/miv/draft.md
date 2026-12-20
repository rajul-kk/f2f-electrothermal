# m2-miv draft: Ibex as monolithic 3D (MIVs, face-up upper tier, slower top tier) on Pin-3D

Status: draft, 4 Dec 2026 (decision 30: "do cones then miv"). D0 done; D1 (dry, no bar) done 6 Dec over runs r1 to r3
(`dry/record/2026-12-05_d1_v1/README.md`). Bar for any gated run: **owner**.

## Question

What changes when the same Ibex flow builds a sequential monolithic 3D (M3D) stack instead of a face-to-face (F2F)
one: monolithic inter-tier vias (MIVs) at a 100 nm pitch instead of 1.0 um hybrid-bond cuts, the upper tier face-up on
the bottom tier's back end instead of face-down, and a slower upper tier (built at low temperature)? Measured as
routability (DRC markers, MIV count), timing (WNS, minimum period) and wirelength, then fed to the M3D thermal stack
that `a9-m3d-stack` already built (`gates/m3d/README.md`).

## What already exists

| Piece | Where | State |
|---|---|---|
| M3D thermal stack (thin top Si, ILD, MIV columns) | `gates/m3d/`, record `2026-12-04_dry_v1` | done: on 8 G3 windows no hotter than F2F, margin 8-13% higher |
| Cited M3D parameters (ILD, top Si, MIV 50 nm / 100 nm pitch / keep-out 100 nm) | `docs/m3d-params.md` | done; MIV resistance at 7 nm not read |
| MIV keep-out design (grown obstructions, not a spacing rule) | `koz_design.md` | design only |
| A slower top tier | M2a derate (1.10), M2g orientation swap (recovers 1.002 on Ibex) | done (F2F) |

## The M3D view (`m3d_view.py`, D0)

Pin-3D models the F2F stack purely by layer order in one tech LEF (pinned `asap7_tech_1x_2A6M7M.lef`, sha256
`d58079d0...`, the same bytes S8 recorded in `dry/rs/record/2026-11-20_s8_v1/add_layers.txt`): M1..M7, the bond cut
`hb_layer`, then the upper tier face-down (M6_m .. M1_m). The M3D view:

| Change | F2F (S8) | M3D view | Why |
|---|---|---|---|
| Upper tier order | M6_m, V5_m, ..., V1_m, M1_m (face-down) | M1_m, V1_m, ..., V5_m, M6_m (face-up) | the top tier is built on the bottom tier's back end |
| Inter-tier cut | `hb_layer`, 32 nm, spacing 0.968 (1.0 um pitch), M7 to M6_m | same name, 32 nm, spacing 0.068 (100 nm pitch), M7 to M1_m | Pin-3D's scripts and config use the name; 100 nm pitch from Vemuri & Tida (their assumption); 32 nm is Pin-3D's cut width and inside their 20-100 nm range |
| `*_add` layers (S5-S8) | M2_add, M3_add above M1_m | none | they gave face-down upper pins room; face-up pins are reached from M2_m |
| Routing range | M2 .. M3_add | M2 .. M6_m (M1_m is now level 8, routable) | the view's top layer |
| Extraction | RCX with the F2F deck | off (layer RC estimates) | the deck assumes the F2F layer order; D1 runs every arm with RCX off so they compare alike |

D0 (4 Dec, `dry/runs/d0`): the pinned OpenROAD reads the view; M7 is routing level 7, M1_m level 8, M6_m level 13;
the MIV via lands on M7 and M1_m; the same four load warnings as the F2F view (`load.warn`, `load_f2f.warn`).
Tests: `test_m3d_view.py` (order, MIV rules and landing, a non-F2F input refused).

Not modelled in D1: the MIV keep-out (`koz_design.md`; area 0.9% of the top tier at 100 nm for Ibex), MIV resistance
(the view keeps the cut's 3 ohm and setRC's 63 ohm, both F2F values), and a thinner or tungsten bottom back end.

## D1 (dry, no bar): one Kaggle CPU session, Ibex, three arms

**Status 6 Dec:** done. r3 (`rajulkabir/open3d-miv-d1-v1-r3`, runner sha e3c322e0) ran `f2f_slow` and `m3d` (the
latter with `global_route -allow_congestion`), giving both F2F/M3D pairs; results and readings in
`dry/record/2026-12-05_d1_v1/README.md`.

**Status 4 Dec:** r1 (`rajulkabir/open3d-miv-d1-v1-r1`) completed the F2F arm and stopped both MIV arms in upper-tier
placement: OpenROAD's global router refuses adjacent routing layers with one preferred direction (GRT-0126), and the
first M3D view put M7 (vertical) under M1_m (vertical). The view now drops M7 and V6, so the MIV lands on M6 (bottom
tier M1..M6, as limited bottom-tier wiring in sequential M3D); this is a further difference from the F2F arm, which
keeps M7. r2 (`rajulkabir/open3d-miv-d1-v1-r2`, runner sha c0a32562) runs the MIV arms first, then F2F if time remains.
Earlier status: pushed as `rajulkabir/open3d-miv-d1-v1-r1` (runner `dry/run_d1.sh`, sha 0778b070; tests `dry/test_d1.py`). The F2F arm keeps S8's routing setup (`add_layers.py --view direct`, top layer M3_add), the MIV arms route to M6_m on the M3D view, so the arms differ in routing layers as well as the bond. All three arms run without OpenRCX: the final report estimates parasitics from global routing on `5_route.odb`.

| Arm | View | Upper libraries | Orientation | Compared with |
|---|---|---|---|---|
| f2f | S8 direct (G1b) | as shipped | default | control |
| m3d | M3D | as shipped | default | f2f: the view alone |
| m3d_slow | M3D | scaled 1.10 (low-temperature top tier, M2a) | M2g's inverted orientation | m3d: the slow tier, and M2g's fix on M3D |

RCX is off in all three. Per arm: rc, stage times, peak RAM, final DRC markers (total and `hb_layer`), MIV count
(`hb_layer` cuts in `6_final.def`), cross-tier nets, WNS / TNS / minimum period from the flow's own final report,
wirelength, area, the tech LEF's hash. Cost: M2g took 7,442 s at 21.7 GB peak (`gates/m2/record/2026-11-30_m2g_v1`),
so three arms are about 6.5 h of the 11 h session; an arm is skipped (with its reason) under 7,800 s left. Runner and
summariser: `dry/` (written by a second model from this plan; reviewed before the push).

What D1 can show: whether Pin-3D routes the face-up stack at a 100 nm MIV pitch, how many more inter-tier cuts it
uses when they are cheap, and whether the slower top tier and M2g's fix behave as on F2F. What it cannot: absolute
timing against G1b's RCX numbers (different parasitics), keep-out effects, MIV resistance.

## Then

1. D1's per-arm numbers into the M3D thermal stack's MIV fraction (`gates/m3d`, f from the real MIV count).
2. A gated question for the owner, if D1 routes: for example "M3D Ibex with the slow top tier closes within X% of the
   F2F period" or "MIV count at 100 nm pitch is at least Y times the F2F bond count", bar from D1's spread.
3. The keep-out as grown obstructions (`koz_design.md` step 2) as a second view.

## Lints checked

- **A10** (cost from measured runs: M2g's time and RAM). **A19** (the view's layer order and via landing checked in
  the pinned OpenROAD before any flow run; ORFS's empty-RCX path cited by the runner). **A25** (every number cites a
  file). **A29** (all arms share settings except the one named change; RCX off in all). **A30** (orientation: m3d_slow
  uses M2g's exact patch line). **A32** (the view is built from the bytes S8 recorded, hash-checked).
