"""Tier inventory from a folded DEF: tiers come from master suffixes and every record must resolve."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("inspect_tiers", Path(__file__).with_name("inspect_tiers.py"))
tiers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tiers)

LEF = {
    "bottom": "MACRO INV_bottom\n  SIZE 0.2 BY 0.27 ;\nEND INV_bottom\n",
    "upper": "MACRO INV_upper\n  SIZE 0.2 BY 0.27 ;\nEND INV_upper\nMACRO BUF_upper\n  SIZE 0.4 BY 0.27 ;\nEND BUF_upper\n",
}


def folded_def(components, declared=None):
    body = "".join(f"  - {c} ;\n" for c in components)
    return (
        "DESIGN top ;\nUNITS DISTANCE MICRONS 1000 ;\nDIEAREA ( 0 0 ) ( 10000 10000 ) ;\n"
        f"COMPONENTS {declared if declared is not None else len(components)} ;\n{body}END COMPONENTS\n"
    )


def run(components, declared=None):
    dims = {tier: tiers.lef_sizes(text, tier) for tier, text in LEF.items()}
    return tiers.inspect(folded_def(components, declared), dims)


GOOD = [
    "a INV_bottom + PLACED ( 0 0 ) N",
    "b INV_upper + PLACED ( 100 200 ) FS",
    "c BUF_upper + SOURCE TIMING + PLACED ( 300 0 ) N",
]


def test_tiers_follow_master_suffix_and_sum_lef_area():
    result = run(GOOD)
    assert result["tiers"]["bottom"] == {"instances": 1, "distinct_masters": 1, "summed_lef_footprint_um2": 0.054}
    assert result["tiers"]["upper"]["instances"] == 2
    assert result["tiers"]["upper"]["summed_lef_footprint_um2"] == pytest.approx(0.162)
    assert result["source_tags"] == {"TIMING": 1}
    assert result["instances"]["b"] == {"tier": "upper", "master": "INV_upper", "location_dbu": [100, 200],
                                        "orientation": "FS"}


@pytest.mark.parametrize("components, declared", [
    (GOOD + ["d NAND_upper + PLACED ( 0 0 ) N"], None),  # master missing from the LEF
    (GOOD + ["a INV_upper + PLACED ( 0 0 ) N"], None),  # duplicate instance name
    (GOOD + ["d INV_upper + UNPLACED"], None),  # no physical placement
    (GOOD + ["d INV_upper + PLACED ( 10000 0 ) N"], None),  # anchor outside DIEAREA
    (GOOD, 4),  # declared count differs from the records
    (GOOD[1:], None),  # bottom tier empty
])
def test_unresolved_or_inconsistent_records_are_rejected(components, declared):
    with pytest.raises(ValueError):
        run(components, declared)


def test_lef_master_from_wrong_tier_is_rejected():
    with pytest.raises(ValueError):
        tiers.lef_sizes(LEF["upper"], "bottom")
