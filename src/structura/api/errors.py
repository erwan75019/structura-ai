"""Stable error types exposed by the HTTP service boundary."""

from __future__ import annotations


class APIConfigurationError(RuntimeError):
    """Raised before startup when HTTP service configuration is invalid."""


class APIError(Exception):
    """Expected request failure with a safe machine-readable representation."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: object | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


class UploadValidationError(APIError):
    """Raised when an upload name, media type, or content is unsupported."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(422, code, message)


class UploadTooLargeError(APIError):
    """Raised when a request or decoded file exceeds its configured limit."""

    def __init__(self, maximum_bytes: int) -> None:
        super().__init__(
            413,
            "upload_too_large",
            f"IFC upload exceeds the {maximum_bytes}-byte limit",
            details={"maximum_bytes": maximum_bytes},
        )


class ArtifactNotFoundError(APIError):
    """Raised when persisted lineage points to a missing local artifact."""

    def __init__(self, storage_key: str) -> None:
        super().__init__(
            409,
            "artifact_not_found",
            "The source artifact for this revision is unavailable",
            details={"storage_key": storage_key},
        )


class ArtifactWriteError(APIError):
    """Raised when a generated artifact cannot be safely persisted."""

    def __init__(self) -> None:
        super().__init__(
            500,
            "artifact_write_failed",
            "The generated artifact could not be persisted",
        )
