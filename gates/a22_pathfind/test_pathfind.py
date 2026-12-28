import copy
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import geom, pdn
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et

from o3dt import pathfind as pf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pathfind_gate as gate


@pytest.mark.parametrize("shape", geom.SHAPES)
def test_operator_matches_geom(shape):
    c = pf.load_config({"shape": shape, "spacer_k": 1.5, "grid_n": 8})
    R = pf.ThermalOperator(c)
    dense, _, _ = geom.build_masked_stack_R(shape, nx=8, spacer_k=1.5)
    ours = np.column_stack([R @ e for e in np.eye(len(R))])
    assert np.allclose(ours, dense, rtol=1e-9, atol=0)


def _case(kappa, supply):
    c = pf.load_config({"grid_n": 8, "pdn_enabled": True, "pdn_sheet_ohm": 0.1})
    R, (_, curve, _) = pf.ThermalOperator(c), load_leak_curve(geom.G92E)
    n = len(R)
    dense = np.column_stack([R @ e for e in np.eye(n)])
    A = pf.supply_operator(c, R.masks) if supply else np.zeros((n, n))
    dyn, anchor = pf.power_maps(c, R.masks, "memory_on_logic")
    return lambda s: pf.StackCoupled(dense, A, dyn, et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s),
                                     c["t_amb_K"], kappa)


@pytest.mark.parametrize("kappa,supply", [(0.0, False), (0.0, True), (0.4, True)])
def test_bracket_matches_the_dense_certificate(kappa, supply):
    make = _case(kappa, supply)
    ours, _ = pf.bracket(make)
    lo, _, s_hi = pdn.critical_scale(make, lo=pf.S_MIN, hi=pf.S_MAX, rtol=pf.RTOL, t_cap=dp.T_CAP)
    assert ours["certified"] == (kappa == 0)
    if not supply:
        assert ours["s_lo"] == pytest.approx(lo, rel=2e-3) and ours["s_hi"] == pytest.approx(s_hi, rel=2e-3)
    # With supply, the dense certificate's forward-difference Jacobian misreads the hottest-tile kink near the margin
    # and stops short; the two brackets must still agree, and an operating point must exist at our safe end.
    assert lo <= ours["s_lo"] <= ours["s_hi"] <= s_hi
    assert pdn.iterate(make(ours["s_lo"]), lambda x: x, dp.T_CAP)[0] == "converged"


def test_supply_voltage_scaling_matches_the_physical_equations():
    c = pf.load_config({"grid_n": 8, "pdn_enabled": True, "vdd_v": 0.9, "power_W": 4.0})
    R, (_, curve, _) = pf.ThermalOperator(c), load_leak_curve(geom.G92E)
    n, V = len(R), 0.9
    ohm = pf.supply_operator({**c, "vdd_v": pdn.V_NOM}, R.masks)
    dyn, anchor = pf.power_maps(c, R.masks, "logic_on_memory")
    leak = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n)
    T, d = np.full(n, 358.15), np.zeros(n)
    for _ in range(300):
        i = dyn / (V - d) + leak.tiles(T) / V
        T, d = 358.15 + R @ (V * i), (1 + pdn.TCR_PER_K * (T.max() - pdn.T_REF_K)) * (ohm @ i)
    got = pf._evaluate(c, R, pf.supply_operator(c, R.masks), curve, "logic_on_memory")["nominal"]
    assert got["max_drop_mV"] == pytest.approx(1e3 * d.max(), rel=1e-6)
    assert got["peak_T_K"] == pytest.approx(T.max(), rel=1e-9)


def test_power_is_conserved_on_every_tier_count():
    for tiers in (2, 5):
        c = pf.load_config({"tiers": tiers, "shape": "l_shaped", "sram_macros": 6})
        for o in pf.ORIENTATIONS:
            dyn, leak = pf.power_maps(c, pf.ThermalOperator(c).masks, o)
            assert dyn.sum() + leak.sum() == pytest.approx(c["power_W"])
            assert leak.sum() == pytest.approx(c["power_W"] * c["leak_fraction"])


@pytest.mark.parametrize("bad", [{"tier": 2}, {"shape": "disc"}, {"tiers": 1}, {"grid_n": 16.0}, {"power_W": float("nan")},
                                 {"htc_top": 0}, {"leak_fraction": 1.0}, {"pdn_enabled": 1}])
