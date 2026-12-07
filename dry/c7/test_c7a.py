"""Host test for c7a.compare: ratios per solver, solver gaps, PACT against c6, and an incomplete run refused."""
import json

import pytest

import c7a  # first: it puts dry/c6 on the path
import c6


def _run(tmp_path, complete=True):
    cases = []
    for st in c6.stacks():
        for wl in c6.WORKLOADS:
            for s, v in (("pact", 10.0), ("ice", 11.0), ("hotspot", 12.0)):
                k = float(st.split("_")[1].removeprefix("kbeol"))   # distinct per k_beol: a wrong fs match shows
                cases.append({"stack": st, "workload": wl, "solver": s,
                              "peak_rise_k": v * k * (2 if st.startswith("bs_") else 1), "mean_rise_k": 1.0})
    cases = [c for c in cases if not (c["stack"] == "bs_kbeol0.6_tc50_kbs71" and c["solver"] == "ice")]
    res = {"cases": cases, "errors": [{"stack": "bs_kbeol0.6_tc50_kbs71", "solver": "ice", "error": "x"}]}
    if complete:
        res["complete"] = True
    out = tmp_path / "run.json"
    out.write_text(json.dumps(res))
    ref = tmp_path / "c6.json"
    ref.write_text(json.dumps({"cases": [{"stack": st, "workload": wl, "vt": vt, "peak_rise_no_leak_k": 10.0 + 0.25 * (st == "fs_kbeol0.6")}
                                         for st in c6.stacks() for wl in c6.WORKLOADS for vt in ("lvt", "svt")]}))
    return out, ref


def test_compare_ratios_gaps_and_pact_check(tmp_path):
    out, ref = _run(tmp_path)
    c7a.compare(out, ref, tmp_path / "cmp.json")
    doc = json.loads((tmp_path / "cmp.json").read_text())
    assert {r["bs_over_fs"] for r in doc["ratios"]} == {2.0}
    assert not any(r["stack"] == "bs_kbeol0.6_tc50_kbs71" and r["solver"] == "ice" for r in doc["ratios"])
    assert doc["range/hotspot/pact"] == [2.0, 2.0]
    assert doc["pairwise_rel_gap"]["uniform/pact-hotspot"] == pytest.approx(2 / 12)
    assert doc["pact_vs_c6_max_abs_k"] == pytest.approx(50.0)   # bs at k_beol 3.0: 60 vs c6's 10
    assert doc["errors"][0]["solver"] == "ice"


def test_solver_safe_renames_dotted_materials_everywhere():
    st = c7a.solver_safe(c6.stacks()["fs_kbeol0.6"])
    assert not any("." in m for m in st["materials"])
    assert {l["material"] for l in st["layers"]} <= set(st["materials"])
    assert st["materials"]["beol_0p6"]["k"] == 0.6


def test_compare_refuses_an_incomplete_run(tmp_path):
    out, ref = _run(tmp_path, complete=False)
    with pytest.raises(SystemExit, match="incomplete"):
        c7a.compare(out, ref, tmp_path / "cmp.json")
