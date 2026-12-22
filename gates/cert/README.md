# cert: a realistic certified runaway margin (a16 strand 2)

Own sparse thermal network (`tools/f2fet/network.py`), silicon k(T) certificate (`tools/f2fet/kt.py`), mesh band,
supply-network coupling (`tools/f2fet/pdn.py`).

## Silicon k(T), cert-kt (dry, no bar; 10 Dec 2026)

**Result: with silicon conductivity k(T) = k0 (T / 300)^-a, the certified margin s* on f2fet's F2F stack falls by
4.0% (a = 1.3) and 4.7% (a = 1.5) for the default unit, and by 1.4-1.6% for the crc32 and idle w000 windows; at the
358.15 K ambient (a = 1.3) by 7.3% and 3.6%. On the M3D stack (f0) it falls by at most 0.6% at 300 K and 0.9% at
358.15 K.** Every bracket is certified on both sides with relative width at most 8.6e-4. Fixed-k rows on the own
network match PACT's certificate within 0.065%, the parity control. Source: `record/2026-12-10_kt_dry_v1/kt_dry_v1.json`
(`stacks.<stack>.units.<unit>.<variant>.s_star`; ratios to `pact`, or to `pact@358.15K` for the corner).

| Stack | Unit | PACT s* (300 K) | fixed | a 1.3 | a 1.5 | a 1.3, film fixed | PACT s* (358.15 K) | a 1.3 at 358.15 K |
|---|---|---|---|---|---|---|---|---|
| f2f | default | 244.52 | 0.9998 | 0.9596 | 0.9531 | - | 32.50 | 0.9265 |
| f2f | crc32 w000 | 558.09 | 0.9998 | 0.9862 | 0.9837 | - | 64.41 | 0.9637 |
| f2f | idle w000 | 536.56 | 1.0006 | 0.9862 | 0.9837 | - | 62.17 | 0.9637 |
| m3d_f0 | default | 278.42 | 0.9998 | 0.9947 | 0.9938 | 0.9964 | 36.71 | 0.9913 |
| m3d_f0 | crc32 w000 | 628.02 | 0.9998 | 0.9989 | 0.9989 | 0.9989 | 71.67 | 0.9981 |
| m3d_f0 | idle w000 | 604.47 | 0.9998 | 0.9998 | 0.9989 | 0.9998 | 69.26 | 0.9981 |

What ran (`kt_dry.py`, `run_kt_dry.sh`): `kt.Conduction` on the own network (77,440 nodes), Kirchhoff transform in
silicon (and the M3D silicon film unless "film fixed"), certified by `kt.critical_scale` at rtol 1e-3; PACT's bracket
by G4b's `_certified_bracket`. Cost: 8.2 h of wall time over all rows on one medium slot, up to 37 min per row.

Caveats: ratios are midpoints over brackets 8.6e-4 wide, so changes under about 0.1% (most M3D window rows) are at
the resolution; identical ratios across units are the same bisection grid point. Why M3D moves less is not tested
here (a guess: its upper tier is a 0.1 um film, so little heat crosses hot bulk silicon).

## Silicon k(T) gate (registered, owner bar; 10 Dec 2026): FAIL

**On held-out windows crc32 and idle w001-w003, silicon k(T) (a = 1.3) lowers F2F s* by at least 1% in 10 of 12
cases, not all 12 (bar: ratio at most 0.99 on every case, owner decision 35).** idle w001 and w003 at 300 K lose
0.70% (ratio 0.9930). The run is valid: no INVALID rows, fixed-k controls within 2.1e-4 of PACT (limit 2e-3). Source:
`record/2026-12-10_kt_gate/result.json` (`kt_evaluate.py`; `rows`, `largest_ratio`), run output
`runs/kt_gate.json` (`stacks.f2f.units.<unit>.<variant>.s_star`). Registration: `kt_registration.md`, prediction
PASS (wrong). Pins checked after the run: the five pinned files' LF bytes equal the registration.

| Unit | PACT s* (300 K) | a 1.3 / PACT, 300 K | a 1.3 / PACT, 358.15 K |
|---|---|---|---|
| crc32 w001-w003 | 557.8-558.7 | 0.9862 | 0.9637 |
| idle w001, w003 | 737.98 | **0.9930** | 0.9753 |
| idle w002 | 535.65 | 0.9854 | 0.9629 |

What it shows: the k(T) drop shrinks as the window's power falls. The failing windows are the coolest, with the
highest s* (738 against 536-559), so they heat the silicon least at the boundary. At 358.15 K every case drops by
2.5-3.7%. A guess, not tested: the drop follows the temperature rise at the boundary, as RQ7's power ranking would
suggest.

Caveats: identical ratios across units are the same bisection grid point (rtol 1e-3), so differences under about
0.1% are not resolved. The result is about the size of the k(T) effect on low-power windows, not its sign: every
case lowers s*.

## Network parity (record, 10 Dec 2026)

**The own network's tile operator equals f2fet's PACT operator R on all three dry_v2 stacks to a relative 7.0e-8 at
most.** Source: `record/2026-12-10_parity_v1/parity.json` (`parity.py`, run by `run_parity.sh`).

