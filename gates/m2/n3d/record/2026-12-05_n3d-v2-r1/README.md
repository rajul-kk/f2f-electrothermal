# n3d v2 r1 (5 Dec 2026, Kaggle CPU, `run_n3d2.sh`)

**Question (owner, 5 Dec: "try the fully 3D exploiting run").** Does Pin-3D's 3D clock tree do better on Ibex when
it is followed by post-CTS repair (arm e), or with all its 3D knobs on (arms f and g), than at its defaults (r2's
arm c)?

**Answer: no for repair; the knob arms did not run.**

| Arm | What | WNS (ps) | TNS (ps) | Clock nets | DRC | Bond vias | Power (W) |
|---|---|---|---|---|---|---|---|
| b | S2, default clock tree | -21.47 | -711.22 | 115 | 80 | 402 | 0.0213 |
| e | S2, 3D clock tree + post-CTS repair | -159.12 | -17,815.41 | 451 | 86 | 395 | 0.0220 |
| f | S2, 3D clock tree, all 3D knobs + repair | failed | | | | | |
| g | S2, 3D clock tree, all 3D knobs, no repair | failed | | | | | |
| c (r2) | S2, 3D clock tree at defaults | -155.72 | -11,424.15 | 451 | 74 | 399 | 0.0217 |

Sources: `summary.json` for b and e; `../2026-12-04_n3d-v1-r2/summary.json` for c. Arm b equals r2's arm b
exactly, so the S2 build and the default flow are repeatable across sessions.

- **Repair does not rescue the 3D tree.** Arm e's WNS is 3.4 ps worse than r2's arm c, and its TNS is 56% worse.
  The repair after the 3D clock tree does not undo what the tree costs.
- **Arms f and g stopped in Pin-3D's own finalize script**, at the same place, 27-28 min into their clock-tree step
  (`arm_times.txt`). `cts_3d_finalize_tier.tcl` line 97 rejects a tie-high cell as "not CORE":
  `_37857__12 ... TIEHIx1_ASAP7_75t_R_bottom type=CORE_TIEHIGH` (`arm_fg_error.txt`). One of the knobs in
  `arm_f_knobs.txt` (the same for f and g) most likely makes the tree touch a tie cell (not traced further). Pin-3D's check accepts only class
  `CORE`, not its `CORE TIEHIGH` subclass. This is a bug in Pin-3D's script, not in our setup.

The session exited 1 because arm f, which the v2 run requires, failed; `summarize.py` also exits nonzero when a required
arm is missing.

## Files

`summary.json` (`summarize.py` on the download), `arm_times.txt` (wall time and exit status per arm step),
`arm_fg_error.txt`, `arm_f_knobs.txt`, `arm_*_version.txt`, `build_identity.txt`, `commits.txt`, and `complete.txt`
(sha256 of every file the session wrote, as downloaded; checked complete by `o3dt pull`). The flow archive stays in
`runs/n3d-v2-r1` (497 MB).
