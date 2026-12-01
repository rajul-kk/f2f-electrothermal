"""Unit tests for G3 gated evaluator (`evaluate.py`: V1-V5 PASS/FAIL/INCONCLUSIVE and reported contrasts)."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

_G3_DIR = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"g3_test_{name}", _G3_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


adapter = _load("dry_adapter")
smoke = _load("smoke")
power = _load("power")
ev = _load("evaluate")

TEST_PROGS = smoke.TEST_PROGRAMS
SYNTH_SPANS = {
    "matmult-int": (1000, 21000),
    "md5sum": (1000, 21000),
    "nsichneu": (1000, 21000),
    "qrduino": (1000, 21000),
}
SYNTH_LIBS = {"bottom.lib": "a" * 64, "upper.lib": "b" * 64}
SYNTH_G81B = {
    "ibex_tb_g81b.v": "1" * 64,
    "main.cpp": "2" * 64,
    "models.v": "3" * 64,
    **{f"{p}.hex": f"{i:064x}" for i, p in enumerate(TEST_PROGS, 4)},
}


def _make_maps(base_bottom, base_upper, peak_boost=1.0):
    arrays = {}
    totals = {}
    for tier, base in (("bottom", base_bottom), ("upper", base_upper)):
        internal = np.full((32, 32), base * 0.6 / 1024, dtype=np.float64)
        switching = np.full((32, 32), base * 0.4 / 1024, dtype=np.float64)
        internal[0, 0] *= peak_boost
        leakage = np.full((32, 32), 1e-6 / 1024, dtype=np.float64)
        total = internal + switching + leakage
        arrays[f"{tier}_internal_W"] = internal
        arrays[f"{tier}_switching_W"] = switching
        arrays[f"{tier}_leakage_W"] = leakage
        arrays[f"{tier}_total_W"] = total
        totals[tier] = {
            "internal": float(internal.sum()),
            "switching": float(switching.sum()),
            "leakage": float(leakage.sum()),
            "total": float(total.sum()),
        }
    return arrays, totals


def _build_full_fixture(tmp_path):
    sim_dir = tmp_path / "sim_rec"
    pwr_dir = tmp_path / "pwr_rec"
    plan_dir = sim_dir / "plan"
    plan_dir.mkdir(parents=True)

    programs_doc = {}
    for prog in TEST_PROGS:
        win = adapter.schedule_crc32_windows(*SYNTH_SPANS[prog], count=4, window_len=1000, min_gap=1)
        wtxt = "\n".join(map(str, win)) + "\n"
        wfile = f"windows_{prog}.txt"
        adapter.write_text_atomic(wtxt, plan_dir / wfile)
        programs_doc[prog] = {
            "split": "test",
            "expected_result": "00000000",
            "windows": win,
            "windows_file": wfile,
            "windows_sha256": adapter.sha256_bytes(wtxt.encode("utf-8")),
        }

    plan_doc = {
        "clock_period_ps": 1200.0,
        "window_len_cycles": 1000,
        "min_gap_cycles": 1,
        "programs": programs_doc,
    }
    adapter.write_json_atomic(plan_doc, plan_dir / "dry_plan.json")
    plan_sha = smoke.digest_file(plan_dir / "dry_plan.json")
    plan_tree = smoke.tree_hashes(plan_dir)

    sim_manifest = {
        "image": smoke.IMAGE,
        "archive_sha256": smoke.ARCHIVE_SHA,
        "g81b_inputs_sha256": SYNTH_G81B,
        "dry_plan_sha256": plan_sha,
        "plan_tree_sha256": plan_tree,
        "programs": list(TEST_PROGS),
        "window_len_cycles": 1000,
        "clock_period_ps": 1200.0,
        "planned_markers": {p: list(SYNTH_SPANS[p]) for p in TEST_PROGS},
    }
    adapter.write_json_atomic(sim_manifest, sim_dir / "manifest.json")
    adapter.write_json_atomic(
        {
            "stage": "build",
            "ok": True,
            "image": smoke.IMAGE,
            "dry_plan_sha256": plan_sha,
            "plan_tree_sha256": plan_tree,
        },
        sim_dir / "sim/build_receipt.json",
    )

    vcd_units = {}
    for p_idx, prog in enumerate(TEST_PROGS):
        p_res = sim_dir / "results" / prog
        p_res.mkdir(parents=True)
        s0, s1 = SYNTH_SPANS[prog]
        log = (
            f"MARK start cycle={s0}\n"
            f"MARK stop cycle={s1}\n"
            f"RESULT result=00000000 done=1 done_cycle={s1 + 10} start={s0} stop={s1} cycles={s1 + 16}\n"
            "WINDOWS written=4 requested=4 truncated=0\n"
        )
        adapter.write_text_atomic(log, p_res / "run.log")
        for idx, start_cyc in enumerate(programs_doc[prog]["windows"]):
            exp_s, exp_e = adapter.expected_vcd_window_ticks(start_cyc, 1000, 1200.0, 1.0)
            vcd_path = p_res / f"w{idx:03d}.vcd"
            adapter.write_text_atomic(f"$timescale 1ps $end\n#{exp_s}\n0!\n#{exp_e}\n1!\n", vcd_path)
            vcd_units[f"{prog}/w{idx:03d}"] = {
                "program": prog,
                "window_index": idx,
                "vcd_sha256": power.digest_file(vcd_path),
            }
        art = smoke.tree_hashes(p_res)
        adapter.write_json_atomic(
            {
                "stage": "smoke",
                "program": prog,
                "ok": True,
                "image": smoke.IMAGE,
                "dry_plan_sha256": plan_sha,
                "artifacts_sha256": art,
            },
            p_res / "receipt.json",
        )

        # Write matching TT power receipts and maps for each window.
        for idx in range(4):
            u_dir = pwr_dir / "results" / prog / f"w{idx:03d}"
            arrs, tots = _make_maps(0.004 + 0.0002 * p_idx + 0.00005 * idx, 0.002 + 0.0001 * p_idx)
            power.write_npz_atomic(u_dir / "maps_32x32.npz", **arrs)
            cons = {
                t: {c: {"leaf_W": tots[t][c], "tile_W": tots[t][c], "rel_err": 0.0} for c in power.CATEGORIES}
                for t in ("bottom", "upper")
            }
            adapter.write_json_atomic(
                {
                    "stage": "power",
                    "unit_id": f"{prog}/w{idx:03d}",
                    "arm": "vcd",
                    "ok": True,
                    "image": power.ORFS_IMAGE,
                    "liberty_sha256": SYNTH_LIBS,
                    "vcd_sha256": vcd_units[f"{prog}/w{idx:03d}"]["vcd_sha256"],
                    "meta": {
                        "annotation": {
                            "annotated_pins": 1000,
                            "vcd_pins": 1000,
                            "unannotated_pins": 0,
                            "total_pins": 1000,
                            "coverage_fraction": 1.0,
                            "meets_99pct_proposal": True,
                            "unmatched_scopes": [],
                        }
                    },
                    "tier_totals_W": tots,
                    "leaf_total_W": tots["bottom"]["total"] + tots["upper"]["total"],
                    "conservation": cons,
                    "maps_sha256": power.digest_file(u_dir / "maps_32x32.npz"),
                },
                u_dir / "receipt.json",
            )

    # Default vectorless unit.
    def_dir = pwr_dir / "results/default"
    d_arrs, d_tots = _make_maps(0.005, 0.011, peak_boost=20.0)
    power.write_npz_atomic(def_dir / "maps_32x32.npz", **d_arrs)
    d_cons = {
        t: {c: {"leaf_W": d_tots[t][c], "tile_W": d_tots[t][c], "rel_err": 0.0} for c in power.CATEGORIES}
        for t in ("bottom", "upper")
    }
    adapter.write_json_atomic(
        {
            "stage": "power",
            "unit_id": "default",
            "arm": "default",
            "ok": True,
            "image": power.ORFS_IMAGE,
            "liberty_sha256": SYNTH_LIBS,
            "vcd_sha256": None,
            "tier_totals_W": d_tots,
            "leaf_total_W": d_tots["bottom"]["total"] + d_tots["upper"]["total"],
            "conservation": d_cons,
            "maps_sha256": power.digest_file(def_dir / "maps_32x32.npz"),
        },
        def_dir / "receipt.json",
    )
    adapter.write_json_atomic(
        {
            "orfs_image": power.ORFS_IMAGE,
            "corner": "tt",
            "archive_sha256": smoke.ARCHIVE_SHA,
            "dry_plan_sha256": plan_sha,
            "liberty_sha256": SYNTH_LIBS,
            "vcd_units": vcd_units,
        },
        pwr_dir / "power_manifest.json",
    )
    return sim_dir, pwr_dir


def _run_eval(sim_dir, pwr_dir, out_json=None):
    return ev.evaluate(
        sim_dir,
        pwr_dir,
        out_json,
        programs=TEST_PROGS,
        corner="tt",
        expected_g81b_pins=SYNTH_G81B,
        expected_liberty_pins=SYNTH_LIBS,
        expected_markers=SYNTH_SPANS,
    )


def test_evaluate_pass_and_reported_spread(tmp_path):
    sim_dir, pwr_dir = _build_full_fixture(tmp_path)
    out_json = tmp_path / "result.json"
    res = _run_eval(sim_dir, pwr_dir, out_json)

    assert out_json.is_file()
    assert res["verdict"] == "PASS"
    assert all(res["bars"][k]["status"] == "PASS" for k in ("V1", "V2", "V3", "V4", "V5"))
    assert len(res["windows"]) == 16
    rep = res["reported"]["default_vs_vcd"]
    assert len(rep["per_window"]) == 16
    assert rep["per_window"]["matmult-int/w000"]["bottom"]["shape_distance"] > 0.0
    assert rep["spread"]["bottom"]["total_W"]["between_program"]["n"] == 4
    assert rep["spread"]["bottom"]["total_W"]["within_program"]["max_range"] > 0.0


def test_evaluate_v1_v2_v3_v4_measured_misses_yield_fail(tmp_path):
    # V1 miss: wrong checksum on md5sum.
    sim_dir, pwr_dir = _build_full_fixture(tmp_path / "case_v1")
    log_p = sim_dir / "results/md5sum/run.log"
    rec_p = sim_dir / "results/md5sum/receipt.json"
    log_p.write_text(log_p.read_text(encoding="utf-8").replace("result=00000000", "result=deadbeef"), encoding="utf-8", newline="\n")
    rec = json.loads(rec_p.read_bytes())
    rec["artifacts_sha256"]["run.log"] = smoke.digest_file(log_p)
    adapter.write_json_atomic(rec, rec_p)
    res = _run_eval(sim_dir, pwr_dir)
    assert res["bars"]["V1"]["status"] == "FAIL" and res["verdict"] == "FAIL"

    # V2 miss: truncated VCD end tick on qrduino/w002 (with matching receipt + manifest hashes).
    sim_dir, pwr_dir = _build_full_fixture(tmp_path / "case_v2")
    vcd_p = sim_dir / "results/qrduino/w002.vcd"
    lines = vcd_p.read_text(encoding="utf-8").splitlines()
    lines[-2] = f"#{int(lines[-2][1:]) - 600}"
    adapter.write_text_atomic("\n".join(lines) + "\n", vcd_p)
    new_sha = power.digest_file(vcd_p)
    srec_p = sim_dir / "results/qrduino/receipt.json"
    srec = json.loads(srec_p.read_bytes())
    srec["artifacts_sha256"]["w002.vcd"] = new_sha
    adapter.write_json_atomic(srec, srec_p)
    pm_p = pwr_dir / "power_manifest.json"
    pm = json.loads(pm_p.read_bytes())
    pm["vcd_units"]["qrduino/w002"]["vcd_sha256"] = new_sha
    adapter.write_json_atomic(pm, pm_p)
    prec_p = pwr_dir / "results/qrduino/w002/receipt.json"
    prec = json.loads(prec_p.read_bytes())
    prec["vcd_sha256"] = new_sha
    adapter.write_json_atomic(prec, prec_p)
    res = _run_eval(sim_dir, pwr_dir)
    assert res["bars"]["V2"]["status"] == "FAIL" and res["verdict"] == "FAIL"

    # V3 miss: annotation drops to 98% on nsichneu/w001.
    sim_dir, pwr_dir = _build_full_fixture(tmp_path / "case_v3")
    prec_p = pwr_dir / "results/nsichneu/w001/receipt.json"
    prec = json.loads(prec_p.read_bytes())
    prec["meta"]["annotation"]["vcd_pins"] = 980
    prec["meta"]["annotation"]["unannotated_pins"] = 20
    prec["meta"]["annotation"]["coverage_fraction"] = 0.98
    adapter.write_json_atomic(prec, prec_p)
    res = _run_eval(sim_dir, pwr_dir)
    assert res["bars"]["V3"]["status"] == "FAIL" and res["verdict"] == "FAIL"

    # V4 miss: conservation leaf_W disagrees by 1% on matmult-int/w000.
    sim_dir, pwr_dir = _build_full_fixture(tmp_path / "case_v4")
    prec_p = pwr_dir / "results/matmult-int/w000/receipt.json"
    prec = json.loads(prec_p.read_bytes())
    prec["conservation"]["bottom"]["total"]["leaf_W"] *= 1.01
    adapter.write_json_atomic(prec, prec_p)
    res = _run_eval(sim_dir, pwr_dir)
    assert res["bars"]["V4"]["status"] == "FAIL" and res["verdict"] == "FAIL"
    assert res["bars"]["V4"]["observed_max_rel_err"] > 0.005


def test_evaluate_missing_or_unpinned_inputs_yield_inconclusive(tmp_path):
    # V5 pin mismatch: wrong Liberty hash -> INCONCLUSIVE.
    sim_dir, pwr_dir = _build_full_fixture(tmp_path / "case_v5")
    pm_p = pwr_dir / "power_manifest.json"
    pm = json.loads(pm_p.read_bytes())
    pm["liberty_sha256"]["bottom.lib"] = "0" * 64
    adapter.write_json_atomic(pm, pm_p)
    res = _run_eval(sim_dir, pwr_dir)
    assert res["bars"]["V5"]["status"] == "INCONCLUSIVE" and res["verdict"] == "INCONCLUSIVE"

    # Missing power receipt on one window -> INCONCLUSIVE.
    sim_dir, pwr_dir = _build_full_fixture(tmp_path / "case_missing")
    (pwr_dir / "results/qrduino/w003/receipt.json").unlink()
    res = _run_eval(sim_dir, pwr_dir)
    assert res["verdict"] == "INCONCLUSIVE"


@pytest.mark.parametrize("record_pair", [(_G3_DIR / "record/2026-11-22_dry_v1", _G3_DIR / "record/2026-11-23_power_v3")])
def test_evaluate_real_dry_v1_and_power_v3_pass_on_host(record_pair):
    sim_dir, pwr_dir = record_pair
    if not (sim_dir / "manifest.json").is_file() or not (pwr_dir / "power_manifest.json").is_file():
        pytest.skip("dry_v1 / power_v3 records not present")
    res = ev.evaluate(sim_dir, pwr_dir, programs=smoke.PROGRAMS, corner="tt")
    assert res["verdict"] == "PASS"
    assert len(res["windows"]) == 8
    assert res["bars"]["V3"]["observed_min_coverage"] == pytest.approx(1.0)
    assert res["bars"]["V4"]["observed_max_rel_err"] < 1e-12
