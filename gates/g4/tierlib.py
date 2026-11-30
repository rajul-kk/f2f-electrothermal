"""G4 TT tier Liberty converter and A21 byte-exact validator for Pin-3D r1 Ibex.

Pure converter (stock ORFS ASAP7 NLDM .lib[.gz] -> Pin-3D tier .lib) that renames:
  1. library (<name>) {  ->  library(<name>_<tier>) {
  2. cell (<name>) {     ->  cell (<name>_<tier>) {
and leaves every other byte untouched (matching Pin-3D's 10 FF tier libs byte-for-byte, A19).

A21 workflow:
  1. Regenerate all 10 Pin-3D FF tier libs from Pin-3D's 5 base FF libs (commit 51a19d6f)
     and require byte/SHA-256 equality on 10/10 files.
  2. Byte-compare stock ORFS FF (openroad/orfs@sha256:55266bc7...) against Pin-3D's 5 base
     FF libs with an explicit allowlist of the two documented upstream differences:
     - AO, INVBUF, OA: byte-identical.
     - SEQ: byte-identical after excising ASYNC_DFFHx1_ASAP7_75t_R (removed in ORFS, unused by r1).
     - SIMPLE: Pin-3D used Nov 2020 211120 (whose header carries 25 C / 0.7 V); ORFS FF
       symlinks to 250407 (0 C / 0.77 V) with the same 56-cell set.
  3. Convert the 5 pinned stock ORFS TT (25 C / 0.7 V) libs to bottom/upper, verify PVT,
     cell naming, and 100% coverage of every master in the pinned r1 Ibex inventory.json
     before writing the TT outputs and manifest.

Lints: A2, A5, A9, A14, A17, A19, A21, L3, L5, L8, L9, L12, L29, L31, L42, L51, L62, L85, L86, L89.
"""

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

TIERS = ("bottom", "upper")
ORFS_IMAGE = "openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed"
PIN3D_COMMIT = "51a19d6ffa8e4483a1a3357fb69c5038d720b0b8"
STOCK_LIB_DIR = "/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM"
INVENTORY_SHA = "2e4028be96b7e6b661afe7a4f78dbd59718e60bd92560d9efe36a84774d01891"

CORNER_MIX_NOTE = (
    "Pin-3D's FF tier Liberty set already mixed corners: SIMPLE_RVT_FF_nldm_211120 and the FAKE DFF "
    "libs carry 25 C / 0.7 V, while AO, INVBUF, OA, and SEQ carry 0 C / 0.77 V; "
    "the generated TT tier Liberty set is uniform 25 C / 0.7 V across all 5 families."
)

# Exact per-family source files inside stock ORFS NLDM and Pin-3D (A9).
RVT_FAMILIES = (
    {
        "family": "AO",
        "orfs_ff_file": "asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz",
        "orfs_ff_expected_target": "asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz",
        "orfs_tt_file": "asap7sc7p5t_AO_RVT_TT_nldm_211120.lib.gz",
        "pin3d_base_ff_file": "asap7sc7p5t_AO_RVT_FF_nldm_211120.lib",
        "pin3d_ff_stem": "asap7sc7p5t_AO_RVT_FF_nldm_211120",
        "tt_out_stem": "asap7sc7p5t_AO_RVT_TT_nldm_211120",
        "orfs_ff_mode": "exact",
    },
    {
        "family": "INVBUF",
        "orfs_ff_file": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz",
        "orfs_ff_expected_target": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz",
        "orfs_tt_file": "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz",
        "pin3d_base_ff_file": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib",
        "pin3d_ff_stem": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122",
        "tt_out_stem": "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122",
        "orfs_ff_mode": "exact",
    },
    {
        "family": "OA",
        "orfs_ff_file": "asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz",
        "orfs_ff_expected_target": "asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz",
        "orfs_tt_file": "asap7sc7p5t_OA_RVT_TT_nldm_211120.lib.gz",
        "pin3d_base_ff_file": "asap7sc7p5t_OA_RVT_FF_nldm_211120.lib",
        "pin3d_ff_stem": "asap7sc7p5t_OA_RVT_FF_nldm_211120",
        "tt_out_stem": "asap7sc7p5t_OA_RVT_TT_nldm_211120",
        "orfs_ff_mode": "exact",
    },
    {
        "family": "SIMPLE",
        "orfs_ff_file": "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz",
        "orfs_ff_expected_target": "asap7sc7p5t_SIMPLE_RVT_FF_nldm_250407.lib.gz",
        "orfs_tt_file": "asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.lib.gz",
        "pin3d_base_ff_file": "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib",
        "pin3d_ff_stem": "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120",
        "tt_out_stem": "asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120",
        "orfs_ff_mode": "upstream_rechar_250407",
    },
    {
        "family": "SEQ",
        "orfs_ff_file": "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib",
        "orfs_ff_expected_target": "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib",
        "orfs_tt_file": "asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib",
        "pin3d_base_ff_file": "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib",
        "pin3d_ff_stem": "asap7sc7p5t_SEQ_RVT_FF_nldm_220123",
        "tt_out_stem": "asap7sc7p5t_SEQ_RVT_TT_nldm_220123",
        "orfs_ff_mode": "seq_without_async_dffh",
    },
)

