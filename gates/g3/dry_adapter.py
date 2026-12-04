"""G3 dry adapter: DEF/testbench join, exact-name tier Verilog models, and Verilator smoke inputs.

No simulation is invoked here. All functions take explicit inputs/settings (L45)
and write UTF-8 artifacts atomically (L31/L42) with strict JSON (L9).
"""

import argparse
import importlib.util
import json
import re
import tarfile
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

_SPEC = importlib.util.spec_from_file_location("g3_inspect_netlist", Path(__file__).with_name("inspect_netlist.py"))
_INSPECT = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_INSPECT)

IDENTIFIER = _INSPECT.IDENTIFIER
MEMBER_ROOT = "results/asap7_3D/ibex/openroad"
REQUIRED_MEMBERS = (
    f"{MEMBER_ROOT}/6_final.v",
    f"{MEMBER_ROOT}/6_final.def",
    f"{MEMBER_ROOT}/6_final.sdc",
    f"{MEMBER_ROOT}/6_final.spef",
    f"{MEMBER_ROOT}/6_final.odb",
)
EXPECTED_RESULTS = {
    "crc32": "00000000",
    "idle": "9c2704d8",
    "matmult-int": "00000000",
    "md5sum": "00000000",
    "nsichneu": "00000000",
    "qrduino": "00000000",
    "aha-mont64": "00000000",
    "edn": "00000000",
    "huffbench": "00000000",
    "nettle-aes": "00000000",
    "nettle-sha256": "00000000",
    "picojpeg": "00000000",
    "sglib-combined": "00000000",
    "statemate": "00000000",
    "tarfind": "00000000",
    "ud": "00000000",
    "depthconv": "00000000",
    "slre": "00000000",
    "wikisort": "00000000",
    "xgboost": "00000000",
}
PROGRAM_SPLITS = {
    "crc32": "train",
    "idle": "train",
    "matmult-int": "test",
    "md5sum": "test",
    "nsichneu": "test",
    "qrduino": "test",
    "aha-mont64": "train",
    "edn": "train",
    "huffbench": "train",
    "nettle-aes": "train",
    "nettle-sha256": "train",
    "picojpeg": "train",
    "sglib-combined": "train",
    "statemate": "train",
    "tarfind": "train",
    "ud": "train",
    "depthconv": "cal",
    "slre": "cal",
    "wikisort": "cal",
    "xgboost": "cal",
}
DEFAULT_WINDOW_LEN = 1000
DEFAULT_MIN_GAP = 1

_DEF_COMP_BLOCK = re.compile(r"\bCOMPONENTS\s+(\d+)\s*;(.*?)\bEND\s+COMPONENTS\b", re.DOTALL)
_DEF_COMP_ENTRY = re.compile(r"^\s*-\s+(\S+)\s+(\S+)\b", re.MULTILINE)
_MODULE_HEADER = re.compile(rf"\s*module\s+({IDENTIFIER})\s*\(([^;]*)\)\s*;", re.DOTALL)
_MODEL_BLOCK = re.compile(rf"\bmodule\s+({IDENTIFIER})\s*\(([^;]*)\)\s*;(.*?)\bendmodule\b", re.DOTALL)
_OUTPUT_DECL = re.compile(r"\boutput\b(?:\s+(?:wire|reg))?(?:\s*\[[^\]]+\])?\s+([^;]+);")
_PORT_CONN = re.compile(rf"(?:^|,)\s*\.({IDENTIFIER})\s*\(([^()]*)\)")
_SDC_CLOCK = re.compile(r"create_clock\b[^\n]*?-period\s+([0-9]+(?:\.[0-9]+)?)\b[^\n]*?\[get_ports\s+\{?clk_i\}?\]")
_TB_CLK = re.compile(r"(always\s+#)([0-9]+(?:\.[0-9]+)?)(\s+clk\s*=\s*~clk\s*;)")
_VCD_TIMESCALE = re.compile(r"\$timescale\s+(\d+)\s*(fs|ps|ns|us|ms|s)\s*\$end", re.DOTALL)
_VCD_TIME = re.compile(r"^#(\d+)\s*$", re.MULTILINE)
_SIM_RESULT = re.compile(
    r"^RESULT\s+result=([0-9a-fA-F]+)\s+done=(\d+)\s+done_cycle=(-?\d+)\s+"
    r"start=(-?\d+)\s+stop=(-?\d+)\s+cycles=(\d+)\s*$",
    re.MULTILINE,
)
_SIM_WINDOWS = re.compile(r"^WINDOWS\s+written=(\d+)\s+requested=(\d+)\s+truncated=(\d+)\s*$", re.MULTILINE)
_SIM_MARK_START = re.compile(r"^MARK\s+start\s+cycle=(\d+)\s*$", re.MULTILINE)
_SIM_MARK_STOP = re.compile(r"^MARK\s+stop\s+cycle=(\d+)\s*$", re.MULTILINE)
_SIM_MARK_PHASE = re.compile(r"^MARK\s+phase=(\d+)\s+cycle=(\d+)\s*$", re.MULTILINE)
_SIM_ERROR = re.compile(r"(?:^%Error\b|\bERROR\b|\$fatal\b)", re.MULTILINE | re.IGNORECASE)
_UNIT_PS = {"fs": 1e-3, "ps": 1.0, "ns": 1e3, "us": 1e6, "ms": 1e9, "s": 1e12}


