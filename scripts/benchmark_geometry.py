"""Measure end-to-end IFC geometry extraction latency."""

import argparse
import json
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from structura.bim.exceptions import BIMError
from structura.geometry import CoordinateSpace, GeometryAnalysis, GeometryEngine


def _positive_integer(value: str) -> int:
    """Parse a strictly positive command-line integer."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def _timed_extraction(
    engine: GeometryEngine,
    input_path: Path,
    coordinate_space: CoordinateSpace,
) -> tuple[float, GeometryAnalysis]:
    """Measure one complete load, validation, and geometry extraction."""
    started = time.perf_counter()
    analysis = engine.extract(input_path, coordinate_space=coordinate_space)
    return time.perf_counter() - started, analysis


def build_parser() -> argparse.ArgumentParser:
    """Build the benchmark argument parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="IFC-SPF model to benchmark")
    parser.add_argument("--iterations", type=_positive_integer, default=10)
    parser.add_argument("--warmup", type=_positive_integer, default=2)
    parser.add_argument(
        "--coordinate-space",
        choices=[space.value for space in CoordinateSpace],
        default=CoordinateSpace.WORLD.value,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark and emit a machine-readable JSON summary."""
    args = build_parser().parse_args(argv)
    engine = GeometryEngine()
    coordinate_space = CoordinateSpace(args.coordinate_space)

    try:
        cold_seconds, analysis = _timed_extraction(engine, args.input, coordinate_space)
        for _ in range(args.warmup):
            _timed_extraction(engine, args.input, coordinate_space)
        durations = np.asarray(
            [
                _timed_extraction(engine, args.input, coordinate_space)[0]
                for _ in range(args.iterations)
            ],
            dtype=np.float64,
        )
    except BIMError as error:
        parser = build_parser()
        parser.error(str(error))

    median_seconds = float(np.median(durations))
    payload = {
        "source": analysis.source,
        "coordinate_space": coordinate_space.value,
        "cold_seconds": cold_seconds,
        "warmup_iterations": args.warmup,
        "measured_iterations": args.iterations,
        "latency_seconds": {
            "minimum": float(durations.min()),
            "median": median_seconds,
            "p95": float(np.percentile(durations, 95)),
            "maximum": float(durations.max()),
        },
        "throughput_extracted_elements_per_second": (
            analysis.statistics.extracted_elements / median_seconds
        ),
        "geometry": {
            "candidate_elements": analysis.statistics.candidate_elements,
            "extracted_elements": analysis.statistics.extracted_elements,
            "vertices": analysis.statistics.total_vertices,
            "triangles": analysis.statistics.total_triangles,
        },
    }
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
