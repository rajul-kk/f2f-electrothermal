"""M2b: scale an upper-tier Liberty's delay and check tables by one factor, as M2a's OpenSTA derate does.

    python -B gates/m2/m2b/scale_lib.py FACTOR LIB...      (rewrites each LIB in place; prints one line per file)

M2a derated upper cells with `set_timing_derate -cell_delay` and `-cell_check` (`gates/g4c/sta_ir.py`). The Liberty
equivalent: every `cell_rise`/`cell_fall` table, and every `rise_constraint`/`fall_constraint` table inside a timing
group whose timing_type is (non_seq_)setup_*, (non_seq_)hold_*, recovery_* or removal_*, is multiplied by FACTOR.
Transitions, capacitances, power and min_pulse_width tables are left as they are (pulse-width checks enter neither
setup slack nor the flow's repair_timing). A number whose scaled value equals the original (FACTOR 1, or a zero)
keeps its original text, so FACTOR 1 rewrites nothing.
"""
import re
import sys
from pathlib import Path

TABLE = re.compile(r"^\s*(cell_rise|cell_fall|rise_constraint|fall_constraint)\s*\(")
TIMING_GROUP = re.compile(r"^\s*timing\s*\(\s*\)\s*\{")
TIMING_TYPE = re.compile(r"^\s*timing_type\s*:\s*\"?(\w+)\"?\s*;")
CHECK = re.compile(r"^(non_seq_)?(setup|hold)_|^(recovery|removal)_")
QUOTED = re.compile(r'"[^"]*"')
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _scale_quoted(line, factor):
    def num(m):
        v = float(m.group())
        s = v * factor
        return m.group() if s == v else format(s, ".9g")
    return QUOTED.sub(lambda q: NUMBER.sub(num, q.group()), line)


def scale(text, factor):
    """(scaled text, {"delay": tables scaled, "check": tables scaled, "kept": constraint tables left})."""
    out, counts = [], {"delay": 0, "check": 0, "kept": 0}
    timing_type, table_scaled, in_values = None, None, False
    for line in text.splitlines(keepends=True):
        if TIMING_GROUP.match(line):
            timing_type = None
        elif m := TIMING_TYPE.match(line):
            timing_type = m.group(1)
        elif m := TABLE.match(line):
            if m.group(1).startswith("cell_"):
                table_scaled, key = True, "delay"
            else:
                if timing_type is None:
                    raise ValueError(f"{m.group(1)} table before its group's timing_type: {line.strip()}")
                table_scaled = bool(CHECK.match(timing_type))
                key = "check" if table_scaled else "kept"
            counts[key] += 1
        if table_scaled is not None and re.match(r"^\s*values\s*\(", line):
            in_values = True
        if in_values and table_scaled:
            line = _scale_quoted(line, factor)
        if in_values and ");" in line:
            in_values = False
            table_scaled = None
        out.append(line)
    return "".join(out), counts


def main(factor, paths):
    f = float(factor)
    if not f > 0:
        raise ValueError(f"factor must be positive, got {factor}")
    for p in map(Path, paths):
        text, counts = scale(p.read_bytes().decode("utf-8"), f)
        if counts["delay"] == 0:
            raise ValueError(f"{p}: no delay tables found")
        p.write_bytes(text.encode("utf-8"))
        print(f"{p.name} factor {f:g} delay {counts['delay']} check {counts['check']} kept {counts['kept']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
