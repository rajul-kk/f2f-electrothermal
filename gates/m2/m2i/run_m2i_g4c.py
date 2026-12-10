"""M2i G4c runner: coupled TT (P, T, V) at 300 K with composed upper 1.10 derate, and SS timing-only pass.

    PYTHONPATH=D:/Work/FYP-search/fyp/opentsense python -B gates/m2/m2i/run_m2i_g4c.py \
        --layout {g1b,m2g} --out OUT_DIR [--corner {tt,ss}] [--power-scale S] [--temps-json PATH] [--check-inputs] [unit ...]

Reuses gates/g4c/{coupled.py,sta_ir.py,evaluate.py}, gates/g4/{dry_loop.py,tierlib.py}, and
gates/m2/m2g/runs/m2g-v1-r1/scale_lib.py without modifying any file outside gates/m2/m2i/.

Before running any workload window or SS state, the runner reproduces the layout's 25 C TT anchor with
upper derate 1.10 (G1b: 1725.61 ps, M2g: 1574.53 ps, within 0.01 ps) and stops with verdict INVALID otherwise.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import re
import shutil
import sys
import tarfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def _load(mod_name, path):
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


cp = _load("g4c_coupled", ROOT / "gates/g4c/coupled.py")
si = _load("g4c_sta_ir", ROOT / "gates/g4c/sta_ir.py")
g4c_eval = _load("g4c_evaluate", ROOT / "gates/g4c/evaluate.py")
tierlib = _load("g4_tierlib", ROOT / "gates/g4/tierlib.py")
scale_lib = _load("m2g_scale_lib", ROOT / "gates/m2/m2g/runs/m2g-v1-r1/scale_lib.py")

LAYOUTS = ("g1b", "m2g")
CORNERS = ("tt", "ss")
SS_TEMP_MODES = ("rebased", "g4c-25c")
DEFAULT_UPPER_DERATE = 1.10
DEFAULT_POWER_SCALE = 1.0
POWER_SCALE_MIN = 0.1
POWER_SCALE_MAX = 10.0
ANCHOR_TOL_PS = 0.01
ANCHORS_25C_PS = {"g1b": 1725.61, "m2g": 1574.53}
UN_DERATED_REF_25C_PS = {"g1b": 1574.83, "m2g": 1544.22}
NODE_COUNTS = {
    "g1b": {"BOT_VDD": 11316, "BOT_VSS": 11316, "TOP_VDD": 10910, "TOP_VSS": 10910},
    "m2g": {"BOT_VDD": 9712, "BOT_VSS": 9712, "TOP_VDD": 12173, "TOP_VSS": 12173},
}
TEST_PROGRAMS = ("matmult-int", "md5sum", "nsichneu", "qrduino")
TEST_UNITS = tuple(f"{p}/w{i:03d}" for p in TEST_PROGRAMS for i in range(4))
CONTROL_UNIT = "matmult-int/w000"
AMBIENT_NAME = "nominal"
T_AMB_K = 300.0
ARM = 1.0
MESH = "n16"

C0_TOL_K = 1e-6
C_SCALE_TOL_K = 1e-6

G1B_ARCHIVE_SHA = "afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08"
M2G_ARCHIVE_SHA = "787519d8741cac6cf75a9cbfaa8ea7aafedee30a6bdfeb410b40e5abc1ea9c4c"
M2G_MEMBER_SHAS = {
    "6_final.odb": "3334bf4311147fb7138f1794218f81fd9a41e32c89a7991400685acafdc00151",
    "6_final.sdc": "6b042677843b93d18fb4d1894dd0703b651b31275b77b3a1ad6d7559d8a6d12b",
    "6_final.spef": "d19fa5071943f4c629caa00dcc497b96e807137ced255103e9bcab511a9c8298",
}
G1B_G3_POWER_DIR = ROOT / "gates/g3/record/2026-11-23_power_v4"
G1B_G3_VCD_DIR = ROOT / "gates/g3/record/2026-11-23_dry_v2/results"
G1B_G4_C0_DIR = ROOT / "gates/g4/record/2026-11-23_dry_v4/results"
G1B_TT_STAGE_DIR = ROOT / "gates/g3/record/2026-11-23_power_v3/stage"
G1B_STAGE_LIST_PATH = ROOT / "gates/g3/record/2026-11-23_power_v3/stage.sha256"
G1B_STAGE_LIST_SHA = "2293648fc2b821060f0a55070604251846a63cc284a4fd9722f5c5edf0ad78a6"
G1B_POWER_MANIFEST_SHA = "bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b"

DEFAULT_M2G_G3_DIR = HERE / "runs/g3_m2g_b"  # completed run; runs/g3_m2g is the failed first attempt
DEFAULT_M2G_ARCHIVE = ROOT / "gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz"
DEFAULT_TT_TIERLIB_DIR = ROOT / "gates/g4/record/2026-11-23_tierlib_v1/results/tt"
DEFAULT_SS_STOCK_DIR = Path("D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM")
OPS_DIR = ROOT / "gates/g4/record/2026-11-22_dry_v1/operators"
G92E = Path("D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json")
DERATE_TV = ROOT / "gates/g4c/record/2026-11-25_derate_tv150/derate_tv150.json"
DERATE_TV_SHA = "3d3ac25a4528d2c72b43fb977e95f04ce6b2ba80aba303f3a63d0ce728f9b4e0"

# Stock ORFS ASAP7 RVT SS NLDM files (D:/Work/open3d-thermal-ext/orfs-asap7-nldm/SHA256SUMS_RVT.txt).
# Every file is characterized at nom_temperature=100.0 C, nom_voltage=0.63 V.
SS_FAMILIES = (
    ("asap7sc7p5t_AO_RVT_SS_nldm_211120.lib.gz", "asap7sc7p5t_AO_RVT_SS_nldm_211120"),
    ("asap7sc7p5t_INVBUF_RVT_SS_nldm_220122.lib.gz", "asap7sc7p5t_INVBUF_RVT_SS_nldm_220122"),
    ("asap7sc7p5t_OA_RVT_SS_nldm_211120.lib.gz", "asap7sc7p5t_OA_RVT_SS_nldm_211120"),
    ("asap7sc7p5t_SIMPLE_RVT_SS_nldm_211120.lib.gz", "asap7sc7p5t_SIMPLE_RVT_SS_nldm_211120"),
    ("asap7sc7p5t_SEQ_RVT_SS_nldm_220123.lib", "asap7sc7p5t_SEQ_RVT_SS_nldm_220123"),
)
SS_STOCK_PINS = {
    "asap7sc7p5t_AO_RVT_SS_nldm_211120.lib.gz": "9ac9c70139da3c4c72b2ed6113f011d8d96de2b30f9b261a237d2ed58ffa1ff5",
    "asap7sc7p5t_INVBUF_RVT_SS_nldm_220122.lib.gz": "339371d339fc0e3f4f50fa493ce82b984743af46d26823263dcca7a391e64408",
    "asap7sc7p5t_OA_RVT_SS_nldm_211120.lib.gz": "6912520ffc1ae5bf69103d0286bcb7867fc90de80365dfc8ec0d6b55a9113f27",
    "asap7sc7p5t_SIMPLE_RVT_SS_nldm_211120.lib.gz": "71e55ce94cde9d10ad726cf7131e7356501aa1c380ae4e138f47c2f8ca7ca7db",
    "asap7sc7p5t_SEQ_RVT_SS_nldm_220123.lib": "c6a6d9ad22bfb1bc9cf1c4ac66d09ce575ca18648ce4e50597d92174bc290d78",
}
SS_NOM_TEMP_C = 100.0
SS_NOM_VDD = 0.63

TT_LIB_PINS = {
    "asap7sc7p5t_AO_RVT_TT_nldm_211120.bottom.lib": "6c6b067f522012b67a00fc426a09d6a61d43c14440ce6367250676ee8b121694",
    "asap7sc7p5t_AO_RVT_TT_nldm_211120.upper.lib": "0a20db65a9ef4710b91b5e59ebfff7bbb3a630ff5269d18f7cef536a1b079df0",
    "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.bottom.lib": "1067a0280991f53fb78745016b80d4e07bcc434c1e4e99a91162dcda96196e17",
    "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.upper.lib": "7a2cc992622c9a58ba014a65465d6fc7771364951a42f12657c405c9a744cda9",
    "asap7sc7p5t_OA_RVT_TT_nldm_211120.bottom.lib": "34ed0c4273ea6d33fed8b73e3be39765df230049e74aee92e2fc52ee4b2d42ff",
    "asap7sc7p5t_OA_RVT_TT_nldm_211120.upper.lib": "a1d4ac4b8cd6a7b8dd1e9966495efc60571e89cbe51c3291b8b04843e86ddc0b",
    "asap7sc7p5t_SEQ_RVT_TT_nldm_220123.bottom.lib": "dde8b7c3b833f47051677b819e932753c9c29cc60253a92e862d15a17eeff63c",
    "asap7sc7p5t_SEQ_RVT_TT_nldm_220123.upper.lib": "ce58fdcb54bdeb59260af209426b15e6ecffe26dcc30c2664ab1d72ccef640e2",
    "asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.bottom.lib": "ed5ab5b4c1d9e4c50644f85caf3a3bb84d6ae8d642ded6a84b94d7cc1e14176f",
    "asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.upper.lib": "1fdf21da331ea67eba070ef4175b30faaa9ad2d81966f20b8296b28d6ce59400",
}


class GuardError(RuntimeError):
    """Per-call validity guard failure."""


sha256 = tierlib.digest_file


def write_json_atomic(path, obj):
    tierlib.write_json_atomic(obj, path, overwrite=True)


def _load_thermal_stack():
    """Lazy-load G4 + G4c dry_probe + OpenTSense thermal modules so pure-Python helpers and tests work without PYTHONPATH."""
    try:
        from opentsense.thermal import electrothermal as et
        from opentsense.thermal import runaway
    except ImportError as exc:
        raise RuntimeError(
            "opentsense is not on PYTHONPATH; run with PYTHONPATH=D:/Work/FYP-search/fyp/opentsense "
            "(or gates/g5/runs/otsnap)"
        ) from exc
    dp = _load("g4c_dry_probe", ROOT / "gates/g4c/dry_probe.py")
    return dp.g4, dp, et, runaway


# ---------------------------------------------------------------------------
# Pure-Python core: derate composition, SS state, anchor check, parsing, refusals
# ---------------------------------------------------------------------------

def validate_power_scale(power_scale):
    """Return finite float power_scale in [POWER_SCALE_MIN, POWER_SCALE_MAX], refusing out-of-range values."""
    msg = (
        f"power_scale must be finite and within [{POWER_SCALE_MIN:g}, {POWER_SCALE_MAX:g}] "
        f"(smaller values fail C5 separation; larger values are outside the validated range), got {power_scale!r}"
    )
    if isinstance(power_scale, bool):
        raise ValueError(msg)
    s = float(power_scale)
    if not (math.isfinite(s) and POWER_SCALE_MIN <= s <= POWER_SCALE_MAX):
        raise ValueError(msg)
    return s


def scale_power_maps(dyn, leak_anchor, power_scale=DEFAULT_POWER_SCALE):
    """Multiply dynamic and 25 C leakage anchor power maps by power_scale (unchanged at 1.0)."""
    s = validate_power_scale(power_scale)
    if s == 1.0:
        return dyn, leak_anchor
    return dyn * s, leak_anchor * s


def compose_state(state, upper_derate=DEFAULT_UPPER_DERATE):
    """Compose M2's upper-tier cell derate multiplicatively onto G4c's temperature/voltage state.

    Matches gates/g4c/sta_ir.py:130-138: df_up multiplies both -cell_delay and -cell_check on upper cells
    (both -early and -late edges); df_bot and wire resistance factors wf_* stay untouched.
    """
    u = float(upper_derate)
    if not (math.isfinite(u) and u > 0.0):
        raise ValueError(f"upper_derate must be finite and positive, got {upper_derate!r}")
    for key in ("df_bot", "df_up", "wf_bot", "wf_up", "wf_hb"):
        val = float(state[key])
        if not (math.isfinite(val) and val > 0.0):
            raise ValueError(f"state[{key!r}] must be finite and positive, got {state[key]!r}")
    df_up_thermal = float(state["df_up"])
    return {
        **state,
        "df_up_thermal": df_up_thermal,
        "upper_derate": u,
        "df_up": df_up_thermal * u,
    }


def compose_derated_state_for(stats, v, grid, upper_derate=DEFAULT_UPPER_DERATE):
    """G4c state_for(stats, v, grid) with upper_derate composed multiplicatively onto df_up."""
    return compose_state(cp.state_for(stats, v, grid), upper_derate=upper_derate)


def ss_state_for(
    t_bot_c,
    t_up_c,
    grid,
    *,
    temp_mode="rebased",
    v_bot=SS_NOM_VDD,
    v_up=SS_NOM_VDD,
    ss_nom_temp_c=SS_NOM_TEMP_C,
    ss_nom_vdd=SS_NOM_VDD,
):
    """Timing-only state for the SS corner where upper SS libs are already scaled by 1.10 via scale_lib.py.

    Wire factors wf(T) are referenced to 25 C (SPEF extraction). Because stock ORFS ASAP7 RVT SS libs are
    characterized at 100 C / 0.63 V (not 25 C / 0.70 V), ``rebased`` scales cell delay relative to
    df(100 C, 0.63 V) using the TT BSIM-CMG table's temperature slope as proxy; ``g4c-25c`` applies G4c's
    un-rebased df(T, 0.70 V) directly (double-counting the 25->100 C rise already inside the SS lib).
    """
    if temp_mode not in SS_TEMP_MODES:
        raise ValueError(f"unsupported ss temp_mode {temp_mode!r}; expected one of {SS_TEMP_MODES}")
    tb, tu = float(t_bot_c), float(t_up_c)
    if not (math.isfinite(tb) and math.isfinite(tu)):
        raise ValueError(f"temperatures must be finite, got ({t_bot_c!r}, {t_up_c!r})")
    if temp_mode == "rebased":
        df_ref, oob_ref = cp.df(grid, float(ss_nom_temp_c), float(ss_nom_vdd))
        df_b_raw, oob_b = cp.df(grid, tb, float(v_bot))
        df_u_raw, oob_u = cp.df(grid, tu, float(v_up))
        df_bot = df_b_raw / df_ref
        df_up = df_u_raw / df_ref
        oob = oob_ref or oob_b or oob_u
    else:
        df_bot, oob_b = cp.df(grid, tb, cp.V_NOM)
        df_up, oob_u = cp.df(grid, tu, cp.V_NOM)
        oob = oob_b or oob_u
    return {
        "df_bot": float(df_bot),
        "df_up": float(df_up),
        "wf_bot": cp.wf(tb),
        "wf_up": cp.wf(tu),
        "wf_hb": cp.wf(0.5 * (tb + tu)),
        "out_of_grid": bool(oob),
        "t_bot_c": tb,
        "t_up_c": tu,
        "temp_mode": temp_mode,
    }


def timing_only_body(state):
    """G4c TIMING_BODY without IR_BODY, for timing-only OpenSTA states."""
    return si.TIMING_BODY % {**state, "tiers": si.TIERS_TCL}


def check_anchor(layout, period_min_ps, *, upper_derate=DEFAULT_UPPER_DERATE, tol_ps=ANCHOR_TOL_PS):
    """Verify the 25 C TT 1.10-derated anchor within tol_ps (G1b 1725.61 ps, M2g 1574.53 ps)."""
    if layout not in ANCHORS_25C_PS:
        raise ValueError(f"unsupported layout {layout!r}; expected one of {LAYOUTS}")
    if not (math.isfinite(tol_ps) and tol_ps > 0.0):
        raise ValueError(f"tol_ps must be finite and positive, got {tol_ps!r}")
    if not math.isclose(float(upper_derate), DEFAULT_UPPER_DERATE, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError(
            f"25 C anchors are pinned for upper_derate={DEFAULT_UPPER_DERATE}, got {upper_derate!r}"
        )
    expected = ANCHORS_25C_PS[layout]
    measured = float(period_min_ps)
    if not math.isfinite(measured):
        return {
            "layout": layout,
            "expected_ps": expected,
            "measured_ps": None,
            "abs_err_ps": None,
            "tol_ps": float(tol_ps),
            "ok": False,
            "reason": f"non-finite measured period {period_min_ps!r}",
        }
    err = abs(measured - expected)
    ok = err <= float(tol_ps)
    return {
        "layout": layout,
        "expected_ps": expected,
        "measured_ps": measured,
        "abs_err_ps": err,
        "tol_ps": float(tol_ps),
        "ok": ok,
        "reason": None if ok else f"{layout} 25 C anchor {measured:.4f} ps differs from {expected:.2f} ps by {err:.4f} ps (> {tol_ps} ps)",
    }


def _extract_pair_c(entry, label):
    if not isinstance(entry, dict):
        raise ValueError(f"{label}: expected dict of tier temperatures")
    if "bot_c" in entry and "up_c" in entry:
        tb, tu = float(entry["bot_c"]), float(entry["up_c"])
    elif "bot_mean_K" in entry and "up_mean_K" in entry:
        tb, tu = float(entry["bot_mean_K"]) - 273.15, float(entry["up_mean_K"]) - 273.15
    elif "bot_K" in entry and "up_K" in entry:
        tb, tu = float(entry["bot_K"]) - 273.15, float(entry["up_K"]) - 273.15
    else:
        raise ValueError(
            f"{label}: expected (bot_c, up_c), (bot_mean_K, up_mean_K), or (bot_K, up_K); got keys {sorted(entry)}"
        )
    if not (math.isfinite(tb) and math.isfinite(tu)):
        raise ValueError(f"{label}: non-finite temperatures ({tb!r}, {tu!r})")
    if not (-50.0 <= tb <= 300.0 and -50.0 <= tu <= 300.0):
        raise ValueError(f"{label}: temperatures out of physical bounds [-50, 300] C: ({tb}, {tu})")
    return {"bot_c": tb, "up_c": tu}


def parse_temps_json(doc):
    """Parse per-tier temperatures JSON into {case_name: {'bot_c': float, 'up_c': float}}.

    Accepts:
      1. A run_m2i_g4c.py --corner tt summary.json (reads doc['cases'][unit]['final_T']).
      2. A dict mapping case names to {bot_mean_K, up_mean_K}, {bot_K, up_K}, or {bot_c, up_c}.
      3. A single flat dict {bot_mean_K, up_mean_K} / {bot_c, up_c} (stored under key 'supplied').
    """
    if not isinstance(doc, dict) or not doc:
        raise ValueError("temps JSON must be a non-empty JSON object")
    if any(k in doc for k in ("bot_c", "bot_mean_K", "bot_K")):
        return {"supplied": _extract_pair_c(doc, "supplied")}
    if "cases" in doc and isinstance(doc["cases"], dict):
        out = {}
        for name, row in doc["cases"].items():
            if not isinstance(row, dict):
                continue
            t_rec = row.get("final_T") or row.get("T")
            if t_rec is None:
                raise ValueError(f"summary case {name!r} missing final_T / T temperatures")
            out[name] = _extract_pair_c(t_rec, name)
        if not out:
            raise ValueError("temps summary JSON has no cases")
        return out
    out = {}
    for name, entry in doc.items():
        out[name] = _extract_pair_c(entry, name)
    return out


def validate_units(units):
    """Validate requested units are a non-empty duplicate-free subset of the 16 sealed test windows."""
    selected = tuple(TEST_UNITS) if not units else tuple(units)
    if len(set(selected)) != len(selected):
        raise ValueError(f"duplicate units requested: {selected}")
    bad = [u for u in selected if u not in TEST_UNITS]
    if bad:
        raise ValueError(f"only the 16 sealed test windows are accepted; refused: {bad}")
    return selected


def check_out_dir(out_dir, manifest, *, no_resume=False):
    """Enforce A14/A17: refuse overwrite on --no-resume, non-empty dir without manifest, or mismatched manifest."""
    out = Path(out_dir)
    if not out.exists():
        return "fresh"
    if no_resume:
        raise FileExistsError(f"{out} already exists (--no-resume refuses overwrite)")
    manifest_path = out / "manifest.json"
    if not manifest_path.is_file():
        if any(out.iterdir()):
            raise FileExistsError(f"{out} exists and is non-empty without manifest.json; use a new directory")
        return "fresh"
    existing = json.loads(manifest_path.read_bytes())
    expected = json.loads(json.dumps(manifest))
    if existing != expected:
        raise ValueError(f"{out} was written under other settings; use a new run directory (A14)")
    return "resume"


def _done(path, settings_hash):
    if not Path(path).is_file():
        return False
    doc = json.loads(Path(path).read_bytes())
    if doc.get("settings_hash") != settings_hash:
        raise ValueError(f"{path}: written under other settings; use a new run directory (A14)")
    return True


def build_ss_stage(
    tt_stage_dir,
    ss_stock_dir,
    out_stage_dir,
    *,
    upper_scale=DEFAULT_UPPER_DERATE,
    families=SS_FAMILIES,
    stock_pins=SS_STOCK_PINS,
):
    """Build an SS OpenROAD stage: copy 6_final.{odb,sdc,spef}, convert stock SS libs to bottom/upper,
    and scale the 5 upper SS libs by upper_scale using scale_lib.scale."""
    tt_stage_dir, ss_stock_dir, out_stage_dir = Path(tt_stage_dir), Path(ss_stock_dir), Path(out_stage_dir)
    u = float(upper_scale)
    if not (math.isfinite(u) and u > 0.0):
        raise ValueError(f"upper_scale must be finite and positive, got {upper_scale!r}")

    libs_dir = out_stage_dir / "libs"
    libs_dir.mkdir(parents=True, exist_ok=True)
    staged_hashes = {}

    for fname in ("6_final.odb", "6_final.sdc", "6_final.spef"):
        src = tt_stage_dir / fname
        if not src.is_file():
            raise FileNotFoundError(f"missing {src} in TT stage")
        dst = out_stage_dir / fname
        shutil.copyfile(src, dst)
        staged_hashes[fname] = sha256(dst)

    stock_hashes = {}
    for stock_file, stem in families:
        src = ss_stock_dir / stock_file
        if not src.is_file():
            raise FileNotFoundError(f"missing stock SS library {src}")
        got = sha256(src)
        if stock_pins is not None and stock_file in stock_pins and got != stock_pins[stock_file]:
            raise ValueError(f"{src}: SHA-256 mismatch: got {got}, expected {stock_pins[stock_file]}")
        stock_hashes[stock_file] = got
        raw_text = tierlib.read_liberty_text(src)
        hdr = tierlib.inspect_liberty_header(raw_text)
        if not (
            math.isclose(hdr["nom_temperature"], SS_NOM_TEMP_C, rel_tol=0.0, abs_tol=1e-9)
            and math.isclose(hdr["nom_voltage"], SS_NOM_VDD, rel_tol=0.0, abs_tol=1e-9)
        ):
            raise ValueError(
                f"{stock_file}: unexpected SS PVT ({hdr['nom_temperature']} C, {hdr['nom_voltage']} V); "
                f"expected ({SS_NOM_TEMP_C} C, {SS_NOM_VDD} V)"
            )
        for tier in ("bottom", "upper"):
            out_name = f"{stem}.{tier}.lib"
            converted, _ = tierlib.convert_liberty_text(raw_text, tier)
            if tier == "upper":
                converted, counts = scale_lib.scale(converted, u)
                if counts["delay"] == 0:
                    raise ValueError(f"{out_name}: scale_lib found zero delay tables")
            dst = libs_dir / out_name
            tierlib.write_text_atomic(converted, dst, overwrite=True)
            staged_hashes[f"libs/{out_name}"] = sha256(dst)

    listing = "".join(f"{staged_hashes[k]}  {k}\n" for k in sorted(staged_hashes))
    tierlib.write_text_atomic(listing, out_stage_dir / "stage_ss.sha256", overwrite=True)
    return {"stock_sha256": stock_hashes, "stage_sha256": staged_hashes}


# ---------------------------------------------------------------------------
# Stage verification, evaluators, controls, and mode runners
# ---------------------------------------------------------------------------

def verify_g1b_stage():
    """Verify G1b's pinned TT stage (reusing G4c's stage.sha256 pin)."""
    if sha256(G1B_STAGE_LIST_PATH) != G1B_STAGE_LIST_SHA:
        raise ValueError("G1b stage.sha256 does not match its pin")
    listed = {}
    for line in G1B_STAGE_LIST_PATH.read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        listed[name.lstrip("*").removeprefix("./")] = digest
    pinned_libs = sorted(n for n in listed if n.startswith("libs/") and n.endswith(".lib"))
    disk_libs = sorted(p.relative_to(G1B_TT_STAGE_DIR).as_posix() for p in (G1B_TT_STAGE_DIR / "libs").glob("*.lib"))
    if not pinned_libs or disk_libs != pinned_libs:
        raise ValueError(f"G1b stage libs on disk {disk_libs} != pinned libs {pinned_libs}")
    needed = ["6_final.odb", "6_final.sdc", "6_final.spef", *pinned_libs]
    for name in needed:
        if sha256(G1B_TT_STAGE_DIR / name) != listed[name]:
            raise ValueError(f"G1b stage file {name} does not match its pin")
    return G1B_TT_STAGE_DIR, {n: listed[n] for n in needed}


def ss_case_slug(name):
    """Filesystem-safe, collision-free slug for an SS case name."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "case"
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
    return f"t_{safe[:48]}_{digest}"


