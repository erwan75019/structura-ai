"""Public interface for IFC geometry extraction."""

from structura.geometry.engine import GeometryEngine
from structura.geometry.mesh_analyzer import MeshAnalyzer
from structura.geometry.mesh_engine import MeshAnalysisEngine
from structura.geometry.mesh_models import (
    AxisAlignedBoundingBox,
    ConnectedComponentReport,
    ElementMeshQualityReport,
    MeshAnalysisReport,
    MeshIssue,
    MeshQualityMetrics,
    MeshQualityStatistics,
    MeshTolerance,
    VolumeReliabilityIssue,
)
from structura.geometry.models import (
    CoordinateSpace,
    GeometryAnalysis,
    GeometryIssue,
    GeometryIssueKind,
    GeometryMesh,
    GeometryStatistics,
)

__all__ = [
    "AxisAlignedBoundingBox",
    "ConnectedComponentReport",
    "CoordinateSpace",
    "ElementMeshQualityReport",
    "GeometryAnalysis",
    "GeometryEngine",
    "GeometryIssue",
    "GeometryIssueKind",
    "GeometryMesh",
    "GeometryStatistics",
    "MeshAnalysisEngine",
    "MeshAnalysisReport",
    "MeshAnalyzer",
    "MeshIssue",
    "MeshQualityMetrics",
    "MeshQualityStatistics",
    "MeshTolerance",
    "VolumeReliabilityIssue",
]
