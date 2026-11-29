"""Measure reproducible end-to-end IFC mesh analysis latency."""

import argparse
import json
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from structura.bim.exceptions import BIMError
from structura.geometry import MeshAnalysisEngine, MeshAnalysisReport


def _positive_integer(value: str) -> int:
    """Parse a strictly positive command-line integer."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def _timed_analysis(
    engine: MeshAnalysisEngine,
    input_path: Path,
) -> tuple[float, MeshAnalysisReport]:
    """Measure one complete IFC extraction and mesh quality analysis."""
    started = time.perf_counter()
    report = engine.analyze(input_path)
    return time.perf_counter() - started, report


def build_parser() -> argparse.ArgumentParser:
    """Build the benchmark argument parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="IFC-SPF model to benchmark")
    parser.add_argument("--iterations", type=_positive_integer, default=10)
    parser.add_argument("--warmup", type=_positive_integer, default=2)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark and emit a machine-readable JSON summary."""
    args = build_parser().parse_args(argv)
    engine = MeshAnalysisEngine()
    try:
        cold_seconds, report = _timed_analysis(engine, args.input)
        for _ in range(args.warmup):
            _timed_analysis(engine, args.input)
        durations = np.asarray(
            [_timed_analysis(engine, args.input)[0] for _ in range(args.iterations)],
            dtype=np.float64,
        )
    except BIMError as error:
        parser = build_parser()
        parser.error(str(error))

    median_seconds = float(np.median(durations))
    payload = {
        "source": report.source,
        "cold_seconds": cold_seconds,
        "warmup_iterations": args.warmup,
        "measured_iterations": args.iterations,
        "latency_seconds": {
            "minimum": float(durations.min()),
            "median": median_seconds,
            "p95": float(np.percentile(durations, 95)),
            "maximum": float(durations.max()),
        },
        "throughput_triangles_per_second": (report.statistics.total_triangles / median_seconds),
        "mesh": {
            "analyzed_elements": report.statistics.analyzed_elements,
            "vertices": report.statistics.total_vertices,
            "triangles": report.statistics.total_triangles,
            "connected_components": report.statistics.total_connected_components,
        },
    }
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