def sha256_bytes(data):
    return sha256(data).hexdigest()


def write_text_atomic(text, path):
    """L31/L42: write UTF-8 text with LF endings via sibling temp file and atomic replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{target.name}-", dir=target.parent) as scratch:
        staged = Path(scratch) / target.name
        with staged.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        staged.replace(target)


def write_json_atomic(obj, path):
    """L9/L31/L42: write strict UTF-8 JSON atomically."""
    write_text_atomic(json.dumps(obj, indent=2, allow_nan=False) + "\n", path)


def extract_archive_members(tgz_path, *, required_members=REQUIRED_MEMBERS, expected_hashes=None):
    """L82/L85: read required members from r1 flow_results.tgz, rejecting duplicates, gaps or hash drift."""
    required = tuple(required_members)
    if not required:
        raise ValueError("required_members must be non-empty")
    found = {}
    with tarfile.open(tgz_path, "r:*") as tf:
        for member in tf.getmembers():
            name = member.name.lstrip("./")
            if name not in required:
                continue
            if not member.isfile():
                raise ValueError(f"archive member {name!r} is not a regular file")
            if name in found:
                raise ValueError(f"duplicate archive member {name!r}")
            fh = tf.extractfile(member)
            if fh is None:
                raise ValueError(f"could not read archive member {name!r}")
            found[name] = fh.read()
    missing = sorted(set(required) - set(found))
    if missing:
        raise ValueError(f"archive missing required members: {missing}")
    hashes = {name: sha256_bytes(found[name]) for name in required}
    if expected_hashes is not None:
        for name, exp in expected_hashes.items():
            if name not in hashes:
                raise ValueError(f"expected hash names unknown member {name!r}")
            if hashes[name] != exp:
                raise ValueError(f"archive member {name!r} SHA-256 mismatch: got {hashes[name]}, expected {exp}")
    return found, hashes


def decode_def_name(raw_name):
    """Decode DEF bracket escapes (\\[ and \\]) to match flat Verilog instance names."""
    return re.sub(r"\\(\[|\])", r"\1", raw_name)


def parse_def_components(def_text):
    """Parse COMPONENTS from 6_final.def, decoding bracket escapes and checking count + uniqueness."""
    block = _DEF_COMP_BLOCK.search(def_text)
    if block is None:
        raise ValueError("DEF missing COMPONENTS section")
    declared = int(block.group(1))
    components = {}
    unescaped_count = 0
    for match in _DEF_COMP_ENTRY.finditer(block.group(2)):
        raw_name, master = match.groups()
        decoded = decode_def_name(raw_name)
        if decoded != raw_name:
            unescaped_count += 1
        if decoded in components:
            raise ValueError(f"duplicate decoded DEF component {decoded!r}")
        components[decoded] = master
    if not components or len(components) != declared:
        raise ValueError(f"DEF COMPONENTS count mismatch: declared {declared}, parsed {len(components)}")
    return components, unescaped_count


def parse_netlist_ports(netlist_text):
    """Extract unique top-level module port names from 6_final.v."""
    match = _MODULE_HEADER.match(netlist_text)
    if match is None:
        raise ValueError("netlist missing top-level module header")
    ports = [p.strip() for p in match.group(2).split(",") if p.strip()]
    if not ports or len(ports) != len(set(ports)) or any(not re.fullmatch(IDENTIFIER, p) for p in ports):
        raise ValueError("netlist has empty, duplicate or invalid module port names")
    return match.group(1), ports


def parse_testbench_dut_ports(tb_text, design_name):
    """Extract named DUT port connections from the testbench instantiation of design_name."""
    inst = re.search(rf"\b{re.escape(design_name)}\s+{IDENTIFIER}\s*\((.*?)\)\s*;", tb_text, re.DOTALL)
    if inst is None:
        raise ValueError(f"testbench does not instantiate {design_name!r}")
    ports = re.findall(rf"\.({IDENTIFIER})\s*\(", inst.group(1))
    if not ports or len(ports) != len(set(ports)):
        raise ValueError(f"testbench {design_name!r} instantiation has empty or duplicate named ports")
    return ports


def parse_sdc_clock_ps(sdc_text):
    """Extract the unique positive clock period (in ps) for clk_i from 6_final.sdc."""
    matches = _SDC_CLOCK.findall(sdc_text)
    if not matches:
        raise ValueError("SDC missing create_clock for clk_i")
    periods = sorted({float(m) for m in matches})
    if len(periods) != 1 or periods[0] <= 0:
        raise ValueError(f"SDC must declare one positive clk_i period, got {periods}")
    return periods[0]


def verify_def_tb_join(netlist_text, def_text, tb_text, sdc_text):
    """A2/L23/L40: re-derive the 6_final.v / 6_final.def / testbench / SDC join from raw texts."""
    design, netlist_instances = _INSPECT.instances(netlist_text)
    header_design, netlist_ports = parse_netlist_ports(netlist_text)
    if header_design != design:
        raise ValueError(f"netlist module name mismatch: {header_design!r} vs {design!r}")
    def_components, unescaped = parse_def_components(def_text)
    if set(netlist_instances) != set(def_components):
        only_v = sorted(set(netlist_instances) - set(def_components))[:5]
        only_d = sorted(set(def_components) - set(netlist_instances))[:5]
        raise ValueError(f"netlist/DEF instance mismatch: only_v={only_v}, only_def={only_d}")
    master_mismatches = [
        (inst, netlist_instances[inst][0], def_components[inst])
        for inst in netlist_instances
        if netlist_instances[inst][0] != def_components[inst]
    ]
    if master_mismatches:
        raise ValueError(f"netlist/DEF master mismatch on {len(master_mismatches)} instances: {master_mismatches[:3]}")

    tb_ports = parse_testbench_dut_ports(tb_text, design)
    if set(netlist_ports) != set(tb_ports):
        missing = sorted(set(netlist_ports) - set(tb_ports))
        extra = sorted(set(tb_ports) - set(netlist_ports))
        raise ValueError(f"DUT/testbench port mismatch: missing={missing}, extra={extra}")

    clock_period_ps = parse_sdc_clock_ps(sdc_text)
    return {
        "design": design,
        "instance_master_pairs_match": len(netlist_instances),
        "def_names_changed_by_bracket_unescape": unescaped,
        "port_names_match": len(netlist_ports),
        "clock_period_ps": clock_period_ps,
        "half_period_ns": clock_period_ps / 2000.0,
    }


def parse_base_models(models_text):
    """Parse exact module definitions and declared output ports from the G81b functional Verilog bundle."""
    blocks = {}
    outputs = {}
    for match in _MODEL_BLOCK.finditer(models_text):
        name = match.group(1)
        if name in blocks:
            raise ValueError(f"duplicate base model module {name!r}")
        blocks[name] = match.group(0).strip()
        port_list = [p.strip() for p in match.group(2).split(",") if p.strip()]
        body = match.group(3)
        out_pins = set()
        for decl in _OUTPUT_DECL.findall(body):
            for tok in decl.split(","):
                pin = tok.strip().split("=")[0].strip()
                if re.fullmatch(IDENTIFIER, pin):
                    out_pins.add(pin)
        # Also support ANSI-style `output [wire|reg] pin` in the header if present.
        for item in port_list:
            m_ansi = re.search(rf"\boutput\b(?:\s+(?:wire|reg))?(?:\s*\[[^\]]+\])?\s+({IDENTIFIER})\b", item)
            if m_ansi:
                out_pins.add(m_ansi.group(1))
        outputs[name] = out_pins
    if not blocks:
        raise ValueError("no Verilog module definitions found in base models")
    return blocks, outputs


def parse_netlist_pin_connections(netlist_text):
    """Parse each cell instance's master and explicit pin->net expression map from 6_final.v."""
    design = re.fullmatch(rf"\s*module\s+({IDENTIFIER})\s*\([^;]*\)\s*;(.*)\bendmodule\s*", netlist_text, re.DOTALL)
    if design is None:
        raise ValueError("expected one flat OpenROAD module")
    *statements, tail = design[2].split(";")
    if tail.strip():
        raise ValueError("unterminated statement before endmodule")
    conns = {}
    for statement in statements:
        statement = statement.strip()
        if not statement or statement.split(maxsplit=1)[0] in _INSPECT.DECLARATIONS:
            continue
        match = _INSPECT.INSTANCE.fullmatch(statement)
        if not match:
            raise ValueError(f"unsupported netlist statement: {statement[:100]!r}")
        master, raw_name, ports = match.groups()
        name = raw_name.removeprefix("\\")
        pin_map = {pin: expr.strip() for pin, expr in _PORT_CONN.findall(ports)}
        conns[name] = (master, pin_map)
    return conns


