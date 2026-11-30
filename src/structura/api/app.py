"""FastAPI application factory, lifespan, middleware, and error boundary."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from structura.api.config import APISettings
from structura.api.errors import APIError
from structura.api.middleware import RequestContextMiddleware
from structura.api.routes import router
from structura.api.schemas import ErrorBody, ErrorResponse
from structura.api.services import APIService
from structura.api.storage import ArtifactStorage
from structura.bim.exceptions import BIMError, IFCLoadError, IFCValidationError
from structura.persistence import (
    AnalysisRunNotFoundError,
    DatabaseSettings,
    ElementNotFoundError,
    InvalidAnalysisStateError,
    PersistenceConflictError,
    PersistenceError,
    PersistenceStore,
    ProjectNotFoundError,
    RevisionNotFoundError,
)

LOGGER = logging.getLogger(__name__)
_NOT_FOUND_ERRORS = (
    ProjectNotFoundError,
    RevisionNotFoundError,
    ElementNotFoundError,
    AnalysisRunNotFoundError,
)
_MAX_PUBLIC_IFC_ISSUES = 20
_MAX_PUBLIC_IFC_ISSUE_CHARACTERS = 300
_ABSOLUTE_PATH_PATTERN = re.compile(r"(?<![A-Za-z0-9_])/(?:[^\s;,:]+/?)+")


def create_app(
    settings: APISettings | None = None,
    *,
    store: PersistenceStore | None = None,
    storage: ArtifactStorage | None = None,
) -> FastAPI:
    """Create an application with injectable persistence and artifact boundaries."""
    resolved_settings = settings or APISettings.from_environment()
    resolved_storage = storage or ArtifactStorage(resolved_settings.storage_root)
    supplied_store = store

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Initialize validated shared resources and close owned connections."""
        resolved_storage.ensure_ready()
        active_store = supplied_store or PersistenceStore(DatabaseSettings.from_environment())
        application.state.api_service = APIService(
            active_store,
            resolved_storage,
            maximum_upload_bytes=resolved_settings.max_upload_bytes,
        )
        try:
            yield
        finally:
            application.state.api_service = None
            if supplied_store is None:
                active_store.close()

    application = FastAPI(
        title=resolved_settings.title,
        version=resolved_settings.version,
        description=(
            "Validated IFC ingestion, revision management, geometry extraction, mesh-quality "
            "analysis, and deterministic GLB generation for STRUCTURA AI. Results are "
            "experimental engineering data and are not structural-safety certification."
        ),
        lifespan=lifespan,
        openapi_tags=[
            {"name": "system", "description": "Service liveness"},
            {"name": "projects", "description": "Digital-twin project management"},
            {"name": "models", "description": "Validated IFC revision ingestion and metadata"},
            {"name": "analysis", "description": "Versioned geometry and mesh processing"},
        ],
    )
    application.add_middleware(
        RequestContextMiddleware,
        maximum_upload_request_bytes=resolved_settings.max_request_bytes,
    )
    application.include_router(router, prefix=resolved_settings.api_prefix)
    _register_exception_handlers(application)
    _install_openapi_contract(application)
    return application


def _register_exception_handlers(application: FastAPI) -> None:
    """Register one structured JSON contract for framework and domain errors."""

    @application.exception_handler(APIError)
    async def api_error_handler(request: Request, error: APIError) -> JSONResponse:
        return _error_response(
            request,
            error.status_code,
            error.code,
            error.message,
            details=error.details,
            headers=error.headers,
        )

    @application.exception_handler(PersistenceError)
    async def persistence_error_handler(
        request: Request,
        error: PersistenceError,
    ) -> JSONResponse:
        if isinstance(error, _NOT_FOUND_ERRORS):
            return _error_response(request, 404, "resource_not_found", str(error))
        if isinstance(error, (PersistenceConflictError, InvalidAnalysisStateError)):
            return _error_response(request, 409, "persistence_conflict", str(error))
        LOGGER.exception("Persistence failure request_id=%s", _request_id(request))
        return _error_response(
            request,
            503,
            "persistence_unavailable",
            "Persistence service is unavailable",
        )

    @application.exception_handler(BIMError)
    async def bim_error_handler(request: Request, error: BIMError) -> JSONResponse:
        details: dict[str, object] | None = None
        message = "IFC or geometry processing failed"
        if isinstance(error, IFCValidationError):
            message = "IFC validation failed"
            details = _public_ifc_validation_details(error)
        elif isinstance(error, IFCLoadError):
            message = "IFC content could not be parsed"
        return _error_response(request, 422, "ifc_processing_failed", message, details=details)

    @application.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        details = [
            {
                "location": [str(part) for part in issue["loc"]],
                "message": issue["msg"],
                "type": issue["type"],
            }
            for issue in error.errors()
        ]
        return _error_response(
            request,
            422,
            "request_validation_failed",
            "Request validation failed",
            details=details,
        )

    @application.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request,
        error: StarletteHTTPException,
    ) -> JSONResponse:
        return _error_response(request, error.status_code, "http_error", str(error.detail))

    @application.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, error: Exception) -> JSONResponse:
        LOGGER.exception(
            "Unexpected API failure request_id=%s",
            _request_id(request),
            exc_info=error,
        )
        return _error_response(
            request,
            500,
            "internal_error",
            "An unexpected server error occurred",
        )


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    *,
    details: object | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build the validated error envelope returned by all handlers."""
    payload = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            request_id=_request_id(request),
            details=details,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=headers,
    )


def _request_id(request: Request) -> str:
    """Read the request identity assigned before route dispatch."""
    return str(getattr(request.state, "request_id", "unknown"))


def _public_ifc_validation_details(error: IFCValidationError) -> dict[str, object]:
    """Return bounded diagnostics without leaking local paths or raw failures."""
    public_issues: list[str] = []
    for issue in error.issues[:_MAX_PUBLIC_IFC_ISSUES]:
        normalized = " ".join(str(issue).split())
        if normalized.startswith("Validator error:"):
            normalized = "IFC schema validation could not be completed"
        normalized = normalized.replace(str(error.path), "<uploaded-ifc>")
        normalized = _ABSOLUTE_PATH_PATTERN.sub("<path>", normalized)
        public_issues.append(normalized[:_MAX_PUBLIC_IFC_ISSUE_CHARACTERS])
    return {
        "issues": public_issues,
        "truncated": len(error.issues) > _MAX_PUBLIC_IFC_ISSUES,
    }


def _install_openapi_contract(application: FastAPI) -> None:
    """Document the request identifier emitted on every HTTP response."""

    def build_openapi() -> dict[str, object]:
        if application.openapi_schema is not None:
            return application.openapi_schema
        schema = get_openapi(
            title=application.title,
            version=application.version,
            description=application.description,
            routes=application.routes,
            tags=application.openapi_tags,
        )
        for path_item in schema.get("paths", {}).values():
            for operation in path_item.values():
                if not isinstance(operation, dict):
                    continue
                for response in operation.get("responses", {}).values():
                    if not isinstance(response, dict):
                        continue
                    response.setdefault("headers", {})["X-Request-ID"] = {
                        "description": "Request correlation identifier",
                        "schema": {"type": "string"},
                    }
        application.openapi_schema = schema
        return schema

    application.openapi = build_openapi  # type: ignore[method-assign]


app = create_app()
