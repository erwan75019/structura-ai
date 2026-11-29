"""Domain-specific errors raised by the BIM subsystem."""

from pathlib import Path


class BIMError(Exception):
    """Base class for all expected BIM engine errors."""


class IFCFileNotFoundError(BIMError):
    """Raised when an IFC input path does not exist or is not a file."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"IFC file does not exist or is not a regular file: {path}")
        self.path = path


class IFCFileTypeError(BIMError):
    """Raised when an unsupported IFC container format is supplied."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"Expected an IFC-SPF file with a .ifc extension: {path}")
        self.path = path


class IFCLoadError(BIMError):
    """Raised when IfcOpenShell cannot parse an IFC file."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"Could not load IFC file {path}: {reason}")
        self.path = path
        self.reason = reason


class IFCValidationError(BIMError):
    """Raised when an IFC model fails schema or semantic validation."""

    def __init__(self, path: Path, issues: tuple[str, ...]) -> None:
        summary = "; ".join(issues)
        super().__init__(f"IFC validation failed for {path}: {summary}")
        self.path = path
        self.issues = issues


class IFCExtractionError(BIMError):
    """Raised when a required value cannot be extracted from an IFC entity."""


class IFCExportError(BIMError):
    """Raised when a JSON report cannot be serialized or written."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"Could not export JSON report to {path}: {reason}")
        self.path = path
        self.reason = reason