def generate_tier_models(netlist_text, base_models_text):
    """A19/A21/L40: emit exact-name tier Verilog variants from G81b base models; prove every omitted pin unconnected in 6_final.v."""
    inv = _INSPECT.inspect(netlist_text, base_models_text)
    if inv["missing_base_module_counts"]:
        raise ValueError(f"unknown base models required by netlist: {sorted(inv['missing_base_module_counts'])}")
    if inv["instances_by_tier"].get("unassigned", 0) > 0:
        raise ValueError("netlist contains untiered cell masters without _bottom/_upper suffix")
    if inv["instances_with_unknown_model_pins"]:
        raise ValueError(f"instances naming unknown base-model pins: {inv['instances_with_unknown_model_pins']}")

    base_blocks, base_outputs = parse_base_models(base_models_text)
    netlist_conns = parse_netlist_pin_connections(netlist_text)

    # Prove every omitted or explicitly empty pin is a declared output in base_models_text with no net in 6_final.v.
    proved_unconnected = {}
    unproved = {}
    for inst, (master, pin_map) in netlist_conns.items():
        _, base = _INSPECT.model_name(master)
        declared_outputs = base_outputs.get(base, set())
        omitted = list(inv["instances_with_omitted_model_pins"].get(inst, ()))
        empty_explicit = [pin for pin, expr in pin_map.items() if expr == ""]
        candidates = sorted(set(omitted) | set(empty_explicit))
        if not candidates:
            continue
        bad = []
        good = []
        for pin in candidates:
            has_no_net_in_v = pin not in pin_map or pin_map[pin] == ""
            is_declared_output = pin in declared_outputs
            if has_no_net_in_v and is_declared_output:
                good.append(pin)
            else:
                bad.append(pin)
        if bad:
            unproved[inst] = bad
        if good:
            proved_unconnected[inst] = good
    if unproved:
        raise ValueError(f"unconnected/omitted pins not proved as unconnected outputs in 6_final.v: {unproved}")

    aliases = inv["required_tier_aliases"]
    if not aliases:
        raise ValueError("netlist requires no tier-suffixed models")

    generated = []
    for tier_master in sorted(aliases):
        base_name = aliases[tier_master]
        if base_name not in base_blocks:
            raise ValueError(f"base model block {base_name!r} missing for {tier_master!r}")
        src_block = base_blocks[base_name]
        renamed, n_sub = re.subn(rf"^(\s*module\s+){re.escape(base_name)}\b", rf"\g<1>{tier_master}", src_block, count=1)
        if n_sub != 1:
            raise ValueError(f"failed to rename module header for {tier_master!r}")
        generated.append(renamed)

    tier_text = "\n\n".join(generated) + "\n"
    # Verify generated tier bundle parses cleanly and resolves every exact netlist master.
    check_inv = _INSPECT.inspect(netlist_text, tier_text)
    if check_inv["missing_exact_module_counts"] or check_inv["instances_with_unknown_model_pins"]:
        raise ValueError("generated tier models failed self-check against netlist")

    report = {
        "generated_tier_modules": len(generated),
        "distinct_base_modules_used": len(set(aliases.values())),
        "instances_by_tier": inv["instances_by_tier"],
        "split_buffer_instances_by_tier": inv["split_buffer_instances_by_tier"],
        "omitted_pin_instances": len(proved_unconnected),
        "proved_unconnected_output_pins": sorted({p for ps in proved_unconnected.values() for p in ps}),
        "omitted_pin_evidence_source": "6_final.v (no net on pin) + base_models.v (declared output port)",
        "tier_models_sha256": sha256_bytes(tier_text.encode("utf-8")),
    }
    return tier_text, report


