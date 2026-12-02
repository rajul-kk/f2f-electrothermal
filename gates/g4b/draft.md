# G4b draft: does the left-Perron ranking separate from the leakage ranking on two tiers?

Written 24 Nov 2026. Status: **bars fixed by the owner (see the end); registered in registration.md**. The bars below were proposals; the owner fixed them before
registration. The dry probe reads only G3's dry (train) units (`v3-tt`: default, crc32 w000-w003, idle w000-w003),
never the sealed v4 test windows.

## Question

At the runaway boundary of the two-tier Ibex stack (G4), which tiles set the margin? On single dies the FYP's G101
found the left-Perron ranking only tied the top-leakage ranking (12 of 12 windows), under a perturbation that scales
leakage. [goals.md C](../../goals.md) asks whether two tiers, where `R^T y` can differ between tiers, separate the
rankings under a perturbation of equal power per tile.

## Theory (why the perturbation decides the ranking)

G4's loop is `F(T, s, p) = T - T_amb - R (P_dyn + p + s L(T)) = 0`, with `L` the unscaled leakage and `s` the
leakage scale. At the saddle node `s*`, the Jacobian `J = I - R diag(s L'(T*))` is singular. Its left null vector is
the left Perron vector `y` of `M = R diag(D)`, `D = s* L'(T*)`. Implicit differentiation gives
`ds*/dθ = -(y^T ∂F/∂θ) / (y^T ∂F/∂s)` (Greene, Dobson and Alvarado 1997; FYP G101 registration). With `z = R^T y`:

- **Equal added power** `δ` on a tile set `S` (`∂F/∂p_j = -R e_j`):
  `Δs* ≈ -δ Σ_{j∈S} z_j / Σ_k z_k L_k(T*)`. The tiles that set the margin are ranked by `z` alone.
- **Leakage scaled** by `(1 + e)` on `S`: `Δs*/s* ≈ -e Σ_S w / Σ w`, with `w = z ⊙ P_leak(T*)` (G101). This
  favours leaky tiles by construction, which is why it could only tie the leakage ranking on one die.

So the test that can separate the rankings is the equal-power one: the top-`z` set maximises the first-order drop
by construction, and the empirical questions are (a) whether the measured drop of the top-`z` set beats the
top-leakage and hottest sets by more than the bisection tie, and (b) whether the first-order law sizes it.

## Design

- **Operator and power:** G4 dry v1's `n16` operator (`R` 512 × 512, `R_sha256 e96fa5bc…`), G3 power dry v3 (TT)
  maps coarsened to 16 × 16 per tier, G92e's ASAP7 RVT leakage curve normalised at 25 °C. All loaded through G4's
  pinned loaders (`gates/g4/dry_loop.py`: `load_verified_operator`, `load_g3_unit_power`, `load_g92e_rvt_curve`).
- **Boundary:** G4's certified stack bracket (`_certified_bracket`, rtol 1e-5 here, so a tie is 2e-5), the
  lowest fixed point `T*` at `s_lo` (Newton, or Picard where `classify` falls back; `picard_it` recorded from the
  fixed code on), `z` as the right Perron vector of `R^T diag(D)` and the right Perron vector `x`, both
  by the Collatz-Wielandt power iteration (`electrothermal.perron`).
- **Sets** of `k = 26` tiles (5% of 512): top `z`, top `w`, top `P_leak(T*)`, top `T*`, top `D`.
- **Perturbations** per set, each re-bracketed in `[0.5 s*, 1.5 s*]`:
  - equal power: `δ = 1%` of the total power at `T*`, split evenly over the 26 tiles;
  - leakage × 1.1 (G101's).
- **Units:** 9 dry units × 2 ambients (300 K, 358.15 K) = 18 cases. Gated run: G3's 16 sealed test windows + default
  (`v4-tt-test`), as G4.

## Dry probe (`dry_perron.py`, `runs/dry-v1/`)

Run 24 Nov, `rc=0` (`record/2026-11-24_dry_v1/run.log`), 18 of 18 cases, 67-337 s per case (`wall_s`). Every number
below is from `record/2026-11-24_dry_v1/summary.json` (copy of `runs/dry-v1/summary.json`) (`units.<unit|ambient>.sets.<set>.{power,leak}`). That run predates the
review fixes (pins, settings check, `R_min`/`D_min`, `zlow`); `runs/dry-v1-check/` reruns 2 units with the fixed
code for identity (A15).

| Check | Result over 18 cases |
|---|---|
| Brackets certified (base + 10 per case) | 18 of 18 |
| Equal power: `drop(z) - drop(leak)` | +2.96e-4 to +6.54e-4 (tie 2e-5) |
| Equal power: `drop(z) - drop(hot)` | 0 to +8.3e-6 on the 16 workload cases; +3.3e-5 / +4.1e-5 on `default` |
| Equal power: `drop(z) - drop(w)` | +1.65e-5 to +2.73e-4 |
| Equal power: `drop(z) ≥ drop(set)` for every set | 18 of 18 (minimum difference 0) |
| First-order law, `z` set: `|drop - pred| / drop` | 0.007-0.042 (max on `default` nominal) |
| Leakage x1.1: `w` set's drop is the largest | 18 of 18 (G101's law replicates on two tiers) |
| Leakage x1.1 law, every set: `|drop - pred| / drop` | at most 0.0018 |

