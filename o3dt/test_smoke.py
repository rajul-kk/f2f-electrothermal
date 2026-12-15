"""smoke.check against G4's record; the full chain only with O3DT_SMOKE=1 (PACT container, a few minutes)."""
import copy
import json
import os
import shutil

import pytest

from o3dt import smoke


def _as_margin(rec):
    m = {k: rec[k] for k in ("stack_sha256", "maps_sha256", "power_manifest_sha256", "ambients")}
    return dict(m, operator_sha256=rec["R_sha256"], leak_curve_sha256=rec["g92e_result_sha256"])


def test_check_passes_on_the_record_and_flags_a_changed_margin():
    rec = json.loads(smoke.RECORD.read_text())
    m = _as_margin(rec)
    assert smoke.check(m, rec) == []
    noise, bad = copy.deepcopy(m), copy.deepcopy(m)
    noise["ambients"]["nominal"]["stack"]["rho_at_s_lo"] *= 1 + 1e-14
    assert smoke.check(noise, rec) == []
    bad["ambients"]["nominal"]["stack"]["s_star"] *= 1 + 1e-6
    assert smoke.check(bad, rec) == ["ambients != record ambients"]
    assert smoke.check(dict(m, stack_sha256="0" * 64), rec) == ["stack_sha256 != record stack_sha256"]
    inf, flag = copy.deepcopy(m), copy.deepcopy(m)
    inf["ambients"]["nominal"]["stack"]["rho_at_s_lo"] = float("inf")
    flag["ambients"]["nominal"]["stack"]["s_lo_upper_solution_certified"] = 1
    assert smoke.check(inf, rec) == smoke.check(flag, rec) == ["ambients != record ambients"]
    assert smoke.check({}, {}) == [f"{k} != record {k}" for k in ("stack_sha256", "maps_sha256",
                                                                  "power_manifest_sha256")] + \
        ["leak_curve_sha256 != record g92e_result_sha256", "ambients != record ambients"]


@pytest.mark.skipif(not os.environ.get("O3DT_SMOKE"), reason="set O3DT_SMOKE=1 (PACT container, a few minutes)")
@pytest.mark.skipif(not shutil.which("docker"), reason="docker not on PATH")
def test_chain_reproduces_g2_and_g4(tmp_path):
    r = smoke.run(tmp_path)
    assert r["ok"], r["mismatches"]
