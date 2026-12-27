"""rq9-cooling-bs on Kaggle: build the input bundle, or run cooling_bs.py from it with the curve path patched.
Usage: cbs_kaggle.py bundle <out dir>
       cbs_kaggle.py run <bundle dir> <work dir> <out.json> [--tiers 2,3]
"""
import hashlib
import os
import shutil
import sys
from pathlib import Path

REPO = Path("D:/Work/projects/open3d-thermal")
OTS = Path("D:/Work/FYP-search/fyp/opentsense")
CURVE = "gates/g92e/record/asap7/result.json"
COPY = ["tools/f2fet", "gates/rq9/split.py", "gates/rq9/ntier.py", "gates/rq9/cooling_bs.py",
        "gates/m3d/runs/dry_v2/stack_m3d_f0", "gates/m3d/runs/dry_v2/power/default",
        "gates/m3d/runs/dry_v2/power/crc32__w000", "gates/g6/runs/coarse_v3/h_eff_n16.npy",
        "gates/g6/runs/coarse_v3/post.json", "dry/c6/c6.py", "dry/c7/c7a.py", "dry/c7/c7c.py", "dry/c7/c7d.py",
        "dry/c7/c7f.py", "gates/c7/run_c7.py", "gates/g4c/coupled.py"]


def bundle(out):
    """Copy the inputs (repo layout kept) and opentsense, and hash every file."""
    out = Path(out)
    for rel in COPY:
        src, dst = REPO / rel, out / "repo" / rel
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.log"))
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    shutil.copytree(OTS / "opentsense", out / "opentsense/opentsense", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(OTS / "configs", out / "opentsense/configs")
    (out / "opentsense/gates/g93").mkdir(parents=True)
    shutil.copy2(OTS / "gates/g93/stacks.py", out / "opentsense/gates/g93/stacks.py")
    shutil.copy2(__file__, out / "cbs_kaggle.py")
    (out / "opentsense" / CURVE).parent.mkdir(parents=True)
    shutil.copy2(OTS / CURVE, out / "opentsense" / CURVE)
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "bundle.sha256").write_bytes("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files).encode())
    print(len(files), "files")


def run(b, work, out, rest):
    """cooling_bs.main from the bundle; --tiers limits the tier counts."""
    b, work, out = Path(b).resolve(), Path(work).resolve(), Path(out).resolve()
    sys.path[:0] = [str(b / "repo/tools"), str(b / "opentsense"), str(b / "repo/gates/rq9"), str(b / "repo/dry/c7")]
    os.chdir(b / "repo")
    import cooling_bs
    import ntier
    ntier.G92E = str(b / "opentsense" / CURVE)
    if "--tiers" in rest:
        i = rest.index("--tiers")
        ntier.TIERS = tuple(int(t) for t in rest[i + 1].split(","))
        rest = rest[:i] + rest[i + 2:]
    cooling_bs.main(["gates/m3d/runs/dry_v2", str(work), str(out), *rest])


if __name__ == "__main__":
    if sys.argv[1] == "bundle":
        bundle(sys.argv[2])
    else:
        run(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
