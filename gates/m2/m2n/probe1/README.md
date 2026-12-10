# M2n Probe 1: can tpu, jpeg and swerv_wrapper reach the 3D power grid, and at what cost?

Feasibility only, no bar ([draft.md](../draft.md) section 3; owner decision 19 in `goals.md`: one Probe-1 session,
then at most one Probe-2 session per finalist, 3 Kaggle sessions in all).

## What it runs

`run_probe1.sh`, one Kaggle CPU session (4 threads, the S1 build attached): S8's direct view (`add_layers.py`,
config.mk checked against S8's hash), M2g's `PIN3D_SPLIT_NET_FLOW=off` and `PAR_BAL_ITERATION=2` (draft section 3;
Pin-3D's default sweep is 11 points), then Pin-3D's own OpenROAD 3D flow for `tpu`, `jpeg`, `swerv_wrapper` in that
order, each stopped after `ord-3d-pdn-only`: synthesis, 2D partition, 3D views, floorplan, IO, split, macro placement,
PDN. M2g's upper-library scaling and orientation inversion are left out (they change timing, not the cost or
feasibility measured here).

Patches to the Pin-3D tree (each must match exactly once; all listed in `record/probe_patches.txt`):

| Patch | Why |
|---|---|
| launcher: `exit 0` and a stop marker after `ord-3d-pdn-only` | stop at the PDN; the marker is printed only if the PDN stage passed |
| Makefile: TritonPart under `TIME_CMD` | its time and peak memory are logged like every other stage |
| `pdn_only_{upper,bottom}.tcl`: a failed `pdngen` exits 1 | Pin-3D prints the failure and carries on |
| `pdn_only_{upper,bottom}.tcl`: source `probe1_pdn_check.tcl` | the counts and power checks below |
| platform PDN grids: `pin3d_add_macro_grids` enabled on both tiers | swerv_wrapper's SRAMs under the intended macro grid; designs without macros skip it |

Caps: each design runs under the smaller of its cap (`CAP_TPU_S` 14,400, `CAP_JPEG_S` 10,800, `CAP_SWERV_S` 10,800)
and the session's remaining budget (39,600 s less 1,800 s for the archive). A failing design is reported, not fatal.

## What it records

Per design (`summarize.py`):

| Column | From |
|---|---|
| `rc` | `record/rc.txt` (3: Pin-3D task not ok; 98: skipped at the deadline) |
| `wall_s`, `machine_peak_MiB` | `steps.log` and `memory.log` over the design's window |
| `reached_pdn` | the launcher's stop marker in its run log |
| `stage_s`, `stage_peak_MiB` | Pin-3D's `Elapsed: ... Peak: N KB` lines, TritonPart included; empty when no stage finished timing (a stage killed before GNU time's footer is not counted: use `wall_s`, `machine_peak_MiB`) |
| `die_um` | `2_3_floorplan_3d.log` (the 3D die) |
| `cut`, `area_ratio` | TritonPart's final line |
| `std_cells_up_bot`, `macros_up_bot` | each tier's PDN database, that tier's own cells only (the other tier's appear as covers), tier from Pin-3D's `pin3d_pdn_macro_tier_of_inst` (instance name `*_upper` first, then the master suffix; an instance named `*_upper` on the bottom tier would be miscounted: none in these three designs, fix before Probe 2) |
| `cross_tier_nets` | nets with pins on both tiers, bottom PDN database |
| `macro_pg_pins_up_bot` | macro power/ground pins per tier |
| `macro_pg_unbound_up_bot` | of those, pins with no net or a net other than their tier's supply (VDD or VSS by pin type) |
| `macro_pg_no_via_up_bot` | pins with no via of their tier's supply net on the pin's layer overlapping one of the pin's own rectangles |
| `pg_check` | OpenROAD's `check_power_grid` on the four supply nets (shape connectivity only); failing nets listed, `(incomplete)` when fewer than four ran |
| `check_error` | the check script raised an error part way (values after it are missing) |
| `partial_logs` | stages stopped mid-way: only Pin-3D's `<log>.tmp` exists; read for what it holds |

`check_power_grid` alone is not proof: a cell moved off the rails still passed it on M2j's Ibex database. The pin-level
via check caught that cell, and only it, of 24,222 pins (std cells treated as macros for the test; the placement
transform matched OpenROAD's pin boxes on all 21,663 R0 and MX instances). A SRAM pin counts as connected when
`unbound` and `no_via` are both 0; the via stack is not followed up to the M6 strap. Per tier, `None` means the
check did not finish there (its PDN failed first, or `check_error`); `macros_up_bot` above 0 with
`macro_pg_pins_up_bot` 0 means it ran but found no power/ground pins on the macros. A failed log copy is printed as
a warning above the table, since missing logs would otherwise read as "never reached". The record is sealed
(`record/complete.txt`: run id and every record file, including the archive's hash when the archive was written, and
`record_copy_failed.txt` when a log copy failed); the archive is kept only if tar finished.

Not measured: placement, CTS, routing (Probe 2), timing, power.

## Commands

    python -B gates/m2/m2n/probe1/make_notebook.py gates/m2/m2n/probe1/runs/kernels m2n-probe1-v1-r1
    export KAGGLE_API_TOKEN="$(tr -d '\r\n' < ~/.kaggle/access_token)"; export WSLENV=KAGGLE_API_TOKEN
    MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels push -p /mnt/d/Work/open3d-thermal/gates/m2/m2n/probe1/runs/kernels/open3d-m2n-probe1-v1-r1'
    # when COMPLETE:
    MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels output rajulkabir/open3d-m2n-probe1-v1-r1 -p /mnt/d/Work/open3d-thermal/gates/m2/m2n/probe1/runs/m2n-probe1-v1-r1'
    python -B gates/m2/m2n/probe1/summarize.py gates/m2/m2n/probe1/runs/m2n-probe1-v1-r1

    python -B -m pytest gates/m2/m2n/probe1/test_probe1.py

Cost: setup about 25 min (M2g), then at most 4 + 3 + 3 h of flow; Ibex reached the same point in well under 1 h.
