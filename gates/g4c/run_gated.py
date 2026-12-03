"""G4c gated run on the G3 v4-tt-test windows (16 test windows + default), after registration.md is queued.

    python gates/g4c/run_gated.py OUT_DIR [--check-inputs] [unit ...]

Same code path as the dry probe (dry_probe.main with the GATED source); the controls run on the dry control unit.
Refuses to start without registration.md, and records its sha256 in manifest.json (provenance, not settings).
Score with evaluate.py.
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REGISTRATION = HERE / "registration.md"
# L107/A14: one registered output directory. A resume continues it; a second gated run needs a code change, which
# changes the pinned code sha and makes the evaluator refuse it.
GATED_OUT = HERE / "runs" / "gated_v1"


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    dp = _load("g4c_dry_probe", HERE / "dry_probe.py")
    if not REGISTRATION.is_file():
        raise SystemExit("registration.md is missing: the gated run starts only after registration")
    argv = list(sys.argv[1:] if argv is None else argv)
    out = [a for a in argv if not a.startswith("-")][:1]
    if not out or Path(out[0]).resolve() != GATED_OUT.resolve():
        raise SystemExit(f"the gated run writes only to its registered directory {GATED_OUT}")
    return dp.main(argv, source=dp.GATED, run_meta={"registration_sha256": dp.sha256(REGISTRATION)})


if __name__ == "__main__":
    sys.exit(main())
