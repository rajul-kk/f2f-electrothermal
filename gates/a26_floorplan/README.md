# #1 Dry Run: Native-Size Routed Floorplan + ASAP7 PDN Regime Check (`a26_floorplan`, dry, no bar)

## Scope
Dry-run feasibility check for coupled macro floorplanning + PDN IR-drop + certified `s*`:
1. Evaluates real routed **Ibex** (`52.352 um`) and **TPU** (`64.8 um`) power maps at their **native die sizes and native
   powers** (no stretching or rescaling) across `2T, 4T, 5T, 6T` at `358.15 K`, checking which tier counts sit in the
   operating regime (`s* in [0.5, 5.0]`).
2. Checks `o3dt.pathfind` PDN mesh consistency (`16x16` vs `32x32`, target `<= 1.0 pp`) using real ASAP7 `M8 || M9`
   sheet resistance (`0.0434 Ohm/sq`, extracted from ORFS `setRC.tcl`).
3. Logs available ORFS ASAP7 macro-rich designs (`riscv32i-mock-sram`, `swerv_wrapper`, `cva6`, `coralnpu`, `tinyRocket`)
   for any future full heavy-slot ORFS build.
