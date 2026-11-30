"""Environment-backed configuration for the STRUCTURA AI HTTP service."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from structura.api.errors import APIConfigurationError


@dataclass(frozen=True, slots=True)
class APISettings:
    """Validated API and artifact-storage limits without embedded secrets."""

    storage_root: Path = Path("artifacts")
    max_upload_bytes: int = 100 * 1024 * 1024
    multipart_overhead_bytes: int = 1024 * 1024
    api_prefix: str = "/api/v1"
    title: str = "STRUCTURA AI API"
    version: str = "0.1.0"

    def __post_init__(self) -> None:
        """Reject settings that would disable upload or routing safeguards."""
        if self.max_upload_bytes <= 0:
            raise APIConfigurationError("max_upload_bytes must be greater than zero")
        if self.multipart_overhead_bytes < 64 * 1024:
            raise APIConfigurationError("multipart_overhead_bytes must be at least 65536 bytes")
        if not self.api_prefix.startswith("/") or self.api_prefix.endswith("/"):
            raise APIConfigurationError("api_prefix must start with '/' and must not end with '/'")
        if not self.title.strip() or not self.version.strip():
            raise APIConfigurationError("title and version cannot be empty")

    @property
    def max_request_bytes(self) -> int:
        """Return the upload body limit including bounded multipart framing."""
        return self.max_upload_bytes + self.multipart_overhead_bytes

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str] | None = None,
    ) -> APISettings:
        """Load optional non-secret API settings from an environment mapping."""
        values = os.environ if environment is None else environment
        root = Path(values.get("STRUCTURA_STORAGE_ROOT", "artifacts"))
        max_upload = _environment_integer(
            values,
            "STRUCTURA_MAX_UPLOAD_BYTES",
            100 * 1024 * 1024,
        )
        overhead = _environment_integer(
            values,
            "STRUCTURA_MULTIPART_OVERHEAD_BYTES",
            1024 * 1024,
        )
        return cls(
            storage_root=root,
            max_upload_bytes=max_upload,
            multipart_overhead_bytes=overhead,
        )


def _environment_integer(values: Mapping[str, str], name: str, default: int) -> int:
    """Parse one optional integer with a stable configuration error."""
    raw_value = values.get(name)
    if raw_value is None:
        return default
    try:
        return int(raw_value)
    except ValueError as error:
        raise APIConfigurationError(f"{name} must be an integer") from error
