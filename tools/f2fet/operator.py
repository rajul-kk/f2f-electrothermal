"""`f2fet operator` command: PACT capture or 3D-ICE linear thermal operator with content-addressed cache.

Uses _g4.py, from gates/g4/dry_loop.py (build_operator, project_operator_cost, cgroup_peak_bytes)
and opentsense.thermal.{response,run,runaway} unchanged.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
import time
from pathlib import Path

import numpy as np
from opentsense.stack import model
from opentsense.thermal import response, run, runaway

from . import _g2 as g2
from . import _g4 as g4
from . import (
    IMAGE,
    check_sha256_format,
    read_sha256_sidecar,
    verify_optional_sha,
    write_sha256_sidecar,
)

SOLVERS = ("pact", "ice")
DIES = ("bottom", "upper")


def load_r(r_path: Path, r_sha: str) -> tuple[np.ndarray, int]:
    """Verify R.npz against r_sha (and any R.npz.sha256 beside it), load it, check shape, dies and finiteness."""
    g4.verify_file(r_path, r_sha)
    sidecar = r_path.with_name(r_path.name + ".sha256")
    if sidecar.is_file() and read_sha256_sidecar(sidecar) != r_sha:
        raise ValueError(f"{sidecar} disagrees with R_sha256 {r_sha}")
    try:
        with np.load(r_path, allow_pickle=False) as data:
            r_mat = np.asarray(data["R"], dtype=np.float64)
            die_n = int(data["die_n"])
            dies = tuple(str(d) for d in data["dies"])
    except Exception as exc:
        raise ValueError(f"invalid operator {r_path} ({exc})") from exc
    n_total = 2 * die_n * die_n
    if dies != DIES or r_mat.shape != (n_total, n_total) or not np.isfinite(r_mat).all():
        raise ValueError(f"operator {r_path}: unexpected shape {r_mat.shape}, dies {dies} or nonfinite values")
    return r_mat, die_n


def container_mem_cap_bytes(default: int, path: Path = Path("/sys/fs/cgroup/memory.max")) -> int:
    """This container's cgroup v2 memory limit (f2fet.sh --memory); `default` when unlimited or not in one."""
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return default
    return int(value) if value.isdigit() else default


def operator_cache_key(stack_sha256: str, solver: str, image: str = IMAGE, use_d4: bool = True) -> str:
    """Content-addressed cache key from (stack_sha256, solver, image_digest), plus 3D-ICE's no-D4 mode when set."""
    check_sha256_format(stack_sha256, "stack_sha256")
    if solver not in SOLVERS:
        raise ValueError(f"unsupported solver {solver!r}; expected one of {SOLVERS}")
    if not isinstance(image, str) or not image.strip():
        raise ValueError(f"invalid image digest {image!r}")
    # the default (D4) payload is unchanged, so existing cache entries keep their keys
    mode = "no-d4\n" if solver == "ice" and not use_d4 else ""
    payload = f"{stack_sha256}\n{solver}\n{image}\n{mode}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _die_window(stack) -> tuple[int, int, int, int, int]:
    """Return (i0, i1, j0, j1, n) for the active square die region shared by both F2F tiers."""
    by_name = {layer.name: layer for layer in stack.dies}
    if set(by_name) != set(DIES):
        raise ValueError(f"expected F2F dies {DIES}, got {tuple(by_name)}")
    nx, ny = stack.grid
    windows = []
    for die in DIES:
        layer = by_name[die]
        if not layer.regions:
            windows.append((0, ny, 0, nx))
        elif len(layer.regions) == 1:
            j0, j1, i0, i1 = stack.cells(layer.regions[0].rect_um)
            windows.append((i0, i1, j0, j1))
        else:
            raise ValueError(f"die {die!r} has {len(layer.regions)} regions; expected 0 or 1")
    if windows[0] != windows[1]:
        raise ValueError(f"bottom and upper die windows differ: {windows[0]} vs {windows[1]}")
    i0, i1, j0, j1 = windows[0]
    n_y, n_x = i1 - i0, j1 - j0
    if n_y != n_x or n_y <= 0:
        raise ValueError(f"die window must be square and non-empty, got ({n_y}, {n_x})")
    return i0, i1, j0, j1, n_y