def verify_m2g_fallback_sources(m2g_archive=None, tt_tierlib_dir=None):
    """Verify M2g archive, archive members, and TT tier libs without writing to disk."""
    m2g_archive = DEFAULT_M2G_ARCHIVE if m2g_archive is None else Path(m2g_archive)
    tt_tierlib_dir = DEFAULT_TT_TIERLIB_DIR if tt_tierlib_dir is None else Path(tt_tierlib_dir)
    if sha256(m2g_archive) != M2G_ARCHIVE_SHA:
        raise ValueError(f"M2g archive {m2g_archive} SHA-256 mismatch")
    pins = {}
    with tarfile.open(m2g_archive, "r:gz") as tf:
        for fname, exp in M2G_MEMBER_SHAS.items():
            member = f"results/asap7_3D/ibex/openroad/{fname}"
            h = hashlib.sha256()
            with tf.extractfile(member) as src:
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    h.update(chunk)
            got = h.hexdigest()
            if got != exp:
                raise ValueError(f"M2g stage {fname} SHA-256 mismatch: got {got}, expected {exp}")
            pins[fname] = got
    for lib_name, exp in sorted(TT_LIB_PINS.items()):
        got = sha256(tt_tierlib_dir / lib_name)
        if got != exp:
            raise ValueError(f"M2g stage lib {lib_name} SHA-256 mismatch: got {got}, expected {exp}")
        pins[f"libs/{lib_name}"] = got
    return pins