| Stack | Nodes | Max abs diff (K/W) | Max rel diff | Largest R entry (K/W) | Wall (s) |
|---|---|---|---|---|---|
| f2f | 77,440 | 1.07e-4 | 1.9e-8 | 5,633.7 | 113.0 |
| m3d_f0 | 77,440 | 1.10e-3 | 7.0e-8 | 21,062.4 | 94.9 |
| m3d_f1.9e-3 | 77,440 | 1.08e-3 | 7.0e-8 | 20,549.0 | 86.9 |

## Supply-coupling gate (registered, owner bar; 10 Dec 2026): PASS

**On held-out windows crc32 and idle w001-w003, at 300 K and 358.15 K, with G4c's as-built grids and kappa 0.4,
coupling the supply network moves s* by at most 0.164% (bar: under 0.5%, owner decision 34) on all 12 cases.** Source:
`record/2026-12-10_pdn_gate/result.json` (`pdn_evaluate.py`; per-case ratios in `rows`, run output
`pdn_gate.json`). Registration: `pdn_registration.md`, prediction PASS. Controls (A = 0): ratios 0.9996-1.0003, all
inside 1.5e-3. Pins checked after the run: `record/2026-12-10_pdn_gate/pins.sha256` equals the registration.

| Unit | 300 K | 358.15 K |
|---|---|---|
| crc32 w001 | 0.9989 | 1.0003 |
| crc32 w002, w003 | 0.9996 | 1.0003, 0.9996 |
| idle w001, w003 | 1.0010 | 1.0016 |
| idle w002 | 0.9989 | 0.9996 |

Caveats: the changes sit within a few bisection steps (rtol 1e-3) of the controls' own offsets (0.9996-1.0003), so
the gate shows the effect is below 0.5%, not its sign. The default unit, with vectorless activity 0.2, is not a
held-out window; it loses 5.6-6.1% (dry below), so at that activity coupling would fail this bar.

## Supply-network coupling, cert-pdn (dry, no bar; 10 Dec 2026)

**Result: on F2F Ibex, coupling each tier's supply grid into the certificate lowers s* by 5.8% (300 K) and 6.6%
(358.15 K) for the vectorless default unit with leakage held at nominal voltage; for the crc32 and idle windows the
change is about 0.3%. With the measured drain-bias dependence of leakage (DIBL), the default unit's losses shrink to
4.7-6.1%, and the two windows move by -0.1% to +0.5%.** The cause is the upper tier's as-built grid: PDNSim's
own solve at nominal power gives a 34.7 mV VDD drop plus a 40.6 mV VSS rise there, against 6.2 plus 5.4 mV on the
bottom tier (`record/2026-12-10_pdn_v1/export.log`, "Worstcase IR drop"). Its supply enters at 81 nodes against 612 on
the bottom tier (`pdn_dry_v1.json`, `nets.*.sources`). Design: `pdn_draft.md`; owner decision 32 (goals.md) chose both
grids.

Ratio = coupled s_lo / uncoupled s_lo; v1 rows from `record/2026-12-10_pdn_v1/pdn_dry_v1.json` (kappa 0), v2 rows
from `pdn_dry_v2.json` (`units.<unit>.<ambient>.<grid>|kappa<k>.ratio_to_uncoupled`).

| Unit | Ambient | Uncoupled s_lo | As-built, kappa 0 | 0.4 | 1.0 | Sized 10%, kappa 0 | 0.4 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| default | 300 K | 244.45 | 0.9418 | 0.9444 | 0.9527 | 0.9222 | 0.9279 | 0.9367 |
| default | 358.15 K | 32.49 | 0.9342 | 0.9393 | 0.9476 | 0.9105 | 0.9173 | 0.9273 |
| crc32 w000 | 300 K | 557.93 | 0.9969 | 0.9989 | 1.0030 | 0.9657 | 0.9915 | 1.0284 |
| crc32 w000 | 358.15 K | 64.39 | 0.9969 | 0.9996 | 1.0044 | 0.9657 | 0.9976 | 1.0424 |
| idle w000 | 300 K | 536.40 | 0.9969 | 0.9996 | 1.0030 | 0.9657 | 0.9908 | 1.0284 |
| idle w000 | 358.15 K | 62.15 | 0.9969 | 1.0003 | 1.0050 | 0.9657 | 0.9969 | 1.0417 |

Largest tile-mean deficit (VDD drop plus VSS rise) at the coupled boundary, kappa 0 (`max_d_V`): default 77.4 /
93.8 mV as built, 103.2 / 126.0 mV sized; crc32 and idle 7.4-10.2 mV as built, 85.0-105.8 mV sized.

What ran:
- `pdn_export.py`: G4c's preamble (tier nets, supply at the top PDN metal's 9 strap boxes per net) on G3 v3's stage,
  vectorless default activity, then `analyze_power_grid` and `write_pg_spice` per net (35 s, 0.63 GB).
