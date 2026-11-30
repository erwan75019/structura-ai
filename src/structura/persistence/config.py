"""PostgreSQL configuration and SQLAlchemy engine construction."""

import os
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from structura.persistence.errors import PersistenceConfigurationError

DATABASE_URL_ENVIRONMENT_VARIABLE = "STRUCTURA_DATABASE_URL"


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    """Validated database settings loaded without embedding deployment secrets."""

    url: str
    pool_size: int = 5
    max_overflow: int = 10
    pool_timeout_seconds: float = 30.0
    statement_timeout_ms: int = 30_000
    lock_timeout_ms: int = 5_000
    idle_transaction_timeout_ms: int = 30_000

    def __post_init__(self) -> None:
        """Reject unsupported URLs and invalid pool configuration eagerly."""
        try:
            parsed_url = make_url(self.url)
        except ArgumentError as error:
            raise PersistenceConfigurationError("Database URL is not valid") from error

        if parsed_url.get_backend_name() != "postgresql":
            raise PersistenceConfigurationError("STRUCTURA AI persistence requires PostgreSQL")
        if parsed_url.drivername != "postgresql+psycopg":
            raise PersistenceConfigurationError(
                "Database URL must use the postgresql+psycopg driver"
            )
        if not parsed_url.database:
            raise PersistenceConfigurationError("Database URL must include a database name")
        if self.pool_size <= 0:
            raise PersistenceConfigurationError("pool_size must be greater than zero")
        if self.max_overflow < 0:
            raise PersistenceConfigurationError("max_overflow cannot be negative")
        if self.pool_timeout_seconds <= 0.0:
            raise PersistenceConfigurationError("pool_timeout_seconds must be greater than zero")
        if (
            min(
                self.statement_timeout_ms,
                self.lock_timeout_ms,
                self.idle_transaction_timeout_ms,
            )
            <= 0
        ):
            raise PersistenceConfigurationError("database timeouts must be greater than zero")

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str] | None = None,
    ) -> "DatabaseSettings":
        """Load the required database URL from an environment mapping."""
        values = os.environ if environment is None else environment
        url = values.get(DATABASE_URL_ENVIRONMENT_VARIABLE, "").strip()
        if not url:
            raise PersistenceConfigurationError(f"{DATABASE_URL_ENVIRONMENT_VARIABLE} is required")
        return cls(url=url)

    def redacted_url(self) -> str:
        """Return a URL suitable for logs with any password hidden."""
        return make_url(self.url).render_as_string(hide_password=True)


def create_database_engine(settings: DatabaseSettings) -> Engine:
    """Create a pooled SQLAlchemy engine with stale-connection protection."""
    return create_engine(
        settings.url,
        pool_pre_ping=True,
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout_seconds,
        pool_recycle=1_800,
        connect_args={
            "options": (
                f"-c statement_timeout={settings.statement_timeout_ms} "
                f"-c lock_timeout={settings.lock_timeout_ms} "
                "-c idle_in_transaction_session_timeout="
                f"{settings.idle_transaction_timeout_ms}"
            )
        },
    )
