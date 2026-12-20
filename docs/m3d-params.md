# M3D stack parameters (decision 26; for the a9 M3D thermal stack variant)

4 Dec 2026. Cited values for a two-tier sequential monolithic 3D (M3D) stack at an ASAP7-like node, for the f2fet
stack variant (task `a9-m3d-stack`). "Read" means the value was read in the source itself (page or table given);
"unverified" means it is cited secondhand and must be read before the stack uses it.

## Summary: values to use

| Parameter | Recommended | Range in sources | Source (read) |
|---|---|---|---|
| Inter-tier dielectric (ILD) | 100 nm SiO2, k = 1.38 W/(m K) | ILD below 50 nm couples the tiers electrically (unverified) | Samal et al., DAC 2014, Table 1, p. 2 |
| Top-tier silicon (device layer) thickness | 100 nm | 20-150 nm (Table I); "below 100 nm" after layer transfer is the paper's citation of prior work (p. 1) | Vemuri & Tida, ISQED 2023, Sec. II and Table I, p. 3 |
| Top-tier silicon in-plane k | 0.5 x bulk, a chosen low-end modelling factor (65 W/(m K) is that factor applied to the repo's 130 W/(m K) silicon, `configs/stacks/g71_3d.yaml` in opentsense) | room-temperature reductions "by up to 50%" from bulk, measured on individual films down to 74 nm (Fig. 2) | Ju & Goodson, APL 74, 3005 (1999), p. 3006, Fig. 2 |
| Top-tier silicon vertical k | 65 W/(m K), isotropic with the in-plane value (PACT and HotSpot take one k; the film is 2.1% of the ILD's vertical resistance at 65, 1.1% at bulk 130) | - | see "Why" below |
| MIV size (cut width) | 50 nm | 20-100 nm | Vemuri & Tida, Table I ("tmiv", nominal 50 nm) |
| MIV height | ILD + top-tier silicon, 200 nm | 100-500 nm | Vemuri & Tida, Sec. II |
| MIV pitch | 100 nm, an assumption | - | Vemuri & Tida, Sec. III (their assumption, citing Gong et al.) |
| MIV keep-out (no active device) | 100 nm, a design assumption taken from one example (Table III: H_sub 100 nm, n_sub 1e17, n_src 1e19 cm^-3) | 50-500 nm over the simulated cases | Vemuri & Tida, Sec. V and Table III, pp. 6-7 |
| MIV thermal role | copper columns in the ILD at area fraction f: 3.4e-4 for Ibex's 375 both-tier nets, vertical k = f x 400 + (1 - f) x 1.38 = 1.52 W/(m K), +10%; run with f = 0 and 6e-4 (all 638 cross-tier nets, +17%, a sensitivity case), and 1.9e-3 (2,077 routed MIV cuts from MIV D1, k 2.14, +55%; peak 1.0 K lower, `gates/m3d/README.md`) | - | Samal et al., p. 3: "MIVs do not play an important role in heat conduction like TSVs due to small size and thickness" |
| Bottom tier | bulk silicon and BEOL as G2 (`gates/g2/dry_stack.py`: 100 um Si, BEOL 0.7 um, k 2.0) | - | repo (not an M3D source) |
| Top tier BEOL | G2's upper BEOL (0.6 um, k 2.0) | - | repo (not an M3D source) |

## Why these values

- **ILD.** Samal et al. model the monolithic tiers as separated only by a 100 nm SiO2 ILD at 1.38 W/(m K), with a
  75 um handle bulk at 141 W/(m K), and no bonding layer (Table 1, p. 2); both tiers keep their BEOL (Fig. 1). For
  the f2fet variant the ILD replaces only the hybrid bond. Layer order, top down: lid, TIM, upper BEOL, thin upper
  silicon, ILD, bottom BEOL, bottom silicon; so the bottom BEOL still lies between the two device layers. Per unit
  area the ILD is 100e-9 / 1.38 = 0.072 mm^2 K/W, against G2's hybrid bond at 1.2 mm^2 K/W
  (`StackParams.hybrid_R_mm2K_W`): a comparison of those two layers alone, and the main thermal difference.
- **Thin top silicon.** In M3D the top device layer is grown or transferred onto the ILD and is thin; Vemuri & Tida
  take 100 nm nominal over 20-150 nm (Table I) and say the substrate layers "are thinned down below 100nm thickness
  using layer transfer process" (Sec. II). Its in-plane conductivity matters for lateral spreading: Ju & Goodson
  report room-temperature in-plane reductions of up to 50% below bulk for monocrystalline films down to 74 nm
  (p. 3006; Fig. 2 shows the individual films). The stack takes 0.5 x bulk as a low-end modelling choice, from the
  text's bound, not a measured value for a given thickness. Below 74 nm: no value read
  (Liu & Asheghi, APL 84, 3819 (2004), on 20 nm films, is unverified).
- **Anisotropy.** opentsense materials have an optional in-plane k (`Material.k_lateral`), but only the 3D-ICE
  writer uses it (`opentsense/stack/to_3dice.py:73`); PACT and HotSpot take k alone. The film is set isotropic at
  0.5 x bulk = 65 W/(m K), so the in-plane value is right in every solver. Vertically the 100 nm film then adds
  1.5e-3 mm^2 K/W (2.1% of the ILD's 0.072); at bulk 130 W/(m K) it would add 7.7e-4 (1.1%). If the vertical k is
  near bulk (Ju & Goodson measured in-plane only), the isotropic choice overstates the stack's vertical resistance
  by that difference, 7.7e-4 mm^2 K/W, about 1% of the ILD's.
- **MIV.** Vemuri & Tida model the MIV as a 50 nm metal cut with a 1 nm liner through a 100 nm substrate, at a
  100 nm pitch, 100-500 nm tall (Table I, Secs. II-III); Samal et al. find MIVs unimportant for heat conduction
  (p. 3). For the Ibex case (G1b r1, arm a): 375 nets with endpoints on both tiers (374 upper-bottom and 1 upper-bottom-I/O of the 638 cross-tier nets; the other 263 are single-tier I/O nets; `gates/m2/n3d/record/2026-12-03_n3d-v1-r1/cross_tier_nets.summary.rpt`),
  each one MIV of 50 x 50 nm, is 0.94 um^2 of copper over a 52.323 x 52.323 um die (`gates/m2/n3d/record/2026-12-03_n3d-v1-r1/6_final_diearea.txt`, from arm a's `6_final.def`),
  a metal fraction of 3.4e-4. Spread evenly as parallel columns that is +10% on the ILD's vertical k (1.52 W/(m K)),
  not negligible, though Samal et al. call MIVs unimportant for conduction (p. 3); the parallel model is an upper
  bound (it assumes every MIV is tied to metal at both ends). The stack was run at f = 0 and f = 6e-4, the
  latter counting all 638 cross-tier nets: a sensitivity case above the both-tier estimate.
- **Keep-out.** See `gates/m2/miv/koz_design.md`: Vemuri & Tida derive it from leakage (the MIV and the thin
  substrate form a MOS capacitor that can invert nearby silicon); they do not study mechanical stress.

## Not found or not read

| Item | State |
|---|---|
| MIV resistance and capacitance at 7 nm | read, 6 Dec: 16 ohm in both 7 nm studies found; capacitance differs tenfold. Acharya et al., "Monolithic 3D IC Design: Power, Performance, and Area Impact at 7nm", ISQED 2016, p. 2: "MIV diameter is 25nm, MIV resistance is 16Ω, and MIV capacitance is 0.1 fF". Ku et al., "Physical Design Solutions to Tackle FEOL/BEOL Degradation in Gate-level Monolithic 3D ICs", ISLPED 2016, p. 2: diameter "the width of top metal layer in the bottom tier (36nm for 5 metal, 24nm for 3 metal) with resistance of 16Ω and capacitance of 0.01 fF". MIV D1's view keeps the F2F bond's cut resistance (`hb_layer`, 32 nm, 3 ohm; `gates/m2/miv/draft.md`), about 5x below these. Neither source was used in D1 |
| MIV count in a routed design | MIV D1 (`gates/m2/miv/dry/record/2026-12-05_d1_v1/README.md`): 1,691 to 2,077 MIV cuts on Ibex, area fraction 1.5e-3 to 1.9e-3 at 50 nm over the 52.323 um die; the thermal stack's sensitivity run uses 1.9e-3 (`gates/m3d`) |
| Top-tier k below 74 nm | Liu & Asheghi 2004 unverified |
| An open 7 nm M3D PDK | none found; Compact-2D (Ku et al., TCAD 2020) used a 28 nm commercial PDK (p. 7) |
| ILD lower bound (50 nm, tier coupling) | search snippet only (unverified) |

## Sources

- S. K. Samal, S. Panth, K. Samadi, M. Saedi, Y. Du, S. K. Lim, "Fast and Accurate Thermal Modeling and Optimization
  for Monolithic 3D ICs," DAC 2014. https://gtcad.gatech.edu/www/papers/dac14-3.pdf
- M. S. Vemuri, U. R. Tida, "Metal Inter-layer Via Keep-out-zone in M3D IC: A Critical Process-aware Design
  Consideration," ISQED 2023 (arXiv:2304.13808). https://arxiv.org/abs/2304.13808
- Y. S. Ju, K. E. Goodson, "Phonon scattering in silicon films with thickness of order 100 nm," Appl. Phys. Lett. 74,
  3005-3007 (1999), doi:10.1063/1.123994. https://nanoheat.stanford.edu/wp-content/uploads/1999/09/A38.pdf
- B. W. Ku, K. Chang, S. K. Lim, "Compact-2D: A Physical Design Methodology to Build Two-Tier Gate-Level 3-D ICs,"
  IEEE TCAD 39(6), 1151-1164 (2020), doi:10.1109/TCAD.2019.2952542. https://gtcad.gatech.edu/www/papers/08894429.pdf
