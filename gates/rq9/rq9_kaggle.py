"""rq9-split on Kaggle: build the input bundle, or run split.py from it with the curve path patched.
Usage: rq9_kaggle.py bundle <out dir>
       rq9_kaggle.py run <bundle dir> <work dir> <out.json> [split.py args after <out.json>] [--tiers 2]
"""
import hashlib
import os
import shutil
import sys
from pathlib import Path

REPO = Path("D:/Work/projects/open3d-thermal")
OTS = Path("D:/Work/FYP-search/fyp/opentsense")
CURVE = "gates/g92e/record/asap7/result.json"
COPY = ["tools/f2fet", "gates/rq9/split.py", "gates/rq9/ntier.py", "gates/m3d/runs/dry_v2/stack_m3d_f0",
        "gates/m3d/runs/dry_v2/power/default", "gates/m3d/runs/dry_v2/power/crc32__w000"]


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
    shutil.copytree(OTS / "configs", out / "opentsense/configs")  # f2fet's stack builder reads these two (f2fet
    (out / "opentsense/gates/g93").mkdir(parents=True)              # default_opentsense_root)
    shutil.copy2(OTS / "gates/g93/stacks.py", out / "opentsense/gates/g93/stacks.py")
    shutil.copy2(__file__, out / "rq9_kaggle.py")
    (out / "opentsense" / CURVE).parent.mkdir(parents=True)
    shutil.copy2(OTS / CURVE, out / "opentsense" / CURVE)
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "bundle.sha256").write_bytes("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files).encode())
    print(len(files), "files")


def run(b, work, out, rest):
    """split.main from the bundle; --tiers 2 limits the tier counts (the local parity case)."""
    b, work, out = Path(b).resolve(), Path(work).resolve(), Path(out).resolve()
    sys.path[:0] = [str(b / "repo/tools"), str(b / "opentsense"), str(b / "repo/gates/rq9")]
    os.chdir(b / "repo")
    import ntier
    import split
    ntier.G92E = str(b / "opentsense" / CURVE)
    if "--tiers" in rest:
        i = rest.index("--tiers")
        ntier.TIERS = tuple(int(t) for t in rest[i + 1].split(","))
        rest = rest[:i] + rest[i + 2:]
    split.main(["gates/m3d/runs/dry_v2", str(work), str(out), *rest])


if __name__ == "__main__":
    if sys.argv[1] == "bundle":
        bundle(sys.argv[2])
    else:
        run(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
