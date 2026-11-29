"""Measure reproducible end-to-end IFC-to-GLB export latency."""

import argparse
import json
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from structura.bim.exceptions import BIMError
from structura.geometry import GLBExportEngine, GLBExportReport


def _positive_integer(value: str) -> int:
    """Parse a strictly positive command-line integer."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def _timed_export(
    engine: GLBExportEngine,
    input_path: Path,
    output_path: Path,
) -> tuple[float, GLBExportReport]:
    """Measure one complete IFC extraction, GLB build, validation, and write."""
    started = time.perf_counter()
    report = engine.export(input_path, output_path)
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
    engine = GLBExportEngine()
    try:
        with tempfile.TemporaryDirectory(prefix="structura-glb-benchmark-") as temporary:
            output_path = Path(temporary) / "benchmark.glb"
            cold_seconds, report = _timed_export(engine, args.input, output_path)
            for _ in range(args.warmup):
                _timed_export(engine, args.input, output_path)
            durations = np.asarray(
                [_timed_export(engine, args.input, output_path)[0] for _ in range(args.iterations)],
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
        "artifact": {
            "bytes": report.byte_size,
            "exported_elements": report.statistics.exported_elements,
            "triangles": report.statistics.total_triangles,
            "encoded_vertices": report.statistics.encoded_vertices,
            "materials": report.statistics.materials,
        },
    }
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
