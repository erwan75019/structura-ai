"""Public interface for IFC geometry extraction."""

from structura.geometry.engine import GeometryEngine
from structura.geometry.models import (
    CoordinateSpace,
    GeometryAnalysis,
    GeometryIssue,
    GeometryIssueKind,
    GeometryMesh,
    GeometryStatistics,
)

__all__ = [
    "CoordinateSpace",
    "GeometryAnalysis",
    "GeometryEngine",
    "GeometryIssue",
    "GeometryIssueKind",
    "GeometryMesh",
    "GeometryStatistics",
]