# Pinned stock ORFS ASAP7 RVT NLDM SHA-256 digests (openroad/orfs@sha256:55266bc7..., SHA256SUMS_RVT.txt).
ORFS_STOCK_PINS = {
    "asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz": "9e3848d247f9bbc8d405ee55617af98797b6d5be9a1af02988ec5d59ca9dad99",
    "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz": "e0c65688e6067ee485b0693651298636ae9ef5a0512154bcd4b7c4914d1a0ac6",
    "asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz": "cc9651e9235bcd29bba0737b7ba7a8afddde7462df3ff48d3870c22d05c86fb3",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz": "0c93d44fcc6a30182d71031997771ea3fc0d09235201e9252f71daf48a1c7a38",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_250407.lib.gz": "0c93d44fcc6a30182d71031997771ea3fc0d09235201e9252f71daf48a1c7a38",
    "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib": "d9b6e75c8720cdd450cff15178528502cc8df34c5ab6b0ffb53fc99d664b5302",
    "asap7sc7p5t_AO_RVT_TT_nldm_211120.lib.gz": "fe9f1c18e88ab129d63ad82adc256f3a85c7e38e47dabbe0a96749b41087dea1",
    "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz": "8d6db2c2f83c3c162be54a5e102b2d379fcaaaef2db5f0b1d4152c395d01fea1",
    "asap7sc7p5t_OA_RVT_TT_nldm_211120.lib.gz": "bbe6d904d58c7367de1ed7639e4eae386c65fa0a5af26ae62dc5e4e2ec52b08b",
    "asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.lib.gz": "073ac4b6b08f272b6953b0ad54d1d9743767a7d15a0e2964ed86cf44c3dbe00e",
    "asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib": "57a0b403485b99ebd676942af4673ac086b86c7c75fbdc3e5c0038501dd22ba3",
}

# Pinned Pin-3D commit 51a19d6f base (unrenamed) FF Liberty git-blob SHA-256 digests.
PIN3D_BASE_FF_PINS = {
    "asap7sc7p5t_AO_RVT_FF_nldm_211120.lib": "e6a397c74d65b9e4f30128663e588bcf1192f680c3e86d01da34a328041d85b3",
    "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib": "806848fed619856aa96f4965a2e6cc3d5a3b9bb39494bbdad5abd0cc6219ea26",
    "asap7sc7p5t_OA_RVT_FF_nldm_211120.lib": "13b59dfb321f154bc36f1b95b3942907176b01a0a951cac34a9dcd9c30a91a60",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib": "d08b04a698b5823b90b7c50904d5fe65d60a97a9d9f7729afd22188eab6f9b06",
    "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib": "65bd4dc0422339f2c5f6952c1c4ddfcc8c5a7c5a184774306829be512e25da60",
}

# Pinned Pin-3D commit 51a19d6f FF tier Liberty git-blob SHA-256 digests (same pins as gates/g3/power.py).
PIN3D_FF_PINS = {
    "asap7sc7p5t_AO_RVT_FF_nldm_211120.bottom.lib": "b65b988020859408c5d8333ff42ffc713edb831cccf461afd07d30a4c477f3ae",
    "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.bottom.lib": "6f7be2d7861954eeeea68d5bd99fa798ba96b94550f0188616bd0fd5a4c6a569",
    "asap7sc7p5t_OA_RVT_FF_nldm_211120.bottom.lib": "0368bb74f49de2893de0d453c34b88fd0c94a09daec5937e99de7854f4e9fc7f",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.bottom.lib": "47c233f7552c99aabffa00f757eab216f90284aac04e15b0fdfe2bb065683968",
    "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.bottom.lib": "82955ffc2d92c8a7e3f9a6df9242eac1fecd738f4ef1b2cc4d238de097ef5413",
    "asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib": "869908629332611f99f38548ae931f9ebc774a3557c56260031e39202cdb746d",
    "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib": "2176b1233cab3547e56a5e2d55237a01fe6fa065fab40542729470c77c2c0afe",
    "asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib": "99cb20b0e6fd9e45a7e4a424e0c6077e48872db29e077d2a8bea5b85d63a5cd2",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib": "303c4d3c114989b2d7414d7e90c0f8df6379087ca2eae7d603f1ed709d945d64",
    "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib": "a44833d5b839c0b455f43bb42b0a41f80610bb9106e944e94f176c4d20dfab14",
}

