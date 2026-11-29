"""Measure reproducible end-to-end IFC mesh analysis latency."""

import argparse
import json
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from structura.bim.exceptions import BIMError
from structura.geometry import (
    MeshAnalysisEngine,
    MeshAnalysisReport,
    MeshAnalyzer,
    MeshQualityMetrics,
)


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


def _fragmented_mesh(component_count: int) -> tuple[np.ndarray, np.ndarray]:
    """Build deterministic disconnected triangles for topology-scaling measurements."""
    base_triangle = np.asarray(
        ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        dtype=np.float64,
    )
    triangles = np.tile(base_triangle, (component_count, 1, 1))
    triangles[:, :, 0] += np.arange(component_count, dtype=np.float64)[:, np.newaxis] * 2.0
    vertices = triangles.reshape((-1, 3))
    faces = np.arange(component_count * 3, dtype=np.int64).reshape((-1, 3))
    return vertices, faces


def _timed_fragmented_analysis(
    analyzer: MeshAnalyzer,
    vertices: np.ndarray,
    faces: np.ndarray,
) -> tuple[float, MeshQualityMetrics]:
    """Measure direct topology analysis for a fragmented synthetic mesh."""
    started = time.perf_counter()
    metrics = analyzer.analyze(vertices, faces)
    return time.perf_counter() - started, metrics


def build_parser() -> argparse.ArgumentParser:
    """Build the benchmark argument parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="IFC-SPF model to benchmark")
    parser.add_argument("--iterations", type=_positive_integer, default=10)
    parser.add_argument("--warmup", type=_positive_integer, default=2)
    parser.add_argument(
        "--fragment-count",
        type=_positive_integer,
        default=1000,
        help="disconnected triangles in the topology-scaling benchmark (default: 1000)",
    )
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

    fragmented_vertices, fragmented_faces = _fragmented_mesh(args.fragment_count)
    fragmented_analyzer = MeshAnalyzer()
    fragmented_cold_seconds, fragmented_metrics = _timed_fragmented_analysis(
        fragmented_analyzer,
        fragmented_vertices,
        fragmented_faces,
    )
    for _ in range(args.warmup):
        _timed_fragmented_analysis(
            fragmented_analyzer,
            fragmented_vertices,
            fragmented_faces,
        )
    fragmented_durations = np.asarray(
        [
            _timed_fragmented_analysis(
                fragmented_analyzer,
                fragmented_vertices,
                fragmented_faces,
            )[0]
            for _ in range(args.iterations)
        ],
        dtype=np.float64,
    )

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
        "fragmented_topology": {
            "triangles": args.fragment_count,
            "connected_components": fragmented_metrics.connected_component_count,
            "cold_seconds": fragmented_cold_seconds,
            "latency_seconds": {
                "minimum": float(fragmented_durations.min()),
                "median": float(np.median(fragmented_durations)),
                "p95": float(np.percentile(fragmented_durations, 95)),
                "maximum": float(fragmented_durations.max()),
            },
            "throughput_triangles_per_second": float(
                args.fragment_count / np.median(fragmented_durations)
            ),
        },
    }
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
