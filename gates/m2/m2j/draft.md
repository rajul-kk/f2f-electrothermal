# M2j draft: a DRC-clean bond layer at real hybrid-bond pitches

Status: draft, 1 Dec 2026. Bars are the owner's: decision 17 (refining 15): register **0.200 um** and **1.0 um**;
PASS at each iff the final layout has **0 hb_layer DRC markers** (decision 18; non-bond markers reported). Layout: M2g's (inverted orientation, run `m2g-v1-r1`).

## Why

M2c reached 0 markers only at a 0.064 um pitch, finer than any fabricated bond. The pitch search (1 Dec, second
reviewer; ambitions.md 11):

| Pitch | Evidence | Use here |
|---|---|---|
| 0.140 um W2W | Tuchman/Netzband (TEL), IMAPS DPC / ECTC 2026: TEM only, no electrical test | not used (decision 17) |
| 0.200 um W2W | Van Huylenbroeck et al. (imec/EVG), ECTC 2026, DOI 10.1109/ECTC51846.2026.00185: daisy chains, measured resistance | **arm A** |
| 1.0 um W2W | industrial W2W pitch (imec); RosettaStone 2.0's reference (ISPD 2026, Table 1); this flow's default | **arm B** |

## How the flow models pitch

The tech LEF models the bond as a 0.032 um `hb_layer` cut; pitch enters only through three spacing rules (M2c
registration table): `LAYER hb_layer SPACING` and `SAMENET hb_layer hb_layer` = pitch - 0.032, and the via array
`SPACING p BY p`. So the edge-to-edge rule keeps cut centres at least one pitch apart. Pad size is **not** modelled
(a real 0.2 um bond has a ~0.1 um pad; a 1 um bond ~0.5 um): stated as a limit, as M2c did. The partition's cut budget
(`HB_LAYER_SPACING_UM`, `tier_partition.tcl:51-64`) stays at M2g's 0.968, so both arms keep M2g's partition
byte-identical and only routing sees the new pitch.

## Where the 1.0 um markers are (diagnosis, 1 Dec, from the runs' `5_route_drc.rpt`)

| Layout | hb_layer Cut Spacing | Other | Where |
|---|---|---|---|
| G1b (S8) | 99 | 0 | 43 in one 5 x 5 um bin; 70 nets |
| M2g | 333 | 9 (corner/metal spacing) | 290 in a 10 x 10 um patch (x 5-15, y 5-15 um); 127 nets |

Die 52.3 x 52.3 um: about 2,700 sites at 1 um pitch for M2g's 410 bond vias (15%). The bond layer is not full
globally; it is crowded where the busy partition's cross-tier nets meet. The partition sets only a global budget
(`estimate_max_hb_cuts_from_pitch`), and the router places each bond via near its pins.

## Arms

| Arm | Change from M2g | Expected |
|---|---|---|
| A, 0.200 um | the three LEF rules to 0.168 / 0.2 BY 0.2 / 0.168 (`HB_LAYER_SPACING_UM` stays 0.968), as M2c's patch mechanism (hash before/after, diff recorded) | PASS (M2c: 0 at 0.064); one Kaggle run |
| B, 1.0 um | M2g's rules unchanged; a layout fix that spreads bond vias in the crowded patch | needs a dry probe first |

