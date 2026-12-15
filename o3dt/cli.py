"""o3dt: the command line for this repository's flows. `o3dt <command> --help` for each command."""
import argparse
import json
import sys
from pathlib import Path

from o3dt import kaggle, smoke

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
