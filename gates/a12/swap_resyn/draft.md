# a12-swap-resyn: the swap, then slow-tier-aware local resynthesis (draft, 5 Dec 2026)

Task `a12-swap-resyn` (ambition a12). A gate: bar by delegated review (decision 29), registration before the run.

**Outcome (13 Dec): closed without a gated run (decision 40).** The threshold sensitivity section below shows that
moving 3 to 14 cells between tiers shifts tpu's WNS by -320 to +373 ps, more than any gain measured here, so one
flow run per arm cannot answer the question. The result is that finding; the Ibex gate was not registered.

## Question

On tpu with a 1.10x slower upper tier, M2n's whole-partition swap recovered 0.094 of the timing loss (bar 0.50,
FAIL; `gates/m2/m2n/gated/record/2026-12-04_gated-v1-r1`). Does ReSynP3D's local resynthesis, run after the swap
with the slow tier in its delay model, recover more than the swap alone?

## Why ReSynP3D unchanged cannot see the slow tier

| Where (ReSynP3D 9abf369) | What it does | Effect on a slow upper tier |
|---|---|---|
| `resynp3d/itl/itl_platform.sh:51-110` | maps the cone with the 2D libraries: `x.upper.lib` becomes `x.lib` from the 2D platform | ABC sizes and maps every new cell as if it sat on the fast tier |
| `resynp3d/itl/itl_hook.sh:101` (`ITL_TIER_COST`) | arrival penalty on inputs that cross tiers | a crossing cost, not a per-tier delay |
| `--retier-netweight sta` | net weights from the flow's STA, which reads the scaled upper libraries | the only place the slowdown shows, after mapping |

The cone's arrival and required times (`--phys-spec arrival+load+required`) come from the flow's STA, so the
critical cone is chosen correctly. Only the mapping and the tier choice of the new cells ignore the derate.

## The change (5 Dec; arm C revised 12 Dec, below)

| Arm | Start | Resynthesis | New cells' tier |
|---|---|---|---|
| A: swap | M2n's swapped partition (`partition.txt` labels inverted), Pin-3D flow at 1.10 | none | - |
| B: swap + ReSynP3D | as A | ReSynP3D unchanged | its min-cut retier |
| C: swap + aware ReSynP3D | as A | mapped against the 1.10-scaled libraries (`ITL_LIB2D_DIR` pointed at a scaled copy) | min-cut retier, then any new cell on a path within 5% of WNS pinned to the bottom tier |

A against B isolates ReSynP3D. B against C isolates the derate awareness. C is the claim.

## Dry run (12 Dec 2026, revised after both dependencies returned)

Both dependencies are back. a12-diffpart-flow's lp_cut split made the routed design slower (recovery -1.44,
`gates/a12/diffpart/README.md`), so arm A starts from the swap as planned. a12-resyn-baseline on tpu (r2) showed the
hook works on tpu (1,928-cell cone, CEC equivalent) and that ReSynP3D unchanged at 1.10 already ends 176 ps better
than Pin-3D at 1.00, so its gain at 1.10 mixes a general improvement with slow-tier recovery. The dry run adds the
arm that splits them.

