"""CLI dispatcher for `python -m f2fet <command>`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .margin import run_margin
from .operator import SOLVERS, build_or_load_operator
from .perron import run_perron
from .stack_power import build_f2f_stack, build_m3d_stack, build_power_g3, build_power_g3_all, build_power_uniform
from .sweep import run_sweep


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="f2fet", description="Face-to-face electrothermal chain CLI.")
    sub = ap.add_subparsers(dest="command", required=True)

    # stack
    p_st = sub.add_parser("stack", help="Build a folded F2F stack YAML and its SHA-256.")
    p_st.add_argument("--out", type=Path, required=True, help="Output directory for stack.yaml and metadata.")
    p_st.add_argument("--n", type=int, default=16, help="Die grid cells per side (16, 32 or 64; default 16).")
    p_st.add_argument("--sublayer-factor", type=int, default=1, help="Vertical sublayer multiplier (default 1).")
    p_st.add_argument("--die-side-um", type=float, default=None, help="Square die side in um (default 52.352).")
    p_st.add_argument("--beol-thickness-scale", type=float, default=1.0, help="BEOL thickness scale (default 1.0).")
    p_st.add_argument("--beol-k", type=float, default=2.0, help="BEOL thermal conductivity W/(m K) (default 2.0).")
    p_st.add_argument("--hybrid-r", type=float, default=None, help="Hybrid bond R'' in mm^2 K/W (default 1.2).")
    p_st.add_argument(
        "--bond-metal-fraction",
        type=float,
        default=None,
        help="Cu bond metal area fraction in [0, 1] (mutually exclusive with --hybrid-r).",
    )
    p_st.add_argument("--si-thickness-scale", type=float, default=1.0, help="Silicon thickness scale (default 1.0).")
    p_st.add_argument("--tim-r-scale", type=float, default=1.0, help="TIM resistance scale (default 1.0).")
    p_st.add_argument("--lid-widths", type=int, default=3, help="Lid width in die widths (default 3).")
    p_st.add_argument("--cooler-r", type=float, default=0.5, help="Cooler thermal resistance K/W (default 0.5).")
    p_st.add_argument("--name", type=str, default=None, help="Optional stack name override.")
    p_st.add_argument("--variant", choices=("f2f", "m3d"), default="f2f",
                      help="f2f (default) or m3d: thin top film and ILD in place of the bond (docs/m3d-params.md).")
    p_st.add_argument("--miv-fraction", type=float, default=None, help="m3d only: MIV copper area fraction in the ILD.")
    p_st.add_argument("--package-root", type=Path, default=None, help="OpenTSense root with configs/ and gates/g93/.")

    # power
    p_pw = sub.add_parser("power", help="Build n x n two-tier power maps from a G3 record or uniform density.")
    p_pw.add_argument("--out", type=Path, required=True, help="Output directory for power.npz and metadata.")
    p_pw.add_argument("--n", type=int, default=16, help="Target die grid cells per side (default 16).")
    src_grp = p_pw.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--g3-dir", type=Path, help="Path to a G3 power record directory.")
    src_grp.add_argument("--uniform-density", type=float, help="Uniform total stack power density in W/mm^2.")
    p_pw.add_argument("--unit", type=str, default=None, help="G3 unit_id (e.g. matmult-int/w000 or default).")
    p_pw.add_argument("--all-units", action="store_true", help="Export all G3 VCD units via load_g3_workload_maps.")
    p_pw.add_argument("--power-source", type=str, default=None, help="Pinned G3 source (v2-ff, v3-tt, v4-tt-test).")
    p_pw.add_argument("--manifest-sha", type=str, default=None, help="Expected SHA-256 of power_manifest.json.")
    p_pw.add_argument("--corner", type=str, default="tt", help="Expected G3 corner for --all-units (default tt).")
    p_pw.add_argument("--die-side-um", type=float, default=None, help="Die side in um for uniform mode (default 52.352).")
    p_pw.add_argument("--bottom-fraction", type=float, default=0.5, help="Bottom-tier share in [0, 1] (default 0.5).")
    p_pw.add_argument("--leak-share", type=float, default=0.0, help="Leakage share in [0, 1] for uniform mode (default 0.0).")

    # operator
    p_op = sub.add_parser("operator", help="Build or load cached thermal operator R for a stack and solver.")
    p_op.add_argument("--stack", type=Path, required=True, help="Path to stack.yaml or its parent directory.")
    p_op.add_argument("--solver", choices=SOLVERS, default="pact", help="Thermal solver (default pact).")
    p_op.add_argument("--out", type=Path, default=None, help="Output directory for R.npz and receipt.json.")
    p_op.add_argument("--cache-dir", type=Path, default=None, help="Content-addressed operator cache root.")
    p_op.add_argument("--stack-sha", type=str, default=None, help="Expected SHA-256 of stack.yaml.")
    p_op.add_argument("--timeout", type=float, default=900.0, help="Solver timeout in seconds (default 900).")
    p_op.add_argument("--no-d4", action="store_true", help="Disable D4 symmetry reduction for 3D-ICE.")

    # margin
    p_mg = sub.add_parser("margin", help="Compute fixed points and certified runaway margins per ambient.")
    p_mg.add_argument("--operator", type=Path, required=True, help="Operator directory or R.npz file.")
    p_mg.add_argument("--power", type=Path, required=True, help="Power directory or power.npz file.")
    p_mg.add_argument("--leak-curve", type=Path, required=True, help="G92e result.json or {temps_C, rel_curve} JSON.")
    p_mg.add_argument("--out", type=Path, required=True, help="Output directory for margin.json and receipt.json.")
    p_mg.add_argument("--ambients", type=str, default=None, help="Comma-separated name=K pairs (default nominal=300,hot=358.15).")
    p_mg.add_argument("--rtol", type=float, default=1e-4, help="Bisection relative tolerance (default 1e-4).")
    p_mg.add_argument("--operator-sha", type=str, default=None, help="Expected SHA-256 of R.npz.")
    p_mg.add_argument("--stack-sha", type=str, default=None, help="Expected stack_sha256 in operator receipt.")
    p_mg.add_argument("--power-sha", type=str, default=None, help="Expected SHA-256 of power.npz.")
    p_mg.add_argument("--leak-curve-sha", type=str, default=None, help="Expected SHA-256 of leakage curve JSON.")

    # perron
    p_pr = sub.add_parser("perron", help="Compute left-Perron margin sensitivity via gates/g4b/dry_perron.py.")
    p_pr.add_argument("--operator", type=Path, required=True, help="Operator directory or R.npz file.")
    p_pr.add_argument("--power", type=Path, required=True, help="Power directory or power.npz file.")
    p_pr.add_argument("--leak-curve", type=Path, required=True, help="G92e result.json or 5-point curve JSON.")
    p_pr.add_argument("--out", type=Path, required=True, help="Output directory for perron.json and receipt.json.")
    p_pr.add_argument("--ambients", type=str, default=None, help="Comma-separated name=K pairs (default nominal=300,hot=358.15).")
    p_pr.add_argument("--operator-sha", type=str, default=None, help="Expected SHA-256 of R.npz.")
    p_pr.add_argument("--stack-sha", type=str, default=None, help="Expected stack_sha256 in operator receipt.")
    p_pr.add_argument("--power-sha", type=str, default=None, help="Expected SHA-256 of power.npz.")
    p_pr.add_argument("--leak-curve-sha", type=str, default=None, help="Expected SHA-256 of leakage curve JSON.")

    # sweep
    p_sw = sub.add_parser("sweep", help="Run cross product of sweep spec axes; one JSON line per cell.")
    p_sw.add_argument("--spec", type=Path, required=True, help="YAML or JSON sweep specification file.")
    p_sw.add_argument("--leak-curve", type=Path, required=True, help="G92e result.json or {temps_C, rel_curve} JSON.")
    p_sw.add_argument("--out", type=Path, required=True, help="Output directory for cells.jsonl and cell artifacts.")
    p_sw.add_argument("--cache-dir", type=Path, default=None, help="Shared operator cache root (default <out>/operator_cache).")
    p_sw.add_argument("--g3-dir", type=Path, default=None, help="G3 power record dir (when power.mode == 'g3').")
    p_sw.add_argument("--power-source", type=str, default=None, help="Pinned G3 source for power.mode == 'g3'.")
    p_sw.add_argument("--manifest-sha", type=str, default=None, help="Expected G3 manifest SHA-256.")
    p_sw.add_argument("--package-root", type=Path, default=None, help="OpenTSense root with configs/ and gates/g93/.")
    p_sw.add_argument("--spec-sha", type=str, default=None, help="Expected SHA-256 of sweep spec file.")
    p_sw.add_argument("--leak-curve-sha", type=str, default=None, help="Expected SHA-256 of leakage curve JSON.")
    p_sw.add_argument("--include-perron", action="store_true", help="Also compute left-Perron sensitivity per cell.")

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    try:
        if args.command == "stack":
            common = dict(
                n=args.n,
                sublayer_factor=args.sublayer_factor,
                die_side_um=args.die_side_um,
                beol_thickness_scale=args.beol_thickness_scale,
                beol_k=args.beol_k,
                tim_R_scale=args.tim_r_scale,
                lid_widths=args.lid_widths,
                cooler_R_K_W=args.cooler_r,
                name=args.name,
                package_root=args.package_root,
            )
            if args.variant == "m3d":
                if args.hybrid_r is not None or args.bond_metal_fraction is not None or args.si_thickness_scale != 1.0:
                    ap.error("--hybrid-r, --bond-metal-fraction and --si-thickness-scale are f2f only")
                res = build_m3d_stack(args.out, miv_fraction=args.miv_fraction or 0.0, **common)
            else:
                if args.miv_fraction is not None:
                    ap.error("--miv-fraction is m3d only")
                res = build_f2f_stack(
                    args.out,
                    hybrid_R_mm2K_W=args.hybrid_r,
                    bond_metal_fraction=args.bond_metal_fraction,
                    si_thickness_scale=args.si_thickness_scale,
                    **common,
                )
            print(json.dumps(res, indent=2))
            return 0

        if args.command == "power":
            if args.g3_dir is not None:
                if args.all_units and args.unit is not None:
                    ap.error("use either --unit or --all-units, not both")
                if not args.all_units and args.unit is None:
                    ap.error("--g3-dir requires --unit <id> or --all-units")
                if args.all_units:
                    res = build_power_g3_all(
                        args.g3_dir, args.out, n=args.n, corner=args.corner, manifest_sha=args.manifest_sha
                    )
                else:
                    res = build_power_g3(
                        args.g3_dir,
                        args.unit,
                        args.out,
                        n=args.n,
                        power_source=args.power_source,
                        manifest_sha=args.manifest_sha,
                    )
            else:
                res = build_power_uniform(
                    args.out,
                    density_W_mm2=args.uniform_density,
                    die_side_um=args.die_side_um,
                    n=args.n,
                    bottom_fraction=args.bottom_fraction,
                    leak_share=args.leak_share,
                )
            print(json.dumps(res, indent=2))
            return 0

        if args.command == "operator":
            if args.out is None and args.cache_dir is None:
                ap.error("operator requires at least one of --out or --cache-dir")
            ok, rec = build_or_load_operator(
                args.stack,
                solver=args.solver,
                out_dir=args.out,
                cache_dir=args.cache_dir,
                expected_stack_sha=args.stack_sha,
                timeout=args.timeout,
                use_d4=not args.no_d4,
            )
            print(json.dumps(rec, indent=2))
            if ok:
                return 0
            return 2 if rec.get("status") == "refused-by-budget" else 1

        if args.command == "margin":
            doc = run_margin(
                args.operator,
                args.power,
                args.leak_curve,
                args.out,
                ambients=args.ambients,
                rtol=args.rtol,
                expected_operator_sha=args.operator_sha,
                expected_stack_sha=args.stack_sha,
                expected_power_sha=args.power_sha,
                expected_leak_curve_sha=args.leak_curve_sha,
            )
            print(json.dumps(doc, indent=2))
            return 0

        if args.command == "perron":
            doc = run_perron(
                args.operator,
                args.power,
                args.leak_curve,
                args.out,
                ambients=args.ambients,
                expected_operator_sha=args.operator_sha,
                expected_stack_sha=args.stack_sha,
                expected_power_sha=args.power_sha,
                expected_leak_curve_sha=args.leak_curve_sha,
            )
            print(json.dumps(doc, indent=2))
            return 0

        if args.command == "sweep":
            rec = run_sweep(
                args.spec,
                args.leak_curve,
                args.out,
                cache_dir=args.cache_dir,
                g3_dir=args.g3_dir,
                power_source=args.power_source,
                manifest_sha=args.manifest_sha,
                package_root=args.package_root,
                expected_spec_sha=args.spec_sha,
                expected_leak_curve_sha=args.leak_curve_sha,
                include_perron=args.include_perron,
            )
            print(json.dumps(rec, indent=2))
            return 0 if rec["ok"] else 1

        ap.error(f"unknown command {args.command!r}")
    except ValueError as exc:
        print(f"f2fet error: {exc}", file=sys.stderr)
        return 2
    return 0