def _is_centered_third(stack, i0: int, i1: int, j0: int, j1: int, n: int) -> bool:
    return stack.grid == (3 * n, 3 * n) and i0 == n and i1 == 2 * n and j0 == n and j1 == 2 * n


def _is_d4_symmetric(stack, i0: int, i1: int, j0: int, j1: int, n: int) -> bool:
    nx, ny = stack.grid
    if nx != ny or not math.isclose(stack.size_um[0], stack.size_um[1], rel_tol=0.0, abs_tol=1e-9):
        return False
    if stack.coldplate is not None:
        return False
    if i0 != j0 or i1 != j1 or i0 + i1 != ny:
        return False
    # rot90 and transpose generate D4: every layer's material map must be invariant under both.
    for layer in stack.layers:
        m = stack.material_map(layer)
        if not (np.array_equal(m, np.rot90(m)) and np.array_equal(m, m.T)):
            return False
    return True


def _d4_apply(arr: np.ndarray, t_idx: int) -> np.ndarray:
    """Apply the t_idx-th element of D4 (0..7) to a 2D square array."""
    out = np.fliplr(arr) if (t_idx >= 4) else arr
    return np.rot90(out, k=t_idx % 4)


def build_pact_operator_general(stack, workdir: Path) -> np.ndarray:
    """Build two-tier PACT capture operator for any F2F die window via opentsense.thermal.response.build."""
    i0, i1, j0, j1, _ = _die_window(stack)
    nx, ny = stack.grid
    mask = np.zeros((ny, nx), dtype=bool)
    mask[i0:i1, j0:j1] = True
    observe = {die: mask.copy() for die in DIES}
    basis = []
    for die in DIES:
        for r in range(i0, i1):
            for c in range(j0, j1):
                pat = {d.name: np.zeros((ny, nx), dtype=float) for d in stack.dies}
                pat[die][r, c] = 1.0
                basis.append(pat)
    r_raw = response.build(stack, basis, str(workdir), observe=observe, dtype=np.float64)
    return np.asarray(r_raw.T, dtype=np.float64)


def build_ice_operator(
    stack,
    workdir: Path,
    *,
    use_d4: bool = True,
    run_3dice_fn=None,
    timeout: float = 900.0,
) -> np.ndarray:
    """Build two-tier 3D-ICE linear rise operator R[i, j] = dT_i / dP_j.

    Uses exact D4 symmetry on centered square stacks (2 * ((n+1)//2)*((n+1)//2+1)/2 solves)
    unless use_d4=False or the stack is not D4-symmetric.
    """
    runner = run.run_3dice if run_3dice_fn is None else run_3dice_fn
    i0, i1, j0, j1, n = _die_window(stack)
    nx, ny = stack.grid
    half = n * n
    r_mat = np.zeros((2 * half, 2 * half), dtype=np.float64)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    def _solve_impulse(src_die: str, r_loc: int, c_loc: int, tag: str) -> tuple[np.ndarray, np.ndarray]:
        pat = {d.name: np.zeros((ny, nx), dtype=float) for d in stack.dies}
        pat[src_die][i0 + r_loc, j0 + c_loc] = 1.0
        wd = workdir / tag
        wd.mkdir(parents=True, exist_ok=True)
        fields = runner(stack, pat, str(wd), timeout=timeout)
        rise_b = np.asarray(fields["bottom"][i0:i1, j0:j1], dtype=np.float64) - stack.ambient_K
        rise_u = np.asarray(fields["upper"][i0:i1, j0:j1], dtype=np.float64) - stack.ambient_K
        if not (np.isfinite(rise_b).all() and np.isfinite(rise_u).all()):
            raise RuntimeError(f"3D-ICE impulse {tag}: non-finite temperature rise")
        return rise_b, rise_u

    if use_d4 and _is_d4_symmetric(stack, i0, i1, j0, j1, n):
        m = (n + 1) // 2
        wedge = [(r, c) for r in range(m) for c in range(r, m)]
        filled = np.zeros(2 * half, dtype=bool)
        for die_idx, src_die in enumerate(DIES):
            for r0, c0 in wedge:
                rise_b, rise_u = _solve_impulse(src_die, r0, c0, f"ice_{src_die}_{r0:02d}_{c0:02d}")
                unit_src = np.zeros((n, n), dtype=np.int8)
                unit_src[r0, c0] = 1
                for t_idx in range(8):
                    pos = np.argwhere(_d4_apply(unit_src, t_idx) == 1)
                    rt, ct = int(pos[0, 0]), int(pos[0, 1])
                    col = die_idx * half + rt * n + ct
                    if filled[col]:
                        continue
                    r_mat[:half, col] = _d4_apply(rise_b, t_idx).ravel()
                    r_mat[half:, col] = _d4_apply(rise_u, t_idx).ravel()
                    filled[col] = True
        if not filled.all():
            raise RuntimeError("3D-ICE D4 reconstruction left unfilled columns")
        return r_mat

    for die_idx, src_die in enumerate(DIES):
        for r_loc in range(n):
            for c_loc in range(n):
                rise_b, rise_u = _solve_impulse(src_die, r_loc, c_loc, f"ice_{src_die}_{r_loc:02d}_{c_loc:02d}")
                col = die_idx * half + r_loc * n + c_loc
                r_mat[:half, col] = rise_b.ravel()
                r_mat[half:, col] = rise_u.ravel()
    return r_mat


