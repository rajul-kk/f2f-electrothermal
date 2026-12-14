"""Write session.json for one downloaded G1 replicate (registration.md receipt; review G1-R1).

run_id and kernel come from the packaged launch.json, job_id is <kernel>@v<N> with N read from that replicate's
push receipt ("Kernel version N successfully pushed"), image_id is null (Kaggle exposes none), complete_sha256 hashes
the downloaded record/complete.txt. Refuses to overwrite an existing receipt or to run before the transfer is
complete.   python make_session.py <N> [<runs-dir> <run-prefix>]   (replicate number, e.g. 1; G1b passes
gates/g1b/runs and g1-b-v1, whose downloads and push receipts live there)
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
n = sys.argv[1]
RUNS, PREFIX = (Path(sys.argv[2]).resolve(), sys.argv[3]) if len(sys.argv) == 4 else (HERE, "g1-v1")
root = RUNS / f"{PREFIX}-r{n}"
gaps = subprocess.run([sys.executable, str(HERE / "download_gaps.py"), str(root)], capture_output=True, text=True,
                      check=True).stdout.strip()
if gaps:
    raise SystemExit(f"transfer incomplete, no receipt written: {gaps}")
out = root / "session.json"
if out.exists():
    raise SystemExit(f"{out} exists; receipts are never rewritten")
launch = json.loads((root / "launch.json").read_text(encoding="utf-8"))
if launch["env"]["G1_RUN_ID"] != f"{PREFIX}-r{n}":
    raise SystemExit(f"launch.json run id {launch['env']['G1_RUN_ID']!r} is not {PREFIX}-r{n}")
push_log = (RUNS / f"push_r{n}.log").read_text(encoding="utf-8")
versions = re.findall(r"Kernel version (\d+) successfully pushed", push_log)
if len(versions) != 1 or int(versions[0]) < 1:
    raise SystemExit(f"push_r{n}.log does not hold exactly one positive push version: {versions}")
if f"kaggle.com/code/{launch['kernel']}" not in push_log:
    raise SystemExit(f"push_r{n}.log does not name kernel {launch['kernel']}")
receipt = {"run_id": launch["env"]["G1_RUN_ID"], "kernel": launch["kernel"],
           "job_id": f"{launch['kernel']}@v{versions[0]}", "session_id_source": "record/machine.txt hostname",
           "image_id": None, "fresh_cpu_session": True,
           "complete_sha256": hashlib.sha256((root / "record" / "complete.txt").read_bytes()).hexdigest()}
out.write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")
print(json.dumps(receipt))
