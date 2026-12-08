# M2h draft: repeat M2g's orientation inversion under a new placement seed

Status: draft, 30 Nov 2026. Owner's decisions (decision 15 in `goals.md`, 30 Nov): bar `recovery >= 0.50`
("Recovery >= 0.50 (Recommended)"); one Kaggle CPU run reusing M2f's control ("One run, reuse M2f control
(Recommended)"). Registration and SHA-256 pins follow after review.

## Question

M2g (`../record/2026-11-30_m2g_v1/README.md`, `result.json`) inverted Pin-3D's tier orientation (so the 1.10-slower
upper tier received the partition G1b placed on the bottom) and achieved `P_new = 1574.53 ps`, recovery `1.002`
against M2a's `1574.83 -> 1725.61 ps` (`../record/2026-11-27_derate_v1/probe.json`) from one run. Because G1b
reproduced bit-identically across three Kaggle sessions (`../../g1b/README.md`), rerunning M2g unchanged repeats the
same layout and measures nothing about seed sensitivity.

Does M2g's recovery still clear `0.50` when the same TritonPart partition and the same inverted orientation run under
a different placement random seed that produces a distinct placed-and-routed layout?

## The perturbation and why

Every knob in the pinned Pin-3D flow (`51a19d6`) and the bundled OpenROAD commit
(`ieee-ceda-datc/OpenROAD-Research@305d3ba2ddfd00591924cc586ad408179f566afe`, recorded in
`gates/m2/m2g/runs/m2g-v1-r1/record/versions.log`) after partitioning (`2_tritonpart.log`) was checked against the
source (A19):

| Stage | Command & source (`file:line`) | Seed knob? | Assessment |
|---|---|---|---|
| 3D I/O placement | `place_pins` (`src/ppl/src/IOPlacer.tcl:209-233`) | `-random` / `-random_seed` are obsolete no-ops (`PPL-0113: Skipping random pin placement`) | Rejected (no-op) |
| Global placement | `global_placement` (`src/gpl/src/replace.tcl:4-60`) | None (deterministic analytic BiCGSTAB + Nesterov; tuning flags change physical/algorithmic targets, not a seed) | Rejected (not a seed) |
| Legalization | `detailed_placement` (`src/dpl/src/Opendp.tcl:4-55`) | None | Rejected (no seed) |
| **Detailed placement optimization** | **`improve_placement -random_seed <seed>`** (`src/dpl/src/Opendp.tcl:160-183,294`; `src/dpl/src/Optdp.cpp:51-82`; `src/dpl/src/optimization/detailed_manager.cxx:106-109`) | **Yes: integer `-random_seed`, default `1`** | **Chosen** |
| Clock tree synthesis | `clock_tree_synthesis` (`src/cts/src/TritonCTS.tcl:383-428`) | None | Rejected (no seed) |
| Detailed routing | `detailed_route -or_seed <seed>` (`src/drt/src/TritonRoute.tcl:15,111-115`) | Yes (`-or_seed`, default `-1`) | Rejected (runs at `5_2_route` after placement, CTS and all timing repair are fixed) |

**Chosen perturbation:** patch line 57 of `scripts_openroad/opt_lg_design.tcl` (pinned clone `51a19d6`) from

    [catch { improve_placement } ]

to

    [catch { improve_placement -random_seed 2 } ]

Why this is the smallest real placement perturbation that leaves M2g's method intact:

- `opt_lg_design.tcl` is sourced by both `opt_lg_bottom.tcl:55` (`3_4_lg_bottom.log`) and `opt_lg_upper.tcl:55`
  (`3_5_lg_upper.log`), **after** `2_2_floorplan_io`, `2_tritonpart`, `2_3_floorplan_3d`, `2_4_floorplan_io`, and
  `2_4_floorplan_split` — so TritonPart's partition, the inverted 3D view (`2_3_floorplan_3d.v`), and I/O pin tier
  assignment remain identical to M2g's.
- In OpenROAD `305d3ba2`, `mgr.setSeed(seed)` (`detailed_manager.cxx:106-109`) logs `[INFO DPL-0401] Setting random
  seed to 2.` and seeds the PRNG that drives node shuffling (`detailed_manager.cxx:101`), global swaps
  (`detailed_global.cxx:670,1069-1070,1182,1212`), vertical swaps (`detailed_vertical.cxx:321,325,381`), and the random
  improver (`detailed_random.cxx:400,522,554-555,650,686-687`). In `m2g-v1-r1`, `improve_placement` logged seed `1`
  and ran 372,880 random attempts on bottom (`3_4_lg_bottom.log:255,296`, 2.26% HPWL change) and 483,880 on upper
  (`3_5_lg_upper.log:450,488`, 1.89% HPWL change).
- Because `3_4_lg_bottom` and `3_5_lg_upper` run before `optimize_mirroring`, `4_0_cts` (CTS + post-CTS
  `repair_timing`), `4_1_cts_post`, `5_1_grt` (four incremental global route + `repair_timing` passes), and
  `5_2_route`, the perturbed placement propagates through CTS, timing repair, global routing, and detailed routing.
- `run_m2h.sh` differs from `../m2g/run_m2g.sh` only by naming (`m2h`), this one-line `sed` patch (recording
  `record/placement_seed_patch.txt`), and verifying `3_4_lg_bottom.log` and `3_5_lg_upper.log` in `finish_g1`.

