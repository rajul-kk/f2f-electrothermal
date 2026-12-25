"""Run RQ1's hotspot check (hotspot.py) on a Kaggle CPU session, with the solvers built there from the pinned commits.
Usage: python -B gates/rq1/kaggle_rq1.py bundle <out dir>          (local: copy code and inputs, repo layout kept)
       python -B kaggle_rq1.py run <bundle dir> <out dir> N...     (Kaggle, internet on: build solvers, stacks, solves)
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OTS = Path("D:/Work/FYP-search/fyp/opentsense")
G3 = "gates/g3/record/2026-11-23_power_v3"
COPY = ["tools/f2fet", "gates/rq1/hotspot.py", "gates/rq1/kaggle_rq1.py", "gates/grid64/grid_check.py",
        f"{G3}/power_manifest.json"] + [f"{G3}/results/{u}/{f}" for u in ("default", "crc32/w000")
                                        for f in ("receipt.json", "maps_32x32.npz")]
# f2fet's stack builder reads configs and g93/stacks.py; kaggle_build reads docker/ and tests/test_solvers.py
OTS_COPY = ["opentsense", "configs", "gates/g93/stacks.py", "gates/g93/kaggle_build.py", "docker/versions.env",
            "docker/patches", "tests/test_solvers.py"]


def _copy(src, dst):
    if src.is_dir():
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.log"))
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def bundle(out):
    """Copy what the check reads into out/repo and out/opentsense, and hash every file."""
    out = Path(out)
    for rel in COPY:
        _copy(REPO / rel, out / "repo" / rel)
    for rel in OTS_COPY:
        _copy(OTS / rel, out / "opentsense" / rel)
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "bundle.sha256").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files))
    print(len(files), "files")


def run(bundle_dir, out, ns):
    """As run_hotspot.sh, with the solvers kaggle_build compiles in place of the pinned image."""
    b, out = Path(bundle_dir), Path(out)
    (out / "stacks").mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(b / "opentsense/gates/g93"))
    import kaggle_build
    cwd = os.getcwd()
    kaggle_build.build(str(b / "opentsense"), str(out))
    os.chdir(cwd)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(
        [str(b / "repo/tools"), str(b / "opentsense"), str(b / "repo/gates/grid64")]))
    for n in ns:
        for v in ("f2f", "m3d"):
            subprocess.run([sys.executable, "-B", "-m", "f2fet", "stack", "--out", str(out / f"stacks/stack_{v}_n{n}"),
                            "--n", n] + (["--variant", "m3d"] if v == "m3d" else []),
                           env=env, check=True, stdout=subprocess.DEVNULL)
    return subprocess.run([sys.executable, "-B", str(b / "repo/gates/rq1/hotspot.py"), str(out / "stacks"),
                           str(out / "hotspot.json"), *ns], env=env, check=False).returncode


if __name__ == "__main__":
    if sys.argv[1] == "bundle":
        bundle(sys.argv[2])
    else:
        sys.exit(run(sys.argv[2], sys.argv[3], sys.argv[4:]))
