# cert-pdn gate registration (10 Dec 2026)

**Question.** On F2F Ibex with G4c's as-built per-tier supply grids, does coupling the supply network into the
certified runaway margin leave s* within 0.5% on real program windows?

**Change measured.** s_lo of the coupled certificate (`tools/f2fet/pdn.py`, `pdn_draft.md`), as-built grid, kappa 0.4,
against G4b's uncoupled s_lo on the same unit, operator and ambient (`ratio_to_uncoupled`).

**Bar (owner, decision 34, 10 Dec: "|ratio-1| < 0.5%").** PASS when |ratio - 1| < 0.005 on every one of 12 cases:
units crc32 and idle w001-w003 (gates/m3d/runs/dry_v2/power) x ambients 300 K and 358.15 K. FAIL otherwise.

**Seen before registering** (`README.md`, record 2026-12-10_pdn_v1): the w000 windows of both programs moved by
-0.11% to +0.03% at kappa 0.4; the default unit by -5.6% and -6.1%. The held-out windows' power files were loaded and
hash-checked by the loader only (A26); no margin was computed on them.

**Validity (INVALID, not FAIL).** The run's JSON lacks `complete: true`; kappas is not [0.4]; any case missing; the
control (`none` grid, A = 0) ratio differs from 1 by more than 1.5e-3 on any case (dry controls: 0.9996, 1.0003).
An INVALID run may be replaced once, into `runs/pdn_gate_r2`.

**Prediction: PASS.** The windows draw about a tenth of the default unit's upper-tier current, so their deficit at
the boundary stays near 7-10 mV, as for w000.

**Run.** `with_slot.sh <repo> cert-pdn-gate light 1 ... bash gates/cert/run_pdn_dry.sh gates/cert/runs/pdn_export_v1
gates/cert/runs/pdn_gate 0.4 crc32__w001 crc32__w002 crc32__w003 idle__w001 idle__w002 idle__w003`, about 15 min
(dry: 6 min for 3 units). Then `python -B gates/cert/pdn_evaluate.py gates/cert/runs/pdn_gate/pdn_dry.json
gates/cert/record/<date>_pdn_gate/result.json`.

**Pins** (SHA-256 of the LF bytes):

| File | SHA-256 |
|---|---|
| tools/f2fet/pdn.py | 6d3001779a3eac12bab7ffae89cce1544ffb4c7ee660cfec475b5c6ed54e5b10 |
| gates/cert/pdn_dry.py | ac9f7748519217383bda5efba52d476f82fd007f1a5aee09b8bef0bc8d4924b0 |
| gates/cert/pdn_evaluate.py | 5540c022dcc41d6246932bb7a39caee177fc479c204eb4afb16e2538a7e3f730 |
| gates/cert/run_pdn_dry.sh | c9f853b331f81e9a44e7e4e6e38db3050f507b08b1d07088f4a54b9ac3f01e4c |
| PDN export (pg_*.sp, v_*.csv) | `record/2026-12-10_pdn_v1/large_files.sha256` |

Lints checked: A4 (same units, operator and ambient on both sides of the ratio), A14 (gated run in a new folder),
A17 (end marker required by the evaluator), A26 (held-out inputs loaded before registration; control checked on the
scored rows).
