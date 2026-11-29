"""Domain-specific errors raised by the geometry subsystem."""

from pathlib import Path

from structura.bim.exceptions import BIMError


class GeometryError(BIMError):
    """Base class for expected geometry engine errors."""


class GeometryExportError(GeometryError):
    """Raised when a geometry JSON report cannot be written."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"Could not export geometry JSON to {path}: {reason}")
        self.path = path
        self.reason = reason


class GLBExportError(GeometryError):
    """Raised when a binary glTF artifact cannot be built or written."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"Could not export GLB to {path}: {reason}")
        self.path = path
        self.reason = reason


class MeshValidationError(GeometryError):
    """Raised when arrays do not describe a valid triangular mesh input."""


class MeshExportError(GeometryError):
    """Raised when a mesh quality report cannot be written."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"Could not export mesh analysis JSON to {path}: {reason}")
        self.path = path
        self.reason = reason