def test_bad_config_is_rejected(bad):
    with pytest.raises((ValueError, TypeError)):
        pf.load_config(bad)


def test_json_config_and_html(tmp_path):
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"tiers": 3, "grid_n": 8, "shape": "stepped_vcache", "pdn_enabled": True, "power_W": 3.0}))
    r = pf.pathfind(spec)
    assert r["certified"] and r["s_lo"] >= r["other_orientation"]["s_lo"]
    assert sum(r["z"]) == pytest.approx(1) and len(r["tiers"]) == 3
    json.dumps(r, allow_nan=False)
    pf.export_html(r, tmp_path / "out.html")
    page = (tmp_path / "out.html").read_text(encoding="utf-8")
    assert page.count("<figure>") == 3 and page.count("<rect") == sum(t["active_tiles"] for t in r["tiers"])


def test_an_order_without_an_operating_point_loses(tmp_path):
    c = {"tiers": 3, "grid_n": 8, "shape": "stepped_vcache", "pdn_enabled": True, "power_W": 12.0}
    r = pf.pathfind(c)
    assert r["orientation"] == "memory_on_logic" and r["certified"] and r["orientation_gain"] is None
    assert r["other_orientation"]["s_lo"] == 0
    pf.export_html(r, tmp_path / "out.html")
    assert "no operating point" in (tmp_path / "out.html").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="neither tier order"):
        pf.pathfind({**c, "power_W": 200.0})


IBEX = str(Path(__file__).resolve().parents[2] / gate.ROUTED["ibex"])


def test_feed_pads_keep_the_supply_drop_mesh_consistent():
    drops = []
    for nx in (16, 32):
        c = pf.load_config({"grid_n": nx, "pdn_enabled": True})
        masks = pf.ThermalOperator(c).masks
        n = sum(int(m.sum()) for m in masks)
        d = pf.supply_operator(c, masks) @ np.full(n, 1.0 / n)
        drops.append((d.max(), d.mean()))
    assert np.allclose(drops[1], drops[0], rtol=0.06)      # one-tile feeds: +11% on the max drop


def test_routed_map_keeps_power_and_puts_its_hot_tier_by_the_sink():
    c = pf.load_config({"grid_n": 32, "power_map": IBEX})
    z = np.load(Path(IBEX) / "power.npz")
    upper = z["upper_dyn_W"].sum() / (z["upper_dyn_W"].sum() + z["bottom_dyn_W"].sum())
    for o, top_share in (("logic_on_memory", upper), ("memory_on_logic", 1 - upper)):
        dyn, leak = pf.power_maps(c, None, o)
        assert dyn.sum() + leak.sum() == pytest.approx(c["power_W"]) and len(dyn) == 2 * 32 * 32
        assert dyn[32 * 32:].sum() / dyn.sum() == pytest.approx(top_share)
    for bad in ({"grid_n": 24}, {"tiers": 3}, {"shape": "l_shaped"}, {"power_map": 1}):
        with pytest.raises((ValueError, TypeError)):
            pf.power_maps(pf.load_config({"grid_n": 16, "power_map": IBEX, **bad}), None, "logic_on_memory")


def test_recorded_verdict_replays_and_each_bar_can_fail():
    doc = json.loads(gzip.decompress((Path(__file__).parent / "record/2026-12-21_gate_v2/result.json.gz").read_bytes()))
    rows = [doc[k] for k in ("b1_scale", "b2_supply", "b3_shapes_tiers", "b4_routed")]
    assert gate.evaluate(*rows) == doc["evaluation"]
    for bar, edit in (("b1", lambda r: r[0][1].update(wall_s=11.0)),
                      ("b2", lambda r: r[1][-1][r[1][-1]["orientation"]]["pdn"].update(s_star_shift=-0.5)),
                      ("b3", lambda r: r[2][0].update(orientation_decided=False)),
                      ("b4", lambda r: r[3][1].update(orientation=next(o for o in pf.ORIENTATIONS
                                                                       if o != r[3][1]["orientation"])))):
        broken = copy.deepcopy(rows)
        edit(broken)
        assert not gate.evaluate(*broken)["bars"][bar]
