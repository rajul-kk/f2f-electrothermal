# cert-kt gate registration (10 Dec 2026)

**Question.** On f2fet's F2F stack and real program windows, does silicon k(T) lower the certified runaway margin
s* by at least 1% against fixed k?

**Change measured.** s* (bracket midpoint) of `kt.critical_scale` with k(T) = k0 (T / 300)^-1.3 in silicon, on the
own network, divided by PACT's fixed-k s* (G4b's certificate) for the same unit and ambient.

**Bar (owner, decision 35, 10 Dec: "Drop ≥ 1% (Recommended)").** PASS when that ratio is at most 0.99 on every one
of 12 cases: units crc32 and idle w001-w003 (gates/m3d/runs/dry_v2/power) x ambients 300 K (`a1.3` / `pact`) and
358.15 K (`a1.3@358.15K` / `pact@358.15K`). FAIL otherwise.

**Seen before registering** (`README.md`, record 2026-12-10_kt_dry_v1): on the w000 windows the ratio was 0.9862
(300 K) and 0.9637 (358.15 K); on the default unit 0.9596 and 0.9265. The held-out power files were loaded and
hash-checked only (A26, with cert-pdn's registration); no margin was computed on them.

**Validity (INVALID, not FAIL).** The JSON lacks `complete: true`; any case is missing or raised; a PACT bracket is
not certified; the fixed-k control on the own network differs from PACT's s* by more than 2e-3 on any unit (dry:
at most 6e-4). An INVALID run may be replaced once, into `runs/kt_gate_r2.json`.

**Prediction: PASS**, with the 300 K cases nearest the bar (dry margin 0.4 points).

**Run.** `launch.py ... cert-kt-gate medium 3 ... bash gates/cert/run_kt_gate.sh gates/cert/runs/kt_gate.json`:
6 units x (fixed, a1.3, a1.3 at 358.15 K) plus PACT at both ambients, about 6-7 h (dry rows 6-37 min). Then
`python -B gates/cert/kt_evaluate.py gates/cert/runs/kt_gate.json gates/cert/record/<date>_kt_gate/result.json`.

**Pins** (SHA-256 of the LF bytes):

| File | SHA-256 |
|---|---|
| tools/f2fet/kt.py | 7551d476547328adc1e8221dc521e4e20e1274fa3c24be573554dbf913a43618 |
| tools/f2fet/network.py | 9a10c756cb97e4691494c1a44c44a5cc47ccba023663b06433fd49504adb83d2 |
| gates/cert/kt_dry.py | 5d06bb906b7cf0729a5930de2a613f0feae9911571015cd428afa77f6f51dd97 |
| gates/cert/kt_evaluate.py | f0a8e5bd701ec18832cdbf1b5844de5d372b7716dafd9d7c7c782de3486b8a03 |
| gates/cert/run_kt_gate.sh | 0af46721dd6271b7937088fc0e57bf88e04aae3ceff29d18134f8aa053f1fc22 |

Lints checked: A4 (same unit, stack and ambient on both sides), A14 (new output file), A17 (end marker required),
A26 (inputs loaded before registration; control on the scored units), A31 (bar 11x the bracket width it is judged
with).
