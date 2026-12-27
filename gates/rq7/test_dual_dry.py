import json
from pathlib import Path

import dual_dry

GATE = Path(__file__).parent / "record/2026-12-10_gate/array_w001.json"


def test_mappings_cover_every_scored_mapping():
    st = json.loads(GATE.read_text(encoding="utf-8"))["stacks"]["f2f"]
    labels = [m[0] for m in dual_dry.mappings(st)]
    assert len(labels) == len(st["random_rows"]) + len(st["rule_rows"]) + len(st["greedy_rows"]) == 127
    guided = {label: s for label, _, s in dual_dry.mappings(st) if label.startswith("guided")}
    assert guided == {f"guided_{g['start']}": g["s_last"] if g["certified"] else None for g in st["greedy"]}


def test_summary_ranks_against_the_hotter_tier_and_leaves_out_unsettled():
    rows = [{"mapping": f"random{k}", "s_star": 10.0 - k, "bottom_peak_rise_K": 50.0 + k,
             "upper_peak_rise_K": 40.0} for k in range(5)]
    rows += [{"mapping": "guided_a", "s_star": 12.0, "bottom_peak_rise_K": 1.0, "upper_peak_rise_K": 52.5},
             {"mapping": "random9", "s_star": None, "bottom_peak_rise_K": 1.0, "upper_peak_rise_K": 1.0}]
    s = dual_dry.summary(rows)
    assert s["left_out"] == 1 and s["random_n"] == 5
    assert abs(s["spearman_s_star_peak"] + 1.0) < 1e-12
    assert s["best_s_star"]["mapping"] == "guided_a" and s["best_s_star"]["random_cooler_share"] == 0.6
    assert s["lowest_peak"]["mapping"] == "random0"
