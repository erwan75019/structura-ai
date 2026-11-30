"""Versioned REST routes kept thin over the application service layer."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse

from structura.api.dependencies import ServiceDependency
from structura.api.errors import APIError
from structura.api.schemas import (
    AnalysisRunPageResponse,
    AnalysisRunResponse,
    ErrorResponse,
    GeometryAnalysisResponse,
    HealthResponse,
    MeshAnalysisResponse,
    ProjectCreateRequest,
    ProjectPageResponse,
    ProjectResponse,
    RevisionDetailResponse,
    RevisionPageResponse,
    RevisionSummaryResponse,
    UploadResponse,
)
from structura.geometry import CoordinateSpace, MeshTolerance
from structura.persistence import ProjectInput

_ERROR_RESPONSES = {
    404: {"model": ErrorResponse, "description": "Resource not found"},
    409: {"model": ErrorResponse, "description": "State or lineage conflict"},
    413: {"model": ErrorResponse, "description": "Upload limit exceeded"},
    422: {"model": ErrorResponse, "description": "Input or IFC validation failed"},
    500: {"model": ErrorResponse, "description": "Unexpected server failure"},
    503: {"model": ErrorResponse, "description": "Persistence service unavailable"},
}

router = APIRouter(responses=_ERROR_RESPONSES)


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health(request: Request, service: ServiceDependency) -> HealthResponse:
    """Report process liveness after successful service initialization."""
    del service
    return HealthResponse(status="ok", version=request.app.version)


@router.post(
    "/projects",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["projects"],
)
def create_project(
    payload: ProjectCreateRequest,
    service: ServiceDependency,
) -> ProjectResponse:
    """Create a digital-twin project."""
    project = service.store.create_project(ProjectInput(payload.name, payload.description))
    return ProjectResponse.from_snapshot(project)


@router.get("/projects", response_model=ProjectPageResponse, tags=["projects"])
def list_projects(
    service: ServiceDependency,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    after_id: UUID | None = None,
) -> ProjectPageResponse:
    """List projects using a stable bounded cursor."""
    page = service.store.list_projects(limit=limit, after_id=after_id)
    return ProjectPageResponse(
        items=[ProjectResponse.from_snapshot(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.get("/projects/{project_id}", response_model=ProjectResponse, tags=["projects"])
def get_project(project_id: UUID, service: ServiceDependency) -> ProjectResponse:
    """Return one project by UUID."""
    return ProjectResponse.from_snapshot(service.store.get_project(project_id))


@router.get(
    "/projects/{project_id}/revisions",
    response_model=RevisionPageResponse,
    tags=["models"],
)
def list_revisions(
    project_id: UUID,
    service: ServiceDependency,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    after_revision_number: Annotated[int, Query(ge=0)] = 0,
) -> RevisionPageResponse:
    """List immutable IFC revision summaries for one project."""
    page = service.store.list_revisions(
        project_id,
        limit=limit,
        after_revision_number=after_revision_number,
    )
    return RevisionPageResponse(
        items=[RevisionSummaryResponse.from_snapshot(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/projects/{project_id}/revisions",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": UploadResponse,
            "description": "Identical revision and BIM analysis already exist",
        }
    },
    tags=["models"],
)
def upload_revision(
    project_id: UUID,
    service: ServiceDependency,
    file: Annotated[UploadFile, File(description="Uncompressed IFC-SPF model")],
    response: Response,
) -> UploadResponse:
    """Stream, validate, analyze, and persist an IFC model revision."""
    result = service.ingest_ifc(
        project_id,
        file.file,
        filename=file.filename,
        content_type=file.content_type,
    )
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return UploadResponse(
        created=result.created,
        revision=RevisionSummaryResponse.from_snapshot(result.revision),
        analysis_run=AnalysisRunResponse.from_snapshot(result.analysis_run),
    )


@router.get(
    "/revisions/{revision_id}",
    response_model=RevisionDetailResponse,
    tags=["models"],
)
def get_revision(revision_id: UUID, service: ServiceDependency) -> RevisionDetailResponse:
    """Return revision lineage and all normalized IFC element metadata."""
    return RevisionDetailResponse.from_snapshot(service.store.get_revision(revision_id))


@router.post(
    "/revisions/{revision_id}/geometry",
    response_model=GeometryAnalysisResponse,
    tags=["analysis"],
)
def extract_geometry(
    revision_id: UUID,
    service: ServiceDependency,
    coordinate_space: CoordinateSpace = CoordinateSpace.WORLD,
) -> GeometryAnalysisResponse:
    """Extract triangular IFC geometry in local or world coordinates."""
    execution = service.extract_geometry(revision_id, coordinate_space)
    return GeometryAnalysisResponse(
        run=AnalysisRunResponse.from_snapshot(execution.analysis_run),
        result=execution.result,
    )


@router.post(
    "/revisions/{revision_id}/mesh-quality",
    response_model=MeshAnalysisResponse,
    tags=["analysis"],
)
def analyze_mesh(
    revision_id: UUID,
    service: ServiceDependency,
    coordinate_space: CoordinateSpace = CoordinateSpace.WORLD,
    absolute_tolerance_m: Annotated[float, Query(gt=0.0)] = 1.0e-9,
    relative_tolerance: Annotated[float, Query(ge=0.0)] = 1.0e-9,
) -> MeshAnalysisResponse:
    """Generate a deterministic SI mesh-quality report."""
    try:
        tolerance = MeshTolerance(absolute_tolerance_m, relative_tolerance)
    except ValueError as error:
        raise APIError(422, "invalid_tolerance", str(error)) from error
    execution = service.analyze_mesh(revision_id, coordinate_space, tolerance)
    return MeshAnalysisResponse(
        run=AnalysisRunResponse.from_snapshot(execution.analysis_run),
        result=execution.result,
    )


@router.post(
    "/revisions/{revision_id}/glb",
    response_class=FileResponse,
    responses={
        200: {
            "description": "Binary glTF artifact",
            "content": {"model/gltf-binary": {}},
            "headers": {
                "X-Analysis-Run-ID": {
                    "description": "Durable analysis-run identifier",
                    "schema": {"type": "string", "format": "uuid"},
                }
            },
        }
    },
    tags=["analysis"],
)
def generate_glb(revision_id: UUID, service: ServiceDependency) -> FileResponse:
    """Generate and return a deterministic binary glTF artifact."""
    execution = service.generate_glb(revision_id)
    return FileResponse(
        execution.path,
        media_type="model/gltf-binary",
        filename=execution.filename,
        headers={"X-Analysis-Run-ID": str(execution.analysis_run.id)},
    )


@router.get(
    "/revisions/{revision_id}/analysis-runs",
    response_model=AnalysisRunPageResponse,
    tags=["analysis"],
)
def list_analysis_runs(
    revision_id: UUID,
    service: ServiceDependency,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    after_id: UUID | None = None,
) -> AnalysisRunPageResponse:
    """List bounded chronological analysis history for a revision."""
    page = service.store.list_analysis_runs(revision_id, limit=limit, after_id=after_id)
    return AnalysisRunPageResponse(
        items=[AnalysisRunResponse.from_snapshot(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.get(
    "/analysis-runs/{run_id}",
    response_model=AnalysisRunResponse,
    tags=["analysis"],
)
def get_analysis_run(run_id: UUID, service: ServiceDependency) -> AnalysisRunResponse:
    """Return one analysis run with external artifact lineage."""
    return AnalysisRunResponse.from_snapshot(service.store.get_analysis_run(run_id))