def build_testbench_for_clock(tb_text, clock_period_ps, *, omit_regions=True):
    """Patch half-period from r1 SDC (in ns) and optionally omit regions.vh while keeping markers/MMIO."""
    if clock_period_ps <= 0:
        raise ValueError(f"clock_period_ps must be positive, got {clock_period_ps}")
    half_ns = clock_period_ps / 2000.0
    half_str = f"{half_ns:g}"
    patched, n_clk = _TB_CLK.subn(rf"\g<1>{half_str}\g<3>", tb_text, count=1)
    if n_clk != 1:
        raise ValueError("testbench missing `always #<half> clk = ~clk;` clock generator")
    if omit_regions:
        patched = re.sub(r'(?m)^`include\s+"regions\.vh"\s*\r?\n?', "", patched)
    return patched


def validate_window_schedule(
    windows,
    *,
    window_len=DEFAULT_WINDOW_LEN,
    min_gap=DEFAULT_MIN_GAP,
    start_bound=None,
    end_bound=None,
):
    """L29/L40/L62: verify non-empty sorted window starts with >= min_gap cycles between consecutive windows."""
    if window_len <= 0 or min_gap < 1:
        raise ValueError(f"window_len must be > 0 and min_gap >= 1, got {window_len}, {min_gap}")
    starts = list(windows)
    if not starts or any(type(w) is not int or w < 0 for w in starts):
        raise ValueError("window schedule must be a non-empty list of nonnegative integer cycle starts")
    if starts != sorted(starts):
        raise ValueError("window schedule must be strictly increasing")
    for prev, nxt in pairwise(starts):
        gap = nxt - (prev + window_len)
        if gap < min_gap:
            raise ValueError(f"windows {prev} and {nxt} have gap {gap} < required min_gap {min_gap}")
    if start_bound is not None and starts[0] < start_bound:
        raise ValueError(f"first window {starts[0]} starts before start_bound {start_bound}")
    if end_bound is not None and starts[-1] + window_len > end_bound:
        raise ValueError(f"last window end {starts[-1] + window_len} exceeds end_bound {end_bound}")
    return starts


