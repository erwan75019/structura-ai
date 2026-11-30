"""PostgreSQL API for project lineage, IFC metadata, and analysis history."""

from structura.persistence.config import DatabaseSettings, create_database_engine
from structura.persistence.errors import (
    AnalysisRunNotFoundError,
    ElementNotFoundError,
    InvalidAnalysisStateError,
    PersistenceConfigurationError,
    PersistenceConflictError,
    PersistenceError,
    ProjectNotFoundError,
    RevisionNotFoundError,
)
from structura.persistence.schemas import (
    AnalysisArtifactInput,
    AnalysisArtifactSnapshot,
    AnalysisRunInput,
    AnalysisRunSnapshot,
    AnalysisStatus,
    AnalysisType,
    ElementMetadataInput,
    ElementMetadataSnapshot,
    Page,
    ProjectInput,
    ProjectSnapshot,
    RevisionInput,
    RevisionSnapshot,
    RevisionSummarySnapshot,
)
from structura.persistence.store import PersistenceStore

__all__ = [
    "AnalysisArtifactInput",
    "AnalysisArtifactSnapshot",
    "AnalysisRunInput",
    "AnalysisRunNotFoundError",
    "AnalysisRunSnapshot",
    "AnalysisStatus",
    "AnalysisType",
    "DatabaseSettings",
    "ElementMetadataInput",
    "ElementMetadataSnapshot",
    "ElementNotFoundError",
    "InvalidAnalysisStateError",
    "Page",
    "PersistenceConfigurationError",
    "PersistenceConflictError",
    "PersistenceError",
    "PersistenceStore",
    "ProjectInput",
    "ProjectNotFoundError",
    "ProjectSnapshot",
    "RevisionInput",
    "RevisionNotFoundError",
    "RevisionSnapshot",
    "RevisionSummarySnapshot",
    "create_database_engine",
]
