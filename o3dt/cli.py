"""o3dt: the command line for this repository's flows. `o3dt <command> --help` for each command."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from o3dt import kaggle, pathfind, smoke, view

ROOT = Path(__file__).resolve().parents[1]


def _kernel(a):
    sidecars = a.sidecar or kaggle.find_sidecars(a.runner, ROOT)
    print(kaggle.flow_kernel(a.parent, a.runner, a.run_id, sidecars, a.attach or [kaggle.S1_BUILD], a.owner))


def _push(a):
    print(kaggle.push(a.kernel_dir))


def _status(a):
    print(kaggle.status(a.kernel))


def _watch(a):
    s = kaggle.watch(a.kernel, a.every, a.max_h)
    return 0 if s.startswith(kaggle.DONE) else 3


def _pull(a):
    gaps = kaggle.pull(a.kernel, a.dest, a.kernel_dir)
    print("\n".join(gaps) or "complete")
    return 2 if gaps else 0


def _smoke(a):
    r = smoke.run(a.out)
    print(json.dumps(r, indent=1))
    return 0 if r["ok"] else 1


def _run_gate(script_rel, out_path, extra=()):
    """Run an extension gate script under the active Python interpreter with repo/tools on PYTHONPATH."""
    script = ROOT / script_rel
    if not script.exists():
        raise ValueError(f"missing runner: {script}")
    return subprocess.run([sys.executable, "-B", str(script), str(out_path), *extra], check=False).returncode


def _rack(a):
    scripts = {"dry": "gates/a18_rack/rack_model.py", "v1": "gates/a18_rack/rack_gate.py",
               "v2": "gates/a18_rack/rack_gate_v2.py", "v3": "gates/a18_rack/rack_gate_v3.py",
               "v5": "gates/a18_rack/rack_gate_v5.py"}
    return _run_gate(scripts[a.version], a.out)


def _etm(a):
    scripts = {"dry": "gates/a19_etm/etm_engine.py", "v1": "gates/a19_etm/etm_gate.py",
               "v2": "gates/a19_etm/etm_gate_v2.py", "v3": "gates/a19_etm/etm_gate_v3.py"}
    return _run_gate(scripts[a.version], a.out)


def _gs3d(a):
    scripts = {"dry": "gates/a20_gs3d/gs3d_arch.py", "v1": "gates/a20_gs3d/gs3d_gate.py",
               "v2": "gates/a20_gs3d/gs3d_gate_v2.py"}
    extra = [str(a.synth_json)] if (a.version == "v2" and a.synth_json) else []
    return _run_gate(scripts[a.version], a.out, extra)


def _geom(a):
    return subprocess.run([sys.executable, "-B", "-m", "f2fet.geom", str(a.out)], check=False).returncode


def _eco(a):
    return _run_gate("gates/a21_eco/eco_gate.py", a.out)


def _pathfind(a):
    return _run_gate("gates/a22_pathfind/pathfind_gate.py", a.out)


def _view(a):
    if a.demo:
        res = pathfind.pathfind({"tiers": a.tiers, "shape": a.shape, "grid_n": a.grid_n, "pdn_enabled": a.pdn})
    else:
        if not a.result_json:
            raise ValueError("provide a pathfind result JSON path or pass --demo")
        res = json.loads(Path(a.result_json).read_text(encoding="utf-8"))
    out = view.export_view(res, a.out)
    print(out)
    return 0


def parser():
    ap = argparse.ArgumentParser(prog="o3dt", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("kernel", help="build the Kaggle kernel folder for one flow run (not pushed)")
    p.add_argument("runner", type=Path, help="the flow runner (bash), e.g. gates/m2/m2g/run_m2g.sh")
    p.add_argument("run_id", help="the run id; the kernel is open3d-<run id>")
    p.add_argument("--sidecar", type=Path, action="append", default=[],
                   help='a file the runner reads as "$bundle/<name>" (repeat); default: each one found in the '
                        'repository by its name and the sha256 the runner pins')
    p.add_argument("--attach", action="append", default=[],
                   help=f"a kernel whose output the run reads (repeat; default {kaggle.S1_BUILD})")
    p.add_argument("--parent", type=Path, default=Path("runs/kernels"), help="where kernel folders go")
    p.add_argument("--owner", default=kaggle.OWNER)
    p.set_defaults(fn=_kernel)
    p = sub.add_parser("push", help="push a kernel folder to Kaggle (starts the run)")
    p.add_argument("kernel_dir", type=Path)
    p.set_defaults(fn=_push)
    p = sub.add_parser("status", help="a kernel's status: RUNNING, COMPLETE, ERROR, ...")
    p.add_argument("kernel", help="owner/slug")
    p.set_defaults(fn=_status)
    p = sub.add_parser("watch", help="poll a kernel until it ends (exit 0) or max-h passes (exit 3)")
    p.add_argument("kernel", help="owner/slug")
    p.add_argument("--every", type=float, default=300, help="seconds between polls")
    p.add_argument("--max-h", type=float, default=12.0)
    p.set_defaults(fn=_watch)
    p = sub.add_parser("pull", help="download a finished kernel and check nothing is missing (exit 2 if so)")
    p.add_argument("kernel", help="owner/slug")
    p.add_argument("dest", type=Path)
    p.add_argument("--kernel-dir", type=Path, help="its kernel folder: launch.json is copied beside the download")
    p.set_defaults(fn=_pull)
    p = sub.add_parser("smoke", help="run the F2F thermal chain end to end and check it against G2/G4 records "
                                     "(PACT container, about 2 GB; exit 1 on a mismatch)")
    p.add_argument("out", type=Path, help="scratch folder for the chain's outputs")
    p.set_defaults(fn=_smoke)
    p = sub.add_parser("rack", help="run A18 liquid-cooled AI rack hydraulic-thermal scheduling gate (dry/v1/v2/v3/v5)")
    p.add_argument("out", type=Path, help="output JSON path")
    p.add_argument("--version", choices=("dry", "v1", "v2", "v3", "v5"), default="v5")
    p.set_defaults(fn=_rack)
    p = sub.add_parser("etm", help="run A19 JAX electro-thermo-mechanical warpage + s* optimizer (dry/v1/v2/v3)")
    p.add_argument("out", type=Path, help="output JSON path")
    p.add_argument("--version", choices=("dry", "v1", "v2", "v3"), default="v3")
    p.set_defaults(fn=_etm)
    p = sub.add_parser("gs3d", help="run A20 3D-stacked edge 3DGS hardware co-design gate (dry/v1/v2)")
    p.add_argument("out", type=Path, help="output JSON path")
    p.add_argument("--version", choices=("dry", "v1", "v2"), default="v2")
    p.add_argument("--synth-json", type=Path, help="optional ASAP7 synth_report.json from synth_asap7.sh (v2 only)")
    p.set_defaults(fn=_gs3d)
    p = sub.add_parser("geom", help="run Stage-1 non-rectangular/stepped/EMIB 3D FV geometry sweep (f2fet.geom)")
    p.add_argument("out", type=Path, help="output JSON path")
    p.set_defaults(fn=_geom)
    p = sub.add_parser("eco", help="run routed-slack thermal-runaway HVT ECO gate across Ibex and TPU (o3dt.eco)")
    p.add_argument("out", type=Path, help="output JSON path")
    p.set_defaults(fn=_eco)
    p = sub.add_parser("pathfind", help="run macro-scale 3D SoC + PDN/IR-drop stack pathfinder gate (o3dt.pathfind)")
    p.add_argument("out", type=Path, help="output JSON path")
    p.set_defaults(fn=_pathfind)
    p = sub.add_parser("view", help="export interactive 3D exploded-tier HTML explorer from a pathfind JSON or --demo")
    p.add_argument("out", type=Path, help="output HTML file path")
    p.add_argument("result_json", nargs="?", type=Path, help="pathfind JSON result (omit with --demo)")
    p.add_argument("--demo", action="store_true", help="run pathfind on the fly and render the result")
    p.add_argument("--tiers", type=int, default=3)
    p.add_argument("--shape", default="l_shaped")
    p.add_argument("--grid-n", type=int, default=16)
    p.add_argument("--pdn", action="store_true")
    p.set_defaults(fn=_view)
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        return a.fn(a) or 0
    except ValueError as e:
        print(f"o3dt {a.cmd}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
