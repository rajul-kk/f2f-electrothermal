"""End-to-end smoke check of the F2F thermal chain: f2fet n16 stack, PACT operator (pinned container), G3 power of
one window, certified margin; each output must equal its pinned record (G2's stack, G4 dry v4's operator and margin).
"""
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPENTSENSE = Path(os.environ.get("OPENTSENSE_REPO", "D:/Work/FYP-search/fyp/opentsense"))
G3_DIR = ROOT / "gates/g3/record/2026-11-23_power_v4"
G92E = OPENTSENSE / "gates/g92e/record/asap7/result.json"
UNIT = "matmult-int/w000"
# f2fet.sh needs Git Bash on Windows: "bash" there can resolve to System32's WSL bash, which cannot reach docker
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = os.environ.get("O3DT_BASH") or (str(GIT_BASH) if GIT_BASH.exists() else shutil.which("bash"))
RECORD = ROOT / "gates/g4/record/2026-11-23_dry_v4/results" / UNIT / "margin_n16.json"


def _f2fet(*args):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "tools"), str(OPENTSENSE)]))
    subprocess.run([sys.executable, "-B", "-m", "f2fet", *map(str, args)], check=True, env=env, cwd=ROOT,
                   stdout=subprocess.DEVNULL)


REL = 1e-9  # a rebuilt PACT operator differs from G4's in the last bits (R sha differs; margins move <= 1.4e-14)


def _close(a, b):
    """Same tree; floats finite and within REL, everything else (bools, counters, strings) equal and same type."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if type(a) is not type(b) and not {type(a), type(b)} <= {int, float}:
        return False
    if isinstance(a, float) or isinstance(b, float):
        return math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=REL, abs_tol=0.0)
    return a == b


def check(margin, record):
    """Mismatches between a margin.json and its G4 record (empty when the chain reproduces it): input hashes exact,
    margins and peaks to REL."""
    pairs = [("stack_sha256", "stack_sha256"), ("maps_sha256", "maps_sha256"),
             ("power_manifest_sha256", "power_manifest_sha256"), ("leak_curve_sha256", "g92e_result_sha256")]
    bad = [f"{m} != record {r}" for m, r in pairs if not record.get(r) or margin.get(m) != record[r]]
    amb = margin.get("ambients"), record.get("ambients")
    return bad + ([] if amb[1] and _close(*amb) else ["ambients != record ambients"])


def run(out):
    """Run the chain into out; returns the summary written to out/smoke.json (ok when nothing mismatches)."""
    out = Path(out).resolve()
    if not BASH:
        raise ValueError("no bash found for f2fet.sh (set O3DT_BASH)")
    t0 = time.monotonic()
    _f2fet("stack", "--out", out / "stack", "--n", 16)
    sha = json.loads((out / "stack/stack_meta.json").read_text())["stack_sha256"]
    subprocess.run([BASH, (ROOT / "tools/f2fet/f2fet.sh").as_posix(), "--out", (out / "op").as_posix(), "--in",
                    f"stack={(out / 'stack').as_posix()}", "--memory", "2g", "--cpus", "2", "--timeout", "1800", "--",
                    "operator", "--stack", "/in/stack", "--solver", "pact", "--out", "/out", "--stack-sha", sha],
                   check=True, cwd=ROOT)
    _f2fet("power", "--out", out / "power", "--n", 16, "--g3-dir", G3_DIR, "--unit", UNIT,
           "--power-source", "v4-tt-test")
    _f2fet("margin", "--operator", out / "op", "--power", out / "power", "--leak-curve", G92E, "--out",
           out / "margin")
    margin = json.loads((out / "margin/margin.json").read_text())
    op = json.loads((out / "op/receipt.json").read_text())
    bad = check(margin, json.loads(RECORD.read_text()))
    res = {"ok": not bad, "mismatches": bad, "unit": UNIT, "wall_s": round(time.monotonic() - t0, 1),
           "operator_sha256": margin["operator_sha256"], "operator_peak_bytes": op.get("peak_container_bytes"),
           "record": RECORD.relative_to(ROOT).as_posix()}
    (out / "smoke.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    return res