def verify_cached_entry(
    entry_dir: Path,
    *,
    expected_stack_sha: str,
    expected_solver: str,
    expected_image: str,
    expected_key: str,
) -> dict | None:
    """Return verified receipt dict on cache hit, None on clean miss, or raise ValueError on corruption/mismatch."""
    entry_dir = Path(entry_dir)
    receipt_path = entry_dir / "receipt.json"
    r_path = entry_dir / "R.npz"

    present = [p for p in (receipt_path, r_path, entry_dir / "R.npz.sha256") if p.exists()]
    if not present:
        return None
    if not (receipt_path.is_file() and r_path.is_file()):
        raise ValueError(f"corrupted operator cache entry {entry_dir}: incomplete files")

    try:
        rec = json.loads(receipt_path.read_bytes())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"corrupted operator cache entry {entry_dir}: unreadable receipt.json ({exc})") from exc

    if not isinstance(rec, dict) or rec.get("ok") is not True or rec.get("status") != "ok":
        raise ValueError(f"corrupted operator cache entry {entry_dir}: receipt is not ok")
    if rec.get("cache_key") != expected_key:
        raise ValueError(f"cached operator {entry_dir}: cache_key mismatch")
    if rec.get("stack_sha256") != expected_stack_sha:
        raise ValueError(f"cached operator {entry_dir}: stack_sha256 mismatch")
    if rec.get("solver") != expected_solver:
        raise ValueError(f"cached operator {entry_dir}: solver mismatch")
    if rec.get("image") != expected_image:
        raise ValueError(f"cached operator {entry_dir}: image mismatch")

    r_mat, _ = load_r(r_path, check_sha256_format(rec.get("R_sha256"), "cached R_sha256"))
    runaway.operator(r_mat)
    return rec


