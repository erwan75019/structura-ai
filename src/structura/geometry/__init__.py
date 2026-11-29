"""Public interface for IFC geometry extraction."""

from structura.geometry.engine import GeometryEngine
from structura.geometry.exceptions import GLBExportError
from structura.geometry.glb_engine import GLBExportEngine
from structura.geometry.glb_models import GLBExportReport, GLBExportStatistics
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
    GeometryMaterial,
    GeometryMesh,
    GeometryStatistics,
)

__all__ = [
    "AxisAlignedBoundingBox",
    "ConnectedComponentReport",
    "CoordinateSpace",
    "ElementMeshQualityReport",
    "GLBExportEngine",
    "GLBExportError",
    "GLBExportReport",
    "GLBExportStatistics",
    "GeometryAnalysis",
    "GeometryEngine",
    "GeometryIssue",
    "GeometryIssueKind",
    "GeometryMaterial",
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
