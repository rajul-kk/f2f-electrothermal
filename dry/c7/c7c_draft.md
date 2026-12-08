# C7c draft: coupled power-temperature-IR fixed point on MATRIX-A5 (dry, no bars)

Drafted 30 Nov 2026 for task `c7c-coupled-loop` (ambition 7). A dry run, not a gate: C7 gate's claim and bars are set
by the owner after C7c is recorded.

## Question

Combine MATRIX-A5's c3 leakage(T), c6/C7a frontside and backside heat paths (two thermal solvers, A21), and c5/C7b
power-grid IR drop with metal `rho(T)` inside G4c's coupled `(P, T, V)` fixed-point loop (`gates/g4c/coupled.py`).
Report frontside vs backside **runaway margin `s_crit`** (both uncoupled thermal and full coupled `(P, T, V)`) and
**worst IR drop at temperature** at the converged fixed point, in both PACT and 3D-ICE.

## Inputs (by sha256)

No files in `dry/c3`, `dry/c4`, `dry/c5`, `dry/c6`, or `dry/c7/c7a*`/`c7b*` are modified.

| Path | sha256 | Role |
|---|---|---|
| `dry/c3/record/tables.json` | `35c1bc37defd52842f1361cc9f33a8e35d0e03d374a5bb018156ed2788b43a0d` | Upstream MATRIX-A5 TT 25-125 C SPICE leakage tables |
| `dry/c6/record/2026-11-20_c6_v3/leak.json` | `911286a81b296a989bc81405965ed05a25d06225669255a0865cdb57dc8b40ae` | Per-Vt (`svt`, `lvt`, `ulvt`) leakage density (W/mm^2 at 25-125 C, 0.7 V, `UTIL = 0.7`) |
| `dry/c6/record/2026-11-20_c6_v3/opentsense_pkg.tgz` | `720293f098d0dac184fcc9e52b3e58f3fae24cc8d253430a5b1c100af6e9c3b3` | Archived OpenTSense package (`stack`, `thermal.response`, `electrothermal`, `runaway`, `thermal.run`) |
| `dry/c6/record/2026-11-20_c6_v3/c6.json` | `166585b9a7036b5dc0c0a9a10cd008769c74ee44ecc5d3b14232ad0cb4667038` | c6 PACT-only reference (32x32, 300 K) |
| `dry/c5/record/2026-11-18_c5_v3.json` | `9662c2c0786c7bde9e976c2d5376165c06a6202f0e6a2621415397f120e8482e` | c5 independent backside IR drops (mV per A/mm^2 at 25 C) |
| `dry/c7/runs/c7b_v2/area_L50_p20/pg_VDD.sp` | `6cda400837191d12040b108129e57466cdc2ed09c503c195692fcdfba975b683` | MATRIX-A5 backside area-fed PDN (20 um bumps, uniform, VDD) |
| `dry/c7/runs/c7b_v2/area_L50_p20/pg_VSS.sp` | `ab6fa922a80109911fbb86f88760d3863ef2981276a082f67861b23872d193af` | Same, VSS |
| `dry/c7/runs/c7b_v2/ring_L50/pg_VDD.sp` | `7dfb813a3ec972e2c4db1033cc34769752076c64fd7a1b3ef926fb6a0cf7f536` | MATRIX-A5 backside ring-fed PDN (50 um, uniform, VDD) |
| `dry/c7/runs/c7b_v2/ring_L50/pg_VSS.sp` | `3cad44d54a550df4076629b3e00dcc0a76b82ebf2179ff4c2f5b5030c4afe64d` | Same, VSS |
| `dry/c7/runs/c7b_v2/ring_L50_hotspot/pg_VDD.sp` | `438706a0238c0a57140f7eab6617205a68aab0d0f6e6ac36016aae8508af955c` | MATRIX-A5 backside ring-fed PDN (50 um, 10x centre hotspot, VDD) |
| `dry/c7/runs/c7b_v2/ring_L50_hotspot/pg_VSS.sp` | `ab615db326b9dceb051721ebb6cd11b77ac51705cfd6b557396fbb4d87f03a67` | Same, VSS |
| `dry/c4/record/2026-11-18_c_export/pg_VDD.sp` | `d24228b223ebe934756823e3cf84fc3ffc57c43f34b6579204e2bd3fcc893609` | Cross-PDK frontside reference PDN (ASAP7 M1-M6, Ibex, VDD; labelled as reference only) |
| `dry/c4/record/2026-11-18_c_export/pg_VSS.sp` | `af48bc13f99a21020dea0e01b6d9f2a5bfc5b49d4a739e030ee926eb5ea29ae5` | Same, VSS |
| `gates/g4c/coupled.py` | `3a7f273bbbc859ee28e894d64317bfa6fc3dd9c7600492ba053c0a857be6e157` | Loop tolerances, TCR, V floor, and `wf` |
| `dry/c4/pgspice.py` | `bd85a2f1f31fcc33165f4dae13e77f7eb61aed77acc008b7dea373ab42413c24` | Sparse SPICE network loader and solver (`read_spice`, `solve_network`) |
| `dry/c6/c6.py` | `8b432b0e8c1844dfbd6633efa2bc80d284732f2330768dc181b765391a8fd625` | Stack definitions (`stacks`), 1-D estimate (`one_d_k_per_w`), I/O helpers |
| `dry/c7/c7a.py` | `ac3dd025a8d35fbee0cbed6c27e66fd732cff8bc9fa64d7531505f16c6619a87` | 3D-ICE-safe material renaming (`solver_safe`) |
| `dry/c7/c7b_def.py` | `7c042df3c00a2edc891e7a2b886922fbf54d207c17872c66f764c555c5ee09fc` | Net voltage constants (`VOLT`) |
| `dry/c7/c7b_sources.py` | `5196061f68da6b8bf658e955372205950db8dc8f0509016c8f03fc1a29d83df4` | Area-feed every-bump source clamping (`bump_nodes`) |
| `dry/c5/gen/area_L50_p20/geom_VDD.tsv` | `9e263928559b4e4a3944df4c10db423f3292565f9892af83e992e8e0b526b05b` | Area-feed bump rectangles for `bump_nodes` (VDD) |
| `dry/c5/gen/area_L50_p20/geom_VSS.tsv` | `e927d438a1d3fc9f1cddd3ef58f86ddf83407e9cac63ef172068e86e4129df7f` | Same, VSS |