def verify_m2g_tt_stage(m2g_g3_dir, *, out_dir=None, allow_extract=False, m2g_archive=None, tt_tierlib_dir=None):
    """Verify M2g's TT stage from runs/g3_m2g/power/stage, or extract directly from flow_results.tgz for SS mode."""
    m2g_archive = DEFAULT_M2G_ARCHIVE if m2g_archive is None else Path(m2g_archive)
    tt_tierlib_dir = DEFAULT_TT_TIERLIB_DIR if tt_tierlib_dir is None else Path(tt_tierlib_dir)
    pwr_stage = Path(m2g_g3_dir) / "power/stage"
    if not pwr_stage.is_dir():
        if not allow_extract or out_dir is None:
            raise FileNotFoundError(f"missing M2g G3 power stage {pwr_stage}; run gates/m2/m2i/run_m2i_g3.sh first")
        pwr_stage = Path(out_dir) / "stage_tt_m2g"
        (pwr_stage / "libs").mkdir(parents=True, exist_ok=True)
        if sha256(m2g_archive) != M2G_ARCHIVE_SHA:
            raise ValueError(f"M2g archive {m2g_archive} SHA-256 mismatch")
        with tarfile.open(m2g_archive, "r:gz") as tf:
            for fname in M2G_MEMBER_SHAS:
                member = f"results/asap7_3D/ibex/openroad/{fname}"
                with tf.extractfile(member) as src, open(pwr_stage / fname, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        for lib_name in sorted(TT_LIB_PINS):
            shutil.copyfile(tt_tierlib_dir / lib_name, pwr_stage / "libs" / lib_name)

    pins = {}
    for fname, exp in M2G_MEMBER_SHAS.items():
        got = sha256(pwr_stage / fname)
        if got != exp:
            raise ValueError(f"M2g stage {fname} SHA-256 mismatch: got {got}, expected {exp}")
        pins[fname] = got
    disk_libs = sorted(p.name for p in (pwr_stage / "libs").glob("*.lib"))
    if disk_libs != sorted(TT_LIB_PINS):
        raise ValueError(f"M2g stage libs {disk_libs} != expected TT libs {sorted(TT_LIB_PINS)}")
    for lib_name, exp in sorted(TT_LIB_PINS.items()):
        got = sha256(pwr_stage / "libs" / lib_name)
        if got != exp:
            raise ValueError(f"M2g stage lib {lib_name} SHA-256 mismatch: got {got}, expected {exp}")
        pins[f"libs/{lib_name}"] = got
    return pwr_stage, pins


def unit_activity(unit, manifest, vcd_dir):
    entry = manifest["vcd_units"][unit]
    vcd = Path(vcd_dir) / entry["program"] / f"w{entry['window_index']:03d}.vcd"
    if sha256(vcd) != entry["vcd_sha256"]:
        raise ValueError(f"{unit}: VCD does not match power_manifest.json")
    return si.vcd_activity(), vcd


def load_receipt(unit, g3_power_dir, node_counts):
    rec = json.loads((Path(g3_power_dir) / "results" / unit / "receipt.json").read_bytes())
    n_nodes = node_counts["BOT_VDD"] + node_counts["TOP_VDD"]
    if rec["meta"]["instance_count"] != n_nodes:
        raise ValueError(f"{unit}: receipt instance_count {rec['meta']['instance_count']} != layout nodes {n_nodes}")
    return rec


def make_tt_evaluator(
    stage_dir,
    unit,
    activity,
    vcd,
    ref_power,
    ref_vcd_pins,
    node_counts,
    calls_dir,
    runner,
    *,
    upper_derate=DEFAULT_UPPER_DERATE,
):
    """evaluate_state for coupled.coupled_loop with multiplicative upper_derate composition and per-call guards."""
    counter = {"n": 0}

    def evaluate(state, tag=None, body=None, compose=True):
        counter["n"] += 1
        d = Path(calls_dir) / (tag or f"s{counter['n']:03d}")
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        eff_state = None
        if body is None:
            eff_state = compose_state(state, upper_derate=upper_derate) if compose else state
            body_tcl = si.state_body(eff_state)
        else:
            body_tcl = body
        tcl = d / "state.tcl"
        tcl.write_text(si.render(activity, body_tcl), encoding="utf-8", newline="\n")
        text, wall, peak = runner(stage_dir, tcl, d, vcd)
        (d / "log.txt").write_text(text, encoding="utf-8", newline="\n")
        parsed = si.parse_log(text)
        ir_raw, counts = si.read_ir(d)
        for csv_path in d.glob("v_*.csv"):
            csv_path.unlink()
        issues = si.guard_issues(parsed, ref_power, ref_vcd_pins, counts, node_counts)
        if issues:
            raise GuardError(f"{unit} {d.name}: {issues}")
        return {
            "ir_raw": ir_raw,
            "timing": parsed.get("timing"),
            "composed_state": eff_state,
            "wall_s": wall,
            "peak_bytes": peak,
            "call": d.name,
            "text": text,
        }

    return evaluate


def run_timing_only_state(stage_dir, state, call_dir, runner):
    """Run one timing-only OpenSTA call (no PDNSim) and return parsed timing + cost."""
    d = Path(call_dir)
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    tcl = d / "state.tcl"
    tcl.write_text(si.render(si.vectorless_activity(), timing_only_body(state)), encoding="utf-8", newline="\n")
    text, wall, peak = runner(stage_dir, tcl, d, None)
    (d / "log.txt").write_text(text, encoding="utf-8", newline="\n")
    parsed = si.parse_log(text)
    if not parsed["end_marker"] or parsed["errors"] or "timing" not in parsed:
        raise GuardError(
            f"{d.name}: incomplete timing-only state (marker={parsed['end_marker']}, errors={parsed['errors'][:3]})"
        )
    return {
        "state": state,
        "timing": parsed["timing"],
        "power_total_W": parsed["power_total_W"],
        "wall_s": wall,
        "peak_bytes": peak,
    }


def run_anchor_check(layout, tt_stage_dir, out_dir, runner, settings_hash, *, upper_derate=DEFAULT_UPPER_DERATE):
    """Reproduce the layout's 25 C TT anchor with df_up=upper_derate (identical Tcl to m2b/m2g evaluate.py)."""
    anchor_path = Path(out_dir) / "anchor.json"
    if _done(anchor_path, settings_hash):
        doc = json.loads(anchor_path.read_bytes())
        return doc, bool(doc.get("ok"))

    composed = compose_state(
        {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0},
        upper_derate=upper_derate,
    )
    d = Path(out_dir) / "calls" / "anchor_25C"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    tcl = d / "state.tcl"
    tcl.write_text(si.render(si.vectorless_activity(), si.state_body(composed)), encoding="utf-8", newline="\n")
    text, wall, peak = runner(tt_stage_dir, tcl, d, None)
    (d / "log.txt").write_text(text, encoding="utf-8", newline="\n")
    parsed = si.parse_log(text)
    for csv_path in d.glob("v_*.csv"):
        csv_path.unlink()
    if not parsed["end_marker"] or parsed["errors"] or "timing" not in parsed:
        doc = {
            "settings_hash": settings_hash,
            "layout": layout,
            "ok": False,
            "reason": f"anchor OpenROAD call failed (marker={parsed['end_marker']}, errors={parsed['errors'][:3]})",
            "wall_s": wall,
            "peak_bytes": peak,
        }
        write_json_atomic(anchor_path, doc)
        return doc, False

    chk = check_anchor(layout, parsed["timing"]["period_min_ps"], upper_derate=upper_derate)
    doc = {
        "settings_hash": settings_hash,
        **chk,
        "state": composed,
        "timing": parsed["timing"],
        "power_total_W": parsed["power_total_W"],
        "wall_s": wall,
        "peak_bytes": peak,
    }
    write_json_atomic(anchor_path, doc)
    return doc, bool(chk["ok"])


def _linearity_call(stage_dir, node_counts, d, f, runner):
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    tcl = d / "state.tcl"
    tcl.write_text(
        si.render(si.linearity_activity(f), si.ir_body(1.0, 1.0, 1.0) + si.tier_power_body()),
        encoding="utf-8",
        newline="\n",
    )
    text, _, _ = runner(stage_dir, tcl, d, None)
    (d / "log.txt").write_text(text, encoding="utf-8", newline="\n")
    parsed = si.parse_log(text)
    ir, counts = si.read_ir(d)
    for csv_path in d.glob("v_*.csv"):
        csv_path.unlink()
    issues = [] if parsed["end_marker"] else ["missing end marker"]
    issues += [f"{len(parsed['errors'])} ERROR lines"] if parsed["errors"] else []
    issues += [] if f"CLOCK_STRETCH {f:.12g} " in text else [f"no CLOCK_STRETCH {f:g} line"]
    issues += [] if counts == node_counts else [f"voltage CSV node counts {counts} != {node_counts}"]
    if issues:
        raise GuardError(f"linearity f={f:g}: {issues}")
    return {"power": si.parse_tier_power(text), "ir": ir, "total_W": parsed["power_total_W"]}


def run_controls(ctx, out_dir, runner, settings_hash):
    """G4c design controls (C2, C3, linearity) run on the layout's own stage and CONTROL_UNIT."""
    path = Path(out_dir) / "controls.json"
    if _done(path, settings_hash):
        return json.loads(path.read_bytes())
    dp = ctx["dp"]
    node_counts = ctx["node_counts"]
    activity, vcd = unit_activity(CONTROL_UNIT, ctx["power_manifest"], ctx["vcd_dir"])
    rec = load_receipt(CONTROL_UNIT, ctx["g3_power_dir"], node_counts)
    ev = make_tt_evaluator(
        ctx["tt_stage_dir"],
        CONTROL_UNIT,
        activity,
        vcd,
        float(rec["meta"]["design_total_W"]["total"]),
        rec["meta"]["annotation"]["vcd_pins"],
        node_counts,
        Path(out_dir) / "calls" / "controls",
        runner,
        upper_derate=1.0,
    )
    one = {"df_bot": 1.0, "df_up": 1.0, "wf_hb": 1.0}
    base = ev({**one, "wf_bot": 1.0, "wf_up": 1.0}, tag="c2_base", compose=False)["ir_raw"]
    c2 = {}
    for name, wb, wu in (("bot2", 2.0, 1.0), ("up2", 1.0, 2.0), ("both2", 2.0, 2.0)):
        ir = ev({**one, "wf_bot": wb, "wf_up": wu}, tag=f"c2_{name}", compose=False)["ir_raw"]
        c2[name] = dp._c2_ratios(base, ir, {"bot": wb, "up": wu})
    c3 = si.c3_check(ev(None, tag="c3", body=si.ir_body(1.0, 1.0, 1.0) + si.c3_body())["text"])
    lin = {
        f: _linearity_call(ctx["tt_stage_dir"], node_counts, Path(out_dir) / "calls" / "controls" / f"lin_f{f:g}", f, runner)
        for f in (1.0, dp.LIN_STRETCH)
    }
    linearity = dp._linearity(lin[1.0], lin[dp.LIN_STRETCH])
    doc = {
        "settings_hash": settings_hash,
        "layout": ctx["layout"],
        "unit": CONTROL_UNIT,
        "c2": c2,
        "c2_ok": all(r["ok"] for r in c2.values()),
        "c3": c3,
        "linearity": linearity,
    }
    write_json_atomic(path, doc)
    return doc


def _bounds(evaluate, single_pass, grid):
    v = {tier: cp.V_NOM for tier in cp.TIERS}
    out = {}
    for name, key in (("uniform_up", "up_mean_K"), ("uniform_bot", "bot_mean_K")):
        t = single_pass["T"][key]
        state = cp.state_for({"bot_mean_K": t, "up_mean_K": t}, v, grid)
        res = evaluate(state, tag=name)
        out[name] = {"T_K": t, "state": res["composed_state"], "timing": res["timing"], "ir_raw": res["ir_raw"]}
    return out


def _annotate_loop_composed(loop_res, upper_derate):
    for it in loop_res["iterations"]:
        it["state"] = compose_state(it["state"], upper_derate=upper_derate)
    if loop_res["iterations"]:
        loop_res["single_pass"] = loop_res["iterations"][0]
        loop_res["final"] = loop_res["iterations"][-1]
    return loop_res


def _c_scale_check(case, r_op, dyn_raw, leak_raw, power_scale, *, tol_k=C_SCALE_TOL_K):
    """Cheap control at every S: freeze leakage at its 25 C anchor and check dT == S * (R @ (dyn_raw + leak_raw)) per tile."""
    s = validate_power_scale(power_scale)
    ones_curve = np.ones(len(case.temps_c), dtype=float)
    frozen = cp.ThermalCase(
        case.r_op,
        case.dyn,
        case.leak_w[:, 0],
        ones_curve,
        case.temps_c,
        case.t_amb,
        case._classify,
        case._leak_model,
    )
    t_frozen, status = frozen.solve({tier: cp.V_NOM for tier in cp.TIERS})
    if status != "converged" or not np.all(np.isfinite(t_frozen)):
        return {
            "ok": False,
            "max_abs_K": None,
            "tol_K": float(tol_k),
            "power_scale": s,
            "status": status,
        }
    dt_actual = np.asarray(t_frozen, dtype=float) - case.t_amb
    dt_expected = s * (
        np.asarray(r_op, dtype=float)
        @ (np.asarray(dyn_raw, dtype=float) + np.asarray(leak_raw, dtype=float))
    )
    max_abs_k = float(np.abs(dt_actual - dt_expected).max())
    ok = math.isfinite(max_abs_k) and max_abs_k <= float(tol_k)
    return {
        "ok": bool(ok),
        "max_abs_K": max_abs_k,
        "tol_K": float(tol_k),
        "power_scale": s,
        "status": status,
    }


def _c0_check(layout, case, g3_power_manifest_sha, maps_sha, margin_doc, unit, *, power_scale=DEFAULT_POWER_SCALE):
    """C0 thermal fixed-point check: G4 ref on unscaled G1b, Picard self-check on M2g and all scaled runs."""
    t, status = case.solve({tier: cp.V_NOM for tier in cp.TIERS})
    if status != "converged" or not all(math.isfinite(float(x)) for x in t):
        return {"ok": False, "max_abs_K": None, "status": status}
    stats = cp.tier_stats(t)
    s = validate_power_scale(power_scale)
    if layout == "g1b" and s == 1.0:
        ref_doc = json.loads((G1B_G4_C0_DIR / unit / "margin_n16.json").read_bytes())
        if ref_doc["power_manifest_sha256"] != g3_power_manifest_sha or ref_doc["maps_sha256"] != maps_sha:
            raise ValueError(f"{unit}: G4 C0 reference is on other power inputs")
        ref = ref_doc["ambients"][AMBIENT_NAME]["nominal"]
        mode = "g4_dry_v4_ref"
    else:
        if margin_doc is None or "nominal" not in margin_doc:
            return {"ok": False, "max_abs_K": None, "status": status, "mode": "picard_self_check"}
        ref = margin_doc["nominal"]
        mode = "picard_self_check"

    pairs = {
        "bot_peak_K": "bottom_peak_K",
        "up_peak_K": "upper_peak_K",
        "bot_mean_K": "bottom_mean_K",
        "up_mean_K": "upper_mean_K",
    }
    stat_err = max(abs(stats[k] - ref[v]) for k, v in pairs.items())
    pic_err = ref.get("newton_picard_max_abs_K")
    cert = bool(ref.get("upper_solution_certified"))
    ref_conv = ref.get("status", "converged") == "converged"
    pic_ok = pic_err is not None and math.isfinite(float(pic_err)) and float(pic_err) <= C0_TOL_K and cert
    stat_ok = math.isfinite(stat_err) and stat_err <= C0_TOL_K
    max_err = max(stat_err, float(pic_err)) if pic_err is not None and math.isfinite(float(pic_err)) else None
    return {
        "ok": bool(ref_conv and stat_ok and pic_ok),
        "max_abs_K": max_err,
        "stats_max_abs_K": stat_err,
        "newton_picard_max_abs_K": pic_err,
        "upper_solution_certified": cert,
        "status": status,
        "mode": mode,
    }


def _c5_check(arm_res, bnd):
    """Run G4c's C5 per-tier resistance-isolation check, dividing out any non-unit IR arm."""
    arm = float(arm_res["arm"])
    if arm == 1.0:
        return g4c_eval.c5_case({"arms": {"x1": arm_res}, "bounds": bnd})
    sp = arm_res["single_pass"]
    scaled_sp = {
        **sp,
        "current_scale": {t: sp["current_scale"][t] * arm for t in cp.TIERS},
    }
    return g4c_eval.c5_case({"arms": {"x1": {"single_pass": scaled_sp}}, "bounds": bnd})


def run_tt_unit(unit, ctx, out_dir, runner, settings_hash):
    """Run one sealed test window in TT mode: 25 C base (derated), G4 s_crit, C0, coupled loop, bounds + C5."""
    g4, dp, et, runaway = ctx["g4"], ctx["dp"], ctx["et"], ctx["runaway"]
    layout = ctx["layout"]
    upper_derate = ctx["upper_derate"]
    power_scale = validate_power_scale(ctx.get("power_scale", DEFAULT_POWER_SCALE))
    node_counts = ctx["node_counts"]

    activity, vcd = unit_activity(unit, ctx["power_manifest"], ctx["vcd_dir"])
    rec = load_receipt(unit, ctx["g3_power_dir"], node_counts)
    ref_power = float(rec["meta"]["design_total_W"]["total"])
    ref_vcd_pins = rec["meta"].get("annotation", {}).get("vcd_pins")
    if ref_vcd_pins is None:
        raise ValueError(f"{unit}: G3 receipt has no VCD pin count")

    dyn_raw, leak_raw, meta = g4.load_g3_unit_power(
        ctx["g3_power_dir"], unit, expected_manifest_sha=ctx["power_manifest_sha"]
    )
    dyn, leak_anchor = scale_power_maps(dyn_raw, leak_raw, power_scale)
    calls = Path(out_dir) / "calls" / unit.replace("/", "_")
    evaluate = make_tt_evaluator(
        ctx["tt_stage_dir"],
        unit,
        activity,
        vcd,
        ref_power,
        ref_vcd_pins,
        node_counts,
        calls,
        runner,
        upper_derate=upper_derate,
    )

    base_path = Path(out_dir) / "results" / unit / "base.json"
    if not _done(base_path, settings_hash):
        st = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
        res = evaluate(st, tag="base")
        anch = check_anchor(layout, res["timing"]["period_min_ps"], upper_derate=upper_derate)
        write_json_atomic(
            base_path,
            {
                "settings_hash": settings_hash,
                "layout": layout,
                "unit": unit,
                "state": res["composed_state"],
                "timing": res["timing"],
                "ir_raw": res["ir_raw"],
                "c1_anchor": anch,
                "c1_ok": bool(anch["ok"]),
                "c1_power_W": ref_power,
                "wall_s": res["wall_s"],
                "peak_bytes": res["peak_bytes"],
            },
        )

    nom_path = Path(out_dir) / "results" / unit / f"{AMBIENT_NAME}.json"
    if _done(nom_path, settings_hash):
        return

    t0 = time.monotonic()
    case = cp.ThermalCase(ctx["r_op"], dyn, leak_anchor, ctx["curve"], g4.TEMPS_C, T_AMB_K, runaway.classify, et.LeakModel)
    c_scale = _c_scale_check(case, ctx["r_op"], dyn_raw, leak_raw, power_scale)
    _, nom_status = case.solve({tier: cp.V_NOM for tier in cp.TIERS})
    margin = None
    margin_error = None
    if nom_status == "runaway":
        try:
            margin = g4.compute_mesh_margins(
                ctx["r_mat"], dyn, leak_anchor, ctx["curve"], ambients={AMBIENT_NAME: T_AMB_K}
            )[AMBIENT_NAME]
        except RuntimeError as exc:
            if "bracket" not in str(exc):
                raise
            margin_error = str(exc)
    else:
        margin = g4.compute_mesh_margins(
            ctx["r_mat"], dyn, leak_anchor, ctx["curve"], ambients={AMBIENT_NAME: T_AMB_K}
        )[AMBIENT_NAME]
    c0 = _c0_check(
        layout, case, ctx["power_manifest_sha"], meta["maps_sha256"], margin, unit, power_scale=power_scale
    )
    # coupled.current_scale normalizes by case.p0 (which already carries power_scale), so pass
    # arm = ARM * power_scale to scale PDNSim's unscaled 25 C IR consistently with current ~ power.
    ir_arm = ARM if power_scale == 1.0 else ARM * power_scale
    arm_res = _annotate_loop_composed(
        cp.coupled_loop(case, dp._tagged(evaluate, f"{AMBIENT_NAME}_x1"), ctx["grid"], arm=ir_arm),
        upper_derate,
    )
    single = arm_res["single_pass"]
    bnd = _bounds(dp._tagged(evaluate, AMBIENT_NAME), single, ctx["grid"]) if single else None
    c5 = _c5_check(arm_res, bnd) if bnd else None
    c5_ok = bool(c5 is not None and all(v["ok"] for v in c5.values()))
    s_crit = (
        {
            scope: {k: margin[scope][k] for k in ("s_lo", "s_hi", "s_star")}
            for scope in ("stack", "bottom", "upper")
        }
        if margin is not None
        else {scope: {"s_lo": None, "s_hi": None, "s_star": None} for scope in ("stack", "bottom", "upper")}
    )
    s_crit_certs = (
        margin["certificates"]
        if margin is not None
        else {"bracket_unavailable": "thermal_runaway", "reason": margin_error}
    )
    nom_doc = {
        "settings_hash": settings_hash,
        "layout": layout,
        "unit": unit,
        "ambient": AMBIENT_NAME,
        "T_amb_K": T_AMB_K,
        "upper_derate": upper_derate,
        "c0": c0,
        "c_scale": c_scale,
        "c5": c5,
        "c5_ok": c5_ok,
        "p0_W": case.p0,
        "g3_tier_totals_W": rec.get("tier_totals_W", {}),
        "s_crit": s_crit,
        "s_crit_certificates": s_crit_certs,
        "arms": {"x1": arm_res},
        "bounds": bnd,
        "wall_s": time.monotonic() - t0,
        "g3_power_meta": {"maps_sha256": meta["maps_sha256"]},
    }
    if power_scale != 1.0:
        nom_doc["power_scale"] = power_scale
    write_json_atomic(nom_path, nom_doc)


def summarize_tt(
    out_dir,
    layout,
    units,
    settings_hash,
    anchor,
    controls,
    *,
    skip_controls=False,
    failures=None,
    power_scale=DEFAULT_POWER_SCALE,
):
    """Aggregate TT results into summary.json with per-window and worst-window metrics."""
    s = validate_power_scale(power_scale)
    scaled = s != 1.0
    cases, missing = {}, []
    for unit in units:
        bp = Path(out_dir) / "results" / unit / "base.json"
        np_ = Path(out_dir) / "results" / unit / f"{AMBIENT_NAME}.json"
        bdoc = json.loads(bp.read_bytes()) if bp.is_file() else None
        ndoc = json.loads(np_.read_bytes()) if np_.is_file() else None
        if bdoc is None or bdoc.get("settings_hash") != settings_hash:
            missing.append(f"{unit}|base")
            continue
        if ndoc is None or ndoc.get("settings_hash") != settings_hash:
            missing.append(f"{unit}|{AMBIENT_NAME}")
            continue
        arm = ndoc["arms"]["x1"]
        fin = arm["final"]
        c0_rec = ndoc["c0"]
        c_scale_rec = ndoc["c_scale"]
        cases[unit] = {
            "c0_ok": bool(c0_rec["ok"]),
            "c_scale_ok": bool(c_scale_rec["ok"]),
            "c_scale_max_abs_K": c_scale_rec["max_abs_K"],
            "c1_ok": bool(bdoc["c1_ok"]),
            "c5_ok": bool(ndoc["c5_ok"]),
            "base_period_min_ps": bdoc["timing"]["period_min_ps"],
            "status": arm["status"],
            "iterations": len(arm["iterations"]),
            "out_of_grid": any(it["state"]["out_of_grid"] for it in arm["iterations"]),
            "period_min_ps": fin["timing"]["period_min_ps"] if fin else None,
            "wns_ps": fin["timing"]["wns_ps"] if fin else None,
            "tns_ps": fin["timing"]["tns_ps"] if fin else None,
            "final_T": fin["T"] if fin else None,
            "ir_avg_V": {t: fin["ir"][t]["avg_V"] for t in cp.TIERS} if fin else None,
            "ir_max_V": {
                t: {k: fin["ir"][t][k] for k in ("vdd_max_V", "vss_max_V", "max_V")} for t in cp.TIERS
            }
            if fin
            else None,
            "s_crit_stack": ndoc["s_crit"]["stack"]["s_star"],
            "s_crit_bottom": ndoc["s_crit"]["bottom"]["s_star"],
            "s_crit_upper": ndoc["s_crit"]["upper"]["s_star"],
            "g3_tier_totals_W": ndoc["g3_tier_totals_W"],
        }

    anchor_ok = bool(anchor and anchor.get("ok"))
    controls_ok = True if skip_controls else bool(
        controls is not None and controls["c2_ok"] and controls["c3"]["ok"] and controls["linearity"]["ok"]
    )
    c0_all = len(cases) == len(units) and all(c["c0_ok"] for c in cases.values())
    c_scale_all = len(cases) == len(units) and all(c["c_scale_ok"] for c in cases.values())
    c_scale_errs = [c["c_scale_max_abs_K"] for c in cases.values() if c["c_scale_max_abs_K"] is not None]
    c_scale_max_abs = max(c_scale_errs) if c_scale_errs and len(c_scale_errs) == len(cases) else None
    c1_all = len(cases) == len(units) and all(c["c1_ok"] for c in cases.values())
    c5_all = len(cases) == len(units) and all(c["c5_ok"] for c in cases.values())
    conv_all = len(cases) == len(units) and all(c["status"] == "converged" and not c["out_of_grid"] for c in cases.values())
    complete = anchor_ok and not missing and (skip_controls or controls is not None)
    valid = complete and controls_ok and c0_all and c_scale_all and c1_all and c5_all and conv_all and not failures

    worst_unit = None
    periods = [(u, c["period_min_ps"]) for u, c in cases.items() if c["period_min_ps"] is not None]
    if periods:
        worst_unit = max(periods, key=lambda kv: kv[1])[0]

    summary = {
        "gate": "M2i",
        "corner": "tt",
        "layout": layout,
        "ambient": AMBIENT_NAME,
        "T_amb_K": T_AMB_K,
        "arm": "x1",
        "settings_hash": settings_hash,
        "anchor": anchor,
        "anchor_ok": anchor_ok,
        "expected_units": len(units),
        "missing": missing,
        "controls_ok": controls_ok,
        "c0_all_ok": c0_all,
        "c_scale_all_ok": c_scale_all,
        "c_scale": {
            "ok": c_scale_all,
            "max_abs_K": c_scale_max_abs,
            "tol_K": C_SCALE_TOL_K,
        },
        "c1_all_ok": c1_all,
        "c5_all_ok": c5_all,
        "all_converged": conv_all,
        "worst_window": {"unit": worst_unit, **cases[worst_unit]} if worst_unit else None,
        "cases": cases,
        "failures": failures or {},
        "complete": complete,
        "verdict": "COMPLETE" if valid else "INVALID",
        "end_marker": "M2I_TT_COMPLETE" if valid else "M2I_INVALID",
    }
    if scaled:
        summary["power_scale"] = s
    return summary


def build_tt_context(layout, m2g_g3_dir, upper_derate, power_scale=DEFAULT_POWER_SCALE):
    """Authenticate all TT inputs (stage, G3 power manifest, n16 R operator, G92e curve, derate_tv150)."""
    power_scale = validate_power_scale(power_scale)
    g4, dp, et, runaway = _load_thermal_stack()
    if layout == "g1b":
        tt_stage_dir, stage_pins = verify_g1b_stage()
        g3_power_dir = G1B_G3_POWER_DIR
        vcd_dir = G1B_G3_VCD_DIR
        power_manifest_path = g3_power_dir / "power_manifest.json"
        power_manifest_sha = sha256(power_manifest_path)
        if power_manifest_sha != G1B_POWER_MANIFEST_SHA:
            raise ValueError("G1b G3 power_manifest.json does not match its pin")
        expected_archive_sha = G1B_ARCHIVE_SHA
    else:
        tt_stage_dir, stage_pins = verify_m2g_tt_stage(m2g_g3_dir)
        g3_power_dir = Path(m2g_g3_dir) / "power"
        vcd_dir = Path(m2g_g3_dir) / "dry/results"
        power_manifest_path = g3_power_dir / "power_manifest.json"
        if not power_manifest_path.is_file():
            raise FileNotFoundError(f"missing {power_manifest_path}; run gates/m2/m2i/run_m2i_g3.sh first")
        power_manifest_sha = sha256(power_manifest_path)
        expected_archive_sha = M2G_ARCHIVE_SHA

    power_manifest = json.loads(power_manifest_path.read_bytes())
    if power_manifest.get("orfs_image") != si.ORFS_IMAGE:
        raise ValueError("G3 power manifest ran on another ORFS image")
    if power_manifest.get("corner") != "tt":
        raise ValueError(f"G3 power manifest corner is {power_manifest.get('corner')!r}, expected 'tt'")
    if power_manifest.get("archive_sha256") != expected_archive_sha:
        raise ValueError(f"G3 power manifest archive_sha256 {power_manifest.get('archive_sha256')} != {expected_archive_sha}")
    if power_manifest.get("liberty_sha256") != TT_LIB_PINS:
        raise ValueError("G3 power manifest liberty_sha256 differs from pinned TT tier Liberties")

    pins = g4.G4_DRY_V1_OPERATOR_PINS[MESH]
    r_mat, _, op_rec = g4.load_verified_operator(
        OPS_DIR, MESH, expected_stack_sha=pins["stack_sha256"], expected_r_sha=pins["R_sha256"]
    )
    curve, _, g92e_sha = g4.load_g92e_rvt_curve(G92E)
    if sha256(DERATE_TV) != DERATE_TV_SHA:
        raise ValueError(f"{DERATE_TV.name} does not match its pin")
    grid = cp.derate_grid_from_json(json.loads(DERATE_TV.read_bytes()))

    return {
        "layout": layout,
        "upper_derate": float(upper_derate),
        "power_scale": power_scale,
        "node_counts": NODE_COUNTS[layout],
        "tt_stage_dir": tt_stage_dir,
        "g3_power_dir": g3_power_dir,
        "vcd_dir": vcd_dir,
        "power_manifest": power_manifest,
        "power_manifest_sha": power_manifest_sha,
        "r_mat": r_mat,
        "r_op": runaway.operator(r_mat),
        "curve": curve,
        "grid": grid,
        "g4": g4,
        "dp": dp,
        "et": et,
        "runaway": runaway,
        "pins": {
            "stage": stage_pins,
            "power_manifest_sha256": power_manifest_sha,
            "R_sha256": op_rec["R_sha256"],
            "stack_sha256": op_rec["stack_sha256"],
            "g92e_sha256": g92e_sha,
            "derate_tv_sha256": DERATE_TV_SHA,
            "orfs_image": si.ORFS_IMAGE,
        },
    }


def check_tt_inputs(ctx, units):
    g4 = ctx["g4"]
    out = {}
    for unit in units:
        _, vcd = unit_activity(unit, ctx["power_manifest"], ctx["vcd_dir"])
        rec = load_receipt(unit, ctx["g3_power_dir"], ctx["node_counts"])
        if rec["meta"].get("annotation", {}).get("vcd_pins") is None:
            raise ValueError(f"{unit}: G3 receipt has no VCD pin count")
        _, _, meta = g4.load_g3_unit_power(ctx["g3_power_dir"], unit, expected_manifest_sha=ctx["power_manifest_sha"])
        out[unit] = {"vcd": str(vcd), "maps_sha256": meta["maps_sha256"]}
    return out


def build_tt_settings(ctx):
    """Build deterministic TT settings dict and SHA-256 hash (includes power_scale)."""
    power_scale = validate_power_scale(ctx.get("power_scale", DEFAULT_POWER_SCALE))
    code_files = (
        Path(__file__),
        ROOT / "gates/g4c/coupled.py",
        ROOT / "gates/g4c/sta_ir.py",
        ROOT / "gates/g4c/evaluate.py",
        ROOT / "gates/g4c/dry_probe.py",
        ROOT / "gates/g4/dry_loop.py",
    )
    settings = {
        "gate": "M2i",
        "corner": "tt",
        "layout": ctx["layout"],
        "ambient": AMBIENT_NAME,
        "T_amb_K": T_AMB_K,
        "arm": ARM,
        "power_scale": power_scale,
        "upper_derate": ctx["upper_derate"],
        "anchor_expected_ps": ANCHORS_25C_PS[ctx["layout"]],
        "anchor_tol_ps": ANCHOR_TOL_PS,
        "control_unit": CONTROL_UNIT,
        "node_counts": ctx["node_counts"],
        "tol_T_K": cp.TOL_T_K,
        "tol_V": cp.TOL_V,
        "k_max": cp.K_MAX,
        "tcr_per_K": cp.TCR_PER_K,
        "v_nom": cp.V_NOM,
        "pins": ctx["pins"],
        "code_sha256": {p.name: sha256(p) for p in code_files},
    }
    settings_hash = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    return settings, settings_hash


def run_tt_mode(ctx, out_dir, units, *, runner=si.docker_runner, no_resume=False, skip_controls=False):
    """Execute TT coupled loop mode (anchor first; stop as INVALID if anchor fails)."""
    power_scale = validate_power_scale(ctx.get("power_scale", DEFAULT_POWER_SCALE))
    settings, settings_hash = build_tt_settings(ctx)
    manifest = {"settings_hash": settings_hash, "settings": settings}
    check_out_dir(out_dir, manifest, no_resume=no_resume)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out / "manifest.json", manifest)

    anchor, anchor_ok = run_anchor_check(
        ctx["layout"], ctx["tt_stage_dir"], out, runner, settings_hash, upper_derate=ctx["upper_derate"]
    )
    if not anchor_ok:
        summary = summarize_tt(
            out, ctx["layout"], units, settings_hash, anchor, None, skip_controls=skip_controls,
            failures={"anchor": anchor.get("reason") or "anchor mismatch"},
            power_scale=power_scale,
        )
        write_json_atomic(out / "summary.json", summary)
        return summary, 1

    controls, failures = None, {}
    for unit in units:
        print(f"[{time.strftime('%H:%M:%S')}] tt/{ctx['layout']} {unit}", flush=True)
        try:
            run_tt_unit(unit, ctx, out, runner, settings_hash)
        except Exception as exc:  # noqa: BLE001 -- A16: one unit failure stays scoped to that unit
            failures[unit] = f"{type(exc).__name__}: {exc}"
            print(f"  FAILED {unit}: {exc}", flush=True)
        write_json_atomic(
            out / "summary.json",
            summarize_tt(
                out, ctx["layout"], units, settings_hash, anchor, controls,
                skip_controls=skip_controls, failures=failures, power_scale=power_scale,
            ),
        )

    if not skip_controls:
        print(f"[{time.strftime('%H:%M:%S')}] tt/{ctx['layout']} controls", flush=True)
        try:
            controls = run_controls(ctx, out, runner, settings_hash)
        except Exception as exc:  # noqa: BLE001
            failures["controls"] = f"{type(exc).__name__}: {exc}"

    summary = summarize_tt(
        out, ctx["layout"], units, settings_hash, anchor, controls,
        skip_controls=skip_controls, failures=failures, power_scale=power_scale,
    )
    write_json_atomic(out / "summary.json", summary)
    return summary, (0 if summary["verdict"] == "COMPLETE" else 1)


