# a20 `gs3d-stack-gate` registration (pre-registered 20 Dec 2026)

## Question
Across held-out 3D Gaussian Splatting (3DGS) scenes (1080p, 1440p, 4K) and both active-edge and harsh passive-AR leaky-SRAM thermal regimes, do 3D-stacked SRAM-on-logic (F2F and M3D) ASICs sustain higher FPS/W than planar 2D and F2F logic-on-logic under certified electrothermal runaway limits (`s* >= 2.0`), and where does the passive-AR / leaky-SRAM regime flip stack orientation or trigger throttling?

## Model & Held-Out Inputs
- **Verified thermal operators:** `gates/rq6/runs/tpu_v1/op_f2f` (`f5b3f3d6...`) and `op_m3d` (`88ac0244...`), G92e ASAP7 leakage (`383d07de...`).
- **Held-out 3DGS scenes (distinct from `gs3d-arch-dry`):** `truck_1080p_1.0M` (1920x1080, 1.0M Gaussians), `train_1440p_1.8M` (2560x1440, 1.8M Gaussians), `drjohnson_4k_3.0M` (3840x2160, 3.0M Gaussians).
- **Architectures (5):** `planar_2d` (LPDDR5X), `f2f_lol` (logic-on-logic), `f2f_sram_on_logic`, `f2f_logic_on_sram`, and `m3d_sram_on_logic`.
- **Thermal regimes (2):**
  1. `active_edge` (`1.0x` operator R, `1.0x` SRAM leakage, `300 K` and `358.15 K`).
  2. `passive_ar_leaky` (`8.0x` passive AR-headset thermal resistance, `2.0x` leaky SRAM corner from RQ1, `358.15 K`).
- **RTL functional verification:** Bit-exact Q1.15 verification of `gates/a20_gs3d/rtl/tile_blend.v` against `float64` reference alpha blending over 100 deterministic Gaussian sequences (plus early-stop and tile-clear checks).

## Pre-registered Pass Bars (approved 20 Dec 2026)
- **B1 (Sustained FPS/W win on held-out scenes):** In `active_edge` at `358.15 K`, both `f2f_sram_on_logic` and `m3d_sram_on_logic` achieve `>= 2.5x` sustained FPS/W over `planar_2d` and `>= 2.0x` over `f2f_lol` on all 3 held-out scenes.
- **B2 (Harsh passive-AR leaky-SRAM regime certified & orientation mapped):** 100% of brackets across both regimes certified (`certified == true`), and the `passive_ar_leaky` regime reports exact certified `s*`, throttle factor, and `f2f_sram_on_logic` vs `f2f_logic_on_sram` orientation ratio on all 3 scenes.
- **B3 (RTL Q1.15 accuracy):** Bit-exact Q1.15 model of `rtl/tile_blend.v` matches `float64` alpha blending within `max_abs_err < 2e-3` across all 100 test sequences with `>= 95%` early-stop agreement.

## Invalidation Rules
- `INVALID` if any scored bracket fails to certify (`certified == false`), if `rtl/tile_blend.v` is missing or fails port/structural checks, or if operator/power SHA-256 verification fails.