Container image: `sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98` (`opentsense:g93a`, same as
c6 v3 and C7a v2).

## Model and coupled loop

### 1. Synthetic placement and thermal operators (two solvers, A21)

- **Footprint and power:** 1 x 1 mm die (`c6.SIZE_UM = 1000.0`), grid `G = 16` (16 x 16 = 256 tiles of 62.5 um,
  matching G4/G4c's n16 mesh). Dynamic power is `0.5 W/mm^2` mean: `uniform`, or `hotspot` with a 125 x 125 um centre
  square (`2 x 2` tiles on `G = 16`, identical physical area `[437.5, 562.5] um` to c6's `4 x 4` tiles on `G = 32`) at
  10x the background density.
- **Stacks (8 representative stacks from `c6.stacks(grid=16)`):**
  - Frontside (3): `fs_kbeol0.6`, `fs_kbeol1.2`, `fs_kbeol3.0`.
  - Backside (5): nominal `bs_kbeol{0.6,1.2,3.0}_tc50_kbs71`, plus reduced-lateral-k `bs_kbeol{0.6,1.2}_tc50_kbs10`.
- **Two thermal solvers:**
  - **PACT:** full `n x n` linear operator `R_pact` via `opentsense.thermal.response.build` (one SuperLU factorisation
    plus 256 back-solves per stack).
  - **3D-ICE:** full `n x n` linear operator `R_ice` via `opentsense.thermal.run.run_3dice` on `c7a.solver_safe(st)`,
    exploiting exact square `D_4` dihedral symmetry of the **isotropic thermal stack's Green's function** (NOT any
    symmetry of the power map or PDN): only `(G/2)*(G/2 + 1)/2 = 36` canonical basis tiles in `0 <= r <= c < G/2` are
    solved directly, and all 256 columns of `R_ice` are reconstructed by the 8 `D_4` isometries, so `R_ice @ P` works
    for arbitrary asymmetric power maps `P` (solving all 256 basis tiles x 8 stacks = 2,048 subprocesses would exceed
    the ~15 min budget). Validated directly against an un-symmetrised off-wedge 3D-ICE solve at `(11, 3)` (which breaks
    all 8 `D_4` symmetries) and a direct 3D-ICE solve at the converged 300 K `ulvt` hotspot power map (check 2 below).
- **Ambients and Vts:** `300.0 K` (26.85 C, matching c6) and `358.15 K` (85 C, matching G4c's hot ambient where
  MATRIX-A5 leakage is 20-50x larger), across `svt`, `lvt`, and `ulvt`.

### 2. PDN model and frontside vs backside contrast (A4)

MATRIX-A5 ships a backside PDN plan only (`dry/c5/DESIGN.md`, `ambitions.md` 7); it has no frontside PDN plan. To
compare like with like without conflating PDKs:

1. **Primary controlled contrast (same PDN, frontside vs backside heat path):** Every stack is paired with MATRIX-A5's
   backside PDN from C7b (`pg_VDD.sp`, `pg_VSS.sp` solved by `pgspice.solve_network`): `area_L50_p20` (with every bump
   clamped via `c7b_sources.bump_nodes` to undo PDNSim's 10-of-25 source omission found in C7b) for `uniform`, and
   `ring_L50_hotspot` for `hotspot`, with `ring_L50` also solved as a uniform ring reference. This isolates how the
   backside thermal penalty changes `s_crit` and worst IR at temperature through `wf(T)` and `P_leak(T)`. Because
   `area_L50_p20` is area-fed at a fixed 20 um bump pitch, its drop per A/mm^2 is insensitive to die side; `ring_L50`
   is a 50 um block reference whose drop scales as `L^2` (stated as a limit). We also record `c5`'s independent-solver
   base drops beside PDNSim's network so C7b's solver spread stays visible.
2. **Cross-PDK frontside-PDN reference (explicitly labelled):** `fs_kbeol1.2` is also evaluated with `dry/c4`'s ASAP7
   frontside `M1-M6` SPICE network (`pg_{VDD,VSS}.sp`, `J_ref = 1.2197 A/mm^2`), giving a reference point for the
   trade-off between lower backside 25 C IR and higher backside operating temperature.

### 3. Coupled `(P, T, V)` fixed-point loop and `s_crit`

Constants match `gates/g4c/coupled.py`: `V_NOM = 0.70 V`, `T_REF_C = 25.0 C`, `TCR_PER_K = 0.0039 /K`,
`TOL_T_K = 1e-4 K`, `TOL_V = 1e-5 V`, `K_MAX = 10`, `V_FLOOR = 0.5 V`, `T_CAP_K = 1000.0 K`.

At outer iteration `k = 0, 1, ..., K_MAX` (starting from `V_0 = V_NOM`):

1. Scale per-tile dynamic power by `(V_k / V_NOM)^2` and per-tile `c3` leakage by `s * (V_k / V_NOM)` (same first-order
   voltage scaling as `gates/g4c/coupled.py`).
2. Solve the inner thermal fixed point `T_k = T_amb + R @ (P_dyn(V_k) + P_leak(T_k, V_k; s))` with
   `opentsense.thermal.runaway.classify(..., max_it=400, T_cap=T_CAP_K)`. If `status != "converged"` or any entry is
   non-finite, stop immediately with `status = f"thermal_{th_status}"`.
3. Compute die mean temperature `T_mean_c = mean(T_k) - 273.15`, metal resistance factor `wf = 1 + TCR * (T_mean_c - 25)`
   (refuse `wf <= 0`), and current density `J = (P_tot(T_k, V_k) / V_k) / A_die`.
4. Scale the base 25 C PDN drops (computed once via `pgspice.solve_network`) by `wf * (J / J_ref) * arm`:
   `IR_avg = (vdd_avg_0 + vss_avg_0) * wf * (J / J_ref) * arm`,
   `IR_max = (vdd_max_0 + vss_max_0) * wf * (J / J_ref) * arm` (plus `vdd_max_V` and `vss_max_V` separately).
5. Update `V_{k+1} = V_NOM - IR_avg`. If `V_{k+1} < V_FLOOR` or non-finite, stop with `status = "diverged_v"`.
6. If `k >= 1` and `max|T_k - T_{k-1}| <= TOL_T_K` and `|V_{k+1} - V_k| <= TOL_V`, stop with `status = "converged"`.

Arms: `arm = 1.0` (nominal PDN resistance) and `arm = 10.0` (10x IR stress, matching G4c, to verify the outer `(T, V)`
coupling under tens-of-mV droop).

Two margins are bisected over `s in [1e-3, 1e3]` (`rtol = 1e-4`):
- **`s_crit_thermal`:** uncoupled (`V = V_NOM`, `runaway.critical_scale`), directly comparable to c6.
- **`s_crit_from_nominal`:** largest `s` where the full coupled `(P, T, V)` loop converges starting from `V_0 = V_NOM`
  (G4c convention), with the failure mode at `s_hi` (`thermal_runaway` vs `diverged_v`) recorded. A lower-`V` stable
  branch may exist beyond the nominal-voltage thermal fold (not searched here). Because any `s >= s_hi_th` fails at
  `k = 0` (`V_0 = V_NOM`), passing the already-computed thermal bracket `(s_lo_th, s_hi_th)` closes the bracket in 1
  `coupled_loop` probe whenever `V >= V_FLOOR` at `s_lo_th`, and bisects `[lo, s_lo_th]` only if `diverged_v` triggers
  first. If un-damped Picard (`damping = 1.0`, `K_MAX = 10`) oscillates near a steep fold (`not_converged`), the probe
  retries once with damped relaxation (`damping = 0.5`, `k_max = 40`) against the exact un-damped residual
  `|V_nom - IR_avg - V| <= TOL_V`. Any remaining `not_converged` probe aborts the bracket as an error rather than being
  mislabelled runaway (c6 Amendment 1).

## What is reported

Written atomically after each stack to `dry/c7/runs/c7c_v1/c7c.json` (`"complete": true` only if every planned
`(stack, solver)` succeeds; any planned solver failure leaves `"complete": false`, records `failed_solvers`, appears in
the summary, and exits nonzero while keeping the partial JSON, A16/A17) and summarised to `summary.md`:
- Base 25 C PDN metrics (`avg_mV`, `max_mV`, `J_ref`, node/source counts) from `pgspice.solve_network` beside `c5` v3.
- Per `(stack, solver, workload, vt, ambient_K, pdn, arm)`: `status`, iterations, `peak_T_K`, `mean_T_K`, `rho`,
  `V_final`, `wf`, `worst_vdd_mV`, `worst_vss_mV`, `worst_ir_sum_mV` (single-pass `k=0` and final iterate in JSON;
  non-converged rows omit Peak T / Worst IR / BS-FS IR ratio from the summary table), `s_crit_thermal`,
  `s_crit_from_nominal`, `s_crit_from_nominal_mode`, and BS / FS ratios at matching `k_beol`.
- `c4_fs_ref` (ASAP7 M1-M6) is excluded from the headline MATRIX-A5 solver gaps and main FS-vs-BS table and shown under
  its own `Cross-PDK frontside PDN reference` heading.
- Pairwise PACT vs 3D-ICE relative gaps across peak rise, worst IR at temperature, `s_crit_thermal`, and
  `s_crit_from_nominal`.
- Validity check table (below).

## Validity checks (dry; no pass bars)

| # | Check | What it verifies |
|---|---|---|
| 0 | Planned solver failures | Every planned `(stack, solver)` completed; any failure is listed and exits nonzero |
| 1 | 1-D thermal check | Uniform-load mean rise per W within 10% of `c6.one_d_k_per_w` in both PACT and 3D-ICE |
| 2 | `D_4` symmetry + direct 3D-ICE solve | (a) `max\|R_pact - d4(R_pact)\|` on `fs_kbeol1.2` and `bs_kbeol1.2_tc50_kbs71`; (b) `R_ice @ P` vs direct `run_3dice` on off-wedge tile `(11, 3)` and on the converged `ulvt` 300 K hotspot power map |
| 3 | Direct SPICE re-solve + spatial `rho(T)` | Re-solve `pg_{VDD,VSS}.sp` directly via `pgspice.solve_network` with `g / wf(T_mean)` and scaled sinks at a converged fixed point (must match loop IR to `< 1e-12 V`), plus one solve with per-edge spatial `wf(T(x, y))` on the hotspot map to bound the uniform-`T_mean` approximation |
| 4 | Cross-solver agreement (A21) | Max relative gap between PACT and 3D-ICE (MATRIX-A5 PDNs only) on peak rise, worst IR at T, `s_crit_thermal`, and `s_crit_from_nominal` |
| 5 | Analytic 1-tile check | 1-tile `s_crit_thermal` against `runaway.critical_scale_1tile` (`<= 1e-3`) and 1-tile coupled loop against exact scalar fixed-point equation (`<= 1e-9`) |

## Cost estimate (A10, measured 30 Nov in `opentsense:g93a`)

Measured directly on the shared machine (while `m2i-g3` held a heavy slot; `--memory 512m` probe container):

| Unit | Config | Measured wall time | Measured peak RSS |
|---|---|---:|---:|
| Host PDN base (`c7c.py pdn`, 4 grids x 2 nets) | `pgspice.solve_network` | **12.2 s** (`area_L50_p20` 4.2 s, `ring_L50` 2.3 s, `ring_L50_hotspot` 2.8 s, `c4_fs_ref` 2.8 s) | < 300 MB |
| 1 PACT operator (`grid=16`, 256 tiles) | `fs_kbeol0.6` (default BLAS) / `bs_kbeol0.6_tc50_kbs10` (`OMP/OPENBLAS=1`) | **8.97 s** / **3.33 s** | **88.9 MB** / **86.0 MB** |
| 1 3D-ICE basis solve (`grid=16`) | `fs_kbeol0.6` | **0.13 s** | **114.3 MB** (child) |
| 36 3D-ICE `D_4` basis solves (1 full stack) | `bs_kbeol0.6_tc50_kbs10` (`OMP/OPENBLAS=1`) | **3.85 s** | **115.9 MB** (child) |
| 1 thermal `critical_scale` (20 probes) | `fs_kbeol0.6`, 12 `(wl, vt, amb)` cases | **0.27–1.19 s** (8.1 s for all 12) | 88.9 MB |
| 1 `coupled_loop` at `s = s_lo_th` (bracket reuse) | `fs_kbeol0.6`, 12 cases x `arm=10` | **0.09–0.28 s** (1.9 s for all 12) | 88.9 MB |
| All cases on 1 stack (12 `th` + 24 `cpl`, 1-thread BLAS) | `bs_kbeol0.6_tc50_kbs10` | **9.60 s** | **86.0 MB** |

Why v2 took ~48 min on one stack (root cause diagnosed from v2's partial run + probes above):
1. v2 ran 36 redundant 20-probe `coupled_critical_scale` bisections per stack instead of reusing the already-computed
   thermal bracket `(s_lo_th, s_hi_th)` (every single case converged in 1 probe at `s_lo_th`).
2. v2 ran OpenBLAS multi-threaded inside Docker while another heavy container saturated the host CPU, causing severe
   thread-spin contention on thousands of small 256x256 solves. Pinning `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
   MKL_NUM_THREADS=1` eliminated the stall (even cutting PACT operator time from 8.97 s to 3.33 s).

**Projected total for `run_c7c.sh v3` (all 8 stacks x both PACT and 3D-ICE, nothing dropped):**
- Container step: `8 stacks x (3.3 s PACT + 3.9 s 3D-ICE + 2 x ~12 s cases) ≈ 250 s (~4.2 min)` at ~120 MB peak RSS;
  allowing 2–3x shared-machine load margin: **~4–12 min** (well inside the 30 min budget and `--memory 1500m` cap).
- Host PDN + verify + summary: **~20 s**.
- Nothing had to be dropped from the 8-stack x 2-solver plan.

## Architecture lints checked

- **A1:** Every loop exit status is distinct (`converged`, `thermal_runaway`, `thermal_not_converged`, `diverged_v`,
  `not_converged`); single-pass (`k = 0`) and converged final state are stored separately.
- **A3:** Canonical units throughout: um, W, K (deg C only in `_c` names), V, ohm, A; `c7b` DBU scale (`2000/um`) vs
  `c4` DBU (`1000/um`) handled once when reading each SPICE file.
- **A4:** Primary frontside vs backside comparison uses identical footprint, grid, workloads, leakage, ambient, and PDN;
  cross-PDK `c4` frontside PDN is separated and labelled as a reference arm.
- **A6/A7/A8:** Reuses `c4/pgspice.solve_network`, `c6` stack/1-D helpers, `c7a.solver_safe`, `c7b_sources.bump_nodes`,
  `gates/g4c/coupled` constants, and OpenTSense's `response`/`electrothermal`/`runaway`; no module-level execution.
- **A10/A11/A14/A16/A17:** Cost estimated above; `run_c7c.sh` refuses an existing output dir, hashes every staged input
  before and after Docker, runs with a hard timeout and cleanup trap, writes `c7c.json` atomically per stack, and sets a
  positive `complete` end marker.
- **A19:** Uses `c7a.solver_safe` (no dots in 3D-ICE material names) and `c7b_sources.bump_nodes` (clamps every area-feed
  bump); verifies node and source counts on every loaded SPICE netlist.
- **A21/A22:** Two thermal solvers (PACT and 3D-ICE) on a common `16 x 16` grid matching c6's exact `125 x 125 um`
  hotspot geometry; direct 3D-ICE and direct SPICE re-solve checks verify both operators.

## Limits

- Single supply corner (`0.7 V` TT) for `c3` leakage; first-order `V/V_nom` leakage scaling and `(V/V_nom)^2` dynamic
  scaling as in G4c (no multi-voltage MATRIX-A5 Liberty).
- MATRIX-A5 has no frontside PDN plan; the primary contrast holds the backside PDN fixed across FS and BS heat paths,
  while the `c4` frontside PDN is an ASAP7 M1-M6 reference.
- Bulk-Cu `TCR = 0.0039 /K` applied uniformly across PDN layers (thin-film size effects would lower TCR); uniform
  `wf(T_mean)` drives the loop, with one spatial `wf(T(x, y))` check on the hotspot case.
- `G = 16` (62.5 um tiles) vs c6's `G = 32` (31.25 um tiles); the hotspot footprint (`125 x 125 um`) is preserved
  exactly, and `fs_kbeol1.2` / `bs_kbeol1.2_tc50_kbs71` are compared against c6's `32 x 32` record.
