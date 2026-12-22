import kt_evaluate as ev


def _doc(ratio, fixed=1.0, complete=True):
    unit = {"pact": {"s_star": 100.0, "certified": True}, "pact@358.15K": {"s_star": 10.0, "certified": True},
            "fixed": {"s_star": 100.0 * fixed}, "a1.3": {"s_star": 100.0 * ratio}, "a1.3@358.15K": {"s_star": 10.0 * ratio}}
    return {"complete": complete, "stacks": {"f2f": {"units": {u: dict(unit) for u in ev.UNITS}}}}


def test_verdicts():
    assert ev.evaluate(_doc(0.985))[0] == "PASS"
    assert ev.evaluate(_doc(0.995))[0] == "FAIL"
    assert ev.evaluate(_doc(0.985, fixed=1.003))[0] == "INVALID"
    assert ev.evaluate(_doc(0.985, complete=False))[0] == "INVALID"


def test_failed_row_is_invalid():
    doc = _doc(0.985)
    doc["stacks"]["f2f"]["units"]["idle__w002"]["a1.3"] = {"error": "no bracket"}
    assert ev.evaluate(doc)[0] == "INVALID"