EXPECTED_PVT = {
    "FF": {"nom_temperature": 0.0, "nom_voltage": 0.77},
    "TT": {"nom_temperature": 25.0, "nom_voltage": 0.7},
}

_NAME_TOK = r'"(?:[^"\\]|\\.)*"|[^\s\)]+'
_TOKEN_RE = re.compile(
    r"/\*[\s\S]*?\*/"
    r"|/\*[\s\S]*$"
    r"|//[^\n]*"
    r'|"(?:[^"\\]|\\[\s\S])*"'
    r'|"(?:[^"\\]|\\[\s\S])*$'
    rf"|(?<![A-Za-z0-9_])library\s*\(\s*(?P<lib>{_NAME_TOK})\s*\)\s*\{{"
    rf"|(?<![A-Za-z0-9_])cell\s*\(\s*(?P<cell>{_NAME_TOK})\s*\)\s*\{{"
    r"|\{"
    r"|\}"
)
_NOM_TEMP_RE = re.compile(r"^\s*nom_temperature\s*:\s*([-+]?\d+(?:\.\d+)?)\s*;?\s*$", re.MULTILINE)
_NOM_VOLT_RE = re.compile(r"^\s*nom_voltage\s*:\s*([-+]?\d+(?:\.\d+)?)\s*;?\s*$", re.MULTILINE)


def digest_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify_file(path, expected):
    got = digest_file(path)
    if got != expected:
        raise ValueError(f"{path}: SHA-256 mismatch: got {got}, expected {expected}")
    return got