- `pdn_dry.py`: c4's `pgspice` reads each net. Our solve matches PDNSim's voltage file at every one of 10,910-11,316
  terminals per net to 2.9 uV at most (`nets.*.parity_vs_pdnsim.max_abs_diff_v`). `pdn.transfer` reduces
  each tier's VDD plus VSS network to a 256 x 256 tile transfer resistance A. The coupled map and its certificate
  (`pdn.Coupled`, `pdn.critical_scale`) run on dry_v2's f2f operator and units (rtol 1e-3). The `none` grid
  (A = 0) reproduces G4b's bracket: ratio 0.9996 (default, crc32) and 1.0003 (idle), inside rtol.
- The sized grid is A times 1.28 (default) and 9.8-11.1 (crc32, idle): A scaled per unit and ambient so the largest tile
  deficit at the uncoupled s* is 70 mV at 25 C metal resistance (`sized_factor`); with the Cu TCR at that state's
  temperatures it is larger (default: 88.9 mV at 300 K, 105.4 mV at 358.15 K, recomputed by the second review).
- kappa (decades of leakage current per volt of supply): ASAP7 TT RVT BSIM-CMG in ngspice 45.2 (OSDI), nfin 3:
  NMOS 0.97 and PMOS 0.36 at 25 C, 0.31 and 0.40 at 100 C, between 0.6 and 0.7 V
  (`record/2026-12-10_kappa_v1/ioff.txt`, `kappa/run_ioff.sh`). 0.4 and 1.0 are chosen sensitivity cases: 0.4 is
  near the hot PMOS, 1.0 near the cold NMOS; the hot NMOS (0.31) lies below both, so kappa 0.4 can overstate its
  DIBL relief slightly.

Caveats:
- Ratios move on the bisection's grid (rtol 1e-3), so changes under about 0.1% are at its resolution; the
  identical 0.9969 and 0.9657 of crc32 and idle are the same grid point.
- With kappa > 0 the runaway side is loose (leakage taken at the 0.5 V floor), so s_hi stays at the search's upper
  end; the claim is the safe end, s_lo.
- Model choices: Cu TCR at each tier's hottest tile (per-edge TCR makes node drops non-monotone in conductances); the
  grid's Joule loss is attributed to the tiles whose current causes it (i_t d_t, exact in total); supply at the top
  PDN straps, as in G4c (an IR lower bound); no power switches (Ibex has none).
- Three powered tiles (global 112, 256, 287) hold no PDNSim sink node, so their current loads no grid: 0.7 uW of
  dynamic power for default and 1.1 uW for crc32, about 1e-5 of the total, below the bisection's resolution.
- The as-built grid's current pattern is the default unit's; for crc32 and idle the tile weights inside A are the
  default activity's, their tile totals their own.

## Mesh band (dry, no bar; 10 Dec 2026)

**Result: on f2fet's F2F stack, for the eight G3 v3-tt workload windows plus the default case, the largest observed
change of the certified margin s* (bracket midpoints) from the n16 to the n32 lateral grid is about 0.023% (every
bracket certified at both; the endpoints allow up to 0.0237%), and the largest observed die peak-rise changes are
about 0.18% from n16 to n32 and 0.12% from n32 to n64. The changes are too small and too irregular for the planned geometric band:
the rise ratio (n64 - n32) / (n32 - n16) fell outside [0, 1) on every unit, so no extrapolated band is claimed.**

Source: `record/2026-12-10_mesh_band_v1/mesh_band_v1.json` (`units.<unit>.16|32.s_star`, `rise_K`, `band`).

| Unit | s* n16 | s* n32 | change |
|---|---|---|---|
| default | 244.460 | 244.517 | +0.023% |
| crc32 w000-w003 | 557.8 to 558.6 | 557.9 to 558.7 | +0.017% each |
| idle w000, w002 | 536.689, 535.601 | 536.782, 535.694 | +0.017% |
| idle w001, w003 | 738.050 | 738.134 | +0.011% |

| Peak rise change (largest over dies and units) | Value | Where |
|---|---|---|
| n16 to n32 | -0.18% | default, upper die |
| n32 to n64 | -0.12% | default, upper die |

What ran (`mesh_band.py`): the F2F stack from `f2fet.stack_power._f2f_stack(n)` built as the
own network (77,440 / 306,944 / 1,222,144 nodes at n16 / n32 / n64; `grids`). s*: G4b's dense certificate on the tile
R, each column solved by CG preconditioned with Ruge-Stuben multigrid (relative tolerance 1e-10). Rises: one CG solve of the unit's dynamic plus anchor-leakage
power. G3 maps load at 32 x 32 and are split evenly above that, so n16 to n32 also sharpens the power map, while
n32 to n64 changes only the mesh.

Cost: network, multigrid setup and R build 697 s at n16 and 13,343 s at n32 (`grids.setup_s`); peak RAM was not
measured (the run held a 2 GB slot).

Caveats:
- One stack (F2F) at fixed k; the M3D stack and k(T) were not meshed.
- The planned band needed the rise differences to shrink geometrically. At changes of 1e-4 relative they change sign
  between dies and grids, so the observed n16 to n32 change of the s* midpoints (about 0.023%, mesh and power map refined together) is the
  evidence, not an extrapolation or a bound.
