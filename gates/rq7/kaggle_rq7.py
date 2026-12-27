"""Run RQ7's array cases (gen_dry, tpu_mix, ntier_map) on a Kaggle CPU session from a bundle of the inputs they read.
Usage: python -B gates/rq7/kaggle_rq7.py bundle <out dir>      (local: copy code and inputs, repo layout kept)
       python -B kaggle_rq7.py run <bundle dir> <out dir> <hard stop h> <name=script:arg,arg,...> ...
         (Kaggle: each case writes <out>/<name>.json, for ntier_map a folder of n<tiers>.json and work/;
          finished cases are kept; script is gen_dry, tpu_mix or ntier_map)
"""
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OTS = Path("D:/Work/FYP-search/fyp/opentsense")
WINDOWS = ("w000", "w001", "w002", "w003")
G3_RECORDS = ("2026-11-23_power_v3", "2026-11-23_power_v4", "2026-11-26_power_v5")
COPY = ["tools/f2fet", "gates/rq7/array_map.py", "gates/rq7/pairing_sweep.py", "gates/rq7/gen_dry.py",
        "gates/rq7/tpu_mix.py", "gates/rq7/kaggle_rq7.py", "gates/a12/heat/runs/probe_v1/op_f2f_3200",
        "gates/a12/heat/runs/probe_v1/op_m3d_3200", "gates/rq7/runs/gen_dry/op_f2f_adverse",
        "gates/rq1/runs/tpu_prog_v2/power", "gates/rq7/ntier_map.py", "gates/rq9/ntier.py",
        "gates/a12/heat/runs/probe_v1/stack_m3d_3200"]
OTS_COPY = ["configs", "gates/g93/stacks.py"]  # f2fet's stack builder reads these from the opentsense root
G92E = "gates/g92e/record/asap7/result.json"  # in opentsense; pairing_sweep.G92E names it by absolute path


def bundle(out):
    """Copy what the cases read into out/repo (repo layout) and out/opentsense, and hash every file."""
    out, repo = Path(out), Path(out) / "repo"
    for rel in COPY:
        src = REPO / rel
        (shutil.copytree(src, repo / rel, ignore=shutil.ignore_patterns("__pycache__", "*.log"))
         if src.is_dir() else (repo / rel).parent.mkdir(parents=True, exist_ok=True) or shutil.copy2(src, repo / rel))
    for rec in G3_RECORDS:
        g3 = REPO / "gates/g3/record" / rec
        (repo / "gates/g3/record" / rec).mkdir(parents=True, exist_ok=True)
        shutil.copy2(g3 / "power_manifest.json", repo / "gates/g3/record" / rec / "power_manifest.json")
        for unit in (g3 / "results").glob("*/w00?"):
            if unit.name in WINDOWS:
                dst = repo / "gates/g3/record" / rec / "results" / unit.parent.name / unit.name
                dst.mkdir(parents=True, exist_ok=True)
                for f in ("receipt.json", "maps_32x32.npz"):
                    shutil.copy2(unit / f, dst / f)
    shutil.copytree(OTS / "opentsense", out / "opentsense" / "opentsense", ignore=shutil.ignore_patterns("__pycache__"))
    for rel in OTS_COPY:
        src, dst = OTS / rel, out / "opentsense" / rel
        (shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
         if src.is_dir() else dst.parent.mkdir(parents=True, exist_ok=True) or shutil.copy2(src, dst))
    (out / "opentsense" / G92E).parent.mkdir(parents=True)
    shutil.copy2(OTS / G92E, out / "opentsense" / G92E)
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "bundle.sha256").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files))
    print(len(files), "files")


def run(bundle_dir, out, hard_h, cases):
    """Each case in turn, in its own process so the patched modules start clean; stop before the hard stop."""
    import subprocess
    b, out, stop = Path(bundle_dir), Path(out), time.monotonic() + float(hard_h) * 3600
    out.mkdir(parents=True, exist_ok=True)
    # one BLAS thread per pool worker: threaded workers oversubscribe the 2 physical cores of a Kaggle CPU session
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
               PYTHONPATH=os.pathsep.join([str(b / "repo/tools"), str(b / "opentsense"), str(b / "repo/gates/rq7")]))
    for case in cases:
        name, spec = case.split("=", 1)
        script, args = spec.split(":", 1)
        res = out / f"{name}.json"
        if res.exists():
            continue
        if time.monotonic() > stop:
            print("hard stop before", name, flush=True)
            return 3
        code = f"import sys, pairing_sweep as ps; ps.G92E = sys.argv[1]; import {script} as m; m.main(sys.argv[2:])"
        argv = [sys.executable, "-B", "-c", code, str(b / "opentsense" / G92E)]
        argv += [a.replace("{bundle}", str(b / "repo")).replace("{out}", str(res) + ".part") for a in args.split(",")]
        t0 = time.monotonic()
        rc = subprocess.run(argv, cwd=b / "repo", env=env, check=False).returncode
        print(json.dumps({"case": name, "rc": rc, "wall_s": round(time.monotonic() - t0)}), flush=True)
        if rc:
            return rc
        os.replace(str(res) + ".part", res)
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "bundle":
        bundle(sys.argv[2])
    else:
        sys.exit(run(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]))
