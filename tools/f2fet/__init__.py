"""f2fet: command line for the face-to-face electrothermal chain.

Reuses gates/g2/dry_stack.py, gates/g4/dry_loop.py, and installed opentsense
modules unchanged by import.
"""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from pathlib import Path

IMAGE = "sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
REPO_ROOT = Path(__file__).resolve().parents[2]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_CACHE: dict[str, object] = {}


def _load_module(key: str, path: Path, extra_sys_path: Path | None = None):
    if key in _CACHE:
        return _CACHE[key]
    if extra_sys_path is not None:
        s = str(extra_sys_path)
        if s not in sys.path:
            sys.path.insert(0, s)
    spec = importlib.util.spec_from_file_location(key, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module {key} from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    _CACHE[key] = mod
    return mod


def load_g2():
    """Import gates/g2/dry_stack.py unchanged."""
    g2_dir = REPO_ROOT / "gates" / "g2"
    return _load_module("_f2fet_g2_dry_stack", g2_dir / "dry_stack.py", extra_sys_path=g2_dir)


def load_g4():
    """Import gates/g4/dry_loop.py unchanged."""
    g4_dir = REPO_ROOT / "gates" / "g4"
    return _load_module("_f2fet_g4_dry_loop", g4_dir / "dry_loop.py")


def load_g4b():
    """Import gates/g4b/dry_perron.py unchanged."""
    g4_dir = REPO_ROOT / "gates" / "g4"
    g4b_dir = REPO_ROOT / "gates" / "g4b"
    return _load_module("_f2fet_g4b_dry_perron", g4b_dir / "dry_perron.py", extra_sys_path=g4_dir)


def default_opentsense_root() -> Path:
    """Resolve the OpenTSense checkout root (containing configs/stacks/g71_3d.yaml and gates/g93/stacks.py)."""
    env = os.environ.get("OPENTSENSE_ROOT")
    if env:
        return Path(env)
    import opentsense

    return Path(opentsense.__file__).resolve().parents[1]


def check_sha256_format(value: str, label: str = "sha256") -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{label}: expected 64 lowercase hex characters, got {value!r}")
    return value


def verify_optional_sha(path: Path, expected: str | None, label: str = "sha256") -> str:
    """Return file SHA-256; if expected is given, validate format and refuse on mismatch."""
    g4 = load_g4()
    if expected is None:
        return g4.digest_file(path)
    check_sha256_format(expected, label=label)
    return g4.verify_file(path, expected)


def write_sha256_sidecar(path: Path, digest_hex: str | None = None) -> Path:
    """Write <path>.sha256 in standard LF sha256sum format."""
    g4 = load_g4()
    path = Path(path)
    h = g4.digest_file(path) if digest_hex is None else check_sha256_format(digest_hex)
    sidecar = path.with_name(path.name + ".sha256")
    g4.atomic_bytes(sidecar, f"{h}  {path.name}\n".encode("utf-8"))
    return sidecar


def read_sha256_sidecar(path: Path) -> str:
    """Parse a single-entry sha256sum sidecar file and return its 64-hex digest."""
    lines = [ln.strip() for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) != 1:
        raise ValueError(f"{path}: expected 1 line in sha256 sidecar, got {len(lines)}")
    m = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", lines[0])
    if m is None:
        raise ValueError(f"{path}: malformed sha256 sidecar line")
    return m.group(1)
