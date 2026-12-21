import pdn_evaluate as ev


def _doc(ratio, control=1.0, complete=True):
    cell = {ev.GRID: {"ratio_to_uncoupled": ratio}, ev.CONTROL: {"ratio_to_uncoupled": control}}
    return {"complete": complete, "kappas": [0.4], "units": {u: {a: cell for a in ev.AMBIENTS} for u in ev.UNITS}}


def test_verdicts():
    assert ev.evaluate(_doc(1.004))[0] == "PASS"
    assert ev.evaluate(_doc(0.995))[0] == "FAIL"
    assert ev.evaluate(_doc(1.0, control=1.002))[0] == "INVALID"
    assert ev.evaluate(_doc(1.0, complete=False))[0] == "INVALID"


def test_missing_case_is_invalid():
    doc = _doc(1.0)
    del doc["units"]["idle__w003"]
    assert ev.evaluate(doc)[0] == "INVALID"
