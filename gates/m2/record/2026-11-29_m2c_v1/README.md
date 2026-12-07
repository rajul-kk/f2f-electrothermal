# M2c pitch: PASS (Ibex 0 DRC markers, from G1b's 99)

Run `m2c-v1-r1`, Kaggle CPU, pushed 28 Nov 2026 20:30 local under [the registration](../../m2c/registration.md)
(bar set by delegated review, not by the owner). Evaluated with the registered `evaluate.py`:
[result.json](result.json), verdict **PASS**, no control failed (`problems` empty).

## Verdict

| Quantity | G1b (`gates/g1b/record/v1/result.json`) | M2c (`result.json`) |
|---|---|---|
| Ibex final DRC markers | 99, all `hb_layer` Cut Spacing | **0** (bar: 0) |
| gcd final DRC markers (reported) | 72 | 0 |

With the inter-tier cut's three spacing rules at a 0.064 um pitch instead of 1.0 um, and nothing else changed, the
flow finishes Ibex and gcd with no DRC markers of any rule or layer.

## The controls

Every registered validity check passed: G1's replicate checks (seal, identity, build pins, environment, DRC count
agreement between summary, route log and report), the sealed patched LEF's own hash and the three-line diff, the
patched LEF loaded in both cases' `5_1_grt.log` and `6_report.log`, partition inputs and outputs equal to G1b's
(six hashes), split-topology lines all accounted for with no violation, and Ibex's 412 inter-tier vias against its
375 nets joining both tiers.

## Reported, not barred

| Metric | gcd G1b -> M2c | Ibex G1b -> M2c |
|---|---|---|
| Routed wirelength (um) | 1000.43 -> 1002.73 | 92933.19 -> 92981.69 (+0.05%) |
| Setup WNS (ps) | -7.10 -> -7.41 | -10.93 -> **-16.22** |
| Setup TNS (ps) | -15.47 -> -15.45 | -162.89 -> **-558.46** |
| Failing endpoints | 3 -> 3 | 44 -> **86** |
| Inter-tier vias | 42 -> 42 | 399 -> 412 |
| Total power (W) | 0.000778 -> 0.000778 | 0.0213 -> 0.0213 |
| Core and cell area, cross-tier net counts | unchanged | unchanged |

Final files against G1b's: the netlists (`6_final.v`) are equal in both cases (same connectivity); the partition
files and the final DEF `COMPONENTS` sections are equal too (same tiers and placement); the DEF `NETS` sections
differ (the routing changed); the SDCs differ only in their creation timestamps.

Ibex's timing is worse: WNS 5.3 ps lower, TNS 3.4 times larger, twice the failing endpoints, on 0.05% more wire and
13 more inter-tier vias. Its cause is not attributed here (the extraction treats the cut as before: same size,
63 ohm, no capacitance); a per-path comparison of the two layouts would be needed.

## Against my prediction (written 18:40, before either bar)

| Predicted | Observed |
|---|---|
| the 99 `hb_layer` markers go to 0 | yes |
| a few markers of other kinds may appear; total <= 10 | none appeared; total 0 |
| WNS within 2 ps of G1b's -10.93 ps | **no**: -16.22 ps |
| inter-tier vias about 386-399 | **no**: 412 |

## Interpretation limits (from the registration)

- Fewer markers under relaxed rules can come from the same geometry becoming legal. Here the routing also changed
  (DEF `NETS` differ); how much of the zero comes from changed geometry versus the relaxed rules was not isolated
  (G1b's layout was not re-checked under the new rules).
- A 64 nm cut pitch on the existing face-to-face stack: not an MIV process, its capacitance, or a face-to-back order.
- The via count is a floor, not a per-net connectivity check.
- One run; G1b's zero spread over three replicates is observed, not proven determinism.
