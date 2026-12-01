"""Domain exceptions for construction-image processing."""


class VisionError(Exception):
    """Base class for expected computer-vision failures."""


class DatasetError(VisionError):
    """Base class for expected dataset pipeline failures."""


class DatasetCatalogError(DatasetError):
    """Raised when a source catalog is missing or invalid."""


class DatasetIntegrityError(DatasetError):
    """Raised when source bytes or paired samples fail integrity checks."""


class DatasetSecurityError(DatasetError):
    """Raised when an archive or URL violates the ingestion security policy."""


class DatasetExtractionError(DatasetError):
    """Raised when a verified archive cannot be extracted."""


class ClassificationError(VisionError):
    """Raised when crack classification inputs or artifacts are invalid."""