What separates the rankings:
- `z` is nearly flat within a tier, and the upper tier's mean `z` is 0.853-0.866 of the bottom's
  (`z_tier_ratio`). So the top-26 `z` set is all bottom-tier tiles (`bottom_share` 1.00 in every case).
- The top-leakage set takes some upper-tier tiles (`bottom_share` 0.62-0.88 over the 18 cases, e.g. 0.85 `default` nominal, 0.88
  `crc32/w000` nominal, 0.65 `idle/w001` nominal). That costs it 3-6.5e-4 of drop.
- The hottest set is also all bottom-tier (1.00). It shares only 10-16 of 26 tiles with `z` (`overlap.hot`). On
  the 16 workload cases its drop matches `z`'s within one bisection step (0 to 8.3e-6). On `default` (vectorless
  power) `z` beats it by 3.3e-5 / 4.1e-5, above the tie.
- Dry answer to the question: on two tiers the left-Perron ranking separates from the leakage ranking, as
  predicted, mostly through the tier choice. The `z` - `leak` gap is 3-6.5e-4, while `z` beats other all-bottom
  sets by at most 4.1e-5. Against the other all-bottom sets, within-tier variation of `z` clears the tie in 5 of 18 cases:
  - against `hot` on `default` nominal and hot;
  - against `w` (all bottom there) on `default` nominal (+2.44e-5) and on `crc32/w000` nominal, `crc32/w001` hot
    and `crc32/w002` nominal (+2.47e-5 each).
  On real workloads, temperature picks tiles about as well as `z` within the hot tier. No all-bottom `leak` set was
  run, so the split between tier choice and within-tier ranking is an estimate, not measured.
- `leak` and `slope` pick the same 26 tiles in 18 of 18 cases (`overlap.slope` 26).
- **Identity and control (`record/2026-11-24_dry_v1/check_summary.json`, fixed code, `default` + `crc32/w000`, both
  ambients, `complete: false` by design).**
  - A15: the base bracket, the five original sets' tiles, and both perturbations' results are identical to
    dry-v1 in 4 of 4 cases.
  - Can-fail control: the bottom-`z` set (`zlow`, all upper-tier tiles) loses to `leak` by 2.0e-3 to 3.4e-3, so bar
    (a1) can fail. Its equal-power first-order error is 0.009-0.024, so the law also holds where `z` is low. Its
    leakage-x1.1 error is 0.005-0.023, larger than the five original sets' because its drop is small (about 2.3e-4).
  - `R_min` = 2,360 > 0. `D_min` = 0 in all 4 cases, so `M` has zero columns on some tiles. The likely cause, tiles
    with no leaking cells, is unverified (per-tile `D` is not stored). The Perron brackets still close (no error
    raised).
  - `picard_it` = 0 in all 4: `T*` at `s_lo` is Newton's fixed point.
- **Boundary temperatures leave the leakage table at 358.15 K.** `peak_T_K` at `s_lo` is 342.0 K (`crc32/w000`)
  and 371.9 K (`default`) at 300 K ambient, inside G92e's table (to 398.15 K). At 358.15 K it is 406.1 K and 433.4 K,
  outside it, so every hot-ambient boundary in the check rests on end-segment extrapolation of the leakage curve.
  dry-v1 did not record `peak_T_K`; that the other hot-ambient units also leave the table is likely but unverified.
  This applies to G4's hot-ambient `s*` as well. G4 README states the out-of-table caveat only for the nominal
  (`s = 1`) fixed point.
- The right Perron peak differs from the `T*` peak in 8 of 18 cases (`peak_x_tile` vs `peak_T_tile`; G5's
  question).

## Proposed bars (owner to fix; every gated window and ambient)

- **Validity (INCONCLUSIVE, not FAIL):** every bracket certified (upper solution at `s_lo`, Tarski runaway at
  `s_hi`, no unconverged probe); Perron brackets close; `R ≥ 0`, `D ≥ 0`.
- **(a) Separation, split in two** (second review, 24 Nov: on the dry workload cases `z` and `hot` both pick
  bottom-tier tiles where `z` is nearly flat, and `drop(z) - drop(hot)` is about 8e-6, under the 2e-5 tie, so
  "beats hot" would fail by construction):
  - (a1) inter-tier separation from leakage: `drop(z) ≥ drop(leak) + 2e-5` in every case;
  - (a2) non-inferiority: `drop(z) ≥ drop(set) - 2e-5` for every baseline set (hot, w, slope).
  Whether `z` also beats `hot` strictly is reported, not gated, unless the owner wants it gated with a finer rtol
  or a larger `δ`.
