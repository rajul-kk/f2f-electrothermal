# G4 tierlib v1: TT tier Liberty set for the r1 3D Ibex

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Built by `gates/g4/tierlib.py build-record` in the pinned ORFS
image (`run_g4_tierlib.sh v1`), 25.0 s, peak container 0.21 GB (`results/manifest.json`, `wall_s`,
`peak_container_bytes`). Owner decision of 22 Nov (`../../draft.md`): power and leakage at one corner, TT.

| Check (A21) | Result (`results/manifest.json`) |
|---|---|
| Pin-3D's 10 FF tier libs regenerated from its 5 base FF libs by our converter | 10/10 byte-identical (`ff_byte_validation`, `pin3d_ref_sha256` = `rebuilt_sha256`) |
| Stock ORFS FF against Pin-3D base FF | AO, INVBUF, OA byte-identical; SEQ identical after removing `ASYNC_DFFHx1` (absent from ORFS, unused by r1); SIMPLE: ORFS's 211120 name resolves to 250407, same 56 cells, different header corner (`orfs_ff_audit`) |
| r1 Ibex masters covered (inventory sha256 `2e4028be…`) | bottom 65/65, upper 60/60, none missing (`inventory_coverage`) |
| TT outputs | 10 libs, `nom_temperature` 25.0, `nom_voltage` 0.7, cell names tier-suffixed (`tt_outputs`) |

Consequence: the converter reproduces Pin-3D's own tier libs exactly, so the TT set differs from Pin-3D's FF set
only in the stock tables it starts from. The FF set mixes corners (`corner_note`); the TT set does not. Output
sha256s are pinned in `gates/g3/power.py::TT_TIER_LIBERTY_PINS` (power v3).

The TT tables come from the stock ORFS files named in `tt_outputs[*].resolved_stock_file`; none is a symlink to a newer
characterisation (SIMPLE TT is the 211120 file itself, the same one FYP G81b's single-die OpenSTA runs read).
