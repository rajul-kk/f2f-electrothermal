# she: device self-heating above the tile temperature (decision 26, dry)

The thermal solvers give one temperature per tile (1.6-3.3 um). Inside each transistor the channel runs hotter
(self-heating). This bounds that extra rise for Ibex on G3's program power, time-averaged.

## Result (`python -B gates/she/she_bound.py`, 88 G3 program units)

| Case | Cell power | Rise, Rth 1.05 K/mW | Rise, Rth x10 |
|---|---|---|---|
| Average cell (8.09 mW over 20,552 cells) | 0.39 uW | 0.0004 K | 0.004 K |
| Hottest tile's whole power in one cell (upper bound) | 39.7 uW | 0.042 K | 0.42 K |

For comparison, G4b's tile-level peak for matmult-int/w000 at the nominal ambient is 340.09 K
(`gates/g4b/record/gated/result.json`, `peak_T_K`), about 40 K above 300 K. With Yoo et al.'s resistance the
time-averaged self-heating is two to five orders of magnitude smaller than that.

**Not settled (4 Dec): the two published model results disagree by orders of magnitude.** Chhabria and Sapatnekar
(below) find that logic gates heat by 5 K on average for 7 nm bulk FinFET, 12 K for SOI FinFET and 18 K for 5 nm
GAAFET (p. 5, "On an average, each gate in the benchmark heats up by 5K for bulk FinFET, 12K for SOI FinFET, and
18K for GAAFET technology"), with ASAP7 gates at 1 GHz and 0.7 V on ISCAS'85 and ITC'99 benchmarks. The paper does
not state per-gate power in its text. My estimate: a gate of about 1 fF switching with probability 0.25 at 1 GHz
and 0.7 V dissipates about 0.1 uW, the same scale as their Fig. 4 excitation (0.1 uW). On that estimate, 5 K
implies an effective resistance near 5e4 K/mW, four to five orders above Yoo et al.'s 1.05 K/mW. Yoo et al. take one
device to fixed-temperature contact, pad and substrate boundaries. Chhabria and Sapatnekar take heat out along fins,
contacts and interconnect to a thermal ground. If their scale applies, Ibex's average cell (0.39 uW) would run
several kelvin above its tile on bulk, and more on an SOI-like M3D top tier. So the tile temperature standing for
the device temperature is **unproven**, not shown. Next step: a calibrated BSIM-CMG self-heating card, or a third,
measured source.

## What self-heating would do to the runaway margin (4 Dec, decision 29, no bar)

`run_margin_sweep.sh` (record `record/2026-12-04_sweep_v1`): f2fet margin on the M3D dry run's F2F PACT operator and
the 9 v3-tt maps, with leakage evaluated dT_she above the tile temperature (the ambient raised by dT_she; the heat
path is linear, so tile rises are unchanged). dT_she = 5, 12, 18 K are Chhabria and Sapatnekar's bulk, SOI and
GAAFET averages. s* is the certified power scale at runaway (1 = the window's own power).

| Window | s* at 300 K: dT_she 0 / 5 / 12 / 18 K | s* at 358.15 K: 0 / 18 K |
|---|---|---|
| crc32 w000-w003 | 558 / 450 / 340 / 270 | 64.4 / 34.6 |
| default | 244.5 / 203.8 / 159.7 / 129.9 | 32.5 / 17.5 |
| idle w000, w002 | 536-537 / 433 / 327-328 / 260 | 62.1-62.2 / 33.4 |
| idle w001, w003 | 738 / 596 / 441 / 342 | 77.7 / 41.7 |

At 18 K the margin falls by about half (52% at 300 K, 46% at 358.15 K) on every window, while tile peak rises move
0.02-0.3 K. No window comes near runaway at its own power (worst s* 17.5, `default` at 358.15 K plus 18 K). So:
margins reported elsewhere in this repo are upper bounds that self-heating at Chhabria and Sapatnekar's scale would
halve; the "no runaway at operating power" conclusion holds. A fixed offset is optimistic: real self-heating grows
with power, so near runaway it would bite harder than this sweep shows. Only F2F was swept; an SOI-like M3D top
tier would see the larger dT_she.

## Sources and status

| Value | Source | Status |
|---|---|---|
| 20,552 cells | G1b r1 `synth_stat.txt` | read |
| Program power, hottest tile | G3 records, `maps_32x32.npz` (not `default`) | read |
| Rth 1.05 K/mW, 7 nm bulk FinFET, whole device | S.-W. Yoo, H. Kim, M. Kang, H. Shin, "Analysis on self-heating effect in 7 nm node bulk FinFET device", JSTS 16(2):204-209, 2016, doi:10.5573/JSTS.2016.16.2.204: Sentaurus 3D, ITRS 2013 LP device with contact vias and pads in SiO2; total Rth 1.05 K/mW from the slope of hot-spot rise against power (Fig. 4(b), p. 206; per node: gate 3.45, source 2.06, drain 1.96, substrate 1.18 K/mW); 1.05-1.13 K/mW from 300 to 375 K (Fig. 7(b), p. 207); hot spot 337.1 K at 300 K (p. 205) | read (4 Dec); TCAD, not a measurement; the paper does not state a fin count |
| Average gate self-heating 5 K bulk / 12 K SOI FinFET / 18 K GAAFET | V. A. Chhabria, S. S. Sapatnekar, "Impact of Self-heating on Performance and Reliability in FinFET and GAAFET Designs", ISQED 2019 (author copy https://par.nsf.gov/servlets/purl/10110526): FDM thermal LUTs per fin/gate template inside STA, ASAP7, 1 GHz, 0.7 V; fin k 13, BOX k 0.8 W/(m K) (Table IV) | read (4 Dec); model output, not a measurement; per-gate power only in figures |
| x10 for oxide-isolated devices | assumed, not sourced | an upper scenario only; Chhabria and Sapatnekar's SOI/bulk ratio is 12/5 = 2.4 |
| BSIM-CMG self-heating in the open model cards | MATRIX-A5 `GT_A5_*.inc`: `shmod = 0`, `rth0 = 0.01` | placeholders, not calibrated; no ASAP7 card on disk |

Why no SPICE run: BSIM-CMG's self-heating network (SHMOD=1) needs a calibrated RTH0; the only open cards on disk
carry placeholders, so a SPICE run would return the assumed number with extra steps. It becomes useful once a
calibrated 7 nm card or a measured Rth is found.

## Limits

- Time-averaged only. A switching event's short peak is not bounded here.
- **M3D:** the top tier's transistors sit on oxide, like SOI. Chhabria and Sapatnekar's 12 K SOI average (read,
  above) is 2.4x their bulk value; on the M3D stack (`gates/m3d/README.md`) device self-heating may add to the
  thin-film hotspot rather than vanish under the tile temperature.