def atomic_bytes(path, data, *, overwrite=True):
    path = Path(path)
    if not overwrite and path.exists():
        raise FileExistsError(f"refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    with tmp.open("wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def write_text_atomic(text, path, *, overwrite=True):
    atomic_bytes(path, text.encode("utf-8"), overwrite=overwrite)


def write_json_atomic(obj, path, *, overwrite=True):
    atomic_bytes(path, (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode("utf-8"), overwrite=overwrite)


def cgroup_peak_bytes():
    loc = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    if loc != "0::/":
        raise ValueError("peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())


def read_liberty_text(path):
    """Read a plain .lib or gzipped .lib.gz file as UTF-8 text without altering line endings."""
    path = Path(path)
    raw = path.read_bytes()
    if path.suffix.lower() == ".gz" or raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8")


def _strip_quotes(tok):
    tok = tok.strip()
    if len(tok) >= 2 and tok[0] == '"' and tok[-1] == '"':
        return tok[1:-1]
    return tok


def _suffix_token(raw_tok, tier):
    is_quoted = len(raw_tok) >= 2 and raw_tok[0] == '"' and raw_tok[-1] == '"'
    inner = raw_tok[1:-1] if is_quoted else raw_tok
    if not inner:
        raise ValueError("empty Liberty identifier cannot be suffixed")
    if inner.endswith(("_bottom", "_upper")):
        raise ValueError(f"Liberty identifier {inner!r} already has a tier suffix")
    renamed = f"{inner}_{tier}"
    return (f'"{renamed}"' if is_quoted else renamed), inner, renamed


def _scan_liberty_structure(text):
    """Single-pass comment/string/brace-depth scanner returning library match and top-level cell spans."""
    depth = 0
    lib_match = None
    lib_count = 0
    cells = []  # list of (open_start, open_end, raw_tok, canonical_name, block_close_end)
    active_cell = None
    for m in _TOKEN_RE.finditer(text):
        tok = m.group(0)
        if tok.startswith("/*"):
            if not tok.endswith("*/"):
                raise ValueError("unclosed /* block comment in Liberty input")
            continue
        if tok.startswith("//"):
            continue
        if tok.startswith('"'):
            if len(tok) < 2 or not tok.endswith('"'):
                raise ValueError("unclosed string literal in Liberty input")
            continue
        lib_tok = m.group("lib")
        if lib_tok is not None:
            if depth == 0:
                lib_match = (m.start(), m.end(), lib_tok)
                lib_count += 1
            depth += 1
            continue
        cell_tok = m.group("cell")
        if cell_tok is not None:
            if depth == 1:
                active_cell = [m.start(), m.end(), cell_tok, _strip_quotes(cell_tok), None]
            depth += 1
            continue
        if tok == "{":
            depth += 1
        else:
            depth -= 1
            if depth < 0:
                raise ValueError("unmatched '}' in Liberty input")
            if depth == 1 and active_cell is not None:
                active_cell[4] = m.end()
                cells.append(tuple(active_cell))
                active_cell = None

    if depth != 0:
        raise ValueError(f"unbalanced braces in Liberty input (final depth={depth})")
    if lib_count != 1 or lib_match is None:
        raise ValueError(f"expected exactly 1 library(...) group, found {lib_count}")
    if not cells:
        raise ValueError("Liberty input contains zero cell(...) groups")
    return lib_match, cells


def inspect_liberty_header(text):
    """Extract library name, nom_temperature, nom_voltage, and top-level cell list via lightweight scan."""
    lib_match, cells = _scan_liberty_structure(text)
    header_slice = text[lib_match[1] : cells[0][0]]
    m_t = _NOM_TEMP_RE.search(header_slice)
    m_v = _NOM_VOLT_RE.search(header_slice)
    if m_t is None or m_v is None:
        raise ValueError("Liberty header missing nom_temperature or nom_voltage")
    nom_t = float(m_t.group(1))
    nom_v = float(m_v.group(1))
    if not (math.isfinite(nom_t) and math.isfinite(nom_v)):
        raise ValueError("nonfinite nom_temperature or nom_voltage")
    cell_names = [c[3] for c in cells]
    if len(set(cell_names)) != len(cell_names):
        raise ValueError("duplicate top-level cell name in Liberty")
    return {
        "library": _strip_quotes(lib_match[2]),
        "nom_temperature": nom_t,
        "nom_voltage": nom_v,
        "cells": cell_names,
    }


def convert_liberty_text(text, tier):
    """Pure converter: stock Liberty text -> tier Liberty text matching Pin-3D conventions (A19)."""
    if tier not in TIERS:
        raise ValueError(f"unsupported tier {tier!r}; expected one of {TIERS}")

    lib_match, cells = _scan_liberty_structure(text)
    lib_start, lib_end, lib_tok = lib_match
    new_lib_tok, orig_lib, conv_lib = _suffix_token(lib_tok, tier)

    out = [text[:lib_start], f"library({new_lib_tok}) {{"]
    pos = lib_end
    renamed_cells = []
    seen = set()
    for c_start, c_end, c_tok, _, _ in cells:
        new_c_tok, _, new_name = _suffix_token(c_tok, tier)
        if new_name in seen:
            raise ValueError(f"duplicate cell name after conversion: {new_name!r}")
        seen.add(new_name)
        renamed_cells.append(new_name)
        out.append(text[pos:c_start])
        out.append(f"cell ({new_c_tok}) {{")
        pos = c_end
    out.append(text[pos:])
    return "".join(out), {
        "tier": tier,
        "original_library": orig_lib,
        "converted_library": conv_lib,
        "cell_count": len(renamed_cells),
        "cells": renamed_cells,
    }


def convert_file(stock_path, tier, out_path, *, overwrite=False):
    stock_path, out_path = Path(stock_path), Path(out_path)
    resolved = stock_path.resolve()
    in_sha = digest_file(stock_path)
    converted, meta = convert_liberty_text(read_liberty_text(stock_path), tier)
    write_text_atomic(converted, out_path, overwrite=overwrite)
    return {
        **meta,
        "input_path": str(stock_path),
        "input_file": stock_path.name,
        "resolved_input_file": resolved.name,
        "input_sha256": in_sha,
        "output_path": str(out_path),
        "output_sha256": digest_file(out_path),
    }


def validate_file(ours_path, ref_path):
    """Byte/SHA-256 comparison of a converted Liberty against a Pin-3D reference (A21)."""
    ours_path, ref_path = Path(ours_path), Path(ref_path)
    ours_bytes = ours_path.read_bytes()
    ref_bytes = ref_path.read_bytes()
    ours_sha = hashlib.sha256(ours_bytes).hexdigest()
    ref_sha = hashlib.sha256(ref_bytes).hexdigest()
    identical = ours_bytes == ref_bytes
    rep = {
        "ok": identical,
        "byte_identical": identical,
        "ours_path": str(ours_path),
        "ref_path": str(ref_path),
        "ours_sha256": ours_sha,
        "ref_sha256": ref_sha,
        "ours_bytes": len(ours_bytes),
        "ref_bytes": len(ref_bytes),
    }
    if not identical:
        ours_lines = ours_bytes.decode("utf-8", errors="replace").splitlines()
        ref_lines = ref_bytes.decode("utf-8", errors="replace").splitlines()
        rep["ours_lines"] = len(ours_lines)
        rep["ref_lines"] = len(ref_lines)
        first = None
        for idx, (la, lb) in enumerate(zip(ours_lines, ref_lines), 1):
            if la != lb:
                first = {"line": idx, "ours": la, "ref": lb}
                break
        if first is None:
            idx = min(len(ours_lines), len(ref_lines)) + 1
            first = {
                "line": idx,
                "ours": ours_lines[idx - 1] if idx <= len(ours_lines) else "<EOF>",
                "ref": ref_lines[idx - 1] if idx <= len(ref_lines) else "<EOF>",
            }
        rep["first_diff"] = first
    return rep


def _excise_cell_block(text, cell_name):
    """Remove exactly one top-level cell block (including its leading indent and trailing newline)."""
    _, cells = _scan_liberty_structure(text)
    hits = [c for c in cells if c[3] == cell_name]
    if len(hits) != 1:
        raise ValueError(f"expected exactly 1 cell {cell_name!r} to excise, found {len(hits)}")
    c_start, _, _, _, c_close = hits[0]
    line_start = text.rfind("\n", 0, c_start) + 1
    tail_end = c_close
    if tail_end < len(text) and text[tail_end] == "\r":
        tail_end += 1
    if tail_end < len(text) and text[tail_end] == "\n":
        tail_end += 1
    return text[:line_start] + text[tail_end:]


def audit_stock_vs_pin3d_base(stock_path, pin3d_base_path, mode, *, expected_target=None):
    """Byte-compare decompressed stock ORFS FF against Pin-3D's base FF with explicit allowlist."""
    stock_path, pin3d_base_path = Path(stock_path), Path(pin3d_base_path)
    resolved_name = stock_path.resolve().name
    if expected_target is not None and resolved_name != expected_target:
        raise ValueError(f"{stock_path.name}: resolved to {resolved_name!r}, expected {expected_target!r}")

    stock_text = read_liberty_text(stock_path)
    base_text = read_liberty_text(pin3d_base_path)
    stock_hdr = inspect_liberty_header(stock_text)
    base_hdr = inspect_liberty_header(base_text)
    stock_decompressed_sha = hashlib.sha256(stock_text.encode("utf-8")).hexdigest()
    base_sha = hashlib.sha256(base_text.encode("utf-8")).hexdigest()

    if mode == "exact":
        ok = stock_text == base_text
        note = "stock ORFS FF decompressed bytes match Pin-3D base FF byte-for-byte"
    elif mode == "seq_without_async_dffh":
        trimmed = _excise_cell_block(base_text, "ASYNC_DFFHx1_ASAP7_75t_R")
        ok = stock_text == trimmed
        note = (
            "byte-identical after excising ASYNC_DFFHx1_ASAP7_75t_R from Pin-3D base SEQ "
            "(removed upstream in ORFS, unused by r1 Ibex)"
        )
    elif mode == "upstream_rechar_250407":
        ok = (
            set(stock_hdr["cells"]) == set(base_hdr["cells"])
            and stock_hdr["nom_temperature"] == EXPECTED_PVT["FF"]["nom_temperature"]
            and stock_hdr["nom_voltage"] == EXPECTED_PVT["FF"]["nom_voltage"]
            and base_hdr["nom_temperature"] == EXPECTED_PVT["TT"]["nom_temperature"]
            and base_hdr["nom_voltage"] == EXPECTED_PVT["TT"]["nom_voltage"]
        )
        note = (
            "Pin-3D SIMPLE_FF used older Nov 2020 211120 (whose header carries 25 C / 0.7 V); "
            "ORFS SIMPLE_FF_211120.lib.gz symlinks to 250407 (0 C / 0.77 V); all 56 cell names match"
        )
    else:
        raise ValueError(f"unknown orfs_ff_mode {mode!r}")

    return {
        "ok": ok,
        "mode": mode,
        "note": note,
        "stock_file": stock_path.name,
        "resolved_stock_file": resolved_name,
        "stock_sha256": digest_file(stock_path),
        "stock_decompressed_sha256": stock_decompressed_sha,
        "pin3d_base_file": pin3d_base_path.name,
        "pin3d_base_sha256": base_sha,
        "byte_identical": stock_text == base_text,
        "stock_cell_count": len(stock_hdr["cells"]),
        "pin3d_base_cell_count": len(base_hdr["cells"]),
        "stock_pvt": {"nom_temperature": stock_hdr["nom_temperature"], "nom_voltage": stock_hdr["nom_voltage"]},
        "pin3d_base_pvt": {"nom_temperature": base_hdr["nom_temperature"], "nom_voltage": base_hdr["nom_voltage"]},
    }


def check_inventory_coverage(inventory_path, tt_cells_by_tier, *, expected_sha=INVENTORY_SHA):
    """Verify every tier master used by r1 Ibex exists as <master>_<tier> in that tier's TT libs."""
    inventory_path = Path(inventory_path)
    inv_sha = verify_file(inventory_path, expected_sha) if expected_sha is not None else digest_file(inventory_path)
    inv = json.loads(inventory_path.read_bytes())
    rows = inv.get("rectangles")
    if not rows:
        raise ValueError(f"{inventory_path}: missing or empty rectangles list")

    required = {tier: set() for tier in TIERS}
    for row in rows:
        tier = row.get("tier")
        master = row.get("master")
        if tier not in TIERS or not isinstance(master, str) or not master.endswith(f"_{tier}"):
            raise ValueError(f"{inventory_path}: invalid tier/master entry {tier!r}/{master!r}")
        required[tier].add(master)

    report = {"inventory_sha256": inv_sha, "tiers": {}}
    missing_all = {}
    for tier in TIERS:
        if not required[tier]:
            raise ValueError(f"{inventory_path}: tier {tier!r} has zero required masters")
        missing = sorted(required[tier] - tt_cells_by_tier[tier])
        report["tiers"][tier] = {
            "required_masters": len(required[tier]),
            "available_tt_cells": len(tt_cells_by_tier[tier]),
            "missing_masters": missing,
        }
        if missing:
            missing_all[tier] = missing
    if missing_all:
        raise ValueError(f"generated TT tier Liberties missing r1 Ibex masters: {missing_all}")
    return report


def build_record(
    stock_dir,
    pin3d_base_ff_dir,
    pin3d_ff_dir,
    inventory_path,
    out_dir,
    *,
    families=RVT_FAMILIES,
    orfs_pins=ORFS_STOCK_PINS,
    pin3d_base_pins=PIN3D_BASE_FF_PINS,
    pin3d_ff_pins=PIN3D_FF_PINS,
    inventory_sha=INVENTORY_SHA,
    verify_image=False,
    image=None,
    memory_peak=cgroup_peak_bytes,
):
    """A21 pipeline: byte-validate FF regeneration + ORFS FF audit + r1 inventory coverage -> emit TT libs."""
    stock_dir = Path(stock_dir)
    base_dir = Path(pin3d_base_ff_dir)
    ff_dir = Path(pin3d_ff_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    img = os.environ.get("ORFS_IMAGE") if image is None else image

    manifest = {
        "stage": "tierlib",
        "status": "failed",
        "ok": False,
        "orfs_image": img,
        "pin3d_commit": PIN3D_COMMIT,
        "stock_dir": str(stock_dir),
        "corner_note": CORNER_MIX_NOTE,
        "ff_byte_validation_passed": False,
        "orfs_ff_audit_passed": False,
        "inventory_coverage_passed": False,
        "ff_byte_validation": {},
        "orfs_ff_audit": {},
        "inventory_coverage": None,
        "tt_outputs": {},
    }
    start = time.monotonic()
    try:
        if verify_image and img != ORFS_IMAGE:
            raise ValueError(f"unpinned ORFS image {img!r}; expected {ORFS_IMAGE!r}")
        if memory_peak is not None:
            memory_peak()

        # Step 1a (A21 converter exactness): Pin-3D base FF -> tier FF must be 10/10 byte-identical.
        ff_all_ok = True
        for spec in families:
            base_path = base_dir / spec["pin3d_base_ff_file"]
            if pin3d_base_pins is not None and spec["pin3d_base_ff_file"] in pin3d_base_pins:
                verify_file(base_path, pin3d_base_pins[spec["pin3d_base_ff_file"]])
            for tier in TIERS:
                out_name = f"{spec['pin3d_ff_stem']}.{tier}.lib"
                ref_path = ff_dir / out_name
                if pin3d_ff_pins is not None and out_name in pin3d_ff_pins:
                    verify_file(ref_path, pin3d_ff_pins[out_name])
                rebuilt = out_dir / "ff_rebuilt" / out_name
                conv = convert_file(base_path, tier, rebuilt, overwrite=False)
                val = validate_file(rebuilt, ref_path)
                manifest["ff_byte_validation"][out_name] = {
                    "source_file": conv["input_file"],
                    "source_sha256": conv["input_sha256"],
                    "rebuilt_relpath": f"ff_rebuilt/{out_name}",
                    "rebuilt_sha256": val["ours_sha256"],
                    "pin3d_ref_sha256": val["ref_sha256"],
                    "byte_identical": val["byte_identical"],
                    "ok": val["ok"],
                    "cell_count": conv["cell_count"],
                    **({"first_diff": val["first_diff"]} if "first_diff" in val else {}),
                }
                if not val["ok"]:
                    ff_all_ok = False
        manifest["ff_byte_validation_passed"] = ff_all_ok
        if not ff_all_ok:
            raise RuntimeError("A21 FF tier byte validation failed; TT generation skipped")

        # Step 1b (A21 stock ORFS FF vs Pin-3D base FF provenance audit).
        audit_all_ok = True
        for spec in families:
            stock_path = stock_dir / spec["orfs_ff_file"]
            if not stock_path.is_file():
                raise FileNotFoundError(f"missing stock ORFS FF file: {stock_path}")
            if orfs_pins is not None and spec["orfs_ff_file"] in orfs_pins:
                verify_file(stock_path, orfs_pins[spec["orfs_ff_file"]])
            aud = audit_stock_vs_pin3d_base(
                stock_path,
                base_dir / spec["pin3d_base_ff_file"],
                spec["orfs_ff_mode"],
                expected_target=spec.get("orfs_ff_expected_target"),
            )
            manifest["orfs_ff_audit"][spec["family"]] = aud
            if not aud["ok"]:
                audit_all_ok = False
        manifest["orfs_ff_audit_passed"] = audit_all_ok
        if not audit_all_ok:
            raise RuntimeError("A21 stock ORFS FF vs Pin-3D base FF audit failed; TT generation skipped")

        # Step 2: convert stock ORFS TT libs in memory, verify uniform 25 C / 0.7 V + r1 inventory coverage,
        # and only then write the TT tier files to disk.
        exp_tt = EXPECTED_PVT["TT"]
        staged_tt = []
        tt_cells_by_tier = {tier: set() for tier in TIERS}
        for spec in families:
            stock_path = stock_dir / spec["orfs_tt_file"]
            if not stock_path.is_file():
                raise FileNotFoundError(f"missing stock ORFS TT file: {stock_path}")
            stock_sha = (
                verify_file(stock_path, orfs_pins[spec["orfs_tt_file"]])
                if (orfs_pins is not None and spec["orfs_tt_file"] in orfs_pins)
                else digest_file(stock_path)
            )
            stock_text = read_liberty_text(stock_path)
            resolved_name = stock_path.resolve().name
            for tier in TIERS:
                out_name = f"{spec['tt_out_stem']}.{tier}.lib"
                converted, _ = convert_liberty_text(stock_text, tier)
                hdr = inspect_liberty_header(converted)
                if not (
                    math.isclose(hdr["nom_temperature"], exp_tt["nom_temperature"], rel_tol=0.0, abs_tol=1e-9)
                    and math.isclose(hdr["nom_voltage"], exp_tt["nom_voltage"], rel_tol=0.0, abs_tol=1e-9)
                ):
                    raise ValueError(
                        f"{out_name}: unexpected TT PVT ({hdr['nom_temperature']} C, {hdr['nom_voltage']} V); "
                        f"expected ({exp_tt['nom_temperature']} C, {exp_tt['nom_voltage']} V)"
                    )
                if not all(c.endswith(f"_{tier}") for c in hdr["cells"]):
                    raise ValueError(f"{out_name}: cell name missing _{tier} suffix")
                overlap = tt_cells_by_tier[tier] & set(hdr["cells"])
                if overlap:
                    raise ValueError(f"{out_name}: duplicate cell across {tier} TT libs: {sorted(overlap)[:5]}")
                tt_cells_by_tier[tier].update(hdr["cells"])
                staged_tt.append((spec["family"], tier, out_name, stock_path.name, resolved_name, stock_sha, converted, hdr))

        manifest["inventory_coverage"] = check_inventory_coverage(
            inventory_path, tt_cells_by_tier, expected_sha=inventory_sha
        )
        manifest["inventory_coverage_passed"] = True

        for family, tier, out_name, stock_name, resolved_name, stock_sha, converted, hdr in staged_tt:
            out_path = out_dir / "tt" / out_name
            write_text_atomic(converted, out_path, overwrite=False)
            manifest["tt_outputs"][out_name] = {
                "family": family,
                "tier": tier,
                "stock_file": stock_name,
                "resolved_stock_file": resolved_name,
                "stock_sha256": stock_sha,
                "output_relpath": f"tt/{out_name}",
                "output_sha256": digest_file(out_path),
                "library": hdr["library"],
                "cell_count": len(hdr["cells"]),
                "pvt": {"nom_temperature": hdr["nom_temperature"], "nom_voltage": hdr["nom_voltage"]},
            }

        manifest["status"] = "ok"
        manifest["ok"] = True
    except Exception as exc:  # noqa: BLE001 - retain failed-run manifest and cost receipt (L86)
        manifest["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        manifest["wall_s"] = time.monotonic() - start
        if memory_peak is not None:
            try:
                manifest["peak_container_bytes"] = memory_peak()
            except (OSError, ValueError) as exc:
                manifest["peak_container_bytes"] = None
                manifest["memory_error"] = str(exc)
                manifest["ok"] = False
                if manifest["status"] == "ok":
                    manifest["status"] = "failed"
        write_json_atomic(manifest, out_dir / "manifest.json", overwrite=True)
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_conv = sub.add_parser("convert", help="Convert one stock Liberty (.lib or .lib.gz) to a tier Liberty")
    p_conv.add_argument("stock_lib", type=Path)
    p_conv.add_argument("tier", choices=TIERS)
    p_conv.add_argument("out_lib", type=Path)
    p_conv.add_argument("--overwrite", action="store_true")

    p_val = sub.add_parser("validate", help="Byte/SHA-256 compare a converted Liberty against a Pin-3D reference")
    p_val.add_argument("ours_lib", type=Path)
    p_val.add_argument("ref_lib", type=Path)
    p_val.add_argument("--json-out", type=Path, default=None)

    p_rec = sub.add_parser("build-record", help="A21 pipeline: validate FF tier libs + inventory, then emit TT libs")
    p_rec.add_argument("stock_dir", type=Path)
    p_rec.add_argument("pin3d_base_ff_dir", type=Path)
    p_rec.add_argument("pin3d_ff_dir", type=Path)
    p_rec.add_argument("inventory_json", type=Path)
    p_rec.add_argument("out_dir", type=Path)
    p_rec.add_argument("--verify-image", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "convert":
        res = convert_file(args.stock_lib, args.tier, args.out_lib, overwrite=args.overwrite)
        print(json.dumps({k: v for k, v in res.items() if k != "cells"}, indent=2))
        return 0
    if args.cmd == "validate":
        rep = validate_file(args.ours_lib, args.ref_lib)
        if args.json_out is not None:
            write_json_atomic(rep, args.json_out, overwrite=True)
        print(json.dumps(rep, indent=2))
        return 0 if rep["ok"] else 1
    manifest = build_record(
        args.stock_dir,
        args.pin3d_base_ff_dir,
        args.pin3d_ff_dir,
        args.inventory_json,
        args.out_dir,
        verify_image=args.verify_image,
    )
    print(
        json.dumps(
            {
                "status": manifest["status"],
                "ok": manifest["ok"],
                "ff_byte_validation_passed": manifest["ff_byte_validation_passed"],
                "orfs_ff_audit_passed": manifest["orfs_ff_audit_passed"],
                "inventory_coverage_passed": manifest["inventory_coverage_passed"],
                "tt_output_count": len(manifest["tt_outputs"]),
                "wall_s": round(manifest["wall_s"], 3),
                "peak_container_bytes": manifest.get("peak_container_bytes"),
                "error": manifest.get("error"),
            },
            indent=2,
        )
    )
    return 0 if manifest["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