## Runs (decision 15)

| Run id | Perturbation | Everything else | Purpose |
|---|---|---|---|
| `m2h-v1-r1` | `improve_placement -random_seed 2` + M2g's inverted orientation | as M2g (`run_m2g.sh`) | the measured run |
| `m2f-v1-ctl-r1` (done) | none (G1b orientation, default seed 1) | M2f's control, 1685.75 ps, recovery 0.264 (`../record/2026-11-30_m2f_v1/result.json`, sha `3d846f7a...`) | control, reused (decision 15) |

One Kaggle CPU session (`open3d-m2h-v1-r1`, made by `dry/rs/make_notebooks.py --m2h m2h-v1-r1`, S1 build attached).
Cost: about 7,400-8,800 s wall (M2g took 7,442 s in `../record/2026-11-30_m2g_v1/README.md`; M2f's control took
8,822 s). No GPU quota.

## Fixed bar (decision 15)

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

Measured with G4c's state runner at TT 25 C, vectorless, with M2a's 1.10 upper-cell derate, identically to M2g:
`P_base` and `P_m2a` re-measured on G1b's layout and required to equal M2a's `1574.83` and `1725.61 ps` and M2f's;
`P_new` is `df_up 1.10` on `m2h-v1-r1`'s layout.

Reported, not barred: `df_up 1.00` on `m2h-v1-r1`'s layout; M2g's `P_new` (`1574.53 ps`) and recovery (`1.002`) and
delta against M2g; M2f control's period and recovery; M2f's run (`1714.35 ps`); swap probe (`1610.96 ps`); `diag.py`
at `df_up 1.00`; the flow's FF final metrics; `6_final.odb` and canonical `6_final.def` placement SHA-256 digests.

## Seen before registration

- M2a (`../record/2026-11-27_derate_v1/probe.json`): `1574.83 -> 1725.61 ps` on G1b's layout.
- M2f control (`../record/2026-11-30_m2f_v1/result.json`): `1685.75 ps` (recovery `0.264`); M2f run `1714.35 ps`
  (`0.075`).
- Swap probe (`../record/2026-11-30_swap_v1/README.md`): `1610.96 ps` (`0.76`).
- M2g (`../record/2026-11-30_m2g_v1/result.json`, `README.md`): `1574.53 ps` (recovery `1.002`), `1544.22 ps` at
  derate `1.00`, 342 DRC markers (333 `hb_layer` cut spacing), `6_final.odb` sha `3334bf43...`, canonical `6_final.def`
  placement sha `0d188ed9...` (21,885 components).
- Not seen: any Pin-3D run with `improve_placement -random_seed 2`.

## Validity (INVALID, not FAIL)

Every M2g validity check (M2b v2's sealed download controls with upper libs scaled, split pass-through, TritonPart's
own partition equal to G1b's and final, orientation patch line 897, `2_3d_views.log`, `2_4_floorplan_io.log`, and
`2_3_floorplan_3d.v` inverted tier counts), **plus** proof that the perturbation ran and produced a distinct layout:

1. **Patch sealed and exact:** `record/placement_seed_patch.txt` (sealed in `complete.txt`) equals
   `57:[catch { improve_placement -random_seed 2 } ]\n`.
2. **Seed took effect in both tiers:** both `record/flow_logs/asap7_3D/ibex/openroad/3_4_lg_bottom.log` and
   `3_5_lg_upper.log` (sealed) contain exactly one `[INFO DPL-0401]` line, matching
   `[INFO DPL-0401] Setting random seed to 2.`, and contain the random-improver completion line
   `[INFO DPL-0328] End of random improver;`. (Required because `opt_lg_design.tcl:57` wraps `improve_placement` in
   `catch`, so an option error would otherwise fail silently.)
3. **Final layout differs from M2g's:** inside `flow_results.tgz`,
   - `results/asap7_3D/ibex/openroad/6_final.odb` SHA-256 differs from M2g's pinned
     `3334bf4311147fb7138f1794218f81fd9a41e32c89a7991400685acafdc00151`.
   - `results/asap7_3D/ibex/openroad/6_final.def` has a valid `COMPONENTS N` block (`N > 0`, every declared component
     parsed with a unique name and `(x, y)` coordinate; L136), and its canonical sorted `(name, master, x, y, orient)`
     SHA-256 differs from M2g's pinned `0d188ed9bdb3fae67db4ded80aa2bb8bfcf46b1b78163f7c0cef207a804ba2bf` (21,885
     components).

If M2b's shared download controls (`m2b.controls`, which include the seal) fail, they are reported alone, as in M2g;
otherwise every check runs and every failure is collected into `problems` (L127).

## Prediction

*Left for registration.*

## Limitations of this perturbation

`improve_placement -random_seed 2` perturbs detailed placement optimization (global swaps, vertical swaps, random
improvement, cell shuffling) and everything downstream of it (mirroring, CTS, post-CTS and post-GRT timing repair,
global and detailed routing), while leaving global placement (`3_place_init*`, `3_place_bottom`, `3_place_upper`) at
the same deterministic analytic basin because OpenROAD `305d3ba2`'s `global_placement` exposes no random seed.
