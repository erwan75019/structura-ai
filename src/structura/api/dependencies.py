"""Typed FastAPI dependencies shared by public route handlers."""

from typing import Annotated

from fastapi import Depends, Request

from structura.api.errors import APIError
from structura.api.services import APIService


def get_api_service(request: Request) -> APIService:
    """Return the lifespan-managed service or report failed startup safely."""
    service = getattr(request.app.state, "api_service", None)
    if not isinstance(service, APIService):
        raise APIError(503, "service_unavailable", "API service is not initialized")
    return service


ServiceDependency = Annotated[APIService, Depends(get_api_service)]