- **(b) First-order law:** for the `z` set under equal power, `drop > 2e-5` (G101 amendment 2's premise) and
  `|drop - pred| / drop ≤ 0.25`. The dry error is far smaller (see results), so 0.25 is loose. A tighter tolerance
  is an owner choice.
- **Can-fail control (A15 spirit, proposed):** a bottom-`z` set (the 26 tiles with the lowest `z`) under equal power
  must miss bar (a1) against `leak`, which shows bar (a1) can fail. It is not in dry-v1; it costs 2 brackets per
  case.
- **(c) G101 replication on two tiers:** under leakage scaling, `drop(w) ≥ drop(set) - 2e-5` for every baseline set.
- **Reported:** overlaps between sets, the share of each set on the bottom tier, `z`'s upper/bottom mean ratio, the
  right Perron peak against the `T*` peak (G5's question), wall time.

A fail of (a) means the left-Perron ranking does not pick different margin-setting tiles from leakage or temperature
even on two tiers, and G5 loses its reason to place sensors by `x`/`z`.

## Lints checked

- **A2:** inputs come through G4's authenticated loaders (operator receipt + `R` sha, G3 manifest + unit receipt +
  maps sha, G92e sha); the summary records every sha.
- **A4:** every set in a case gets the same `δ`, the same bracket bounds and the same rtol, so drops compare like with
  like.
- **A6/A8:** the physics is OpenTSense's (`runaway`, `electrothermal`) and G4's (`_certified_bracket`), imported, not
  copied; the probe only adds set selection and perturbation.
- **A9:** the dry unit list is G4's `G3_POWER_SOURCES["v3-tt"]`; test units are refused by name.
- **A10:** cost measured on the dry probe (`wall_s` per case) before any gated run is sized.
- **A11/A17:** run detached through `with_slot.sh`; one json per (unit, ambient), written atomically, done ones
  skipped.
- **A14:** `runs/dry-v1`; a rerun gets a new name.
- **A21:** PACT's operator only; G2 measured the ICE-PACT gap (≤ 0.049 K peak, G2 README), not re-tested here.
- **A25:** every number in the results section cites `record/2026-11-24_dry_v1/` (copies of `runs/dry-v1*/summary.json` and the logs).

## Caveats

- The probe runs on the host Python with OpenTSense on the path (HEAD recorded at launch), not in G4's pinned image.
  The gated run uses the image, as G4 did.
- `n16` only; n16 → n16v2 moved `s*` by at most 0.25% in G4 dry v3 (`gates/g4/record/2026-11-23_dry_v3/README.md`)
  and 0.21% in the gated G4 run (`gates/g4/README.md`).
- The default (vectorless) arm at 358.15 K peaks at about 403 K, past G92e's table end (398.15 K), so its leakage is
  end-segment extrapolation (G4 README). Each case now records `peak_T_K` (fixed code; dry-v1 predates it).
- `total_power_W` and `δ` are at the boundary (`s_lo`), where leakage exceeds the dynamic power, not at nominal.
- `R ≥ 0` and `D ≥ 0` are checked by the fixed code (`R_min` in the summary, `D_min` per case); dry-v1 ran before
  that check. `D ≥ 0` holds by construction there, because G92e's curve is strictly increasing
  (`load_g92e_rvt_curve` refuses otherwise) and `LeakModel` interpolates log-linearly.
- First-order law at a finite `δ`: 1% of total power is small, but the boundary is a fold, so curvature terms can
  matter; bar (b) tests it.

## Open for the owner

1. Bar (a): keep the split (a1 vs leak in every case, a2 non-inferiority), or also gate "z beats hot"? In the dry data that
   fails on all 16 workload cases (z and hot both pick the bottom tier; gap 0 to 8.3e-6 against a 2e-5 tie) and
   passes only on `default`.
2. Bar (b) tolerance: 0.25 as G101, or tighter (dry error at most 0.042)?
3. Hot ambient: both hot-ambient boundaries checked sit past G92e's 125 °C table end (406.1 and 433.4 K, 2 of 9
   units; the cooler idle sleep windows were not checked). Gate both
   ambients with the extrapolation stated, gate 300 K only and report 358.15 K, or first extend G92e's table to
   175 °C (a leaklib run; the 5-temperature RVT table took 4,171-4,427 s, G92e README line 7, and more
   temperatures cost more)?
4. Keep the `zlow` control in the gated run (2 extra brackets per case)?

## Owner decisions (24-25 Nov 2026)

The owner wrote "do recommended" in the Neon review thread on 24 Nov, accepting the recommended answer to each
question above. On 25 Nov the owner answered one more question directly.
1. Bar (a): keep the split. a1 requires `z` to beat `leak` by at least 2e-5 in every gated case. a2 requires that
   `z` never loses to `hot`, `w` or `slope` by more than 2e-5. `z − hot` is reported, not gated.
2. Bar (b) tolerance: 0.10.
3. Ambient: gate 300 K only; report 358.15 K with the table-extrapolation caveat.
4. Keep `zlow` in the gated run.
5. (25 Nov) A can-fail control that does not fail makes the verdict **INCONCLUSIVE**: if `zlow` beats `leak` by
   2e-5 or more in any gated case, the verdict is INCONCLUSIVE. The same rule applies to F44's Control 2.

These are fixed in [registration.md](registration.md).
