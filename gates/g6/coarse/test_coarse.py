"""Host tests for gates/g6/coarse (no Docker, no OpenFOAM)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest

COARSE_DIR = Path(__file__).resolve().parent
if str(COARSE_DIR) not in sys.path:
    sys.path.insert(0, str(COARSE_DIR))

import compare_screen as cs  # noqa: E402
import make_case as mc  # noqa: E402
import post  # noqa: E402


def _lid_face_centres(z: float) -> np.ndarray:
    """Uniform 30x30 face centres on the 15x15 mm lid at height z (0.5 mm pitch)."""
    xs = mc.X_LID_0 + (np.arange(30) + 0.5) * mc.DX_M
    ys = mc.Y_LID_0 + (np.arange(30) + 0.5) * mc.DY_M
    yy, xx = np.meshgrid(ys, xs, indexing="ij")
    zz = np.full_like(xx, z)
    return np.column_stack([xx.ravel(), yy.ravel(), zz.ravel()])


def _write_vector_field(path: Path, location: str, obj: str, patches: dict[str, np.ndarray]) -> None:
    blocks = []
    for name, vecs in patches.items():
        body = "\n".join(f"({v[0]:.10g} {v[1]:.10g} {v[2]:.10g})" for v in vecs)
        blocks.append(
            f"    {name}\n    {{\n        type calculated;\n"
            f"        value nonuniform List<vector>\n{len(vecs)}\n(\n{body}\n);\n    }}"
        )
    text = (
        mc._header("volVectorField", location, obj)
        + "dimensions [0 1 0 0 0 0 0];\ninternalField uniform (0 0 0);\n"
        + "boundaryField\n{\n"
        + "\n".join(blocks)
        + "\n}\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _write_scalar_field(path: Path, location: str, obj: str, patches: dict[str, np.ndarray]) -> None:
    blocks = []
    for name, vals in patches.items():
        blocks.append(
            f"    {name}\n    {{\n        type calculated;\n"
            f"        value {mc.format_scalar_list(vals)};\n    }}"
        )
    text = (
        mc._header("volScalarField", location, obj)
        + "dimensions [0 0 0 1 0 0 0];\ninternalField uniform 300;\n"
        + "boundaryField\n{\n"
        + "\n".join(blocks)
        + "\n}\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _synthetic_solver_log(
    final_time: int = 4000,
    *,
    air_ux: float = 2.0e-7,
    air_uy: float = 3.0e-7,
    air_uz: float = 4.0e-7,
    air_h: float = 5.0e-8,
    air_prgh: float = 6.0e-7,
    air_k: float = 2.5e-7,
    air_omega: float = 3.5e-7,
    lid_h: float = 2.0e-9,
    sink_h: float = 3.0e-9,
    include_sink: bool = True,
    include_k_omega: bool = True,
) -> str:
    """Build a realistic two-step chtMultiRegionSimpleFoam v2412 solver.log with kOmegaSST and energyCoupling."""
    lines = [
        "Time = 3000",
        "",
        "Solving for fluid region air",
        "DILUPBiCGStab:  Solving for Ux, Initial residual = 5.0e-05, Final residual = 5.0e-06, No Iterations 2",
        "DILUPBiCGStab:  Solving for Uy, Initial residual = 6.0e-05, Final residual = 6.0e-06, No Iterations 2",
        "DILUPBiCGStab:  Solving for Uz, Initial residual = 7.0e-05, Final residual = 7.0e-06, No Iterations 2",
        "DILUPBiCGStab:  Solving for h, Initial residual = 8.0e-06, Final residual = 8.0e-07, No Iterations 2",
        "GAMG:  Solving for p_rgh, Initial residual = 9.0e-05, Final residual = 9.0e-06, No Iterations 3",
        "DILUPBiCGStab:  Solving for omega, Initial residual = 4.0e-05, Final residual = 4.0e-06, No Iterations 2",
        "DILUPBiCGStab:  Solving for k, Initial residual = 3.0e-05, Final residual = 3.0e-06, No Iterations 2",
        "Solving for solid region lid",
        "DICPCG:  Solving for h, Initial residual = 4.0e-07, Final residual = 1.0e-18, No Iterations 1",
        "Solving for solid region sink",
        "GAMG:  Solving for h, Initial residual = 5.0e-07, Final residual = 1.0e-18, No Iterations 1",
        "energyCoupling: 1/3",
        "Solving for fluid region air",
        "DILUPBiCGStab:  Solving for h, Initial residual = 2.0e-07, Final residual = 2.0e-08, No Iterations 1",
        "Solving for solid region lid",
        "DICPCG:  Solving for h, Initial residual = 1.0e-08, Final residual = 1.0e-18, No Iterations 1",
        "Solving for solid region sink",
        "GAMG:  Solving for h, Initial residual = 1.0e-08, Final residual = 1.0e-18, No Iterations 1",
        "ExecutionTime = 90.0 s  ClockTime = 91 s",
        "",
        f"Time = {final_time}",
        "",
        "Solving for fluid region air",
        f"DILUPBiCGStab:  Solving for Ux, Initial residual = {air_ux:.6e}, Final residual = 1.0e-10, No Iterations 1",
        f"DILUPBiCGStab:  Solving for Uy, Initial residual = {air_uy:.6e}, Final residual = 1.0e-10, No Iterations 1",
        f"DILUPBiCGStab:  Solving for Uz, Initial residual = {air_uz:.6e}, Final residual = 1.0e-10, No Iterations 1",
        f"DILUPBiCGStab:  Solving for h, Initial residual = {air_h:.6e}, Final residual = 1.0e-10, No Iterations 1",
        "Min/max T:300 325.1",
        f"GAMG:  Solving for p_rgh, Initial residual = {air_prgh:.6e}, Final residual = 1.0e-09, No Iterations 1",
        "GAMG:  Solving for p_rgh, Initial residual = 1.0e-10, Final residual = 1.0e-11, No Iterations 1",
    ]
    if include_k_omega:
        lines.extend([
            f"DILUPBiCGStab:  Solving for omega, Initial residual = {air_omega:.6e}, Final residual = 1.0e-10, No Iterations 1",
            f"DILUPBiCGStab:  Solving for k, Initial residual = {air_k:.6e}, Final residual = 1.0e-10, No Iterations 1",
        ])
    lines.extend([
        "Solving for solid region lid",
        f"DICPCG:  Solving for h, Initial residual = {lid_h:.6e}, Final residual = 1.0e-20, No Iterations 1",
    ])
    if include_sink:
        lines.extend([
            "Solving for solid region sink",
            f"GAMG:  Solving for h, Initial residual = {sink_h:.6e}, Final residual = 1.0e-20, No Iterations 1",
        ])
    # Repeated h solves per iteration from SIMPLE.energyCoupling sub-sweeps (smaller than outer-loop initial residuals).
    for sweep in (1, 2):
        lines.extend([
            f"energyCoupling: {sweep}/3",
            "Solving for fluid region air",
            "DILUPBiCGStab:  Solving for h, Initial residual = 1.0e-10, Final residual = 1.0e-12, No Iterations 1",
            "Solving for solid region lid",
            "DICPCG:  Solving for h, Initial residual = 1.0e-11, Final residual = 1.0e-20, No Iterations 1",
        ])
        if include_sink:
            lines.extend([
                "Solving for solid region sink",
                "GAMG:  Solving for h, Initial residual = 1.0e-11, Final residual = 1.0e-20, No Iterations 1",
            ])
    lines.extend(["ExecutionTime = 120.0 s  ClockTime = 121 s", "End", ""])
    return "\n".join(lines)


def _build_synthetic_case(
    case_dir: Path,
    *,
    q_lid_top_w: float = 10.0,
    q_lid_bot_whf_w: float = 10.0,
    q_air_w: float = 9.96,
    prev_scale_tilt: float = 1.0,
    prev_scale_mean: float = 1.0,
    air_dat_time: int = 4000,
    lid_dat_time: int = 4000,
    solver_log_text: str | None = None,
) -> tuple[Path, np.ndarray]:
    """Create a complete synthetic case with checkpoints 3000 & 4000, solver.log, and .dat files."""
    centres_top = _lid_face_centres(mc.Z_LID_1)
    # Smooth h_eff(x, y) on the lid top: higher upstream (low x) than downstream (high x).
    u = (centres_top[:, 0] - mc.X_LID_0) / mc.LID_SIDE_M
    v = (centres_top[:, 1] - mc.Y_LID_0) / mc.LID_SIDE_M
    h_face = 1200.0 + 800.0 * np.exp(-((u - 0.35) ** 2 + (v - 0.65) ** 2) / 0.14) + 400.0 * (1.0 - u)
    t_top = 310.0 + 15.0 * np.exp(-((centres_top[:, 0] - 0.015) ** 2 + (centres_top[:, 1] - 0.015) ** 2) / 2e-5)
    q_out = h_face * (t_top - mc.T_INLET_K)

    face_area = mc.DX_M * mc.DY_M
    scale = q_lid_top_w / float(np.sum(q_out * face_area))
    t_top_s = mc.T_INLET_K + (t_top - mc.T_INLET_K) * scale
    q_out_s = q_out * scale
    expected_h, _ = post.bin_h_eff(centres_top, q_out_s, t_top_s)

    case = mc.write_case(case_dir)
    _write_vector_field(
        case / "0" / "lid" / "C",
        "0/lid",
        "C",
        {"lidBottom": _lid_face_centres(mc.Z_LID_0), "lid_to_sink": centres_top},
    )
    mc.set_flux(case)

    # Previous checkpoint at 3000 (optionally tilted or scaled to test map-stability rejection).
    q_prev = q_out_s * prev_scale_mean * (1.0 + (prev_scale_tilt - 1.0) * (u - 0.5))
    _write_scalar_field(case / "3000" / "lid" / "T", "3000/lid", "T", {"lid_to_sink": t_top_s, "lidBottom": t_top_s + 1.0})
    _write_scalar_field(case / "3000" / "lid" / "wallHeatFlux", "3000/lid", "wallHeatFlux", {"lid_to_sink": -q_prev})

    # Latest checkpoint at 4000.
    _write_scalar_field(case / "4000" / "lid" / "T", "4000/lid", "T", {"lid_to_sink": t_top_s, "lidBottom": t_top_s + 1.0})
    _write_scalar_field(case / "4000" / "lid" / "wallHeatFlux", "4000/lid", "wallHeatFlux", {"lid_to_sink": -q_out_s})

    lid_dat = case / "postProcessing" / "lid" / "lidWallHeatFlux" / "0" / "wallHeatFlux.dat"
    lid_dat.parent.mkdir(parents=True, exist_ok=True)
    lid_dat.write_text(
        "# Time\tpatch\tmin\tmax\tintegral\n"
        f"3000\tlid_to_sink\t{-q_prev.max():.6e}\t{-q_prev.min():.6e}\t{-q_lid_top_w:.10e}\n"
        f"3000\tlidBottom\t0\t1e5\t{q_lid_bot_whf_w:.10e}\n"
        f"{lid_dat_time}\tlid_to_sink\t{-q_out_s.max():.6e}\t{-q_out_s.min():.6e}\t{-q_lid_top_w:.10e}\n"
        f"{lid_dat_time}\tlidBottom\t0\t1e5\t{q_lid_bot_whf_w:.10e}\n",
        encoding="utf-8",
    )
    air_dat = case / "postProcessing" / "air" / "airWallHeatFlux" / "0" / "wallHeatFlux.dat"
    air_dat.parent.mkdir(parents=True, exist_ok=True)
    air_dat.write_text(
        "# Time\tpatch\tmin\tmax\tintegral\n"
        f"3000\tair_to_sink\t1.0e1\t2.0e3\t{q_air_w:.10e}\n"
        f"{air_dat_time}\tair_to_sink\t1.0e1\t2.0e3\t{q_air_w:.10e}\n",
        encoding="utf-8",
    )

    log_txt = _synthetic_solver_log(4000) if solver_log_text is None else solver_log_text
    (case / "solver.log").write_text(log_txt, encoding="utf-8", newline="\n")
    return case, expected_h


def test_q_list_integrates_to_10_W_and_is_adiabatic_outside_die(tmp_path):
    die_power = mc.load_die_power_n16()
    assert die_power.shape == (16, 16)
    assert float(die_power.sum()) == pytest.approx(mc.POWER_W, rel=1e-12)

    centres_bot = _lid_face_centres(mc.Z_LID_0)
    q = mc.compute_lid_bottom_flux(centres_bot, die_power)
    face_area = mc.DX_M * mc.DY_M
    total_w = float(np.sum(q * face_area))
    assert abs(total_w - mc.POWER_W) / mc.POWER_W < 1e-9

    in_die = (
        (centres_bot[:, 0] >= mc.X_DIE_0)
        & (centres_bot[:, 0] <= mc.X_DIE_1)
        & (centres_bot[:, 1] >= mc.Y_DIE_0)
        & (centres_bot[:, 1] <= mc.Y_DIE_1)
    )
    assert int(in_die.sum()) == 100
    assert np.all(q[~in_die] == 0.0)
    assert np.all(q[in_die] >= 0.0) and float(q[in_die].max()) > 0.0

    case = mc.write_case(tmp_path / "case")
    _write_vector_field(
        case / "0" / "lid" / "C",
        "0/lid",
        "C",
        {"lidBottom": centres_bot, "lid_to_sink": _lid_face_centres(mc.Z_LID_1)},
    )
    info = mc.set_flux(case)
    assert info["n_faces"] == 900
    assert info["n_die_faces"] == 100
    assert 0 < info["n_nonzero_faces"] <= 100
    assert info["rel_err"] < 1e-9

    q_parsed = mc.parse_patch_field(case / "0" / "lid" / "T", "lidBottom", field_key="q")
    assert q_parsed.shape == (900,)
    assert abs(float(np.sum(q_parsed * face_area)) - mc.POWER_W) / mc.POWER_W < 1e-9


def test_run_coarse_rewrites_exposed_patch_and_checks_3_geometric_directions():
    script = (COARSE_DIR / "run_coarse.sh").read_text(encoding="utf-8")

    i_sub = script.find("subsetMesh keepCells -patch exposed -overwrite")
    i_rewrite = script.find("foamDictionary constant/polyMesh/boundary -entry entry0/exposed/type -set wall")
    i_groups = script.find('foamDictionary constant/polyMesh/boundary -entry entry0/exposed/inGroups -set "1(wall)"')
    i_split = script.find("splitMeshRegions -cellZones -overwrite")

    assert i_sub != -1
    assert i_rewrite != -1
    assert i_groups != -1
    assert i_split != -1
    assert i_sub < i_rewrite < i_groups < i_split

    # Must verify 3 geometric directions for every region (air, lid, sink).
    assert "Mesh has 3 geometric" in script
    assert "for region in air lid sink" in script


def test_overlap_binning_splits_face_straddling_two_bins():
    # Domain [0, 2] x [0, 2] split into 2x2 bins (each bin 1x1).
    # Place 4 faces of size dx=0.4, dy=1.0 along row 0 (y in [0, 1]) and 2 faces along row 1 (y in [1, 2]).
    # Face 1 at cx=0.9 spans x in [0.7, 1.1]: 0.3 (75%) in bin (0, 0) and 0.1 (25%) in bin (0, 1).
    # Notice its centre (0.9) lies strictly inside bin (0, 0), so centre-based binning would put 100% in bin (0, 0).
    centres = np.array([
        [0.2, 0.5, 0.0],  # x in [0.0, 0.4] -> 100% bin (0, 0)
        [0.9, 0.5, 0.0],  # x in [0.7, 1.1] -> 75% bin (0, 0), 25% bin (0, 1)
        [1.6, 0.5, 0.0],  # x in [1.4, 1.8] -> 100% bin (0, 1)
        [0.5, 1.5, 0.0],  # x in [0.3, 0.7] -> 100% bin (1, 0)
        [1.5, 1.5, 0.0],  # x in [1.3, 1.7] -> 100% bin (1, 1)
    ])
    q = np.array([100.0, 500.0, 200.0, 300.0, 400.0])
    t = 300.0 + np.array([1.0, 2.0, 1.0, 1.0, 1.0])

    h, counts = post.bin_h_eff(
        centres,
        q,
        t,
        x_bounds=(0.0, 2.0),
        y_bounds=(0.0, 2.0),
        t_amb_k=300.0,
        n_bins=2,
        dx=0.4,
        dy=1.0,
    )
    # Exact analytical overlap areas:
    # bin (0, 0): face 0 area 0.4 (q=100, dT=1) + face 1 area 0.3 (q=500, dT=2)
    exp_00 = (100.0 * 0.4 + 500.0 * 0.3) / (1.0 * 0.4 + 2.0 * 0.3)
    # bin (0, 1): face 1 area 0.1 (q=500, dT=2) + face 2 area 0.4 (q=200, dT=1)
    exp_01 = (500.0 * 0.1 + 200.0 * 0.4) / (2.0 * 0.1 + 1.0 * 0.4)

    assert h[0, 0] == pytest.approx(exp_00, rel=1e-12)
    assert h[0, 1] == pytest.approx(exp_01, rel=1e-12)
    assert h[1, 0] == pytest.approx(300.0, rel=1e-12)
    assert h[1, 1] == pytest.approx(400.0, rel=1e-12)
    # Straddling face must count in both bins (0, 0) and (0, 1).
    assert counts[0, 0] == 2 and counts[0, 1] == 2
    # Centre-based binning would have yielded 200.0 in bin (0, 1), NOT exp_01 (~216.667).
    assert abs(h[0, 1] - 200.0) > 10.0


def test_solver_log_convergence_parsing(tmp_path):
    ok_log = tmp_path / "ok.log"
    ok_log.write_text(_synthetic_solver_log(4000), encoding="utf-8")
    res_ok = post.parse_solver_residuals(ok_log)
    assert res_ok["ok"] is True
    assert res_ok["time"] == pytest.approx(4000.0)
    assert res_ok["missing"] == []
    assert res_ok["exceeded"] == []
    # First solve of the final outer iteration is recorded (not p_rgh corrector or energyCoupling h sub-sweeps).
    assert res_ok["residuals"]["air"]["p_rgh"] == pytest.approx(6.0e-7)
    assert res_ok["residuals"]["air"]["h"] == pytest.approx(5.0e-8)
    assert res_ok["residuals"]["air"]["k"] == pytest.approx(2.5e-7)
    assert res_ok["residuals"]["air"]["omega"] == pytest.approx(3.5e-7)
    assert res_ok["residuals"]["lid"]["h"] == pytest.approx(2.0e-9)
    assert res_ok["residuals"]["sink"]["h"] == pytest.approx(3.0e-9)

    # Exceeding h thresholds on the first outer solve fails despite smaller energyCoupling sub-sweeps.
    bad_log = tmp_path / "bad.log"
    bad_log.write_text(_synthetic_solver_log(4000, air_h=5.0e-7, lid_h=2.0e-8), encoding="utf-8")
    res_bad = post.parse_solver_residuals(bad_log)
    assert res_bad["ok"] is False
    assert res_bad["residuals"]["air"]["h"] == pytest.approx(5.0e-7)
    assert res_bad["residuals"]["lid"]["h"] == pytest.approx(2.0e-8)
    assert any("air/h" in item for item in res_bad["exceeded"])
    assert any("lid/h" in item for item in res_bad["exceeded"])

    # Exceeding k or omega threshold (> 1e-6) must fail convergence.
    bad_k_log = tmp_path / "bad_k.log"
    bad_k_log.write_text(_synthetic_solver_log(4000, air_k=5.0e-6), encoding="utf-8")
    res_bad_k = post.parse_solver_residuals(bad_k_log)
    assert res_bad_k["ok"] is False
    assert any("air/k" in item for item in res_bad_k["exceeded"])

    bad_omega_log = tmp_path / "bad_omega.log"
    bad_omega_log.write_text(_synthetic_solver_log(4000, air_omega=5.0e-6), encoding="utf-8")
    res_bad_omega = post.parse_solver_residuals(bad_omega_log)
    assert res_bad_omega["ok"] is False
    assert any("air/omega" in item for item in res_bad_omega["exceeded"])

    # Missing k/omega fails convergence.
    miss_turb_log = tmp_path / "miss_turb.log"
    miss_turb_log.write_text(_synthetic_solver_log(4000, include_k_omega=False), encoding="utf-8")
    res_miss_turb = post.parse_solver_residuals(miss_turb_log)
    assert res_miss_turb["ok"] is False
    assert "air/k" in res_miss_turb["missing"]
    assert "air/omega" in res_miss_turb["missing"]

    # Missing a required region fails convergence.
    miss_log = tmp_path / "miss.log"
    miss_log.write_text(_synthetic_solver_log(4000, include_sink=False), encoding="utf-8")
    res_miss = post.parse_solver_residuals(miss_log)
    assert res_miss["ok"] is False
    assert "sink/h" in res_miss["missing"]


def test_energy_check_and_gated_outputs(tmp_path):
    # Direct unit test: 10 W prescribed / 9.96 W air / 8 W lid-top field MUST fail.
    eb_fail = post.check_energy_balance(
        q_prescribed_w=10.0,
        q_lid_bottom_whf_w=10.0,
        q_lid_top_field_w=8.0,
        q_to_air_w=9.96,
    )
    assert eb_fail["ok"] is False
    assert any("lid_to_sink_field" in r for r in eb_fail["reasons"])

    # End-to-end passing case writes both post.json (ok=True) and h_eff_n16.npy.
    case_ok, expected_h = _build_synthetic_case(tmp_path / "case_ok", q_lid_top_w=10.0, q_lid_bot_whf_w=10.0, q_air_w=9.96)
    out_ok = tmp_path / "out_ok"
    h_out, doc_ok = post.evaluate_case(case_ok, out_dir=out_ok)
    assert doc_ok["ok"] is True
    assert doc_ok["reasons"] == []
    assert doc_ok["residuals_ok"] is True
    assert doc_ok["checkpoint_ok"] is True
    assert doc_ok["same_time_ok"] is True
    assert doc_ok["balance_ok"] is True
    assert doc_ok["balance_rel_err"] == pytest.approx(0.004, rel=1e-6)
    assert h_out is not None
    assert np.allclose(h_out, expected_h, rtol=1e-9, atol=1e-9)
    assert (out_ok / "h_eff_n16.npy").is_file()
    assert h_out[:, 0].mean() > h_out[:, -1].mean()

    # End-to-end 10 / 9.96 / 8 W case writes post.json with ok=False + reasons, and NO h_eff_n16.npy.
    case_8w, _ = _build_synthetic_case(tmp_path / "case_8w", q_lid_top_w=8.0, q_lid_bot_whf_w=10.0, q_air_w=9.96)
    out_8w = tmp_path / "out_8w"
    h_8w, doc_8w = post.evaluate_case(case_8w, out_dir=out_8w)
    assert h_8w is None
    assert doc_8w["ok"] is False
    assert doc_8w["balance_ok"] is False
    assert doc_8w["reasons"]
    assert not (out_8w / "h_eff_n16.npy").exists()
    saved_8w = json.loads((out_8w / "post.json").read_text(encoding="utf-8"))
    assert saved_8w["ok"] is False

    # Same-time check: air .dat ending at 3500 while latest field is 4000 must fail and write no map.
    case_time, _ = _build_synthetic_case(tmp_path / "case_time", air_dat_time=3500)
    out_time = tmp_path / "out_time"
    h_time, doc_time = post.evaluate_case(case_time, out_dir=out_time)
    assert h_time is None
    assert doc_time["ok"] is False
    assert doc_time["same_time_ok"] is False
    assert not (out_time / "h_eff_n16.npy").exists()

    # Checkpoint map drift > 0.5% max abs between 3000 and 4000 must fail and write no map.
    case_drift, _ = _build_synthetic_case(tmp_path / "case_drift", prev_scale_tilt=1.04)
    out_drift = tmp_path / "out_drift"
    h_drift, doc_drift = post.evaluate_case(case_drift, out_dir=out_drift)
    assert h_drift is None
    assert doc_drift["ok"] is False
    assert doc_drift["checkpoint_ok"] is False
    assert doc_drift["checkpoint_map_max_abs_diff"] > post.CHECKPOINT_MAP_TOL
    assert not (out_drift / "h_eff_n16.npy").exists()

    # Scaled earlier map (0.9x h_eff): identical normalised shape (0 diff) but 10% mean drift must fail.
    case_scaled, _ = _build_synthetic_case(tmp_path / "case_scaled", prev_scale_mean=0.9)
    out_scaled = tmp_path / "out_scaled"
    h_scaled, doc_scaled = post.evaluate_case(case_scaled, out_dir=out_scaled)
    assert h_scaled is None
    assert doc_scaled["ok"] is False
    assert doc_scaled["checkpoint_ok"] is False
    assert doc_scaled["checkpoint_map_max_abs_diff"] == pytest.approx(0.0, abs=1e-9)
    assert doc_scaled["checkpoint_h_mean_rel_diff"] == pytest.approx(0.1, rel=1e-9)
    assert any("mean h_eff" in r for r in doc_scaled["reasons"])
    assert not (out_scaled / "h_eff_n16.npy").exists()


def test_make_case_cellzone_boxes_have_fin_edges_on_0p5mm_grid(tmp_path):
    case = mc.write_case(tmp_path / "case")
    topo = (case / "system" / "topoSetDict").read_text(encoding="utf-8")

    # Verify controlDict writes two retained checkpoints (1000 & 1500 for endTime 1500).
    cdict = (case / "system" / "controlDict").read_text(encoding="utf-8")
    assert f"endTime         {mc.MAX_ITER};" in cdict
    assert f"writeInterval   {mc.WRITE_INTERVAL};" in cdict
    assert f"purgeWrite      {mc.PURGE_WRITE};" in cdict

    boxes = [
        (tuple(float(v) for v in m.groups()[:3]), tuple(float(v) for v in m.groups()[3:]))
        for m in re.finditer(
            r"box\s*\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)",
            topo,
        )
    ]
    assert len(boxes) == 15
    lid_box, base_box, fin_boxes, air_box = boxes[0], boxes[1], boxes[2:14], boxes[14]

    assert lid_box == ((mc.X_LID_0, mc.Y_LID_0, mc.Z_LID_0), (mc.X_LID_1, mc.Y_LID_1, mc.Z_LID_1))
    assert base_box == ((mc.X_SINK_0, mc.Y_SINK_0, mc.Z_LID_1), (mc.X_SINK_1, mc.Y_SINK_1, mc.Z_BASE_1))
    assert air_box == ((mc.X_DUCT_0, mc.Y_DUCT_0, mc.Z_BASE_1), (mc.X_DUCT_1, mc.Y_DUCT_1, mc.Z_TOP))

    assert len(fin_boxes) == mc.N_FINS == 12
    for i, ((x0, y0, z0), (x1, y1, z1)) in enumerate(fin_boxes):
        assert (x0, x1) == pytest.approx((mc.X_SINK_0, mc.X_SINK_1))
        assert (z0, z1) == pytest.approx((mc.Z_BASE_1, mc.Z_FIN_1))
        assert y1 - y0 == pytest.approx(mc.FIN_THICK_M)
        assert y0 > mc.Y_SINK_0 and y1 < mc.Y_SINK_1
        assert round(y0 / mc.DY_M) * mc.DY_M == pytest.approx(y0, abs=1e-12)
        assert round(y1 / mc.DY_M) * mc.DY_M == pytest.approx(y1, abs=1e-12)
        if i > 0:
            prev_y1 = fin_boxes[i - 1][1][1]
            assert y0 - prev_y1 == pytest.approx(mc.FIN_GAP_M)

    counts = mc.expected_cell_counts()
    assert 200_000 <= counts["total"] <= 300_000
    assert counts["lid"] == 1800 and counts["sink"] == 50400 and counts["air"] == 151200

    bmd = (case / "system" / "blockMeshDict").read_text(encoding="utf-8")
    verts_txt = re.search(r"vertices\s*\((.*?)\);", bmd, flags=re.S).group(1)
    verts = np.asarray(
        [[float(a), float(b), float(c)] for a, b, c in re.findall(r"\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)", verts_txt)],
        dtype=np.float64,
    )
    assert verts.shape == (20, 3)

    expected_normals = {
        "inlet": (-1, 0, 0),
        "outlet": (1, 0, 0),
        "ductTop": (0, 0, 1),
        "lidBottom": (0, 0, -1),
    }
    bf_txt = re.search(r"boundary\s*\((.*)\);\s*$", bmd, flags=re.S).group(1)
    for pname, n_exp in expected_normals.items():
        pblk = mc._extract_braced_block(bf_txt, pname)
        faces = re.findall(r"\(\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\)", pblk)
        assert faces, pname
        for f in faces:
            p0, p1, p2, _ = verts[[int(k) for k in f]]
            n = np.cross(p1 - p0, p2 - p1)
            n = n / np.linalg.norm(n)
            assert np.allclose(n, n_exp), f"{pname}: got normal {n}, expected {n_exp}"


def test_compare_screen_refuses_missing_or_not_ok_post_json_and_applies_5pct_verdict_rule(tmp_path):
    h_map = np.linspace(1000.0, 2600.0, 256).reshape(16, 16)
    h_path = tmp_path / "h_eff_n16.npy"
    np.save(h_path, h_map)

    # Missing post.json is refused by load_h_eff_factor, run_main, and compare_main.
    with pytest.raises(ValueError, match="missing"):
        cs.load_h_eff_factor(h_path, (48, 48))
    with pytest.raises(ValueError, match="missing"):
        cs.run_main(tmp_path, h_path)
    with pytest.raises(ValueError, match="missing"):
        cs.compare_main(tmp_path)

    # post.json with ok: false is refused.
    (tmp_path / "post.json").write_text(
        json.dumps({"ok": False, "reasons": ["energy balance failed"]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ok=False"):
        cs.load_h_eff_factor(h_path, (48, 48))
    with pytest.raises(ValueError, match="ok=False"):
        cs.run_main(tmp_path, h_path)
    with pytest.raises(ValueError, match="ok=False"):
        cs.compare_main(tmp_path)

    # Once post.json says ok: true, loading and tiling succeed.
    (tmp_path / "post.json").write_text(json.dumps({"ok": True, "reasons": []}), encoding="utf-8")
    factor_grid, h_mean, rc = cs.load_h_eff_factor(h_path, (48, 48))
    assert factor_grid.shape == (48, 48)
    assert float(factor_grid.mean()) == pytest.approx(1.0)
    assert h_mean == pytest.approx(float(h_map.mean()))
    assert cs.ss.htc(rc, 15000.0) == pytest.approx(h_mean)
    assert factor_grid[0, 0] == pytest.approx(h_map[0, 0] / h_mean)
    assert factor_grid[-1, -1] == pytest.approx(h_map[-1, -1] / h_mean)

    # Decision 20 verdict: <= 5% predicted VOID (stop), > 5% not VOID (register G6); [4%, 6%] is near_threshold only.
    def make_res(delta_k: float) -> dict[str, np.ndarray]:
        out: dict[str, np.ndarray] = {
            "h_mean_W_m2K": np.asarray(h_mean),
            "R_c_K_W": np.asarray(rc),
        }
        for case in ("plain", "openfoam"):
            for s in cs.pc.SOLVERS:
                for d in cs.g4.DIES:
                    t = np.full((48, 48), 300.0)
                    t[16:32, 16:32] = 400.0 + (delta_k if case == "openfoam" and s == "pact" and d == "upper" else 0.0)
                    out[f"{case}/{s}/{d}"] = t
        return out

    doc_void = cs.summarise(make_res(3.5), 300.0)
    assert doc_void["verdict"] == "predicted VOID"
    assert doc_void["predicted_void"] is True
    assert doc_void["near_threshold"] is False
    assert doc_void["near_threshold_band"] == [0.04, 0.06]

    for pct_k in (4.0, 4.9, 5.0):
        doc_stop = cs.summarise(make_res(pct_k), 300.0)
        assert doc_stop["verdict"] == "predicted VOID"
        assert doc_stop["predicted_void"] is True
        assert doc_stop["near_threshold"] is True

    for pct_k in (5.1, 6.0):
        doc_reg = cs.summarise(make_res(pct_k), 300.0)
        assert doc_reg["verdict"] == "not VOID"
        assert doc_reg["predicted_void"] is False
        assert doc_reg["near_threshold"] is True

    doc_not = cs.summarise(make_res(6.5), 300.0)
    assert doc_not["verdict"] == "not VOID"
    assert doc_not["predicted_void"] is False
    assert doc_not["near_threshold"] is False
    assert doc_not["max_abs_rel"] == pytest.approx(0.065)

    # Non-positive h_eff is still refused even when post.json says ok: true.
    bad = h_map.copy()
    bad[0, 0] = 0.0
    bad_path = tmp_path / "bad.npy"
    np.save(bad_path, bad)
    with pytest.raises(ValueError, match="positive finite"):
        cs.load_h_eff_factor(bad_path, (48, 48))


def test_v3_convergence_setup_solids_turbulence_and_energy_coupling(tmp_path):
    case = mc.write_case(tmp_path / "case")

    # Root SIMPLE enables energyCoupling sub-loops for solid-fluid Robin equilibration.
    root_fvs = (case / "system" / "fvSolution").read_text(encoding="utf-8")
    assert "energyCoupling" in root_fvs
    assert f"iterations      {mc.ENERGY_COUPLING_ITERS};" in root_fvs

    # Solids solve unrelaxed linear conduction (h = 1.0), GAMG on the 50k-cell sink, and start at T_SOLID_INIT_K.
    for region, expected_solver in (("lid", "PCG"), ("sink", "GAMG")):
        fvs = (case / "system" / region / "fvSolution").read_text(encoding="utf-8")
        assert f"solver          {expected_solver};" in fvs
        assert "h               1.0;" in fvs
        t_txt = (case / "0" / region / "T").read_text(encoding="utf-8")
        assert f"internalField   uniform {mc._fmt(mc.T_SOLID_INIT_K)};" in t_txt

    # Air stays at T_INLET_K = 300 K, uses cellLimited gradients, upwind momentum, and kOmegaSST RAS fields.
    air_t = (case / "0" / "air" / "T").read_text(encoding="utf-8")
    assert f"internalField   uniform {mc._fmt(mc.T_INLET_K)};" in air_t
    air_sch = (case / "system" / "air" / "fvSchemes").read_text(encoding="utf-8")
    assert "default         cellLimited Gauss linear 1;" in air_sch
    assert "div(phi,U)      bounded Gauss upwind;" in air_sch
    assert "div(phi,h)      bounded Gauss linearUpwind grad(h);" in air_sch
    assert "wallDist" in air_sch
    turb = (case / "constant" / "air" / "turbulenceProperties").read_text(encoding="utf-8")
    assert "simulationType  RAS;" in turb
    assert "RASModel        kOmegaSST;" in turb
    for field_name, wf in (
        ("k", "kqRWallFunction"),
        ("omega", "omegaWallFunction"),
        ("nut", "nutkWallFunction"),
        ("alphat", "compressible::alphatJayatillekeWallFunction"),
    ):
        ftxt = (case / "0" / "air" / field_name).read_text(encoding="utf-8")
        assert wf in ftxt

    # set_flux preserves solid initial temperature T_SOLID_INIT_K in 0/lid/T.
    _write_vector_field(
        case / "0" / "lid" / "C",
        "0/lid",
        "C",
        {"lidBottom": _lid_face_centres(mc.Z_LID_0), "lid_to_sink": _lid_face_centres(mc.Z_LID_1)},
    )
    mc.set_flux(case)
    assert f"internalField   uniform {mc._fmt(mc.T_SOLID_INIT_K)};" in (case / "0" / "lid" / "T").read_text(encoding="utf-8")

    # Residual parser must record outer-loop (first) initial residual, ignoring smaller energyCoupling sub-steps.
    log_with_ec = (
        _synthetic_solver_log(1500, air_h=2.0e-7, lid_h=2.0e-8, sink_h=2.0e-8).replace("End\n", "")
        + "energyCoupling: 1/3\n"
        + "Solving for fluid region air\n"
        + "DILUPBiCGStab:  Solving for h, Initial residual = 1.0e-09, Final residual = 1.0e-11, No Iterations 1\n"
        + "Solving for solid region lid\n"
        + "DICPCG:  Solving for h, Initial residual = 1.0e-10, Final residual = 1.0e-14, No Iterations 1\n"
        + "Solving for solid region sink\n"
        + "GAMG:  Solving for h, Initial residual = 1.0e-10, Final residual = 1.0e-14, No Iterations 1\n"
        + "End\n"
    )
    ec_log = tmp_path / "ec.log"
    ec_log.write_text(log_with_ec, encoding="utf-8")
    parsed = post.parse_solver_residuals(ec_log)
    assert parsed["ok"] is False
    assert parsed["residuals"]["air"]["h"] == pytest.approx(2.0e-7)
    assert parsed["residuals"]["lid"]["h"] == pytest.approx(2.0e-8)
    assert parsed["residuals"]["sink"]["h"] == pytest.approx(2.0e-8)
