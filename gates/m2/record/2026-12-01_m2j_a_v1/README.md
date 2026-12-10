# M2j arm A v1: M2g's bond layer is DRC-clean at a 0.200 um hybrid-bond pitch — PASS

Run `m2j-a-v1-r1` (Kaggle CPU, private notebook `open3d-m2j-a-v1-r1`, pushed 18:41, complete by 20:42 local, 1 Dec
2026), evaluated with the pinned `gates/m2/m2j/evaluate.py` (sha256 97ead98d..., as
[registration.md](../../m2j/registration.md)). Every number below is from [result.json](result.json)
(`verdict: PASS`, `problems: []`).

## Verdict

| Measure | Value | Bar / reference |
|---|---|---|
| Final Ibex `hb_layer` DRC markers | **0** | PASS iff 0 (owner, decision 18) |
| All final Ibex DRC markers (reported) | 0 (`all_markers_zero`: PASS) | M2g at 1.0 um: 342, 333 of them `hb_layer` |
| Bond vias | 410 | M2g 410 |

The prediction (PASS, 0 bond-layer markers, few or no others) held, with no marker of any kind.

## Reported, not barred

| Measure | M2j arm A | M2g (1.0 um) |
|---|---|---|
| Period, upper derate 1.10, TT 25 C | 1571.94 ps (`p_new_ps`) | 1574.53 ps |
| Recovery against M2a (P_base 1574.83, P_m2a 1725.61, re-measured equal) | 1.019 | 1.002 |
| Period at upper derate 1.00 | 1549.40 ps | 1544.22 ps |
| Worst path at derate 1.00 | wholly bottom tier: 54 cells, 0 crossings, 6 buffers (`diag_df_up_1.0`) | wholly bottom tier |
| Flow FF signoff (`flow_final_metrics_ff_run`) | setup WNS -2.24 ps, 8 failing endpoints | WNS 0, 0 failing (M2h record) |
| Final ODB sha256 | f89914f2... (differs from M2g's 3334bf43...) | 3334bf43... |

## What it means

At the finest wafer-to-wafer pitch with measured electrical daisy chains (0.200 um, ECTC 2026; draft.md), the same
partition, orientation and placement as M2g route with no DRC marker at all, and the period stays within 2.6 ps of
M2g's. M2g's 333 bond-layer markers were the default 1.0 um rule, not the design: the bond layer has room once the
pitch is a real fine-pitch one. This also lifts M2c's result (0 markers at 0.064 um, finer than any fabricated bond)
to a fabricated pitch.

## What it does not show

- **Pad size is not modelled.** The LEF models the bond as a 0.032 um cut; pitch enters only through spacing rules
  (draft.md). A real 0.2 um bond has a ~0.1 um pad.
- **1.0 um is arm B** (a layout fix, registered separately). This run says nothing about it.
- The flow's own FF signoff shows WNS -2.24 ps on 8 endpoints, which M2g did not have; the gated period is the TT
  measurement above. One run, one seed.
