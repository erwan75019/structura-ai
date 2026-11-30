"""Public FastAPI application factory for STRUCTURA AI."""

from structura.api.app import app, create_app
from structura.api.config import APISettings

__all__ = ["APISettings", "app", "create_app"]