def schedule_crc32_windows(start_cycle, stop_cycle, *, count=4, window_len=DEFAULT_WINDOW_LEN, min_gap=DEFAULT_MIN_GAP):
    """Place `count` disjoint windows across [start_cycle, stop_cycle] with >= min_gap cycles between them."""
    if count <= 0 or stop_cycle <= start_cycle:
        raise ValueError("invalid crc32 count or marker interval")
    span = stop_cycle - start_cycle
    min_span = count * window_len + (count - 1) * min_gap
    if span < min_span:
        raise ValueError(f"crc32 span {span} too short for {count} windows of {window_len} with gap >= {min_gap}")
    stride = span / count
    starts = [int(start_cycle + (i + 0.5) * stride - window_len / 2) for i in range(count)]
    # Clamp first/last inside [start_cycle, stop_cycle - window_len].
    starts[0] = max(starts[0], start_cycle)
    starts[-1] = min(starts[-1], stop_cycle - window_len)
    return validate_window_schedule(
        starts, window_len=window_len, min_gap=min_gap, start_bound=start_cycle, end_bound=stop_cycle
    )


def schedule_idle_windows(phase_markers, *, per_phase=2, window_len=DEFAULT_WINDOW_LEN, min_gap=DEFAULT_MIN_GAP):
    """Place `per_phase` windows wholly inside compute phases (even) and sleep phases (odd) with >= min_gap."""
    markers = list(phase_markers)
    if len(markers) < 3 or markers != sorted(markers) or any(type(m) is not int or m < 0 for m in markers):
        raise ValueError("idle phase_markers must be a strictly increasing list of >= 3 cycle integers")
    intervals = list(pairwise(markers))
    compute_phases = [(a, b) for idx, (a, b) in enumerate(intervals) if idx % 2 == 0 and (b - a) >= window_len + 2 * min_gap]
    sleep_phases = [(a, b) for idx, (a, b) in enumerate(intervals) if idx % 2 == 1 and (b - a) >= window_len + 2 * min_gap]
    if len(compute_phases) < per_phase or len(sleep_phases) < per_phase:
        raise ValueError(
            f"insufficient interior idle phases for {per_phase} windows each: "
            f"compute={len(compute_phases)}, sleep={len(sleep_phases)}"
        )

    def pick(phases):
        chosen = [phases[int((i + 0.5) * len(phases) / per_phase)] for i in range(per_phase)]
        return [a + (b - a - window_len) // 2 for a, b in chosen]

    compute_w = pick(compute_phases)
    sleep_w = pick(sleep_phases)
    all_w = validate_window_schedule(
        sorted(compute_w + sleep_w),
        window_len=window_len,
        min_gap=min_gap,
        start_bound=markers[0],
        end_bound=markers[-1],
    )
    return {"compute": compute_w, "sleep": sleep_w, "all": all_w}


def expected_vcd_window_ticks(start_cycle, window_len, clock_period_ps, tick_ps):
    """Compute exact VCD start/end ticks for harness cycle N at N * period - half_period."""
    if clock_period_ps <= 0 or tick_ps <= 0 or window_len <= 0 or start_cycle < 1:
        raise ValueError("clock_period_ps, tick_ps, window_len must be positive and start_cycle >= 1")
    half_period_ps = clock_period_ps / 2.0
    exp_start = round((start_cycle * clock_period_ps - half_period_ps) / tick_ps)
    exp_end = round(((start_cycle + window_len) * clock_period_ps - half_period_ps) / tick_ps)
    return exp_start, exp_end


def load_verified_window_bounds(plan_dir, program, window_index, plan_sha256):
    """L85: authenticate dry_plan.json against the caller's pinned hash, then its windows file; resolve bounds.

    The plan's own windows_sha256 authenticates the windows file only once the plan bytes are pinned outside it.
    """
    plan_dir = Path(plan_dir)
    plan_bytes = (plan_dir / "dry_plan.json").read_bytes()
    if sha256_bytes(plan_bytes) != plan_sha256:
        raise ValueError(f"dry_plan.json SHA-256 mismatch: got {sha256_bytes(plan_bytes)}, expected {plan_sha256}")
    plan_doc = json.loads(plan_bytes)
    programs = plan_doc.get("programs", {})
    if program not in programs:
        raise ValueError(f"program {program!r} not in dry_plan.json")
    prog = programs[program]
    windows_path = plan_dir / prog["windows_file"]
    windows_bytes = windows_path.read_bytes()
    actual_sha = sha256_bytes(windows_bytes)
    if actual_sha != prog["windows_sha256"]:
        raise ValueError(f"{windows_path.name} SHA-256 mismatch: got {actual_sha}, expected {prog['windows_sha256']}")
    file_windows = [int(line.strip()) for line in windows_bytes.decode("utf-8").splitlines() if line.strip()]
    if file_windows != prog["windows"]:
        raise ValueError(f"{windows_path.name} contents disagree with dry_plan.json windows list")
    window_len = plan_doc["window_len_cycles"]
    min_gap = plan_doc["min_gap_cycles"]
    clock_period_ps = plan_doc["clock_period_ps"]
    validate_window_schedule(file_windows, window_len=window_len, min_gap=min_gap)
    if type(window_index) is not int or not (0 <= window_index < len(file_windows)):
        raise ValueError(f"window_index {window_index!r} out of range for {len(file_windows)} scheduled windows")
    return file_windows[window_index], window_len, clock_period_ps, actual_sha


def check_vcd_timestamps(vcd_text, plan_dir, program, window_index, plan_sha256):
    """L6/A9/L62/L72/L85: bind VCD $timescale and exact start/end ticks (N*T - T/2) to the hash-verified schedule."""
    start_cycle, window_len, clock_period_ps, windows_sha = load_verified_window_bounds(
        plan_dir, program, window_index, plan_sha256
    )
    ts_match = _VCD_TIMESCALE.search(vcd_text)
    if ts_match is None:
        raise ValueError("VCD missing $timescale declaration")
    tick_ps = int(ts_match.group(1)) * _UNIT_PS[ts_match.group(2)]
    raw_times = [int(t) for t in _VCD_TIME.findall(vcd_text)]
    if not raw_times:
        raise ValueError("VCD contains no timestamps")
    if any(b < a for a, b in pairwise(raw_times)):
        raise ValueError("VCD timestamps are not monotonic")
    exp_start, exp_end = expected_vcd_window_ticks(start_cycle, window_len, clock_period_ps, tick_ps)
    if raw_times[0] != exp_start:
        raise ValueError(f"VCD start timestamp {raw_times[0]} differs from expected {exp_start} (late-open check)")
    if raw_times[-1] != exp_end:
        raise ValueError(f"VCD end timestamp {raw_times[-1]} differs from expected {exp_end} (truncation/overrun check)")
    return {
        "program": program,
        "window_index": window_index,
        "start_cycle": start_cycle,
        "window_len": window_len,
        "clock_period_ps": clock_period_ps,
        "windows_sha256": windows_sha,
        "tick_ps": tick_ps,
        "expected_start_tick": exp_start,
        "expected_end_tick": exp_end,
        "observed_start_tick": raw_times[0],
        "observed_end_tick": raw_times[-1],
        "timestamp_count": len(raw_times),
    }


def check_sim_log(log_text, program, expected_result_hex, expected_windows):
    """L52/L67/L72: require RESULT done=1 + checksum, WINDOWS written==requested and truncated=0, and program markers."""
    if type(expected_windows) is not int or expected_windows < 0:
        raise ValueError(f"expected_windows must be a nonnegative int, got {expected_windows!r}")
    if _SIM_ERROR.search(log_text):
        raise ValueError("simulation log contains an error marker")
    matches = _SIM_RESULT.findall(log_text)
    if len(matches) != 1:
        raise ValueError(f"expected exactly one RESULT line, found {len(matches)}")
    res_hex, done, done_cyc, start_cyc, stop_cyc, cycles = matches[0]
    if int(done) != 1:
        raise ValueError(f"simulation did not complete (done={done})")
    if res_hex.lower() != expected_result_hex.lower():
        raise ValueError(f"checksum mismatch: got {res_hex}, expected {expected_result_hex}")

    win_matches = _SIM_WINDOWS.findall(log_text)
    if len(win_matches) != 1:
        raise ValueError(f"expected exactly one WINDOWS completion marker, found {len(win_matches)}")
    written, requested, truncated = (int(v) for v in win_matches[0])
    if truncated != 0 or requested != expected_windows or written != expected_windows:
        raise ValueError(
            f"incomplete WINDOWS completion marker: written={written} requested={requested} "
            f"truncated={truncated} (expected {expected_windows} complete)"
        )

    out = {
        "program": program,
        "result": res_hex.lower(),
        "done": 1,
        "done_cycle": int(done_cyc),
        "start_cycle": int(start_cyc),
        "stop_cycle": int(stop_cyc),
        "cycles": int(cycles),
        "windows_written": written,
        "windows_requested": requested,
        "windows_truncated": truncated,
    }
    if program == "idle":
        phases = [(int(p), int(c)) for p, c in _SIM_MARK_PHASE.findall(log_text)]
        phase_cycles = [c for _, c in phases]
        if len(phases) < 3 or any(b <= a for a, b in pairwise(phase_cycles)):
            raise ValueError(f"idle requires >= 3 strictly increasing MARK phase lines, found {len(phases)}")
        out["phase_markers"] = phases
    elif program in EXPECTED_RESULTS:
        starts = [int(v) for v in _SIM_MARK_START.findall(log_text)]
        stops = [int(v) for v in _SIM_MARK_STOP.findall(log_text)]
        if len(starts) != 1 or len(stops) != 1:
            raise ValueError(f"{program} requires one MARK start and one MARK stop, found {len(starts)} and {len(stops)}")
        if starts[0] != int(start_cyc) or stops[0] != int(stop_cyc) or not (0 <= starts[0] < stops[0]):
            raise ValueError(f"{program} MARK start/stop ({starts[0]}, {stops[0]}) disagree with RESULT ({start_cyc}, {stop_cyc})")
        out["start_marker_cycle"] = starts[0]
        out["stop_marker_cycle"] = stops[0]
    else:
        raise ValueError(f"unsupported G3 dry program {program!r}")
    return out


def build_dry_smoke_inputs(
    out_dir,
    *,
    netlist_text,
    def_text,
    tb_text,
    sdc_text,
    base_models_text,
    crc32_span=None,
    idle_phase_markers=None,
    program_spans=None,
    member_hashes=None,
    window_len=DEFAULT_WINDOW_LEN,
    min_gap=DEFAULT_MIN_GAP,
    omit_regions=True,
):
    """Build and hash all G3 Verilator simulation inputs without invoking any simulator."""
    out = Path(out_dir)
    plan_path = out / "dry_plan.json"
    if plan_path.exists():
        raise FileExistsError(f"G3 dry plan already exists: {plan_path}")

    if program_spans is None:
        if crc32_span is None or idle_phase_markers is None:
            raise ValueError("pass either program_spans or both crc32_span and idle_phase_markers")
        spans = {"crc32": crc32_span, "idle": idle_phase_markers}
    else:
        spans = dict(program_spans)
        if not spans or any(p not in EXPECTED_RESULTS for p in spans):
            raise ValueError(f"program_spans must be a non-empty subset of {sorted(EXPECTED_RESULTS)}")

    join_report = verify_def_tb_join(netlist_text, def_text, tb_text, sdc_text)
    tier_text, model_report = generate_tier_models(netlist_text, base_models_text)
    patched_tb = build_testbench_for_clock(tb_text, join_report["clock_period_ps"], omit_regions=omit_regions)

    write_text_atomic(tier_text, out / "tier_models.v")
    write_text_atomic(patched_tb, out / "ibex_tb_g3.v")

    programs_doc = {}
    for prog, markers in spans.items():
        win_file = f"windows_{prog}.txt"
        if prog == "idle":
            idle_w = schedule_idle_windows(markers, window_len=window_len, min_gap=min_gap)
            win_txt = "\n".join(map(str, idle_w["all"])) + "\n"
            write_text_atomic(win_txt, out / win_file)
            programs_doc[prog] = {
                "split": PROGRAM_SPLITS[prog],
                "expected_result": EXPECTED_RESULTS[prog],
                "compute_windows": idle_w["compute"],
                "sleep_windows": idle_w["sleep"],
                "windows": idle_w["all"],
                "windows_file": win_file,
                "windows_sha256": sha256_bytes(win_txt.encode("utf-8")),
            }
        else:
            win = schedule_crc32_windows(*markers, window_len=window_len, min_gap=min_gap)
            win_txt = "\n".join(map(str, win)) + "\n"
            write_text_atomic(win_txt, out / win_file)
            programs_doc[prog] = {
                "split": PROGRAM_SPLITS[prog],
                "expected_result": EXPECTED_RESULTS[prog],
                "windows": win,
                "windows_file": win_file,
                "windows_sha256": sha256_bytes(win_txt.encode("utf-8")),
            }

    doc = {
        "join": join_report,
        "models": model_report,
        "clock_period_ps": join_report["clock_period_ps"],
        "window_len_cycles": window_len,
        "min_gap_cycles": min_gap,
        "programs": programs_doc,
        "artifacts": {
            "tier_models_file": "tier_models.v",
            "tier_models_sha256": model_report["tier_models_sha256"],
            "testbench_file": "ibex_tb_g3.v",
            "testbench_sha256": sha256_bytes(patched_tb.encode("utf-8")),
        },
        "archive_members_sha256": member_hashes or {},
    }
    write_json_atomic(doc, plan_path)
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tgz", type=Path, help="r1 flow_results.tgz archive")
    ap.add_argument("tb", type=Path, help="G81b testbench Verilog file")
    ap.add_argument("base_models", type=Path, help="G81b functional base models.v bundle")
    ap.add_argument("out", type=Path, help="new output directory for G3 dry-smoke inputs")
    ap.add_argument("--crc32-span", type=int, nargs=2, required=True, metavar=("START", "STOP"))
    ap.add_argument("--idle-markers", type=int, nargs="+", required=True)
    args = ap.parse_args(argv)
    members, member_hashes = extract_archive_members(args.tgz)
    build_dry_smoke_inputs(
        args.out,
        netlist_text=members[f"{MEMBER_ROOT}/6_final.v"].decode("utf-8"),
        def_text=members[f"{MEMBER_ROOT}/6_final.def"].decode("utf-8"),
        tb_text=args.tb.read_text(encoding="utf-8"),
        sdc_text=members[f"{MEMBER_ROOT}/6_final.sdc"].decode("utf-8"),
        base_models_text=args.base_models.read_text(encoding="utf-8"),
        crc32_span=tuple(args.crc32_span),
        idle_phase_markers=args.idle_markers,
        member_hashes=member_hashes,
    )


if __name__ == "__main__":
    main()
