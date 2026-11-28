# G4 dry v1: operators, analytic margin controls and placeholder margins

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Report only. Every power and leakage number below is **PLACEHOLDER**: the power is G2's area-weighted 0.0213 W, split into dynamic power and leakage by G92e's 25 °C leak share (0.00135). The leakage(T) is G92e's TT 0.7 V ASAP7 RVT table, not r1's FF 0.77 V corner. Source: [results/margin.json](results/margin.json), `placeholder_note` and `leak_share_25C`. Draft: [../../draft.md](../../draft.md).

## Analytic controls: pass ([results/control.json](results/control.json))

`runaway.critical_scale` brackets the closed-form s* in all three controls:

| Control | Exact s* | Bracket |
|---|---|---|
| One tile | 421.236 | [421.223, 421.245], rtol 1e-4 |
| Uncoupled two-tier (whole stack, bottom, upper) | from `critical_scale_1tile` | contains it |
| Coupled symmetric two-tier | from r_eff = r_s + r_c | contains it, and per-tier s* exceeds whole-stack s* |

`all_controls_pass: true`. A wrong closed form (r_s alone) fails the control test (mutation check, 22 Nov).

## Operators

| Mesh | R shape | Wall (s) | Peak (private cgroup) | Projected (L88, 1.5×) |
|---|---|---:|---:|---:|
| n16 | 512 × 512 | 42.5 | 0.83 GiB | 1.23 GiB |
| n16v2 | 512 × 512 | 155.3 | 2.12 GiB | 2.34 GiB |

Source: `operators/*/receipt.json` and [run.log](run.log) `EXPECTED_COST`. Both peaks stayed under the 1.5× projection.

## Placeholder margins (s* = leakage scale at which the loop loses its operating point)

| Mesh | Ambient | Peak bottom / upper (K) | ρ at s = 1 | s* stack | s* bottom | s* upper |
|---|---|---|---:|---:|---:|---:|
| n16 | 300 K | 359.77 / 352.45 | 0.0361 | 11.01 | 16.29 | 26.28 |
| n16v2 | 300 K | 359.80 / 352.53 | 0.0362 | 10.98 | 16.26 | 26.18 |
| n16 | 358.15 K | 427.76 / 419.09 | 0.3533 | 1.481 | 1.746 | 2.285 |
| n16v2 | 358.15 K | 427.83 / 419.20 | 0.3547 | 1.477 | 1.741 | 2.273 |

Source: `results/margin.json` `meshes.*.ambients.*`. The per-tier s* scales one tier's leakage and holds the other at 1×.

## Reading it

- **The vertical mesh barely moves the margin.** Whole-stack s* shifts by −0.25% at 300 K, from n16 to n16v2 (`mesh_shift_n16_to_n16v2`). That compares with G2's 0.17 K vertical shift in temperature. The margin is far less mesh-sensitive than the peak.
- **The bottom tier limits the stack** (s* 16.3 against 26.3 at 300 K). Under this placeholder package, heat from the bottom die also crosses the BEOL and hybrid films (G2 dry v2 README). That is a property of the placeholder stack, not a result.
- **The hot-ambient rows extrapolate the leakage table.** G92e's table spans 25–125 °C (398.15 K). At 358.15 K ambient, the operating peaks are already 427.8 K, about 30 K beyond it. `LeakModel` extends the end segment log-linearly there (`opentsense/thermal/electrothermal.py:10-14`). Those margins are unverified until the table covers the range or the owner fixes a different ambient. The 300 K rows stay inside the table: peak 359.8 K, about 86.7 °C.
- **Package warning (not ours):** `electrothermal.py:65` warns of invalid values in the Collatz–Wielandt ratio during bisection probes ([run.log](run.log)). The brackets still converged (20 probes each).
- **Next:** swap in G3 power maps when they exist, and have the owner fix the leakage corner (TT 0.7 V or FF 0.77 V) and the ambient set. ICE-vs-PACT margin floors need a 3D-ICE operator, which is not built yet.
