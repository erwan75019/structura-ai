"""Command-line interface for STRUCTURA AI."""

import argparse
import sys
from collections.abc import Sequence
from math import isfinite
from pathlib import Path

from structura.bim import BIMEngine
from structura.bim.exceptions import BIMError
from structura.geometry import (
    CoordinateSpace,
    GeometryEngine,
    GLBExportEngine,
    MeshAnalysisEngine,
    MeshTolerance,
)
from structura.vision import DatasetPipeline, SplitPolicy
from structura.vision.exceptions import VisionError


def _positive_int(value: str) -> int:
    """Parse a strictly positive CLI integer."""
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return parsed


def _positive_float(value: str) -> float:
    """Parse a finite strictly positive CLI float."""
    parsed = float(value)
    if not isfinite(parsed) or parsed <= 0.0:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return parsed


def _non_negative_float(value: str) -> float:
    """Parse a finite non-negative CLI float."""
    parsed = float(value)
    if not isfinite(parsed) or parsed < 0.0:
        raise argparse.ArgumentTypeError("value must be greater than or equal to zero")
    return parsed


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
    glb_parser = subparsers.add_parser(
        "glb",
        help="export IFC geometry as binary glTF",
    )
    glb_subparsers = glb_parser.add_subparsers(dest="glb_command", required=True)
    glb_export_parser = glb_subparsers.add_parser(
        "export",
        help="write a deterministic, metadata-rich GLB artifact",
    )
    glb_export_parser.add_argument("input", type=Path, help="path to an IFC-SPF file")
    glb_export_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="destination .glb file",
    )
    mesh_parser = subparsers.add_parser(
        "mesh",
        help="inspect triangular mesh metrics and topology",
    )
    mesh_subparsers = mesh_parser.add_subparsers(dest="mesh_command", required=True)
    mesh_analyze_parser = mesh_subparsers.add_parser(
        "analyze",
        help="generate per-element and global mesh quality reports",
    )
    mesh_analyze_parser.add_argument("input", type=Path, help="path to an IFC-SPF file")
    mesh_analyze_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="optional JSON mesh report destination; prints to stdout when omitted",
    )
    mesh_analyze_parser.add_argument(
        "--absolute-tolerance",
        type=_positive_float,
        default=1.0e-9,
        help="absolute length tolerance in metres (default: 1e-9)",
    )
    mesh_analyze_parser.add_argument(
        "--relative-tolerance",
        type=_non_negative_float,
        default=1.0e-9,
        help="extent-relative tolerance (default: 1e-9)",
    )
    mesh_analyze_parser.add_argument(
        "--indent",
        type=int,
        choices=range(0, 9),
        default=2,
        help="JSON indentation level from 0 to 8 (default: 2)",
    )
    dataset_parser = subparsers.add_parser(
        "dataset",
        help="prepare licensed construction-image dataset snapshots",
    )
    dataset_subparsers = dataset_parser.add_subparsers(dest="dataset_command", required=True)
    dataset_prepare_parser = dataset_subparsers.add_parser(
        "prepare",
        help="verify, extract, hash, split, and report a catalog-pinned dataset",
    )
    dataset_prepare_parser.add_argument("catalog", type=Path, help="versioned dataset catalog JSON")
    dataset_prepare_parser.add_argument(
        "--workspace",
        type=Path,
        required=True,
        help="local destination for source bytes and generated manifests",
    )
    dataset_prepare_parser.add_argument(
        "--archive",
        type=Path,
        help="optional local archive; downloads the catalog URL when omitted",
    )
    dataset_prepare_parser.add_argument(
        "--train-ratio",
        type=_positive_float,
        default=0.7,
        help="training group probability (default: 0.7)",
    )
    dataset_prepare_parser.add_argument(
        "--validation-ratio",
        type=_positive_float,
        default=0.15,
        help="validation group probability (default: 0.15)",
    )
    dataset_prepare_parser.add_argument(
        "--test-ratio",
        type=_positive_float,
        default=0.15,
        help="test group probability (default: 0.15)",
    )
    dataset_prepare_parser.add_argument(
        "--seed",
        type=int,
        default=20261130,
        help="deterministic split seed (default: 20261130)",
    )
    vision_parser = subparsers.add_parser(
        "vision",
        help="train and evaluate construction-image baselines",
    )
    vision_subparsers = vision_parser.add_subparsers(dest="vision_command", required=True)
    classifier_parser = vision_subparsers.add_parser(
        "classifier",
        help="patch-level crack classifier operations",
    )
    classifier_subparsers = classifier_parser.add_subparsers(
        dest="classifier_command", required=True
    )
    classifier_train_parser = classifier_subparsers.add_parser(
        "train",
        help="derive leakage-safe patches and compare handcrafted and CNN baselines",
    )
    classifier_train_parser.add_argument(
        "workspace", type=Path, help="prepared dataset workspace from 'dataset prepare'"
    )
    classifier_train_parser.add_argument(
        "--output", type=Path, required=True, help="directory for model and evaluation artifacts"
    )
    classifier_train_parser.add_argument("--patch-size", type=_positive_int, default=256)
    classifier_train_parser.add_argument("--input-size", type=_positive_int, default=96)
    classifier_train_parser.add_argument("--min-foreground-pixels", type=_positive_int, default=64)
    classifier_train_parser.add_argument(
        "--training-samples-per-class", type=_positive_int, default=4
    )
    classifier_train_parser.add_argument("--epochs", type=_positive_int, default=12)
    classifier_train_parser.add_argument("--batch-size", type=_positive_int, default=64)
    classifier_train_parser.add_argument("--learning-rate", type=_positive_float, default=1.0e-3)
    classifier_train_parser.add_argument("--weight-decay", type=_non_negative_float, default=1.0e-4)
    classifier_train_parser.add_argument("--seed", type=int, default=20261130)
    classifier_train_parser.add_argument(
        "--device", choices=("auto", "cpu", "mps", "cuda"), default="auto"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    args = build_parser().parse_args(argv)

    try:
        if args.command == "vision":
            from structura.vision.classifier import CrackClassificationEngine
            from structura.vision.cnn import TrainingConfig
            from structura.vision.patches import PatchConfig

            run = CrackClassificationEngine().run(
                args.workspace,
                args.output,
                patch_config=PatchConfig(
                    patch_size=args.patch_size,
                    output_size=args.input_size,
                    min_foreground_pixels=args.min_foreground_pixels,
                    training_samples_per_class=args.training_samples_per_class,
                    seed=args.seed,
                ),
                training_config=TrainingConfig(
                    epochs=args.epochs,
                    batch_size=args.batch_size,
                    learning_rate=args.learning_rate,
                    weight_decay=args.weight_decay,
                    seed=args.seed,
                    device=args.device,
                ),
            )
            print(f"Classifier report written to {run.report_path}", file=sys.stderr)
        elif args.command == "dataset":
            dataset_pipeline = DatasetPipeline(
                split_policy=SplitPolicy(
                    train=args.train_ratio,
                    validation=args.validation_ratio,
                    test=args.test_ratio,
                    seed=args.seed,
                )
            )
            dataset_pipeline.prepare(
                args.catalog,
                args.workspace,
                archive_path=args.archive,
            )
            print(
                f"Dataset report written to {args.workspace / 'dataset-report.json'}",
                file=sys.stderr,
            )
        elif args.command == "mesh":
            mesh_engine = MeshAnalysisEngine(
                tolerance=MeshTolerance(
                    absolute_m=args.absolute_tolerance,
                    relative=args.relative_tolerance,
                )
            )
            mesh_report = mesh_engine.analyze(args.input)
            if args.output is not None:
                output_path = mesh_engine.export_json(
                    mesh_report,
                    args.output,
                    indent=args.indent,
                )
                print(f"Mesh analysis written to {output_path}", file=sys.stderr)
            else:
                print(mesh_engine.to_json(mesh_report, indent=args.indent))
        elif args.command == "glb":
            report = GLBExportEngine().export(args.input, args.output)
            print(f"GLB written to {report.output_path}", file=sys.stderr)
        elif args.command == "geometry":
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
    except (BIMError, VisionError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
