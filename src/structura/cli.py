"""Command-line interface for STRUCTURA AI."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from structura.bim import BIMEngine
from structura.bim.exceptions import BIMError
from structura.geometry import CoordinateSpace, GeometryEngine


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="structura",
        description="Analyze IFC building models with STRUCTURA AI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    analyze_parser = subparsers.add_parser(
        "analyze",
        help="validate an IFC file and extract supported BIM elements",
    )
    analyze_parser.add_argument("input", type=Path, help="path to an IFC-SPF file")
    analyze_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="optional JSON report destination; prints to stdout when omitted",
    )
    analyze_parser.add_argument(
        "--indent",
        type=int,
        choices=range(0, 9),
        default=2,
        help="JSON indentation level from 0 to 8 (default: 2)",
    )
    geometry_parser = subparsers.add_parser(
        "geometry",
        help="extract triangular geometry and IFC metadata",
    )
    geometry_parser.add_argument("input", type=Path, help="path to an IFC-SPF file")
    geometry_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="optional JSON geometry destination; prints to stdout when omitted",
    )
    geometry_parser.add_argument(
        "--coordinate-space",
        choices=[space.value for space in CoordinateSpace],
        default=CoordinateSpace.WORLD.value,
        help="vertex coordinate space (default: world)",
    )
    geometry_parser.add_argument(
        "--indent",
        type=int,
        choices=range(0, 9),
        default=2,
        help="JSON indentation level from 0 to 8 (default: 2)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    args = build_parser().parse_args(argv)

    try:
        if args.command == "geometry":
            geometry_engine = GeometryEngine()
            geometry = geometry_engine.extract(
                args.input,
                coordinate_space=CoordinateSpace(args.coordinate_space),
            )
            if args.output is not None:
                output_path = geometry_engine.export_json(
                    geometry,
                    args.output,
                    indent=args.indent,
                )
                print(f"Geometry written to {output_path}", file=sys.stderr)
            else:
                print(geometry_engine.to_json(geometry, indent=args.indent))
        else:
            bim_engine = BIMEngine()
            analysis = bim_engine.analyze(args.input)
            if args.output is not None:
                output_path = bim_engine.export_json(analysis, args.output, indent=args.indent)
                print(f"Analysis written to {output_path}", file=sys.stderr)
            else:
                print(bim_engine.to_json(analysis, indent=args.indent))
    except BIMError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