Arm C changes from the 5 Dec plan: it keeps the 2D mapping libraries and only pins new cells to the fast tier.
Mapping against the 1.10-scaled libraries would scale every candidate cell's delay alike, which barely changes what
ABC picks, and a cone mixes both tiers (r2: 1,318 upper, 610 bottom). The tier choice is where the slowdown can be
used: `fast_tier_pin.patch` (12 lines in `itl_def_rewrite.py`, after the retier step) moves every new cell on a net
with criticality >= `ITL_FAST_CRIT` (0.9, weight >= 829 of 1,000 under ReSynP3D's `base=100, alpha=9, gamma=2`) to
the bottom tier, and records `fast_tier_pin` and `cut_after_pin` in the hook summary. Unset or 0, it does nothing.

`run_swap.sh`, two Kaggle CPU sessions in parallel, both from r2's seed (attached, sha256-pinned) so every arm
shares r2's starting netlist and partition:

| Session | Arm | Flow | Partition | Upper tier | Purpose |
|---|---|---|---|---|---|
| s1 | A | pin3d | swapped (M2n's orientation patch) | 1.10 | the swap alone in this flow |
| s1 | B | resynp3d | swapped | 1.10 | A + ReSynP3D unchanged |
| s1 | C | resynp3d + fast-tier pin | swapped | 1.10 | B + the slow tier in the tier choice |
| s2 | N1 | pin3d | as r2 | 1.10 | repeat of r2's arm: noise floor of the flow |
| s2 | N2 | resynp3d | as r2 | 1.10 | repeat of r2's arm: noise floor with the hook |
| s2 | R0 | resynp3d | as r2 | 1.00 | ReSynP3D's general gain with no slowdown |

Statistic: minimum period (780 ps - sign-off reg2reg WNS). Recovery against r2's Pin-3D 1.00 and 1.10 arms uses
M2n's formula. The bar (after the dry run, decision 29's delegated review) is on C against B, judged against
the N1/N2 spread. Cost: about 7.5 h per session (r2's arms: 2.0-2.9 h each), 0 GPU hours.

## Dry-run results so far (13 Dec)

`summarize.py` over the pulled records (`runs/swres-tpu-v1-s<1-3>-r1/record`, hashes checked against each
`complete.txt`). Minimum period = 780 ps - sign-off reg2reg WNS.

| Arm | Flow | Partition | Upper tier | Pin crit | WNS (ps) | TNS (ps) | Failing | Min period (ps) | Cross-tier nets |
|---|---|---|---|---|---:|---:|---:|---:|---:|
| N1 | pin3d | as r2 | 1.10 | - | -871.41 | -497,834 | 1,486 | 1,651.41 | 295 |
| A | pin3d | swapped | 1.10 | - | -841.47 | -470,845 | 1,390 | 1,621.47 | 292 |
| N2 | resynp3d | as r2 | 1.10 | - | -585.73 | -262,089 | 1,197 | 1,365.73 | 323 |
| B | resynp3d | swapped | 1.10 | - | -699.61 | -384,408 | 1,445 | 1,479.61 | 294 |
| K | resynp3d | as r2 | 1.10 | 0.9 | -350.66 | -123,170 | 1,167 | 1,130.66 | 422 |
| C | resynp3d | swapped | 1.10 | 0.9 | -601.87 | -319,339 | 1,455 | 1,381.87 | 530 |
| R0 | resynp3d | as r2 | 1.00 | - | -178.34 | -25,289 | 634 | 958.34 | 301 |

- N1 and N2 equal r2's arms to the last digit: the flow is deterministic on identical inputs.
- The swap helps Pin-3D (+30 ps) but hurts ReSynP3D (B is 114 ps behind N2), so the swap is not the right start.
- The pin helps on both partitions: K +235 ps over N2, C +98 ps over B. Against ReSynP3D's own slowdown loss
  (R0 to N2, 407 ps) K recovers 0.58. K moved only 24 of its 101 pinned cells (most were already on the bottom
  tier) and still changed WNS by 235 ps, so how far any small change moves this flow is not yet known.
- s1's C ran out of budget in CTS (swapped arms took 4.1-4.3 h against 2-3 h); s3 reran it.

s4 measures that sensitivity: the same rule at criticality 0.99 (a near-null nudge), 0.95 and 0.8.

## Threshold sensitivity (s4, 13 Dec): the flow's response to a few moved cells exceeds the effect

`swres-tpu-v1-s4-r1` (pulled with hashes, run id and script checked; `summarize.py`, every arm's checks ok):

| Arm | Pin crit | Cells pinned / moved | WNS (ps) | Change vs N2 (ps) | Failing | Cross-tier nets |
|---|---|---|---:|---:|---:|---:|
| N2 | - | - | -585.73 | 0 | 1,197 | 323 |
| P99 | 0.99 | 3 / 3 | -212.25 | +373.48 | 518 | 335 |
| K95 | 0.95 | 14 / 14 | -905.73 | -320.00 | 1,666 | 391 |
| K | 0.9 | 101 / 24 | -350.66 | +235.07 | 1,167 | 422 |
| K80 | 0.8 | 208 / 59 | -391.05 | +194.68 | 1,318 | 555 |
| R0 (1.00) | - | - | -178.34 | +407.39 | 634 | 301 |

- Moving 3 cells gains 373 ps, nearly all of the slow tier's 407 ps loss; moving 14 loses 320 ps. The response is
  not monotone in the number of cells moved, so the flow, not the rule, sets these numbers.
- Under decision 39's validity rule the tpu dry data is INVALID: the WNS range over K95, K, K80 is 554.39 ps, 2.4x
  K's 235.07 ps gain (the rule allows 0.5x).
- One run per arm cannot separate a tier-choice effect from this chaos. The same caveat reaches a12-resyn's
  single-run recoveries (Ibex 0.48, tpu 2.61): a perturbation of a few cells moves WNS by more than either gain.

## Depends on (5 Dec)


- `a12-resyn-baseline` on Ibex (`resyn-ibex-v1-r1`, running): it shows whether ReSynP3D unchanged helps under a
  slow tier at all, and it saves the patched build (`resyn_openroad.tgz`) that each arm here attaches.
- `a12-diffpart-flow` (`a12-dpf-v1-r1`, running): if lp_cut's split recovers much more than 0.094 in the flow, arm
  A's starting point should be that split instead of the swap. This is decided before the dry run.

## Dry run plan (5 Dec, replaced by the 12 Dec section)

One Kaggle session: arms A and B on tpu with ReSynP3D's own TaiWei (9e8b632e) at 1.10, plus A at 1.00 for the loss.
That gives the noise floor (A repeated against M2n's gated A, both on the same partition) and B's effect. Arm C is
built only if B shows the cone selection works on tpu (its hook log reports a resynthesised cone).

## Lints checked

- A4 (like with like): ReSynP3D's TaiWei 9e8b632e is 44 commits behind our 51a19d6, so arm A is re-run on it and
  not taken from M2n.
- A9 (one source): the recovery formula is M2n's `evaluate.py`, not re-derived.
- A10 (cost): measured on the dry run before the bar.
- A18 (parity): already shown on `dynamic_node`.
- A21 (ours in a third-party path): arm C's scaled library copy and its pin rule are named and hashed.
- A29 and A30 (read the source; the first stage that reads an edit): `ITL_LIB2D_DIR` is read by
  `itl_platform_derive`, before mapping (`itl_hook.sh:258-270`).
- A31 (noise floor): measured on the same recovery statistic.

## Open

- tpu run time under ReSynP3D's flow (their largest design took about 3 h and 16 GB; tpu's flow took 8,192 s on
  ours with detailed routing to iteration 20, `gates/m2/m2n/gated/record/2026-12-04_gated-v1-r1/steps.log`; theirs
  stops at iteration 0).
- Bar: set by delegated review after the dry run, on recovery of C against A.
