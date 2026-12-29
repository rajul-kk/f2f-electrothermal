"""Tests for the o3dt.view interactive 3D stack viewer."""
import json
import re

import pytest

from o3dt import pathfind as pf
from o3dt import view


@pytest.fixture(scope="module")
def result():
    return pf.pathfind({"tiers": 3, "shape": "l_shaped", "grid_n": 8, "pdn_enabled": True})


def _payload(html):
    return json.loads(re.search(r"^const DATA = (.*);$", html, re.MULTILINE)[1])


def test_page_carries_the_result_tile_for_tile(result, tmp_path):
    data = _payload(view.export_view(result, tmp_path / "sub" / "stack.html").read_text(encoding="utf-8"))
    assert data["meta"]["certified"] is True
    assert data["meta"]["pdn"] == {k: result["pdn"][k] for k in ("s_star_shift", "max_drop_at_s_lo_mV")}
    assert [t["T"] for t in data["tiers"]] == [t["T_at_s_lo_K"] for t in result["tiers"]]
    z = [v for t in data["tiers"] for row in t["z"] for v in row if v is not None]
    assert z == pytest.approx(result["z"], rel=1e-4)
    for t in data["tiers"]:
        assert sum(v or 0 for row in t["z"] for v in row) == pytest.approx(t["z_share"], rel=1e-4)
        assert [[v is None for v in row] for row in t["z"]] == [[v is None for v in row] for row in t["T"]]


def test_page_is_self_contained_and_fits_a_fixed_height_frame(result):
    html = view.render_html(result)
    assert not re.search(r"https?://|src=|@import|<link|__[A-Z]+__", html)
    assert "NaN" not in html
    css = html[html.index("<style>"):html.index("</style>")]
    assert not re.search(r"\d(vh|dvh)\b", css)
    assert not re.search(r"(html|body)[^{}]*\{[^}]*height:", css)


def test_emib_bridge_footprint_is_the_silicon_in_the_thermal_model():
    res = pf.pathfind({"shape": "emib_bridge", "grid_n": 8})
    r0, r1, c0, c1 = _payload(view.render_html(res))["geom"]["bridge"]
    A = pf.ThermalOperator(res["config"]).A.toarray()
    side = [[-A[r * 8 + c, r * 8 + c + 1] for c in range(7)] for r in range(8)]
    k_max = max(map(max, side))
    silicon = {(r, c) for r in range(8) for c in range(7) if side[r][c] == pytest.approx(k_max)}
    assert silicon == {(r, c) for r in range(r0, r1) for c in range(c0, c1 - 1)}


def test_bad_results_are_refused_and_text_cannot_close_the_script(result):
    with pytest.raises(ValueError, match="z values"):
        view.render_html({**result, "z": result["z"][:-1]})
    with pytest.raises(ValueError):
        view.render_html({**result, "z": [float("nan"), *result["z"][1:]]})
    html = view.render_html({**result, "orientation": "</script><b>"})
    assert html.count("</script>") == 1
    assert _payload(html)["meta"]["orientation"] == "</script><b>"


def test_page_draws_and_picks_the_right_tile_in_a_browser(result, tmp_path):
    api = pytest.importorskip("playwright.sync_api")
    page_file, errors = view.export_view(result, tmp_path / "stack.html"), []
    with api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except api.Error as e:
            pytest.skip(f"no headless browser: {e}")
        page = browser.new_page(viewport={"width": 728, "height": 800})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(page_file.as_uri())
        assert errors == []
        got = page.evaluate("""() => {
          const top = scene.L.tiers.at(-1), wrong = [], px = new Float32Array(4);
          top.t.T.forEach((row, r) => row.forEach((v, c) => {
            const at = i => ((i + .5) / N - .5) * D, h = pick(...project([at(c), at(r), top.z1]));
            if (v !== null && !(h && h.t === top.t && h.r === r && h.c === c)) wrong.push([r, c]);
          }));
          const [x, y] = project([-D / 4, D / 4, top.z1]);
          gl.bindFramebuffer(gl.FRAMEBUFFER, target.mean[0].fb);
          gl.readPixels(x * dpr, (H - y) * dpr, 1, 1, gl.RGBA, gl.FLOAT, px);
          return { passes: count, glError: gl.getError(), wrong, lit: px[0] + px[1] + px[2] };
        }""")
        browser.close()
    assert got["passes"] >= 1 and got["glError"] == 0 and got["wrong"] == []
    assert got["lit"] > 0.05