def _copy_operator_artifacts(src_dir: Path, dst_dir: Path, receipt: dict, *, cache_hit: bool) -> dict:
    dst_dir = Path(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    expected_r_sha = check_sha256_format(receipt["R_sha256"], "R_sha256")
    r_bytes = (src_dir / "R.npz").read_bytes()
    if hashlib.sha256(r_bytes).hexdigest() != expected_r_sha:
        raise ValueError(f"{src_dir / 'R.npz'}: hash changed while copying")
    out_r = dst_dir / "R.npz"
    g4.atomic_bytes(out_r, r_bytes)
    g4.verify_file(out_r, expected_r_sha)
    write_sha256_sidecar(out_r, expected_r_sha)
    out_rec = {**receipt, "cache_hit": bool(cache_hit)}
    g4.write_json_atomic(dst_dir / "receipt.json", out_rec)
    return out_rec


def _build_general_operator(
    stack,
    stack_sha: str,
    solver: str,
    build_dir: Path,
    *,
    builder,
    timeout: float,
    memory_peak,
    img: str | None,
    mem_cap_bytes: int,
) -> tuple[bool, dict]:
    """General path for stacks whose die window is not centered-third (lid_widths != 3)."""
    _, _, _, _, n = _die_window(stack)
    proj = g2.project_cost(stack, solver, mem_cap_bytes=mem_cap_bytes)
    r_bytes = (2 * n * n) ** 2 * 8  # the dense float64 R held beside the solver
    proj["r_matrix_bytes"] = r_bytes
    proj["projected_peak_bytes"] += r_bytes
    proj["projected_peak_gib"] = proj["projected_peak_bytes"] / 1024**3
    proj["exceeds_cap"] = proj["projected_peak_bytes"] > mem_cap_bytes
    build_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "stage": "operator",
        "solver": solver,
        "status": "failed",
        "ok": False,
        "image": img,
        "stack_sha256": stack_sha,
        "common_grid": list(stack.grid),
        "thermal_planes": sum(1 for _ in stack.sublayers()),
        "cost_projection": proj,
    }
    start = time.monotonic()
    try:
        if img != IMAGE:
            raise ValueError(f"unpinned image {img!r}; expected {IMAGE!r}")
        if not (math.isfinite(timeout) and timeout > 0):
            raise ValueError("timeout must be positive")
        memory_peak()
        if proj["exceeds_cap"]:
            record["status"] = "refused-by-budget"
            record["refused_by_budget"] = True
            record["refusal_reason"] = (
                f"projected peak {proj['projected_peak_gib']:.2f} GiB exceeds cap {proj['cap_gib']:.2f} GiB"
            )
        else:
            r_mat = np.asarray(builder(stack, build_dir / "work"), dtype=np.float64)
            n_total = 2 * n * n
            if r_mat.shape != (n_total, n_total) or not np.isfinite(r_mat).all():
                raise ValueError(f"operator R shape {r_mat.shape} differs from ({n_total}, {n_total}) or is nonfinite")
            r_min, r_max = float(r_mat.min()), float(r_mat.max())
            sym_abs = float(np.abs(r_mat - r_mat.T).max())
            pos_ok = bool(r_min >= -1e-12 * max(abs(r_min), abs(r_max)))
            runaway.operator(r_mat)
            r_path = build_dir / "R.npz"
            g4.write_npz_atomic(r_path, R=r_mat, dies=np.array(DIES), die_n=np.array(n), ambient_K=np.array(stack.ambient_K))
            record.update(
                R_shape=list(r_mat.shape),
                R_min_K_per_W=r_min,
                R_max_K_per_W=r_max,
                symmetry_max_abs_K_per_W=sym_abs,
                symmetry_rel=sym_abs / max(abs(r_max), 1e-30),
                positivity_ok=pos_ok,
                R_sha256=g4.digest_file(r_path),
                status="ok",
                ok=True,
            )
    except Exception as exc:  # noqa: BLE001 - retain failed-unit receipt
        record["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        record["wall_s"] = time.monotonic() - start
        try:
            record["peak_container_bytes"] = memory_peak()
        except (OSError, ValueError) as exc:
            record["peak_container_bytes"] = None
            record["memory_error"] = str(exc)
            record["ok"] = False
            if record["status"] == "ok":
                record["status"] = "failed"
        record["scratch_bytes"] = sum(p.stat().st_size for p in build_dir.rglob("*") if p.is_file())
        g4.write_json_atomic(build_dir / "receipt.json", record)
    return record["ok"], record


def build_or_load_operator(
    stack_path: Path,
    *,
    solver: str = "pact",
    out_dir: Path | None = None,
    cache_dir: Path | None = None,
    expected_stack_sha: str | None = None,
    timeout: float = 900.0,
    use_d4: bool = True,
    build_fn=None,
    run_3dice_fn=None,
    memory_peak=None,
    image: str | None = None,
    mem_cap_bytes: int | None = None,
) -> tuple[bool, dict]:
    """Build or load a content-addressed thermal operator R, verifying all hashes strictly."""
    if solver not in SOLVERS:
        raise ValueError(f"unsupported solver {solver!r}; expected one of {SOLVERS}")
    if out_dir is None and cache_dir is None:
        raise ValueError("operator requires at least one of out_dir or cache_dir")
    if not (math.isfinite(timeout) and timeout > 0):
        raise ValueError(f"timeout must be finite and > 0, got {timeout!r}")

    stack_path = Path(stack_path)
    if stack_path.is_dir():
        stack_path = stack_path / "stack.yaml"
    if not stack_path.is_file():
        raise ValueError(f"missing stack file: {stack_path}")

    stack_sha = verify_optional_sha(stack_path, expected_stack_sha, label="stack_sha")
    stack = model.load(stack_path)
    i0, i1, j0, j1, n = _die_window(stack)

    img = os.environ.get("OPENTSENSE_IMAGE") if image is None else image
    if img != IMAGE:
        raise ValueError(f"unpinned image {img!r}; expected {IMAGE!r}")

    cache_key = operator_cache_key(stack_sha, solver, img, use_d4)
    target_dir = (Path(cache_dir) / cache_key) if cache_dir is not None else Path(out_dir)

    cached = verify_cached_entry(
        target_dir,
        expected_stack_sha=stack_sha,
        expected_solver=solver,
        expected_image=img,
        expected_key=cache_key,
    )
    if cached is not None:
        if out_dir is not None and Path(out_dir).resolve() != target_dir.resolve():
            return True, _copy_operator_artifacts(target_dir, Path(out_dir), cached, cache_hit=True)
        return True, {**cached, "cache_hit": True}

    mem_fn = g4.cgroup_peak_bytes if memory_peak is None else memory_peak
    cap_bytes = container_mem_cap_bytes(g4.CONTAINER_MEM_CAP_BYTES) if mem_cap_bytes is None else mem_cap_bytes

    if build_fn is not None:
        effective_builder = build_fn
    elif solver == "ice":
        effective_builder = lambda st, wd: build_ice_operator(  # noqa: E731
            st, wd, use_d4=use_d4, run_3dice_fn=run_3dice_fn, timeout=timeout
        )
    elif _is_centered_third(stack, i0, i1, j0, j1, n):
        effective_builder = None  # let dry_loop.build_operator invoke its own _build_pact_operator
    else:
        effective_builder = build_pact_operator_general

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(tempfile.mkdtemp(prefix=f".f2fet-op-{cache_key[:12]}-", dir=target_dir.parent))
    build_dir = tmp_root / "build"
    try:
        if solver == "pact" and _is_centered_third(stack, i0, i1, j0, j1, n):  # G4's budget is PACT's
            stage_bundle = tmp_root / "bundle"
            (stage_bundle / "n16").mkdir(parents=True)
            shutil.copyfile(stack_path, stage_bundle / "n16" / "stack.yaml")
            ok = g4.build_operator(
                stage_bundle,
                "n16",
                build_dir,
                expected_stack_sha=stack_sha,
                timeout=timeout,
                build_fn=effective_builder,
                memory_peak=mem_fn,
                image=img,
                mem_cap_bytes=cap_bytes,
            )
            rec = json.loads((build_dir / "receipt.json").read_bytes())
        else:
            ok, rec = _build_general_operator(
                stack,
                stack_sha,
                solver,
                build_dir,
                builder=effective_builder,
                timeout=timeout,
                memory_peak=mem_fn,
                img=img,
                mem_cap_bytes=cap_bytes,
            )

        rec["solver"] = solver
        if solver == "ice":
            rec["use_d4"] = use_d4
        rec["cache_key"] = cache_key
        rec["cache_hit"] = False
        if not ok:
            if out_dir is not None:
                Path(out_dir).mkdir(parents=True, exist_ok=True)
                g4.write_json_atomic(Path(out_dir) / "receipt.json", rec)
            return False, rec

        # Commit verified artifacts cleanly into target_dir (atomic per file).
        target_dir.mkdir(parents=True, exist_ok=True)
        final_rec = _copy_operator_artifacts(build_dir, target_dir, rec, cache_hit=False)
        if out_dir is not None and Path(out_dir).resolve() != target_dir.resolve():
            final_rec = _copy_operator_artifacts(target_dir, Path(out_dir), final_rec, cache_hit=False)
        return True, final_rec
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
