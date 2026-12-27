"""Unit tests for gates/rq9/wall_kt.py."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wall_kt


def test_parse_cases():
    assert wall_kt.parse_cases(["4:fs", "5:bs50_71@1"]) == [(4, "fs", None), (5, "bs50_71", 1.0)]


def test_unknown_variant_raises(tmp_path):
    with pytest.raises(ValueError, match="unknown variant"):
        wall_kt.build_case_stack(tmp_path, 4, "bad")