def run_ss_mode(
    layout,
    tt_stage_dir,
    tt_stage_pins,
    out_dir,
    *,
    ss_stock_dir=DEFAULT_SS_STOCK_DIR,
    temps_json_path=None,
    upper_derate=DEFAULT_UPPER_DERATE,
    ss_temp_mode="rebased",
    runner=si.docker_runner,
    no_resume=False,
    derate_tv_path=DERATE_TV,
    derate_tv_sha=DERATE_TV_SHA,
    prepare_tt_stage=None,
):
    """Execute SS timing-only pass: TT 25 C anchor first, then SS native, SS at 25 C, and SS at supplied temps."""
    if sha256(derate_tv_path) != derate_tv_sha:
        raise ValueError(f"{Path(derate_tv_path).name} does not match its pin")
    grid = cp.derate_grid_from_json(json.loads(Path(derate_tv_path).read_bytes()))

    supplied_temps = {}
    temps_sha = None
    if temps_json_path is not None:
        temps_path = Path(temps_json_path)
        temps_sha = sha256(temps_path)
        supplied_temps = parse_temps_json(json.loads(temps_path.read_bytes()))

    state_25c = ss_state_for(25.0, 25.0, grid, temp_mode=ss_temp_mode)
    if state_25c["out_of_grid"]:
        raise ValueError("SS 25 C reference state is outside derate grid")
    supplied_states = {}
    supplied_slugs = {}
    seen_slugs = set()
    for name, pair in supplied_temps.items():
        st = ss_state_for(pair["bot_c"], pair["up_c"], grid, temp_mode=ss_temp_mode)
        if st["out_of_grid"]:
            raise ValueError(
                f"SS case {name!r} temperatures ({pair['bot_c']} C, {pair['up_c']} C) are outside derate grid "
                f"[{grid.temps_c[0]}, {grid.temps_c[-1]}] C"
            )
        slug = ss_case_slug(name)
        if slug.lower() in seen_slugs:
            raise ValueError(f"SS case slug collision for {name!r}: {slug!r}")
        seen_slugs.add(slug.lower())
        supplied_states[name] = st
        supplied_slugs[name] = slug

    out = Path(out_dir)
    # Build/verify settings before creating stage_ss or extracting fallback stage so --no-resume refuses cleanly.
    code_files = (
        Path(__file__),
        ROOT / "gates/g4c/coupled.py",
        ROOT / "gates/g4c/sta_ir.py",
        ROOT / "gates/g4/tierlib.py",
        ROOT / "gates/m2/m2g/runs/m2g-v1-r1/scale_lib.py",
    )
    settings = {
        "gate": "M2i",
        "corner": "ss",
        "layout": layout,
        "upper_scale": float(upper_derate),
        "ss_temp_mode": ss_temp_mode,
        "ss_nom_temp_c": SS_NOM_TEMP_C,
        "ss_nom_vdd": SS_NOM_VDD,
        "anchor_expected_ps": ANCHORS_25C_PS[layout],
        "anchor_tol_ps": ANCHOR_TOL_PS,
        "temps_json_sha256": temps_sha,
        "pins": {
            "tt_stage": tt_stage_pins,
            "ss_stock": {k: SS_STOCK_PINS[k] for k, _ in SS_FAMILIES},
            "derate_tv_sha256": derate_tv_sha,
            "orfs_image": si.ORFS_IMAGE,
        },
        "code_sha256": {p.name: sha256(p) for p in code_files},
    }
    settings_hash = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    manifest = {"settings_hash": settings_hash, "settings": settings}
    check_out_dir(out, manifest, no_resume=no_resume)
    out.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out / "manifest.json", manifest)

    if tt_stage_dir is None:
        if prepare_tt_stage is None:
            raise ValueError("tt_stage_dir is None and no prepare_tt_stage callback was provided")
        tt_stage_dir = prepare_tt_stage(out)

    anchor, anchor_ok = run_anchor_check(
        layout, tt_stage_dir, out, runner, settings_hash, upper_derate=upper_derate
    )
    if not anchor_ok:
        summary = {
            "gate": "M2i",
            "corner": "ss",
            "layout": layout,
            "ss_temp_mode": ss_temp_mode,
            "settings_hash": settings_hash,
            "anchor": anchor,
            "anchor_ok": False,
            "complete": False,
            "verdict": "INVALID",
            "end_marker": "M2I_INVALID",
            "reason": anchor.get("reason") or "anchor mismatch",
        }
        write_json_atomic(out / "summary.json", summary)
        return summary, 1

    ss_stage_dir = out / "stage_ss"
    ss_stage_info = build_ss_stage(tt_stage_dir, ss_stock_dir, ss_stage_dir, upper_scale=upper_derate)

    def run_case(case_key, state, slug):
        p = out / "results_ss" / f"{slug}.json"
        if _done(p, settings_hash):
            doc = json.loads(p.read_bytes())
            if doc.get("case") != case_key:
                raise ValueError(
                    f"{p}: stored case {doc.get('case')!r} does not match expected {case_key!r}"
                )
            return doc
        res = run_timing_only_state(ss_stage_dir, state, out / "calls_ss" / slug, runner)
        doc = {"settings_hash": settings_hash, "layout": layout, "case": case_key, **res}
        write_json_atomic(p, doc)
        return doc

    native_state = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0, "out_of_grid": False, "temp_mode": "native"}
    ss_native = run_case("ss_native", native_state, "ss_native")
    ss_25c = run_case("at_25C", state_25c, "at_25C")

    at_temps = {}
    for name, st in supplied_states.items():
        at_temps[name] = run_case(name, st, supplied_slugs[name])

    worst = None
    if at_temps:
        worst_k = max(at_temps, key=lambda k: at_temps[k]["timing"]["period_min_ps"])
        worst = {"case": worst_k, "period_min_ps": at_temps[worst_k]["timing"]["period_min_ps"], "state": at_temps[worst_k]["state"]}

    summary = {
        "gate": "M2i",
        "corner": "ss",
        "layout": layout,
        "ss_temp_mode": ss_temp_mode,
        "ss_pvt_note": (
            f"Stock ORFS ASAP7 RVT SS libraries are characterized at {SS_NOM_TEMP_C} C / {SS_NOM_VDD} V; "
            f"upper SS libs are scaled {upper_derate:g}x by scale_lib.py (no extra 1.10 derate). "
            f"temp_mode={ss_temp_mode!r}."
        ),
        "settings_hash": settings_hash,
        "ss_stage_sha256": ss_stage_info["stage_sha256"],
        "anchor": anchor,
        "anchor_ok": True,
        "ss_native": {"timing": ss_native["timing"], "state": ss_native["state"]},
        "at_25C": {"timing": ss_25c["timing"], "state": ss_25c["state"]},
        "at_temps": {k: {"timing": v["timing"], "state": v["state"]} for k, v in at_temps.items()},
        "worst_at_temps": worst,
        "complete": True,
        "verdict": "COMPLETE",
        "end_marker": "M2I_SS_COMPLETE",
    }
    write_json_atomic(out / "summary.json", summary)
    return summary, 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--layout", choices=LAYOUTS, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--corner", choices=CORNERS, default="tt")
    ap.add_argument("--upper-derate", type=float, default=DEFAULT_UPPER_DERATE)
    ap.add_argument(
        "--power-scale",
        type=float,
        default=None,
        help=f"scale dynamic and leakage maps in [{POWER_SCALE_MIN:g}, {POWER_SCALE_MAX:g}] (TT mode only; default 1.0)",
    )
    ap.add_argument("--m2g-g3-dir", type=Path, default=DEFAULT_M2G_G3_DIR)
    ap.add_argument("--temps-json", type=Path, default=None, help="per-tier temperatures JSON for --corner ss")
    ap.add_argument("--ss-stock-dir", type=Path, default=DEFAULT_SS_STOCK_DIR)
    ap.add_argument("--ss-temp-mode", choices=SS_TEMP_MODES, default="rebased")
    ap.add_argument("--no-resume", action="store_true", help="refuse to run if --out already exists")
    ap.add_argument("--skip-controls", action="store_true", help="skip G4c C2/C3/linearity controls in TT mode")
    ap.add_argument("--check-inputs", action="store_true", help="verify all inputs and exit without running docker")
    ap.add_argument("units", nargs="*", help="subset of the 16 sealed test windows (TT mode; default: all 16)")
    args = ap.parse_args(argv)
    if not (math.isfinite(args.upper_derate) and args.upper_derate > 0.0):
        ap.error("--upper-derate must be finite and positive")
    if args.corner == "ss" and args.power_scale is not None:
        ap.error("--power-scale is only valid with --corner tt")
    if args.power_scale is None:
        args.power_scale = DEFAULT_POWER_SCALE
    try:
        args.power_scale = validate_power_scale(args.power_scale)
    except ValueError as exc:
        ap.error(str(exc))
    if args.corner == "tt" and args.temps_json is not None:
        ap.error("--temps-json is only valid with --corner ss")
    if args.corner == "ss" and args.units:
        ap.error("positional unit arguments are only valid with --corner tt")
    if args.temps_json is not None and not args.temps_json.is_file():
        ap.error(f"--temps-json file does not exist: {args.temps_json}")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.corner == "tt":
        try:
            units = validate_units(args.units)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        ctx = build_tt_context(args.layout, args.m2g_g3_dir, args.upper_derate, power_scale=args.power_scale)
        if args.check_inputs:
            checked = check_tt_inputs(ctx, units)
            info = {"layout": args.layout, "corner": "tt", "units": len(checked), "inputs": checked}
            if args.power_scale != DEFAULT_POWER_SCALE:
                info["power_scale"] = args.power_scale
            print(json.dumps(info, indent=1))
            print("M2I_INPUTS_OK", flush=True)
            return 0
        summary, rc = run_tt_mode(
            ctx, args.out, units, no_resume=args.no_resume, skip_controls=args.skip_controls
        )
        print(json.dumps({k: summary.get(k) for k in ("verdict", "anchor_ok", "complete", "missing", "end_marker")}))
        return rc

    # --corner ss
    prepare_tt_stage = None
    if args.layout == "g1b":
        tt_stage_dir, tt_stage_pins = verify_g1b_stage()
    elif (args.m2g_g3_dir / "power/stage").is_dir() or args.check_inputs:
        tt_stage_dir, tt_stage_pins = verify_m2g_tt_stage(args.m2g_g3_dir)
    else:
        tt_stage_pins = verify_m2g_fallback_sources()
        tt_stage_dir = None

        def prepare_tt_stage(out_path):
            stage_dir, _ = verify_m2g_tt_stage(args.m2g_g3_dir, out_dir=out_path, allow_extract=True)
            return stage_dir

    if args.check_inputs:
        for stock_file, exp in SS_STOCK_PINS.items():
            got = sha256(args.ss_stock_dir / stock_file)
            if got != exp:
                raise SystemExit(f"{stock_file}: SHA-256 mismatch: got {got}, expected {exp}")
        parsed_t = parse_temps_json(json.loads(args.temps_json.read_bytes())) if args.temps_json else {}
        if parsed_t:
            if sha256(DERATE_TV) != DERATE_TV_SHA:
                raise SystemExit(f"{DERATE_TV.name} does not match its pin")
            grid = cp.derate_grid_from_json(json.loads(DERATE_TV.read_bytes()))
            for name, pair in parsed_t.items():
                if ss_state_for(pair["bot_c"], pair["up_c"], grid, temp_mode=args.ss_temp_mode)["out_of_grid"]:
                    raise SystemExit(
                        f"SS case {name!r} temperatures ({pair['bot_c']} C, {pair['up_c']} C) are outside derate grid"
                    )
        print(json.dumps({"layout": args.layout, "corner": "ss", "ss_stock_ok": True, "temps_cases": len(parsed_t)}, indent=1))
        print("M2I_INPUTS_OK", flush=True)
        return 0

    summary, rc = run_ss_mode(
        args.layout,
        tt_stage_dir,
        tt_stage_pins,
        args.out,
        ss_stock_dir=args.ss_stock_dir,
        temps_json_path=args.temps_json,
        upper_derate=args.upper_derate,
        ss_temp_mode=args.ss_temp_mode,
        runner=si.docker_runner,
        no_resume=args.no_resume,
        prepare_tt_stage=prepare_tt_stage,
    )
    print(json.dumps({k: summary.get(k) for k in ("verdict", "anchor_ok", "complete", "end_marker")}))
    return rc


if __name__ == "__main__":
    sys.exit(main())
