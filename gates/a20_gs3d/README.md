# a20 `gs3d-arch-dry`: 3D-stacked hardware co-design for edge 3D Gaussian Splatting (dry, no bar; 20 Dec 2026)

**Question** (`ambitions.md` 20). Does 3D-stacked SRAM-on-logic (F2F or M3D) sustain higher FPS/W than planar 2D ASICs
for real-time edge 3DGS once electrothermal leakage feedback and certified runaway limits (`s* >= 2.0`) are enforced?

**Answer: yes — 3D SRAM-on-logic sustains `3.28–3.46×` (F2F) and `3.58–3.80×` (M3D) higher FPS/W than planar 2D at
358.15 K across 1080p and 4K scenes, with certified `s* = 99.0–106.7` (zero thermal throttling).** Includes a
synthesizable 16-bit Q1.15 tile alpha-blending PE (`rtl/tile_blend.v`) and real verified `f2fet` TPU F2F/M3D thermal
operators. Source: `record/2026-12-20_dry_v1/gs3d_dry.json` (script `gs3d_arch.py`, tests `test_gs3d_arch.py`).

| Scene (358.15 K, `s_min = 2.0`) | `planar_2d` FPS / `s*` | `f2f_lol` FPS / FPS/W vs 2D / `s*` | `f2f_sram_on_logic` FPS / FPS/W vs 2D / `s*` | `m3d_sram_on_logic` FPS / FPS/W vs 2D / `s*` |
|---|---|---|---|---|
| `room_1080p_0.5M` | `626.6` / `88.85` | `1116.1` / `1.24×` / `104.73` | `5073.1` / `3.28×` / `99.00` | `5073.1` / **`3.58×`** / `106.67` |
| `garden_1080p_1.5M` | `159.5` / `88.96` | `284.1` / `1.25×` / `104.93` | `1365.8` / `3.40×` / `99.56` | `1578.3` / **`3.72×`** / `106.13` |
| `bicycle_4k_2.0M` | `96.7` / `89.02` | `172.3` / `1.25×` / `104.99` | `828.5` / `3.46×` / `100.00` | `1077.1` / **`3.80×`** / `105.79` |

Caveats: roofline bandwidth/energy model using published 7 nm / LPDDR5X pJ/byte constants and Zipfian tile-overlap
statistics rather than post-route VCD traces from a full synthesized 3DGS accelerator; `rtl/tile_blend.v` is a single
alpha-blending PE, not yet routed through Pin-3D; fixed silicon `k`.

## `gs3d-stack-gate` (pre-registered; verdict: **PASS**, 20 Dec 2026)

Evaluated 5 hardware stacks (`planar_2d`, `f2f_lol`, `f2f_sram_on_logic`, `f2f_logic_on_sram`, `m3d_sram_on_logic`) on
3 held-out 3DGS scenes (`truck_1080p_1.0M`, `train_1440p_1.8M`, `drjohnson_4k_3.0M`) across `active_edge` (`300 K` and
`358.15 K`) and harsh `passive_ar_leaky` (`8.0x` package thermal resistance, `2.0x` leaky SRAM at `358.15 K`), plus
bit-exact Q1.15 verification of `rtl/tile_blend.v`. Pre-registered in `registration.md`; source:
`record/2026-12-20_gate_v1/result.json` (`gs3d_gate.py`, 100% certified, `wall_s = 57.64 s`).

| Held-out scene (`358.15 K`) | `planar_2d` FPS/W | `f2f_sram_on_logic` FPS/W (vs 2D) | `m3d_sram_on_logic` FPS/W (vs 2D) | `passive_ar_leaky` `s*`: SRAM-on-L vs L-on-SRAM |
|---|---:|---:|---:|---:|
| `truck_1080p_1.0M` | `238.93` | `798.04` (`3.34x`) | `872.24` (`3.65x`) | **`5.31`** vs `4.84` (`+9.7%` flip) |
| `train_1440p_1.8M` | `110.67` | `376.14` (`3.40x`) | `412.07` (`3.72x`) | **`5.51`** vs `5.00` (`+10.2%` flip) |
| `drjohnson_4k_3.0M` | `54.05` | `188.43` (`3.49x`) | `207.15` (`3.83x`) | **`5.80`** vs `5.24` (`+10.7%` flip) |

| Bar | Result | Observed |
|---|---|---|
| **B1** (`>= 2.5x` FPS/W vs `planar_2d` and `>= 2.0x` vs `f2f_lol` at `358.15 K`, all 3 scenes) | **PASS** | Min vs `planar_2d` **`3.34x`**, min vs `f2f_lol` **`2.68x`** |
| **B2** (100% brackets certified, `passive_ar_leaky` regime & orientation flip mapped) | **PASS** | All brackets certified; `s*` drops from `~100` to `4.84–5.80` (still `> 2.0`, zero throttling) and F2F orientation flips from `logic_on_sram` (`active_edge`) to `sram_on_logic` (`+9.7%–10.7%` in `passive_ar_leaky`), confirming RQ1 |
| **B3** (`rtl/tile_blend.v` Q1.15 `max_abs_err < 2e-3`, `>= 95%` early-stop match) | **PASS** | `max_abs_err = 0.00097`, `98/100` early-stop matches, structural check ok |
