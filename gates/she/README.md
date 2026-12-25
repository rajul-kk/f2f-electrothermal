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

**6 Dec: a measured source (Paliwoda 2018, below) on bulk.** On a 14 nm bulk FinFET wafer, ring oscillators
switching at their own (high) frequency heat their M1 by under 2.5 °C at nominal supply, the densest layout
(13 stages, 8 fins per active region, 10 fingers) about 2 °C, and up to about 18 °C only past twice the nominal supply
(Fig. 5.6, PDF p. 107; text PDF p. 108, 123; all page numbers here are the PDF's). A ring oscillator switches every gate every cycle, so this is a high-activity
case. That puts measured bulk self-heating at nominal supply between Yoo et al.'s scale (0.04 K here) and Chhabria
and Sapatnekar's 5 K average. It is a local M1 rise in those ring oscillators, not a channel temperature or an
offset from a modelled tile temperature. Not covered: 7 nm, and the SOI-like M3D top tier. The same work measures a 2-fin SOI FinFET's thermal
resistance at about 5x the bulk device's (Fig. 3.26, p. 84; p. 87, 119); scaling the 2.5 °C by 5 for the M3D top tier
is my inference, not a measurement. Absolute thermal resistances are not given (power in arbitrary units in every
figure), so the card's RTH0 still cannot be calibrated from it.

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
| Measured self-heating, 14 nm bulk and SOI FinFET | P. C. Paliwoda, "Characterization of self-heating effects and assessment of its impact on reliability in FinFET technology", PhD dissertation, New Jersey Institute of Technology, 2018 (Dissertations 1389, digitalcommons.njit.edu/dissertations/1389; copy in the repo root, untracked): wafer-level thermometry. Ring oscillators < 2.5 °C at nominal supply, ~18 °C at > 2x nominal (Fig. 5.6, p. 107; PDF page numbers); 2-fin SOI thermal resistance ~5x bulk (Fig. 3.26, p. 84); heat spreads ~1 um in bulk, ~1.5 um in SOI (p. 100, 120); 20-fin NFET/PFET thermal resistance rises 70% / 45% from -40 to 175 °C (Fig. 4.6, p. 96); 2 to 5 fins per active region doubles the rise, 5 to 20 adds 1.25x (p. 92, 100) | read (6 Dec); measured, 14 nm not 7 nm; power in arbitrary units, so no absolute Rth |
| x10 for oxide-isolated devices | assumed, not sourced | an upper scenario only; Chhabria and Sapatnekar's SOI/bulk ratio is 12/5 = 2.4 |
| BSIM-CMG self-heating model | BSIM-CMG 110.0.0 Verilog-A (UC Berkeley, BSIM group; header "released by Sourabh Khandelwal on 01/01/2016"), `bsimcmg_body.include` lines 2150-2161: compiled in only when `__SHMOD__` is defined (`bsimcmg.va` line 78 defines it), then with SHMOD != 0 and RTH0 > 0, `gth = (WTH0*NF^BSHEXP + FPITCH*NFINtotal^ASHEXP) / RTH0`, `cth = CTH0*(same)`; the device's channel power (plus source/drain resistor power when RDSMOD != 2) flows into a thermal node, lines 3893-3899. Defaults: SHMOD 0, RTH0 1e-2 ohm*m*K/W, CTH0 1e-5 W*s/m/K, WTH0 0, ASHEXP 1, BSHEXP 1 (lines 173, 715-719) | read (5 Dec) in the 110.0.0 source on disk; the OSDI build used here is 111.2.1 (`dry/c1/bsimcmg_111_2_1.osdi`), whose manual (bsim.gitbooks.io, section 3.21.1) refused automated reads |
| BSIM-CMG self-heating in the open model cards | MATRIX-A5 `dry/c1/GT_A5_TTG.inc` (version 111.2.1): `shmod = 0`, `rth0 = 0.01`, `cth0 = 1e-5`, `wth0 = 0`, `fpitch = 22 nm`, `nfin = 1` (lines 18, 43, 63, 129) | the self-heating values equal the model defaults, so they are placeholders, not calibrated. 6 Dec: the ASAP7 card is on disk after all (`D:/Work/FYP-search/fyp/opentsense/docker/models/7nm_TT.pm`, "ASAP TT models v1.0 8/3/16", BSD 3-clause, Clark and Vashishtha, ASU; version 107): `shmod = 0` but non-default `rth0` 0.225 (nmos) and 0.15 (pmos), `cth0` 1.243e-6, `wth0` 260 nm, `fpitch` 27 nm (lines 18, 41). Through the formula above: nmos 784 K/mW at 1 fin, 660 at 3; pmos 523 and 440. Their source is not stated in the card; the ASAP7 paper was not read for it |

A calibrated RTH0 is still missing: the MATRIX-A5 card carries the model defaults, and the ASAP7 card's non-default
values have no stated source. The SPICE run below therefore gives the ASAP7 card's own answer, not a calibrated one.

## BSIM-CMG self-heating per cell type (12 Dec 2026, she-bsimcmg)

`cell_spice.py`: the 10 cell types that carry 85% of Ibex's program power over G3 v5's 56 windows, in ngspice 45.2 with
the BSIM-CMG OSDI model and the ASAP7 TT card (`/opt/spice/asap7/asap7_tt_osdi.lib` in `opentsense:g103`, its 8 models
switched to SHMOD=1, rth0/cth0/wth0 unchanged). Each transistor's thermal node is a fifth terminal, so its rise above
the ambient is read directly. Inputs toggle alpha = 0.1, 0.5 or 1 times per 1200 ps clock (flip-flops: clock every
cycle, D at alpha), each output drives 2.4 fF per unit of drive (assumed), at 0.7 V and ngspice's default 27 C (the card's tnom is 25 C;
no `.temp` is set). The thermal nodes
settle with a time constant of a few hundred ns, so each run lasts 4.8 us and is averaged over its last input period;
the average over the period ending halfway equals it to 3 digits in every run (`settled` = 1.000).

