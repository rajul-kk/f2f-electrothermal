"""CLI parser tests for o3dt rack, etm, and gs3d extension subcommands."""
from pathlib import Path

from o3dt import cli


def test_extension_subcommands_parse_and_resolve():
    ap = cli.parser()
    a_rack = ap.parse_args(["rack", "out/rack.json", "--version", "v3"])
    assert a_rack.cmd == "rack" and a_rack.version == "v3" and a_rack.out == Path("out/rack.json")
    a_etm = ap.parse_args(["etm", "out/etm.json", "--version", "v3"])
    assert a_etm.cmd == "etm" and a_etm.version == "v3"
    a_gs = ap.parse_args(["gs3d", "out/gs3d.json", "--version", "v2", "--synth-json", "syn.json"])
    assert a_gs.cmd == "gs3d" and a_gs.version == "v2" and a_gs.synth_json == Path("syn.json")
    a_geom = ap.parse_args(["geom", "out/geom.json"])
    assert a_geom.cmd == "geom" and a_geom.out == Path("out/geom.json")
