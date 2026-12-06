"""Recompute probe.json's blocked_score_share from a finished run's saved logs (no STA rerun).

    python -B gates/m2/m2e/rescore.py PARTITION_TXT RUN_DIR     -> RUN_DIR/probe.json updated in place

Each k<N> state's log holds its path dump and its moved.txt the set lifted in that state; `probe.pick` gives the
share. Picks are not recomputed: a pick never depended on the share.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe


def main(partition, run):
    run = Path(run)
    up, _ = probe.read_partition(partition)
    doc = json.loads((run / "probe.json").read_text(encoding="utf-8"))
    for row in doc["rows"]:
        if "blocked_score_share" not in row:
            continue
        name = row["state"]
        moved = {ln for ln in (run / name / "moved.txt").read_text(encoding="utf-8").splitlines() if ln}
        paths = probe.parse_paths((run / f"{name}.log").read_text(encoding="utf-8"))
        _, row["blocked_score_share"] = probe.pick(probe.score_cells(paths), up, moved, 0)
    probe.dp.write_json_atomic(run / "probe.json", doc)
    print({r["state"]: round(r["blocked_score_share"], 3) for r in doc["rows"] if "blocked_score_share" in r})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
