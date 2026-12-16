"""f2fet: command line for the face-to-face electrothermal chain.

Uses the G2, G4 and G4b code moved into _g2.py, _g4.py and _g4b.py, and installed opentsense modules.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import _g4 as g4

IMAGE = "sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
REPO_ROOT = Path(__file__).resolve().parents[2]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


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
    if expected is None:
        return g4.digest_file(path)
    check_sha256_format(expected, label=label)
    return g4.verify_file(path, expected)


def write_sha256_sidecar(path: Path, digest_hex: str | None = None) -> Path:
    """Write <path>.sha256 in standard LF sha256sum format."""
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
