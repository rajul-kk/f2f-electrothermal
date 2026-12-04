# G3 power v5: TT window power for the 14 extra Embench programs (G5 train and cal)

Status: `COMPLETE rc=0` ([status.txt](status.txt)); 56 windows ([run.log](run.log)). Dry work, no bar.
Same archive, Liberty set (TT tier libs), image and corner as power v3 (`power_manifest.json`: `archive_sha256`,
`liberty_sha256`, `orfs_image`, `corner` equal to v3's); only the simulated programs differ. Simulation record:
[../2026-11-26_dry_v3](../2026-11-26_dry_v3) (`status=COMPLETE rc=0`), run by `gates/g5/run_g5_data.sh v3 v5`.

Programs (FYP G84 split): train aha-mont64, edn, huffbench, nettle-aes, nettle-sha256, picojpeg, sglib-combined,
statemate, tarfind, ud; cal depthconv, slre, wikisort, xgboost. Four windows each by G3's rule. The sealed test
programs are not in this record. G5 pins this record by the sha256 of `power_manifest.json`
(`08774ef6e293487be9f3b722891fcb22a53c9ae51c5e0e049a514b512713909a`, `gates/g5/g5.py`).

The simulation ran 16:35-23:11 on 26 Nov; the laptop slept from 17:41 to 23:03 during xgboost, and the run resumed
(the per-unit timeout does not count sleep).
