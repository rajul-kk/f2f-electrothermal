| Arm | BS stack | max BS/FS | Baseline | Change vs baseline | min BS/FS | Sub / Excl | Solver gap | Status |
|---|---|---:|---|---:|---:|---|---:|---|
| `control` | `bs_kbeol0.6_tc50_kbs10` | 0.630 | - | - | 0.585 | 2 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `control` | `bs_kbeol0.6_tc50_kbs71` | 0.632 | - | - | 0.588 | 1 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `control` | `bs_kbeol1.2_tc50_kbs10` | 0.774 | - | - | 0.745 | 1 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `control` | `bs_kbeol1.2_tc50_kbs71` | 0.774 | - | - | 0.746 | 0 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `control` | `bs_kbeol3.0_tc50_kbs71` | 0.880 | - | - | 0.865 | 1 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `unit` | `bs_kbeol0.6_tc50_kbs10` | 0.630 | control | +0.000 | 0.585 | 2 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `unit` | `bs_kbeol0.6_tc50_kbs71` | 0.632 | control | +0.000 | 0.588 | 1 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `unit` | `bs_kbeol1.2_tc50_kbs10` | 0.774 | control | +0.000 | 0.745 | 1 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `unit` | `bs_kbeol1.2_tc50_kbs71` | 0.774 | control | +0.000 | 0.746 | 0 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `unit` | `bs_kbeol3.0_tc50_kbs71` | 0.880 | control | +0.000 | 0.865 | 1 / 0 | 0.047% | DIAGNOSTIC_PASS |
| `g6_0.5` | `bs_kbeol0.6_tc50_kbs10` | 0.635 | control | +0.005 | 0.589 | 1 / 0 | 0.881% | valid (uneven map) |
| `g6_0.5` | `bs_kbeol0.6_tc50_kbs71` | 0.636 | control | +0.005 | 0.592 | 0 / 0 | 0.881% | valid (uneven map) |
| `g6_0.5` | `bs_kbeol1.2_tc50_kbs10` | 0.777 | control | +0.003 | 0.748 | 0 / 0 | 0.881% | valid (uneven map) |
| `g6_0.5` | `bs_kbeol1.2_tc50_kbs71` | 0.777 | control | +0.003 | 0.749 | 1 / 0 | 0.881% | valid (uneven map) |
| `g6_0.5` | `bs_kbeol3.0_tc50_kbs71` | 0.882 | control | +0.002 | 0.866 | 0 / 0 | 0.881% | valid (uneven map) |
| `g6_own` | `bs_kbeol0.6_tc50_kbs10` | 0.301 | c7d stretch_own | +0.003 | 0.184 | 1 / 0 | 2.153% | valid (uneven map) |
| `g6_own` | `bs_kbeol0.6_tc50_kbs71` | 0.322 | c7d stretch_own | +0.003 | 0.206 | 1 / 0 | 2.153% | valid (uneven map) |
| `g6_own` | `bs_kbeol1.2_tc50_kbs10` | 0.542 | c7d stretch_own | +0.003 | 0.427 | 2 / 0 | 2.153% | valid (uneven map) |
| `g6_own` | `bs_kbeol1.2_tc50_kbs71` | 0.549 | c7d stretch_own | +0.003 | 0.438 | 0 / 0 | 2.153% | valid (uneven map) |
| `g6_own` | `bs_kbeol3.0_tc50_kbs71` | 0.750 | c7d stretch_own | +0.002 | 0.675 | 0 / 0 | 2.153% | valid (uneven map) |

## Checks

- `control` uniform reproduction: ok=True, max_rel_diff=0.0
- `control` vs gated C7 (`gates\c7\runs\c7_gated_v1\c7.json`): PASS (matched=1536, max_rel=0.000e+00; ok)
- `unit` vs `control`: PASS (matched=1536, unmatched=0, max |delta s_crit|=0.000e+00, max_rel=0.000e+00; ok)
- `g6_own` baseline (`dry\c7\runs\c7d_v1\stretch_own`): PASS (ok)
- `factor_g6.txt` invariant: fixed area-integrated HTC (mean factor = 1.000000); 3D-ICE assembled top conductance shift = -0.74% (50 um Cu half-cell in series with h)
- `control` direct/orientation: 3D-ICE direct off-wedge=0.0000 K; 3D-ICE direct G3=0.0005 K
- `unit` direct/orientation: 3D-ICE direct off-wedge=0.0000 K; 3D-ICE direct G3=0.0005 K; PACT direct off-wedge=0.0050 K (PASS <= 0.0050 K); 1W PACT-ICE max diff=0.0077 K; 1W PACT-ICE corr=0.0837
- `g6_0.5` direct/orientation: 3D-ICE direct off-wedge=0.0000 K; 3D-ICE direct G3=0.0005 K; PACT direct off-wedge=0.0050 K (PASS <= 0.0050 K); 1W PACT-ICE max diff=0.1463 K; 1W PACT-ICE corr=1.0000
- `g6_own` direct/orientation: 3D-ICE direct off-wedge=0.0000 K; 3D-ICE direct G3=0.0006 K; PACT direct off-wedge=0.0050 K (PASS <= 0.0050 K); 1W PACT-ICE max diff=0.1463 K; 1W PACT-ICE corr=1.0000
