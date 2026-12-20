# rq2-m3d-heat-probe (dry, no bar; 6 Dec 2026)

**Question.** On a monolithic (M3D) stack the upper tier is a thin film on inter-layer dielectric. Does heat then
change which tier assignment is best for timing, when it did not on F2F (`../a12/heat/README.md`)?

**Answer: no, from records already on disk; no new run was needed.** Three numbers settle it against M2n's timing
noise floor of 1.7% of the period (18.1 / 1049.24, `../a12/heat/README.md`).

| Effect on the upper tier's delay against the bottom's | Size | Source |
|---|---|---|
| Tier-mean temperature gap, M3D, uniform power up to 5.5 W/mm², any die side 52 um to 3.2 mm | -0.22% at most (upper faster) | `../a12/heat/record/2026-12-05_probe_v1/probe.json` (table in `../a12/heat/README.md`) |
| Same on tpu's real activity tiled 16 x 16: largest gap in heat shift between base, swap and a12 layouts, M3D | 0.07% | `../a12/heat/README.md`, a12-heat-tiled table |
| Self-heating of oxide-isolated upper-tier devices, an assumed scenario: measured bulk M1 rise under 2.5 °C at nominal supply in ring oscillators, times the 5x SOI/bulk ratio of a separate 2-fin device measurement | 12.5 K if so, giving 1.27% (delay factor 1.0127 at 37.5 °C against 25 °C) | `../she/README.md` (Paliwoda 2018, Fig. 5.6 p. 107, Fig. 3.26 p. 84); `o3dt/derate.py` `delay_factor` |

Even adding the 12.5 K scenario in full, with no credit for the upper tier's cooler mean, the shift stays under the
1.7% floor. The a12 tiled check already ran a +12 K upper-tier offset on M3D and the layout ranking held
(`../a12/heat/record/2026-12-05_stacks_v1/tiled_m3d_up12K.json`). The process penalty that RQ2 starts from (a 1.10x
slower upper tier in M2) is about 8 times larger, so tier assignment on M3D is still a timing problem first.

## Caveats

- 12.5 K is an assumption, not an established bound: the source measured M1 metal, not the channel, and the x5 comes
  from a separate 2-fin SOI/bulk device measurement at 14 nm, not 7 nm M3D. Ring oscillators switch every gate every
  cycle, so it is a high-activity scenario. It sits near the floor
  (1.27% against 1.7%): a calibrated upper-tier Rth more than about 1.3x this scenario would reopen the question
  (`she-bsimcmg`).
- Tier means and uniform power, as in the a12 probe; a local hotspot puts a larger gap under its own cells.
- This answers the timing side only. Whether tier assignment should protect the certified runaway margin is RQ6's
  separate objective (`../rq6/`), which needs no timing effect of heat.
