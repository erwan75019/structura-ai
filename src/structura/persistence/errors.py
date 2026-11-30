"""Domain errors raised by the persistence subsystem."""


class PersistenceError(RuntimeError):
    """Base class for persistence failures safe to expose at service boundaries."""


class PersistenceConfigurationError(PersistenceError):
    """Raised when database configuration is missing or invalid."""


class PersistenceConflictError(PersistenceError):
    """Raised when a database uniqueness or integrity constraint is violated."""


class ProjectNotFoundError(PersistenceError):
    """Raised when a requested project does not exist."""


class RevisionNotFoundError(PersistenceError):
    """Raised when a requested model revision does not exist."""


class ElementNotFoundError(PersistenceError):
    """Raised when requested IFC element metadata does not exist."""


class AnalysisRunNotFoundError(PersistenceError):
    """Raised when a requested analysis history record does not exist."""


class InvalidAnalysisStateError(PersistenceError):
    """Raised when an analysis lifecycle transition is not allowed."""