Router evidence (M2g's `5_2_route.log`, 1 Dec): violations by detailed-route iteration 11224, 2481, 2156, 470, 357,
... 244 (13th), 230, 222 (16th, lowest), then 395 at the 17th (the router's later cost schedule) and 342 at the 20th.
The router plateaus near 220 long before its last iteration, so more iterations alone (fix 2) are unlikely to reach
0. Detailed routing alone took 70 min and peaked at 4.5 GB (same log), above this laptop's free RAM, and the stock
local OpenROAD (`openroad/orfs@sha256:55266bc7...`) is not the flow's OpenROAD-Research build: probes run on Kaggle
from M2g's archived `5_1_grt.odb` (it loads locally: 21,885 instances, 22,519 nets, `hb_layer` CUT width 0.032 um).

Candidate fixes for arm B, cheapest first (dry probes on M2g's archive before choosing; each probe reports hb markers
and the period, since spreading vias may cost timing):

1. **Bond-site legalization before detailed routing:** snap each cross-tier net's bond via to a free site of a 1 um
   grid (nearest free site to its pins), passed to the router as fixed pins. The owner's pinned routing idea
   ("tier-by-tier routing with pinned bond pads", 26 Oct); prior art: ISPD 2023 "On Legalization of Die Bonding Bumps
   and Pads for 3D ICs" (Pin-3D, commercial). Most direct; new code (one script between global and detailed route).
2. **Router settings:** more detailed-route repair iterations or a cut-layer spacing penalty in TritonRoute. Cheapest;
   may not clear a patch that is locally over capacity.
3. **Local placement density** in the busy patch (lower target density there). Changes the layout broadly; last.

Rejected: enlarging the die (changes the design and its area, which the M2 comparison holds fixed).

## Reported, not barred

Period at TT 25 C with the 1.10 upper derate (M2g's evaluator) and recovery against M2a, both arms; DRC by type;
bond via count; for arm B, the fix's displacement of bond vias and wirelength change.

## Validity (INVALID, not FAIL)

LEF hashes before and after match the registration; the flow reaches the final stage; G1b anchors (1574.83, 1725.61
ps) re-measured equal; the layout is M2g's partition (same partition file hash).

## Cost

Each arm is one Pin-3D run on Kaggle CPU, as M2g/M2h (about 5-6 h each, A10 from M2h's notebook). Arm B's probes are
local first if they can run on the archived M2g stage-5 state; otherwise Kaggle.

## Lints checked

A10 (cost from M2h), A14 (LEF and partition by hash), A29 (only the bond rules and, for B, the fix differ from M2g),
L107 (thin runner per arm, M2c's patch mechanism reused).

## Arm B feasibility and mechanism (1 Dec, decision 18: up to 3 Kaggle CPU trials, developed on M2g, gated on M2h)

From M2g's `6_final.def` (410 bond vias on 367 cross-tier nets; 37 nets use 2+ vias; no same-tier net uses
`hb_layer`, M2l `nets.csv`): at 1.0 um pitch only 2 of the 5 x 5 um bins exceed their 25 sites (36 and 30 vias). A
nearest-free-site assignment moves vias by median 0.60 um, p90 2.26 um, max 6.74 um (52 moved > 2 um). At 0.200 um
no bin is over capacity (max move 0.20 um).

Mechanism (second reviewer's source reading of OpenROAD-Research 305d3ba2): TritonRoute keeps a `FIXED` wire but
fixes the whole net, so a lone fixed via strands the net's pins; a per-via lock needs either (a) a two-terminal bridge
net per crossing, fully pre-wired and `FIXED` before global routing (`PRE_GLOBAL_ROUTE_TCL`), or (b) a net-aware
eligibility check on the maze's `hb_layer` edges in the router (C++ change, rebuilt on Kaggle). M2g has **no**
bridge nets (0 of 367), so (a) adds a buffer pair per moved crossing: limit it to the nets whose via must move
(the over-capacity bins), and report the added cells and timing. Cut-layer obstructions with holes are dropped (they
add cost, not a per-net assignment). Route guides only steer. First step: prove (a) on one net with the stock
`dbWireEncoder` Tcl binding (untested), locally, before any Kaggle trial.

**Prototype result (1 Dec, `proto/`, stock local OpenROAD on M2g's `5_1_grt.odb`):** (a) works. Net `_10355_` split
by a `BUFx2` pair (bottom, upper; `FIRM`) and a pre-wired `FIXED` two-terminal bridge M1 -> M7 -> `hb_layer_0` at
(10.000, 10.000) um -> M6_m -> M1_m: it survives ODB/DEF reload, and on a cropped design TritonRoute keeps it byte for
byte with 0 DRVs, pushing a second crossing's bond via to 1.024 um away (spacing enforced). Cost: +36.3 ps of cell
delay per buffered crossing (OpenSTA, TT 25 C, 1.10 upper derate; an inverter pair would roughly halve it). The full
design was not routed locally (RAM). Site grid: 1.024 um = 16 x the 0.064 um M7/M6_m track pitch, offset 0.016 um, so
every site is on track and >= 1.0 um apart. Consequence for the trial script: markers sit on 127 nets, mostly in bins
**under** capacity (the router puts vias near pins, not on a grid), so bridging only the 2 over-capacity bins' excess
will not reach 0; the trial pins every crossing in the crowded patch, highest slack first, and reports the cells and
period added.

## Arm B status (2 Dec): parked, owner's choice

Built (`armb/bond_bridges.tcl`, `armb/run_local_test.tcl`) and run locally on M2g's `4_cts.odb`: 94 nets bridged,
188 cells, displacement median 1.81 / max 5.09 um, self-check PASS. Never routed: stock OpenROAD (orfs:latest)
segfaults in `pin_access` and `global_route` on this 3D view. A second-model review found what would have to change
before a Kaggle trial: Pin-3D's route-stage repair and its mask release can un-protect, resize or move the bridge
cells (its re-protection reads only the split manifest, `placement_tier_metrics_policy.tcl:1637`); the slot picker can
choose blocked or unpadded sites that tier legalization moves; a missing pin-slack lookup (STA-2204) silently ranks a
net on its other pins; the harness's pre/post WNS (+83 to -11 ps) mixes two parasitic models; and no launcher yet
checks bridge geometry at `5_1_grt`/`5_2_route`. Owner (2 Dec), asked what to do with arm B: "Park arm B
(Recommended)"; if resumed, the 50 ps slack margin stays a ranking filter, "Report only (Recommended)". No Kaggle trial
of decision 18 was used.
