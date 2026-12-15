# a12-swap-resyn: the swap, then slow-tier-aware local resynthesis (draft, 5 Dec 2026)

Task `a12-swap-resyn` (ambition a12). A gate: bar by delegated review (decision 29), registration before the run.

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

## The change (smallest that tests the idea)

| Arm | Start | Resynthesis | New cells' tier |
|---|---|---|---|
| A: swap | M2n's swapped partition (`partition.txt` labels inverted), Pin-3D flow at 1.10 | none | - |
| B: swap + ReSynP3D | as A | ReSynP3D unchanged | its min-cut retier |
| C: swap + aware ReSynP3D | as A | mapped against the 1.10-scaled libraries (`ITL_LIB2D_DIR` pointed at a scaled copy) | min-cut retier, then any new cell on a path within 5% of WNS pinned to the bottom tier |

A against B isolates ReSynP3D. B against C isolates the derate awareness. C is the claim.

## Depends on

- `a12-resyn-baseline` on Ibex (`resyn-ibex-v1-r1`, running): it shows whether ReSynP3D unchanged helps under a
  slow tier at all, and it saves the patched build (`resyn_openroad.tgz`) that each arm here attaches.
- `a12-diffpart-flow` (`a12-dpf-v1-r1`, running): if lp_cut's split recovers much more than 0.094 in the flow, arm
  A's starting point should be that split instead of the swap. This is decided before the dry run.

## Dry run (before any bar)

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