| Cell type | Share of program power | Hottest device rise per cell power (K/uW), max over alpha | Rise at G3 median / p99 / max instance power (K) |
|---|---|---|---|
| DFFASRHQNx1 | 30.8% | 0.189 | 0.20 / 0.22 / 0.92 |
| BUFx24 | 24.8% | 0.046 | 0.65 / 0.69 / 0.69 |
| BUFx3 | 6.6% | 0.203 | 0.00 / 0.39 / 1.63 |
| DFFHQNx1 | 5.3% | 0.188 | 0.20 / 0.36 / 0.61 |
| BUFx16f | 5.1% | 0.066 | 0.42 / 1.80 / 1.80 |
| AO21x1 | 4.1% | 0.266 | 0.00 / 0.10 / 0.54 |
| BUFx6f | 3.3% | 0.137 | 0.03 / 0.44 / 0.99 |
| OA21x2 | 2.3% | 0.232 | 0.02 / 0.11 / 0.30 |
| INVx1 | 2.0% | 0.344 | 0.00 / 0.21 / 1.04 |
| NOR2x1 | 1.2% | 0.350 | 0.00 / 0.13 / 0.74 |

Source: `record/2026-12-12_cell_v1/` (`stats.json` G3 per-type power, `spice.json` per alpha, `table.json`). With
SHMOD=0 the thermal-ported cells draw exactly the stock cells' supply current (relative difference 0 on all 10).

What it shows: on the card's own values, no instance of these 10 types (85.5% of program power; the other types are
not simulated) runs more than 1.8 K above its tile (BUFx16f at its largest G3 power), given the power-split
assumption below; the flip-flops that carry 36% of the power sit about 0.2 K above. The 1.8 K maximum is about 22x
below the tile-level ~40 K rise and 2.8x below Chhabria and Sapatnekar's 5 K bulk average; the flip-flops' 0.2 K is
200x and 25x below them. Per cell power, the hottest
device sees 0.05-0.35 K/uW (46-350 K/mW), inside the five-decade range of the sources above. The rise is linear in
power over alpha 0.1-1 for every combinational type; the flip-flops' ratio varies because their clock power is fixed.

Caveats: the card's rth0 has no stated source, so this is the PDK's number, not a calibrated one; a time average
(peaks within a period are at most 0.003 K above it, `dT_max_K`); the G3 rises scale the SPICE ratio to G3's
instance power, which assumes G3's power splits over the cell's devices as in SPICE (the largest ratio over alpha is
used); bulk only (no SOI-like factor for the M3D top tier). Run: `python -B gates/she/cell_spice.py stats <out>`
(host), `docker run --rm -m 2g -v <repo>:/repo -w /repo opentsense:g103 python3 -B gates/she/cell_spice.py spice <out>`
(about 2.5 h, under 0.4 GB), `python -B gates/she/cell_spice.py table <out>`.

What the placeholder would mean (5 Dec, arithmetic only, not a result): the card's RTH0 through the model's own
formula gives Rth = 0.01 / (22 nm x NFIN) = 455 K/mW for one fin, about 430 times Yoo et al.'s whole-device 1.05 K/mW and
about 100 times below the 5e4 K/mW implied by Chhabria and Sapatnekar's 5 K. On a one-fin device it would put the
average cell 0.18 K and the hottest-tile upper-bound cell 18 K above the tile. The three Rth scales span nearly five
orders of magnitude, which is why the table above reports a bound per source rather than one number.

## Limits

- Time-averaged only. A switching event's short peak is not bounded here.
- **M3D:** the top tier's transistors sit on oxide, like SOI. Chhabria and Sapatnekar's 12 K SOI average (read,
  above) is 2.4x their bulk value; on the M3D stack (`gates/m3d/README.md`) device self-heating may add to the
  thin-film hotspot rather than vanish under the tile temperature.
